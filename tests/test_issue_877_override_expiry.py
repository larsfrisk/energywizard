"""#877: alla manuella överstyrningar har tidsgräns/auto-återgång, även force_amps/hold.
Värme/varmvatten 6 h, spa-Eco och bilpaus 24 h, Ladda nu 24 h. En överstyrning utan tid
(satt före versionen eller via HA) stämplas med standardtiden i stället för att avslutas
direkt. Nätaål/effekttariff ligger i system_settings och rörs aldrig här."""
import os
import sys

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))

import charge_now
import timed_override

NOW = 1_700_000_000.0
H = 3600.0


def test_varme_och_varmvatten_utan_tid_stamplas_6h():
    updates, ended = timed_override.plan({"heat": "off", "hotwater": "on"}, [], NOW)
    assert ended == []
    assert updates["heat_until"] == str(int(NOW + 6 * H))
    assert updates["hotwater_until"] == str(int(NOW + 6 * H))


def test_varme_varmvatten_spaeco_gar_tillbaka_till_auto():
    ov = {"heat": "on", "heat_until": str(NOW - 1),
          "hotwater": "off", "hotwater_until": str(NOW - 1),
          "spa_force_eco": "on", "spa_force_eco_until": str(NOW - 1)}
    updates, ended = timed_override.plan(ov, [], NOW)
    assert updates["heat"] == updates["hotwater"] == updates["spa_force_eco"] == "auto"
    assert updates["heat_until"] == updates["hotwater_until"] == updates["spa_force_eco_until"] == ""
    assert {k for k, _ in ended} == {"heat", "hotwater", "spa_force_eco"}


def test_vald_tid_respekteras_och_rors_inte():
    ov = {"hotwater": "on", "hotwater_until": str(NOW + 1800)}
    assert timed_override.plan(ov, [], NOW) == ({}, [])


def test_auto_rors_inte():
    assert timed_override.plan({"heat": "auto", "hotwater": "auto", "spa_force_eco": "auto"},
                               ["tesla"], NOW) == ({}, [])


def test_bilpaus_hold_24h_och_auto_atergang():
    updates, ended = timed_override.plan({"tesla_hold": "on"}, ["tesla"], NOW)
    assert updates == {"tesla_hold_until": str(int(NOW + 24 * H))} and ended == []

    ov = {"tesla_hold": "on", "tesla_hold_until": str(NOW - 1)}
    updates, ended = timed_override.plan(ov, ["tesla"], NOW)
    assert updates == {"tesla_hold": "off", "tesla_hold_until": ""}
    assert ended and ended[0][0] == "tesla_hold"


def test_force_amps_utan_mal_far_24h_tak():
    updates, _ = timed_override.plan({"tesla_force_amps": "16"}, ["tesla"], NOW)
    assert updates == {"tesla_charge_now_until": str(int(NOW + 24 * H))}
    # Med mål/tid redan satt: rörs inte.
    ov = {"tesla_force_amps": "16", "tesla_charge_now_target": "80",
          "tesla_charge_now_until": str(NOW + H)}
    assert timed_override.plan(ov, ["tesla"], NOW) == ({}, [])


def test_ladda_nu_utan_mal_avslutas_efter_24h():
    ov = {"tesla_force_amps": "16", "tesla_charge_now_until": str(NOW + 24 * H)}
    assert charge_now.should_end(ov, "tesla", 50, True, NOW + 23 * H) == (False, None)
    assert charge_now.should_end(ov, "tesla", 50, True, NOW + 24 * H) == (True, "timeout")
    # Full/urkopplad avslutar fortfarande tidigare.
    assert charge_now.should_end(ov, "tesla", 50, False, NOW) == (True, "unplugged")
    assert charge_now.should_end(ov, "tesla", 100, True, NOW, completed=True) == (True, "full")


def test_hold_ror_aldrig_nataal_eller_effekttariff():
    # Peakgräns/effekttariff bor i system_settings (power_limit_kw, peak_shaving_enabled),
    # inte i överstyrningarna. Expiry-planen skriver bara överstyrningsnycklar.
    ov = {"tesla_hold": "on", "tesla_hold_until": str(NOW - 1), "heat": "off",
          "heat_until": str(NOW - 1), "power_limit_kw": "7.5", "peak_shaving_enabled": "true"}
    updates, _ = timed_override.plan(ov, ["tesla"], NOW)
    assert not any("power_limit" in k or "peak" in k for k in updates)
    assert ov["power_limit_kw"] == "7.5" and ov["peak_shaving_enabled"] == "true"
