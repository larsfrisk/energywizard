# Vem har skrivit vad (inför steg 8)

Uppmätt 2026-12-01 med `git blame -w` på `main`: **rader som finns kvar i koden i dag**, per del och person. Det är ett *underlag*, inte en juridisk bedömning: rader som ändrats av någon annan räknas på den som ändrade senast, kod som skrivits av Claude eller Cursor-boten på uppdrag av en person står på boten, och copy-paste från andra projekt syns inte här.

Namn och e-post är sammanslagna där samma person har flera (till exempel `murre87` och Emil). Boten `github-actions` skriver bara ändringsloggar och versionsfiler.

**Enligt planen krävs avtal innan koden flyttas till ett privat repo** för bidragsgivare utöver Emil, `lazgeo` och Cursor-boten (som redan får tillgång). FTW-härledda AGPL-drivrutiner (`smartbox/ftw_drivers/`) får inte hamna i ett privat repo alls.

## Per del

### Planering och ML (4754 rader)

| Person | Rader | Andel |
|---|---|---|
| Emil (murre87) | 4207 | 88.5 % |
| lazgeo | 249 | 5.2 % |
| Cursor-boten | 115 | 2.4 % |
| Claude (Emils sessioner) | 81 | 1.7 % |
| flebbhue | 71 | 1.5 % |

### Drivrutiner (egna) (5613 rader)

| Person | Rader | Andel |
|---|---|---|
| Emil (murre87) | 4128 | 73.5 % |
| lazgeo | 1251 | 22.3 % |
| Claude (Emils sessioner) | 121 | 2.2 % |
| lars.d.frisk@gmail.com | 43 | 0.8 % |
| Cursor-boten | 37 | 0.7 % |
| flebbhue | 33 | 0.6 % |

### FTW-härledda drivrutiner (AGPL, får inte bli privata) (34532 rader)

| Person | Rader | Andel |
|---|---|---|
| Emil (murre87) | 34437 | 99.7 % |

### Core (motor och övrig smartbox) (26629 rader)

| Person | Rader | Andel |
|---|---|---|
| Emil (murre87) | 17712 | 66.5 % |
| lazgeo | 4221 | 15.9 % |
| Cursor-boten | 2523 | 9.5 % |
| flebbhue | 825 | 3.1 % |
| Claude (Emils sessioner) | 540 | 2.0 % |
| littlecake | 420 | 1.6 % |
| Jonatan Åkerlind | 204 | 0.8 % |
| Michal Koláček | 176 | 0.7 % |

### Appen (ewapp) (4752 rader)

| Person | Rader | Andel |
|---|---|---|
| Emil (murre87) | 4456 | 93.8 % |
| Cursor-boten | 142 | 3.0 % |
| lazgeo | 61 | 1.3 % |
| Claude (Emils sessioner) | 52 | 1.1 % |

### Webben (webdashboard) (7471 rader)

| Person | Rader | Andel |
|---|---|---|
| Emil (murre87) | 5667 | 75.9 % |
| lazgeo | 571 | 7.6 % |
| Cursor-boten | 561 | 7.5 % |
| Claude (Emils sessioner) | 378 | 5.1 % |
| littlecake | 149 | 2.0 % |
| Michal Koláček | 100 | 1.3 % |
| flebbhue | 45 | 0.6 % |

### Tester (34368 rader)

| Person | Rader | Andel |
|---|---|---|
| Emil (murre87) | 18231 | 53.0 % |
| lazgeo | 9670 | 28.1 % |
| Cursor-boten | 3258 | 9.5 % |
| flebbhue | 1625 | 4.7 % |
| Claude (Emils sessioner) | 653 | 1.9 % |
| littlecake | 394 | 1.1 % |
| Michal Koláček | 323 | 0.9 % |

### Dokumentation och sajt (8315 rader)

| Person | Rader | Andel |
|---|---|---|
| Emil (murre87) | 4036 | 48.5 % |
| lazgeo | 3543 | 42.6 % |
| flebbhue | 296 | 3.6 % |
| Cursor-boten | 143 | 1.7 % |
| littlecake | 139 | 1.7 % |
| Claude (Emils sessioner) | 115 | 1.4 % |
| Michal Koláček | 43 | 0.5 % |

### Övrigt (CI, skript, tillägg, kontrakt) (12586 rader)

| Person | Rader | Andel |
|---|---|---|
| Emil (murre87) | 8777 | 69.7 % |
| lazgeo | 2720 | 21.6 % |
| Cursor-boten | 478 | 3.8 % |
| Claude (Emils sessioner) | 285 | 2.3 % |
| flebbhue | 167 | 1.3 % |
| littlecake | 88 | 0.7 % |

## Totalt

| Person | Rader | Andel |
|---|---|---|
| Emil (murre87) | 101651 | 73.1 % |
| lazgeo | 22332 | 16.1 % |
| Cursor-boten | 7306 | 5.3 % |
| flebbhue | 3077 | 2.2 % |
| Claude (Emils sessioner) | 2225 | 1.6 % |
| littlecake | 1210 | 0.9 % |
| Michal Koláček | 681 | 0.5 % |

## Vilka avtal behövs sannolikt

Personer (förutom Emil, `lazgeo` och Cursor-boten) med kod kvar i delar som kan bli privata (Core, planering, egna drivrutiner, webb):

| Person | Rader i delar som kan bli privata | Var |
|---|---|---|
| flebbhue | 989 | Planering och ML 71, Drivrutiner 33, Core 825, Appen 15, Webben 45 |
| littlecake | 589 | Planering och ML 6, Core 420, Appen 14, Webben 149 |
| Michal Koláček | 295 | Planering och ML 7, Core 176, Appen 12, Webben 100 |
| Jonatan Åkerlind | 222 | Planering och ML 18, Core 204 |
| lars.d.frisk@gmail.com | 51 | Drivrutiner 43, Core 8 |

**FTW-härledda drivrutiner (`smartbox/ftw_drivers/`, 34 532 rader):** `git blame` visar Emil på 99,7 %, men det är bara den som importerade filerna till repot. **Upphovsrätten till drivrutinerna ligger hos Sourceful/FTW och deras bidragsgivare**, och de är AGPL-licensierade. De får inte flyttas till ett privat repo och ska behålla sina upphovsrättsnotiser. Siffrorna ovan säger alltså ingenting om vem som skrivit dem. Samma försiktighet gäller allt annat som kopierats in från andra projekt: blame visar bara vem som förde in raden.

**Fler saker som blame inte visar:**
- Kod som Claude eller Cursor-boten skrivit på uppdrag av en person står på boten. Vem som äger resultatet beror på uppdraget och är en juridisk fråga.
- Personer som bara rapporterat fel eller skrivit idéer i issues (till exempel `lazgeo` i diskussioner, `larsfrisk`) men inte committat kod räknas inte alls. Lars (`lars.d.frisk@gmail.com`) har 51 rader i delar som kan bli privata.
- Rader som någon annan ändrat senare räknas på den som ändrade, trots att grundidén kan vara en annans.

**Slutsats:** Av de som behöver avtal enligt planen är det framför allt `flebbhue` (989 rader, mest i Core), `littlecake` (589), Michal Koláček (295) och Jonatan Åkerlind (222). Först efter avtal (eller efter att deras kod skrivits om) kan Core flyttas. Planering och drivrutiner är nästan helt Emil och `lazgeo`.
