"""Batteriet ska hållas igen efter ett batteriprov (2026-12-22): planen sade håll, provet lämnade batteriet i auto, och
motorn trodde att hållet fortfarande gällde. Det skickades aldrig igen och batteriet laddade ur mot huset."""
import ast
import os
import textwrap
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import battery_control

SRC = open(os.path.join(os.path.dirname(__file__), "..", "smartbox", "main.py"), encoding="utf-8").read()
HOLD = {"intent": "hold", "power_w": None, "rule": "plan"}
T0 = datetime(2026, 12, 22, 21, 0, tzinfo=timezone.utc)


def _node(pick):
    """Koden ur main.py som den står där (main.py går inte att importera i ett test)."""
    found = [n for n in ast.walk(ast.parse(SRC)) if pick(n)]
    assert len(found) == 1
    return textwrap.dedent(ast.get_source_segment(SRC, found[0], padded=True))


def _env(active):
    env = {"_battery": {"last": HOLD, "at": T0}, "system_test": SimpleNamespace(active=lambda: active["on"]),
           "battery_commands": SimpleNamespace(apply=lambda *a: True), "_battery_commands": None, "battery_driver": None}
    exec(_node(lambda n: isinstance(n, ast.FunctionDef) and n.name == "_system_test_apply"), env)
    return env


RESET = _node(lambda n: isinstance(n, ast.If) and "test_wrote" in ast.unparse(n.test))


def test_hall_skickas_igen_nar_provet_ar_klart():
    active = {"on": True}
    env = _env(active)
    assert env["_system_test_apply"]("discharge", 9000)
    exec(RESET, env)
    assert env["_battery"]["last"] == HOLD                      # provet pågår: motorn rör inget
    assert env["_system_test_apply"]("auto", None)
    active["on"] = False
    exec(RESET, env)
    assert env["_battery"]["last"] is None
    now = T0 + timedelta(minutes=65)
    assert battery_control.should_apply(HOLD, env["_battery"]["last"], env["_battery"]["at"], now)
    env["_battery"].update(last=HOLD, at=now)                   # skickat: nollställs inte en gång till
    exec(RESET, env)
    assert env["_battery"]["last"] == HOLD


def test_nollstallningen_ligger_fore_beslutet_att_skicka():
    assert SRC.index('_battery.get("test_wrote")') < SRC.index("battery_control.should_apply(")


def test_foljer_kontrollen_vantar_medan_provet_styr():
    block = SRC.split("Följer batteriet det vi säger åt det?", 1)[1].split("_battery_follow.step(_bl", 1)[0]
    assert block.index("if system_test.active():") < block.index("elif _hub_maintenance:")
