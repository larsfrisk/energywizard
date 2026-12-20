### Fixat
- Husbatteri/laddbox (Pavan EW-FY37S): verifieringskortet för hittade husbatterisensorer visas nu även på System-sidan där felet syns, och en tom sökning medan Home Assistant startar om gömmer inte längre kortet i 10 minuter.
- OCPP-laddbox som är ansluten men statuslös får nu färsk status/mätvärden begärd efter boot-svaret, när den blir konfigurerad efter boot, och igen vid varje heartbeat tills den svarar. Entitetshälsa/systemtest säger ärligt "ansluten, status okänd" i stället för frisk/offline, och avvisade TriggerMessage loggas.
- Samma pumpbörvärde skrivs/loggas inte längre varje minut när det inte går att läsa tillbaka; nytt mål går direkt.
- Referenstexten efter "Skicka loggen" översätts nu helt (engelska/tjeckiska).
