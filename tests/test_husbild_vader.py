"""Väder och "bilen hemma" i husbilden (lokal utgåva)."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "smartbox"))
import husbild

TESLA = {"id": "tesla", "name": "Tesla", "entities": {}}


def st(state, **a):
    return {"state": state, "attributes": a}


def tracker(state, **a):
    return {"device_tracker.lars_tesla_location": st(state, source_type="gps", latitude=1.0, **a),
            "device_tracker.lars_tesla_route": st("unknown", source_type="gps"),
            "device_tracker.telefon": st("home", source_type="gps")}


def test_smhi_används_först_och_vinden_blir_m_per_s():
    w = husbild.weather_from_ha({"weather.forecast_home": st("sunny", temperature=3),
                                 "weather.smhi_x": st("cloudy", cloud_coverage=100, temperature=1.5, wind_speed=18, wind_speed_unit="km/h")})
    assert w == {"clouds": 100, "rain": 0, "snow": 0, "thunder": False, "wind": 5.0, "temp": 1.5}


def test_trasig_entitet_hoppas_över_och_prognosen_är_reserv():
    s = {"weather.smhi_x": st("unavailable"), "weather.forecast_home": st("snowy-rainy", temperature=0)}
    assert husbild.weather_from_ha(s)["snow"] == husbild.weather_from_ha(s)["rain"] == 1
    assert husbild.weather_from_ha({"weather.a": st("unknown")}) is None
    assert husbild.weather_from_forecast((40, 2, -1, 0, 0.8, 0))["snow"] == 2
    assert husbild.weather_from_forecast((40, 2, 5, 3, 0, 80)) == {"clouds": 100, "rain": 2, "snow": 0, "thunder": True, "wind": 2, "temp": 5}
    assert husbild.weather_from_forecast(None) is None


def test_bilen_hittas_på_namnet_och_okänd_plats_behåller_förra_läget():
    assert husbild.car_home(TESLA, tracker("not_home")) is False
    assert husbild.car_home(TESLA, tracker("home")) is True
    assert husbild.car_home(TESLA, tracker("Jobbet")) is False
    assert husbild.car_home(TESLA, tracker("unavailable"), before=False) is False
    assert husbild.car_home(TESLA, tracker("unknown")) is None
    own = {**TESLA, "entities": {"tracker": "device_tracker.telefon"}}
    assert husbild.car_home(own, tracker("not_home")) is True


def test_läget_sparas_bara_vid_ändring_och_utan_position(monkeypatch):
    monkeypatch.setattr(husbild, "_last", {"value": None, "at": 0.0})
    out, s = [], {**tracker("not_home", longitude=2.0), "weather.smhi_x": st("cloudy", temperature=1.5)}
    go = lambda t, **k: husbild.tick(s, [TESLA], write=out.append, now_s=t, elevation=-5.0, outdoor=2.2, **k)
    assert go(1000) and not go(1060) and go(1120, snow_on_panels=True) and go(1120 + husbild.REWRITE_S, snow_on_panels=True)
    v = json.loads(out[0])
    assert v["home"] == {"tesla": False} and v["wx"]["night"] and v["wx"]["temp"] == 2.2 and json.loads(out[1])["wx"]["panel_snow"]
    assert "latitude" not in out[0] and "2.0" not in out[0]


def test_gammalt_läge_visas_inte():
    class C:
        def __init__(self, v): self.v = v
        def execute(self, *a): return self
        def scalar(self): return self.v
    raw = json.dumps({"wx": {"clouds": 5}, "home": {"tesla": True}, "at": 1000})
    assert husbild.read(C(raw), 1600) == {"wx": {"clouds": 5}, "home": {"tesla": True}, "battery2": None}
    assert husbild.read(C(raw), 1000 + husbild.MAX_AGE_S + 1) is None
    assert husbild.read(C(None), 1) is None and husbild.read(C("skräp"), 1) is None


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")
def test_bilden_ritar_rätt_saker():
    js = (ROOT / "webdashboard/static/wd2/husbild_a.js").read_text(encoding="utf-8")
    code = "global.window={};global.localStorage={getItem:()=>null,setItem(){}};" + js + """
const c=(scene,car)=>window.EWHusA.render({scene,d:{},cars:[{key:'ev_tesla',label:'Tesla',w:0,active:false,detail:'Laddar inte · 81 %',...car}],sol:{w:0,active:false},nat:{w:900,active:true,detail:'Köper 900 W'},
hus:{w:1},animate:true,fw:w=>w+' W',short:t=>t,pg:()=>'',E:x=>String(x),N:(v,n)=>Number(v).toFixed(n),balance:'',variants:[]});
const wx={clouds:100,rain:0,snow:0,wind:2,temp:1.9};
console.log(JSON.stringify([c(null),c({wx,home:{tesla:false}}),c({wx,home:{tesla:false}},{active:true,w:7000}),c({wx:{...wx,snow:2,panel_snow:true,night:true},home:{tesla:true}}),c({wx:{...wx,rain:1,snow:1},home:{}})]));"""
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    plain, gone, charging, snow, sleet = json.loads(r.stdout)
    assert 'class="car' in plain and "cloud" not in plain and "Ute" not in plain       # utan läge: som förut
    assert 'class="car' not in gone and "Inte hemma · 81 %" in gone and "hang" in gone and "Ute 1.9 °C" in gone
    assert 'class="car on"' in charging and "flow buy" in charging                     # laddar här = hemma, vad GPS:en än säger
    assert snow.count("psnow") == 3 and "moon" in snow and "flake" in snow and 'class="sun"' not in snow
    assert "drop" in sleet and "flake" in sleet


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")
def test_alla_väder_går_att_rita():
    js = (ROOT / "webdashboard/static/wd2/husbild_a.js").read_text(encoding="utf-8")
    code = "global.window={};global.localStorage={getItem:()=>null,setItem(){}};" + js + """
