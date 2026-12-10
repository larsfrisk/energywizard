// Batch 2 (skalet blir Android, ewapp-sidan): temat ägs native i
// Android-appen. Start-URL:ens ?ew_theme=light|dark och live-bryggan
// window.__ewSetTheme(...) sätter data-theme, ewapps egen tema-växling är
// avstängd i native-läge, och webbläsare/PWA är oförändrade.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');

function makeCtx(ua, search = '', storedTheme = null) {
  const classes = new Set();
  const pg = { innerHTML: '', dataset: {}, scrollTop: 0, scrollHeight: 1200, clientHeight: 700,
    classList: { add: (...c) => c.forEach(x => classes.add(x)),
                 remove: (...c) => c.forEach(x => classes.delete(x)),
                 toggle() {}, contains: c => classes.has(c) },
    style: { setProperty() {} }, children: [], querySelectorAll: () => [],
    getBoundingClientRect: () => ({ bottom: 700 }) };
  const attrs = {};
  const root = { innerHTML: '', hidden: false, style: { setProperty() {} },
    classList: { add() {}, remove() {}, toggle() {} }, dataset: {},
    setAttribute(k, v) { attrs[k] = v; }, removeAttribute(k) { delete attrs[k]; },
    getAttribute(k) { return attrs[k] ?? null; },
    addEventListener() {}, querySelectorAll: () => [], querySelector: () => null, remove() {} };
  const element = () => ({ innerHTML: '', hidden: true, style: { setProperty() {} },
    classList: { add() {}, remove() {}, toggle() {} }, dataset: {},
    setAttribute() {}, removeAttribute() {}, addEventListener() {},
    querySelectorAll: () => [], querySelector: () => null, remove() {} });
  const app = element(), tabs = element(), sheet = element(), toast = element(), meta = { content: '' };
  const store = { ew_theme: storedTheme };
  const ctx = vm.createContext({ console,
    document: { documentElement: root, body: element(), hidden: false,
      querySelector: s => s === '#app' ? app : s === '#tabs' ? tabs : s === '#sheet' ? sheet
        : s === '#toast' ? toast : s === '.page' ? pg : s.includes('theme-color') ? meta : null,
      getElementById: () => null, addEventListener() {}, createElement: () => element() },
    localStorage: { getItem: k => store[k] ?? null,
      setItem(k, v) { store[k] = v; }, removeItem(k) { delete store[k]; } },
    navigator: { userAgent: ua }, location: { search }, URLSearchParams,
    innerWidth: 400, innerHeight: 800, history: { replaceState() {} }, addEventListener() {},
    matchMedia: () => ({ matches: false }), setTimeout: () => 0, clearTimeout() {},
    setInterval: () => 0, clearInterval() {}, fetch: async () => ({ status: 200, ok: true, json: async () => ({}) }) });
  ctx.window = ctx;
  vm.runInContext(fs.readFileSync('ewapp/static/app.js', 'utf8').replace(/\nstart\(\);\s*$/, ''), ctx);
  return { ctx, root, meta, store };
}
const BROWSER_UA = 'Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 Chrome/131 Mobile Safari/537.36';
const NATIVE_UA = BROWSER_UA + ' EnergyWizardAndroid/0.2.0';

// --- native: ?ew_theme i start-URL:en vinner över gammalt localStorage-tema ---
let r = makeCtx(NATIVE_UA, '?ew_theme=light', 'dark');
assert.equal(r.root.getAttribute('data-theme'), 'light', 'native: start-URL:ens tema sätts före första render');
assert.equal(r.root.dataset.native, '1');
assert.equal(vm.runInContext('themeMode()', r.ctx), 'light');
assert.equal(r.meta.content, '#f2f5fa', 'theme-color följer ljust tema');

// --- native: live-byte via bryggan, ogiltiga värden ignoreras ---
vm.runInContext('window.__ewSetTheme("dark")', r.ctx);
assert.equal(r.root.getAttribute('data-theme'), 'dark');
assert.equal(r.meta.content, '#0b1220');
vm.runInContext('window.__ewSetTheme("auto"); window.__ewSetTheme(""); window.__ewSetTheme(null)', r.ctx);
assert.equal(r.root.getAttribute('data-theme'), 'dark', 'ogiltigt tema ändrar ingenting');

// --- native: ewapps egen tema-växling är avstängd (knappen är dold i CSS) ---
vm.runInContext('cycleTheme()', r.ctx);
assert.equal(r.root.getAttribute('data-theme'), 'dark', 'cycleTheme gör ingenting i native');
assert.equal(r.store.ew_theme, 'dark', 'localStorage-temat rörs inte i native');

// --- native utan query (äldre app): inget tvång, bryggan kan ändå sätta tema ---
r = makeCtx(NATIVE_UA, '', null);
assert.equal(r.root.getAttribute('data-theme'), null);
vm.runInContext('window.__ewSetTheme("light")', r.ctx);
assert.equal(r.root.getAttribute('data-theme'), 'light');

// --- webbläsare: oförändrat, bryggan/query påverkar inte ---
r = makeCtx(BROWSER_UA, '?ew_theme=light', 'dark');
assert.equal(r.root.getAttribute('data-theme'), null, 'webbläsare: ?ew_theme ignoreras');
assert.equal(r.root.dataset.native, undefined);
vm.runInContext('window.__ewSetTheme("light")', r.ctx);
assert.equal(r.root.getAttribute('data-theme'), null, 'webbläsare: bryggan är avstängd');
assert.equal(vm.runInContext('themeMode()', r.ctx), 'dark', 'webbläsare: localStorage-temat gäller');
vm.runInContext('render = () => {}; cycleTheme()', r.ctx);
assert.equal(r.store.ew_theme, undefined, 'webbläsare: cycleTheme dark→auto som förut');

console.log('ewapp batch 2 passed');
