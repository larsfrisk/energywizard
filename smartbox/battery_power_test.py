"""battery_power_test.py - nattligt effekttest av husbatteriet: hur mycket kan det egentligen ladda och ladda ur?

Bakgrund: planen räknar med en effekt (battery_learning.planning_kw), men batteriet kan ge mindre (BMS-gräns, temperatur,
laddnivå, växelriktare) eller mer än det inlärda. Testet mäter det: om det nattliga provet är påslaget (av som standard, standardtid 23:00) beställer motorn största
tillåtna effekt i PHASE_S sekunder, först en riktning och sedan den andra, och sparar vad batteriet höll över tid.

Gången:
  1. Pausa motorns egen batteristyrning och billaddning (system_test.acquire() pausar motorns skrivningar; laddande bilar
     sätts till 0 A och släpps tillbaka efteråt).
  2. Börja med ladda ur om laddnivån är minst 50 %, annars ladda (så att det alltid finns rum för det andra steget).
  3. Varje steg: beställ min(batteriets största effekt, vad huvudsäkringen tillåter just nu). Säkringsutrymmet räknas om
     varje avläsning (fasströmmar, annars nätets effekt) och beställningen sänks direkt om utrymmet krymper. Ladda ur går mot
     nätet, så exporten hålls också inom säkringen. Saknas mätdata hoppas steget över - det går inte att hålla säkringen blint.
  4. Tillbaka till auto, alltid. En omstart mitt i återställs av system_test.recover (samma återställningsflagga).
Mätvärdet = medianen av avläsningarna efter SETTLE_S (uppvärmning), toppen sparas också. Stoppades steget av säkringen är
värdet bara en nedre gräns och ersätter bara ett äldre värde om det är högre. Värdet gäller i VALID_DAYS dygn; sedan gäller
det inlärda igen. Ett nytt prov efterfrågas redan efter FRESH_DAYS. Ren logik med injicerade funktioner - testas i tests/test_battery_power_test.py.
"""
import json
import threading
from datetime import datetime, timedelta
from statistics import median

import system_test

SETTING_ENABLED = "battery_power_test_enabled"        # på bara om det står true (standard: av - provet säljer el till nätet, så det är opt-in)
SETTING_TIME = "battery_power_test_time"              # "HH:MM", standard 23:00
SETTING_LAST_DAY = "battery_power_test_last_day"      # senaste datum testet startades (ett test per dygn)
SETTING_RESULT = "battery_power_test"                 # {"charge": {...}, "discharge": {...}}
OVERRIDE_REQ = "battery_power_test_request"
OVERRIDE_STATUS = "battery_power_test_status"
DEFAULT_TIME = "23:00"
START_WINDOW_MIN = 25          # startas inte om motorn varit nere längre (CheckWatt testar 23:40)
PHASE_S = 300
SETTLE_S = 60
POLL_S = 5
VALID_DAYS = 60                # så länge räknar planen med mätvärdet (ett batteri tappar inte effekt på en vecka)
FRESH_DAYS = 7                 # så gammalt får värdet vara innan det nattliga provet körs igen
MIN_ORDER_W = 1000             # mindre säkringsutrymme än så: ingen mening att prova
MOVE_MIN_W = 200
ASSUME_S = 45                  # så länge efter en beställning räknas den som levererad (batterimätningen släpar, fasströmmarna syns direkt)
LOW_POLLS_STOP = 4             # så många avläsningar i rad (4 x POLL_S) utan säkringsutrymme innan steget avbryts
REORDER_UP_W = 500
CHARGE_MAX_SOC = 95
DISCHARGE_MIN_MARGIN = 8       # urladdning provas bara om laddnivån är minst reserven + så här mycket
DEFAULT_MAX_W = 10000
EV_WAIT_S = 120
_NAMES = {"charge": "Ladda", "discharge": "Ladda ur"}


PROVEN_FRACTION = 0.98          # uppmätt effekt så nära taket räknas som "uppnådd taket"
PLANNING_FRACTION = 0.90        # planen räknar med så stor del av mätvärdet (marginal för temperatur/laddnivå); visat värde är 100 %


def enabled(ew_settings) -> bool:
    """Nattligt prov på? Av som standard (opt-in): provet laddar ur mot nätet varje natt det körs.
    Knappen "Starta batteriprov nu" fungerar oavsett."""
    return ew_settings.get(SETTING_ENABLED) is True