let n=0;const B=[undefined,null,{label:'SAJ',w:-250,soc:72},{label:'SAJ',w:1418,soc:null},{label:'SAJ',w:null,soc:5}];
for(const night of [true,false]) for(const clouds of [0,5,30,60,100]) for(const rain of [0,1,2,3]) for(const snow of [0,1,2,3]) for(const thunder of [true,false])
 for(const wind of [null,0,30]) for(const battery2 of B){
  const s=window.EWHusA.render({scene:{wx:{night,clouds,rain,snow,thunder,wind,temp:wind,panel_snow:!!snow},home:{},battery2},d:{},cars:[],sol:{w:0},nat:{w:0,detail:''},hus:{w:1},animate:n%2===0,
   fw:w=>w+' W',short:t=>t,pg:()=>'',E:x=>String(x),N:(v,k)=>Number(v).toFixed(k),balance:'',paused:false,mobile:false,variants:[]});
  if(/NaN|undefined|Infinity/.test(s)) throw new Error(JSON.stringify([night,clouds,rain,snow,thunder,wind,battery2])); n++;}
console.log(n);"""
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-600:]
    assert int(r.stdout) == 2 * 5 * 4 * 4 * 2 * 3 * 5


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")
def test_tomten_syns_på_julafton_även_i_mobilens_beskurna_bild():
    js = (ROOT / "webdashboard/static/wd2/husbild_a.js").read_text(encoding="utf-8")
    code = "global.window={};global.localStorage={getItem:()=>null,setItem(){}};const D=Date;let now;global.Date=class extends D{constructor(...a){super(...(a.length?a:[now]))}static now(){return D.parse(now)}};" + js + """
const c=(mobile,at)=>{now=at;return window.EWHusA.render({scene:{},d:{},cars:[],sol:{w:0},nat:{w:0,detail:''},hus:{w:1},animate:true,mobile,
fw:w=>w+' W',short:t=>t,pg:()=>'',E:x=>String(x),N:(v,n)=>Number(v).toFixed(n),balance:'',variants:[]});};
console.log(JSON.stringify([c(true,'2026-12-24T08:00:00Z'),c(false,'2026-12-24T08:00:00Z'),c(true,'2026-12-24T23:30:00Z')]));"""
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    phone, desktop, christmas_day = json.loads(r.stdout)
    x0, y0, w, h = map(float, re.search(r'viewBox="([^"]+)"', phone).group(1).split())
    x, y, k = map(float, re.search(r'w2sleigh"><g transform="translate\((\S+) (\S+)\) scale\((\S+)\)"', phone).groups())
    # Släden är 0..186 bred och -4..48 hög, och glider 26 åt vänster och 6 upp och ner (w2glide).
    assert x0 <= x - 26 and x + 186 * k <= x0 + w and y0 <= y - 4 * k - 6 and y + 48 * k + 6 <= y0 + h
    assert 'w2sleigh"><g transform="translate(390 14)"' in desktop
    assert "w2sleigh" not in christmas_day                                             # 00.30 svensk tid den 25


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js krävs")
def test_utetemperaturen_syns_i_mobilens_beskurna_bild():
    js = (ROOT / "webdashboard/static/wd2/husbild_a.js").read_text(encoding="utf-8")
    code = "global.window={};global.localStorage={getItem:()=>null,setItem(){}};const D=Date;let now;global.Date=class extends D{constructor(...a){super(...(a.length?a:[now]))}static now(){return D.parse(now)}};" + js + """
const c=(mobile,scene,d,at='2026-12-29T12:00:00Z')=>{now=at;return window.EWHusA.render({scene,d,cars:[],sol:{w:0},nat:{w:0,detail:''},hus:{w:1},animate:true,mobile,
fw:w=>w+' W',short:t=>t,pg:()=>'',E:x=>String(x),N:(v,n)=>Number(v).toFixed(n),balance:'',variants:[]});};
const wx={clouds:0,rain:0,snow:0,wind:0,temp:0.9};
console.log(JSON.stringify([c(true,{wx},{outdoor_temp:5}),c(true,null,{outdoor_temp:0}),c(true,{},{}),c(false,{wx},{}),c(true,{wx},{},'2026-12-24T12:00:00Z')]));"""
    r = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=20)
    assert r.returncode == 0, r.stderr
    phone, no_weather, unknown, desktop, xmas = json.loads(r.stdout)
    spot = r'<text class="ts" x="446" y="98" text-anchor="middle">Ute</text><text class="tv halo" x="446" y="120" text-anchor="middle">%s °C</text>'
    assert re.search(spot % "0.9", phone) and re.search(spot % "0.0", no_weather)       # utan väder: pumpens givare
    assert "Ute</t" not in unknown and "halo" not in desktop
    assert "Ute</tspan>" in xmas and "halo" not in xmas                                  # på julafton under släden
