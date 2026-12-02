"""DHI verification preserves signature checks and platform binding."""
import importlib.util
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from threading import Barrier
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('vex', ROOT / 'scripts/verify_dhi_vex.py')
vex = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vex)


def test_all_optional_images_share_pinned_bases():
    assert set(vex.pinned_bases(ROOT)) == {'builder', 'runtime'}


def test_full_verification_has_no_fallback(tmp_path):
    run = Mock(return_value=Mock(returncode=0, stdout='verified', stderr=''))
    assert vex.verify('scout', 'image', 'linux/amd64', 'key', tmp_path / 'vex.json', run) == 'docker-key-and-transparency-log'
    command = run.call_args.args[0]
    assert '--verify' in command and command[command.index('--key') + 1] == 'key'
    assert '--skip-tlog' not in command and run.call_count == 1


def test_only_missing_log_entry_allows_key_only_mode(tmp_path):
    run = Mock(side_effect=[Mock(returncode=1, stdout='', stderr='no matching signatures: signature not found in transparency log'),
                            Mock(returncode=0, stdout='key verified', stderr='')])
    assert vex.verify('scout', 'image', 'linux/amd64', 'key', tmp_path / 'vex.json', run) == 'docker-key-only-public-log-entry-missing'
    fallback = run.call_args.args[0]
    assert '--verify' in fallback and '--key' in fallback and '--skip-tlog' in fallback


@pytest.mark.parametrize('error', ['bad signature', 'not logged in', 'connection failed'])
def test_other_failures_never_relax_verification(tmp_path, error):
    run = Mock(return_value=Mock(returncode=1, stdout='', stderr=error))
    with pytest.raises(RuntimeError):
        vex.verify('scout', 'image', 'linux/arm64', 'key', tmp_path / 'vex.json', run)
    assert run.call_count == 1


def test_key_verification_failure_is_fatal(tmp_path):
    run = Mock(side_effect=[Mock(returncode=1, stdout='', stderr='no matching signatures: signature not found in transparency log'),
                            Mock(returncode=1, stdout='', stderr='bad signature')])
    with pytest.raises(RuntimeError, match='Docker-key verification failed'):
        vex.verify('scout', 'image', 'linux/amd64', 'key', tmp_path / 'vex.json', run)


def test_timeout_retains_partial_output_and_never_uses_fallback(tmp_path):
    run = Mock(side_effect=subprocess.TimeoutExpired(
        'scout', vex.SCOUT_TIMEOUT, output=b'checking signature\n',
        stderr=b'no matching signatures: signature not found in transparency log'))
    with pytest.raises(RuntimeError, match=f'runtime-amd64 full verification: timed out after {vex.SCOUT_TIMEOUT}s'):
        vex.verify('scout', 'image', 'linux/amd64', 'key', tmp_path / 'runtime-amd64.json', run)
    log = (tmp_path / 'runtime-amd64.verification.log').read_text(encoding='utf-8')
    assert 'checking signature' in log and 'timed out' in log
    assert run.call_count == 1


def test_four_platform_checks_overlap_and_preserve_summary_order(tmp_path, monkeypatch):
    ready = Barrier(4, timeout=5)

    def platform_check(scout, key, target, name, reference, arch, digest):
        ready.wait()
        return {'base': name, 'platform': arch}

    manifest = {'manifests': [
        {'digest': f'sha256:{arch}', 'platform': {'os': 'linux', 'architecture': arch}}
        for arch in ('amd64', 'arm64')
    ]}
    monkeypatch.setattr(vex, 'urlopen', lambda *args, **kwargs: BytesIO(b'key'))
    monkeypatch.setattr(vex.subprocess, 'run', Mock(return_value=Mock(stdout=json.dumps(manifest))))
    monkeypatch.setattr(vex, 'verify_platform', platform_check)
    monkeypatch.setattr(sys, 'argv', ['verify_dhi_vex.py', '--output', str(tmp_path)])
    vex.main()

    assert json.loads((tmp_path / 'summary.json').read_text(encoding='utf-8'))['results'] == [
        {'base': base, 'platform': arch}
        for base in ('builder', 'runtime') for arch in ('amd64', 'arm64')
    ]


def document(digest='abc', status='under_investigation'):
    return {'@context': 'https://openvex.dev/ns/v0.2.0',
            'statements': [{'products': [{'@id': 'image@sha256:' + digest}], 'status': status}]}


def test_scout_receives_the_platform_manifest_from_the_pinned_index(tmp_path, monkeypatch):
    target = tmp_path / 'runtime-amd64.json'
    reference = 'dhi.io/python:3.11-debian13@sha256:index'

    def verify(scout, platform_reference, platform, key, output):
        assert platform_reference == 'dhi.io/python:3.11-debian13@sha256:abc'
        assert platform == 'linux/amd64'
        output.write_text(json.dumps(document(status='not_affected')), encoding='utf-8')
        return 'docker-key-and-transparency-log'

    monkeypatch.setattr(vex, 'verify', verify)
    result = vex.verify_platform('scout', 'key', target, 'runtime', reference, 'amd64', 'sha256:abc')
    assert result['reference'] == reference
    assert result['manifest_digest'] == 'sha256:abc'
    assert result['statuses'] == {'not_affected': 1}


def test_investigations_are_retained():
    assert vex.validate_vex(document(), 'abc') == {'under_investigation': 1}


@pytest.mark.parametrize('data', [{}, {'statements': []}, document('other'), document(status='unknown')])
def test_invalid_or_wrong_platform_vex_fails(data):
    with pytest.raises(ValueError):
        vex.validate_vex(data, 'abc')