def max_w_by(cfg) -> dict:
    """Högsta effekt provet beställer per riktning: max_charge_w/max_discharge_w, annars max_power_w, annars DEFAULT_MAX_W."""
    cfg = cfg or {}
    return {"charge": float(cfg.get("max_charge_w") or cfg.get("max_power_w") or DEFAULT_MAX_W),
            "discharge": float(cfg.get("max_discharge_w") or cfg.get("max_power_w") or DEFAULT_MAX_W)}


def proven(result, max_w, now=None) -> bool:
    """Båda riktningarna har ett färskt mätvärde som nått (nästan) taket - då finns inget mer att ta reda på."""
    for direction in ("charge", "discharge"):
        w = measured_w(result, direction, now, FRESH_DAYS)
        if w is None or w < PROVEN_FRACTION * float(max_w[direction]):
            return False
    return True


def due(ew_settings, now, max_w=None) -> bool:
    """Ska det nattliga testet starta nu? Påslaget (av som standard), tidpunkten har passerats (högst START_WINDOW_MIN sedan), inte körts i dag och
    den uppmätta effekten ligger under taket (max_w). Knappen i webben hoppar över de två sista villkoren."""
    if not enabled(ew_settings):
        return False
    if max_w and proven(ew_settings.get(SETTING_RESULT), max_w, now):
        return False
    try:
        hh, mm = str(ew_settings.get(SETTING_TIME) or DEFAULT_TIME).split(":")
        at = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
    except (ValueError, TypeError):
        return False
    if ew_settings.get(SETTING_LAST_DAY) == now.date().isoformat():
        return False
    return at <= now < at + timedelta(minutes=START_WINDOW_MIN)


def measured_w(result, direction, now=None, max_days=VALID_DAYS):
    """Giltigt mätvärde (W) för 'charge'/'discharge', annars None (saknas eller äldre än max_days)."""
    row = (result or {}).get(direction) if isinstance(result, dict) else None
    if not isinstance(row, dict) or not row.get("w"):
        return None
    try:
        age = (now or datetime.now()) - datetime.fromisoformat(row["at"])
        if age > timedelta(days=max_days) or age < timedelta(days=-1):
            return None
        return float(row["w"])
    except (KeyError, ValueError, TypeError):
        return None


def merge(old, direction, new_row, now=None):
    """Lägger in ett nytt resultat. Ett säkringsbegränsat värde (nedre gräns) ersätter inte ett högre
    fortfarande giltigt värde; ett utgånget värde ersätts alltid (annars fastnar ett gammalt toppvärde)."""
    out = dict(old) if isinstance(old, dict) else {}
    prev_w = measured_w(out, direction, now)
    if new_row.get("limited") and prev_w is not None and prev_w >= float(new_row["w"]):
        return out
    out[direction] = new_row
    return out


def skip_reason(intent, soc, reserve_soc):
    if intent == "charge" and soc is not None and soc >= CHARGE_MAX_SOC:
        return f"Hoppades över: batteriet är nästan fullt ({soc:.0f} %)."
    if intent == "discharge" and soc is not None and reserve_soc is not None and soc < float(reserve_soc) + DISCHARGE_MIN_MARGIN:
        return f"Hoppades över: batteriet ligger nära reserven ({soc:.0f} %)."
    return None


def order_of(soc):
    return ("discharge", "charge") if soc is not None and soc >= 50 else ("charge", "discharge")


