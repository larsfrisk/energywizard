"""Skugglägesrapporten som säljer (Emil 2026-12-15, punkt 2) + beslutet efter
14 dygn (variant A "Beslutet först", Emil 2026-12-17).

Skuggläget har ett utgångsdatum: 14 dygn efter start (shadow_since +
shadow_decision_due_ts i ew_settings) visas beslutskortet överst i wd/ewapp -
"så här mycket hade styrningen sparat", tydligt märkt SIMULERING med intervall,
aldrig fakta (EnergyWizard har inte styrt något än). Siffrorna är samma
savings.total_benefit som 30/60-rapporten nedan, skalade med samma formel;
styrning separat från solel och statligt elstöd, total nytta alltid labelad.
Intervallet räknas ur dygnsvariationen i tajmningen (savings.daily_rows) när
den finns, annars grovt ±50 % och märkt som grovt. Väg vidare: "Granska
verifieringen" (öppnar #953-flödet, skarp styrning startas aldrig direkt här)
eller "Stanna i skuggläge 14 dygn till" (utgångsdatumet flyttas fram, beslutet
återkommer då). Notis vid utgångsdatumet går via befintlig push
(notifier.send_emil: UnifiedPush-appen/HA-telefonen); finns ingen kanal
misslyckas utskicket ärligt, provas igen nästa dygn och kortet visas ändå vid
nästa besök - inget utskick lovas som inte sker.

Efter 30 räknade dygn i skuggläge får hushållet en automatisk rapport: "så här ser det
ut i ditt hus". Siffrorna är samma som Sparat-kortet (savings.py total_benefit, samma
formel överallt): styrningsbesparingen (tajmning + spa) är huvudvärdet, total nytta
inkl. solel visas separat, och solel/elstöd blandas aldrig in i styrningen. Nivåerna
är savings egna: under 30 räknade dygn ingen rapport (samlar data), 30-59 dygn
uppskattad månadstakt och märkt som uppskattad, 60+ dygn fast månadsvärde.

Ärlighet om vad siffran är: i skuggläge har EnergyWizard ännu inte styrt något, så
rapporten säger det rakt ut och pekar på vad som händer när skarp styrning slås på
(och vad registrering ger). Den påstår inte att EnergyWizard redan sparat pengarna.
Inga lås: grunden och säkerhetsspärrarna fungerar utan registrering och utan rapporten.

Anti-spam som portal_notify.py:
- bara hushåll i skuggläge (env-tvingat skuggläge får kortet men ingen notis, eftersom
  skarp styrning inte kan slås på därifrån - samma regel som shadow.maybe_nudge),
- en notis vid 30 dygn och en uppdaterad vid 60 dygn, sedan aldrig igen (ett hus som
  redan passerat 60 får bara 60-rapporten, inte båda),
- bara dagtid (10-20 lokal tid), högst ett försök per dygn tills den levererats,
- kortet går att klicka bort ("Inte nu") och då kommer inga fler rapportnotiser,
- notiskategorin "system" stänger av notisen (notify_prefs.py via notifier.py).

Rapportkortet visas i webdashboarden och ewapp tills det klickas bort eller skarp
styrning slås på. Texterna är klarspråk på svenska och översätts via i18n-ordlistan
(en/cs); ordet MPC används aldrig.
"""
import os
import time

