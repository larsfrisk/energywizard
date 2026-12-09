"""Interaktiv förhandsvisning av EnergyWizard Android-app (#786) och mobil-API (#785) på port 3000.

Använder riktiga `smartbox/device_tokens.py` och `smartbox/widget_summary.py` och erbjuder
ett-klicks nedladdning av `energywizard-android.zip` (redo för murre87/energywizard-android + GitHub Actions APK).
"""
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import threading
import types
from urllib.parse import parse_qs, urlparse
import zipfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "smartbox"))

if "sqlalchemy" not in sys.modules:
    _sa = types.ModuleType("sqlalchemy")
    _sa.text = lambda sql: sql
    sys.modules["sqlalchemy"] = _sa

import device_tokens  # noqa: E402
import qr_svg  # noqa: E402
import widget_summary  # noqa: E402


class _Mappings:
    def __init__(self, rows):
        self._rows = rows

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return self._rows


class _Result:
    def __init__(self, cur):
        self.rowcount = cur.rowcount
        cols = [d[0] for d in (cur.description or [])]
        self._rows = [dict(zip(cols, r)) for r in cur.fetchall()] if cols else []

    def mappings(self):
        return _Mappings(self._rows)


class _DbConn:
    def __init__(self):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(":memory:", check_same_thread=False)

    def execute(self, sql, params=None):
        with self._lock:
            cur = self._db.execute(sql, params or {})
            self._db.commit()
            return _Result(cur)


DB = _DbConn()
device_tokens.ensure_table(DB)

DEMO_OWNER_TOKEN, _ = device_tokens.create_token(
    DB, name="Pixel 9 Pro (Demo)", role="owner", created_by="owner", expires_days=365
)
DEMO_GUEST_TOKEN, _ = device_tokens.create_token(
    DB, name="Hallplatta (Gäst)", role="guest", created_by="owner", user_name="gast", expires_days=90
)

STATE_LOCK = threading.Lock()
SIM_STATE = {
    "car_mode": "auto",
    "car_charging": False,
    "car_soc": 64,
    "car_power_kw": 0.0,
    "car_locked": True,
    "price_mode": "CHEAP",
    "price_now": 0.48,
    "solar_w": 3450,
    "house_w": 1820,
    "battery_soc": 76,
    "battery_w": -950,
    "network_mode": "local",
}


