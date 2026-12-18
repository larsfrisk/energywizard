# Laddbox via OCPP — direkt till EnergyWizard

EnergyWizard har en inbyggd OCPP 1.6J-server. En laddbox som pratar OCPP
(Fox, Wallbox, go-e, GARO, DEFA, NexBlue, Charge Amps m.fl.) kan kopplas
direkt till EnergyWizard — ingen Home Assistant-integration (HACS
`lbbrhzn/ocpp`) behövs, och laddboxen behöver inte finnas i Home Assistant
alls.

## Så kopplar du in den

1. Öppna **Inställningar** i EnergyWizard. Kortet **Laddbox via OCPP**
   visar adressen, t.ex. `ws://192.168.1.50:9000/<laddboxens id>`.
2. Skriv adressen som OCPP-server i laddboxens app eller inställningar.
   Sista delen är laddboxens eget id — välj något enkelt, t.ex.
   `fox-laddbox`. Välj **OCPP 1.6J** om boxen frågar (inte 2.0.1).
3. Starta om laddboxen om den kräver det. När den kopplat upp sig dyker
   den upp i kortet med märke, modell och status.
4. Tryck **Lägg till som laddbox**. Sedan går den att välja till bilen
   (t.ex. en manuell bil under Dina bilar).
5. Börja i **skuggläge** och verifiera som vanligt innan skarp styrning.
   Styrningen är ännu inte verifierad på riktig hårdvara.

## Hur styrningen fungerar

- Strömgränsen sätts med OCPP `SetChargingProfile` i ampere: under en
  pågående session som TxProfile, annars som laddboxens tak
  (ChargePointMaxProfile).
- 0 A pausar laddningen (sessionen lever kvar och fortsätter när gränsen
  höjs). Gränser under 6 A höjs till 6 A — IEC 61851 levererar inte lägre.
- Status, effekt, ström, energi och laddnivå (om boxen skickar SoC) läses
  ur boxens StatusNotification/MeterValues.
- En laddbox som kopplat upp sig men inte lagts till får inga kommandon.
  I skuggläge skickas ingenting, som för alla andra laddboxar.

## Säkerhet

Servern lyssnar på port 9000 på det lokala nätverket (`EW_OCPP_PORT=0`
stänger av den). OCPP 1.6 utan TLS har ingen inloggning — samma förtroende
som resten av hemnätet. **Öppna aldrig port 9000 mot internet** (ingen
portforwarding i routern).

Alternativet via Home Assistant (`lbbrhzn/ocpp` + Sök i mitt hem) fungerar
fortfarande för den som redan har boxen där.
