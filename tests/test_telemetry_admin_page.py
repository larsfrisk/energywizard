"""Telemetrisidan (/admin i insamlaren): själva sidan innehåller ingen data, och datavägarna bakom den är fortfarande låsta."""
import asyncio
import importlib.util
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
HTML = (ROOT / "telemetry-collector" / "admin.html").read_text(encoding="utf-8")


def _collector(monkeypatch, tmp_path, token="hemlig-nyckel-123"):
    monkeypatch.setenv("TELEMETRY_DB_PATH", str(tmp_path / "t.sqlite3"))
    if token:
        monkeypatch.setenv("STATS_TOKEN", token)
    else:
        monkeypatch.delenv("STATS_TOKEN", raising=False)
    spec = importlib.util.spec_from_file_location("collector_admin_page", ROOT / "telemetry-collector" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Req:
    def __init__(self, token=None, body=None, cookie=None, headers=None):
        self.headers = ({"X-Stats-Token": token} if token else {}) | (headers or {})
        self.cookies = {"ew_tele_s": cookie} if cookie else {}
        self.client = type("C", (), {"host": "10.0.0.5"})()
        self._body = body

    async def json(self):
        return self._body


def test_sidan_serveras_utan_nyckel_och_utan_data(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    asyncio.run(mod.ingest_drivers(Req(body={"house": "a" * 16, "version": "1.564", "drivers": ["battery:solax@Solax Gen2#X1"]})))
    r = asyncio.run(mod.admin_page())
    page = r.body.decode("utf-8")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store" and r.headers["content-type"].startswith("text/html")
    assert "Administratörsnyckel" in page
    assert "a" * 16 not in page and "Solax" not in page and "hemlig-nyckel-123" not in page       # ingen data eller nyckel i själva sidan


def test_datavägarna_bakom_sidan_kräver_fortfarande_nyckeln(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    for fn in (mod.stats, mod.error_groups):
        assert asyncio.run(fn(Req())).status_code == 403
        assert asyncio.run(fn(Req("fel"))).status_code == 403
    assert asyncio.run(mod.stats(Req("hemlig-nyckel-123")))["active"] == 0


def test_sidan_skickar_nyckeln_bara_som_header_till_samlaren_och_sparar_den_bara_i_fliken():
    assert 'headers: KEY ? { "X-Stats-Token": KEY } : {}' in HTML
    assert "sessionStorage" in HTML and "localStorage" not in HTML          # försvinner när fliken stängs
    assert "fetch(path" in HTML and not re.search(r"fetch\(\s*[\"']https?://", HTML)   # bara samma ursprung
    assert "?token=" not in HTML and "token=" not in re.sub(r'id="tok"', "", HTML)        # aldrig nyckeln i en adress
    assert not re.search(r"<script[^>]+src=", HTML)                          # inga externa skript
    assert 'name="robots" content="noindex' in HTML


def test_all_data_från_api_visas_via_esc():
    """Varje ${...} i en mall som bygger HTML och som kan innehålla text från samlaren (husnamn, fel, utdrag, referens) går genom esc()."""
    risky = re.findall(r"\$\{([^}]*)\}", HTML)
    allowed = ("esc(", "ago(", "bars(", "t(", "list.length", "D.houses.length", "l}", "k}", "n}", "Math.round", "L.map", "devs", "h.errors.map", "g.versions.map",
               "list.map", "d.", "cats", "k === tab", "bad ?", "old ?", "h.mine", "h.reinstalls", "live ?", "g.support ?", "h.ping_only", "TABS.map", "errHouses", "(h.reinstalls",
               # Funnelvyns lokalt byggda HTML (innehållet esc:as i raderna ovan, som devs/cats)
               "rows", "ended", "cmds", "silent")
    # Fält som aldrig innehåller fri text från samlaren: räknare och nycklar vi själva sätter
    safe_exact = {"k", "l", "n", "list.length", "D.houses.length", "errHouses", "g.houses", "g.reports", "x.parts", "h.reinstalls", "h.reinstalls > 1 ? \"er\" : \"\""}
    for expr in risky:
        e = expr.strip()
        if e in safe_exact or any(e.startswith(a) for a in allowed):
            continue
        raise AssertionError(f"oescapad data i mall: ${{{e}}}")


def test_inga_inline_händelser_med_data():
    assert "onclick=" not in HTML and "onerror=" not in HTML and "javascript:" not in HTML


# ---- inloggning med samma konton som webbgränssnittet -------------------------------------------------------------------------------------------

def _login(mod, monkeypatch, status, res, user="", pw="x", ip_headers=None):
    monkeypatch.setattr(mod, "_dash_login", lambda u, p, ip: (status, res))
    return asyncio.run(mod.admin_login(Req(body={"user": user, "password": pw}, headers=ip_headers)))


def _cookie_of(resp):
    import re
    m = re.search(r"ew_tele_s=([^;]+)", resp.headers["set-cookie"])
    return m.group(1)


def test_ägaren_loggar_in_och_kakan_ger_åtkomst_till_data(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    r = _login(mod, monkeypatch, 200, {"role": "owner", "user": "owner"})
    assert r.status_code == 200
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=strict" in sc and "path=/telemetry" in sc and "secure" not in sc      # Secure först bakom https
    ck = _cookie_of(r)
    assert asyncio.run(mod.stats(Req(cookie=ck)))["active"] == 0                 # kakan räcker, ingen nyckel
    assert asyncio.run(mod.admin_access(Req(cookie=ck)))["items"][0]["what"] == "login"   # inloggningen är loggad, med namn
    assert asyncio.run(mod.me(Req(cookie=ck))) == {"user": "owner"}
    assert asyncio.run(mod.stats(Req())).status_code == 403                    # utan nyckel eller kaka: nekas fortfarande


def test_secure_kaka_bakom_https_och_andra_konton_nekas(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    r = _login(mod, monkeypatch, 200, {"role": "owner", "user": "owner"}, ip_headers={"x-forwarded-proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()
    assert _login(mod, monkeypatch, 200, {"role": "family", "user": "elin"}).status_code == 403          # familjekonto: ingen telemetri
    assert _login(mod, monkeypatch, 200, {"role": "guest", "user": "gäst"}).status_code == 403
    monkeypatch.setattr(mod, "UI_USERS", {"flottkonto"})
    assert _login(mod, monkeypatch, 200, {"role": "family", "user": "flottkonto"}).status_code == 200      # uttryckligt tillåtet namn
    assert _login(mod, monkeypatch, 401, None).status_code == 401
    assert _login(mod, monkeypatch, 503, None).status_code == 503


def test_förfalskade_eller_utgångna_kakor_räknas_inte(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    good = mod.make_session("owner")
    body, _, sig = good.partition(".")
    assert mod.session_user(Req(cookie=good)) == "owner"
    assert mod.session_user(Req(cookie=body + "." + "0" * 64)) is None             # fel signatur
    assert mod.session_user(Req(cookie=good + "x")) is None
    assert mod.session_user(Req(cookie=body)) is None and mod.session_user(Req(cookie=".")) is None and mod.session_user(Req()) is None
    import base64
    forged = base64.urlsafe_b64encode(b"admin|99999999999").decode().rstrip("=")
    assert mod.session_user(Req(cookie=forged + "." + sig)) is None                # annan nyttolast med gammal signatur
    old = mod.make_session("owner", now=1_000_000.0)
    assert mod.session_user(Req(cookie=old)) is None                              # utgången
    assert mod.session_user(Req(cookie=old), now=1_000_100.0) == "owner"
    forged_req = Req(cookie=body + "." + "0" * 64)
    for fn in (mod.stats, mod.error_groups, mod.support, mod.admin_access):
        assert asyncio.run(fn(forged_req)).status_code == 403
    assert asyncio.run(mod.admin_access(Req(cookie="skräp"))).status_code == 403


def test_kaka_från_annan_hemlighet_gäller_inte(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    ck = mod.make_session("owner")
    monkeypatch.setenv("TELEMETRY_SESSION_SECRET", "en-helt-annan-hemlighet")
    assert mod.session_user(Req(cookie=ck)) is None
    monkeypatch.delenv("TELEMETRY_SESSION_SECRET")
    monkeypatch.delenv("STATS_TOKEN")
    assert mod._session_secret() is None                                           # ingen hemlighet: inga sessioner
    r = asyncio.run(mod.admin_login(Req(body={"user": "", "password": "x"})))
    assert r.status_code == 503


def test_för_många_felaktiga_inloggningar_ger_429_och_nyckeln_fungerar_ändå(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    for _ in range(mod.LOGIN_FAILS_PER_HOUR):
        assert _login(mod, monkeypatch, 401, None).status_code == 401
    assert _login(mod, monkeypatch, 200, {"role": "owner", "user": "owner"}).status_code == 429       # spärrad även med rätt lösenord
    assert asyncio.run(mod.stats(Req("hemlig-nyckel-123")))["active"] == 0                            # nyckeln påverkas inte


def test_inloggningen_skickar_vidare_till_webben_och_loggar_ut_tar_bort_kakan(monkeypatch, tmp_path):
    mod = _collector(monkeypatch, tmp_path)
    seen = {}
    monkeypatch.setattr(mod, "_dash_login", lambda u, p, ip: seen.update(u=u, p=p, ip=ip) or (200, {"role": "owner", "user": "owner"}))
    asyncio.run(mod.admin_login(Req(body={"user": " Admin ", "password": "lösen"}, headers={"x-forwarded-for": "1.2.3.4, 10.0.0.1"})))
    assert seen == {"u": "Admin", "p": "lösen", "ip": "1.2.3.4"}
    out = asyncio.run(mod.admin_logout())
    assert "ew_tele_s=" in out.headers["set-cookie"] and "max-age=0" in out.headers["set-cookie"].lower()


def test_sidan_har_kontoinloggning_och_lagrar_aldrig_lösenordet():
    assert 'id="usr"' in HTML and 'type="password"' in HTML and 'fetch("admin/login"' in HTML and 'fetch("admin/logout"' in HTML
    assert 'method: "POST"' in HTML and '$("#pwd").value = ""' in HTML              # lösenordsfältet töms direkt efter skickat
    assert "pwd" not in re.sub(r'#pwd|id="pwd"', "", HTML).replace("password", "")  # lösenordet används inte på andra ställen
    assert not re.search(r"(session|local)Storage\.setItem\([^)]*pwd", HTML)
