# Implementeringsguide för #785: Mobil-API, Enhetstokens & QR-parning i `/wd/`

Den här guiden är skriven direkt mot aktuell `main`-branch i `murre87/energywizard` så att den nya fristående Android-appen (`murre87/energywizard-android`, `#786`) kan skanna QR-kod från `/wd/` → **Inställningar** och koppla upp sig direkt mot `/m` (`ewapp`).

## Färdiga filer inkluderade i ZIP-paketet

Kopiera in dessa filer i roten av `murre87/energywizard`:

- `smartbox/device_tokens.py` — SHA-256-hashade enhetstokens (`ewt_...`) med roller (`owner`/`family`/`guest`), utgångsdatum, återkallning och `ewpair://v1`-URI.
- `smartbox/widget_summary.py` — kompakt sammanfattning för `/api/widget/summary` som återanvänder `read_services`.
- `smartbox/qr_svg.py` — nollberoende ren Python-QR-generator (ISO/IEC 18004, ECC-M) som ritar SVG helt lokalt på servern (ingen ny pip-dependency och ingen extern QR-tjänst som kan se råtoken).
- `contracts/widget-summary.schema.json` — strikt JSON Schema v1 (`x-api-version: "1.0.0"`).
- `docs/mobile-api-contract.md` — fullständig API- och parningsspecifikation.
- `tests/test_device_tokens.py`, `tests/test_widget_summary.py`, `tests/test_qr_svg.py` — enhetstester.

> **Viktigt:** Ändra INTE något under `smartbox/drivers/` (`scripts/sync_drivers.py --check` måste förbli grön).

---

## Steg 1: `smartbox/webauth.py` (valfri Bearer-krok)

Lägg till en valfri parameter `token_verifier=None` i `Auth.__init__` och anropa den i `Auth.session(request)` när ingen giltig kaka finns, med cachning på `request.state._ew_bearer_session` så databasen bara frågas en gång per anrop:

```python
# I Auth.__init__(..., token_verifier=None):
self.token_verifier = token_verifier

# I Auth.session(request), efter kak-kollen:
if self.token_verifier is not None:
    cached = getattr(request.state, "_ew_bearer_session", None)
    if cached is not None:
        return cached
    auth_hdr = request.headers.get("authorization", "")
    if auth_hdr:
        res = self.token_verifier(auth_hdr, self.client_ip(request))
        if res and res[0] in ("owner", "family", "guest"):
            request.state._ew_bearer_session = res
            return res
    request.state._ew_bearer_session = (None, None)
```

---

## Steg 2: `ewapp/app.py` (`/m/` — Mobil-API & Bearer-stöd)

1. Importera `device_tokens`, `widget_summary`, `qr_svg` (efter `sys.path.insert(...)`).
2. **Bearer-fallback i `_session(request)`:**
   - Behåll nuvarande `"ew"`-kaka oförändrad (100 % bakåtkompatibel).
   - Om ingen giltig kaka finns, kolla `device_tokens.extract_bearer(request.headers.get("authorization"))`.
   - Verifiera mot `ENGINE` med `device_tokens.verify_token(conn, raw, client_ip=client_ip(request))` och cacha `(role, user)` på `request.state._ew_bearer_session`.
   - **Viktigt:** Bearer-token får ALDRIG godkänna `_secure_ok(request)` (`ew2`-kakan). Lås/upplåsning/luckor kräver alltid lösenordsomverifiering via `/api/secure`.
3. **Middleware `guard(request, call_next)`:**
   - Tillåt `POST /api/mobile/session` för alla giltiga roller (`owner`, `family`, `guest`) genom att lägga till `"/api/mobile/session"` bredvid `"/api/clienterr"` i gäst- och familje-kontrollerna (så även familj/gäst-telefoner kan starta sin WebView-session).
4. **Lägg till dessa endpoints i `ewapp/app.py`:**
   - `GET /api/mobile/ping` → kräver inloggning (kaka eller Bearer), returnerar `{"ok": True, "v": 1, "role": role, "user": user, "server": "energywizard"}`.
   - `POST /api/mobile/session` → kräver giltig Bearer-token (`device_tokens.extract_bearer` + `verify_token`). Sätter en kortlivad (24 h) `HttpOnly`-kaka `"ew"` med `secure=(request.headers.get("x-forwarded-proto", "").lower() == "https" or request.url.scheme == "https")`, `samesite="lax"`, `path="/"`. Sätter ALDRIG `ew2`. Returnerar `{"ok": True, "role": info["role"], "user": info["user"], "expires_in": 86400}`.
   - `GET /api/widget/summary` → kräver inloggning (kaka eller Bearer). Anropar `widget_summary.load_widget_summary(conn, house_config_path=HOUSE_CONFIG_PATH, role=role, cars_extra=...)` där `cars_extra` berikas med aktuell laddstatus/mode från HA-cachen vid behov. `guest` får automatiskt `savings: null`.
   - `GET /api/tokens` → **endast `owner`** (`403` annars). Returnerar `{"ok": True, "tokens": device_tokens.list_tokens(conn)}`.
   - `POST /api/tokens` → **endast `owner`** (`403` annars). Kör `create_token(...)`, `pairing_uri(...)` och `qr_svg.render_svg(uri, size_px=240)` inne i samma `with ENGINE.begin() as conn:`-transaktion så ogiltiga URL:er rullar tillbaka rent utan hängande tokens. Returnerar `{"ok": True, "token": raw, "pairing_uri": uri, "qr_svg": svg, "meta": meta}` med `Cache-Control: no-store`.
   - `DELETE /api/tokens/{token_id}` → **endast `owner`** (`403` annars). Anropar `device_tokens.revoke_token(conn, token_id, revoked_by=user)`. Returnerar `404` om inte hittad/redan återkallad.

