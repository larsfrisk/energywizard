# Stödda märken

[← Tillbaka till README](../README.md)

## Vilka märken stöds idag

Allt går via enhetens egen Home Assistant-integration eller ett lokalt API, aldrig via egen
protokollkod mot okända register. Det som körs i skarp drift är markerat ✅. Resten är byggt mot
integrationernas källkod och väntar på en betatestare med riktig hårdvara.

| Delsystem | Stöds |
|---|---|
| 🌡️ **Värmepump** | ✅ Thermia via Husdata · ✅ alla med `climate`-entitet i HA · NIBE S-serien (lokalt API) · NIBE/Bosch/Atlantic/Daikin via myUplink · Panasonic Aquarea via HeishaMon · Thermia via ThermIQ (HA-integrationen) · CTC/Daikin/Mitsubishi som namngiven preset via HA-climate (overifierad, skuggläge först) |
| 🔋 **Husbatteri** | styr: Solax Gen4-6 och Growatt (Solax Modbus), Solis (solis_modbus) och Fronius Gen24 (fronius_modbus), t.ex. med BYD HVS, FoxESS (lokalt och moln), HomeWizard Plug-In Battery · Ferroamp EnergyHub med egen Modbus-drivrutin (`ferroamp_modbus`): kan styra men är ej verifierad på riktig hårdvara, så skuggläge först och styrning bara efter uttryckliga intyg från driftsättning på plats, i Inställningar → Styrning (Ferroamp-kortet) eller i YAML (se [docs/batterier-och-vaxelriktare.md](batterier-och-vaxelriktare.md)) · läser: Felicity, SolarEdge, GivEnergy, Huawei Luna, Sonnen, Victron m.fl., samt direkt i nätverket via `driver: ftw` (98 medföljande Sourceful FTW-drivrutiner): ✅ **SAJ (H2/HS2/HS3**, hårdvaruläst), **SAJ eManager, Deye/Sunsynk, Sigenergy, Solinteg, Pixii, Atmoce, Sofar, KSTAR, VARTA, AlphaESS, FoxESS H3-Smart** m.fl. Planeringsstil i fem steg och val om batteriet får sälja till nätet. |
| ☀️ **Solceller** | ✅ SolarEdge · Huawei SUN2000 · Growatt · Sungrow · Fronius · Ferroamp EnergyHub (läser via egen Modbus-drivrutin, exportgräns bara med opt-in i YAML, ej verifierad på riktig hårdvara) · generisk exportgräns (Solis, Solplanet, Sigenergy m.fl.) · direkt via `driver: ftw` (SAJ, Deye, Sigenergy, Solinteg, Atmoce, Sofar, KSTAR, AlphaESS, OpenDTU/Hoymiles m.fl.) |
| ⚡ **Elmätare** | ✅ Tibber Pulse · HomeWizard P1 · P1/HAN-mätare med effekt i HA |
| 🚗 **Elbil** | ✅ Tesla · ✅ Nissan · generisk (valfri HA-entitet) |
| 🔌 **Laddbox** | ✅ Easee · OCPP (t.ex. Charge Amps, cFos, FoxESS) · Sungrow via ha-modbus-manager ([docs](sungrow-wallbox.md), ej provad på hårdvara) · generisk (`switch`/`number`) |
| 🛁 **Spabad** | ✅ Gecko · Balboa (HA-integrationen och BWA Link via MQTT) · Shelly-relä |

### Alla fabrikat

Bara tillverkarna, utan modellnamn. Detaljerna, vad som styrs och vad som bara läses, står i tabellen ovan och på [sajten](https://murre87.github.io/energywizard/#utrustning).

- **🌡️ Värmepump:** Atlantic · Bosch · CTC · Daikin · IVT · Mitsubishi · NIBE · Panasonic · Thermia · alla med en klimatentitet i Home Assistant
- **🔋 Husbatteri:** AlphaESS · Deye · Emaldo · Enphase · Ferroamp · Fox ESS · Fronius · GivEnergy · GoodWe · Growatt · HomeWizard · Huawei · Kostal · KSTAR · Pixii · SAJ · Sigenergy · SMA · Sofar · SolarEdge · Solax · Solinteg · Solis · Sonnen · Sungrow · Sunsynk · Tesla · Varta · Victron
- **☀️ Solceller:** AlphaESS · APsystems · Deye · Enphase · Ferroamp · Fox ESS · Fronius · GoodWe · Growatt · Hoymiles · Huawei · Kostal · KSTAR · Pixii · SAJ · Sigenergy · SMA · Sofar · SolarEdge · Solax · Solinteg · Solis · Solplanet · Sungrow · Victron
- **⚡ Elmätare:** HomeWizard · Tibber · alla P1/HAN-mätare som finns i Home Assistant
- **🚗 Elbil:** Nissan · Tesla · alla bilar som finns i Home Assistant (t.ex. Kia, Škoda, Volkswagen, Volvo)
- **🔌 Laddbox:** Charge Amps · cFos · Easee · Fox ESS · Sungrow · alla OCPP-laddboxar
- **🛁 Spabad:** Balboa · BWA Link (MQTT) · Gecko · Shelly (relä)

Hur batteriet fungerar beroende på dina val, med bilder:
[Har du ett husbatteri?](https://murre87.github.io/energywizard/kunskapsbank/husbatteri.html) ·
värmepumparna: [Så styrs värmepumpen](https://murre87.github.io/energywizard/kunskapsbank/styra-varmepump-efter-elpris.html).

**Flera växelriktare?** Med den generiska soldrivrutinen (`driver: generic_number`) kan `pv_power_w` och `today_kwh`
vara en lista. Lägg till `sum_inverters: true` under `entities` så summeras de. Utan den är listan en reserv i tur och
ordning, t.ex. samma växelriktare via Modbus först och molnet som reserv.

**"Klar senast" från Home Assistant:** varje bil kan få en `ready_by`-entitet (en `input_datetime` med datum och tid,
bara tid, eller en sensor med tidsstämpel) och valfritt `ready_soc` (laddnivå i %). När tiden ligger framåt går den
före veckoschemat, och ändras den räknas laddplanen om direkt:

```yaml
evs:
  - id: bil
    entities:
      ready_by: input_datetime.bil_klar_senast
      ready_soc: input_number.bil_klar_procent   # valfritt, annars 100 %
```

**NIBE utan rumsbörvärde** (t.ex. via nibegw och integrationen Nibe Heat Pump): guiden kopplar värmekurvans
förskjutning (47011) som `curve_offset`, och EnergyWizard styr pumpen med den. Standard är 2 steg per grad kring 20,5 °C
inom −5…+5 (`offset_steps_per_c`, `offset_base_c`, `offset_min`, `offset_max` under `heat_pump:`).

**Egna laster** (t.ex. smartpluggar på tvättmaskin eller bastu) syns som egna rader i "Vad drar strömmen" och räknas
bort från det oförklarade:

```yaml
loads:
  - name: Tvättmaskin
    power: sensor.tvattmaskin_power
  - name: Bastu
    power: [sensor.bastu_l1_power, sensor.bastu_l2_power]   # en lista summeras
```

Saknas ditt märke? De generiska drivrutinerna (`generic_*`) täcker redan de
flesta fall så länge enheten redan fungerar i Home Assistant - ingen egen
protokollkod behövs. För riktigt märkesspecifik styrning - se
`smartbox/drivers/*.py` för gränssnitten och skicka gärna ett bidrag.

Se [ROADMAP.md](../ROADMAP.md) för vad som är nästa rimliga steg och varför.

