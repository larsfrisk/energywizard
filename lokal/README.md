# EnergyWizard Lokal

Lars Frisks utgåva av [EnergyWizard](https://github.com/murre87/energywizard) av murre87. Licens: AGPL-3.0, samma som originalet.

All planering och styrning sker i huset. Molnplaneraren, registreringen, telemetrin, felrapporterna, supportåtkomsten,
veckobrevet, versionsfrågan och uppslaget av ortnamn är borttagna. Elpriser och väderprognos hämtas fortfarande från nätet,
och det du själv kopplat in (Home Assistant, notiser, myUplink, Easee) fungerar som förut.

`smartbox/lokal.py` håller låset och en spärr som stoppar anrop till originalets servrar. `tests/test_lokal.py` fäller bygget om
ett sådant anrop kommer tillbaka.

## Installera

1. I forken på GitHub: öppna **Actions**, slå på arbetsflöden och kör **lokal** på grenen `lokal`. Vänta tills det är grönt.
2. På GitHub under **Packages → energywizard-lokal → Package settings**: ändra synligheten till **Public**.
3. I Home Assistants appbutik: lägg till förrådet `https://github.com/larsfrisk/energywizard#lokal`.
4. Installera **EnergyWizard Lokal**. Starta den inte.

## Flytta datat

Gör en full säkerhetskopia i Home Assistant först. Den gamla appen ska vara igång när skriptet startar.

```
mkdir -p /tmp/ew && cd /tmp/ew
for f in flytta.sh flytta_filer.py; do curl -fsSLO https://raw.githubusercontent.com/larsfrisk/energywizard/lokal/lokal/$f; done
bash flytta.sh --dry
bash flytta.sh
```

`--dry` ändrar ingenting. Skriptet stoppar den gamla appen, stänger av dess autostart, kopierar databas, historik och inställningar
och kontrollerar kopian. Telemetri-id och molnnyckel följer inte med. Går något fel startas den gamla appen igen.

Starta sedan EnergyWizard Lokal. Den börjar i skuggläge: den räknar men styr inget. Kontrollera historik och plan, och slå på skarp styrning.

**Kör aldrig båda apparna samtidigt.** De använder samma portar, så den andra startar normalt inte, men lita inte på det.

## Gå tillbaka

Stoppa EnergyWizard Lokal och stäng av dess autostart. Slå på autostart för originalet och starta det. Dess data är orört sedan flytten.

## Ta in ändringar från originalet

```
git fetch origin && git checkout lokal && git merge origin/main
python -m pytest -q
```

Höj sedan `version` i `ha-addon/smartbox/config.yaml` och lägg en rubrik överst i `CHANGELOG.md`. Egen numrering: år.månad.löpnummer.

## Bygget

`lokal.yml` kör testerna på fyra maskiner och bygger appen samtidigt. Versionen publiceras först när allt är grönt.
Appen byggs i två delar: grunden (`Dockerfile.bas`, Postgres och Python-paketen) återanvänds tills den ändras eller månaden tar slut,
och koden (`Dockerfile`) läggs ovanpå. Därför hämtar Home Assistant bara lite vid en vanlig uppdatering.
