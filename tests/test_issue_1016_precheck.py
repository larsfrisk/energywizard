"""#1016: förkontrollen säger token, klocka och version, supportpaketet får förkontrollen, Docker-nät med compose."""
import os
import sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, os.path.join(ROOT, "smartbox"))

import home_search


def test_token_clock_and_version_have_texts_and_links():
    rows = {r["check"]: r for r in home_search.precheck(
        {"ha_token": False, "clock_dns": False, "version": False, "disk": True})}
    assert rows["ha_token"]["ha_link"] == "/profile/security" and not rows["ha_token"]["ok"]
    assert rows["clock_dns"]["action"] and rows["version"]["ha_link"]
    assert [r["check"] for r in home_search.precheck({"disk": True, "ha_token": False})][0] == "ha_token"


def test_docker_bridge_gives_copy_paste_compose():
    hint = home_search.docker_bridge_hint(["172.18.0.3"], None)
    assert "network_mode: host" in hint["compose"]


def test_web_wires_checks_and_links():
    app = open(os.path.join(ROOT, "webdashboard", "app.py"), encoding="utf-8").read()
    js = open(os.path.join(ROOT, "webdashboard", "static", "app.js"), encoding="utf-8").read()
    assert "checks.update(_precheck_ha_token_clock())" in app and 'checks["version"]' in app
    assert '{ search: _homeSearch || {}, checks, errors: [] }' in js
    assert "haLink(c.ha_link)" in js and 'result["ha_ui"]' in app


def test_support_package_has_no_secrets():
    pkg = home_search.support_package("1.2.3", {"ha_token": False},
                                      {"devices": [{"name": "Pump", "ip": "192.168.1.227", "token": "abc"}]},
                                      [{"entity": "sensor.x", "host": "10.0.0.2"}], [])
    text = repr(pkg)
    assert "192.168.1.227" not in text and "abc" not in text and "10.0.0.2" not in text
