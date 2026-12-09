# Vidareutveckling: Styrlogik, gränssnitt och Android-app

Detta dokument sammanfattar nästa prioriterade förbättringssteg för EnergyWizard Open efter att de grundläggande fixarna i pris- och komfortstyrningen har arbetats in i `main`. Fokus ligger på tre spår:

1. **Styrlogik** — ytterligare sänkning av snittimpris och effekttoppar utan tappad komfort.
2. **Gränssnitt & API** — bort med kvarvarande hårdkodningar, enklare drift i Home Assistant och ett gemensamt API-lager.
3. **Android-app** — pragmatisk väg till riktig mobilupplevelse (widgets, biometri, push) utan att dubblera hela UI-kodbasen.

---

## 1. Styrlogik — nästa nivå

### 1.1 Samplanering mellan lasterna (gemensam effektbudget)
**Nuläge:** `battery_plan.py` läser elbilens plan (`ev_plan_slots`) och valfri varmvattenreservation, men elbil (`decisions.py`), spabad (`decisions.py`), varmvatten (`hw_ml.py` / `hot_water_plan.py`) och värmepump (`gpm.py`) planerar fortfarande var för sig.

**Förbättring:**
- Samla planerade effekter per kvart från värmepumpens förvärmning, varmvatten och spabad i samma 24–36 h lastprofil som elbil och husbatteri använder.
- Använd `capacity_tariff.py`:s nattviktning (t.ex. 50 % kl 22–06) konsekvent i både elbilens och batteriets planering, inte bara i realtidsvakten.

**Effekt:** Färre krockar mellan stora laster under billiga nattimmar (lägre effekttoppar) och bättre utnyttjande av huvudsäkringen.

### 1.2 Effekttariff inne i husbatteriets DP-optimerare
**Nuläge:** `battery_plan.py` respekterar huvudsäkringen (`grid_limit_kw`), men tar inte med effekttariffens trappsteg eller månads-toppkostnad i själva kostnadsfunktionen. Toppkapning sker därför reaktivt i `battery_control.py`.

**Förbättring:**
- Lägg in en mjuk toppstraff-term (eller kvarvarande budget mot aktivt trappsteg från `capacity_tariff.py`) i DP-steget.
- Gör att batteriet proaktivt sparar reserv-SoC inför förväntade höglasttoppar i stället för att tömma sig helt en timme före matlagning/elbil/värmetopp.

**Effekt:** Direkta besparingar på effektabonnemang hos nätbolag med timtoppsavgift (t.ex. Ellevio, Tekniska verken, norska nätbolag).

### 1.3 Värmepumps-MPC från skuggläge till opt-in live
**Nuläge:** `mpc.py` finns redan och simulerar dygnsoptimal förvärmning inom `[comfort_min, comfort_max]` mot inlärda kyl- och värmemodeller, men körs enbart i skuggläge (`run_backtest`). Live-styrningen i `gpm.py` + `heat_ml.py` är fortfarande primärt kortsiktig/reaktiv per kvart.

**Förbättring:**
- Koppla en framåtblickande 24 h-plan (från `mpc.py` eller utbyggd `heat_ml.py`) som valfritt läge (`heat_feedback: mpc` eller opt-in-reglage) för hus med hög värmetröghet (vattenburen golvvärme).
- Behåll `gpm.py`:s hårda skyddsnät (kallaste två rummen, kapacitetstak, gradminutvakt och mjuk ramp) som säkerhetslager ovanpå planen.

**Effekt:** Bättre timing av förvärmning före långa dyra block (t.ex. 6–10 timmar vinterdag) utan risk för elpatron eller överhettning.

### 1.4 Kurvförskjutning och kompressorpaus för fler värmepumpsmärken
**Nuläge:** Drivrutinsgränssnittet `drivers/heatpump.py` stöder redan kurvförskjutning (`±n`) och tidsbegränsad paus (t.ex. för Panasonic/HeishaMon och kommande NIBE/myUplink), men `gpm.py` styr i praktiken fortfarande bara via rumsbörvärde.

