# Mobil- och widget-API-kontrakt (`#785` / `#786`)

Detta dokument beskriver API-kontraktet mellan EnergyWizard-servern (`ewapp` / `smartbox`) och externa mobilklienter, som den tunna Android-appen (`android/`).

## 1. Autentisering med enhetstokens (`Authorization: Bearer`)

Klienter autentiserar sig med en enhetstoken i headern:

```http
Authorization: Bearer ewt_< slumpad 256-bitars token >
```

- **Lagring på servern:** Endast SHA-256-hashen sparas i tabellen `device_tokens` i PostgreSQL. Råtoken visas **en gång** vid skapandet och loggas aldrig.
- **Roller:** Samma tre roller som webbens och `ewapp`:s sessionskakor:
  - `owner`: full läs- och skrivåtkomst, inklusive hantering av enhetstokens (`/api/tokens*`).
  - `family`: läsåtkomst + skrivåtkomst till bil, laddschema, resa och ljus (samma `family_write_prefixes` som `ewapp`). Kan inte skapa eller återkalla tokens.
  - `guest`: enbart läsåtkomst (`GET`). Besparingssiffror döljs i `/api/widget/summary` (`savings: null`).
- **Känsliga bilkommandon (lås upp, baklucka, frunk):** Kräver fortfarande separat omverifiering (`/api/secure` → 10 min `ew2`-fönster). En Bearer-token ensam kan aldrig låsa upp bilen.

## 2. Tokenhantering (endast `owner`)

| Metod & sökväg | Beskrivning |
|---|---|
| `GET /api/tokens` | Listar aktiva enhetstokens (id, namn, roll, användare, prefix, skapad, senast använd, utgångsdatum). Returnerar aldrig råtoken eller hash. |
| `POST /api/tokens` | Skapar ny enhetstoken. Body: `{"name": "Emils Pixel", "role": "owner", "expires_days": 365, "local_url": "http://192.168.1.50:8502", "remote_url": "https://hemma.example.com/m"}`. Returnerar `token` (en gång) och `pairing_uri` för QR-kod. |
| `DELETE /api/tokens/{token_id}` | Återkallar enhetstoken omedelbart (`revoked_at = NOW()`). |

## 3. QR-kodsparning (`ewpair://v1`)

Format för QR-kod / kopierbar parningslänk:

```text
ewpair://v1?token=ewt_...&local=http%3A%2F%2F192.168.1.50%3A8502&remote=https%3A%2F%2Fhemma.example.com%2Fm&name=EnergyWizard
```

Klienten validerar alltid att:
- `token` börjar med `ewt_` och inte är tom.
- `remote` använder `https://`.
- `local` använder `https://` eller `http://` endast mot privat nätverk (RFC 1918 / `.local`).
- Scheman som `javascript:`, `file:` och `data:` avvisas alltid.

## 4. Hälsokontroll för lokal/fjärr-växling

`GET /api/mobile/ping` (kräver giltig cookie eller Bearer-token):

```json
{
  "ok": true,
  "role": "owner",
  "user": "owner",
  "version": "1.2.242"
}
```

Android-klienten testar först `local_url/api/mobile/ping` med kort timeout (~1,5 s) och faller automatiskt över till `remote_url` om telefonen lämnat hemma-Wi-Fi.

`POST /api/mobile/session` (kräver giltig `Authorization: Bearer <token>`):
- Växlar en giltig, icke-återkallad enhetstoken mot en kortlivad (24 h) `HttpOnly`-sessionskaka (`ew`) med exakt samma roll och användare, så att den inbäddade `ewapp`-WebViewn slipper dubbel inloggning.
- Sätter **aldrig** `ew2`-kakan — bilupplåsning och luckor kräver alltid separat omverifiering via `/api/secure`.

## 5. Widget-sammanfattning (`GET /api/widget/summary`)

Strikt definierad av `contracts/widget-summary.schema.json` (`v: 1`):

```json
{
  "ok": true,
  "v": 1,
  "ts": "2026-12-09T12:00:00+01:00",
  "currency": "SEK",
  "unit": "kr",
  "role": "owner",
  "price": {
    "now": 1.18,
    "spot": 0.62,
    "mode": "C",
    "level": "cheap"
  },
  "flow": {
    "solar_w": 2400,
    "grid_w": -650,
    "house_w": 1750,
    "battery_w": 0,
    "battery_soc": 78,
    "ev_w": 0
  },
  "savings": {
    "today_kr": 18.4,
    "month_kr": 412.0,
    "pct": 19.2
  },
  "cars": [
    {
      "id": "tesla",
      "name": "Tesla",
      "soc": 64,
      "charging": false,
      "plugged": true,
      "power_kw": 0.0,
      "mode": "auto",
      "next_start": 1765242000,
      "next_end": 1765252800
    }
  ],
  "summary": "Billig el – laddar bilen i natt kl 02–05."
}
```

## 6. Snabbkommandon från widget

Bilwidgeten anropar befintlig endpoint i `ewapp` med `Authorization: Bearer <token>`:

- `POST /api/car/{car_id}/action` med `{"kind": "start"}` eller `{"kind": "auto"}` eller `{"kind": "stop"}`.
- Tillåtet för roller `owner` och `family`, blockerat (`403`) för `guest`.
