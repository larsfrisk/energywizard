// Batch 3 (2A, ewapp-sidan): native NavigationBar i Android-appen.
// window.__ewSetTab('<flik>') styr ewapp från native; ewapp speglar
// aktuell flik + varningsantal + rollens flikar tillbaka via
// EnergyWizardNative.onNativeTab(...). Bara med bryggan närvarande:
// äldre appversioner och webbläsare/PWA behåller ewapps egen flikrad.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');

function makeCtx(ua, bridge) {
  const element = () => ({ innerHTML: '', hidden: true, style: { setProperty() {} },
    classList: { add() {}, remove() {}, toggle() {} }, dataset: {},
    setAttribute() {}, removeAttribute() {}, addEventListener() {},
    querySelectorAll: () => [], querySelector: () => null, remove() {} });
  const app = element(), sheet = element(), toast = element(), root = element();
  const store = {};
  const pushed = [];
  const ctx = vm.createContext({ console,
    document: { documentElement: root, body: element(), hidden: false,
      querySelector: s => s === '#app' ? app : s === '#sheet' ? sheet
        : s === '#toast' ? toast : null,
      getElementById: () => null, addEventListener() {}, createElement: () => element() },
    localStorage: { getItem: k => store[k] ?? null,
      setItem(k, v) { store[k] = v; }, removeItem(k) { delete store[k]; } },
    navigator: { userAgent: ua }, location: { search: '' }, URLSearchParams,
    innerWidth: 400, innerHeight: 800,
    history: { replaceState() {}, pushState(st) { pushed.push(st); } },
    addEventListener() {},
    matchMedia: () => ({ matches: false }), setTimeout: () => 0, clearTimeout() {},
    setInterval: () => 0, clearInterval() {},
    fetch: async () => ({ status: 200, ok: true, json: async () => ({}) }) });
  ctx.window = ctx;
  if (bridge) ctx.EnergyWizardNative = bridge;
  vm.runInContext(fs.readFileSync('ewapp/static/app.js', 'utf8').replace(/\nstart\(\);\s*$/, ''), ctx);
  // render/load stubbas: testet gäller flikbryggan, inte sidritningen.
  vm.runInContext('render = () => {}; load = async () => {};', ctx);
  return { ctx, root, store, pushed };
}
const BROWSER_UA = 'Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/131 Mobile Safari/537.36';
const NATIVE_UA = BROWSER_UA + ' EnergyWizardAndroid/0.2.0';

// --- native med brygga: flikval styr ewapp och speglas tillbaka ---
{
  const reports = [];
  const { ctx, root, store, pushed } = makeCtx(NATIVE_UA,
    { onNativeTab: (tab, warnings, tabs) => reports.push([tab, warnings, tabs]) });
  assert.equal(vm.runInContext('nativeNav()', ctx), true);
  vm.runInContext('S = { health: [{}, {}] }; page = "hem";', ctx);
  vm.runInContext('window.__ewSetTab("plan")', ctx);
  assert.equal(vm.runInContext('page', ctx), 'plan', 'native val byter flik i ewapp');
  assert.equal(store.ew_page, 'plan', 'flikvalet sparas som vid eget flikklick');
  assert.equal(JSON.stringify(pushed), JSON.stringify([{ page: 'plan' }]), 'historikpost som vid eget flikklick');
  vm.runInContext('reportNativeTab()', ctx);
  assert.deepEqual(reports, [['plan', 2, 'hem,bil,hus,plan,historik,nyheter']],
    'flik + varningsantal + rollens flikar rapporteras till native');
  assert.equal(root.dataset.nativeNav, '1', 'data-native-nav döljer ewapps flikrad');
  vm.runInContext('reportNativeTab()', ctx);
  assert.equal(reports.length, 1, 'oförändrat tillstånd rapporteras inte igen (5 s-poll)');
  vm.runInContext('S = { health: [] }; reportNativeTab()', ctx);
  assert.deepEqual(reports[1], ['plan', 0, 'hem,bil,hus,plan,historik,nyheter'],
    'ändrat varningsantal rapporteras (badge native)');

  // Familjerollen saknar Hus/Historik: ogiltigt val snäpper tillbaka.
  vm.runInContext('ROLE = "family"; VIEWAS = ""; page = "bil";', ctx);
  vm.runInContext('window.__ewSetTab("hus")', ctx);
  assert.equal(vm.runInContext('page', ctx), 'bil', 'familj kan inte välja Hus');
  assert.deepEqual(reports[reports.length - 1], ['bil', 0, 'hem,bil,plan,nyheter'],
    'aktuell flik rapporteras om så native markering korrigeras');
}

// --- native utan brygga (äldre appversion): ewapps flikrad kvar ---
{
  const { ctx } = makeCtx(NATIVE_UA, null);
  assert.equal(vm.runInContext('nativeNav()', ctx), false);
  vm.runInContext('reportNativeTab()', ctx);   // ska vara no-op, inte kasta
}

// --- webbläsare: bryggan styr ingenting ---
{
  const reports = [];
  const { ctx } = makeCtx(BROWSER_UA,
    { onNativeTab: (tab, warnings, tabs) => reports.push([tab, warnings, tabs]) });
  assert.equal(vm.runInContext('nativeNav()', ctx), false);
  const before = vm.runInContext('page', ctx);
  vm.runInContext('window.__ewSetTab("plan")', ctx);
  assert.equal(vm.runInContext('page', ctx), before, '__ewSetTab är avstängd i webbläsare');
  vm.runInContext('reportNativeTab()', ctx);
  assert.equal(reports.length, 0);
}
console.log('batch3 ewapp: OK');
