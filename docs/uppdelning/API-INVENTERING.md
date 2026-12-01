# Inventering av app och webb inför steg 6 (API i Core)

Uppmätt 2026-12-01 med `ast` över `ewapp/app.py` och `webdashboard/app.py`: varje route, om den bara läser eller ändrar något (GET mot övriga), och vad den går mot.
Idag har Core (`smartbox/main.py`) **inget eget HTTP-API**: appen och webben är två fristående FastAPI-tjänster som går direkt mot Postgres och Home Assistant var för sig.

| | Appen | Webben |
|---|---|---|
| Routes | 64 | 114 |
| går mot databasen | 23 | 36 |
| går mot Home Assistant | 12 | 14 |
| läser/skriver installationens inställningar | 7 | 41 |
| ändrar något (POST/PUT/DELETE) | 24 | 44 |

## Per område

Område = första ledet efter `/api/`. Läs = GET, skriv = POST/PUT/DELETE. Siffrorna är antal routes.

| Område | App läs | App skriv | Webb läs | Webb skriv | Går mot |
|---|---|---|---|---|---|
| (sidor/statiskt) | 9 | 0 | 5 | 0 | - |
| news | 2 | 3 | 2 | 2 | - |
| car | 1 | 5 | 1 | 1 | HA, databas, inställningar |
| schedule | 2 | 2 | 2 | 2 | databas, övrigt |
| journal | 2 | 0 | 2 | 0 | databas |
| notify-prefs | 1 | 1 | 1 | 1 | - |
| home | 1 | 2 | 0 | 0 | HA, databas, inställningar |
| setup | 0 | 0 | 1 | 2 | HA, inställningar |
| solar-payback | 0 | 0 | 1 | 2 | databas, inställningar |
| discover | 0 | 0 | 1 | 2 | - |
| login | 0 | 1 | 0 | 1 | - |
| logout | 0 | 1 | 0 | 1 | - |
| ev-cost | 1 | 0 | 1 | 0 | databas |
| notify-log | 1 | 0 | 1 | 0 | databas |
| update-status | 1 | 0 | 1 | 0 | - |
| control-journal | 1 | 0 | 1 | 0 | databas |
| flow | 1 | 0 | 1 | 0 | databas |
| secure | 0 | 1 | 0 | 1 | - |
| settings | 1 | 1 | 0 | 0 | HA, databas, inställningar |
| energyhistory | 1 | 0 | 1 | 0 | databas |
| savings | 1 | 0 | 1 | 0 | databas, inställningar |
| plan | 1 | 0 | 1 | 0 | databas, inställningar |
| support | 0 | 1 | 0 | 1 | databas |
| planclock | 1 | 0 | 1 | 0 | databas |
| timeline | 1 | 0 | 1 | 0 | databas |
| energy | 1 | 1 | 0 | 0 | HA, databas, inställningar |
| lights | 1 | 1 | 0 | 0 | HA |
| ping | 1 | 0 | 1 | 0 | databas |
| solar-order | 0 | 0 | 1 | 1 | inställningar |
| ev-rules | 0 | 0 | 1 | 1 | inställningar |
| hw-ml | 0 | 0 | 1 | 1 | inställningar |
| heat-feedback | 0 | 0 | 1 | 1 | inställningar |
| battery-plan-settings | 0 | 0 | 1 | 1 | inställningar |
| solar-forecast-settings | 0 | 0 | 1 | 1 | HA, inställningar, övrigt |
| mqtt-settings | 0 | 0 | 1 | 1 | HA, inställningar |
| shadow | 0 | 0 | 1 | 1 | databas, inställningar |
| price-settings | 0 | 0 | 1 | 1 | HA, inställningar |
| notify-target | 0 | 0 | 1 | 1 | HA, inställningar, övrigt |
| capacity-tariff | 0 | 0 | 1 | 1 | databas, inställningar |
| support-diag | 0 | 0 | 1 | 1 | - |
| sensors | 0 | 0 | 1 | 1 | HA, inställningar, övrigt |
| installs | 0 | 0 | 2 | 0 | övrigt |
| economy | 0 | 0 | 2 | 0 | databas, inställningar |
| easee-history | 0 | 0 | 1 | 1 | inställningar |
| sign-settings | 0 | 0 | 1 | 1 | inställningar |
| notifications | 0 | 0 | 1 | 1 | databas |
| system_test | 0 | 0 | 1 | 1 | databas |
| tesla | 0 | 0 | 1 | 1 | övrigt |
| house-config | 0 | 0 | 1 | 1 | - |
| state | 1 | 0 | 0 | 0 | HA, inställningar |
| battery | 0 | 1 | 0 | 0 | - |
| spa_bath | 0 | 1 | 0 | 0 | inställningar |
| history | 1 | 0 | 0 | 0 | databas |
| version | 1 | 0 | 0 | 0 | - |
| rooms | 1 | 0 | 0 | 0 | HA, databas |
| greeting | 1 | 0 | 0 | 0 | HA |
| clienterr | 0 | 1 | 0 | 0 | - |
| log | 1 | 0 | 0 | 0 | databas |
| trip | 0 | 1 | 0 | 0 | databas |
| report | 1 | 0 | 0 | 0 | databas |
| stream | 1 | 0 | 0 | 0 | - |
| image-updates | 0 | 0 | 1 | 0 | övrigt |
| distribution-schedules | 0 | 0 | 1 | 0 | HA, övrigt |
| price-entities | 0 | 0 | 1 | 0 | HA, inställningar, övrigt |
| snapshot-status | 0 | 0 | 1 | 0 | databas |
| hot-water-shadow-status | 0 | 0 | 1 | 0 | databas |
| hot-water-control-status | 0 | 0 | 1 | 0 | databas |
| support-quarters | 0 | 0 | 1 | 0 | databas |
| control-alerts | 0 | 0 | 1 | 0 | databas |
| price-source | 0 | 0 | 0 | 1 | HA, inställningar |
| me | 0 | 0 | 1 | 0 | inställningar |
| overview | 0 | 0 | 1 | 0 | databas, inställningar |
| updates | 0 | 0 | 1 | 0 | HA, övrigt |
| solar | 0 | 0 | 1 | 0 | databas |
| battery-invert | 0 | 0 | 0 | 1 | inställningar |
| consumption | 0 | 0 | 1 | 0 | databas |
| consumption-year | 0 | 0 | 1 | 0 | databas |
| spa | 0 | 0 | 1 | 0 | databas, inställningar |
| spa-bath | 0 | 0 | 0 | 1 | inställningar |
| temperatures | 0 | 0 | 1 | 0 | HA, databas |
| forecast | 0 | 0 | 1 | 0 | databas |
| historylog | 0 | 0 | 1 | 0 | databas |
| home-action | 0 | 0 | 0 | 1 | - |
| energy-action | 0 | 0 | 0 | 1 | - |
| settings-action | 0 | 0 | 0 | 1 | - |
| discover-modbus | 0 | 0 | 0 | 1 | - |
| ftw-drivers | 0 | 0 | 1 | 0 | - |
| generate-house-config | 0 | 0 | 0 | 1 | - |
| house-config-status | 0 | 0 | 1 | 0 | - |
| save-house-config | 0 | 0 | 0 | 1 | - |

**Områden som både appen och webben har egna versioner av (21 st):** (sidor/statiskt), car, control-journal, energyhistory, ev-cost, flow, journal, login, logout, news, notify-log, notify-prefs, ping, plan, planclock, savings, schedule, secure, support, timeline, update-status. Det är där ett gemensamt Core-API ger mest: samma svar i stället för två implementationer.

