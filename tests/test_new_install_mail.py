"""Nyinstallationsmejl (Emil 2026-12-19): vänta en timme, visa var användaren
fastnat (land/ort, vald utrustning, funnel, fel), begär loggen automatiskt vid
strul så loggnumret följer med, och följ upp efter 1/7 dygn om huset inte gått
skarpt — syftet är att hjälpa folk igång, inte att räkna installationer."""
import asyncio
import datetime
import importlib.util
from pathlib import Path

UTC = datetime.timezone.utc


def _mod(tmp_path, name):
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).resolve().parent.parent / "telemetry-collector" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.DB_PATH = str(tmp_path / "t.sqlite3")
    return mod


class _Req:
    def __init__(self, payload):
        self._p = payload

    async def json(self):
        return self._p


def _ingest(mod, house, drivers, funnel=None, version="1.2.368"):
    body = {"house": house, "version": version, "drivers": drivers}
    if funnel:
        body["funnel"] = funnel
    asyncio.run(mod.ingest_drivers(_Req(body)))


def _set_first_seen(mod, house, when):
    with mod._db() as c:
        c.execute("UPDATE known_houses SET first_seen = ? WHERE house = ?",
                  (when.isoformat(), house))


def test_inget_mejl_direkt_och_fastnat_hus_far_loggnummer_i_mejlet(tmp_path):
    mod = _mod(tmp_path, "tc_new_install_1")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    h = "aa" * 8
    _ingest(mod, h, ["country:SE", "area:SE3", "city:Taberg", "price:nordpool",
                     "mode:shadow", "entityhealth:innetemp:unavailable"],
            funnel={"steps": {"installed": 0, "scan_done": 600},
                    "commands": {}, "mode": "shadow"})
    _set_first_seen(mod, h, now - datetime.timedelta(minutes=30))
    assert mod._new_install_tick(now, send=send) == [] and sent == []

    # Efter en timme: strul (ingen utrustning sparad + entitetshälsa) ->
    # logg begärs automatiskt och mejlet väntar på den.
    t1 = now + datetime.timedelta(minutes=31)
    actions = mod._new_install_tick(t1, send=send)
    assert actions == [f"waiting-log:{h[:8]}:h1"] and sent == []
    with mod._db() as c:
        req = c.execute("SELECT id, admin, status FROM log_requests WHERE house = ?", (h,)).fetchone()
    assert req and req[1] == "(automatisk, ny installation)" and req[2] == "pending"

    # Huset svarar med loggen -> mejlet går med loggnummer, plats, steg, hjälp.
    asyncio.run(mod.ingest_support_bundle(_Req(
        {"house": h, "version": "1.2.368", "text": "loggtext", "request_id": req[0]})))
    actions = mod._new_install_tick(t1 + datetime.timedelta(minutes=5), send=send)
    assert actions == [f"sent:{h[:8]}:h1:stuck"] and len(sent) == 1
    subject, body = sent[0]
    assert "utrustning ej sparad" in subject and "Taberg" in subject
    assert "nummer EW-" in body
    assert "Skanning körd" in body and "Utrustning sparad — ej nått" in body
    assert "Nästa hjälp:" in body and "klistra in" in body
    # Aldrig dubbelt.
    assert mod._new_install_tick(t1 + datetime.timedelta(minutes=6), send=send) == []
    assert len(sent) == 1


def test_skarpt_hus_far_ok_mejl_utan_loggbegaran_och_ingen_uppfoljning(tmp_path):
    mod = _mod(tmp_path, "tc_new_install_2")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    h = "bb" * 8
    steps = {s: 60 * i for i, s in enumerate(mod.FUNNEL_STEPS[:10])}
    _ingest(mod, h, ["country:AU", "city:Perth", "heatpump:generic", "mode:sharp"],
            funnel={"steps": steps, "commands": {"switch_on": {"confirmed": 3}},
                    "mode": "sharp"})
    _set_first_seen(mod, h, now - datetime.timedelta(hours=2))
    assert mod._new_install_tick(now, send=send) == [f"sent:{h[:8]}:h1:ok"]
    assert sent[0][0].startswith("✅") and "Perth" in sent[0][0]
    assert "ingen begärd" in sent[0][1]
    with mod._db() as c:
        assert c.execute("SELECT COUNT(*) FROM log_requests").fetchone()[0] == 0
    # 1 och 7 dygn senare: fortfarande skarpt -> inga uppföljningsmejl.
    assert mod._new_install_tick(now + datetime.timedelta(days=1), send=send) == []
    assert mod._new_install_tick(now + datetime.timedelta(days=7), send=send) == []
    assert len(sent) == 1