def _zip_dir(base_dir: Path, include_files=None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        if include_files is not None:
            for rel in include_files:
                p = base_dir / rel
                if p.is_file():
                    zf.write(p, rel)
        else:
            for p in sorted(base_dir.rglob("*")):
                if p.is_file() and ".gradle" not in p.parts and "build" not in p.parts:
                    zf.write(p, p.relative_to(base_dir).as_posix())
    return buf.getvalue()


def _current_summary(role: str) -> dict:
    with STATE_LOCK:
        st = dict(SIM_STATE)
    now = datetime.now(timezone.utc)
    t_now = int(now.timestamp())
    iso = lambda ts: datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    ev_w = int(round(st["car_power_kw"] * 1000))
    grid_w = st["house_w"] + ev_w - st["solar_w"] - st["battery_w"]
    flow = {
        "nodes": [
            {"key": "sol", "w": st["solar_w"], "active": st["solar_w"] > 50},
            {"key": "nat", "w": grid_w, "active": True},
            {"key": "hus", "w": st["house_w"], "active": True},
            {"key": "batteri", "w": st["battery_w"], "detail": f"{st['battery_soc']} %", "active": True},
            {"key": "ev_tesla", "label": "Tesla Model Y", "w": ev_w, "detail": f"{st['car_soc']} %", "active": st["car_charging"]},
        ],
        "why": {
            "hus": (
                "Billig el och solöverskott – batteriet laddas nu"
                if st["price_mode"] == "CHEAP"
                else "Högpristimme – husbatteriet täcker topparna"
                if st["price_mode"] == "EXPENSIVE"
                else "Normalpris – EnergyWizard optimerar inför natten"
            )
        },
    }
    planclock = {
        "slots": [
            {"t": iso(t_now - 900), "price": max(0.15, st["price_now"] - 0.04), "spot": max(0.05, st["price_now"] - 0.30), "heat": st["price_mode"], "soc": st["battery_soc"]},
            {"t": iso(t_now), "price": st["price_now"], "spot": max(0.05, st["price_now"] - 0.28), "heat": st["price_mode"], "soc": st["battery_soc"]},
            {"t": iso(t_now + 3600), "price": 0.39, "spot": 0.11, "heat": "CHEAP", "soc": 78, "ev": {"tesla": 7.4}},
            {"t": iso(t_now + 4500), "price": 0.37, "spot": 0.09, "heat": "CHEAP", "soc": 80, "ev": {"tesla": 7.4}},
            {"t": iso(t_now + 5400), "price": 0.41, "spot": 0.13, "heat": "CHEAP", "soc": 82, "ev": {"tesla": 7.4}},
        ]
    }
    cars_extra = [
        {
            "key": "tesla",
            "name": "Tesla Model Y",
            "soc": st["car_soc"],
            "charging": st["car_charging"],
            "plugged": True,
            "power_kw": st["car_power_kw"],
            "mode": st["car_mode"],
        }
    ]
    savings = {
        "today": {"saved_kr": 44.8, "pct": 31.4},
        "month": {"saved_kr": 892.5, "pct": 28.9},
    }
    return widget_summary.build_summary(
        flow, planclock, now=now, currency="SEK", unit="kr",
        savings_periods=savings, cars_extra=cars_extra, role=role,
    )


HTML_PAGE = r"""<!doctype html>
<html lang="sv">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>EnergyWizard Android – Förhandsvisning &amp; Export</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg: #0b1120;
      --surface: #111a2e;
      --surface-2: #18233a;
      --border: rgba(148, 163, 184, 0.16);
      --text: #f1f5f9;
      --muted: #94a3b8;
      --accent: #22c55e;
      --warn: #f59e0b;
      --danger: #ef4444;
      --sky: #38bdf8;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: 'Plus Jakarta Sans', system-ui, -apple-system, sans-serif;
      line-height: 1.5;
      -webkit-font-smoothing: antialiased;
    }
    .mono { font-family: 'JetBrains Mono', ui-monospace, monospace; font-variant-numeric: tabular-nums; }
    .nums { font-variant-numeric: tabular-nums; }

    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 24px;
      padding: 16px 28px;
      border-bottom: 1px solid var(--border);
      background: rgba(11, 17, 32, 0.92);
      position: sticky;
      top: 0;
      z-index: 20;
      backdrop-filter: blur(10px);
    }
    .brand { font-weight: 700; font-size: 18px; letter-spacing: -0.02em; white-space: nowrap; color: var(--text); text-decoration: none; }
    nav { display: flex; align-items: center; gap: 24px; }
    nav button {
      background: none; border: none; color: var(--muted); font: inherit; font-size: 14px; font-weight: 500;
      cursor: pointer; padding: 8px 2px; border-bottom: 2px solid transparent; white-space: nowrap;
    }
    nav button.active, nav button:hover { color: var(--text); }
    nav button.active { border-bottom-color: var(--accent); }
    .cta {
      display: inline-flex; align-items: center; justify-content: center; min-height: 40px; padding: 8px 18px;
      border-radius: 10px; background: var(--accent); color: #052e16; font-weight: 700; font-size: 13px;
      text-decoration: none; border: none; cursor: pointer; white-space: nowrap;
    }
    .cta:hover { opacity: 0.92; }

    main {
      max-width: 1240px; margin: 0 auto; padding: 28px 24px 56px;
      display: grid; grid-template-columns: minmax(340px, 400px) minmax(0, 1fr); gap: 36px; align-items: start;
    }
    @media (max-width: 960px) { main { grid-template-columns: 1fr; } nav { display: none; } }

    .phone-wrap { display: flex; flex-direction: column; align-items: center; gap: 14px; }
    .phone {
      width: 100%; max-width: 380px; min-height: 740px; background: #0f172a;
      border: 1px solid rgba(148, 163, 184, 0.25); border-radius: 34px; padding: 14px;
      display: flex; flex-direction: column; box-shadow: 0 24px 60px rgba(0, 0, 0, 0.45); overflow: hidden;
    }
    .status-bar { display: flex; justify-content: space-between; align-items: center; padding: 4px 10px 10px; font-size: 12px; color: var(--muted); }
    .screen { flex: 1; display: flex; flex-direction: column; background: #0b1324; border-radius: 22px; overflow: hidden; border: 1px solid var(--border); }
    .app-topbar { display: flex; align-items: center; justify-content: space-between; padding: 12px 14px; border-bottom: 1px solid var(--border); background: #0f172a; }
    .app-topbar-title { font-size: 14px; font-weight: 600; }
    .icon-btn { min-width: 40px; min-height: 40px; border-radius: 10px; border: 1px solid var(--border); background: var(--surface); color: var(--text); cursor: pointer; font-size: 13px; font-weight: 600; padding: 0 10px; }
    .screen-body { flex: 1; padding: 16px; display: flex; flex-direction: column; gap: 14px; overflow-y: auto; }
    .bottom-tabs { display: grid; grid-template-columns: repeat(5, 1fr); border-top: 1px solid var(--border); background: #0f172a; }
    .bottom-tabs button { min-height: 52px; background: none; border: none; color: var(--muted); font: inherit; font-size: 11px; font-weight: 600; cursor: pointer; padding: 8px 4px; }
    .bottom-tabs button.active { color: var(--accent); }

    .widget-card { background: #0f172a; border: 1px solid rgba(148, 163, 184, 0.22); border-radius: 20px; padding: 14px; display: flex; flex-direction: column; gap: 10px; }
    .widget-top { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; }
    .price-big { font-size: 24px; font-weight: 700; line-height: 1.15; }
    .price-cheap { color: var(--accent); }
    .price-normal { color: var(--warn); }
    .price-expensive { color: var(--danger); }
    .flow-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; padding-top: 4px; border-top: 1px solid var(--border); }
    .flow-cell small { display: block; font-size: 11px; color: var(--muted); }
    .flow-cell strong { font-size: 13px; font-weight: 600; }
    .widget-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 4px; }
    .btn {
      min-height: 44px; border-radius: 12px; border: 1px solid var(--border); background: var(--surface-2); color: var(--text);
      font: inherit; font-size: 13px; font-weight: 600; cursor: pointer; padding: 8px 14px; text-decoration: none;
      display: inline-flex; align-items: center; justify-content: center;
    }
    .btn:hover { background: #22304d; }
    .btn-primary { background: var(--accent); color: #052e16; border-color: transparent; }
    .btn-primary:hover { background: #16a34a; }
    .btn-danger { background: rgba(239, 68, 68, 0.15); color: #fca5a5; border-color: rgba(239, 68, 68, 0.35); }
    .btn-link { background: none; border: none; color: var(--sky); font: inherit; font-size: 12px; font-weight: 600; cursor: pointer; padding: 4px 6px; }

    .panel-stack { display: flex; flex-direction: column; gap: 24px; }
    .card { background: var(--surface); border: 1px solid var(--border); border-radius: 16px; padding: 22px; }
    .card h2 { margin: 0 0 6px; font-size: 18px; font-weight: 700; letter-spacing: -0.01em; }
    .muted { color: var(--muted); font-size: 14px; margin: 0; }
    .meta-row { display: flex; flex-wrap: wrap; gap: 8px; font-size: 13px; color: var(--muted); margin-top: 4px; }
    .seg { display: inline-flex; gap: 4px; padding: 4px; border-radius: 12px; background: var(--bg); border: 1px solid var(--border); flex-wrap: wrap; }
    .seg button { min-height: 36px; padding: 6px 14px; border: none; border-radius: 8px; background: transparent; color: var(--muted); font: inherit; font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap; }
    .seg button.active { background: var(--surface-2); color: var(--text); }
    .controls-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 14px; margin-top: 16px; }
    .field { display: flex; flex-direction: column; gap: 6px; }
    .field label { font-size: 12px; color: var(--muted); font-weight: 600; }
    input, select { min-height: 42px; padding: 8px 12px; border-radius: 10px; border: 1px solid var(--border); background: var(--bg); color: var(--text); font: inherit; font-size: 13px; }
    .token-list { margin-top: 14px; display: flex; flex-direction: column; border-top: 1px solid var(--border); }
    .token-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 0; border-bottom: 1px solid var(--border); font-size: 13px; }
    pre.codebox { margin: 12px 0 0; padding: 12px; border-radius: 10px; background: var(--bg); border: 1px solid var(--border); font-size: 12px; color: #cbd5e1; overflow-x: auto; white-space: pre-wrap; word-break: break-all; }
    .dl-row { display: flex; flex-wrap: wrap; gap: 12px; margin-top: 14px; }
    .modal-backdrop { position: fixed; inset: 0; background: rgba(2, 6, 23, 0.72); display: none; align-items: center; justify-content: center; padding: 20px; z-index: 40; }
    .modal-backdrop.open { display: flex; }
    .modal { max-width: 360px; width: 100%; background: var(--surface); border: 1px solid var(--border); border-radius: 20px; padding: 22px; display: flex; flex-direction: column; gap: 12px; }
  </style>
</head>
<body>
  <header>
    <a class="brand" href="#">EnergyWizard Android</a>
    <nav>
      <button class="active" data-phone-view="home" onclick="setPhoneView('home')">Widgets</button>
      <button data-phone-view="webview" onclick="setPhoneView('webview')">Appen</button>
      <button data-phone-view="pairing" onclick="setPhoneView('pairing')">QR-parning</button>
      <button data-phone-view="settings" onclick="setPhoneView('settings')">Inställningar</button>
    </nav>
    <a class="cta" href="/download/energywizard-android.zip" download="energywizard-android.zip">Ladda ner Android-repo (.zip)</a>
  </header>

  <main>
    <section class="phone-wrap">
      <div class="phone" aria-label="Interaktiv förhandsvisning av EnergyWizard Android">
        <div class="status-bar mono">
          <span id="clockTxt">12:00</span>
          <span id="netTxt">Wi-Fi · Hemma</span>
        </div>
        <div class="screen" id="phoneScreen"></div>
      </div>
      <div class="seg" role="tablist">
        <button class="active" data-phone-view="home" onclick="setPhoneView('home')">Widgets</button>
        <button data-phone-view="webview" onclick="setPhoneView('webview')">Appen</button>
        <button data-phone-view="pairing" onclick="setPhoneView('pairing')">Parning</button>
        <button data-phone-view="settings" onclick="setPhoneView('settings')">Inställningar</button>
      </div>
    </section>

    <section class="panel-stack">
      <div class="card">
        <h2>Bygg APK via ditt nya repo murre87/energywizard-android</h2>
        <p class="muted">Ladda ner zip-filen nedan, packa upp och pusha till ditt nya repo (på <span class="mono">main</span> eller en egen gren <span class="mono">feat/android-v1</span>). GitHub Actions bygger då din färdiga <span class="mono">app-debug.apk</span> automatiskt under <strong>Actions → Artifacts</strong>.</p>
        <div class="dl-row">
          <a class="btn btn-primary" href="/download/energywizard-android.zip" download="energywizard-android.zip">Ladda ner energywizard-android.zip</a>
          <a class="btn" href="/download/energywizard-server-785.zip" download="energywizard-server-785.zip">Ladda ner server-filer (#785)</a>
        </div>
        <pre class="codebox mono">git init
git add .
git commit -m "Initial EnergyWizard Android app (#786)"
git checkout -b feat/android-v1
git remote add origin https://github.com/murre87/energywizard-android.git
git push -u origin feat/android-v1</pre>
      </div>

      <div class="card">
        <h2>Testa roller, elpris och nätverk live</h2>
        <p class="muted">Telefonen och båda widgetarna läser riktigt data från <span class="mono">/api/widget/summary</span> och styr elbilen via <span class="mono">/api/car/tesla/action</span>.</p>
        <div class="controls-grid">
          <div class="field">
            <label>Aktiv enhetstoken (roll)</label>
            <select id="roleSelect" onchange="switchActiveToken(this.value)">
              <option value="owner">Ägare (owner) – full åtkomst</option>
              <option value="guest">Gäst (guest) – läsläge, besparing dold</option>
            </select>
          </div>
          <div class="field">
            <label>Simulera elprisnivå</label>
            <select id="priceSelect" onchange="updateSim({price_mode: this.value})">
              <option value="CHEAP">Billigt (0,48 kr/kWh)</option>
              <option value="NORMAL">Normalt (1,12 kr/kWh)</option>
              <option value="EXPENSIVE">Dyrt (2,45 kr/kWh)</option>
            </select>
          </div>
          <div class="field">
            <label>Anslutning (LAN ↔ Fjärr)</label>
            <select id="netSelect" onchange="updateSim({network_mode: this.value})">
              <option value="local">Hemma-Wi-Fi (LAN)</option>
              <option value="remote">Mobilnät (HTTPS fjärr)</option>
            </select>
          </div>
        </div>
      </div>

      <div class="card">
        <h2>Enhetstokens &amp; QR-parning (#785)</h2>
        <p class="muted">Kör mot riktiga <span class="mono">smartbox/device_tokens.py</span>. Endast SHA-256-hash sparas i databasen.</p>
        <div class="controls-grid">
          <div class="field"><label>Enhetsnamn</label><input id="newTokenName" value="Ny Android-telefon" /></div>
          <div class="field">
            <label>Roll</label>
            <select id="newTokenRole"><option value="owner">owner</option><option value="family">family</option><option value="guest">guest</option></select>
          </div>
          <div class="field" style="justify-content:flex-end"><button class="btn btn-primary" onclick="createNewToken()">Skapa token &amp; QR</button></div>
        </div>
        <pre id="createdTokenOut" class="codebox mono" style="display:none"></pre>
        <div id="tokenList" class="token-list"></div>
      </div>

      <div class="card">
        <h2>Rått svar från /api/widget/summary</h2>
        <pre id="rawSummary" class="codebox mono">Hämtar…</pre>
      </div>
    </section>
  </main>

  <div class="modal-backdrop" id="bioModal" role="dialog" aria-modal="true">
    <div class="modal">
      <h2 style="margin:0;font-size:17px">Biometrisk bekräftelse</h2>
      <p class="muted" id="bioSubtitle">Bekräfta med fingeravtryck innan kommandot skickas vidare till serverns lösenordsskydd (/api/secure).</p>
      <div class="widget-actions">
        <button class="btn" onclick="closeBio(false)">Avbryt</button>
        <button class="btn btn-primary" onclick="closeBio(true)">Bekräfta</button>
      </div>
    </div>
  </div>

  <script>
    const TOKENS = __DEMO_TOKENS_JSON__;
    let activeToken = TOKENS.owner;
    let activeView = 'home';
    let activeEwTab = 'hem';
    let lastSummary = null;
    let lastPing = null;
    let simNetwork = 'local';
    let biometricEnabled = true;
    let bioResolve = null;

    function fmtW(w) { return w == null ? '–' : (Math.abs(w) >= 1000 ? (w / 1000).toFixed(1).replace('.', ',') + ' kW' : w + ' W'); }
    function fmtTime(sec) { return sec ? new Date(sec * 1000).toLocaleTimeString('sv-SE', { hour: '2-digit', minute: '2-digit' }) : ''; }
    function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
    function setPhoneView(v) {
      activeView = v;
      document.querySelectorAll('[data-phone-view]').forEach(el => el.classList.toggle('active', el.dataset.phoneView === v));
      renderPhone();
    }
    function switchActiveToken(roleKey) { activeToken = TOKENS[roleKey]; refreshAll(); }
    async function apiFetch(path, opts = {}) {
      const headers = Object.assign({ 'Authorization': 'Bearer ' + activeToken }, opts.headers || {});
      const r = await fetch(path, Object.assign({}, opts, { headers }));
      const data = await r.json().catch(() => ({}));
      return { status: r.status, ok: r.ok, data };
    }
    async function refreshAll() {
      const [pingRes, sumRes] = await Promise.all([apiFetch('/api/mobile/ping'), apiFetch('/api/widget/summary')]);
      lastPing = pingRes.ok ? pingRes.data : null;
      lastSummary = sumRes.ok ? sumRes.data : null;
      document.getElementById('rawSummary').textContent = JSON.stringify(sumRes.data, null, 2);
      document.getElementById('netTxt').textContent = simNetwork === 'local' ? 'Wi-Fi · Hemma' : '5G · HTTPS Fjärr';
      renderPhone();
      refreshTokens();
    }
    async function refreshTokens() {
      const r = await fetch('/api/tokens', { headers: { 'Authorization': 'Bearer ' + TOKENS.owner } });
      if (!r.ok) return;
      const d = await r.json();
      document.getElementById('tokenList').innerHTML = (d.tokens || []).map(t => `
        <div class="token-row">
          <div><strong>${esc(t.name)}</strong><div class="meta-row"><span>${esc(t.role)}</span><span>·</span><span class="mono">${esc(t.prefix)}…</span></div></div>
          <button class="btn btn-danger" style="min-height:36px;padding:4px 12px" onclick="revokeToken('${esc(t.id)}')">Återkalla</button>
        </div>
      `).join('') || '<p class="muted" style="padding:12px 0">Inga aktiva enhetstokens.</p>';
    }
    async function createNewToken() {
      const name = document.getElementById('newTokenName').value.trim();
      const role = document.getElementById('newTokenRole').value;
      const r = await fetch('/api/tokens', {
        method: 'POST',
        headers: { 'Authorization': 'Bearer ' + TOKENS.owner, 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, role, local_url: 'http://energywizard.local:8088', remote_url: 'https://hemma.example.se/m' })
      });
      const d = await r.json();
      const box = document.getElementById('createdTokenOut');
      box.style.display = 'block';
      box.textContent = r.ok ? `Token (visas bara nu): ${d.token}\nQR-parningslänk:\n${d.pairing_uri}` : `Fel: ${d.detail || 'Kunde inte skapa token'}`;
      refreshTokens();
    }
    async function revokeToken(id) {
      await fetch('/api/tokens/' + encodeURIComponent(id), { method: 'DELETE', headers: { 'Authorization': 'Bearer ' + TOKENS.owner } });
      refreshTokens();
    }
    async function sendCarAction(kind) {
      await apiFetch('/api/car/tesla/action', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ kind }) });
      await refreshAll();
    }
    async function updateSim(patch) {
      if (patch.network_mode) simNetwork = patch.network_mode;
      await fetch('/api/preview/sim', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(patch) });
      await refreshAll();
    }
    function askBiometric(reason) {
      return new Promise(resolve => {
        if (!biometricEnabled) return resolve(true);
        bioResolve = resolve;
        document.getElementById('bioSubtitle').textContent = reason;
        document.getElementById('bioModal').classList.add('open');
      });
    }
    function closeBio(ok) {
      document.getElementById('bioModal').classList.remove('open');
      if (bioResolve) { bioResolve(ok); bioResolve = null; }
    }
    async function tryCarUnlock() {
      if (await askBiometric('Bekräfta bilupplåsning med fingeravtryck (följs alltid av serverns /api/secure-skydd).')) {
        await updateSim({ toggle_lock: true });
      }
    }
    function renderPhone() {
      const root = document.getElementById('phoneScreen');
      const s = lastSummary;
      if (!s) { root.innerHTML = '<div class="screen-body"><p class="muted">Ansluter till EnergyWizard…</p></div>'; return; }
      const car = (s.cars || [])[0];
      const canCtrl = s.role === 'owner' || s.role === 'family';

      if (activeView === 'home') {
        const pClass = s.price.level === 'cheap' ? 'price-cheap' : s.price.level === 'expensive' ? 'price-expensive' : 'price-normal';
        const pLvl = s.price.level === 'cheap' ? 'Billigt' : s.price.level === 'expensive' ? 'Dyrt' : 'Normalt';
        const winTxt = car && car.next_start ? `${fmtTime(car.next_start)}–${fmtTime(car.next_end)}` : '';
        root.innerHTML = `
          <div class="screen-body" style="background:linear-gradient(180deg,#0f172a 0%,#0b1120 100%)">
            <div style="font-size:12px;color:var(--muted);padding:2px 4px">Android-hemskärm · 2 Jetpack Glance-widgets</div>
            <div class="widget-card">
              <div class="widget-top">
                <div>
                  <div class="price-big nums ${pClass}">${s.price.now != null ? s.price.now.toFixed(2).replace('.', ',') : '–'} ${esc(s.unit)}/kWh</div>
                  <div style="font-size:12px;color:var(--muted)">${pLvl} · ${esc(s.role)}</div>
                </div>
                <button class="btn-link" onclick="refreshAll()">Uppdatera</button>
              </div>
              <div class="flow-grid nums">
                <div class="flow-cell"><small>Sol</small><strong>${fmtW(s.flow.solar_w)}</strong></div>
                <div class="flow-cell"><small>Hus</small><strong>${fmtW(s.flow.house_w)}</strong></div>
                <div class="flow-cell"><small>Nät</small><strong>${fmtW(s.flow.grid_w)}</strong></div>
                <div class="flow-cell"><small>Batt</small><strong>${s.flow.battery_soc ?? '–'} %</strong></div>
              </div>
              ${s.savings ? `<div style="font-size:12px;color:#86efac" class="nums">Sparat: Idag ${s.savings.today_kr.toFixed(0)} ${esc(s.unit)} · Mån ${s.savings.month_kr.toFixed(0)} ${esc(s.unit)}</div>` : `<div style="font-size:11px;color:var(--muted)">Besparing dold i gästläge</div>`}
            </div>
            ${car ? `
            <div class="widget-card">
              <div class="widget-top">
                <div>
                  <div style="font-size:15px;font-weight:700">${esc(car.name)}</div>
                  <div style="font-size:12px;color:${car.charging ? '#22c55e' : 'var(--muted)'}">${car.charging ? `Laddar · ${car.power_kw.toFixed(1).replace('.', ',')} kW` : `Inkopplad · ${car.mode === 'manual' ? 'Manuell' : car.mode === 'hold' ? 'Pausad' : 'Auto'}`}</div>
                </div>
                <div class="nums" style="font-size:24px;font-weight:700">${car.soc} %</div>
              </div>
              ${winTxt ? `<div style="font-size:12px;color:var(--muted)" class="nums">Nästa laddning: ${winTxt}</div>` : ''}
              ${canCtrl ? `<div class="widget-actions"><button class="btn btn-primary" onclick="sendCarAction('start')">Ladda nu</button><button class="btn" onclick="sendCarAction('auto')">Auto</button></div>` : `<div style="font-size:11px;color:var(--muted)">Snabbknappar dolda i gästläge</div>`}
            </div>` : ''}
            <button class="btn" onclick="setPhoneView('webview')" style="margin-top:auto">Öppna EnergyWizard-appen</button>
          </div>`;
        return;
      }

      if (activeView === 'webview') {
        const tabs = [['hem','Hem'],['pris','Pris'],['bil','Elbil'],['batt','Batteri'],['plan','Plan']];
        let body = '';
        if (activeEwTab === 'hem') {
          body = `<div class="widget-card"><div style="font-size:12px;color:var(--muted)">Just nu</div><div style="font-size:15px;font-weight:600">${esc(s.summary || '')}</div><div class="flow-grid nums"><div class="flow-cell"><small>Sol</small><strong>${fmtW(s.flow.solar_w)}</strong></div><div class="flow-cell"><small>Hus</small><strong>${fmtW(s.flow.house_w)}</strong></div><div class="flow-cell"><small>Nät</small><strong>${fmtW(s.flow.grid_w)}</strong></div><div class="flow-cell"><small>EV</small><strong>${fmtW(s.flow.ev_w)}</strong></div></div></div><div class="widget-card"><div style="font-size:12px;color:var(--muted)">Husbatteri</div><div class="nums" style="font-size:22px;font-weight:700">${s.flow.battery_soc} %</div><div style="font-size:12px;color:var(--muted)">Effekt: ${fmtW(s.flow.battery_w)}</div></div>`;
        } else if (activeEwTab === 'bil' && car) {
          body = `<div class="widget-card"><div class="widget-top"><div><div style="font-size:16px;font-weight:700">${esc(car.name)}</div><div style="font-size:12px;color:var(--muted)">${car.charging ? 'Laddar 7,4 kW' : 'Klar vid laddbox · ' + esc(car.mode)}</div></div><div class="nums" style="font-size:24px;font-weight:700">${car.soc} %</div></div>${canCtrl ? `<div class="widget-actions"><button class="btn btn-primary" onclick="sendCarAction('start')">Ladda nu</button><button class="btn" onclick="sendCarAction('auto')">Auto</button></div><button class="btn" onclick="tryCarUnlock()">Lås upp bil (Biometri + /api/secure)</button>` : `<p class="muted">Gästläge: endast läsåtkomst.</p>`}</div>`;
        } else {
          body = `<div class="widget-card"><div style="font-size:15px;font-weight:700">${esc(tabs.find(t=>t[0]===activeEwTab)[1])}</div><p class="muted">Laddar din riktiga <span class="mono">ewapp</span> direkt i värdlåst WebView.</p><div class="nums" style="font-size:18px;font-weight:700">${s.price.now != null ? s.price.now.toFixed(2).replace('.', ',') : '–'} ${esc(s.unit)}/kWh</div></div>`;
        }
        root.innerHTML = `<div class="app-topbar"><span class="app-topbar-title">EnergyWizard · ${simNetwork === 'local' ? 'Hemma' : 'Fjärr'}</span><div style="display:flex;gap:6px"><button class="icon-btn" onclick="refreshAll()">↻</button><button class="icon-btn" onclick="setPhoneView('settings')">⚙</button></div></div><div class="screen-body">${body}</div><div class="bottom-tabs">${tabs.map(([id,l])=>`<button class="${activeEwTab===id?'active':''}" onclick="activeEwTab='${id}';renderPhone()">${l}</button>`).join('')}</div>`;
        return;
      }

      if (activeView === 'pairing') {
        root.innerHTML = `<div class="app-topbar"><span class="app-topbar-title">Para ihop enhet</span><button class="icon-btn" onclick="setPhoneView('webview')">Klar</button></div><div class="screen-body"><div class="widget-card"><div style="font-size:14px;font-weight:700">Skanna ewpair://v1</div><p class="muted">CameraX + ML Kit on-device. Token lagras krypterat i Android Keystore.</p></div><div class="widget-card"><div style="font-size:12px">• Fjärradress kräver alltid HTTPS</div><div style="font-size:12px">• HTTP tillåts bara på hemmanät (.local / privat IP)</div><div style="font-size:12px">• Token måste börja med <span class="mono">ewt_</span></div></div><button class="btn btn-primary" onclick="setPhoneView('webview')">Öppna parad server</button></div>`;
        return;
      }

      root.innerHTML = `<div class="app-topbar"><span class="app-topbar-title">Inställningar</span><button class="icon-btn" onclick="setPhoneView('webview')">Tillbaka</button></div><div class="screen-body"><div class="widget-card"><div style="font-size:13px;font-weight:700">Anslutning</div><div style="font-size:12px;color:var(--muted)">Aktiv: ${simNetwork === 'local' ? 'http://energywizard.local:8088' : 'https://hemma.example.se/m'}</div><div style="font-size:12px;color:var(--muted)">Roll: ${esc(s.role)}</div></div><div class="widget-card"><div class="widget-top" style="align-items:center"><div><div style="font-size:13px;font-weight:700">Biometrisk bekräftelse</div><div style="font-size:12px;color:var(--muted)">Fingeravtryck innan känsliga bilkommandon</div></div><button class="btn" style="min-height:36px" onclick="biometricEnabled=!biometricEnabled;renderPhone()">${biometricEnabled ? 'På' : 'Av'}</button></div></div><button class="btn" onclick="setPhoneView('home')">Visa hemskärms-widgets</button></div>`;
    }

    document.getElementById('clockTxt').textContent = new Date().toLocaleTimeString('sv-SE', { hour: '2-digit', minute: '2-digit' });
    refreshAll();
  </script>
</body>
</html>
"""


class PreviewHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send_json(self, payload, status=200):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _send_zip(self, data: bytes, filename: str):
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self):
        n = int(self.headers.get("Content-Length", "0") or 0)
        if n <= 0 or n > 65536:
            return {}
        try:
            return json.loads(self.rfile.read(n).decode("utf-8"))
        except Exception:
            return {}

    def _auth_token(self):
        raw = device_tokens.extract_bearer(self.headers.get("Authorization"))
        return device_tokens.verify_token(DB, raw, client_ip=self.client_address[0]) if raw else None

    def do_GET(self):
        parsed = urlparse(self.path)
        p = parsed.path

        if p in ("/", "/index.html"):
            demo_json = json.dumps({"owner": DEMO_OWNER_TOKEN, "guest": DEMO_GUEST_TOKEN})
            html_bytes = HTML_PAGE.replace("__DEMO_TOKENS_JSON__", demo_json).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.end_headers()
            self.wfile.write(html_bytes)
            return

        if p == "/download/energywizard-android.zip":
            self._send_zip(_zip_dir(ROOT / "android"), "energywizard-android.zip")
            return

        if p == "/download/energywizard-server-785.zip":
            self._send_zip(
                _zip_dir(ROOT, include_files=[
                    "contracts/widget-summary.schema.json",
                    "smartbox/device_tokens.py",
                    "smartbox/widget_summary.py",
                    "smartbox/qr_svg.py",
                    "docs/mobile-api-contract.md",
                    "docs/CLAUDE_PROMPT_785.md",
                    "tests/test_device_tokens.py",
                    "tests/test_widget_summary.py",
                    "tests/test_qr_svg.py",
                ]),
                "energywizard-server-785.zip",
            )
            return

        if p == "/api/mobile/ping":
            info = self._auth_token()
            if not info:
                self._send_json({"detail": "Inte inloggad"}, 401)
                return
            self._send_json({"ok": True, "role": info["role"], "user": info["user"], "version": "1.2.242-preview"})
            return

        if p == "/api/widget/summary":
            info = self._auth_token()
            if not info:
                self._send_json({"detail": "Inte inloggad"}, 401)
                return
            self._send_json(_current_summary(info["role"]))
            return

        if p == "/api/tokens":
            info = self._auth_token()
            if not info:
                self._send_json({"detail": "Inte inloggad"}, 401)
                return
            if info["role"] != "owner":
                self._send_json({"detail": "Det här kan bara administratören ändra"}, 403)
                return
            qs = parse_qs(parsed.query)
            inc = qs.get("include_revoked", ["false"])[0].lower() in ("1", "true")
            self._send_json({"ok": True, "tokens": device_tokens.list_tokens(DB, include_revoked=inc)})
            return

        self._send_json({"detail": "Hittades inte"}, 404)

    def do_POST(self):
        p = urlparse(self.path).path
        body = self._read_json()

        if p == "/api/preview/sim":
            with STATE_LOCK:
                pm = body.get("price_mode")
                if pm == "CHEAP":
                    SIM_STATE.update(price_mode="CHEAP", price_now=0.48)
                elif pm == "NORMAL":
                    SIM_STATE.update(price_mode="NORMAL", price_now=1.12)
                elif pm == "EXPENSIVE":
                    SIM_STATE.update(price_mode="EXPENSIVE", price_now=2.45)
                if body.get("network_mode") in ("local", "remote"):
                    SIM_STATE["network_mode"] = body["network_mode"]
                if body.get("toggle_lock"):
                    SIM_STATE["car_locked"] = not SIM_STATE["car_locked"]
            self._send_json({"ok": True})
            return

        if p == "/api/tokens":
            info = self._auth_token()
            if not info:
                self._send_json({"detail": "Inte inloggad"}, 401)
                return
            if info["role"] != "owner":
                self._send_json({"detail": "Det här kan bara administratören ändra"}, 403)
                return
            try:
                # Validera URL:er först så ogiltiga adresser inte lämnar oanvända tokens
                device_tokens.pairing_uri(
                    "ewt_validate_placeholder",
                    local_url=body.get("local_url", ""),
                    remote_url=body.get("remote_url", ""),
                )
                raw, meta = device_tokens.create_token(
                    DB, name=body.get("name", ""), role=body.get("role", "owner"),
                    created_by=info["user"], expires_days=body.get("expires_days", 365),
                )
                uri = device_tokens.pairing_uri(raw, local_url=body.get("local_url", ""), remote_url=body.get("remote_url", ""))
                svg = qr_svg.render_svg(uri, size_px=240)
            except ValueError as e:
                self._send_json({"detail": str(e)}, 400)
                return
            self._send_json({"ok": True, "token": raw, "meta": meta, "pairing_uri": uri, "qr_svg": svg})
            return

        if p.startswith("/api/car/") and p.endswith("/action"):
            info = self._auth_token()
            if not info:
                self._send_json({"detail": "Inte inloggad"}, 401)
                return
            if info["role"] == "guest":
                self._send_json({"detail": "Gästläge: du kan bara titta, inte ändra något"}, 403)
                return
            kind = body.get("kind")
            with STATE_LOCK:
                if kind == "start":
                    SIM_STATE.update(car_mode="manual", car_charging=True, car_power_kw=7.4)
                elif kind == "auto":
                    SIM_STATE.update(car_mode="auto", car_charging=False, car_power_kw=0.0)
                elif kind == "stop":
                    SIM_STATE.update(car_mode="hold", car_charging=False, car_power_kw=0.0)
                else:
                    self._send_json({"detail": "Okänd åtgärd"}, 400)
                    return
            self._send_json({"ok": True})
            return

        self._send_json({"detail": "Hittades inte"}, 404)

    def do_DELETE(self):
        p = urlparse(self.path).path
        if p.startswith("/api/tokens/"):
            info = self._auth_token()
            if not info:
                self._send_json({"detail": "Inte inloggad"}, 401)
                return
            if info["role"] != "owner":
                self._send_json({"detail": "Det här kan bara administratören ändra"}, 403)
                return
            tid = p.split("/api/tokens/", 1)[1]
            if not device_tokens.revoke_token(DB, tid, revoked_by=info["user"]):
                self._send_json({"detail": "Enhetstoken hittades inte"}, 404)
                return
            self._send_json({"ok": True, "id": tid})
            return
        self._send_json({"detail": "Hittades inte"}, 404)


class _ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def main():
    port = int(os.environ.get("PORT", "3000"))
    server = _ReusableHTTPServer(("0.0.0.0", port), PreviewHandler)
    print(f"EnergyWizard Android preview listening on http://0.0.0.0:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
