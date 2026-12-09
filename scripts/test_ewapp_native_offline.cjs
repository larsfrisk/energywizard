// Native-läge (Android-appens WebView) + offline/serverfel i ewapp.
// Android sätter user-agent-suffix " EnergyWizardAndroid/<version>"; då ska
// installationsprompt/-rader aldrig visas. 5xx/nätverksfel ska ge offline-vy
// (eller senast kända data, markerad som gammal), aldrig inloggningsformulär;
// 401/403 vid första hämtningen ger login som förut.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');

function makeCtx({ ua, store, fetchImpl }) {
  const element = () => ({ innerHTML: '', hidden: true, style: { setProperty() {} },
    classList: { add() {}, remove() {}, toggle() {} }, dataset: {},
    setAttribute() {}, removeAttribute() {}, addEventListener() {},
    querySelectorAll: () => [], querySelector: () => null, remove() {} });
  const app = element(), tabs = element(), sheet = element(), retry = element(), lf = element();
  const ctx = vm.createContext({ console,
    document: { documentElement: element(), body: element(), hidden: false,
      querySelector: s => s === '#app' ? app : s === '#tabs' ? tabs : s === '#sheet' ? sheet
        : s === '#offretry' ? retry : s === '#lf' ? lf : null,
      getElementById: id => app.innerHTML.includes(`id="${id}"`) ? element() : null,
      addEventListener() {}, createElement: () => element() },
    localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: k => { delete store[k]; } },
    navigator: { userAgent: ua }, location: { search: '' }, URLSearchParams,
    innerWidth: 400, innerHeight: 800, history: { replaceState() {} }, addEventListener() {},
    matchMedia: () => ({ matches: false }), setTimeout: () => 0, clearTimeout() {},
    setInterval: () => 0, clearInterval() {}, fetch: fetchImpl });
  ctx.window = ctx;
  vm.runInContext(fs.readFileSync('ewapp/static/app.js', 'utf8').replace(/\nstart\(\);\s*$/, ''), ctx);
  vm.runInContext('page = "bil";', ctx);
  return { ctx, app };
}
const resp = (status, body = {}) => async () => ({ status, ok: status < 300, json: async () => body });
const BROWSER_UA = 'Mozilla/5.0 (Linux; Android 15; SM-S921B) AppleWebKit/537.36 Chrome/131 Mobile Safari/537.36';
const NATIVE_UA = BROWSER_UA + ' EnergyWizardAndroid/0.2.0';

(async () => {
  // --- native-markering ---
  let { ctx } = makeCtx({ ua: NATIVE_UA, store: {}, fetchImpl: resp(200) });
  assert.equal(vm.runInContext('isNativeApp()', ctx), true);
  assert.equal(vm.runInContext('needInstall()', ctx), false, 'native: ingen installationsprompt/-rad');
  ({ ctx } = makeCtx({ ua: BROWSER_UA, store: {}, fetchImpl: resp(200) }));
  assert.equal(vm.runInContext('isNativeApp()', ctx), false);
  assert.equal(vm.runInContext('needInstall()', ctx), true, 'webbläsare: oförändrat');
  ({ ctx } = makeCtx({ ua: BROWSER_UA, store: { ew_installed: '1' }, fetchImpl: resp(200) }));
  assert.equal(vm.runInContext('needInstall()', ctx), false, 'installerad PWA: oförändrat');

  // --- 503 utan cache: offline-vy, inte login ---
  let r = makeCtx({ ua: BROWSER_UA, store: {}, fetchImpl: resp(503, { detail: 'Servern svarar inte' }) });
  await vm.runInContext('load()', r.ctx);
  assert.match(r.app.innerHTML, /Ingen kontakt med servern/);
  assert.match(r.app.innerHTML, /Försök igen/);
  assert.doesNotMatch(r.app.innerHTML, /id="lf"|type="password"/);

  // --- nätverksfel utan cache: offline-vy, inte login ---
  r = makeCtx({ ua: BROWSER_UA, store: {}, fetchImpl: async () => { throw new TypeError('Failed to fetch'); } });
  await vm.runInContext('load()', r.ctx);
  assert.match(r.app.innerHTML, /Ingen kontakt med servern/);
  assert.doesNotMatch(r.app.innerHTML, /id="lf"/);

  // --- 503 med cachad data: senast kända data, markerad som gammal ---
  const cache = JSON.stringify({ t: Date.now() - 3600000, ROLE: 'owner', ME: 'owner',
    S: { ok: true, role: 'owner', user: 'owner', cars: [], health: [] }, EN: null, GR: null });
  r = makeCtx({ ua: NATIVE_UA, store: { ew_last_state: cache }, fetchImpl: resp(503, {}) });
  await vm.runInContext('load()', r.ctx);
  assert.match(r.app.innerHTML, /offlinebar/);
  assert.match(r.app.innerHTML, /visar senast kända data/);
  assert.match(r.app.innerHTML, /Data kan vara gammal/);
  assert.match(r.app.innerHTML, /Senast uppdaterad \d\d:\d\d/);
  assert.doesNotMatch(r.app.innerHTML, /id="lf"|Installera som app/);

  // --- 401: login som förut, med kort platshållare ---
  const store401 = { ew_last_state: cache };
  r = makeCtx({ ua: BROWSER_UA, store: store401, fetchImpl: resp(401, { detail: 'Inte inloggad' }) });
  await vm.runInContext('load()', r.ctx);
  assert.match(r.app.innerHTML, /id="lf"/);
  assert.match(r.app.innerHTML, /placeholder="Användarnamn"/);
  assert.match(r.app.innerHTML, /Tomt eller admin = ägare/);
  assert.equal(store401.ew_last_state, undefined, '401 rensar offline-cachen');

  // --- 403 vid första hämtningen: login ---
  r = makeCtx({ ua: BROWSER_UA, store: {}, fetchImpl: resp(403, { detail: 'Inte tillåtet' }) });
  await vm.runInContext('load()', r.ctx);
  assert.match(r.app.innerHTML, /id="lf"/);

  // --- 403 på secure-åtgärd: inte login/offline, felet når anroparen (lösenordsflödet) ---
  r = makeCtx({ ua: BROWSER_UA, store: {}, fetchImpl: resp(403, { detail: 'secure' }) });
  await assert.rejects(vm.runInContext('api("secure", { password: "x" })', r.ctx),
    e => e.status === 403 && !e.offline && e.message === 'secure');
  assert.doesNotMatch(r.app.innerHTML, /id="lf"/);

  // --- lyckad hämtning cachar senast kända data och rensar offline-läget ---
  const store = {};
  r = makeCtx({ ua: BROWSER_UA, store, fetchImpl: async (url) => ({
    status: 200, ok: true,
    json: async () => String(url).includes('state')
      ? { ok: true, role: 'owner', user: 'owner', cars: [], health: [] } : {} }) });
  await vm.runInContext('load()', r.ctx);
  assert.equal(vm.runInContext('OFFLINE', r.ctx), false);
  const saved = JSON.parse(store.ew_last_state);
  assert.ok(saved.t > 0 && Array.isArray(saved.S.cars), 'senast kända data cachad i localStorage');

  console.log('ewapp native-markering + offline/serverfel passed');
})().catch(e => { console.error(e); process.exit(1); });
