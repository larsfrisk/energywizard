"""Steg 2b+5 (#930/#953/#954): Grid Rewards-halvorna, verifieringsspärr i
MQTT/ewapp och månadsrapportens mail/premiumgräns.

- Överlämningstaket skrivs en gång per ägarskapsbyte (hand_back/takeover/
  garanti som löper ut), med säkra gränser, aldrig under Tibber-fönstret.
- Värme/spabad flyttas runt blocket bara premium+opt-in, inom komfortgolven,
  Tibber-enheten rörs aldrig.
- Skuggläget lämnas inte via MQTT eller ewapp utan giltigt kvitto (sv/en/cs).
- Månadsrapport: köat mail skickas när SMTP kopplas, automatisk leverans är
  premium/registrerad (admin allt), arkiv/PDF/manuellt mail öppen grund.
"""
import os
from datetime import datetime

import pytest

import ew_settings
import grid_rewards as gr
import monthly_report as mr
import mqtt_bridge
import verification as v

NOW = 1_800_000_000.0
ROOT = os.path.join(os.path.dirname(__file__), "..")


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(ew_settings, "PATH", str(tmp_path / "energywizard.json"))
    ew_settings._cache.update(mtime=None, data={})
    for var in ("EW_SMTP_HOST", "EW_SMTP_PORT", "EW_SMTP_USER",
                "EW_SMTP_PASSWORD", "EW_SMTP_FROM", "SHADOW_MODE"):
        monkeypatch.delenv(var, raising=False)


def config(owner="tibber", **dev):
    base = {"id": "tesla", "kind": "car", "owner": owner, "label": "Tesla"}
    base.update(dev)
    return gr.normalize({"opt_in": True, "devices": [base]})


# ---------- (1) överlämningstak ----------

def test_safe_handover_cap_limits():
    assert gr.safe_handover_cap_a(25, 1, 8, 16) == 16      # laddboxens max
    assert gr.safe_handover_cap_a(20, 1, 8, 16) == 11      # säkring - marginal - huslast
    assert gr.safe_handover_cap_a(16, 1, 12, 16) == 0      # <6 A ryms inte: stopp, inte överlast
    assert gr.safe_handover_cap_a(0, 0, 0, 16) == 0        # okänd säkring gissas aldrig uppåt
    assert gr.safe_handover_cap_a(25, 1, 0, 0) == 0


def test_handover_cap_once_per_ownership_change():
    cfg = config("tibber")
    actions, state = gr.handover_actions(cfg, NOW, 20, 1, 8, {"tesla": 16}, state={})
    assert [(a["kind"], a["cap_a"]) for a in actions] == [("hand_back", 11)]
    state = gr.handover_done(state, actions[0], NOW)
    # Oförändrat Tibber-fönster (även efter omstart, tillståndet persisterat):
    # ingen ny skrivning mot Tibbers enhet.
    actions2, _ = gr.handover_actions(cfg, NOW + 3600, 20, 1, 8, {"tesla": 16}, state=state)
    assert actions2 == []
    # Övertagning (manuell/garanti): taket skrivs som säker startgräns.
    cfg2, _ev = gr.manual_takeover(cfg, "tesla", NOW + 7200, minutes=120)
    actions3, state = gr.handover_actions(cfg2, NOW + 7200, 20, 1, 4, {"tesla": 16}, state=state)
    assert [(a["kind"], a["cap_a"]) for a in actions3] == [("takeover", 15)]
    state = gr.handover_done(state, actions3[0], NOW + 7200)
    # Övertagningen löper ut -> tillbaka till Tibber -> nytt överlämningstak.
    actions4, _ = gr.handover_actions(cfg2, NOW + 7200 + 121 * 60, 20, 1, 8,
                                      {"tesla": 16}, state=state)
    assert [(a["kind"], a["owner"]) for a in actions4] == [("hand_back", "tibber")]
    # EW-ägd bil: inget tak här, planens egna gränser gäller.
    actions5, _ = gr.handover_actions(config("ew"), NOW, 20, 1, 8, {"tesla": 16}, state={})
    assert actions5 == []
    # Batteri får aldrig laddbox-tak.
    bat = gr.normalize({"opt_in": True, "devices": [{"id": "battery", "owner": "tibber"}]})
    assert gr.handover_actions(bat, NOW, 20, 1, 8, {}, state={})[0] == []


