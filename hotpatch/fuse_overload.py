"""Säkringen: minska laddningen, 1,5 A luft, håll fuse_cap vid liv (mot 1.2.240)
Användning i behållaren:
   python3 fuse_overload.py [--dry] [--undo]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .fuse_overload.orig-backup, avbryter utan ändring om något ankare inte stämmer.
Starta om appen efteråt (docker restart). Patchen försvinner när appen byggs om från officiell image."""
import json, os, sys

args = sys.argv[1:]
def opt(name, default):
    return args[args.index(name) + 1] if name in args else default
dry, undo = "--dry" in args, "--undo" in args
SB, WEB = opt("--smartbox", "/smartbox"), opt("--web", "/webdashboard")

JOBS = {
 "smartbox/battery_control.py": [
  [
   "\"\"\"\n\nfrom datetime import timedelta\nimport math\n\nFUSE_CAP_STEP_W = 100         # #399: minsta minskning som skrivs när säkringstaket sänker laddningen\nPOWER_DEADBAND_W = 200        # #194: mindre effektändringar inom samma läge skrivs inte\nMIN_CHANGE_INTERVAL = timedelta(minutes=5)     # lägesbyten sparsamt (flashminne), säkerhetsregler undantagna\nSAFETY_RULES = {\"stale\", \"fuse\", \"fuse_cap\", \"peak\", \"soc_limit\", \"reserve\"}\n# Håll-vid-liv skriver om senaste lyckade kommandot. De här säkerhetsreglerna förnyas inte, eftersom de kan\n",
   "\"\"\"\n\nfrom datetime import timedelta\nimport math\n\nFUSE_STOP_CHARGE_W = 500       # över så här mycket laddning räknas batteriet som en del av överbelastningen: sluta ladda i stället för att ladda ur\nFUSE_CAP_STEP_W = 100         # #399: minsta minskning som skrivs när säkringstaket sänker laddningen\nPOWER_DEADBAND_W = 200        # #194: mindre effektändringar inom samma läge skrivs inte\nMIN_CHANGE_INTERVAL = timedelta(minutes=5)     # lägesbyten sparsamt (flashminne), säkerhetsregler undantagna\nSAFETY_RULES = {\"stale\", \"fuse\", \"fuse_cap\", \"peak\", \"soc_limit\", \"reserve\"}\n# Håll-vid-liv skriver om senaste lyckade kommandot. De här säkerhetsreglerna förnyas inte, eftersom de kan\n"
  ],
  [
   "                    reason += f\" (batteriet saknar läget '{intent}' - kör '{cand}')\"\n                return {\"intent\": cand, \"power_w\": power if cand == intent else None, \"rule\": rule, \"reason\": reason}\n\n    if soc is None or not s.get(\"meter_fresh\", True):\n        return out(\"auto\", \"stale\", \"Säkerhet: batteriet eller elmätaren svarar inte - växelriktaren styr själv.\")\n    if s.get(\"fuse_state\") in (\"trip\", \"overload\") and above_reserve:\n        # Bara överskottet (FTW-lärdom): full urladdning trycker ner nätet långt under gränsen\n        # och slösar batteri. Överskottet i A på värsta fasen räknas om till effekt för en\n        # trefasig växelriktare, med 20 % marginal. Okänt överskott -> full effekt.\n        excess_a = s.get(\"fuse_excess_a\") or 0\n        p = pmax\n        if excess_a > 0:\n            p = max(FUSE_MIN_W, excess_a * 230.0 * 3 * 1.2)\n            p = min(pmax, p) if pmax else p\n",
   "                    reason += f\" (batteriet saknar läget '{intent}' - kör '{cand}')\"\n                return {\"intent\": cand, \"power_w\": power if cand == intent else None, \"rule\": rule, \"reason\": reason}\n\n    if soc is None or not s.get(\"meter_fresh\", True):\n        return out(\"auto\", \"stale\", \"Säkerhet: batteriet eller elmätaren svarar inte - växelriktaren styr själv.\")\n    if s.get(\"fuse_state\") in (\"trip\", \"overload\") and (s.get(\"battery_w\") or 0) > FUSE_STOP_CHARGE_W:\n        # Batteriet laddar och är själv en del av belastningen. Överbelastning: minska laddningen med överskottet (A på värsta\n        # fasen omräknat till effekt för en trefasig växelriktare, 20 % marginal) i stället för att stoppa den - då fladdrar inte\n        # laddningen mellan full effekt och noll. Stopp (håll) bara vid trip (över 1,2 x), okänt överskott eller när det som\n        # blir kvar är under FUSE_MIN_W. Ingen urladdning: det slösar verkningsgrad och köper dyrare el efteråt.\n        excess_a = s.get(\"fuse_excess_a\") or 0\n        if s.get(\"fuse_state\") == \"overload\" and excess_a > 0:\n            reduced = float(s[\"battery_w\"]) - excess_a * 230.0 * 3 * 1.2\n            if reduced >= FUSE_MIN_W:\n                return out(\"charge\", \"fuse\", f\"Säkringen är överbelastad - batteriet minskar laddningen från {s['battery_w'] / 1000:.1f} till {reduced / 1000:.1f} kW.\", reduced)\n        return out(\"hold\", \"fuse\", f\"Säkringen är överbelastad - batteriet slutar ladda ({s['battery_w'] / 1000:.1f} kW) i stället för att ladda ur.\")\n    if (s.get(\"fuse_state\") in (\"trip\", \"overload\") and above_reserve\n            and (s.get(\"fuse_state\") == \"trip\" or s.get(\"fuse_inst_over\", True))):\n        # Bara överskottet (FTW-lärdom): full urladdning trycker ner nätet långt under gränsen\n        # och slösar batteri. Överskottet i A på värsta fasen räknas om till effekt för en\n        # trefasig växelriktare, med 20 % marginal. Okänt överskott -> full effekt.\n        # fuse_inst_over: den termiska överbelastningen klingar av långsamt - ladda inte ur om strömmen redan är under gränsen.\n        excess_a = s.get(\"fuse_excess_a\") or 0\n        p = pmax\n        if excess_a > 0:\n            p = max(FUSE_MIN_W, excess_a * 230.0 * 3 * 1.2)\n            p = min(pmax, p) if pmax else p\n"
  ],
  [
   "    \"\"\"Håll-vid-liv får skriva om senaste kommandot. Reservnivån får det bara när det som redan\n    skrivits är håll: då förlängs varken laddning eller urladdning. Övriga säkerhetsregler är av.\"\"\"\n    if rule == \"reserve\":\n        last = last or {}\n        return last.get(\"intent\") == \"hold\"\n    return rule not in KEEPALIVE_SKIP_RULES\n",
   "    \"\"\"Håll-vid-liv får skriva om senaste kommandot. Reservnivån får det bara när det som redan\n    skrivits är håll: då förlängs varken laddning eller urladdning. Övriga säkerhetsregler är av.\"\"\"\n    if rule == \"reserve\":\n        last = last or {}\n        return last.get(\"intent\") == \"hold\"\n    if rule in (\"fuse_cap\", \"fuse\"):\n        # Säkringstaket begränsar bara en laddning (eller håller): det som redan är skrivet är då laddning/håll på en effekt som\n        # redan tagit hänsyn till säkringen, och det får förnyas. Utan förnyelse går Solis RC ut efter sin timeout och\n        # växelriktaren faller tillbaka till eget läge, vilket laddar ur batteriet mot husets last (laddar/laddar ur-pendling).\n        # Senast skrivet måste vara en säkringsregel: ett äldre kommando på full effekt får inte förlängas.\n        last = last or {}\n        return last.get(\"rule\") in (\"fuse_cap\", \"fuse\") and last.get(\"intent\") in (\"charge\", \"hold\")\n    return rule not in KEEPALIVE_SKIP_RULES\n"
  ]
 ],
 "smartbox/main.py": [
  [
   "    except (TypeError, ValueError):\n        return None\n    return amps * 230.0 * phases / 1000.0 if amps > 0 and phases in (1, 2, 3) else None\n\n\ndef _battery_fuse_cap_w(battery_w):\n    \"\"\"#399: husbatteriets högsta nätladdning mot säkringen (nät- och ev. lastsidan), elbilens nya ökning avräknad.\n    None = ingen färsk mätdata (batteriet styrs då som förut).\"\"\"\n    caps = []\n    if fuse_model.is_fresh():\n        caps.append(fuse_model.battery_charge_cap_w(_fuse_cfg[\"fuse_a\"], battery_w, battery_cfg[\"phases\"],\n                                                    _fuse_cfg[\"margin_a\"], reserved_a=_ramp.pending_a(\"battery\")))\n    if load_model is not None and load_model.is_fresh():\n        caps.append(load_model.battery_charge_cap_w(LOAD_FUSE_A, battery_w, battery_cfg[\"phases\"],\n                                                    _fuse_cfg[\"margin_a\"], reserved_a=_ramp.pending_a(\"battery\")))\n    caps = [c for c in caps if c is not None]\n    return min(caps) if caps else None\nlast_sent_ev_limit = {}  # {car_id: int|None} - ersätter de tidigare hårdkodade _nissan/_tesla-varianterna\n\n_ev_heating_model_cache = {\"at\": None, \"model\": None}\n",
   "    except (TypeError, ValueError):\n        return None\n    return amps * 230.0 * phases / 1000.0 if amps > 0 and phases in (1, 2, 3) else None\n\n\n_bat_order = {\"intent\": None, \"power_w\": None, \"t\": 0.0}     # senast skickade batterikommando (för släpet i batteriets effektmätning)\nBAT_ASSUME_S = 45\nBAT_CHARGE_MARGIN_A = 1.5       # luft mot säkringen för batteriets nätladdning (A per fas, ca 1 kW på tre faser). Utan den laddar batteriet ända upp till säkringsgränsen och varje lastsprång (varmvatten, pump) ger överbelastning\n\n\ndef _battery_fuse_cap_w(battery_w):\n    \"\"\"#399: husbatteriets högsta nätladdning mot säkringen (nät- och ev. lastsidan), elbilens nya ökning avräknad.\n    None = ingen färsk mätdata (batteriet styrs då som förut).\n    Batteriets effektmätning släpar 10-20 s efter ett kommando medan fasströmmarna svarar direkt. Utan hänsyn till det räknas\n    en pågående laddning som husets last och taket störtdyker för att sedan hoppa upp igen (svängande tak, falska överbelastningar).\n    Därför räknas ett nyss skickat laddkommando som levererat i BAT_ASSUME_S sekunder.\"\"\"\n    _o = _bat_order\n    if _o[\"intent\"] == \"charge\" and _o[\"power_w\"] and time.time() - _o[\"t\"] < BAT_ASSUME_S and float(battery_w or 0.0) < float(_o[\"power_w\"]):\n        battery_w = float(_o[\"power_w\"])\n    caps = []\n    if fuse_model.is_fresh():\n        caps.append(fuse_model.battery_charge_cap_w(_fuse_cfg[\"fuse_a\"], battery_w, battery_cfg[\"phases\"],\n                                                    max(_fuse_cfg[\"margin_a\"], BAT_CHARGE_MARGIN_A), reserved_a=_ramp.pending_a(\"battery\")))\n    if load_model is not None and load_model.is_fresh():\n        caps.append(load_model.battery_charge_cap_w(LOAD_FUSE_A, battery_w, battery_cfg[\"phases\"],\n                                                    max(_fuse_cfg[\"margin_a\"], BAT_CHARGE_MARGIN_A), reserved_a=_ramp.pending_a(\"battery\")))\n    caps = [c for c in caps if c is not None]\n    return min(caps) if caps else None\nlast_sent_ev_limit = {}  # {car_id: int|None} - ersätter de tidigare hårdkodade _nissan/_tesla-varianterna\n\n_ev_heating_model_cache = {\"at\": None, \"model\": None}\n"
  ],
  [
   "                        \"currency_symbol\": nordpool.cost_settings()[\"symbol\"],\n                        \"battery_w\": battery_state.get(\"power_w\"),\n                        \"meter_fresh\": _meter_ok_at[\"t\"] is not None and time.time() - _meter_ok_at[\"t\"] < 120,\n                        \"fuse_state\": fuse_model.check(_fuse_cfg[\"fuse_a\"], _fuse_cfg[\"margin_a\"])[0] if fuse_model.is_fresh() else \"ok\",\n                        \"fuse_excess_a\": fuse_model.check(_fuse_cfg[\"fuse_a\"], _fuse_cfg[\"margin_a\"])[1] if fuse_model.is_fresh() else 0,\n                        \"peak_reached\": bool(cfg.get(\"peak_shaving_enabled\", True)) and float(consumed_kwh_this_hour) >= float(allowed_kwh_now),\n                        \"ev_charging_grid\": _ev_on and not _ev_sol, \"ev_solar_active\": _ev_on and _ev_sol,\n                        \"solar_yield_to\": _solar_yield(gpm_actions, avg_net, battery_state.get(\"power_w\")),     # #430\n                        \"prices_rest_of_day\": (all_prices or [])[_q:],\n                        \"planned_action\": (_bplan or {}).get(\"action_now\"), \"plan_saving_kr\": (_bplan or {}).get(\"saving_kr\"),\n",
   "                        \"currency_symbol\": nordpool.cost_settings()[\"symbol\"],\n                        \"battery_w\": battery_state.get(\"power_w\"),\n                        \"meter_fresh\": _meter_ok_at[\"t\"] is not None and time.time() - _meter_ok_at[\"t\"] < 120,\n                        \"fuse_state\": fuse_model.check(_fuse_cfg[\"fuse_a\"], _fuse_cfg[\"margin_a\"])[0] if fuse_model.is_fresh() else \"ok\",\n                        \"fuse_excess_a\": fuse_model.check(_fuse_cfg[\"fuse_a\"], _fuse_cfg[\"margin_a\"])[1] if fuse_model.is_fresh() else 0,\n                        \"fuse_inst_over\": fuse_model.instant_over(_fuse_cfg[\"fuse_a\"], _fuse_cfg[\"margin_a\"]),\n                        \"peak_reached\": bool(cfg.get(\"peak_shaving_enabled\", True)) and float(consumed_kwh_this_hour) >= float(allowed_kwh_now),\n                        \"ev_charging_grid\": _ev_on and not _ev_sol, \"ev_solar_active\": _ev_on and _ev_sol,\n                        \"solar_yield_to\": _solar_yield(gpm_actions, avg_net, battery_state.get(\"power_w\")),     # #430\n                        \"prices_rest_of_day\": (all_prices or [])[_q:],\n                        \"planned_action\": (_bplan or {}).get(\"action_now\"), \"plan_saving_kr\": (_bplan or {}).get(\"saving_kr\"),\n"
  ],
  [
   "                    if battery_control.keepalive_allowed(_bdec.get(\"rule\"), _battery.get(\"last\")) and not system_test.active():\n                        battery_driver.refresh()       # håller pågående tvångsladdning och reservnivåns håll vid liv (Solis RC m.fl.)\n                    if not _battery_released and not system_test.active() and battery_control.should_apply(    # pausas medan systemtestet pågår\n                            _bdec, _battery[\"last\"], _battery[\"at\"], now, battery_cfg[\"min_change_minutes\"]):\n                        if battery_commands.apply(_battery_commands, battery_driver, _bdec[\"intent\"], _bdec.get(\"power_w\")):\n                            if _bdec[\"intent\"] == \"charge\" and (not shadow.active() or getattr(battery_driver, '_live_in_shadow', False) is True):\n                                _ramp.grant(\"battery\", ((_bdec.get(\"power_w\") or battery_cfg[\"max_power_w\"])\n                                                        - max(0.0, float(battery_state.get(\"power_w\") or 0.0))) / 230.0 / battery_cfg[\"phases\"])\n                            _battery.update(last=_bdec, at=now)\n                            print(f\"🔋 Batteri: {_bdec['intent']} - {_bdec['reason']}\")\n",
   "                    if battery_control.keepalive_allowed(_bdec.get(\"rule\"), _battery.get(\"last\")) and not system_test.active():\n                        battery_driver.refresh()       # håller pågående tvångsladdning och reservnivåns håll vid liv (Solis RC m.fl.)\n                    if not _battery_released and not system_test.active() and battery_control.should_apply(    # pausas medan systemtestet pågår\n                            _bdec, _battery[\"last\"], _battery[\"at\"], now, battery_cfg[\"min_change_minutes\"]):\n                        if battery_commands.apply(_battery_commands, battery_driver, _bdec[\"intent\"], _bdec.get(\"power_w\")):\n                            _bat_order.update(intent=_bdec[\"intent\"], power_w=_bdec.get(\"power_w\"), t=time.time())\n                            if _bdec[\"intent\"] == \"charge\" and (not shadow.active() or getattr(battery_driver, '_live_in_shadow', False) is True):\n                                _ramp.grant(\"battery\", ((_bdec.get(\"power_w\") or battery_cfg[\"max_power_w\"])\n                                                        - max(0.0, float(battery_state.get(\"power_w\") or 0.0))) / 230.0 / battery_cfg[\"phases\"])\n                            _battery.update(last=_bdec, at=now)\n                            print(f\"🔋 Batteri: {_bdec['intent']} - {_bdec['reason']}\")\n"
  ]
 ],
 "smartbox/fuse_guard.py": [
  [
   "        return (\"ok\", 0.0)\n\n    def mark_cut(self, ts=None):\n        self._last_cut_ts = time.time() if ts is None else float(ts)\n\n    def in_recovery(self, ts=None):\n        ts = time.time() if ts is None else float(ts)\n        return self._last_cut_ts is not None and (ts - self._last_cut_ts) < self.recovery_s\n\n    def ev_cap_a(self, fuse_a, ev_phase_a, margin_a=0.0, ts=None, pending_a=0.0):\n",
   "        return (\"ok\", 0.0)\n\n    def mark_cut(self, ts=None):\n        self._last_cut_ts = time.time() if ts is None else float(ts)\n\n    def instant_over(self, fuse_a, margin_a=0.0, ts=None):\n        \"\"\"Ligger någon fas just nu (senaste avläsningen, ofiltrerad) över arbetsgränsen? Oklart (ingen färsk mätdata) räknas som ja.\"\"\"\n        ts = time.time() if ts is None else float(ts)\n        if not self.is_fresh(ts) or not self._last:\n            return True\n        limit = self._limit(fuse_a, margin_a)\n        return any(float(x) > limit for x in self._last)\n\n    def in_recovery(self, ts=None):\n        ts = time.time() if ts is None else float(ts)\n        return self._last_cut_ts is not None and (ts - self._last_cut_ts) < self.recovery_s\n\n    def ev_cap_a(self, fuse_a, ev_phase_a, margin_a=0.0, ts=None, pending_a=0.0):\n"
  ]
 ]
}
NEW = {}

