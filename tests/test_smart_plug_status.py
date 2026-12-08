"""#217 read-only smart-plug status/savings view: snapshot, decode, publisher, card."""
import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

import smart_plug_status as S
from smart_plugs import Controller

T = 1794528000.


def config(**changes):
    return dict(enabled=True, devices=[dict(enabled=True, nonessential=True, switch='switch.tv',
                                            off_above=2., restore_below=1., min_on_minutes=5,
                                            min_off_minutes=5, power='sensor.tv_power',
                                            standby_below_w=5, standby_minutes=5, **changes)])


def snapshot(state='on', context='initial'):
    return dict(entity_id='switch.tv', state=state, context={'id': context},
                last_changed='2026-11-01T00:00:00+00:00')


def held_off_controller():
    """TV held off by the price policy, with accrued avoided energy."""
    c = Controller(config())
    read = Mock(return_value=snapshot())
    write = Mock(return_value=snapshot('off', 'ew-off'))
    c.tick(3, T, read, write, power=lambda e: 40.)
    c.tick(3, T + 300, read, write, power=lambda e: 40.)
    write.assert_called_once_with('switch.tv', False)
    read.return_value = snapshot('off', 'ew-off')
    c.tick(3, T + 360, read, write, power=lambda e: 0.)
    c.tick(3, T + 420, read, write, power=lambda e: 0.)
    return c


def test_snapshot_reports_held_off_reason_and_savings():
    c = held_off_controller()
    report = S.snapshot(c, cut=('switch.tv',), now=T + 420)
    assert report['schema'] == 1 and report['reported_at'] == T + 420
    (row,) = report['devices']
    assert row['entity'] == 'switch.tv' and row['state'] == 'off'
    assert row['held_off'] is True and row['reason'] == 'price'
    assert row['presence_cut'] is True and row['has_power'] is True
    assert row['last_w'] == 40. and row['avoided_kwh'] > 0 and row['avoided_money'] > 0
    assert row['off_above'] == 2. and row['restore_below'] == 1.
    decoded = S.decode(json.dumps(report), T + 430)
    assert decoded['fresh'] and decoded['totals']['held_off'] == 1
    assert decoded['totals']['avoided_kwh'] == pytest.approx(row['avoided_kwh'], abs=1e-4)


def test_snapshot_unseen_paused_and_no_devices():
    assert S.snapshot(Controller(None), now=T) is None
    c = Controller(config())
    (row,) = S.snapshot(c, now=T)['devices']
    assert row['state'] == 'unseen' and row['held_off'] is False and row['reason'] is None
    c.state['switch.tv'] = {'paused': True}
    (row,) = S.snapshot(c, now=T)['devices']
    assert row['state'] == 'paused'


def test_decode_rejects_stale_future_and_tampered_reports():
    report = S.snapshot(held_off_controller(), now=T + 420)
    raw = json.dumps(report)
    assert S.decode(raw, T + 420 + S.MAX_AGE_S)['fresh']
    for bad in (None, '', '[]', '{', 'x' * 16385):
        assert S.decode(bad, T + 420)['fresh'] is False
    assert S.decode(raw, T + 420 + S.MAX_AGE_S + 1)['fresh'] is False   # stale
    assert S.decode(raw, T + 419)['fresh'] is False                     # future
    tampered = json.loads(raw)
    tampered['devices'][0]['reason'] = 'manual'
    assert S.decode(json.dumps(tampered), T + 420)['fresh'] is False
    tampered = json.loads(raw)
    tampered['devices'][0]['held_off'] = False                          # reason without held_off
    assert S.decode(json.dumps(tampered), T + 420)['fresh'] is False
    tampered = json.loads(raw)
    tampered['devices'] *= 2                                            # duplicate entity
    assert S.decode(json.dumps(tampered), T + 420)['fresh'] is False
    tampered = json.loads(raw)
    tampered['devices'][0]['entity'] = 'switch.tv; DROP TABLE overrides'
    assert S.decode(json.dumps(tampered), T + 420)['fresh'] is False
    tampered = json.loads(raw)
    tampered['devices'][0]['avoided_kwh'] = float('nan')
    assert S.decode(json.dumps(tampered), T + 420)['fresh'] is False


