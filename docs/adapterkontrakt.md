# Adapterkontraktet för drivrutiner

En adapter (drivrutin) översätter mellan EnergyWizards besked och en viss
utrustnings språk: ett Huawei-batteri, en Ferroamp-anläggning och en
Zaptec-laddbox har olika sensorer, kommandon och begränsningar.
Adapterkontraktet är listan över vad varje adapter lovar, så att
Sök i mitt hem, verifieringen och supporten kan ge ärliga besked i stället
för att varje drivrutin uppfinner sina egna.

Idén är hämtad från SEM:s adapterkontrakt (Henrik1986/sem-energy-manager,
granskat 2026-12-20) — reglerna, inte koden och inte deras styrning.
EnergyWizards planering, skuggläge och verifiering är oförändrade.

## Deklarationen

Varje drivrutin har en deklaration enligt
`contracts/driver-adapter.schema.json`, skapad av
`smartbox/adapter_contract.py`:

- **Per roll** (battery, car, charger, heatpump, solar, spa, meter):
  - `required` — signaler som måste finnas för säker planering. Saknas en
    krävs den av användaren; den gissas aldrig och räknas aldrig som 0.
  - `recommended` — signaler som förbättrar planen men vars frånvaro bara
    varnar (t.ex. innegivare till värmepumpen).
  - `readable` — signaler adaptern kan läsa. `null` i tillståndet betyder
    okänt, aldrig 0.
  - `writable` — kommandon adaptern kan utföra (namn ur `contracts.COMMANDS`).
  - `unsupported` — rollens övriga kommandon, uttryckligen inte stödda.
    `writable + unsupported` täcker alla rollens kommandon exakt en gång:
    det ska aldrig vara oklart om något kan styras.
- **Verifiering**: `production`/`tested` betyder provad på riktig hårdvara.
  Allt annat (`beta`, `experimental`, `alpha`, `unknown`) har
  `shadow_first: true` — styrning börjar i skuggläge och blir skarp först
  efter verifiering, precis som förut.
- `can_control` är förmåga, inte tillstånd: det säger att kommandon finns,
  inte att de får skickas skarpt. Ägare, skuggläge och säkerhetsspärrar
  avgör det, som förut.

Alla 98 buntade FTW-drivrutiner får sin deklaration ur katalogen
(`ftw_discovery.catalog()` → `adapter_contract.ftw_declaration`), och de
inbyggda rollgränssnitten ur `adapter_contract.interface_declaration`.
`tests/test_adapter_contract.py` kräver att varje deklaration är giltig mot
schemat och utan kontraktsfel — en ny drivrutin utan ärlig deklaration
blir röd i CI, inte tyst fel hos användaren.

FTW-löftena är medvetet försiktiga: batterier lovar `apply_intent`/`set_mode`
(bara med opt-in och verifiering, därav skuggläge), sol lovar
exportbegränsning bara med `pv-curtail`, och laddbox/bil/värmepump/mätare
lovar läsning tills styrning är bevisad per drivrutin.

## Diagnostik

Fel är strukturerade, aldrig bara "det gick fel":

```json
{"code": "missing_required_signal",
 "message": "En nödvändig signal saknas.",
 "action": "Välj sensorn i Sök i mitt hem.",
 "signal": "soc_pct"}
```

`code` är stabil för logg och support, `message` säger vad som är fel och
`action` vad användaren ska göra. Texterna är svensk källtext och finns på
alla publicerade språk i `smartbox/i18n/*.json`. Saknad signal och okänt
värde är olika besked: det första kräver ett val, det andra att enheten
svarar igen.

## Aggregationsregler

När flera enheter slås ihop avgör kontraktet om siffrorna ljuger:

- **Laddnivå vägs efter kapacitet.** Ett stort batteri på 80 % och ett
  litet på 20 % är inte 50 %. Okänd laddnivå eller kapacitet hos något
  batteri ger okänd total (`weighted_soc_pct`).
- **En total med en okänd källa är okänd** — aldrig en delsumma, aldrig 0
  (`sum_known`). En solanläggning som slutar svara räknas inte som 0 W.
- **Dubbla elmätare valideras mot varandra** (100 W eller 2 %, det större)
  i stället för att summeras (`meters_agree`).
- **Gemensamt reglage valideras mot alla** enheters gränser innan någon
  skrivning sker; det gemensamma intervallet är snittet av allas
  (`shared_range`, `validate_shared_value`). Passar beskedet inte alla
  skickas det till ingen.

## Vad kontraktet inte gör

Det ändrar ingen styrning, inget skuggläge och ingen ägare. Det beskriver
och kontrollerar. Nästa steg är att Sök i mitt hem och verifieringen visar
deklarationen och diagnostiken för användaren; tills dess är kontraktet
kravet som CI upprätthåller för varje drivrutin.
