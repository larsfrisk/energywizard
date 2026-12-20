# HACS-dörren — status och publicering

Byggd 2026-12-20 på Emils order: tunn HACS-dörr med checklista och
knapp till WD, säkrast möjliga tokenväg.

## Tokenvägen som byggs (exakt)

1. **Dörren** (`custom_components/energywizard/`): kör inne i HA,
   läser entiteter/integrationer direkt. Ingen token frågas, lagras
   eller skickas. Checklistan visas i config flow och som sensor
   på enhetssidan; enhetssidans Besök-knapp (`configuration_url`)
   går till WD.
2. **Tillägg på HAOS:** oförändrat säkrast — `homeassistant_api: true`
   i `ha-addon/smartbox/config.yaml`, Supervisor injicerar
   `SUPERVISOR_TOKEN`, EW når Core API via Supervisorns proxy
   (`smartbox/homeassistant.py`). Ingen manuell token, ingen
   långlivad HA-token i EW. WD nås via Ingress-panelen med
   HA:s inloggning.
3. **Docker utanför HA:** reservväg. Långlivad token skapas i HA och
   klistras bara in lokalt i EW på hemnätverket. Aldrig till molnet,
   aldrig till dörren. Ingen proxy/allowlist behövs eftersom EW
   redan kör lokalt hos användaren; supportåtkomsten har redan
   allowlist + 7-dagarsgräns (`smartbox/ha_support.py`).
   Engångsparning behövs inte på HAOS-vägen och skulle inte göra
   Docker-vägen säkrare än lokal token.

## Varför eget repo

HACS: ett repo = en kategori. Huvudrepot är Dashboard (korten,
`hacs.json` med `filename`), så integrationen kan inte bo där som
HACS-integration. Källkoden bor här i `ha-integration/` och
publiceras till eget publikt repo `murre87/energywizard-ha`
(innehållet i den här mappen = repots rot).

## Publicering (Emil, kopiera-klistra på nucen)

Connectorn får inte skapa repon (403), så:

```bash
gh repo create murre87/energywizard-ha --public \
  --description "EnergyWizard installationsdörr för Home Assistant (HACS): checklista + knapp till WD, ingen token"
```

Sedan kopieras `ha-integration/`-innehållet till repot och pushas.
Därefter kan användare lägga till det som anpassat arkiv,
kategori Integration.

## Halvt / kvar

- Inte provad i riktig HA ännu: config flow, sensor och Besök-knapp
  behöver ett testhus (eller Emils HA) innan den lovas som klar.
- Texter finns på svenska + engelska; övriga 13 språk återstår
  enligt underhållsregeln.
- Checklistan i WD:s startguide (reservväg utan HACS) är inte byggd
  i den här omgången; förkontrollen finns redan i Sök i mitt hem.
- Brand-ikon (`brand/icon.png`) saknas för HACS-katalogen.
