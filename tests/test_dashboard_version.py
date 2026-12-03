"""Dashboard version display uses evidence from its configured release channel."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import update_check
from test_hot_water_owner_status import web


@pytest.mark.parametrize('state, age, expected', [
    ('up_to_date', 10, 'up_to_date'),
    ('update_available', 10, 'update_available'),
    ('up_to_date', 400, 'unknown'),
    ('error', 10, 'unknown'),
])
def test_header_uses_fresh_configured_image_status(web, monkeypatch, state, age, expected):
    monkeypatch.setenv('APP_VERSION', '1.2.116-staging.25')
    monkeypatch.setattr(web.time, 'time', lambda: 1000)
    no_fallback = Mock(side_effect=AssertionError('Configured channel controls the badge'))
    monkeypatch.setattr(update_check, 'status', no_fallback)
    checker = SimpleNamespace(image='registry.example/ew:channel-lab', running='sha256:running',
        snapshot=lambda: {'status': state, 'last_success_at': 1000 - age, 'interval_seconds': 300})
    monkeypatch.setattr(web, 'IMAGE_UPDATES', checker)
    assert web.api_version() == {'running': '1.2.116-staging.25', 'status': expected}


def test_header_shows_running_build_even_without_update_evidence(web, monkeypatch):
    monkeypatch.setenv('APP_VERSION', '1.2.116-staging.25')
    monkeypatch.setattr(web, 'IMAGE_UPDATES', SimpleNamespace(image='', running=''))
    monkeypatch.setattr(update_check, 'status', lambda: None)
    assert web.api_version() == {'running': '1.2.116-staging.25', 'status': 'unknown'}


def test_header_uses_home_assistant_addon_version_when_available(web, monkeypatch):
    monkeypatch.setenv('APP_VERSION', 'build-commit')
    monkeypatch.setattr(web, 'IMAGE_UPDATES', SimpleNamespace(image='', running=''))
    monkeypatch.setattr(web.time, 'time', lambda: 1000)
    monkeypatch.setattr(update_check, 'status', lambda: {
        'kind': 'addon', 'running': '1.2.116', 'latest': '1.2.117', 'outdated': True, 'checked': 900})
    assert web.api_version() == {'running': '1.2.116', 'status': 'update_available'}