def test_skugglage_foljs_upp_1_och_7_dygn_och_smtp_fel_forsoks_igen(tmp_path):
    mod = _mod(tmp_path, "tc_new_install_3")
    sent = []
    now = datetime.datetime(2026, 12, 19, 12, 0, tzinfo=UTC)
    h = "cc" * 8
    _ingest(mod, h, ["country:SE", "area:SE4", "heatpump:thermia", "meter:ha",
                     "mode:shadow"],
            funnel={"steps": {"installed": 0, "scan_done": 300,
                              "equipment_saved": 900, "meter_selected": 1000,
                              "shadow": 1200},
                    "commands": {}, "mode": "shadow"})
    _set_first_seen(mod, h, now - datetime.timedelta(hours=2))
    # SMTP nere: inget markeras skickat.
    assert mod._new_install_tick(now, send=lambda s, b: False) == \
        [f"mail-failed:{h[:8]}:h1"]
    send = lambda s, b: sent.append((s, b)) or True
    assert mod._new_install_tick(now, send=send) == [f"sent:{h[:8]}:h1:shadow"]
    assert "verifiering ej godkänd" in sent[0][0]
    first = now - datetime.timedelta(hours=2)
    assert mod._new_install_tick(first + datetime.timedelta(days=1, hours=1),
                                 send=send) == [f"sent:{h[:8]}:d1:shadow"]
    # Efter 7 dygn utan livstecken räknas huset som tyst/strul: logg begärs
    # först, mejlet går när väntetiden löpt ut utan svar.
    t7 = first + datetime.timedelta(days=7, hours=1)
    assert mod._new_install_tick(t7, send=send) == [f"waiting-log:{h[:8]}:d7"]
    assert mod._new_install_tick(t7 + datetime.timedelta(minutes=31),
                                 send=send) == [f"sent:{h[:8]}:d7:stuck"]
    assert "tyst" in sent[-1][1]
    assert len(sent) == 3


def test_befintliga_hus_far_inget_mejlregn_vid_driftsattning(tmp_path):
    mod = _mod(tmp_path, "tc_new_install_4")
    sent = []
    now = datetime.datetime.now(UTC)
    h = "dd" * 8
    # Simulerar gammal databas: huset fanns före tabellen skapades.
    with mod._db() as c:
        c.execute("DROP TABLE new_install_mails")
        c.execute("INSERT INTO known_houses (house, first_seen) VALUES (?, ?)",
                  (h, (now - datetime.timedelta(days=30)).isoformat()))
    assert mod._new_install_tick(now, send=lambda s, b: sent.append((s, b)) or True) == []
    assert sent == []


def test_onboarding_rapporterar_varje_timme_forsta_veckan(tmp_path, monkeypatch):
    import funnel
    state = tmp_path / "funnel_state.json"
    monkeypatch.setattr(funnel, "_path", lambda: str(state))
    t0 = 1_800_000_000.0
    funnel.record_step("installed", now=t0)
    assert funnel.onboarding_report_interval(t0 + 3600) == 3600.0
    funnel.record_step("sharp", now=t0 + 7200)
    assert funnel.onboarding_report_interval(t0 + 7300) == 86400.0


def test_mode_sharp_utan_verifiering_ar_inte_skarpt_och_text_i_duform(tmp_path):
    """Hus 193c63d1 2026-12-19: första riktiga mejlet sa "Läge i systemet:
    sharp" fast inget steg efter installation var nått (mode:sharp betyder
    bara skuggläge av, standard på ny installation), och inklistringstexten
    innehöll intern tredje-persons-instruktion."""
    mod = _mod(tmp_path, "tc_new_install_5")
    sent = []
    send = lambda s, b: sent.append((s, b)) or True
    now = datetime.datetime(2026, 12, 19, 22, 44, tzinfo=UTC)
    h = "193c63d1" + "0" * 8
    _ingest(mod, h, ["country:SE", "area:SE3", "mode:sharp"],
            funnel={"steps": {"installed": 0}, "commands": {}, "mode": "sharp"})
    _set_first_seen(mod, h, now - datetime.timedelta(hours=2))
    # Strul (utrustning ej sparad) -> logg begärs, mejlet väntar in den.
    assert mod._new_install_tick(now, send=send) == [f"waiting-log:{h[:8]}:h1"]
    assert mod._new_install_tick(now + datetime.timedelta(minutes=31),
                                 send=send) == [f"sent:{h[:8]}:h1:stuck"]
    subject, body = sent[0]
    assert "utrustning ej sparad" in subject
    assert "Läge i systemet: sharp" not in body
    assert "ännu inte skarpt (verifiering ej godkänd)" in body
    paste = body.split("klistra in detta", 1)[1]
    assert "Vad har du för utrustning" in paste
    assert "Fråga vad hen" not in paste and "Hjälp hen" not in paste

    # Utrustning+mätare sparade, mode sharp, men verifiering ej godkänd:
    # ska stå vid verifieringen, inte "skarpt men inget bekräftat kommando".
    h2 = "ee" * 8
    _ingest(mod, h2, ["country:SE", "heatpump:thermia", "meter:ha", "mode:sharp"],
            funnel={"steps": {"installed": 0, "equipment_saved": 60,
                              "meter_selected": 120},
                    "commands": {}, "mode": "sharp"})
    _set_first_seen(mod, h2, now - datetime.timedelta(hours=2))
    assert mod._new_install_tick(now, send=send) == [f"sent:{h2[:8]}:h1:shadow"]
    assert "verifiering ej godkänd" in sent[1][0]
    assert "skarpt men inget" not in sent[1][0]