**Förbättring:**
- Låt prioriteringsmotorn översätta samma pris-/komfortbeslut till kurvförskjutning eller kontrollerad paus när värmepumpsdrivrutinen inte använder rumsbörvärde.

**Effekt:** Bredare hårdvarustöd med samma kärnmotor, utan specialfall per märke i `gpm.py`.

### 1.5 Smartare standardval vid nyinstallation
**Nuläge:** Rumsåterkoppling (`heat_feedback`) är av som standard, och användare måste själva hitta ramp- och tillsatsvaktsinställningarna för att få full effekt.

**Förbättring:**
- När startguiden upptäcker rumsgivare och gradminuter/framledning: föreslå (eller aktivera efter bekräftelse) rumsåterkoppling med säkra standardvärden för ramp, kapacitetstak och tillsatsvakt.

**Effekt:** Nya installationer får direkt systemets bästa pris-mot-komfort-beteende från dag ett.

---

## 2. Gränssnitt & API (`webdashboard`, `ewapp`, HA-tillägg)

### 2.1 Städa kvarvarande hårdkodningar i `ewapp`
- **`ewapp/static/manifest.webmanifest`:** Innehåller fortfarande hårdkodade genvägar för *"Ladda Tesla nu"*, *"Ladda Nissan nu"*, *"Godnatt – släck uppe"* och *"Tänd fönsterlampor"*. Generera manifestet dynamiskt i `ewapp/app.py` utifrån installationens faktiska `evs[]` och lampgrupper.
- **`ewapp/app.py` tidszon:** Använder fortfarande fast `TZ = ZoneInfo("Europe/Stockholm")` i stället för installationens konfigurerade tidszon (`local_sql.installation_timezone()` / `nordpool.price_timezone()`). Bör enhetliggöras på samma sätt som redan gjorts i `smartbox/`.

### 2.2 Home Assistant Ingress för HAOS-tillägget
**Nuläge:** `ha-addon/smartbox/` exponerar `webdashboard` (port 8503) och `ewapp` (port 8502) på egna portar, inte via HA Ingress.

**Förbättring:**
- Lägg till stöd för `ingress: true` i tilläggets `config.yaml` och relativa sökvägar (`X-Ingress-Path`) i webbgränssnittet.

**Effekt:** EnergyWizard hamnar direkt i Home Assistants sidomeny och fungerar utifrån via t.ex. Nabu Casa utan extra portöppning eller separat reverse proxy.

### 2.3 Gemensamt API-lager med token-stöd
**Nuläge:** Både `webdashboard` och `ewapp` gör egna direkta databas- och Home Assistant-anrop (t.ex. egna `prices()`- och planberäkningar) och autentiserar enbart med sessionscookies (`ew`, `ew2`).

**Förbättring:**
- Flytta all delad läs- och styrlogik till gemensamma tjänster (`read_services.py` / Core API) så att webb, PWA och framtida mobilapp läser exakt samma datakontrakt.
- Lägg till stöd för långlivade enhetstokens (`Authorization: Bearer ...`) med roll (`owner` / `family` / `guest`) och separat kortlivad signering/omverifiering för känsliga kommandon (bilens lås/luckor).

**Effekt:** Mindre dubbelkod, färre skillnader mellan webb och mobil, och en ren teknisk grund för en Android-app och hemskärmswidgets.

### 2.4 Realtidsuppdateringar (SSE) i stället för ren polling
**Förbättring:**
- Ersätt eller komplettera periodisk polling i `liveflow` och laddstatus med en lättviktig Server-Sent Events-ström (`/api/events`).

**Effekt:** Direkt visuell återkoppling när man trycker *"Ladda nu"* eller när sol/nät ändras, samtidigt som databas- och HA-lasten minskar.

---

## 3. Android-app — rekommenderad strategi