def test_handover_cap_shadow_not_marked_applied():
    cfg = config("tibber")
    actions, state = gr.handover_actions(cfg, NOW, 20, 1, 8, {"tesla": 16}, state={})
    state = gr.handover_done(state, actions[0], NOW, applied=False)   # skuggläge
    again, _ = gr.handover_actions(cfg, NOW + 60, 20, 1, 8, {"tesla": 16}, state=state)
    assert len(again) == 1        # skrivs en gång när skarp styrning börjar


# ---------- (2) värme/spabad runt blocket ----------

def shift(**kw):
    base = dict(is_entitled=True, tibber_active=True, tibber_w=0.0,
                fuse_limit_w=13000.0, heat_target_c=22.0, heat_floor_c=20.0,
                spa_target_c=38.0, spa_floor_c=34.0)
    base.update(kw)
    return gr.load_shift(config("tibber"), NOW, **base)


def test_load_shift_premium_optin_comfort_floors():
    out = shift()
    assert out["active"] and out["write_tibber"] is False
    assert out["heat_target_c"] == 20.5          # max -1,5 °C, över golvet 20
    assert out["spa_target_c"] == 34.0 and out["spa_eco"] is True
    # Komfortgolvet bryts aldrig ens om planen redan ligger nära.
    assert shift(heat_target_c=20.4)["heat_target_c"] == 20.0
    assert shift(spa_target_c=33.0)["spa_target_c"] == 33.0   # höjs aldrig av skiftet
    # Hård Tibber-laddning mot säkringen flyttar också egna laster.
    assert shift(tibber_active=False, tibber_w=9000)["active"]
    assert not shift(tibber_active=False, tibber_w=3000)["active"]


def test_load_shift_never_without_premium_or_optin():
    assert not shift(is_entitled=False)["active"]
    no_opt = gr.normalize({"opt_in": False,
                           "devices": [{"id": "tesla", "kind": "car", "owner": "tibber"}]})
    out = gr.load_shift(no_opt, NOW, is_entitled=True, tibber_active=True,
                        heat_target_c=22.0, heat_floor_c=20.0)
    assert not out["active"] and out["heat_target_c"] == 22.0
    ew_owned = gr.load_shift(config("ew"), NOW, is_entitled=True, tibber_active=True,
                             heat_target_c=22.0, heat_floor_c=20.0)
    assert not ew_owned["active"]


# ---------- (4) verifiering kan inte kringgås ----------

FULL = {"_fuse_in_file": True, "fuse": {"main_fuse_a": 20},
        "power_meter": {"driver": "tibber_pulse"},
        "evs": [{"id": "a", "name": "Model Y", "charger": {"id": "box1"}}],
        "battery": {"enabled": False}, "heat_pump": {"enabled": True},
        "solar": {"enabled": False}, "spa": {"enabled": False}}


def test_leave_shadow_error_sv_en_cs():
    items = v.build_items(FULL, {}, indoor_labels=["Hall"])
    for lang in ("sv", "en", "cs"):
        err = v.leave_shadow_error(items, None, lang)
        assert err and "EnergyWizard" in err
    assert "Skuggläget är kvar" in v.leave_shadow_error(items, None, "sv")
    assert "Shadow mode stays" in v.leave_shadow_error(items, None, "en")
    assert "Stínový režim" in v.leave_shadow_error(items, None, "cs")
    rec = v.receipt(items, "owner", 123)
    assert v.leave_shadow_error(items, rec, "sv") is None
    changed = v.build_items({**FULL, "fuse": {"main_fuse_a": 25}}, {},
                            indoor_labels=["Hall"])
    assert v.leave_shadow_error(changed, rec, "sv") is not None   # gammalt kvitto duger inte


def test_mqtt_shadow_off_rejected_without_receipt(monkeypatch):
    ew_settings.update(shadow_mode=True)
    monkeypatch.setattr(v, "gate_error", lambda lang="sv": v.LEAVE_SHADOW_ERROR["sv"])
    events = []
    assert mqtt_bridge._set_switch("shadow_mode", False, journal=events.append) is False
    assert ew_settings.get("shadow_mode") is True                  # kvar i skuggläge
    assert events and events[0]["accepted"] is False
    assert "Verifiera först" in events[0]["reason"]
    # Med giltigt kvitto går det, och att slå PÅ skuggläge går alltid.
    monkeypatch.setattr(v, "gate_error", lambda lang="sv": None)
    mqtt_bridge._set_switch("shadow_mode", False, journal=events.append)
    assert not ew_settings.get("shadow_mode")
    mqtt_bridge._set_switch("shadow_mode", True, journal=events.append)
    assert ew_settings.get("shadow_mode") is True


