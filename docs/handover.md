# Handover – EnergyWizard (uppdaterad 2026-12-18 eftermiddag)

Läs den här filen först om du tar över. Verifiera live före varje påstående –
mergat/deployat ändras ofta. Rapportera gjort / halvt / ej gjort separat, på
svenska. Krymp aldrig scope tyst. Frågar Emil "varför" eller säger
read-only: rotorsak först, ingen fix förrän han säger "kör".

Uppdatera filen vid varje version och beslut, så nästa AI kan ta över när som helst.

## Gjort och mergat 2026-12-18
Deploy av eftermiddagens PR:er på Emils NUC och hos Anton är **inte verifierad** från molnet.

| PR | Vad | Issue |
|---|---|---|
| #1043/#1044 | Verifiering: "Verifiera igen" borta, kvitto giltigt, auto-heal (deployat, verifierat) | |
| #1051 | Molnplaneraren på hos Emil (deployat) | |
| #1052 + drivers #29 v0.3.16 | Alla drivers ska kunna styra: Homey fas 1, Sigrin/Qvantum, Ferroamp-profil, Sungrow dual | #1046–#1050 öppna |
| #1053 | "Skicka loggen" på felställen, litet hus-ID (deployat, verifierat) | |
| #1055 | Gamla #1036 (drivrutiner-alla) mot main, Ferroamp idrifttagningskort (Styrning), Homey-upptäckt + YAML-förslag. #1036 stängd | #1046, #1049 |
| #1056 | ML-börvärde vid kurvförskjutning: snitt i stället för frusen 20,0 | #1054 stängd |
| #1058 | Priskälla från HA:s inbyggda Nord Pool och Tibber (tjänsteanrop) | #1041 stängd |
| #1060 | Robusthet: kontaktlarm (mätare 30 min, laddbox 2 h, bil 6 h, sol 26 h), vakthund startar om hängd motor efter 30 min (exit 70, run.sh loopar), Pausa släpps vid urkoppling, sommarstrategi-byte återställer läge 4/värmestopp, SIGTERM släpper sol-gräns | audit-fynd 1–5 |
| #1061 | Säkringskortet: undre gräns ur uppmätt fasström 30 dygn | #1013 del |
| #1062, #1057, #1064, #1067, #1069 | Sajt/README: engelska skärmdumpar, ombyggd sajt, kort README, engelska som standard | |
| #1063, #1066, #1068 | Husanimering: Emils beslut = flödesförslag **E och F valbara på dator, G på mobil**; gamla A–D borttagna; bred Översikt: hus vänster, planklocka + elpris höger. Artefakt med förslagen: https://claude.ai/artifact/ChP34KqnL8pY6qdK4S6J2W | |

PR #1059 (maxbredd på husbilden) stängdes utan merge; ersatt av #1063/#1066/#1068.

- #1070: MQTT-brokern föreslås från Home Assistant (Supervisorns mqtt-tjänst
  i tillägget, annars HA:s MQTT-integration). Sparas först när ägaren trycker
  "Använd den"; lösenordet lämnar aldrig servern. Tillägget har `services: [mqtt:want]`.

## Pågår
- #1013 elområde: ingen tyst SE3-default längre. Förslag ur HA:s prissensor
  eller hemmets position (ungefärliga SE1–SE4-gränser, varning nära gräns),
  bekräftas under Elpris (`smartbox/price_area_guess.py`).
- Plug and play #1012–#1025 tas en i taget (Emil: "ta alla men 1 och 1").

## Halvt – påstå aldrig mer än detta
- #1046–#1050: ingen av de nya drivrutinerna är hårdvaruverifierad. All ny
  styrning är shadow-first. Ferroamp-kortet och Homey-upptäckten finns nu,
  men Homey saknar guide och Sungrow slave-skrivning i äkta master/slave är obevisad.
