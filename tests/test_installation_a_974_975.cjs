// #974/#975 variant A: frågetecken vid varje val, förslaget märkt
// Rekommenderad, fel val stoppas med varning. Verkligt Pulse-fall 2026-12-16.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('webdashboard/static/app.js', 'utf8');
const css = fs.readFileSync('webdashboard/static/style.css', 'utf8');
assert.match(css, /\.helpbtn \{/);
assert.match(css, /\.meterwarn \{/);
assert.match(css, /select\.meterpick option \{ white-space:normal/);

const context = vm.createContext({
  document: { addEventListener() {}, getElementById() { return null; } },
  esc: (s) => String(s),
});
const start = source.indexOf('const EW_HELP = {');
const end = source.indexOf('async function mountPumpControl()');
assert.ok(start > 0 && end > start);
vm.runInContext(source.slice(start, end) + '\nglobalThis.EW_HELP = EW_HELP; globalThis._meter = null;', context);

// Frågetecken finns för alla valområden i guiden/inställningarna.
for (const key of ['main_meter', 'pump_meter', 'cars', 'heat_pump', 'solar',
                   'spa', 'battery', 'chargers', 'grid_meter', 'price',
                   'sensors', 'sharp', 'setup_password', 'setup_ha', 'discovery']) {
  const btn = context.helpBtn(key);
  assert.match(btn, /data-help="/, key);
  assert.match(btn, />\?</, key);
  const h = context.EW_HELP[key];
  for (const field of ['title', 'what', 'example', 'wrong', 'empty']) {
    assert.ok(h[field] && h[field].length > 3, `${key}.${field}`);
  }
}
// Värmepumpens mätare: Husdata ej installerad -> lämna tomt, uppskattad.
assert.match(context.EW_HELP.pump_meter.empty, /Husdata inte är installerad/);
assert.match(context.EW_HELP.pump_meter.empty, /uppskattad/);

// Mätarlistan: förslaget märkt, fel val märkt, värde+enhet synligt.
const meterState = {
  config: { pump: { mode: 'total', entities: [] }, main: { entities: [] }, others: [] },
  entities: [
    { entity: 'sensor.tibber_pulse_effekt', name: 'Tibber Pulse Effekt', state: '3119', unit: 'W', verdict: 'recommended', reason: 'Momentan effekt' },
    { entity: 'sensor.tibber_pulse_max_effekt', name: 'Tibber Pulse Max effekt', state: '12892', unit: 'W', verdict: 'wrong', reason: 'Högsta effekten' },
  ],
  recommended: 'sensor.tibber_pulse_effekt',
};
vm.runInContext('_meter = ' + JSON.stringify(meterState), context);
const opts = context.meterOptions([]);
assert.match(opts, /★ Rekommenderad · Tibber Pulse Effekt · sensor\.tibber_pulse_effekt · 3119 W/);
assert.match(opts, /⚠ Fel val som huvudmätare · Tibber Pulse Max effekt/);

// Fel val stoppas: samma mätare på båda ställena, fel sorts givare.
assert.match(context.meterChoiceProblem({
  main: { entities: ['sensor.tibber_pulse_effekt'] },
  pump: { entities: ['sensor.tibber_pulse_effekt'] },
}), /samma mätare/);
assert.match(context.meterChoiceProblem({
  main: { entities: ['sensor.tibber_pulse_max_effekt'] },
  pump: { entities: [] },
}), /fel sorts givare/);
// Rätt val + tom pumpmätare (Husdata ej installerad) går igenom.
assert.equal(context.meterChoiceProblem({
  main: { entities: ['sensor.tibber_pulse_effekt'] },
  pump: { entities: [] },
}), '');

console.log('Installation A: help buttons, recommended marking and stop warnings verified');
