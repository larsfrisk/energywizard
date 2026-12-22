from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


def test_linechart_has_yaxis_unit_and_tooltip():
    js = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    start = js.index("function lineChart(elId, series, opts)")
    end = js.index("async function loadPage", start)
    fn = js[start:end]
    assert "tooltip:" in fn
    assert "name: unit" in fn
    assert 'unit: moneyUnit() + "/kWh"' in js
    # Temperaturen ritas av weatherChart: grader på axeln, °C i rutan man får upp
    weather = js[js.index("function weatherChart(elId, rows)"):js.index("async function renderPrognos()")]
    assert 'formatter: "{value}°"' in weather and "°C`" in weather
    assert "tooltip:" in weather and "m/s" in weather