- #1013: säkringsgräns, MQTT och elområdesförslag klart; energipanel, ort,
  land/tidszon/valuta och storleksförslag fanns redan (#1036). Kvar: HA-token
  via Supervisor/mDNS i Docker, områdesnamn i guiden, klart-när-kriterierna
  ej verifierade på riktigt hus.
- #981: koden mergad (drivers v0.3.12); live-koll på odlan/NUC återstår.
- #984: byggt i #999; Emils visuella koll på odlan återstår.
- Vakthundens omstartsloop (#1060) är inte provad på riktig HAOS.
- Grå-linje-buggen i `.flowline` (CSS): klassen finns inte längre på main
  efter #1066. Emil behöver bekräfta visuellt att den gråa linjen är borta.
- Visuell mobilkoll för Emil: loggknapp, litet hus-ID, bock/radio,
  kundportalen (planner PR #18), husanimering E/F/G.
- Molnplanerare: api_version-handskakning, molnversion i WD och
  kostnadsinställningar på tråden återstår.
- Externa källor: fruset värde kan passera som färskt, Growatt-summan kan
  tappa en växelriktare, Pulse-frysning upptäcks sent.
- Lampor D: funktion komplett, inte kompakt lista. Veckobrev: innehåll för hand.
  Android-versionsavisering klar server-side, appens egen koll kvar.
- Möjlig konflikt (inte ändrad): timed_override avslutar `spa_force_eco`
  efter 24 h, medan Antons manuella eco ska ligga kvar. I praktiken tvingar
  gpm eco ändå när målet är ≤ 10 °C-golvet. Bevaka hos Anton.

## Ej gjort / väntar
- Plug and play #1012, #1014, #1016, #1018, #1020–#1023, #1025.
- #986 anonym felrapportering: väntar Emils designgodkännande.
- Variantval: Inställningar, Nyheter + Om, ewapp/Android-omdesign – bygg först efter Emils val.
- Anton: Kia saknar SOC/completed-bevis (seeda aldrig manuellt), legionella
  60 °C ej uppmätt, Duplicati-fel, ddclient-varning, mobilappen 8502 på http.
- HA-token klistrad i chatten 2026-12-16: revokering obekräftad. Använd den
  aldrig, påminn Emil.
- Andra användare väntar hårdvaruverifiering: Anton Solinen (inte odlan),
  Pavan Varsani Perth (Fox), Sungrow-huset b46ddff9, jesryn Nibe S1256.
- energywizard-android #18: röd build, hör till Android-tråden.

## Regler som aldrig får brytas
- Anton (odlan, Emils bror): VIP premium gratis för alltid. Spa-mål aldrig
  över 10 °C utan Antons beslut; manuell eco PÅ är avsiktlig. Innegivare
  Matkällare + Tvättstuga. Pump Thermia Atria Optimum 8 kW via Husdata H66
  på 192.168.1.227. Kia 1-fas, max 16 A / 3,3 kW, 11,26 kWh.
- Inget husbatteri hos Anton eller Emil – antyd det aldrig.
- Plug and play: systemet hittar själv fel/nya entiteter och erbjuder ett
  tryck med rekommendation, aldrig dubbel styrning, aldrig tyst sparande.
- AGPL-basen förblir gratis/lokal och ostympad. Premium = privat molnplanerare.
  Elstöd är uppskattat stöd, aldrig "stödtjänster". Bara verkliga siffror.
- Design Nordisk blå, platt, ingen glas/gradient. Förklaringsbalk A längst
  ner, inga ?-knappar. WD mobil aldrig sidledsscroll. Rör inte innehållet i
  "Just nu", beslutsrubriken eller snittpriset.
- `smartbox/drivers/thermia_pump.py` (och övriga drivers) är vendored:
  fixa i energywizard-drivers, höj VERSION, tagga, synka med
  `scripts/sync_drivers.py --bump`. Planner har ingen publicerad image:
  bygg om `energywizard-planner:local` från main.
- NUC: kolla last och fritt RAM före tunga jobb; stoppa (inte pausa) tunga
  containrar. `watchtower` och `profitalgos-worker` står stoppade – rör ej.
- Merga direkt när CI är grön inom beställd omgång; nya/okända PR:er mergas inte på eget bevåg.

## Praktiskt för nästa AI
- Lokala tester: `service postgresql start` (lösen "test"),
  `POSTGRES_HOST=localhost python3 -m pytest -q -p no:cacheprovider`
  (~6 min, 4848 gröna 2026-12-18). elprisetjustnu.se blockeras i molnet – ofarligt.
- Nya svenska UI-texter och felsträngar behöver en- och cs-poster i
  `smartbox/i18n/*.json` (tests/test_i18n_coverage.py).
- Ändringslogg: fragment i `changelog.d/`, rör aldrig CHANGELOG.md.
- `sensor_log.avg_w_l1..3` är fasströmmar i ampere trots namnet.