def run_phase(intent, max_w, reserve_soc, io, sleep, clock, publish=lambda row: None, poll_s=POLL_S, dur_s=PHASE_S, settle_s=SETTLE_S):
    """Ett steg. io: read()->{power_w (+ = laddar), soc_pct}; cap(intent, power_w, assumed_w=None)->W|None (säkringsutrymme; assumed_w = nyss beställd effekt som batterimätningen inte hunnit visa); apply(intent, power_w)->bool.
    Returnerar en rad med w (uthållig), peak_w, limited, ok och note."""
    row = {"intent": intent, "name": _NAMES[intent], "ok": None, "note": "", "w": None, "peak_w": None, "limited": False,
           "ordered_w": None, "secs": 0}
    st = io["read"]() or {}
    why = skip_reason(intent, st.get("soc_pct"), reserve_soc)
    if why:
        row["note"] = why
        publish(row)
        return row
    sign = 1.0 if intent == "charge" else -1.0
    cap = io["cap"](intent, st.get("power_w"))
    if cap is None:
        row["note"] = "Hoppades över: ingen färsk mätning av nätet, så säkringen kan inte hållas."
        publish(row)
        return row
    power = min(float(max_w), float(cap))
    if power < MIN_ORDER_W:
        row["note"] = f"Hoppades över: säkringen har bara {max(0, cap) / 1000:.1f} kW ledigt just nu."
        publish(row)
        return row
    t0 = clock()
    publish(row)
    try:
        if not io["apply"](intent, round(power)):
            row.update(ok=False, note="Kommandot gick inte att skicka till batteriet.")
            publish(row)
            return row
    except Exception as e:
        row.update(ok=False, note=f"Kommandot gav fel ({type(e).__name__}).")
        publish(row)
        return row
    row["ordered_w"] = round(power)
    ordered_at = clock()
    samples, limited_s, stop, fuse_stop = [], 0.0, None, False
    last_t = t0
    low_polls = 0
    while clock() - t0 < dur_s:
        sleep(poll_s)
        now_t = clock()
        st = io["read"]() or {}
        w = st.get("power_w")
        soc = st.get("soc_pct")
        if isinstance(w, (int, float)) and w == w and now_t - t0 >= settle_s:
            samples.append(sign * float(w))
        if soc is not None and ((intent == "charge" and soc >= CHARGE_MAX_SOC + 3)
                                or (intent == "discharge" and reserve_soc is not None and soc <= float(reserve_soc) + 3)):
            stop = f"Stoppades vid {soc:.0f} % laddnivå."
            break
        settling = now_t - ordered_at < ASSUME_S
        cap = io["cap"](intent, w, power if settling else None)
        if cap is None:
            stop = "Stoppades: nätmätningen försvann."
            break
        want = min(float(max_w), float(cap))
        if cap < max_w:
            limited_s += now_t - last_t
        last_t = now_t
        if want < MIN_ORDER_W:
            low_polls += 1              # en enstaka låg avläsning (fasströmmarna svänger när effekten stiger) stoppar inte provet
            if low_polls >= LOW_POLLS_STOP:
                fuse_stop = True
                stop = f"Stoppades: säkringen har bara {max(0.0, float(cap)) / 1000:.1f} kW ledigt."
                break
            continue
        low_polls = 0
        if want < power - 200 or (want > power + REORDER_UP_W and not settling):
            try:
                if io["apply"](intent, round(want)):
                    power = want
                    ordered_at = now_t
            except Exception:
                pass
    row["secs"] = round(clock() - t0)
    row["limited"] = fuse_stop or limited_s > 0.2 * max(1.0, clock() - t0)      # stoppad av säkringen = bara en nedre gräns
    if len(samples) >= 3:
        sustained = float(median(samples))
        row.update(w=round(sustained), peak_w=round(max(samples)))
        row["ok"] = sustained >= MOVE_MIN_W
        if row["ok"]:
            row["note"] = f"{_NAMES[intent]}: {sustained / 1000:.1f} kW uthållig, topp {max(samples) / 1000:.1f} kW."
            if row["limited"]:
                row["note"] += " Säkringen begränsade, så batteriet kan klara mer."
        else:
            row["note"] = f"Batteriet gav bara {sustained:.0f} W trots beställning på {row['ordered_w']} W."
    else:
        row.update(ok=False, note=(stop or "För få avläsningar för att mäta."))
    if stop and row["ok"]:
        row["note"] += " " + stop
    publish(row)
    return row


def run_all(max_w_by, soc_first, reserve_soc, io, sleep, clock, publish):
    """Kör båda stegen i bästa ordning. Returnerar raderna."""
    rows = []
    for intent in order_of(soc_first):
        rows.append(run_phase(intent, max_w_by[intent], reserve_soc, io, sleep, clock, lambda r, i=intent: publish(rows, r)))
        publish(rows, None)
    return rows


def summary(rows) -> str:
    parts = []
    for r in rows:
        if r["ok"]:
            parts.append(f"{r['name'].lower()} {r['w'] / 1000:.1f} kW")
        elif r["ok"] is False:
            parts.append(f"{r['name'].lower()} misslyckades")
        else:
            parts.append(f"{r['name'].lower()} hoppades över")
    return "Batteriprov: " + ", ".join(parts) + "."


