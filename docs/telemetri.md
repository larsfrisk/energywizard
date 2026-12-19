# Telemetri och veckobrev

[← Tillbaka till README](../README.md)

## Telemetri (alltid på i EnergyWizards byggen)

**Telemetrin är alltid påslagen i EnergyWizards egna byggen och har ingen avstängning.** Vill du inte dela det som står
nedan, använd inte de byggena. EnergyWizard är fri programvara under AGPL-3.0: du får ändra koden, även ta bort
telemetrin, och använda och sprida den ändrade versionen enligt licensen. Den hjälper utvecklaren att se vilken utrustning som används och att hitta fel hos andra innan de behöver höra av sig.
Skickas en gång per dygn och vid start, till `https://energywizzard.profitalgos.com/telemetry`:

- **Ett slumpat installations-ID** (skapas vid första start och sparas i `/data/energywizard.json`, skickas hashat). Inget som går att koppla till dig.
- **Utrustningen:** drivrutin per kategori, märke och modell enligt Home Assistants enhetsregister, t.ex. `heatpump:generic_climate@NIBE#S1255`, `meter:ha@Tibber`, och var innetemperaturen kommer ifrån (givare i HA, värmepumpens givare eller ingen). Inga entitets-ID:n.
- **Inställningar:** priskälla, land, om batteriet styrs eller bara läses (och vilken förinställning), skuggläge och tidstariff på/av.
- **Ungefärliga storlekar:** batteri och elbil i intervall (t.ex. `10-15kWh`), huvudsäkringen i ampere.
- **Temperaturer:** inne och ute, avrundade till hela grader, en gång per dygn.
- **Besparing:** vad styrningen (tajmning och spabad) sparat innevarande månad och sedan start, total nytta inkl. solel separat, samt räknade dygn och uppskattningsnivå (samlar data under 30 dygn, uppskattad månadstakt 30–59 dygn, fast månadsvärde från 60 dygn), avrundat till hela tiotal i din valuta, en gång per dygn. Inga elpriser eller förbrukning, bara de avrundade summorna.
- **Fel:** var i koden ett fel uppstod (`modul.funktion`) och feltypen (t.ex. `ConnectionError`), högst en gång per dygn och fel. **Aldrig feltexten**, eftersom den kan innehålla adresser eller namn. Felen samlas och blir automatiskt ärenden här på GitHub (etiketten `auto-fel`), utan något som pekar ut ett hus.
- Versionsnummer och en tidsstämpel.
- **Installationssteg och kommandokvitto** (sedan 2026-12-17): vilka steg installationen nått (installerad, skanning körd, utrustning sparad, mätare/innegivare vald, verifiering öppnad/godkänd, skuggläge, skarp styrning, första kommandot lyckades, aktiv efter 7 dygn) med sekunder sedan mätningen började, läget (skuggläge/skarp), och antal kommandon per typ som bekräftats, avvisats eller fått timeout. Bara namn ur fasta listor — inga entitets-ID:n, inga värden. Det visar var installationer fastnar, så onboarding kan lagas där det faktiskt behövs.

Aldrig i dygnsrapporten: namn, adress, plats, IP-adresser i innehållet, andra mätvärden, elpriser, avgifter eller historik.
En sanerad logg för de senaste 14 dygnen skickas bara när en administratör bett om den. Som standard går den då iväg. Under Inställningar kan du kräva att appen frågar dig först. Se `smartbox/telemetry.py`
för exakt vad som skickas och `telemetry-collector/` för mottagaren.



## Anonym felrapportering (#986, på från början, går att stänga av)

En gång per dygn skickar motorn en rapport till samma samlare (`/ingest/genomlysning`). Exakt fält, inget annat:

```json
{"id": "<slumpat id, 32 hextecken>", "findings": [{"code": "spa_enabled_without_entities", "equipment": "spa"}],
 "equipment": ["heat_pump", "spa"], "version": "1.2.3", "price_area": "SE3"}
```

- Felkoderna kommer ur en fast lista i `smartbox/genomlysning.py` (CODES), utrustningstyperna ur EQUIPMENT_TYPES.
- Id:t är eget och slumpat. Det hör inte ihop med telemetrins id, e-post eller registrering, och raderas när rapporteringen stängs av.
- Ingenting skickas förrän användaren sett exakt nästa rapport under Inställningar → Appen.
- Samlaren kräver exakt schema och en HMAC-signatur med nyckeln som följde med id:ts första rapport. Den tar högst 3 rapporter per id och dygn och högst 300 nya id:n i timmen, loggar ingen IP-adress för rapporterna och raderar dem efter 90 dagar.
- Administratörer ser bara antal hus per felkod: `GET /api/genomlysning?days=7`.

## Veckobrev (valfritt)

Vill du få en kort sammanfattning av nyheterna i EnergyWizard varje torsdag kl 11 kan du skriva in din e-postadress i appen (första sidan eller
Inställningar › Appen) eller i installationsguiden. Du bekräftar via ett mejl och kan avsluta med länken i varje brev. Adressen används bara
till veckobrevet, lämnas inte vidare, raderas när du avslutar och kopplas inte till telemetrin. Personuppgiftsansvarig är EnergyWizards skapare.
Se [newsletter/README.md](../newsletter/README.md).