---

## Steg 3: `webdashboard/app.py` & `webdashboard/static/app.js` (`/wd/` — QR-parning i Inställningar)

Eftersom både `webdashboard` (`/wd/`) och `ewapp` (`/m/`) delar samma PostgreSQL-databas (`ENGINE`) och `/opt/energywizard/smartbox`:

1. **I `webdashboard/app.py`**, lägg till tre ägar-begränsade endpoints (använd `AUTH.session(request)` och kräv `role == "owner"` → annars `403`):
   - `GET /api/tokens` → `{"ok": True, "tokens": device_tokens.list_tokens(conn)}`
   - `POST /api/tokens` → samma transaktion som i `ewapp/app.py` (`create_token` + `pairing_uri` + `qr_svg.render_svg(uri, size_px=240)`), med `Cache-Control: no-store`. Om `remote_url` inte anges kan servern föreslå tom sträng och låta UI fylla i `${location.origin}/m` (t.ex. `https://energywizzard.profitalgos.com/m`).
   - `DELETE /api/tokens/{token_id}` → `device_tokens.revoke_token(conn, token_id, revoked_by=user)` (returnera `404` om inte aktiv).

2. **I `webdashboard/static/app.js` (`renderInstallningar()`):**
   - Lägg till ett nytt kort **`📱 Para Android-app`** (visas bara för `owner`, samma kortstil `.card` som övriga inställningskort):
     - Formulärfält:
       - **Enhetsnamn** (t.ex. `Min Android`)
       - **Roll** (`owner` = Ägare, `family` = Familj, `guest` = Gäst)
       - **Extern adress (HTTPS)** — förifylld med `${window.location.origin}/m` (blir automatiskt `https://energywizzard.profitalgos.com/m`)
       - **Lokal adress (valfri)** — placeholder `http://energywizard.local:8502`
       - Knapp: **Skapa QR-kod**
     - När `POST api/tokens` lyckas:
       - Visa den lokalt genererade SVG-QR-koden via säker XML-parsning (`new DOMParser().parseFromString(res.qr_svg, "image/svg+xml")`) inuti en vit ram (`padding: 12px; background: #fff; border-radius: 12px`).
       - Visa engångsvarning ("Visas bara en gång – skanna nu med EnergyWizard-appen") + knapp för att kopiera `pairing_uri`.
       - Uppdatera tabellen med aktiva parade enheter nedanför (namn, roll, prefix, senast använd, och **Återkalla**-knapp som anropar `DELETE api/tokens/${encodeURIComponent(t.id)}`). Escapa all text med `esc(...)`.

---

## Steg 4: Översättningar & verifiering

1. Lägg till nya svenska nycklar/felmeddelanden i `smartbox/i18n/en.json` och `smartbox/i18n/cs.json` så att `pytest tests/test_i18n_coverage.py` går igenom grönt.
2. Kör full testsvit:
   ```bash
   pytest tests/test_device_tokens.py tests/test_widget_summary.py tests/test_qr_svg.py tests/test_i18n_coverage.py
   python3 scripts/sync_drivers.py --check
   ```
3. Efter deploy: öppna `https://energywizzard.profitalgos.com/wd/` → **Inställningar** → **📱 Para Android-app** → klicka **Skapa QR-kod** → skanna med EnergyWizard-appen på Android-telefonen!

---

## Färdig prompt att klistra in i Claude Code i `murre87/energywizard`

```text
Implementera #785 (mobil-API, enhetstokens och QR-parning för Android-appen) enligt docs/CLAUDE_PROMPT_785.md och docs/mobile-api-contract.md.

De färdiga grundfilerna finns redan inlagda i:
- smartbox/device_tokens.py
- smartbox/widget_summary.py
- smartbox/qr_svg.py
- contracts/widget-summary.schema.json
- tests/test_device_tokens.py, tests/test_widget_summary.py, tests/test_qr_svg.py

Gör följande:
1. Koppla in valfri Bearer-verifiering i smartbox/webauth.py och ewapp/app.py (utan att röra befintlig cookie-auth och utan att Bearer någonsin får ge ew2 / kringgå /api/secure).
2. Lägg till /api/mobile/ping, /api/mobile/session, /api/widget/summary samt ägar-skyddade GET/POST/DELETE /api/tokens i ewapp/app.py (och se till att POST /api/mobile/session fungerar för owner, family och guest i guard-middleware).
3. Lägg till ägar-skyddade GET/POST/DELETE /api/tokens i webdashboard/app.py som returnerar både pairing_uri och lokal qr_svg från smartbox/qr_svg.py (ingen extern QR-tjänst, ingen ny pip-dependency).
4. Lägg till kortet "📱 Para Android-app" i Inställningar i webdashboard/static/app.js (förifyllt med `${window.location.origin}/m` som extern adress, säker SVG-visning och lista med Återkalla-knapp).
5. Uppdatera smartbox/i18n/en.json och smartbox/i18n/cs.json för alla nya svenska texter, rör INTE smartbox/drivers/, och kör pytest (inkl. test_device_tokens, test_widget_summary, test_qr_svg och test_i18n_coverage) samt scripts/sync_drivers.py --check.
```