def start(ctx, ew_settings, set_override, shadow_mod, sleep=None, clock=None, scheduled=False):
    """Startar provet i en egen tråd. ctx: {driver, cfg, apply, cap(intent, power_w), read_chargers(), pause_ev(), resume_ev()}.
    Returnerar (startade, förklaring).

    scheduled=True är det nattliga schemat: det skriver aldrig i skuggläge
    (FTW-lärdomen: observe-only får inte röra enheten, inte ens för att
    återställa den till egenförbrukning). Bara ägarens eget tryck på
    "Starta batteriprov nu" går igenom skuggläget, som systemtestet."""
    import time
    sleep = sleep or time.sleep
    clock = clock or time.monotonic
    if scheduled and shadow_mod.active():
        return False, "Skuggläge: det schemalagda batteriprovet skriver ingenting till batteriet."
    cfg = ctx.get("cfg") or {}
    drv = ctx["driver"]
    ok, why = system_test.eligibility(cfg, set(drv.supported_intents()))
    if not ok or not {"charge", "discharge", "auto"} <= set(drv.supported_intents()):
        return False, why or "Batteridrivrutinen kan inte både ladda och ladda ur."
    if not system_test.acquire():
        return False, "Ett test pågår redan."
    now = datetime.now()
    try:
        ew_settings.update(**{SETTING_LAST_DAY: now.date().isoformat()})
    except Exception as e:
        system_test.release()
        return False, f"Kunde inte spara provets startdag ({type(e).__name__})."
    body = {"state": "running", "started": now.isoformat(timespec="seconds"), "steps": [], "summary": ""}

    def publish_body(state=None, **kw):
        if state:
            body["state"] = state
        body.update(kw)
        try:
            set_override(OVERRIDE_STATUS, json.dumps(body, ensure_ascii=False))
        except Exception:
            pass

    def job():
        paused = False
        try:
            import homeassistant

            def read():
                try:
                    homeassistant.update_states()
                except Exception:
                    pass
                return drv.read_state() or {}

            io = {"read": read, "cap": ctx["cap"], "apply": ctx["apply"]}
            publish_body()
            with shadow_mod.bypass():
                try:
                    paused = bool(ctx["pause_ev"](EV_WAIT_S))
                except Exception as e:
                    print(f"⚠️ Batteriprov: kunde inte pausa billaddningen ({e}).")
                ew_settings.update(**{system_test.SETTING_RESTORE: True})
                st0 = read()
                max_w = max_w_by(cfg)

                def pub(rows, cur):
                    body["steps"] = [dict(r) for r in rows] + ([dict(cur)] if cur and cur not in rows else [])
                    publish_body()
                rows = run_all(max_w, st0.get("soc_pct"), cfg.get("reserve_soc"), io, sleep, clock, pub)
                restored = False
                try:
                    restored = bool(ctx["apply"]("auto", None))
                except Exception:
                    restored = False
                if restored:
                    ew_settings.update(**{system_test.SETTING_RESTORE: False})
                else:
                    print("⚠️ Batteriprov: kunde inte lämna tillbaka batteriet till auto. Försöker igen vid nästa start.")
            result = ew_settings.get(SETTING_RESULT) or {}
            stamp = datetime.now().isoformat(timespec="seconds")
            for r in rows:
                if r["ok"] and r["w"]:
                    result = merge(result, r["intent"], {"w": r["w"], "peak_w": r["peak_w"], "limited": bool(r["limited"]), "at": stamp})
            ew_settings.update(**{SETTING_RESULT: result})
            print("🔋 " + summary(rows))
            publish_body("done", summary=summary(rows), finished=stamp)
        except Exception as e:
            publish_body("failed", summary=f"Batteriprovet avbröts ({type(e).__name__}).", finished=datetime.now().isoformat(timespec="seconds"))
            try:
                # Provet har redan skrivit (bypass): återställningen måste gå
                # samma väg, annars spärrar skuggläget den och batteriet blir
                # kvar i ladda/ladda ur.
                with shadow_mod.bypass():
                    ctx["apply"]("auto", None)
            except Exception:
                pass
        finally:
            try:
                if paused:
                    ctx["resume_ev"]()
            except Exception:
                pass
            system_test.release()

    threading.Thread(target=job, name="ew-battery-power-test", daemon=True).start()
    return True, ""