RETRY_DAYS = 1
MILESTONES = (30, 60)
DECISION_DAYS = 14          # skugglägets utgångsdatum: beslut efter 14 dygn
EXTEND_DAYS = 14            # "stanna 14 dygn till" flyttar utgångsdatumet så här långt
MIN_COUNTED_DAYS = 7        # färre räknade dygn än så: ingen krona visas, bara ärlig text


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def build_report(benefit) -> dict | None:
    """Rapporten ur savings.total_benefit-dictet, eller None under 30 räknade dygn.

    Månadsvärdena tas ur benefitets egna fält (samma formel som Sparat-kortet:
    periodmatchat mot de räknade dygnen, exkl. tillfälligt elstöd). Saknas fälten
    räknas de med samma formel ur totalerna, aldrig ur en annan period."""
    if not isinstance(benefit, dict):
        return None
    days = int(_num(benefit.get("days")) or 0)
    if days < 30:
        return None
    level = benefit.get("level") or ("fixed" if days >= 60 else "estimated")
    if level == "collecting":
        return None
    estimated = level != "fixed"
    steering_kr = _num(benefit.get("steering_kr")) or 0.0
    ex_support = _num(benefit.get("benefit_ex_support_kr"))
    if ex_support is None:
        ex_support = _num(benefit.get("total_kr")) or 0.0
    steering_monthly = _num(benefit.get(
        "steering_monthly_estimated_kr" if estimated else "steering_monthly_kr"))
    if steering_monthly is None:
        steering_monthly = round(steering_kr * 30.4375 / days, 0)
    total_monthly = _num(benefit.get(
        "total_monthly_estimated_kr" if estimated else "monthly_kr"))
    if total_monthly is None:
        total_monthly = round(ex_support * 30.4375 / days, 0)
    items = {i.get("key"): _num(i.get("kr")) or 0.0
             for i in (benefit.get("items") or []) if isinstance(i, dict)}
    return {
        "milestone": 60 if days >= 60 else 30,
        "level": "estimated" if estimated else "fixed",
        "estimated": estimated,
        "days": days,
        "since": benefit.get("since"),
        "steering_monthly_kr": steering_monthly,
        "total_monthly_kr": total_monthly,
        "steering_kr": round(steering_kr, 0),
        "total_kr": round(_num(benefit.get("total_kr")) or 0.0, 0),
        # Solel och elstöd som egna poster, aldrig inbakade i styrningen.
        "solar_kr": round(items.get("solar_self", 0.0) + items.get("solar_sold", 0.0), 0),
        "support_kr": round(items.get("support", 0.0), 0),
    }



# ---------- beslutet efter 14 dygn (variant A) ----------

def _settings():
    import ew_settings
    return ew_settings


