# Separat kortarkiv `energywizard-cards` (#736) – förberett, beslut väntar

Status: förberett lokalt 2026-12-08, **inget arkiv skapat än**. Den här sidan är
underlaget för beslutet och körschemat om svaret blir ja.

## Problemet

Marknadsplatsen (HA 2026.11+) vägrar det här arkivet för korten: det innehåller
också EnergyWizard-appen (`repository.yaml` + `ha-addon/`), och ett arkiv kan
bara vara en sak i taget. Rapportören i #736 fick svaret att arkivet
"innehåller appar". Dokumentationen rättades i PR #755 (manuell väg anvisas),
men den riktiga fixen är ett eget arkiv för korten.

## Förslag: genererad spegel, källan stannar här

Källan förblir `ha-cards/` i det här arkivet, där sensorns schema
(`smartbox/ha_card_feed.py`) och testerna bor. `energywizard-cards` blir en
genererad spegel som aldrig redigeras för hand:

```
python scripts/sync_ha_cards_repo.py --out ../energywizard-cards
python scripts/sync_ha_cards_repo.py --out ../energywizard-cards --check
```

Skriptet skriver hela arkivet deterministiskt, vägrar skriva i app-arkivet
eller i en okänd icke-tom katalog, och `--check` avslutar med 1 vid minsta
avvikelse (saknad/ändrad/extra fil). `tests/test_sync_ha_cards_repo.py`
vaktar innehållet. Alternativet – att flytta källan till kortarkivet – skulle
skilja korten från sensorschemat och testerna här, och varje schemaändring
skulle kräva två arkiv i takt. Spegelmodellen kostar en synk + release per
kortändring i stället.

## Innehållet i kortarkivet (genererat)

```
README.md                              (ur ha-cards/README.md, installationsväg utbytt)
hacs.json                              (name, filename, render_readme, homeassistant 2024.1.0)
dist/energywizard-cards.js             (samma fil som ha-cards/ och dist/ här)
preview.html                           (laddar dist/energywizard-cards.js)
LICENSE                                (AGPL-3.0, samma som här)
.github/workflows/validate.yaml        (hacs/action, category: plugin)
.github/workflows/release.yaml         (bifogar dist-filen till varje release)
.energywizard-cards-sync.json          (källcommit + sha256 per fil)
```

Filnamnet `energywizard-cards.js` är arkivnamnet + `.js`, vilket är exakt vad
Marknadsplatsen letar efter (release-asset först, sedan rot, sedan `dist/`).
Inget `repository.yaml`, ingen `ha-addon/`, inga `custom_components/` – arkivet
är enbart Dashboard/plugin. Krav enligt Home Assistant Contributors
(marketplace/guides/dashboard, marketplace/reference/repository-structure):
publikt arkiv, `hacs.json` + README i roten, beskrivning och topics på GitHub,
issues påslagna, releaser rekommenderade (krävs för katalogen), README med
bilder för katalogkontrollen.

## Att göra vid skapandet (Emil, en gång)

1. Skapa publikt `murre87/energywizard-cards` (namnet är ledigt, kontrollerat
   2026-12-08). Beskrivning, t.ex. "EnergyWizard-kort för Home Assistant –
   Hemmet, Värme, Bil, Ekonomi, Sol och batteri, Varmvatten och spabad".
   Topics: `home-assistant`, `hacs`, `lovelace`, `dashboard`, `energywizard`.
   Issues påslagna.
2. Kör synkskriptet mot en lokal klon, committa, pusha. Workflow-filerna
   följer med i den första pushen (Muse-appen kan inte pusha workflows).
3. Kontrollera att Validate-workflowen (HACS-actionen) blir grön utan
   `ignore`. Kända risker: `images`-kontrollen vill ha bilder i README –
   My-länksbadgen är en bild, men riktiga skärmbilder av korten saknas ännu
   och bör tas (ur `preview.html` eller en riktig HA) före katalogansökan.
4. Publicera första releasen, t.ex. `v0.1.0` (matchar `EW_VERSION` i kortfilen;
   höj den i `ha-cards/energywizard-cards.js` före synk vid varje release så
   att tagg och fil säger samma sak). Releasejobbet bifogar kortfilen.
5. Testa i riktig HA: lägg till arkivet i Marknadsplatsen (2026.11+) och via
   HACS (2026.10 och äldre), installera, kontrollera att alla sex korten
   laddar och att resursen pekar på
   `/local/community/energywizard-cards/energywizard-cards.js`.
6. Uppdatera dokumentationen här: `README.md` och `ha-cards/README.md`
   anvisar det nya arkivet, testet
   `test_marknadsplatsen_lovas_inte_nar_arkivet_innehaller_appen` skrivs om,
   och #736 besvaras/stängs med den nya vägen.
7. Valfritt, senare: ansök till katalogen (hacs/default, filen `plugin`) så
   korten syns för alla utan länk. Kräver grön HACS-action utan ignore,
   publicerad release och README-bilder; granskningen tar enligt HACS
   månader. Tills dess fungerar "lägg till från länk".

## Befintliga HACS-användare

De som installerat via det här arkivet har resursen under
`/hacsfiles/energywizard/`. Migrering: ta bort den gamla installationen i
HACS, lägg till `energywizard-cards` i stället. Kortkonfigurationen på
dashboarden ändras inte (samma `custom:energywizard-*-card`-namn), och
kortfilen vaktar mot dubbelregistrering, så en överlappning under bytet
kraschar inte. Behåll `hacs.json` + `dist/` här under en övergångsperiod så
gamla installationer inte får fel vid uppdateringskontroll; ta bort dem först
när dokumentationen pekat på nya arkivet ett tag. Det är ett eget beslut då.

## Releaseflöde framåt

1. Ändra kortet i `ha-cards/`, kopiera till `dist/` (testet vaktar), höj
   `EW_VERSION` om det är en release.
2. Synka till kortarkivet, `--check` grön, committa med källcommiten i
   meddelandet, pusha.
3. Publicera release med tagg `v<EW_VERSION>`; asseten bifogas automatiskt.
   Marknadsplatsen/HACS erbjuder uppdateringen utifrån releasen.

## Beslut som behövs

1. Skapa `murre87/energywizard-cards`? (ja/nej)
2. Namnet – förslaget matchar filnamnet exakt; annat namn kräver
   `filename`-nyckeln (finns redan) men tappar den automatiska träffen.
3. Synkmodell – genererad spegel med källan här (förslaget), eller flytta
   källan till kortarkivet?
4. Felrapportering – förslaget i den genererade README:n pekar på det här
   arkivets issues (kort + sensor ihop); issues måste ändå vara påslagna i
   kortarkivet för katalogen.
