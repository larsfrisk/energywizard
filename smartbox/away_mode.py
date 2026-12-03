"""Bortaläge (#557). Motorn läser redan away_mode_enabled: huset frostskyddas, varmvatten och spabad vilar,
och en hemkomsttid startar uppvärmningen innan man är tillbaka. Den här modulen avgör bara vad ett kommando
Hemma eller Borta betyder. Den rör inte databasen.
"""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

SWE = ZoneInfo("Europe/Stockholm")
OPTIONS = ("Hemma", "Borta")
MAX_DAYS = 60
KEEP = object()


def enabled_of(option) -> bool | None:
    """True för Borta, False för Hemma. None om alternativet är okänt."""
    if isinstance(option, bool):
        return option
    text = str(option if option is not None else "").strip().lower()
    if text in ("borta", "away", "true", "1", "on"):
        return True
    if text in ("hemma", "home", "false", "0", "off"):
        return False
    return None


def choice(enabled: bool) -> str:
    return "Borta" if enabled else "Hemma"


def _aware(when: datetime, now: datetime) -> datetime:
    if when.tzinfo is None:
        when = when.replace(tzinfo=now.tzinfo or SWE)
    return when


def parse_return(raw, now: datetime) -> datetime | None:
    """Tomt betyder ingen hemkomsttid. Annars en tid framåt, högst 60 dygn. Naiv tid är svensk tid."""
    if raw is None:
        return None
    if isinstance(raw, datetime):
        when = raw
    else:
        text = str(raw).strip()
        if not text:
            return None
        try:
            when = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as e:
            raise ValueError("Hemkomsttiden går inte att läsa") from e
    when = _aware(when, now)
    now = _aware(now, now)
    if when <= now:
        raise ValueError("Hemkomsttiden måste ligga framåt i tiden")
    if when > now + timedelta(days=MAX_DAYS):
        raise ValueError("Hemkomsttiden kan ligga högst 60 dygn framåt")
    return when


def transition(option, current_return, new_return=KEEP):
    """(på, hemkomst) efter kommandot, eller None om alternativet är okänt.

    Hemma släcker alltid hemkomsttiden. Borta utan ny tid (new_return är KEEP) behåller den som redan finns,
    så att en knapp i Home Assistant inte skriver över tiden appen har satt.
    """
    enabled = enabled_of(option)
    if enabled is None:
        return None
    if not enabled:
        return False, None
    if new_return is KEEP:
        return True, current_return
    return True, new_return


def block_reason(*, away: bool, shadow: bool, manual: bool) -> str:
    """Varför frostskyddet på 15 °C inte skickas till pumpen. Tomt när kommandot kan utföras."""
    if not away:
        return ""
    parts = []
    if manual:
        parts.append("Pumpen står i manuellt driftläge, så frostskyddet på 15 °C skickas inte.")
    if shadow:
        parts.append("Skuggläge är på, så börvärdet skrivs inte till pumpen.")
    return " ".join(parts)


def journal(enabled: bool, when: datetime | None) -> str:
    if not enabled:
        return "Hemma: bortaläget av. Värme, varmvatten och spabad följer planen igen."
    if when is None:
        return "Borta: huset frostskyddas på 15 °C. Varmvatten och spabad vilar tills du väljer Hemma."
    stamp = _aware(when, datetime.now(SWE)).astimezone(SWE).strftime("%Y-%m-%d %H:%M")
    return f"Borta till {stamp}: huset frostskyddas och värms upp inför hemkomst."
