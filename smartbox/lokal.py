"""lokal.py - den här utgåvan av EnergyWizard körs helt lokalt (Lars Frisks gren `lokal`).

Allt som i originalet pratar med EnergyWizards egna servrar är borttaget eller avstängt här:
molnplaneraren, registreringen, telemetrin, felrapporterna, supportåtkomsten, begäran om logg,
veckobrevet, versionsfrågan och uppslaget av ortnamn. Planering och styrning sker alltid i huset.

Kvar på nätet: elpriser och väderprognos, och det användaren själv kopplat in (Home Assistant,
notiser, myUplink, Easee). Tesla-sidans karta hämtar kartbilder från OpenStreetMap i webbläsaren när
sidan öppnas (Lars val 2026-12-22). OpenStreetMap ser då ungefär vilket område som visas.

LOKAL är en konstant med flit: det finns ingen inställning, miljövariabel eller serversvar som
kan slå på molnet igen. Testerna för originalets beteende släcker den i tests/conftest.py.

install() är ett extra skyddsnät: om en framtida sammanslagning råkar ta med ett nytt anrop till
en spärrad värd stoppas det innan något lämnar huset, och det syns i loggen.
"""
from __future__ import annotations

from urllib.parse import urlsplit

LOKAL = True
MESSAGE = "Avstängt i den här lokala versionen. Ingenting skickas."

# Värden och alla underdomäner.
BLOCKED_HOSTS = (
    "profitalgos.com",             # molnplanerare, telemetri, versionsfråga, veckobrev
    "nominatim.openstreetmap.org",  # ortnamn ur husets koordinater
    "murre87.github.io",           # versionspekare
)
_BLOCKED_GITHUB_API = "/repos/murre87/"
_installed = False
_logged: set = set()


class BlockedHost(OSError):
    """Ett anrop till en spärrad värd stoppades. OSError: anroparna hanterar det som ett vanligt nätfel."""


def blocked(url) -> bool:
    try:
        parts = urlsplit(str(url))
        host = (parts.hostname or "").rstrip(".").lower()
    except ValueError:
        return True
    if any(host == h or host.endswith("." + h) for h in BLOCKED_HOSTS):
        return True
    return host == "api.github.com" and parts.path.lower().startswith(_BLOCKED_GITHUB_API)


def check(url) -> None:
    """Kastar BlockedHost om adressen är spärrad. Loggar värden en gång, aldrig hela adressen."""
    if not (LOKAL and blocked(url)):
        return
    try:
        host = urlsplit(str(url)).hostname or "?"
    except ValueError:
        host = "?"
    if host not in _logged:
        _logged.add(host)
        print(f"🔒 Lokal version: stoppade ett anrop till {host}. Ingenting skickades.")
    raise BlockedHost(f"spärrad värd: {host}")


def install() -> None:
    """Spärren läggs under requests och urllib. Omdirigeringar går samma väg och kontrolleras också."""
    global _installed
    if _installed:
        return
    _installed = True
    import urllib.request

    import requests

    send = requests.Session.send
    urlopen = urllib.request.OpenerDirector.open

    def _send(self, request, **kwargs):
        try:
            check(request.url)
        except BlockedHost as e:
            raise requests.exceptions.ConnectionError(str(e)) from None
        return send(self, request, **kwargs)

    def _open(self, fullurl, *args, **kwargs):
        check(getattr(fullurl, "full_url", fullurl))
        return urlopen(self, fullurl, *args, **kwargs)

    requests.Session.send = _send
    urllib.request.OpenerDirector.open = _open
