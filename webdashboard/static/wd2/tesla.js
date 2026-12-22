// Tesla-sidan (EnergyWizard Lokal): däcktryck, laddning, karta, klimat, lås och körsträcka ur /api/tesla.
// Varje del ligger direkt i #main med data-del, så att Konfigurera (ordning.js) kan flytta och dölja den. Innehållet
// ritas om varje minut, men själva kartan ligger kvar så att den inte hoppar. Ett värde som saknas ger ingen rad.
(function () {
  const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
  const WHEELS = [["vf", "Vänster fram"], ["hf", "Höger fram"], ["vb", "Vänster bak"], ["hb", "Höger bak"]];
  const $ = (id) => document.getElementById(id);
  const part = (key) => document.querySelector(`#main > [data-del="${key}"]`);
  const num = (v, dec, unit) => `<span data-noi18n>${fmt(v, dec, unit || "")}</span>`;
  const word = (s) => `<span>${s}</span>`;
  const row = (name, value) => value == null || value === "" ? "" : `<div class="ts-rad"><span>${name}</span><b>${value}</b></div>`;
  const head = (title, right) => `<div class="fl-huvud"><h2>${title}</h2>${right || ""}</div>`;
  const big = (list) => { const l = list.filter((x) => x[0] != null); return l.length ? `<div class="fl-tva-tal">${l.map(([v, under]) => `<div><b>${v}</b><span class="fl-under">${under}</span></div>`).join("")}</div>` : ""; };
  const buttons = (list) => list.length ? `<div class="seg ts-knappar">${list.map(([k, v, label, title]) => `<button type="button" data-ts-${k}="${v}"${title ? ` title="${title}"` : ""}>${label}</button>`).join("")}</div>` : "";
  const lang = () => (window.I18N && I18N.lang) || "sv";

  // "20:18" i dag, annars "fredag 20:18", och datum när det är mer än sex dagar bort.
  function when(iso, now) {
    const t = new Date(iso), n = now || new Date(), tz = houseTz();
    if (!iso || isNaN(t)) return "";
    const f = (o) => new Intl.DateTimeFormat(lang(), { timeZone: tz, ...o });
    const day = (d) => new Intl.DateTimeFormat("sv-SE", { timeZone: tz }).format(d);
    const kl = f({ hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(t);
    if (day(t) === day(n)) return kl;
    return `${Math.abs(t - n) < 6 * 864e5 ? f({ weekday: "long" }).format(t) : f({ day: "numeric", month: "short" }).format(t)} ${kl}`;
  }

  // Svaret överst: bara det bilen rapporterar.
  function answer(d) {
    const c = d.charge, name = `<span data-noi18n>${esc(d.name)}</span>`, limit = c.limit == null ? "" : `<span data-noi18n>${fmt(c.limit, 0, " %")}</span>`;
    const end = when(c.done_at);
    const title = c.state === "charging" || c.state === "starting"
      ? `${name} ${end && limit ? `${word("laddar, klar till")} ${limit} <span data-noi18n>${end}</span>` : word("laddar")}`
      : c.state === "complete" ? `${name} ${word("är färdigladdad")}`
      : c.cable ? `${name} ${word("är inkopplad men laddar inte")}`
      : c.cable === false ? `${name} ${word("är inte inkopplad")}` : name;
    const l = d.locks, open = [[l.doors, "En dörr är öppen."], [l.windows, "En ruta är öppen."], [l.boot, "Bakluckan är öppen."], [l.frunk, "Framluckan är öppen."]].filter((x) => x[0] === false).map((x) => word(x[1]));
    const text = [l.locked === true ? word("Bilen är låst.") : l.locked === false ? word("Bilen är olåst.") : "", ...open].filter(Boolean).join(" ");
    return `<div><h1>${title}</h1>${text ? `<p>${text}</p>` : ""}</div>${d.soc == null ? "" : `<div><div class="fl-tal"><span data-noi18n>${fmt(d.soc, 0, "")}</span> <small>%</small></div>${d.range_km == null ? "" : `<div class="fl-under"><span>räcker</span> ${num(d.range_km, 0, " km")}</div>`}</div>`}`;
  }

  function spark(rows, lo, hi) {
    if (!rows || rows.length < 2) return "";
    const W = 120, H = 30, t0 = Date.parse(rows[0].d), span = Date.parse(rows[rows.length - 1].d) - t0 || 1;
    const pt = rows.map((r) => [4 + (Date.parse(r.d) - t0) / span * (W - 8), H - 3 - (r.v - lo) / (hi - lo) * (H - 6)]);
    const e = pt[pt.length - 1];
    return `<svg class="ts-linje" viewBox="0 0 ${W} ${H}" aria-hidden="true"><path d="M${pt.map((p) => p.map((n) => n.toFixed(1)).join(" ")).join("L")}"/><circle cx="${e[0].toFixed(1)}" cy="${e[1].toFixed(1)}" r="3"/></svg>`;
  }
  const BIL = `<svg class="ts-bil" viewBox="0 0 120 240" aria-hidden="true"><g class="hjul"><rect x="9" y="40" width="13" height="36" rx="5"/><rect x="98" y="40" width="13" height="36" rx="5"/><rect x="9" y="166" width="13" height="36" rx="5"/><rect x="98" y="166" width="13" height="36" rx="5"/></g><path class="kaross" d="M60 8C82 8 98 16 101 36L104 90V196C104 220 94 232 60 232S16 220 16 196V90L19 36C22 16 38 8 60 8z"/><path class="glas" d="M60 74C78 74 90 78 94 84L87 108C78 104 42 104 33 108L26 84C30 78 42 74 60 74zM34 188C46 192 74 192 86 188L91 206C80 214 40 214 29 206z"/><path class="tak" d="M33 112C42 108 78 108 87 112V184C74 188 46 188 33 184z"/></svg>`;

  function tyres(d, hist) {
    const t = d.tyres || {}, low = d.tyre_low || [], target = d.tyre_target, h = (hist && hist.tyres) || {};
    const all = WHEELS.flatMap(([k]) => (h[k] || []).map((r) => r.v));
    let lo = Math.min(...all), hi = Math.max(...all);
    if (hi - lo < 0.3) { const mid = (hi + lo) / 2; lo = mid - 0.15; hi = mid + 0.15; }                 // små svängningar ska se små ut
    const wheel = ([k, name]) => `<div class="ts-hjul ${k}${low.includes(k) ? " lag" : ""}"><span class="fl-under">${name}</span><b>${low.includes(k) ? "⚠️ " : ""}${num(t[k], 2)} <small>bar</small></b>${spark(h[k], lo, hi)}</div>`;
    const lines = all.length ? word("Linjen är dygnsmedel de senaste 30 dagarna.") : "";
    const verdict = low.length ? `<b>${word("Lågt däcktryck. Fyll på till det rekommenderade trycket.")}</b>` : "";
    const same = target && target.front === target.rear;
    return head("Däcktryck", t.at ? `<span class="fl-under"><span>Ändrades senast</span> <span data-noi18n>${when(t.at)}</span></span>` : "")
      + `<div class="ts-dack">${wheel(WHEELS[0])}${wheel(WHEELS[1])}${BIL}${wheel(WHEELS[2])}${wheel(WHEELS[3])}</div>
      <div class="note" style="margin-top:12px">${[verdict, lines, word("Trycket sjunker när det är kallt.")].filter(Boolean).join(" ")}</div>
      <div class="ts-rad ts-sist"><span>Rekommenderat tryck</span>${target ? `<b>${same ? num(target.front, 2, " bar") : `<span>fram</span> ${num(target.front, 2, "")} · <span>bak</span> ${num(target.rear, 2, " bar")}`}</b>`
        : d.owner ? `<button type="button" class="icobtn setlink" data-setlink="bil"><span>Fyll i från dörrstolpen</span></button>` : "<b>–</b>"}</div>`;
  }

  function charging(d) {
    const c = d.charge, on = c.state === "charging" || c.state === "starting";
    const amps = [c.a == null ? "" : num(c.a, 0, " A"), on && c.v ? num(c.v, 0, " V") : ""].filter(Boolean).join(", ");
    return head("Laddning", buttons([["ladda", "start", "Ladda nu", "Laddar nu, före planen och elpriset. Gäller tills du trycker Auto eller Stoppa. Säkringsskyddet gäller fortfarande."],
      ["ladda", "stop", "Stoppa", "Stoppar laddningen och låter planen vila tills du trycker Auto."], ["ladda", "auto", "Auto", "Tillbaka till automatiken: laddar efter planen, elpriset, solen och laddschemat."]]))
      + big([[d.soc == null ? null : num(d.soc, 0, " %"), "nu"], [c.limit == null ? null : num(c.limit, 0, " %"), "laddgräns"]])
      + (d.soc == null ? "" : `<div class="ts-niva"><i style="width:${Math.max(0, Math.min(100, d.soc))}%"></i>${c.limit == null ? "" : `<em style="inset-inline-start:${Math.max(0, Math.min(100, c.limit))}%"></em>`}</div>`)
      + `<div class="ts-rader">${on ? row("Effekt", c.kw == null ? "" : num(c.kw, 0, " kW")) + row("Laddström", amps) : ""}${c.cable ? row("Laddat den här gången", c.added_kwh == null ? "" : num(c.added_kwh, 1, " kWh")) : ""}${
        row("Kabel", c.cable == null ? "" : !c.cable ? word("Inte ansluten") : c.cable_locked ? word("Ansluten och låst") : word("Ansluten"))}</div>`;
  }

  const onOff = (v) => v == null ? "" : word(v ? "På" : "Av");
  function climate(d) {
    const c = d.climate;
    return head("Klimat", c.on == null ? "" : buttons([["ladda", "heat_on", "Värm", "Startar kupévärmen i bilen nu."], ["ladda", "heat_off", "Stoppa värme", "Stänger av kupévärmen."]]))
      + big([[c.inside == null ? null : num(c.inside, 1, " °C"), "i kupén"], [c.outside == null ? null : num(c.outside, 1, " °C"), "ute"]])
      + `<div class="ts-rader">${row("Kupévärme", c.on == null ? "" : onOff(c.on) + (c.target == null ? "" : `, <span>mål</span> ${num(c.target, 1, " °C")}`))}${row("Avfrostning", onOff(c.defrost))}${row("Stolvärme fram", onOff(c.seats))}</div>`;
  }

  function locks(d, access) {
    const l = d.locks, shut = (v, yes, no) => v == null ? "" : v ? word(yes) : `⚠️ ${word(no)}`;
    // Knapparna finns när låset är valt i installationen. Allt utom att låsa kräver lösenordet igen (app.js, teslaAccess).
    const b = !access ? [] : [["las", access.locked ? "unlock" : "lock", access.locked ? "Lås upp" : "Lås"],
      ...(access.has_trunk === false ? [] : [["las", "trunk", access.trunk ? "Stäng baklucka" : "Öppna baklucka"]]), ...(access.has_frunk === false ? [] : [["las", "frunk", access.frunk ? "Stäng framlucka" : "Öppna framlucka"]])];
    return head("Lås och luckor", buttons(b))
      + `<div class="ts-rader">${row("Bilen", l.locked == null ? "" : word(l.locked ? "Låst" : "Olåst"))}${row("Dörrar", shut(l.doors, "Alla stängda", "Någon är öppen"))}${row("Rutor", shut(l.windows, "Alla stängda", "Någon är öppen"))}${
        row("Baklucka", shut(l.boot, "Stängd", "Öppen"))}${row("Framlucka", shut(l.frunk, "Stängd", "Öppen"))}${row("Laddlucka", l.port_open == null ? "" : word(l.port_open ? "Öppen" : "Stängd"))}${row("Vaktläge", onOff(l.sentry))}</div>`
      + (b.length ? `<div class="note" style="margin-top:8px">Lås upp och luckor kräver lösenordet igen.</div>` : "");
  }

  function where(p) {
    if (!p) return word("Bilens plats saknas i Home Assistant just nu.");
    if (p.home) return word("Hemma");
    return [p.zone ? `<span data-noi18n>${esc(p.zone)}</span>` : word("Borta"), p.km == null ? "" : `${num(p.km, p.km < 10 ? 1 : 0, " km")} ${word("hemifrån")}`].filter(Boolean).join(", ");
  }
  const osmLink = (p) => `https://www.openstreetmap.org/?mlat=${p.lat}&mlon=${p.lon}#map=16/${p.lat}/${p.lon}`;

  // Leaflet ligger i appen. Bara själva kartbilderna hämtas utifrån, och först när kartan syns på skärmen.
  let leaflet = null, map = null, dot = null, seen = null;
  function loadLeaflet() {
    if (!leaflet) leaflet = new Promise((ok, fail) => {
      const css = document.createElement("link"), js = document.createElement("script");
      css.rel = "stylesheet"; css.href = "static/vendor/leaflet/leaflet.css";
      js.src = "static/vendor/leaflet/leaflet.js"; js.onload = () => ok(window.L); js.onerror = () => { leaflet = null; fail(new Error("leaflet")); };
      document.head.append(css, js);
    });
    return leaflet;
  }
  async function drawMap(p) {
    const el = $("ts-karta");
    if (!el || !p) return;
    let L;
    try { L = await loadLeaflet(); } catch { el.innerHTML = `<div class="placeholder">Kartan kunde inte laddas.</div>`; return; }
    if (!el.isConnected) return;
    const at = [p.lat, p.lon];
    if (map && map.getContainer() === el) {
      if (dot.getLatLng().distanceTo(at) > 20) { dot.setLatLng(at); map.setView(at); }
      return;
    }
    if (map) map.remove();
    map = L.map(el, { scrollWheelZoom: false, dragging: !L.Browser.mobile, attributionControl: false }).setView(at, 14);     // på mobil rullar ett finger sidan, två zoomar
    L.control.attribution({ prefix: false }).addTo(map);
    // Sidan skickar annars ingen Referer, och då nekar OpenStreetMap kartbilderna (deras regler). Bara webbadressens värd skickas.
    L.tileLayer(TILES, { maxZoom: 19, referrerPolicy: "strict-origin-when-cross-origin", attribution: '<a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener" data-noi18n>© OpenStreetMap contributors</a>' }).addTo(map);
    dot = L.marker(at, { interactive: false, keyboard: false, icon: L.divIcon({ className: "ts-prick", iconSize: [22, 22] }) }).addTo(map);
  }
  function watchMap() {
    const el = $("ts-karta");
    if (seen) seen.disconnect();
    if (!el) return;
    seen = new IntersectionObserver((hits) => { if (hits.some((x) => x.isIntersecting)) { seen.disconnect(); el.dataset.syns = "1"; drawMap(last && last.place); } }, { rootMargin: "100px" });
    seen.observe(el);
  }

  // Körda km per dygn. En dag utan mätvärde får ingen stapel, precis som en dag utan körning.
  function kmDays(hist) {
    const by = Object.fromEntries((hist.km || []).map((r) => [r.d, r.v])), end = Date.parse(hist.today + "T12:00:00Z");
    return Array.from({ length: 30 }, (_, i) => { const d = new Date(end - (29 - i) * 864e5).toISOString().slice(0, 10); return { d, v: by[d] == null ? null : by[d] }; });
  }
  function kmStep(max) { return [5, 10, 20, 50, 100, 200, 500].find((s) => max / s <= 4) || 1000; }
  function drawKm() {
    const el = $("ts-km");
    if (!el || !hist || !hist.ok) return;
    const days = kmDays(hist), W = Math.max(280, el.clientWidth), H = 150, x0 = 40, y0 = H - 24, max = Math.max(...days.map((r) => r.v || 0), 10), step = kmStep(max);
    const w = (W - x0) / 30, y = (v) => y0 - v / (max * 1.06) * (y0 - 8), lab = (d) => `${Number(d.slice(8))}/${Number(d.slice(5, 7))}`;
    let s = "";
    for (let v = step; v <= max; v += step) s += `<line class="g" x1="${x0}" x2="${W}" y1="${y(v)}" y2="${y(v)}"/><text x="${x0 - 8}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
    days.forEach((r, i) => {
      const x = x0 + i * w, g = w > 20 ? 3 : 1;
      if (r.v) s += `<rect x="${(x + g).toFixed(1)}" y="${y(r.v).toFixed(1)}" width="${(w - 2 * g).toFixed(1)}" height="${(y0 - y(r.v)).toFixed(1)}" rx="${Math.min(2, (y0 - y(r.v)) / 2).toFixed(1)}"><title>${lab(r.d)}: ${fmt(r.v, 0, " km")}</title></rect>`;
      if (i === 29) s += `<text x="${W}" y="${H - 6}" text-anchor="end">${lab(r.d)}</text>`;
      else if (i % 7 === 0 && i < 28) s += `<text x="${x + w / 2}" y="${H - 6}" text-anchor="middle">${lab(r.d)}</text>`;
    });
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" data-noi18n><line class="b" x1="${x0}" x2="${W}" y1="${y0}" y2="${y0}"/>${s}</svg>`;
  }
  function driving(d) {
    const days = hist && hist.ok ? kmDays(hist) : [], known = days.filter((r) => r.v != null);
    const kmTal = (v) => `<span data-noi18n>${Math.round(v).toLocaleString("sv-SE")} km</span>`;
    return head("Körsträcka, senaste 30 dagarna", known.length ? `<span class="fl-under">km per dag</span>` : "")
      + big([[known.length ? kmTal(known.reduce((a, r) => a + r.v, 0)) : null, "30 dagar"], [days.length && days[29].v != null ? kmTal(days[29].v) : null, "i dag"], [d.odometer_km == null ? null : kmTal(d.odometer_km), "mätarställning"]])
      + (known.length ? `<div id="ts-km"></div>` : `<div class="note">${hist ? "Körsträckan per dag kunde inte läsas från Home Assistant." : "Laddar…"}</div>`);
  }
  function software(d) {
    const s = d.software;
    return `<div class="ts-rad ts-ensam"><span>Programvara</span><b><span data-noi18n>${esc(s.installed)}</span>, ${s.update ? word("uppdatering finns") : word("uppdaterad")}</b></div>`;
  }

  let last = null, hist = null, access = null, timer = 0, run = 0;
  const PARTS = {
    lage: ["fl-svar", () => true, (d) => answer(d)], dack: ["fl-halv", (d) => d.tyres, (d) => tyres(d, hist)], laddning: ["fl-halv", (d) => d.charge.state || d.soc != null, (d) => charging(d)],
    karta: ["", (d) => d.owner, null], klimat: ["fl-halv", (d) => d.climate.on != null || d.climate.inside != null, (d) => climate(d)], las: ["fl-halv", (d) => d.locks.locked != null, (d) => locks(d, access)],
    korning: ["", (d) => d.odometer_km != null, (d) => driving(d)], programvara: ["", (d) => d.software, (d) => software(d)],
  };
  function paint(d) {
    last = d;
    for (const [key, [, , build]] of Object.entries(PARTS)) {
      const el = part(key);
      if (!el || !build) continue;
      const html = build(d);
      if (el._ts !== html) { el.innerHTML = html; el._ts = html; }            // orört innehåll byts inte, så fokus och text ligger kvar
    }
    const line = $("ts-var");
    if (line) line.innerHTML = `<span>${where(d.place)}</span>${d.place ? `<a href="${osmLink(d.place)}" target="_blank" rel="noopener noreferrer"><span>Öppna i OpenStreetMap</span></a>` : ""}`;
    const box = $("ts-karta");
    if (box) { box.hidden = !d.place; if (box.dataset.syns) drawMap(d.place); }
    drawKm();
  }
  const here = (n) => n === run && currentPage === "tesla" && !!part("lage");

  async function refresh() {
    const n = run;
    let d, a;
    try { [d, a] = await Promise.all([api("api/tesla"), api("api/tesla/access-state").catch(() => null)]); } catch { return; }     // nästa försök om en minut
    if (!here(n) || !d.ok) return;
    if (a) access = a.access;
    paint(d);
  }
  async function render() {
    const n = ++run;
    clearInterval(timer);
    hist = null; access = null;
    // Delarna byggs med data-del="lage", data-del="dack", data-del="laddning", data-del="karta", data-del="klimat", data-del="las", data-del="korning" och data-del="programvara".
    const d = await loadPage("api/tesla", (x) => Object.entries(PARTS).filter(([, p]) => p[1](x)).map(([key, [cls]]) => `<section class="card fl ${cls}" data-del="${key}">${
      key === "karta" ? `${head("Var bilen är")}<div id="ts-karta" class="ts-karta"></div><div class="ts-rad ts-sist" id="ts-var"></div>` : ""}</section>`).join(""));
    if (!d || !here(n)) return;
    paint(d);
    watchMap();
    const km = part("korning");
    if (km) new ResizeObserver(() => drawKm()).observe(km);
    api("api/tesla/access-state").then((a) => { if (here(n)) { access = a.access; paint(last); } }).catch(() => {});
    api("api/tesla/history").catch(() => ({ ok: false })).then((h) => { if (here(n)) { hist = h; paint(last); } });
    timer = setInterval(() => { if (!here(n)) clearInterval(timer); else if (!document.hidden) refresh(); }, 60000);
  }

  document.addEventListener("click", (e) => {
    const b = e.target && e.target.closest ? e.target.closest("[data-ts-ladda], [data-ts-las]") : null;
    if (!b || !last) return;
    if (b.dataset.tsLas) { teslaAccess(b.dataset.tsLas); return; }
    postAction(`api/car/${last.id}/action`, { kind: b.dataset.tsLadda }).then(() => setTimeout(refresh, 3000)).catch(() => {});
  });

  // Inställningar → Bil: rekommenderat däcktryck.
  async function mountSettings(box) {
    if (!PAGES.some((p) => p.id === "tesla")) return;
    let d;
    try { d = await api("api/tesla/tyres"); } catch { return; }
    if (!box.isConnected || $("ts-tryck")) return;
    const t = d.target || {}, field = (k, label) => `<label style="white-space:nowrap"><span>${label}</span> <input type="number" id="ts-${k}" min="1.5" max="4.5" step="0.05" value="${t[k] == null ? "" : esc(t[k])}" placeholder="–" style="width:88px"> bar</label>`;
    box.insertAdjacentHTML("beforeend", `<div class="card" id="ts-tryck" style="margin-bottom:16px"><h2>Rekommenderat däcktryck, Tesla</h2>
      <div class="note" style="margin:6px 0 10px">Står på dekalen i förarsidans dörrstolpe. Tesla-sidan varnar när ett däck ligger minst 0,3 bar under. Lämna båda tomma för ingen varning.</div>
      <div style="display:flex;flex-wrap:wrap;align-items:center;gap:10px 16px">${field("front", "Fram")}${field("rear", "Bak")}<button type="button" class="icobtn" id="ts-spara">Spara</button></div></div>`);
    $("ts-spara").onclick = async () => {
      const [front, rear] = ["ts-front", "ts-rear"].map((id) => parseFloat($(id).value));
      const empty = isNaN(front) && isNaN(rear);
      try { await postJSON("api/tesla/tyres", { target: empty ? null : { front: isNaN(front) ? null : front, rear: isNaN(rear) ? null : rear } }); toast("Sparat"); } catch (e) { toast("⚠️ " + userErr(e)); }
    };
  }

  window.EWTesla = { render, refresh, mountSettings, answer, tyres, locks, where, when, kmDays, kmStep };
})();