def period(now_ts: float | None = None) -> dict:
    """Skuggperiodens läge: start, utgångsdatum (beslut), dygn kvar/gjorda."""
    ts = float(now_ts if now_ts is not None else time.time())
    try:
        ew = _settings()
        since = float(ew.get("shadow_since", 0) or 0) or None
        due = float(ew.get("shadow_decision_due_ts", 0) or 0) or None
    except Exception:
        since = due = None
    if since and not due:
        due = since + DECISION_DAYS * 86400
    return {
        "shadow_since_ts": int(since) if since else None,
        "decision_due_ts": int(due) if due else None,
        "shadow_days": int((ts - since) // 86400) if since else 0,
        "days_left": max(0, int(-(-(due - ts) // 86400))) if due else None,
        "due_reached": bool(due and ts >= due),
    }


def ensure_period(now_ts: float | None = None) -> dict:
    """Sätter start/utgångsdatum för ett pågående skuggläge som saknar dem
    (t.ex. påslaget via MQTT eller före den här funktionen). Rör aldrig en
    period som redan har datum."""
    ts = float(now_ts if now_ts is not None else time.time())
    try:
        import shadow
        if not shadow.active():
            return period(ts)
        ew = _settings()
        upd = {}
        since = float(ew.get("shadow_since", 0) or 0)
        if since <= 0:
            since = ts
            upd["shadow_since"] = int(ts)
        if not float(ew.get("shadow_decision_due_ts", 0) or 0):
            upd["shadow_decision_due_ts"] = int(since + DECISION_DAYS * 86400)
        if upd:
            ew.update(**upd)
    except Exception:
        pass
    return period(ts)


def start_period(now_ts: float | None = None) -> dict:
    """Ny skuggperiod när skuggläget slås på: utgångsdatum om 14 dygn och
    gamla rapportflaggor nollställda, så beslutet kommer för den här perioden."""
    ts = float(now_ts if now_ts is not None else time.time())
    try:
        _settings().update(
            shadow_since=int(ts),
            shadow_decision_due_ts=int(ts + DECISION_DAYS * 86400),
            shadow_decision_notified_for=None,
            shadow_report_dismissed=None,
            shadow_report_30_sent=None,
            shadow_report_60_sent=None,
            shadow_report_last_try=None,
            shadow_nudge_last_at=None,
        )
    except Exception:
        pass
    return period(ts)


def extend(now_ts: float | None = None) -> dict:
    """'Stanna i skuggläge 14 dygn till': utgångsdatumet flyttas fram 14 dygn
    från det senare av nu och gamla datumet. Beslut + notis återkommer då."""
    ts = float(now_ts if now_ts is not None else time.time())
    per = ensure_period(ts)
    base = max(ts, float(per["decision_due_ts"] or ts))
    due = int(base + EXTEND_DAYS * 86400)
    _settings().update(shadow_decision_due_ts=due,
                       shadow_decision_notified_for=None)
    return {"extended": True, **period(ts)}


def comfort_limits() -> dict | None:
    """Komfortgränserna ägaren satt (verifieringen #953), eller None."""
    try:
        saved = _settings().get("comfort_limits") or {}
    except Exception:
        return None
    lo, hi = _num(saved.get("indoor_min")), _num(saved.get("indoor_max"))
    if lo is None and hi is None:
        return None
    return {"indoor_min": lo, "indoor_max": hi}


def build_decision(benefit, shadow_days, daily_kr=None, comfort=None) -> dict | None:
    """Beslutskortets siffror efter 14 dygn i skuggläge, eller None före det.

    Simulering, aldrig fakta: samma savings.total_benefit-formel som
    30/60-rapporten (total * 30.4375 / räknade dygn), här också per 14 dygn.
    Styrning separat; solel och statligt elstöd egna poster; total nytta
    (styrning + solel, exkl. elstöd) alltid labelad så. Intervallet är
    ±1,96 standardfel ur dygnsvariationen i tajmningen när minst 7 dygn
    finns, annars grovt ±50 % och märkt "grovt". Under MIN_COUNTED_DAYS
    räknade dygn visas ingen krona alls."""
    if int(shadow_days or 0) < DECISION_DAYS:
        return None
    counted = int(_num((benefit or {}).get("days")) or 0) if isinstance(benefit, dict) else 0
    base = {"kind": "decision", "simulation": True, "shadow_days": int(shadow_days),
            "counted_days": counted, "comfort": comfort}
    if counted < MIN_COUNTED_DAYS:
        return {**base, "insufficient_data": True}
    items = {i.get("key"): _num(i.get("kr")) or 0.0
             for i in (benefit.get("items") or []) if isinstance(i, dict)}
    steering = _num(benefit.get("steering_kr")) or 0.0
    ex_support = _num(benefit.get("benefit_ex_support_kr"))
    if ex_support is None:
        ex_support = steering + items.get("solar_self", 0.0) + items.get("solar_sold", 0.0)
    per14 = lambda v: round(v * DECISION_DAYS / counted, 0)       # noqa: E731
    monthly = steering * 30.4375 / counted
    daily = [float(v) for v in (daily_kr or []) if _num(v) is not None]
    if len(daily) >= MIN_COUNTED_DAYS:
        mean = sum(daily) / len(daily)
        sd = (sum((v - mean) ** 2 for v in daily) / (len(daily) - 1)) ** 0.5
        half_monthly = 1.96 * sd / (len(daily) ** 0.5) * 30.4375
        basis = "dygnsvariation"
    else:
        half_monthly = abs(monthly) * 0.5
        basis = "grovt"
    half14 = half_monthly * DECISION_DAYS / 30.4375
    return {
        **base,
        "insufficient_data": False,
        "since": benefit.get("since"),
        "steering_14d_kr": per14(steering),
        "steering_14d_low_kr": round(per14(steering) - half14, 0),
        "steering_14d_high_kr": round(per14(steering) + half14, 0),
        "steering_monthly_kr": round(monthly, 0),
        "steering_monthly_low_kr": round(monthly - half_monthly, 0),
        "steering_monthly_high_kr": round(monthly + half_monthly, 0),
        "interval_basis": basis,
        "solar_14d_kr": per14(items.get("solar_self", 0.0) + items.get("solar_sold", 0.0)),
        "support_14d_kr": per14(items.get("support", 0.0)),
        "total_benefit_14d_kr": per14(ex_support),
    }


def decision_notification_text(decision: dict, unit: str | None = None) -> tuple[str, str]:
    """(rubrik, text) för 14-dygnsnotisen. Simulering + intervall i klartext;
    vägen vidare är verifieringen, aldrig direkt skarp styrning härifrån."""
    unit = unit or _unit()
    title = "🕶️ 14 dygn i skuggläge – dags att bestämma"
    if decision.get("insufficient_data"):
        msg = ("EnergyWizard har räknat i 14 dygn men har för lite mätdata för "
               "en ärlig siffra än. Öppna EnergyWizard: granska verifieringen "
               "och slå på skarp styrning, eller stanna i skuggläge 14 dygn till.")
        return title, msg
    lo = int(round(decision["steering_monthly_low_kr"]))
    hi = int(round(decision["steering_monthly_high_kr"]))
    msg = (
        f"Simulering, inte fakta: styrningen hade sparat ca "
        f"{int(round(decision['steering_14d_kr']))} {unit} på 14 dygn "
        f"(motsvarar ca {lo}–{hi} {unit}/mån med osäkerhet), räknat mot ett "
        f"vanligt hushåll utan styrning. Solel och elstöd räknas separat och "
        f"ingår inte i styrningssiffran. EnergyWizard har ännu inte styrt "
        f"något i skuggläget. Öppna EnergyWizard, granska verifieringen och "
        f"slå på skarp styrning – eller stanna i skuggläge 14 dygn till."
    )
    return title, msg


def fetch_daily_kr(conn, since_ts) -> list | None:
    """Tajmning per dygn (savings.daily_rows, samma formel) sedan skuggstart,
    för beslutets intervall. None om det inte går att läsa."""
    try:
        import datetime

        import savings
        days = int((time.time() - float(since_ts)) // 86400) + 2 if since_ts else 16
        rows = savings.daily_rows(conn, days=max(16, min(days, 90)))
        start_day = (datetime.datetime.fromtimestamp(float(since_ts)).date().isoformat()
                     if since_ts else "")
        vals = [r["saved_kr"] for r in rows if r.get("day", "") >= start_day]
        return vals or None
    except Exception:
        return None


def dismissed() -> bool:
    try:
        import ew_settings
        return bool(ew_settings.get("shadow_report_dismissed"))
    except Exception:
        return False


def dismiss() -> dict:
    import ew_settings
    ew_settings.update(shadow_report_dismissed=int(time.time()))
    return {"dismissed": True}


def state(benefit, daily_kr=None, comfort=None, now_ts: float | None = None) -> dict:
    """Kortens läge för wd/ewapp: beslutet efter 14 dygn (visas först när
    utgångsdatumet nåtts), 30/60-rapporten, periodens datum och bortklickat.
    Beslutet visas vid nästa besök även om notisen aldrig nådde fram."""
    per = ensure_period(now_ts)
    dis = dismissed()
    decision = None
    if not dis and per["due_reached"]:
        decision = build_decision(benefit, per["shadow_days"], daily_kr,
                                  comfort if comfort is not None else comfort_limits())
    return {"dismissed": dis,
            "report": None if dis else build_report(benefit),
            "decision": decision, **per}


def _unit() -> str:
    try:
        import nordpool
        unit = (nordpool.cost_settings() or {}).get("symbol") or "kr"
        return "kr" if unit == "SEK" else unit
    except Exception:
        return "kr"


def notification_text(report: dict, unit: str | None = None) -> tuple[str, str]:
    """(rubrik, text) på klarspråk. Siffrorna står i texten så i18n-ordlistan kan
    översätta meningarna med #/{a}-platshållare på användarens språk (en/cs)."""
    unit = unit or _unit()
    days = int(report["days"])
    steering = int(round(report["steering_monthly_kr"]))
    total = int(round(report["total_monthly_kr"]))
    title = f"📊 Din rapport efter {report['milestone']} dygn i skuggläge"
    if report["estimated"]:
        first = (f"Vi har räknat på {days} dygn i ditt hus. Styrningsbesparingen "
                 f"uppskattas till ca {steering} {unit}/mån, räknat mot ett vanligt "
                 f"hushåll utan styrning.")
    else:
        first = (f"Vi har räknat på {days} dygn i ditt hus. Styrningsbesparingen "
                 f"är ca {steering} {unit}/mån, räknat mot ett vanligt hushåll "
                 f"utan styrning.")
    msg = (
        first
        + f" Total nytta inkl. solel är ca {total} {unit}/mån, där solel och elstöd "
          "räknas separat."
        + " EnergyWizard har ännu inte styrt något i skuggläget."
        + " Öppna EnergyWizard och slå på skarp styrning så börjar den flytta värme, "
          "laddning och varmvatten till billiga timmar automatiskt."
        + " Registrerar du dig gratis får du dessutom den smarta planeringen som "
          "förbättras i molnet."
        + " Grunden fungerar utan registrering."
    )
    return title, msg


_fetch = {"at": 0.0, "benefit": None}


def _benefit_now(ts: float):
    """Benefit ur savings-cachen (bakgrundstråd, blockerar aldrig huvudloopen).
    Högst en hämtning i timmen: rapporten är ett dygnsbeslut, inte en minutfråga."""
    if ts - _fetch["at"] < 3600:
        return _fetch["benefit"]
    _fetch["at"] = ts
    _fetch["benefit"] = _benefit_fresh()
    return _fetch["benefit"]


def _benefit_fresh():
    try:
        import datetime

        import savings
        from database_engine import engine
        try:
            import nordpool
            today = datetime.datetime.now(nordpool.price_timezone()).date().isoformat()
        except Exception:
            today = datetime.date.today().isoformat()
        with engine.connect() as conn:
            _all, benefit = savings.cached(conn, today)
        return benefit
    except Exception:
        return None


def _default_sender():
    """Befintlig push: UnifiedPush-appen först, annars HA-telefonen
    (notifier.send_emil). Finns ingen kanal returnerar den False ärligt."""
    try:
        import notifier
        return lambda t, m: notifier.send_emil(  # noqa: E731
            t, m, {"tag": "shadow_report"}, key="system")
    except Exception:
        return None


def _daily_now(since_ts):
    try:
        from database_engine import engine
        with engine.connect() as conn:
            return fetch_daily_kr(conn, since_ts)
    except Exception:
        return None


def maybe_notify(benefit=None, now_ts: float | None = None,
                 local_hour: int | None = None, send_fn=None) -> bool:
    """Skickar beslutsnotisen vid 14-dygnsutgången (en per utgångsdatum),
    30-dygnsrapporten en gång och 60-dygnsuppdateringen en gång.
    Returnerar True om en notis skickades nu."""
    try:
        import ew_settings
        import shadow
    except Exception:
        return False
    if not shadow.active():
        return False
    if os.environ.get("SHADOW_MODE", "").strip().lower() in ("1", "true", "ja", "yes"):
        return False
    if dismissed():
        return False
    if ew_settings.get("shadow_report_60_sent"):
        return False
    ts = float(now_ts if now_ts is not None else time.time())
    if local_hour is None:
        try:
            import datetime
            import nordpool
            local_hour = datetime.datetime.now(nordpool.price_timezone()).hour
        except Exception:
            local_hour = time.localtime(ts).tm_hour
    if not (10 <= int(local_hour) <= 20):
        return False
    last_try = float(ew_settings.get("shadow_report_last_try", 0) or 0)
    if last_try > 0 and (ts - last_try) < RETRY_DAYS * 86400:
        return False
    per = ensure_period(ts)
    if benefit is None:
        benefit = _benefit_now(ts)
    counted = int(_num((benefit or {}).get("days")) or 0) if isinstance(benefit, dict) else 0
    # Beslutet efter 14 dygn först: en notis per utgångsdatum. Är huset redan
    # förbi 30 räknade dygn är 30/60-rapporten notisen i stället (ingen dubbel).
    if (per["due_reached"] and counted < 30
            and int(ew_settings.get("shadow_decision_notified_for", 0) or 0)
            != per["decision_due_ts"]):
        decision = build_decision(benefit, per["shadow_days"],
                                  _daily_now(per["shadow_since_ts"]))
        if decision is not None:
            ew_settings.update(shadow_report_last_try=int(ts))
            sender = send_fn or _default_sender()
            if sender is None:
                return False
            title, msg = decision_notification_text(decision)
            if sender(title, msg):
                ew_settings.update(
                    shadow_decision_notified_for=per["decision_due_ts"])
                return True
            return False
    report = build_report(benefit)
    if report is None:
        return False
    milestone = report["milestone"]
    if ew_settings.get(f"shadow_report_{milestone}_sent"):
        return False
    ew_settings.update(shadow_report_last_try=int(ts))
    sender = send_fn or _default_sender()
    if sender is None:
        return False
    title, msg = notification_text(report)
    if sender(title, msg):
        upd = {f"shadow_report_{milestone}_sent": int(ts)}
        if milestone == 60:
            upd["shadow_report_30_sent"] = int(ts)   # redan förbi 60: ingen dubbelnotis
        ew_settings.update(**upd)
        return True
    return False