def test_ewapp_grid_rewards_ui_and_shadow_gate_source():
    app_py = open(os.path.join(ROOT, "ewapp/app.py")).read()
    app_js = open(os.path.join(ROOT, "ewapp/static/app.js")).read()
    wd_js = open(os.path.join(ROOT, "webdashboard/static/app.js")).read()
    assert '"/api/grid-rewards"' in app_py and '"/api/shadow"' in app_py
    assert "verification.gate_error" in app_py          # mobilen kan inte kringgå
    assert "Tibber Grid Rewards" in app_js
    assert "Avancerat" not in app_js                    # ingen Avancerat-rubrik i ewapp
    assert "Avancerat: Tibber Grid Rewards" not in wd_js
    for action in ("gr:optin", "gr:owner:", "gr:takeover:", "gr:handback:"):
        assert action in app_js


# ---------- (5) månadsrapport: mail + premiumgräns ----------

def november():
    return mr.build_report("2026-11", money={"bought_kwh": 2900, "cost": 7576,
                                             "sold_kwh": 0, "income": 0, "net": 7576},
                           timing_kr=1286, counted_days=30, solar_self_kr=448)


class FakeSMTP:
    sent = []

    def __init__(self, host, port):
        self.host, self.port = host, port

    def starttls(self):
        pass

    def login(self, user, password):
        self.user = user

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)

    def quit(self):
        pass


def test_queued_mail_sent_when_smtp_configured():
    mr.freeze(november())
    out = mr.send_email(november(), "emil@example.se")     # ingen tjänst: köas ärligt
    assert out["queued"] and len(mr.pending_mail()) == 1
    assert mr.drain_pending_mail()["sent"] == 0            # fortfarande ingen tjänst
    assert len(mr.pending_mail()) == 1
    # Koppla SMTP i inställningarna (inte bara miljö) -> kön töms på riktigt.
    public = mr.save_mail_settings({"host": "smtp.example.se", "port": 587,
                                    "user": "ew", "password": "hemligt",
                                    "from": "ew@example.se"})
    assert public["configured"] and public["has_password"]
    assert "hemligt" not in str(public)                    # lösenord visas aldrig
    FakeSMTP.sent = []
    drained = mr.drain_pending_mail(smtp_factory=FakeSMTP)
    assert drained["sent"] == 1 and mr.pending_mail() == []
    assert FakeSMTP.sent[0]["To"] == "emil@example.se"
    assert [p.get_filename() for p in FakeSMTP.sent[0].iter_attachments()] == \
        ["energywizard-manadsrapport-2026-11.pdf"]


def test_mail_settings_env_wins_and_disconnect(monkeypatch):
    mr.save_mail_settings({"host": "smtp.settings.se", "port": 2525})
    assert mr.mail_settings()["host"] == "smtp.settings.se"
    monkeypatch.setenv("EW_SMTP_HOST", "smtp.env.se")
    assert mr.mail_settings()["host"] == "smtp.env.se"
    assert mr.public_mail_settings()["source"] == "env"
    monkeypatch.delenv("EW_SMTP_HOST")
    assert mr.save_mail_settings({"host": ""})["configured"] is False
    with pytest.raises(mr.MonthlyReportError):
        mr.save_mail_settings({"host": "smtp.example.se", "port": 99999})


def test_monthly_delivery_premium_boundary():
    mr.freeze(november())
    ew_settings.update(**{mr.EMAIL_KEY: "emil@example.se"})
    calls = []
    den_andra = datetime(2026, 12, 2, 9, 0)
    # Utan registrering: rapporten finns i arkivet, ingen automatisk leverans,
    # och det sägs rakt ut (premium), aldrig låtsas skickat.
    out = mr.maybe_send_due(now=den_andra, entitled=False,
                            send_fn=lambda t, m: calls.append(t) or True)
    assert out["push"] is False and calls == []
    assert out["mail"]["reason"] == "premium"
    assert mr.archived("2026-11") is not None              # arkivet öppen grund
    assert mr.report_pdf(november()).startswith(b"%PDF")   # PDF öppen grund
    info = mr.delivery_info()
    assert info["archive_open"] and info["pdf_open"] and info["manual_email_open"]
    assert "registrerar dig" in info["text"]
    # Admin har allt: automatisk leverans går igenom.
    ew_settings.update(premium_admin=True)
    assert mr.delivery_entitled() is True
    out2 = mr.maybe_send_due(now=den_andra,
                             send_fn=lambda t, m: calls.append(t) or True)
    assert out2["push"] is True and len(calls) == 1
