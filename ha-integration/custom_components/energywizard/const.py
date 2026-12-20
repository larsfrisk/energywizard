"""Konstanter för EnergyWizard-dörren.

Dörren är tunn med flit: den kör inne i Home Assistant, läser bara det
Home Assistant redan vet (entiteter och integrationer) och visar en
checklista + en knapp till EnergyWizards webbgränssnitt (WD).
Den frågar aldrig efter en HA-token och skickar ingenting till molnet.
"""

DOMAIN = "energywizard"
NAME = "EnergyWizard"

# Sensorn som EnergyWizard-motorn publicerar varje minut när den kör
# (smartbox/ha_card_feed.py i huvudrepot). Finns den och svarar den,
# kör EnergyWizard redan — oavsett om det är som tillägg eller Docker.
EW_SENSOR = "sensor.energywizard_kort"

# Standardadress till WD för Docker-drift på samma värd som HA.
# Som tillägg nås WD i stället via HA:s sidomeny (Ingress, panelen
# "EnergyWizard") och HA:s inloggning gäller — ingen extra adress behövs.
DEFAULT_WD_URL = "http://homeassistant.local:8503"

CONF_WD_URL = "wd_url"

# Integrationer som betyder att elpriser redan finns i HA.
PRICE_DOMAINS = ("nordpool", "tibber", "entsoe", "energidataservice", "spotprice")
# Integrationer som oftast betyder laddbox / elbil.
CHARGER_DOMAINS = ("zaptec", "easee", "wallbox", "ocpp", "charge_amps", "garo")
# Integrationer som oftast betyder solceller / husbatteri.
SOLAR_DOMAINS = (
    "solaredge", "huawei_solar", "ferroamp", "sungrow", "growatt",
    "foxess", "solis", "deye", "sigenergy", "fronius", "kostal",
)