### Bedömning: Bygg inte en full native-app från scratch just nu
`ewapp` är redan en välfungerande 5-fliks PWA (Hem, Bil, Hus, Plan, Historik) som:
- fungerar på både Android och iOS,
- delar översättningar, grafer och logik med resten av repot,
- uppdateras automatiskt vid varje serveruppdatering utan appbutiksgranskning.

En helt omskriven native Android-app (Kotlin/Compose för alla vyer) skulle dubblera allt UI-underhåll och lämna iOS-användare efter.

### Rätt arkitektur: Tunn Android-app runt `ewapp` + riktiga native-tillägg
Det som en Android-app faktiskt tillför utöver PWA:n är **fyra konkreta funktioner**:

1. **Hemskärmswidgets (Glance / AppWidget):**
   - Liten widget: aktuellt elpris (färgkodad nivå), sol/nät-flöde nu och dagens besparing.
   - Bilwidget: batterinivå (%), nästa planerade laddpass och snabbknapp *"Ladda nu"* / *"Auto"*.
2. **Biometrisk upplåsning (`BiometricPrompt`):**
   - Fingeravtryck/ansikte för bilens lås, baklucka och frunk i stället för att manuellt skriva lösenordet igen (`ew2`-flödet).
3. **Smidig hemma/borta-anslutning:**
   - Auto-upptäckt på lokalt Wi-Fi (mDNS) och automatisk växling mellan lokal adress (t.ex. `http://192.168.x.x:8502`) och extern adress (t.ex. `https://...` / Tailscale / reverse proxy), med QR-kodsparning från dashboarden.
4. **Egna push-notiser:**
   - Viktiga händelser (*"Bilen inkopplad"*, *"Effekttopp närmar sig"*, *"Komfortvarning"*, *"Batteriet följer inte planen"*) utan att kräva Home Assistant Companion-appen.

### Föreslagen etappplan för Android-appen

| Etapp | Innehåll | Leverans |
|---|---|---|
| **Etapp 1: Förbered `ewapp` & API** | Dynamisk `manifest.webmanifest`, installationens tidszon i `ewapp`, Bearer-token-stöd + kompakt `/api/widget/summary`-endpoint. | Ren API-grund + bättre PWA direkt för alla användare. |
| **Etapp 2: Tunn Android-klient (MVP)** | Lätt Kotlin-app (WebView/TWA runt `ewapp`) med QR-kodsinloggning, automatisk lokal/fjärr-URL-växling och `BiometricPrompt` för bilens lås/luckor. | Installerbar APK (och/eller Play Store-spår) med 100 % återanvändning av `ewapp`-UI. |
| **Etapp 3: Widgets & Notiser** | 1–2 hemskärmswidgets (Pris/Flöde + Bilstatus) via WorkManager + `/api/widget/summary`, samt lokala/push-notiser för larm och laddstatus. | Tydligt dagligt mervärde jämfört med webbläsare/PWA. |

---

## 4. Prioriteringsmatris (Effekt mot Insats)

| Åtgärd | Effekt för användaren | Insats | Rekommenderad ordning |
|---|---|---|---|
| Städa `ewapp` (dynamisk manifest + tidszon) | Medel | Låg | **1 (snabb vinst)** |
| Smartare standardval för rumsåterkoppling/ramp | Hög | Låg | **2** |
| Gemensamt mobil-/widget-API med Bearer-token | Hög (låser upp app + widgets) | Medel | **3** |
| Effekttariff i batteriplan + nattviktning i EV/batteri | Hög (kr/mån) | Medel | **4** |
| HA Ingress i HAOS-tillägget | Hög (tröskelsänkare) | Medel | **5** |
| Tunn Android-app (MVP + biometri + hemskärmswidget) | Hög (daglig UX) | Medel–Hög | **6** |
| Värmepumps-MPC live (opt-in) & fler värmepumpsmärken | Hög (vinter) | Hög | **7** |
