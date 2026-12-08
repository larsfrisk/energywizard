"""#734: hus utan solceller fick en påhittad solprognos (modellen antar 16 kW) och texten
"Sol väntas (19 kWh)" lästes som solel. Solsken genom fönstren är verkligt även utan paneler,
men ingen solel ska räknas, loggas eller planeras."""
from datetime import datetime, timedelta
from pathlib import Path

import weather
from gpm import GlobalPriorityManager
from house_config import battery_settings, has_solar

ROOT = Path(__file__).resolve().parents[1]
T0 = datetime(2026, 12, 6, 3, 0)


def test_utan_solceller_ar_solprognosen_noll():
    assert weather.get_solar_forecast_now_and_next(has_solar=False) == (0.0, 0.0)


def test_has_solar_ur_installationen():
    assert not has_solar({})
    assert not has_solar({"solar": {"enabled": False}})
    assert has_solar({"solar": {"enabled": True}})
    assert battery_settings({"battery": {"enabled": True}})["has_solar"] is False
    assert battery_settings({"battery": {"enabled": True}, "solar": {"enabled": True}})["has_solar"] is True


def test_batteriplanen_raknar_ingen_solel_utan_solceller():
    src = (ROOT / "smartbox" / "battery_plan.py").read_text(encoding="utf-8")
    assert 'settings.get("has_solar") is False' in src


def test_soltexten_sager_solsken_inte_kwh():
    st = {"now": T0, "car_ids": [], "indoor_temp": 20.5, "indoor_min": 19.0, "indoor_max": 22.5,
          "temp_cheap": 22.0, "temp_expensive": 20.0, "current_price": 0.2, "dynamic_limit": 1.0,
          "hysteresis": 0.1, "outdoor_avg_5d": 0.0, "heat_stop_outdoor": 17.0,
          "sun_day": {"sunny": True, "kwh": 19}}
    a = GlobalPriorityManager().evaluate(st)
    log = "\n".join(a["log"])
    assert "genom fönstren" in log and "19 kWh" not in log


def test_varmvatten_texten_utan_start_stopp_forklarar():
    js = (ROOT / "webdashboard" / "static" / "app.js").read_text(encoding="utf-8")
    assert "Laddas till ${d.heat_battery ?" not in js          # inget "Laddas till –°C" längre
    assert "start- och stopptemperatur syns inte än" in js


def test_ev_och_spa_planen_utan_solceller():
    src = (ROOT / "smartbox" / "decisions.py").read_text(encoding="utf-8")
    assert "car_data.get('has_solar') is False" in src and "0.0 if not has_solar" in src
    main = (ROOT / "smartbox" / "main.py").read_text(encoding="utf-8")
    assert '"has_solar": HAS_SOLAR' in main and "has_solar=HAS_SOLAR" in main
