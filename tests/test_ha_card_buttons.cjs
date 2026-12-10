const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

function matches(el, sel) {
  if (!el) return false;
  if (sel === "button[data-select]") return el.tag === "button" && el.attrs && Object.prototype.hasOwnProperty.call(el.attrs, "data-select");
  if (sel.startsWith(".")) {
    const cls = sel.slice(1);
    return String(el.className || "").split(/\s+/).includes(cls);
  }
  const attr = sel.match(/^\[([^\]=]+)\]$/);
  if (attr) return el.attrs && Object.prototype.hasOwnProperty.call(el.attrs, attr[1]);
  return el.tag === sel;
}

class El {
  constructor(tag) {
    this.tag = tag;
    this.children = [];
    this.parentElement = null;
    this.className = "";
    this.hidden = false;
    this.disabled = false;
    this.type = "";
    this.style = {};
    this.dataset = {};
    this.attrs = {};
    this.textContent = "";
    this.isConnected = true;
    this._listeners = {};
    const self = this;
    this.classList = {
      contains(c) { return String(self.className).split(/\s+/).includes(c); },
      add(c) { if (!this.contains(c)) self.className = (self.className + " " + c).trim(); },
      remove(c) { self.className = String(self.className).split(/\s+/).filter((x) => x && x !== c).join(" "); },
    };
  }
  setAttribute(name, value) {
    this.attrs[name] = String(value);
    if (name.startsWith("data-")) {
      const key = name.slice(5).replace(/-([a-z])/g, (_, c) => c.toUpperCase());
      this.dataset[key] = String(value);
    }
  }
  removeAttribute(name) { delete this.attrs[name]; }
  addEventListener(ev, fn) { (this._listeners[ev] ||= []).push(fn); }
  click() { (this._listeners.click || []).forEach((fn) => fn()); }
  appendChild(child) { child.parentElement = this; this.children.push(child); return child; }
  closest(sel) {
    let node = this;
    while (node) { if (matches(node, sel)) return node; node = node.parentElement; }
    return null;
  }
  querySelector(sel) {
    for (const child of this.children) {
      if (matches(child, sel)) return child;
      const found = child.querySelector(sel);
      if (found) return found;
    }
    return null;
  }
  querySelectorAll(sel) {
    const out = [];
    const walk = (node) => {
      for (const child of node.children || []) {
        if (matches(child, sel)) out.push(child);
        walk(child);
      }
    };
    walk(this);
    return out;
  }
}

const timers = [];
const ctx = {
  HTMLElement: class {},
  customElements: { define() {}, get() {} },
  document: { createElement: (tag) => new El(tag) },
  window: {},
  CustomEvent: class {},
  console,
  setTimeout(fn, ms) { const id = timers.push({ fn, ms, cleared: false }) - 1; return id; },
  clearTimeout(id) { if (timers[id]) timers[id].cleared = true; },
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync("ha-cards/energywizard-cards.js", "utf8"), ctx);

const src = fs.readFileSync("ha-cards/energywizard-cards.js", "utf8");
assert.match(src, /min-height:40px/);
assert.match(src, /cmdFailed/);
assert.match(src, /Hemma eller borta/);
assert.match(src, /Home or away/);
assert.match(src, /select\.energywizard_ev_\$\{c\.id\}_mode/);

const t = {
  awayModes: { Hemma: "Hemma", Borta: "Borta" },
  awayHint: "hint",
  awayWhy: { manual: "manuellt" },
  rowAway: "Hemma eller borta",
  rowHeat: "Rumsvärme",
  rowCharge: "Laddning",
  summer: "Sommarstrategi",
  summerHint: "sommarhint",
  summerModes: { Av: "Av", "Endast varmvatten": "Endast varmvatten" },
  heatModes: { Auto: "Auto", Varm: "Varm", Sänkt: "Sänkt" },
  heatHint: "värmehint",
  modes: { Auto: "Auto", "Ladda nu": "Ladda nu", Pausa: "Pausa" },
  confirmAway: "Fortsätta?",
  confirmYes: "Fortsätt",
  confirmNo: "Avbryt",
  waiting: "Väntar…",
  sent: "Skickat",
  cmdFailed: "fail",
  cmdTimeout: "Inget svar. Försök igen.",
};
const awayState = (state, blocked) => ({
  states: { "select.energywizard_away_mode": { state, attributes: { options: ["Hemma", "Borta"], blocked: blocked || "" } } },
});

const html = ctx.awayCtl(awayState("Hemma"), {}, t);
assert.match(html, /Hemma eller borta/);
const hemmaTag = html.match(/<button[^>]*data-option="Hemma"[^>]*>/)[0];
const bortaTag = html.match(/<button[^>]*data-option="Borta"[^>]*>/)[0];
assert.match(hemmaTag, /class="cmd on"/);
assert.doesNotMatch(hemmaTag, /data-confirm/);
assert.match(bortaTag, /class="cmd"/);
assert.match(bortaTag, /data-confirm="1"/);
assert.equal(ctx.awayCtl(awayState("Hemma"), { controls: false }, t), "");
assert.match(ctx.awayCtl(awayState("Hemma", "manual"), {}, t), /manuellt/);