def test_decode_strips_unknown_fields_and_recomputes_totals():
    report = S.snapshot(held_off_controller(), now=T + 420)
    report['raw_config'] = 'private'
    report['devices'][0]['token'] = 'private'
    report['totals'] = {'avoided_kwh': 9999}
    decoded = S.decode(json.dumps(report), T + 420)
    assert decoded['fresh'] and 'private' not in json.dumps(decoded)
    assert decoded['totals']['avoided_kwh'] < 1


def test_publisher_never_blocks_or_raises_and_skips_empty():
    writer = Mock(side_effect=OSError('database down'))
    publisher = S.Publisher(writer=writer)
    assert publisher.submit(Controller(None), now=T) is False
    assert publisher.submit(held_off_controller(), now=T + 420) is True
    publisher.queue.join()
    writer.assert_called_once()
    assert writer.call_args.args[0]['devices'][0]['entity'] == 'switch.tv'


@pytest.mark.skipif(shutil.which('node') is None, reason='Node.js required')
def test_status_card_in_english_and_czech_and_hides_when_disabled():
    script = r'''
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('webdashboard/static/app.js', 'utf8');
const start = source.indexOf('function smartPlugStatusHtml(');
assert(start >= 0);
const card = {hidden: true}, body = {isConnected: true, innerHTML: ''};
const context = {Date, Number, Object, window: {}, moneyUnit: () => 'kr',
  document: {getElementById: id => id === 'smartplugstatuscard' ? card : body},
  setTimeout: () => 1, clearTimeout: () => {},
  esc: value => String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')};
Date.now = () => 1794823200000;
vm.createContext(context);
vm.runInContext(source.slice(start, source.indexOf('async function mountMqtt()', start)), context);
const status = {fresh: true, shadow: false, reported_at: Date.now()/1000,
  totals: {devices: 1, held_off: 1, paused: 0, avoided_kwh: 0.12, avoided_money: 0.36},
  devices: [{entity: 'switch.tv', state: 'off', held_off: true, reason: 'price',
    presence_cut: false, standby_off: false, has_power: true, standby_since: null,
    last_w: 40, avoided_kwh: 0.12, avoided_money: 0.36, off_above: 2, restore_below: 1,
    token: '<script>secret</script>'}]};
for (const lang of ['en','cs']) {
  const dict = JSON.parse(fs.readFileSync('smartbox/i18n/'+lang+'.json', 'utf8'));
  context.I18N = {lang, tr: text => { assert(Object.hasOwn(dict, text), text); return dict[text]; }};
  context.window.I18N = context.I18N;
  const html = context.smartPlugStatusHtml(status);
  assert(html.includes(dict['avstängd av EnergyWizard vid högt pris']), html);
  assert(html.includes('switch.tv') && !html.includes('secret') && !html.includes('<script>'));
  assert(context.smartPlugStatusHtml({...status, reported_at: status.reported_at - 181})
    .includes(dict['Okänd eller inaktuell status']));
  assert(context.smartPlugStatusHtml(null).includes(dict['Okänd eller inaktuell status']));
}
(async () => {
  context.api = async path => { assert.equal(path, 'api/smart-plug-status'); return {enabled: false}; };
  await context.mountSmartPlugStatus(); assert(card.hidden);
  context.api = async () => ({enabled: true, status});
  await context.mountSmartPlugStatus(); assert(!card.hidden && body.innerHTML.includes('switch.tv'));
  context.api = async () => { throw Error('private error'); };
  await context.mountSmartPlugStatus(); assert(card.hidden);
})().catch(error => { console.error(error); process.exitCode = 1; });
'''
    result = subprocess.run(['node', '-e', script], cwd=Path(__file__).resolve().parents[1],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
