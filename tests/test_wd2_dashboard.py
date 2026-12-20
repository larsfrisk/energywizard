"""Tester för att wd2 är standardgränssnittet på webbdashboarden och /wd2/ redirectar dit."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_wd2_ar_standard_och_wd2_rutt_redirectar():
    py = (ROOT / "webdashboard/app.py").read_text(encoding="utf-8")
    assert '@app.get("/wd2")' in py
    assert '@app.get("/wd2/")' in py
    assert py.index('@app.get("/wd2/")') < py.index('@app.get("/{full_path:path}")')
    assert '"wd2/wd2.css", "wd2/wd2.js"' in py

    html = (ROOT / "webdashboard/static/index.html").read_text(encoding="utf-8")
    js = (ROOT / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
    css = (ROOT / "webdashboard/static/wd2/wd2.css").read_text(encoding="utf-8")
    assert "<base" not in html
    assert html.index("static/app.js") < html.index("static/wd2/wd2.js")
    assert "static/wd2/wd2.css" in html and 'id="bnav"' in html and 'id="themebtn"' in html
    assert 'href="mobile/"' in html
    assert "kurvlabb" in js and "bnav" in js and "html.w2m" in css


def test_design_1_2_3_header_hem_kontrast_tryckytor():
    """Designgenomlysning 2026-12-12, fixordning 1-3."""
    js = (ROOT / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
    css = (ROOT / "webdashboard/static/wd2/wd2.css").read_text(encoding="utf-8")
    style = (ROOT / "webdashboard/static/style.css").read_text(encoding="utf-8")
    app = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    # 1: header A - overflow-knapp + sällanåtgärder med etiketter i Mer-menyn
    assert "w2-morebtn" in js and "Fler åtgärder" in js
    assert "w2-sub-mobile" in js and "Växla tema" in js and "Logga ut" in js
    assert 'html.w2m #themebtn, html.w2m #logoutbtn { display:none; }' in css
    # 2: promo-banners efter hus/följsamhet, besparing efter KPI, husbild kompakt synlig på mobil (#956)
    assert "androidpromoslot" in js and "plannerslot" in js and ".w2-two" in js
    assert "html.w2m .w2-house { display:block; }" in css
    assert "html.w2m .grid { grid-template-columns:repeat(2,1fr);" in css
    # 3: Nordisk blå (#955) + tryckytor minst 44 px
    assert "--bg:#F4F7FA" in style and "--primary:#1D6FB8" in style and "--deep:#0F4C81" in style
    assert "--warn:#B45309" in style and "--bad:#B91C1C" in style and "--r:14px" in style
    assert "min-height:44px; height:44px" in style  # .icobtn
    assert ".seg button { min-height:44px;" in style
    assert "background:var(--primary);color:#fff" in app  # Aktivera gratis, vit text på Nordisk blå


def test_toast_syns_ovanfor_bottennavigeringen_pa_mobil():
    """2026-12-15: "Ange ett enhetsnamn" doldes bakom bnav (z-index 31) på telefon."""
    css = (ROOT / "webdashboard/static/wd2/wd2.css").read_text(encoding="utf-8")
    app = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert "html.w2m #toast { bottom:calc(86px + env(safe-area-inset-bottom)); z-index:40; }" in css
    # Validering vid fältet: namnfältet scrollas fram och fokuseras vid tomt namn
    assert 'toast("⚠️ Ange ett enhetsnamn")' in app
    assert "nameEl.scrollIntoView" in app and "nameEl.focus" in app


def test_oversikt_skelett_doljer_klassiska_beslutstexten_tills_wd2_ar_redo():
    """2026-12-17: på telefon syntes klassiska översiktens stora beslutstext i sekunder
    innan wd2-huvudet (efter fem API-anrop) ersatte den. Skelett ska täcka tills redo."""
    js = (ROOT / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
    css = (ROOT / "webdashboard/static/wd2/wd2.css").read_text(encoding="utf-8")
    # Skelettet visas före klassiska renderingen och tas bort först i finally
    assert "const gen = showOversiktSkeleton();" in js
    assert js.index("showOversiktSkeleton();") < js.index("await classicOversikt();")
    assert "finally" in js and "hideOversiktSkeleton(gen);" in js
    # Emil 2026-12-20: skelettet släpper ALDRIG på tid – 6 s-timern avslöjade
    # klassiska beslutstexten i sekunder på telefon. Efter 8 s säger skelettet
    # i stället att det tar längre tid än vanligt.
    assert "setTimeout(hideOversiktSkeleton, 6000)" not in js
    assert "Det tar längre tid än vanligt att ladda översikten…" in js
    assert "w2-skel-slow" in js and "8000" in js
    # Varje enhance-anrop har timeout (overview 20 s, övriga 8 s) och datan
    # hämtas parallellt med klassiska renderingen, inte efter den
    assert 'okT("api/overview", 20000)' in js
    assert js.count("8000") >= 6
    assert js.index("const dataP = fetchEnhanceData();") < js.index("await classicOversikt();")
    # Generationsräknare: gammal körning avslöjar aldrig nyare laddning
    assert "w2SkelGen" in js and "gen !== w2SkelGen" in js
    # Navigering bort mitt i laddningen städar skelettet
    assert js.count("hideOversiktSkeleton();") >= 1
    # Klassiskt fel (overview nere) ger felkort med Försök igen, inte evig Laddar…
    assert "w2-oversikt-retry" in js and "Försök igen" in js
    # Uttalad fallback: klassiska vyn visas bara när wd2-huvudet inte byggdes
    assert "w2-classic-fallback" in js
    assert "#main:not(.w2-classic-fallback) .card:has(> .dhead) { display:none; }" in css
    # visibility (inte display:none) så diagram under tiden får rätt storlek
    assert "#main.w2-loading { visibility:hidden; }" in css
    assert "#w2-skeleton { grid-area:main;" in css
    assert "prefers-reduced-motion" in css and "w2skel" in css


def test_oversikt_beslutstexten_dubbleras_inte_i_just_nu():
    """2026-12-17 video: stora beslutstexten flashade och kortet dubblerades –
    samma motivering stod i beslutskortet och i "Just nu"-kortets rader."""
    js = (ROOT / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
    css = (ROOT / "webdashboard/static/wd2/wd2.css").read_text(encoding="utf-8")
    app = (ROOT / "webdashboard/static/app.js").read_text(encoding="utf-8")
    assert 'whyRows ? `<div class="flow-why" style="display:grid' in app
    # Klassbaserad döljning: style-selektorn ensam matchade inte webbläsarens
    # normaliserade "display: grid" (Emil 2026-12-20, dubbleringen syntes igen)
    assert "#flowslot .flow-why { display:none; }" in css
    assert '#flowslot .flow-notes > div[style*="display: grid"]' in css
    # Dubbelkörning av enhance bygger inte ett andra huvud
    assert 'dh.isConnected' in js and '$("w2top")' in js


def test_oversikt_bred_skarm_a_hus_vanster_planklocka_hoger():
    """Emil 2026-12-18 variant A: bred skärm hus vänster, planklocka + elpris höger.

    Enhetskortet flyttar under raden (inget innehåll tappas), planklockan är
    samma EWPlanClock som Plan-sidan och döljs på smal skärm/mobil."""
    js = (ROOT / "webdashboard/static/wd2/wd2.js").read_text(encoding="utf-8")
    css = (ROOT / "webdashboard/static/wd2/wd2.css").read_text(encoding="utf-8")
    # Hus före planklocka i samma rad, enhetskortet efter raden
    assert js.index('<div class="w2-two"><div class="card"><h2>Huset just nu</h2>') < js.index("${clockCard}</div>") < js.index("Följer enheterna planen idag?")
    assert "Planklocka · i dag" in js
    assert 'class="card w2-clockcard"' in js and 'class="card w2-devcard"' in js
    # Riktig data: api/planclock monteras med EWPlanClock, händelser ur api/plan
    assert 'okT("api/planclock", 8000)' in js and 'okT("api/plan", 8000)' in js
    assert "window.EWPlanClock.mount(clockEl, pc" in js
    assert "planEventsHtml(plan)" in js and "Ingen plan att visa just nu." in js
    # 53/47 bara på bred skärm och aldrig i mobilläge; klockan dold annars
    assert "@media (min-width:1200px)" in css
    assert "html:not(.w2m) .w2-two { grid-template-columns:53fr 47fr;" in css
    assert ".w2-clockcard { display:none; }" in css
    assert "html:not(.w2m) .w2-clockcard { display:block;" in css
