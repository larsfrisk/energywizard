"""#588-#595: nätverksfel mot HA i skrivfunktionerna är drift (⚠️), inte ett programfel som blir ett GitHub-ärende."""
import os
import sys
from unittest.mock import patch

import pytest
import requests

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "smartbox")))
import homeassistant


def _out(capsys, exc, fn, *a):
    with patch.object(homeassistant.requests, "post", side_effect=exc), patch.object(homeassistant.requests, "get", side_effect=exc):
        fn(*a)
    return capsys.readouterr().out


def test_connectionerror_och_invalidurl_blir_varning(capsys):
    for exc in (requests.ConnectionError("nere"), requests.exceptions.InvalidURL("fel adress"), requests.Timeout("tid")):
        o = _out(capsys, exc, homeassistant.toggle_spa_plug, True, "switch.spa")
        assert o.startswith("⚠️") and "❌" not in o
        o = _out(capsys, exc, homeassistant.set_gecko_target, 38.0, "number.spa_target")
        assert "❌" not in o


def test_oväntat_fel_förblir_fel(capsys):
    o = _out(capsys, ValueError("konstigt"), homeassistant.toggle_spa_plug, True, "switch.spa")
    assert o.startswith("❌")


def test_http_fel_förblir_fel(capsys):
    o = _out(capsys, requests.HTTPError("500 Server Error"), homeassistant.toggle_spa_plug, True, "switch.spa")
    assert o.startswith("❌")


@pytest.mark.parametrize("status", [502, 503, 504])
def test_gateway_vid_skrivning_ar_drift(capsys, status):
    """#629: Supervisor-proxyn under omstart ska inte bli ett GitHub-ärende."""
    response = requests.Response()
    response.status_code = status
    err = requests.HTTPError(response=response)
    o = _out(capsys, err, homeassistant.set_switch, "switch.lampa", False)
    assert o.startswith("⚠️") and "❌" not in o


def test_andra_gatewayforsoket_ar_ocksa_varning(capsys, monkeypatch):
    """#629: omprövningen i _call_service får inte göra om 503 till ett felärende."""
    response = requests.Response()
    response.status_code = 503
    err = requests.HTTPError(response=response)
    monkeypatch.setattr(homeassistant.time, "sleep", lambda _s: None)
    o = _out(capsys, err, homeassistant.set_number, "number.offset", 1.0)
    assert "❌" not in o and o.count("⚠️") == 2


@pytest.mark.parametrize("status", [401, 404])   # 500 är drift sedan 7f0c5de, se test_ha_http_error_629.py
def test_http_status_som_kravs_ar_kvar_som_fel(capsys, status):
    response = requests.Response()
    response.status_code = status
    err = requests.HTTPError(response=response)
    o = _out(capsys, err, homeassistant.set_switch, "switch.lampa", True)
    assert o.startswith("❌")