def target(rel):
    return os.path.join(SB, rel[len("smartbox/"):]) if rel.startswith("smartbox/") else os.path.join(WEB, rel[len("webdashboard/"):])

def read(p):
    return open(p, encoding="utf-8").read()

plan = {}
for rel, content in NEW.items():
    p = target(rel)
    if undo:
        if os.path.exists(p) and not dry:
            os.remove(p); print("borttagen:", p)
        continue
    if dry:
        print("torrkörning ok (ny fil):", p)
    else:
        open(p, "w", encoding="utf-8").write(content); print("skriven:", p)
for rel, reps in JOBS.items():
    p = target(rel)
    bak = p + ".fuse_overload.orig"
    if undo:
        if os.path.exists(bak):
            plan[p] = read(bak)
        continue
    s = read(p)
    if all(new in s for _, new in reps):
        print(rel, ": redan patchad")
        continue
    if os.path.exists(bak):
        s = read(bak)
    for old, new in reps:
        if s.count(old) != 1:
            sys.exit(f"{rel}: ankaret finns {s.count(old)} gånger - din version avviker, inget ändrat")
        s = s.replace(old, new)
    plan[p] = s
for p, s in plan.items():
    if dry:
        print("torrkörning ok:", p)
        continue
    if not undo and not os.path.exists(p + ".fuse_overload.orig"):
        open(p + ".fuse_overload.orig", "w", encoding="utf-8").write(read(p))
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if not dry:
    print("klart - starta om appen (docker restart)")
