/* EnergyWizard wd2 — parallellt, pedagogiskt & levande gränssnitt mot samma live-API:er som wd. */
(function () {
  "use strict";

  const ANDROID_APK_URL = "https://github.com/murre87/energywizard-android/releases/latest/download/energywizard-android.apk";
  const ANDROID_RELEASES_URL = "https://github.com/murre87/energywizard-android/releases";

  const GLOSSARY = [
    { k: "Värmebatteri", t: "Ditt hus lagrar värme i golv, väggar och vatten. EnergyWizard värmer lite extra när elen är billig, så värmepumpen kan vila helt under dyra timmar utan att det känns kallt inne." },
    { k: "Peak Shaving", t: "Bevakar husets tre faser (L1/L2/L3) i realtid. Om ugn, spis och värmepump kör samtidigt stryper EnergyWizard tillfälligt elbilsladdaren så huvudsäkringen inte löser ut — och höjer direkt igen när lasten sjunker." },
    { k: "Effekttariff", t: "Många elnätsbolag tar betalt för dina högsta effekttoppar (kW) per månad. EnergyWizard sprider ut laddning och värme för att undvika dyra toppar." },
    { k: "HGW (Hetgasvärmare)", t: "Vissa värmepumpar (t.ex. Thermia) värmer tappvatten samtidigt som de värmer huset via hetgasen. EnergyWizard känner av när HGW arbetar och visar det här i realtid." },
    { k: "Skuggläge", t: "Kör hela planeringsmotorn utan att skicka styrkommandon till dina enheter. Perfekt för att se hur EnergyWizard hade styrt innan du slår på skarp drift." },
  ];

  let activeTab = "oversikt";
  let cakeRange = "today";
  let glossaryIdx = 0;
  let refreshTimer = null;
  let lastOverview = null;

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const num = (v, d = 1) => (v == null || Number.isNaN(Number(v)) ? "–" : Number(v).toFixed(d).replace(".", ","));
  const kw = (w) => (w == null ? "–" : `${(Number(w) / 1000).toFixed(1).replace(".", ",")} kW`);

  function toast(msg) {
    const t = document.getElementById("toast");
    t.textContent = msg;
    t.classList.add("on");
    clearTimeout(t._tm);
    t._tm = setTimeout(() => t.classList.remove("on"), 3000);
  }

  async function api(path, opts = {}) {
    const r = await fetch("../" + path, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    if (r.status === 401) { showLogin(); throw new Error("Inte inloggad"); }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.detail || data.error || `HTTP ${r.status}`);
    return data;
  }

  function showLogin() {
    document.getElementById("login").hidden = false;
    document.getElementById("shell").hidden = true;
    clearInterval(refreshTimer);
  }

  function showShell() {
    document.getElementById("login").hidden = true;
    document.getElementById("shell").hidden = false;
  }

  function applyTheme(t) {
    if (t === "light") document.documentElement.setAttribute("data-theme", "light");
    else document.documentElement.removeAttribute("data-theme");
    try { localStorage.setItem("ew_wd2_theme", t); } catch (e) {}
  }

  function setTab(id) {
    activeTab = id;
    document.querySelectorAll(".tab-btn").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === id)));
    renderTab();
  }

  async function renderTab() {
    if (activeTab === "oversikt") return renderOversikt();
    if (activeTab === "flode") return renderFlode();
    if (activeTab === "besparing") return renderBesparing();
    if (activeTab === "app") return renderApp();
  }

  // ==================== TAB 1: ÖVERSIKT ====================
  async function renderOversikt() {
    const main = document.getElementById("main");
    main.innerHTML = `<div class="card"><div class="note">Laddar live-data från huset…</div></div>`;
    const [ov, sav, jour, alerts, clock] = await Promise.all([
      api("api/overview").catch(() => null),
      api("api/savings").catch(() => null),
      api("api/control-journal?back=0").catch(() => null),
      api("api/control-alerts").catch(() => null),
      api("api/planclock").catch(() => null),
    ]);
    lastOverview = ov;
    if (!ov || !ov.ok) {
      main.innerHTML = `<div class="card"><h2>👋 Välkommen till EnergyWizard (wd2)</h2>
        <div class="note">${esc((ov && ov.error) || "Ingen mätdata ännu. Gå till klassiska vyn → Inställningar för att konfigurera huset.")}</div></div>`;
      return;
    }

    // Core purpose scoreboard: avg price paid vs market avg (today, fallback week)
    const pToday = sav && sav.ok && sav.periods && sav.periods.today && sav.periods.today.kwh > 0.2
      ? sav.periods.today
      : (sav && sav.ok && sav.periods && sav.periods.week && sav.periods.week.kwh > 0 ? sav.periods.week : null);
    const pLabel = pToday === (sav && sav.periods && sav.periods.today) ? "Ditt snittpris idag" : "Ditt snittpris (7 d)";
    let avgPriceHtml = `<div class="val">${num(ov.total_purchase_price, 2)} <span style="font-size:.75rem;font-weight:500">kr/kWh</span></div>
      <div class="sub note">Just nu (spot ${num(ov.price, 2)})</div>`;
    if (pToday && pToday.kwh > 0) {
      const yours = pToday.paid_kr / pToday.kwh;
      const mkt = (pToday.paid_kr + pToday.saved_kr) / pToday.kwh;
      const diffPct = mkt > 0 ? Math.round(((yours - mkt) / mkt) * 100) : 0;
      const good = diffPct <= 0;
      avgPriceHtml = `<div class="val">${num(yours, 2)} <span style="font-size:.75rem;font-weight:500">kr/kWh</span></div>
        <div class="sub" style="color:${good ? "var(--acc)" : "var(--bad)"}">${diffPct <= 0 ? "" : "+"}${diffPct} % mot snitt (${num(mkt, 2)})</div>`;
    }

    // Comfort receipt
    const inT = ov.indoor_temp, tgtT = ov.indoor_target;
    const diffT = inT != null && tgtT != null ? inT - tgtT : null;
    const comfortOk = diffT == null || diffT >= -0.6;
    const comfortSub = tgtT != null
      ? `Mål ${num(tgtT, 1)} °C · ${comfortOk ? "Hålls ✓" : "Värmer upp"}`
      : (ov.outdoor_temp != null ? `Ute ${num(ov.outdoor_temp, 1)} °C` : "Komfort aktiv");

    // Mode pill + why text
    const modeInfo = ov.mode === "CHEAP"
      ? { cls: "ok", txt: "🟢 Billig timme — laddar huset" }
      : ov.mode === "EXPENSIVE"
        ? { cls: "bad", txt: "🔴 Dyr pristopp — sparar el" }
        : { cls: "warn", txt: "⏸️ Mellanläge — balanserar" };
    const items = Array.isArray(ov.decision_items) ? ov.decision_items : [];
    const whyLine = items.length
      ? items.map((x) => typeof x === "string" ? x : [x.device || x.name, x.action || x.reason || x.text].filter(Boolean).join(": ")).filter(Boolean).slice(0, 3).join(" · ")
      : `Spotpris ${num(ov.price, 2)} kr/kWh (totalt ${num(ov.total_purchase_price, 2)} kr/kWh) · Ute ${num(ov.outdoor_temp, 1)} °C.`;

    // Control receipts ("Följer enheterna planen?")
    const devs = (jour && jour.devices) || [];
    const alertList = (alerts && alerts.alerts) || [];
    const allGood = devs.length > 0 && devs.every((d) => d.pct == null || d.pct >= 90) && !alertList.length;
    const ctrlSummary = alertList.length
      ? `${alertList.length} aktiv avvikelse ▲`
      : (devs.length ? (allGood ? `${devs.length} av ${devs.length} följer planen ✓` : "Kontrollera avvikelser nedan") : "Samlar dagens journal…");

    const showPromo = localStorage.getItem("ew_android_promo_dismissed") !== "1";

    main.innerHTML = `
      ${showPromo ? `<div class="card accent" id="wd2promo">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
          <div>
            <b>📱 EnergyWizard finns som Android-app</b>
            <div class="note" style="margin-top:3px">Följ huset i realtid och styr elbil &amp; värme i mobilen. Samma port som webbdashboarden.</div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button class="icobtn primary" id="wd2promoopen">Öppna fliken App</button>
            <button class="icobtn" id="wd2promodismiss">Visa inte igen</button>
          </div>
        </div>
      </div>` : ""}

      ${alertList.map((a) => `<div class="card warn">
        <b>⚠️ ${esc(a.device)}: ${esc(a.title)}</b>
        <div class="note" style="margin-top:4px">${esc(a.text)} ${a.hint ? "· " + esc(a.hint) : ""}</div>
      </div>`).join("")}

      <div class="card">
        <div class="hero-top">
          <div class="hero-copy">
            <span class="pill ${modeInfo.cls}">${modeInfo.txt}</span>
            <h1 class="hero-title">${esc(ov.decision || "Styr huset efter elpriset")}</h1>
            <div class="note">${esc(whyLine)}</div>
          </div>
          <div class="scoreboard">
            <div class="score-tile">
              <div class="lbl">${pLabel}</div>
              ${avgPriceHtml}
            </div>
            <div class="score-tile">
              <div class="lbl">Komfortkvitto</div>
              <div class="val">${inT != null ? num(inT, 1) + " °C" : "–"}</div>
              <div class="sub" style="color:${comfortOk ? "var(--acc)" : "var(--warn)"}">${comfortSub}</div>
            </div>
          </div>
        </div>

        <div class="ctrl-strip">
          <div class="ctrl-head">
            <span class="note" style="font-weight:700;text-transform:uppercase;letter-spacing:.04em;font-size:.74rem">Följer enheterna planen idag? (klicka för kvitto)</span>
            <span style="font-size:.82rem;font-weight:700;color:${alertList.length ? "var(--warn)" : "var(--acc)"}">${esc(ctrlSummary)}</span>
          </div>
          <div class="ctrl-grid" id="ctrlgrid">
            ${devs.length ? devs.map((d, i) => {
              const ok = d.pct == null || d.pct >= 95;
              const warn = d.pct != null && d.pct < 95 && d.pct >= 80;
              const col = ok ? "var(--acc)" : warn ? "var(--warn)" : "var(--bad)";
              const st = ok ? "Följer planen ✓" : warn ? "Mindre avvikelse ▲" : "Avviker !";
              return `<button class="ctrl-chip" data-di="${i}">
                <div class="row"><span>${esc(d.device)}</span><span style="color:${col}">${d.pct == null ? "–" : d.pct + " %"}</span></div>
                <div class="meta" style="color:${col}">${st} · ${d.minutes || 0} min kontrollerat</div>
              </button>`;
            }).join("") : `<div class="note">Journalen fylls varje minut när EnergyWizard styr aktivt (inte i skuggläge).</div>`}
          </div>
          <div id="ctrlreceipt" class="receipt-box" hidden></div>
        </div>
      </div>

      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px">
          <div>
            <h2>🌇 Planen kommande 24 timmar</h2>
            <div class="note">Dra längs planen för att se elpris, laddning och värmestyrning timme för timme.</div>
          </div>
          <button class="icobtn" id="gotoflode">⚡ Öppna levande flöde →</button>
        </div>
        <div id="wd2plan"></div>
      </div>
      <div class="note">Senast mätt: ${esc(String(ov.sthlm_time || "").slice(0, 16))}</div>
    `;

    if (showPromo) {
      document.getElementById("wd2promoopen").onclick = () => setTab("app");
      document.getElementById("wd2promodismiss").onclick = () => {
        localStorage.setItem("ew_android_promo_dismissed", "1");
        document.getElementById("wd2promo").remove();
      };
    }
    document.getElementById("gotoflode").onclick = () => setTab("flode");

    document.querySelectorAll("#ctrlgrid [data-di]").forEach((btn) => {
      btn.onclick = () => {
        const d = devs[Number(btn.dataset.di)];
        const box = document.getElementById("ctrlreceipt");
        box.hidden = false;
        const list = (d.deviations || []).slice(0, 5).map((v) =>
          `<div style="padding:4px 0;border-top:1px solid var(--line)"><b>${esc(String(v.start || "").slice(11, 16))}–${esc(String(v.end || "").slice(11, 16))}</b>: ${esc(v.note || "Avvikelse")}${v.ordered ? ` <span class="note">(beställt ${esc(v.ordered)}, blev ${esc(v.actual)})</span>` : ""}</div>`
        ).join("");
        box.innerHTML = `<div style="font-weight:700;margin-bottom:4px">Kvitto: ${esc(d.device)} (${d.pct == null ? "–" : d.pct + " %"} följsamhet idag)</div>
          <div class="note">${d.minutes || 0} kontrollerade minuter${d.deviation_minutes ? `, ${d.deviation_minutes} min avvikelse` : " — inga avvikelser idag ✓"}</div>${list}`;
      };
    });

    if (clock && clock.ok && window.EWPlanView) {
      window.EWPlanView.mount(document.getElementById("wd2plan"), clock, { lang: "sv" });
    } else if (clock && clock.ok && window.EWPlanClock) {
      window.EWPlanClock.mount(document.getElementById("wd2plan"), clock, { lang: "sv" });
    }
  }

  // ==================== TAB 2: FLÖDE & SÄKRING ====================
  async function renderFlode() {
    const main = document.getElementById("main");
    main.innerHTML = `<div class="card"><div class="note">Laddar energiflöde, värmebatteri och huvudsäkring…</div></div>`;
    const [flow, ov, cons] = await Promise.all([
      api("api/flow").catch(() => null),
      api("api/overview").catch(() => null),
      api("api/consumption").catch(() => null),
    ]);
    lastOverview = ov || lastOverview;

    const nodes = (flow && flow.nodes) || [];
    const houseW = flow && flow.house_w != null ? flow.house_w : (ov && ov.net_power_w);
    const hb = ov && ov.heat_battery;
    const pump = (ov && ov.pump) || {};
    const hgwOn = pump.hgw_running === 1 || pump.hgw_running === true;

    const fuseLimit = (cons && cons.fuse_size_a) || 20;
    const phases = cons && cons.ok ? [cons.avg_w_l1, cons.avg_w_l2, cons.avg_w_l3] : [null, null, null];
    const peakActive = Boolean(cons && cons.peak_shaving_active);

    main.innerHTML = `
      <div class="grid-flow">
        <div class="card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
            <div>
              <h2>⚡ Levande energiflöde</h2>
              <div class="note">Glödande ström + partikelfart efter effekt · helt stilla under 50 W · klicka på en nod för förklaring.</div>
            </div>
            <span class="pill ok">Huset ${kw(houseW)}</span>
          </div>
          <div style="margin-top:10px;overflow-x:auto">
            <svg id="wd2flowsvg" viewBox="0 0 560 330" style="width:100%;max-width:560px;display:block;margin:0 auto" role="img" aria-label="Levande energiflöde"></svg>
          </div>
          <div id="wd2nodedetail" class="receipt-box" style="margin-top:10px">
            <b>👆 Klicka på valfri nod</b> <span class="note">för att se aktuella mätvärden och hur EnergyWizard styr den.</span>
          </div>
        </div>

        <div style="display:grid;gap:16px;align-content:start">
          <div class="card">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
              <h2>🔥 Värmebatteri &amp; Värmepump</h2>
              <span class="pill ${hgwOn ? "ok" : ""}">${hgwOn ? "HGW aktiv" : (pump.compressor_running ? "Kompressor på" : "Vilar")}</span>
            </div>
            <div class="hb-wrap">
              <div class="hb-tank">
                <div class="hb-fill ${ov && ov.mode === "EXPENSIVE" ? "drain" : ""}" style="height:${hb && hb.pct != null ? Math.max(8, Math.min(100, hb.pct)) : 50}%"></div>
                ${ov && ov.mode === "CHEAP" ? `<div class="hb-wave heat-wave" style="bottom:${hb && hb.pct != null ? Math.min(82, hb.pct) : 45}%">〰️</div>` : ""}
              </div>
              <div style="display:grid;gap:4px">
                <div style="font-size:1.25rem;font-weight:800">${hb && hb.pct != null ? Math.round(hb.pct) + " % laddat" : (ov && ov.indoor_temp != null ? num(ov.indoor_temp, 1) + " °C inne" : "–")}</div>
                <div style="font-size:.86rem;font-weight:600">${esc((hb && hb.label) || (ov && ov.mode === "CHEAP" ? "Laddar huset vid billig el" : ov && ov.mode === "EXPENSIVE" ? "Flyter på lagrad värme" : "Stabil drift"))}</div>
                <div class="note">
                  ${pump.forward_temp != null ? `Framledning ${num(pump.forward_temp, 1)} °C` : ""}
                  ${pump.return_temp != null ? ` · Retur ${num(pump.return_temp, 1)} °C` : ""}
                  ${ov && ov.water_temp != null ? ` · VV ${num(ov.water_temp, 1)} °C` : ""}
                  ${pump.cop_1h != null || pump.cop_est != null ? ` · COP ${num(pump.cop_1h ?? pump.cop_est, 1)}` : ""}
                </div>
              </div>
            </div>
          </div>

          <div class="card ${peakActive ? "warn" : ""}">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px">
              <h2>🛡️ Huvudsäkring (${num(fuseLimit, 0)} A)</h2>
              <span class="pill ${peakActive ? "warn" : "ok"}">${peakActive ? "Peak Shaving aktiv ▲" : "Lugnt ✓"}</span>
            </div>
            ${phases.map((a, idx) => {
              const pct = a != null ? Math.min(100, Math.round((Math.abs(a) / fuseLimit) * 100)) : 0;
              const col = pct >= 92 ? "var(--bad)" : pct >= 80 ? "var(--warn)" : "var(--acc)";
              return `<div class="fuse-row">
                <div class="fuse-head"><span>Fas L${idx + 1}</span><b>${a != null ? num(a, 1) + " A" : "–"} / ${num(fuseLimit, 0)} A (${pct} %)</b></div>
                <div class="fuse-track"><div class="fuse-bar" style="width:${pct}%;background:${col}"></div></div>
              </div>`;
            }).join("")}
            <div class="note" style="margin-top:10px">
              ${peakActive
                ? "Peak Shaving stryper just nu elbilsladdningen automatiskt så huvudsäkringen inte löser ut."
                : "Gott om marginal på alla tre faser — Peak Shaving bevakar i bakgrunden."}
            </div>
          </div>
        </div>
      </div>
    `;

    drawLiveFlowSvg(document.getElementById("wd2flowsvg"), nodes, houseW);
  }

  function drawLiveFlowSvg(svg, nodes, houseW) {
    if (!svg) return;
    const cx = 280, cy = 165;
    const list = nodes.length ? nodes : [
      { key: "grid", name: "Elnät", icon: "🔌", w: lastOverview ? lastOverview.net_power_w || 0 : 0 },
      { key: "solar", name: "Sol", icon: "☀️", w: lastOverview ? lastOverview.pv_power_w || 0 : 0 },
    ];
    // Place nodes evenly around house
    const r = 132;
    const placed = list.map((n, i) => {
      const ang = (-Math.PI * 0.78) + (i * (2 * Math.PI) / list.length);
      return { ...n, x: cx + Math.cos(ang) * r * 1.25, y: cy + Math.sin(ang) * r * 0.85 };
    });

    const colorFor = (n) => {
      const k = String(n.key || "").toLowerCase();
      if (k.includes("solar") || k.includes("pv")) return "var(--warn)";
      if (k.includes("heat") || k.includes("pump") || k.includes("spa")) return "var(--heat)";
      if (k.includes("ev") || k.includes("car") || k.includes("bat")) return "var(--acc)";
      return (n.w || 0) < 0 ? "var(--acc)" : "var(--acc2)";
    };
    const inwardFor = (n) => {
      const k = String(n.key || "").toLowerCase();
      const w = Number(n.w || 0);
      if (k.includes("solar") || k.includes("pv")) return true;
      if (k.includes("grid") || k.includes("net")) return w > 0;
      if (k.includes("bat")) return w < 0; // discharge goes into house
      return false; // loads flow out from house
    };

    let defs = `<defs><filter id="wd2glow" x="-30%" y="-30%" width="160%" height="160%">
      <feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter></defs>`;
    let edges = "", particles = "", circles = "";

    placed.forEach((n, idx) => {
      const wVal = Math.abs(Number(n.w || 0));
      const active = wVal >= 50; // < 50 W = completely still
      const col = colorFor(n);
      const inward = inwardFor(n);
      const eid = `wd2e${idx}`;
      const mx = (cx + n.x) / 2, my = (cy + n.y) / 2 - 12;
      const d = `M ${n.x.toFixed(1)} ${n.y.toFixed(1)} Q ${mx.toFixed(1)} ${my.toFixed(1)} ${cx} ${cy}`;

      edges += `<path id="${eid}" d="${d}" fill="none" stroke="var(--line)" stroke-width="3" stroke-linecap="round"/>`;
      if (active) {
        const kwVal = wVal / 1000;
        const dur = Math.max(0.55, 2.2 - Math.min(1.5, kwVal * 0.22)).toFixed(2);
        edges += `<path d="${d}" fill="none" stroke="${col}" stroke-width="3.2" stroke-linecap="round" filter="url(#wd2glow)" class="${inward ? "flow-beam-in" : "flow-beam-out"}" style="--dur:${dur}s;opacity:.85"/>`;
        const cnt = Math.min(4, Math.max(1, Math.ceil(kwVal / 2.2)));
        for (let j = 0; j < cnt; j++) {
          const pDur = (parseFloat(dur) * 1.45).toFixed(2);
          const begin = (-j * parseFloat(pDur) / cnt).toFixed(2);
          particles += `<circle r="${(3.1 + Math.min(1.5, kwVal / 4)).toFixed(1)}" fill="${col}" filter="url(#wd2glow)">
            <animateMotion dur="${pDur}s" begin="${begin}s" repeatCount="indefinite" keyPoints="${inward ? "0;1" : "1;0"}" keyTimes="0;1" calcMode="linear">
              <mpath href="#${eid}"/>
            </animateMotion>
          </circle>`;
        }
      }

      circles += `<g class="node-hit" data-ni="${idx}" transform="translate(${n.x.toFixed(1)},${n.y.toFixed(1)})">
        ${active ? `<circle r="34" fill="none" stroke="${col}" stroke-width="2" class="node-pulse"/>` : ""}
        <circle r="34" fill="var(--bg)" stroke="${active ? col : "var(--line)"}" stroke-width="2"/>
        <text y="-7" text-anchor="middle" font-size="16">${esc(n.icon || "⚡")}</text>
        <text y="10" text-anchor="middle" font-size="12" font-weight="700" fill="var(--txt)">${kw(n.w)}</text>
        <text y="24" text-anchor="middle" font-size="11" fill="var(--mut)">${esc(String(n.name || n.key || "").slice(0, 12))}</text>
      </g>`;
    });

    const center = `<g class="node-hit" data-ni="house" transform="translate(${cx},${cy})">
      <circle r="44" fill="var(--bg)" stroke="var(--acc)" stroke-width="2.5"/>
      <text y="-10" text-anchor="middle" font-size="20">🏠</text>
      <text y="10" text-anchor="middle" font-size="13" font-weight="800" fill="var(--txt)">${kw(houseW)}</text>
      <text y="26" text-anchor="middle" font-size="12" fill="var(--mut)">Huset</text>
    </g>`;

    svg.innerHTML = defs + edges + particles + circles + center;
    svg.querySelectorAll("[data-ni]").forEach((g) => {
      g.onclick = () => {
        const box = document.getElementById("wd2nodedetail");
        if (g.dataset.ni === "house") {
          box.innerHTML = `<b>🏠 Huset:</b> Total effekt ${kw(houseW)}. ${lastOverview ? esc(lastOverview.decision || "") : ""}`;
          return;
        }
        const n = placed[Number(g.dataset.ni)];
        const active = Math.abs(Number(n.w || 0)) >= 50;
        box.innerHTML = `<b>${esc(n.icon || "⚡")} ${esc(n.name || n.key)}:</b> ${kw(n.w)} ${n.sub ? "· " + esc(n.sub) : ""} · <span class="note">${active ? "Aktiv just nu." : "Vilar (< 50 W) — väntar på nästa planerade pass."}</span>`;
      };
    });
  }

  // ==================== TAB 3: BESPARING & FÖRSTÅELSE ====================
  async function renderBesparing() {
    const main = document.getElementById("main");
    main.innerHTML = `<div class="card"><div class="note">Laddar energikaka och besparing…</div></div>`;
    const [eh, sav] = await Promise.all([
      api("api/energyhistory?range=24h").catch(() => null),
      api("api/savings").catch(() => null),
    ]);

    const days = (sav && sav.ok && Array.isArray(sav.days) ? sav.days : []).slice(-7);
    const pWeek = sav && sav.ok && sav.periods ? (sav.periods.week || sav.periods.today) : null;

    main.innerHTML = `
      <div class="grid-2">
        <div class="card">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
            <h2>🥧 Var kom husets el ifrån?</h2>
            <div class="seg" id="cakeseg">
              <button data-r="today" class="${cakeRange === "today" ? "on" : ""}">Idag</button>
              <button data-r="7d" class="${cakeRange === "7d" ? "on" : ""}">7 dagar</button>
              <button data-r="30d" class="${cakeRange === "30d" ? "on" : ""}">30 dagar</button>
            </div>
          </div>
          <div id="cakebody"></div>
        </div>

        <div class="card">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px">
            <div>
              <h2>💰 Besparing mot jämnt uttag</h2>
              <div class="note">Jämfört med elområdets snittpris utan styrning.</div>
            </div>
            ${pWeek && pWeek.saved_kr != null ? `<div style="text-align:right">
              <div style="font-size:1.45rem;font-weight:800;color:${pWeek.saved_kr >= 0 ? "var(--acc)" : "var(--bad)"}">${pWeek.saved_kr >= 0 ? "+" : "−"}${Math.abs(pWeek.saved_kr).toFixed(0)} kr</div>
              <div class="note">Senaste 7 dagarna${pWeek.pct != null ? ` (${pWeek.pct > 0 ? "+" : ""}${pWeek.pct.toFixed(0)} %)` : ""}</div>
            </div>` : ""}
          </div>
          <div class="spark-grid" id="wd2spark"></div>
          <div class="note" id="wd2sparktip" style="margin-top:8px">Klicka på en dagstapel för att se exakt snittpris.</div>
        </div>
      </div>

      <div class="card">
        <h2>🎓 Begripliga ?-förklaringar</h2>
        <div class="note">Klicka på ett begrepp för att se hur EnergyWizard använder det i ditt hus.</div>
        <div class="chip-row" id="wd2glosschips"></div>
        <div class="receipt-box" id="wd2glossbox"></div>
      </div>
    `;

    const drawCake = () => {
      const t = eh && eh.totals ? eh.totals[cakeRange] : null;
      const body = document.getElementById("cakebody");
      if (!t || !t.used_kwh) {
        body.innerHTML = `<div class="note" style="margin-top:12px">Ingen energidata för den valda perioden ännu.</div>`;
        return;
      }
      const bought = Math.max(0, t.bought_kwh || 0);
      const used = Math.max(0.01, t.used_kwh || 0);
      const own = Math.max(0, used - bought);
      const pct = Math.min(100, Math.round((own / used) * 100));
      const circ = 2 * Math.PI * 58;
      body.innerHTML = `<div class="cake-wrap">
        <svg viewBox="0 0 160 160" style="width:142px;height:142px;flex-shrink:0" role="img" aria-label="Energikaka">
          <circle cx="80" cy="80" r="58" fill="none" stroke="var(--line)" stroke-width="22"/>
          <circle cx="80" cy="80" r="58" fill="none" stroke="var(--acc)" stroke-width="22"
            stroke-dasharray="${((pct / 100) * circ).toFixed(1)} ${circ.toFixed(1)}" transform="rotate(-90 80 80)"/>
          <text x="80" y="76" text-anchor="middle" font-size="22" font-weight="800" fill="var(--txt)">${pct} %</text>
          <text x="80" y="94" text-anchor="middle" font-size="12" fill="var(--mut)">egen el</text>
        </svg>
        <div class="cake-list">
          <div class="cake-row"><span>☀️ Egen sol &amp; batteri</span><b>${num(own, 1)} kWh</b></div>
          <div class="cake-row"><span>🔌 Köpt från elnätet</span><b>${num(bought, 1)} kWh</b></div>
          <div class="cake-row"><span>🏠 Total förbrukning</span><b>${num(used, 1)} kWh</b></div>
          <div class="cake-row"><span>⚡ Sålt överskott</span><b style="color:var(--acc)">+${num(t.sold_kwh || 0, 1)} kWh</b></div>
        </div>
      </div>`;
    };
    drawCake();
    document.querySelectorAll("#cakeseg button").forEach((b) => {
      b.onclick = () => {
        cakeRange = b.dataset.r;
        document.querySelectorAll("#cakeseg button").forEach((x) => x.classList.toggle("on", x.dataset.r === cakeRange));
        drawCake();
      };
    });

    // Sparkline
    const sp = document.getElementById("wd2spark");
    if (days.length) {
      const maxAbs = Math.max(1, ...days.map((d) => Math.abs(d.saved_kr || 0)));
      sp.innerHTML = days.map((d, i) => {
        const s = Number(d.saved_kr || 0);
        const h = Math.max(10, Math.round((Math.abs(s) / maxAbs) * 76));
        const col = s >= 0 ? "var(--acc)" : "var(--bad)";
        return `<button class="spark-col" data-si="${i}">
          <span style="font-size:.74rem;font-weight:700;color:${col}">${s >= 0 ? "+" : "−"}${Math.abs(s).toFixed(0)}</span>
          <div class="spark-bar" style="height:${h}px;background:${col}"></div>
          <span class="note" style="font-size:.72rem">${esc(String(d.day || "").slice(5))}</span>
        </button>`;
      }).join("");
      sp.querySelectorAll("[data-si]").forEach((b) => {
        b.onclick = () => {
          const d = days[Number(b.dataset.si)];
          const yours = d.kwh > 0 ? d.paid_kr / d.kwh : null;
          const mkt = d.kwh > 0 ? (d.paid_kr + d.saved_kr) / d.kwh : null;
          document.getElementById("wd2sparktip").innerHTML = `<b>${esc(d.day)}:</b> ${d.saved_kr >= 0 ? "+" : "−"}${Math.abs(d.saved_kr || 0).toFixed(0)} kr (${num(d.kwh, 1)} kWh${yours != null ? ` · ditt snitt ${num(yours, 2)} mot marknad ${num(mkt, 2)} kr/kWh` : ""}).`;
        };
      });
    } else {
      sp.innerHTML = `<div class="note" style="grid-column:1/-1">Ingen daglig besparingshistorik ännu.</div>`;
    }

    // Glossary
    const drawGloss = () => {
      const wrap = document.getElementById("wd2glosschips");
      wrap.innerHTML = GLOSSARY.map((g, i) =>
        `<button class="icobtn ${i === glossaryIdx ? "primary" : ""}" data-gi="${i}">? ${esc(g.k)}</button>`
      ).join("");
      wrap.querySelectorAll("[data-gi]").forEach((b) => {
        b.onclick = () => { glossaryIdx = Number(b.dataset.gi); drawGloss(); };
      });
      document.getElementById("wd2glossbox").innerHTML = `<b>${esc(GLOSSARY[glossaryIdx].k)}:</b> ${esc(GLOSSARY[glossaryIdx].t)}`;
    };
    drawGloss();
  }

  // ==================== TAB 4: APP ====================
  async function renderApp() {
    const main = document.getElementById("main");
    const mobileUrl = new URL("../mobile", window.location.href).href.replace(/\/$/, "");
    const activePort = window.location.port || (window.location.protocol === "https:" ? "443" : "8503");
    main.innerHTML = `
      <div class="card">
        <h2>📱 EnergyWizard för Android</h2>
        <div class="note" style="margin-top:4px">Följ husets elflöde i realtid, styr elbil, värmepump och spabad med automatisk växling mellan hemma-WiFi och 4G/5G.</div>
        <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:12px">
          <a class="icobtn primary" href="${ANDROID_APK_URL}" target="_blank" rel="noopener">⬇️ Ladda ner senaste APK</a>
          <a class="icobtn" href="${ANDROID_RELEASES_URL}" target="_blank" rel="noopener">Alla versioner på GitHub</a>
          <a class="icobtn" href="../mobile/">🌐 Öppna mobilvyn i webbläsaren</a>
        </div>
      </div>

      <div class="card">
        <h2>🌐 Komma åt appen utanför hemma-WiFi</h2>
        <div class="note" style="margin-top:6px">
          På hemma-WiFi fungerar appen direkt. För att appen ska fungera även när du är borta (4G/5G) behöver du <b>öppna samma port som för webbdashboarden</b>:
          <ul style="margin:8px 0 0 18px;padding:0">
            <li><b>Port 8503</b> (webbdashboarden), eller <b>port 443 (HTTPS)</b> om du kör en reverse proxy framför port 8503.</li>
            <li><b>Ingen separat port 8502 behövs</b> — appen går in på samma port under <code>/mobile</code> (just nu: <code>${esc(mobileUrl)}</code>, port <code>${esc(activePort)}</code>).</li>
          </ul>
        </div>
      </div>

      <div class="card" id="wd2paircard" hidden>
        <h2>🔗 Para Android-app</h2>
        <div class="note">Skapa en QR-kod och skanna med EnergyWizard-appen på telefonen.</div>
        <div class="field-grid">
          <label>Enhetsnamn<input id="wd2pname" type="text" maxlength="80" placeholder="Min Android"></label>
          <label>Roll
            <select id="wd2prole">
              <option value="owner">Ägare</option>
              <option value="family">Familj</option>
              <option value="guest">Gäst</option>
            </select>
          </label>
          <label>Extern adress (HTTPS)<input id="wd2premote" type="url" placeholder="https://din-adress.se/mobile"></label>
          <label>Lokal adress (valfri)<input id="wd2plocal" type="url" placeholder="http://energywizard.local:8503/mobile"></label>
          <div><button class="icobtn primary" id="wd2pbtn">Skapa QR-kod</button></div>
        </div>
        <div id="wd2presult" style="margin-top:14px"></div>
        <div id="wd2plist" style="margin-top:14px"></div>
      </div>
    `;

    try {
      const tokens = (await api("api/tokens")).tokens || [];
      const card = document.getElementById("wd2paircard");
      card.hidden = false;
      if (window.location.protocol === "https:") document.getElementById("wd2premote").value = mobileUrl;
      else document.getElementById("wd2plocal").value = mobileUrl;

      const renderList = (list) => {
        const box = document.getElementById("wd2plist");
        if (!list.length) { box.innerHTML = `<div class="note">Inga parade enheter än.</div>`; return; }
        box.innerHTML = `<div style="font-weight:700;margin-bottom:6px">Parade enheter</div>` + list.map((t) =>
          `<div style="display:flex;justify-content:space-between;align-items:center;gap:10px;padding:6px 0;border-top:1px solid var(--line)">
            <div><b>${esc(t.name)}</b> <span class="note">${esc(t.role)} · ${esc(t.prefix)}…</span></div>
            <button class="icobtn" data-rev="${esc(t.id)}">Återkalla</button>
          </div>`
        ).join("");
        box.querySelectorAll("[data-rev]").forEach((b) => {
          b.onclick = async () => {
            try {
              await api(`api/tokens/${encodeURIComponent(b.dataset.rev)}`, { method: "DELETE" });
              toast("Enhetstoken återkallad");
              renderList((await api("api/tokens")).tokens || []);
            } catch (e) { toast("⚠️ " + e.message); }
          };
        });
      };
      renderList(tokens);

      document.getElementById("wd2pbtn").onclick = async () => {
        const name = document.getElementById("wd2pname").value.trim();
        if (!name) { toast("⚠️ Ange ett enhetsnamn"); return; }
        try {
          const res = await api("api/tokens", { method: "POST", body: JSON.stringify({
            name,
            role: document.getElementById("wd2prole").value,
            remote_url: document.getElementById("wd2premote").value.trim(),
            local_url: document.getElementById("wd2plocal").value.trim(),
          }) });
          const box = document.getElementById("wd2presult");
          box.innerHTML = `<div id="wd2pqr" style="display:inline-block;padding:12px;background:#fff;border-radius:12px"></div>
            <div class="note" style="margin-top:8px"><b>Visas bara en gång</b> – skanna nu med Android-appen.</div>
            <button class="icobtn" id="wd2pcopy" style="margin-top:8px">Kopiera parningslänk</button>`;
          const svgDoc = new DOMParser().parseFromString(res.qr_svg, "image/svg+xml");
          document.getElementById("wd2pqr").appendChild(document.importNode(svgDoc.documentElement, true));
          document.getElementById("wd2pcopy").onclick = async () => {
            try { await navigator.clipboard.writeText(res.pairing_uri); toast("Parningslänken kopierad"); }
            catch (e) { toast("⚠️ Kunde inte kopiera"); }
          };
          renderList((await api("api/tokens")).tokens || []);
        } catch (e) { toast("⚠️ " + e.message); }
      };
    } catch (e) {
      // Icke-ägare: parningskortet förblir dolt
    }
  }

  // ==================== BOOT ====================
  async function boot() {
    applyTheme(localStorage.getItem("ew_wd2_theme") || "dark");
    document.getElementById("themebtn").onclick = () => {
      const next = document.documentElement.getAttribute("data-theme") === "light" ? "dark" : "light";
      applyTheme(next);
    };
    document.querySelectorAll(".tab-btn").forEach((b) => { b.onclick = () => setTab(b.dataset.tab); });
    document.getElementById("logoutbtn").onclick = async () => {
      await fetch("../api/logout", { method: "POST", credentials: "same-origin" }).catch(() => {});
      showLogin();
    };
    document.getElementById("loginform").onsubmit = async (e) => {
      e.preventDefault();
      document.getElementById("loginerr").textContent = "";
      try {
        await api("api/login", { method: "POST", body: JSON.stringify({
          user: document.getElementById("user").value.trim(),
          password: document.getElementById("pw").value,
        }) });
        await startApp();
      } catch (err) {
        document.getElementById("loginerr").textContent = err.message || "Inloggning misslyckades";
      }
    };
    await startApp();
  }

  async function startApp() {
    try {
      await api("api/me");
      showShell();
      await renderTab();
      clearInterval(refreshTimer);
      refreshTimer = setInterval(() => {
        if (!document.hidden && (activeTab === "oversikt" || activeTab === "flode")) renderTab();
      }, 30000);
    } catch (e) {
      showLogin();
    }
  }

  boot();
})();