const heatHass = { states: { "select.energywizard_heat_mode": { state: "Auto", attributes: { options: ["Auto", "Varm", "Sänkt"] } } } };
const heat = ctx.selectCtl(heatHass, {}, "select.energywizard_heat_mode", t.heatModes, t.heatHint, t.rowHeat);
assert.match(heat, /Rumsvärme/);
assert.match(heat, /värmehint/);
assert.doesNotMatch(heat, /data-confirm/);
const summerHass = { states: { "select.energywizard_summer_strategy": { state: "Av", attributes: { options: ["Endast varmvatten", "Av"] } } } };
const summer = ctx.selectCtl(summerHass, {}, "select.energywizard_summer_strategy", t.summerModes, t.summerHint, t.summer);
assert.match(summer, />Sommarstrategi</);
assert.match(summer, /sommarhint/);
assert.doesNotMatch(summer, /Sommarstrategi: sommarhint/);
const car = ctx.selectRow({ states: { "select.energywizard_ev_tesla_mode": { state: "Auto", attributes: { options: ["Auto", "Ladda nu", "Pausa"] } } } },
  {}, "select.energywizard_ev_tesla_mode", t.modes, "", t.rowCharge);
assert.match(car, /Laddning/);
assert.doesNotMatch(car, /class="why"/);

function button(option, on, confirm, entity) {
  const el = new El("button");
  el.className = on ? "cmd on" : "cmd";
  el.setAttribute("data-select", entity);
  el.setAttribute("data-option", option);
  if (confirm) el.setAttribute("data-confirm", "1");
  el.textContent = option;
  return el;
}
function mount(buttons) {
  const root = new El("div");
  const ctl = new El("div");
  ctl.className = "ctl";
  const seg = new El("div");
  seg.className = "seg ctl-seg";
  buttons.forEach((b) => seg.appendChild(b));
  ctl.appendChild(seg);
  root.appendChild(ctl);
  return root;
}
function host(callService) { return { _hass: { callService }, _t: () => t }; }
const statOf = (root) => root.querySelector(".cmdstat");

(async () => {
  let calls = [];
  const hemma = button("Hemma", true, false, "select.energywizard_away_mode");
  const borta = button("Borta", false, true, "select.energywizard_away_mode");
  const root = mount([hemma, borta]);
  ctx.bindSelects(root, host((domain, service, data) => { calls.push(data); }));
  hemma.click();
  assert.deepEqual(calls, []);
  borta.click();
  borta.click();
  assert.deepEqual(calls, []);
  assert.equal(root.querySelectorAll(".confirm").length, 1);
  const panel = root.querySelector(".confirm");
  assert.equal(panel.hidden, false);
  assert.equal(panel.querySelector(".why").textContent, "Fortsätta?");
  assert.equal(panel.querySelector("[data-confirm-yes]").textContent, "Fortsätt");
  panel.querySelector("[data-confirm-no]").onclick();
  assert.equal(panel.hidden, true);
  assert.deepEqual(calls, []);
  borta.click();
  panel.querySelector("[data-confirm-yes]").onclick();
  assert.deepEqual(calls, [{ entity_id: "select.energywizard_away_mode", option: "Borta" }]);
  assert.equal(borta.disabled, false);
  assert.equal(borta.style.opacity, "");
  assert.equal(statOf(root).textContent, "Skickat");
  assert.equal(statOf(root).style.color, "");

  const pausa = button("Pausa", false, false, "select.energywizard_ev_tesla_mode");
  const failRoot = mount([pausa]);
  ctx.bindSelects(failRoot, host(() => { throw new Error("Brokern svarade inte"); }));
  pausa.click();
  assert.equal(pausa.disabled, false);
  assert.equal(pausa.style.opacity, "");
  assert.equal(statOf(failRoot).textContent, "Brokern svarade inte");
  assert.equal(statOf(failRoot).style.color, "#e0443f");

  const varm = button("Varm", false, false, "select.energywizard_heat_mode");
  const hangRoot = mount([varm]);
  let resolveHang;
  ctx.bindSelects(hangRoot, host(() => new Promise((resolve) => { resolveHang = resolve; })));
  varm.click();
  assert.equal(varm.disabled, true);
  assert.equal(varm.style.opacity, "");
  assert.match(varm.className, /wait/);
  assert.equal(statOf(hangRoot).textContent, "Väntar…");
  const timer = timers[timers.length - 1];
  assert.equal(timer.ms, 8000);
  assert.equal(timer.cleared, false);
  timer.fn();
  assert.equal(timer.cleared, true);
  assert.equal(varm.disabled, false);
  assert.equal(varm.style.opacity, "");
  assert.doesNotMatch(varm.className, /wait/);
  assert.equal(statOf(hangRoot).textContent, "Inget svar. Försök igen.");
  resolveHang();
  await Promise.resolve();
  assert.equal(statOf(hangRoot).textContent, "Skickat");
  assert.equal(varm.disabled, false);

  const sankt = button("Sänkt", false, false, "select.energywizard_heat_mode");
  const rejRoot = mount([sankt]);
  ctx.bindSelects(rejRoot, host(() => Promise.reject(new Error("nej"))));
  sankt.click();
  await Promise.resolve();
  assert.equal(sankt.disabled, false);
  assert.equal(sankt.style.opacity, "");
  assert.equal(statOf(rejRoot).textContent, "nej");

  const auto = button("Auto", false, false, "select.energywizard_heat_mode");
  const okRoot = mount([auto]);
  ctx.bindSelects(okRoot, host(() => Promise.resolve()));
  auto.click();
  assert.equal(statOf(okRoot).textContent, "Väntar…");
  await Promise.resolve();
  assert.equal(auto.disabled, false);
  assert.equal(statOf(okRoot).textContent, "Skickat");
  assert.equal(timers.filter((item) => item.ms === 8000 && !item.cleared).length, 0);

  const gone = button("Auto", false, false, "select.energywizard_heat_mode");
  const goneRoot = mount([gone]);
  ctx.bindSelects(goneRoot, host(() => { gone.isConnected = false; }));
  gone.click();
  assert.equal(gone.disabled, false);
  assert.equal(gone.style.opacity, "");
  assert.doesNotMatch(gone.className, /wait/);

  console.log("ha-card-buttons-ok");
})().catch((err) => { console.error(err); process.exit(1); });
