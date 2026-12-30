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
  const buttons = (list, off) => list.length ? `<div class="seg ts-knappar">${list.map(([k, v, label, title]) => `<button type="button" data-ts-${k}="${v}"${title ? ` title="${title}"` : ""}${off ? " disabled" : ""}${off && v === off ? ' class="vantar" aria-busy="true"' : ""}>${label}</button>`).join("")}</div>` : "";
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
  // Vågor i vindrutan när klimatet är på: röda när bilen värmer, blå när den kyler. Bilen säger inte vilket det är, så det
  // avgörs av temperaturerna: varmare ute än målet, eller en kupé som är klart varmare än målet (sol), betyder kyla.
  const air = (c) => !c ? "" : c.defrost ? "varme" : !c.on ? "" : c.target != null
    && ((c.outside != null && c.outside > c.target) || (c.inside != null && c.inside > c.target + 3)) ? "kyla" : "varme";
  const bil = (kind) => `<svg class="ts-bil" viewBox="0 0 120 240" aria-hidden="true"><g class="hjul"><rect x="9" y="40" width="13" height="36" rx="5"/><rect x="98" y="40" width="13" height="36" rx="5"/><rect x="9" y="166" width="13" height="36" rx="5"/><rect x="98" y="166" width="13" height="36" rx="5"/></g><path class="kaross" d="M60 8C82 8 98 16 101 36L104 90V196C104 220 94 232 60 232S16 220 16 196V90L19 36C22 16 38 8 60 8z"/><path class="glas" d="M60 74C78 74 90 78 94 84L87 108C78 104 42 104 33 108L26 84C30 78 42 74 60 74zM34 188C46 192 74 192 86 188L91 206C80 214 40 214 29 206z"/><path class="tak" d="M33 112C42 108 78 108 87 112V184C74 188 46 188 33 184z"/>${kind ? `<g class="ts-luft ${kind}">${[44, 60, 76].map((x) => `<path d="M${x} 102q-5-5.5 0-11t0-11"/>`).join("")}</g>` : ""}</svg>`;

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
      + `<div class="ts-dack">${wheel(WHEELS[0])}${wheel(WHEELS[1])}${bil(air(d.climate))}${wheel(WHEELS[2])}${wheel(WHEELS[3])}</div>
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
  // sending = knappen som väntar på svar. En sovande bil svarar först när den vaknat, ofta efter en halv minut.
  function climate(d, sending) {
    const c = d.climate, heat = sending === "heat_on" || sending === "heat_off";
    return head("Klimat", c.on == null ? "" : buttons([["ladda", "heat_on", "Värm", "Startar kupévärmen i bilen nu."], ["ladda", "heat_off", "Stoppa värme", "Stänger av kupévärmen."]], heat && sending))
      + (heat ? `<div class="note" role="status" style="margin:4px 0 14px">${sending === "heat_on" ? "Startar värmen. Om bilen sover kan det ta upp till en minut." : "Stänger av värmen. Om bilen sover kan det ta upp till en minut."}</div>` : "")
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

  // Körsträcka och laddning i samma yta: km till vänster, kWh till höger och förbrukningen som linje med egen skala.
  // De två skalorna har alltid fyra steg, så att de delar stödlinjer. En dag utan mätvärde får ingen stapel.
  const LADDAT = [["ac", "AC-laddning"], ["dc", "DC-laddning"], ["okand", "Laddning, okänd typ"]];
  const sum = (days, k) => days.reduce((a, r) => a + (r[k] || 0), 0);
  const charged = (r) => LADDAT.reduce((a, [k]) => a + (r[k] || 0), 0);
  const nr = (v) => Math.round(v).toLocaleString(lang() === "en" ? "en-GB" : lang());
  function kmStep(max) { return [5, 10, 20, 50, 100, 200, 500].find((s) => max / s <= 4) || Math.ceil(max / 4000) * 1000; }
  function dayName(d) { return new Intl.DateTimeFormat(lang(), { timeZone: "UTC", day: "numeric", month: "short" }).format(new Date(d + "T12:00:00Z")); }
  function period(days, today) {
    const f = days[0].d, l = days[days.length - 1].d, year = (d) => today && d.slice(0, 4) !== today.slice(0, 4) ? ` ${d.slice(0, 4)}` : "";
    return `${dayName(f)}${f.slice(0, 4) !== l.slice(0, 4) ? year(f) : ""} – ${dayName(l)}${year(l)}`;
  }
  // Ett tal på linjen: högsta och senaste. Resten står i rutan när man pekar på en dag.
  function drawTrip(el, days) {
    const W = Math.max(280, el.clientWidth), H = 290, x0 = 40, x1 = W - 40, y0 = H - 28, h = 220, n = days.length, w = (x1 - x0) / n, b = (w * .8 - 2) / 2;
    const top = (k) => 4 * kmStep(Math.max(...days.map(k), 1)), kmTop = top((r) => r.km || 0), eTop = top(charged), uTop = Math.max(...days.map((r) => r.use || 0), 1) * 1.25;
    const x = (i) => x0 + (i + .5) * w, lab = (d) => `${Number(d.slice(8))}/${Number(d.slice(5, 7))}`;
    const bar = (cls, left, y, tall, round) => { const r = round && b >= 6 ? Math.min(3, tall) : 0; return tall <= 0 ? "" : `<path class="${cls}" d="M${left.toFixed(1)} ${y.toFixed(1)}v${(r - tall).toFixed(1)}q0 ${-r} ${r} ${-r}h${(b - 2 * r).toFixed(1)}q${r} 0 ${r} ${r}v${(tall - r).toFixed(1)}z"/>`; };
    let s = `<text class="e" x="0" y="14">km</text><text class="e" x="${W}" y="14" text-anchor="end">kWh</text>`;
    for (let i = 1; i <= 4; i++) { const y = y0 - i * h / 4; s += `<line class="g" x1="${x0}" x2="${x1}" y1="${y}" y2="${y}"/><text x="${x0 - 8}" y="${y + 4}" text-anchor="end">${kmTop * i / 4}</text><text x="${x1 + 8}" y="${y + 4}">${eTop * i / 4}</text>`; }
    days.forEach((r, i) => {
      s += bar("km", x(i) - b - 1, y0, (r.km || 0) / kmTop * h, true);
      const parts = LADDAT.map(([k]) => [k, (r[k] || 0) / eTop * h]).filter((p) => p[1] > 0);
      let y = y0;
      parts.forEach(([k, tall], j) => { const gap = j && tall > 3 ? 2 : 0; s += bar(k, x(i) + 1, y - gap, tall - gap, j === parts.length - 1); y -= tall; });
      if (i === n - 1) s += `<text x="${x1}" y="${H - 5}" text-anchor="end">${lab(r.d)}</text>`;
      else if (i % 7 === 0 && i < n - 3) s += `<text x="${x(i)}" y="${H - 5}" text-anchor="middle">${lab(r.d)}</text>`;
    });
    s += `<line class="b" x1="${x0}" x2="${x1}" y1="${y0}" y2="${y0}"/>`;
    const u = (v) => y0 - v / uTop * h, known = days.map((r, i) => [r.use, i]).filter((q) => q[0] != null);
    if (known.length) {
      const path = known.map(([v, i], j) => `${j && known[j - 1][1] === i - 1 ? "L" : "M"}${x(i).toFixed(1)} ${u(v).toFixed(1)}`).join("");
      s += `<path class="kant" d="${path}"/><path class="use" d="${path}"/>`;
      const last = known[known.length - 1], high = known.reduce((a, q) => q[0] > a[0] ? q : a);
      for (const q of high === last ? [last] : [high, last]) {
        const under = q === last && high !== last && u(q[0]) + 24 < y0;
        s += `<circle class="punkt" cx="${x(q[1])}" cy="${u(q[0])}" r="4"/>`;
        if (q === high || last[1] - high[1] > 1) s += `<text class="v" x="${x(q[1])}" y="${u(q[0]) + (under ? 22 : -10)}" text-anchor="middle">${fmt(q[0], 0, "")}</text>`;
      }
    }
    s += days.map((r, i) => `<rect class="dag" data-i="${i}" x="${(x0 + i * w).toFixed(1)}" y="${y0 - h}" width="${w.toFixed(1)}" height="${h + 28}"/>`).join("");
    el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" data-noi18n>${s}</svg><div class="ts-ruta" hidden></div>`;
    el._geo = { x0, w, W, n };
  }
  function tipHtml(r) {
    const line = (cls, name, v, dec, unit) => v == null ? "" : `<div><span class="ts-nyckel">${cls ? `<i class="${cls}"></i>` : ""}<span>${name}</span></span>${`<b data-noi18n>${fmt(v, dec, unit)}</b>`}</div>`;
    return `<b data-noi18n>${dayName(r.d)}</b>${line("km", "Körsträcka", r.km, 0, " km")}${LADDAT.slice().reverse().map(([k, name]) => r[k] ? line(k, name, r[k], 1, " kWh") : "").join("")}${
      r.ac != null && !charged(r) ? line("", "Laddat", 0, 0, " kWh") : ""}${line("use", "Snitt 7 dagar", r.use, 0, " kWh/100 km")}${r.km == null && r.ac == null ? `<div><span>Inga mätvärden</span></div>` : ""}`;
  }
  function showDay(el, i) {
    const box = el.querySelector(".ts-ruta"), g = el._geo, r = trip && trip.ok && trip.days[i];
    el.querySelectorAll(".dag.vald").forEach((x) => x.classList.remove("vald"));
    if (!box || !r) { if (box) box.hidden = true; return; }
    el.querySelector(`.dag[data-i="${i}"]`).classList.add("vald");
    box.innerHTML = tipHtml(r);
    box.hidden = false;
    const left = g.x0 + (i + 1) * g.w + 8, wide = box.offsetWidth;                       // höger om dagen, annars vänster (på mobilen ligger rutan under diagrammet)
    box.style.left = `${Math.max(0, Math.min(g.W - wide, left + wide <= g.W ? left : g.x0 + i * g.w - wide - 8))}px`;
  }
  function drawKm() {
    const el = $("ts-km");
    if (!el || !trip || !trip.ok) return;
    const key = `${el.clientWidth}|${lang()}|${JSON.stringify(trip.days)}`;
    if (el._key === key && el.firstChild) return;                                        // en öppen ruta ligger kvar när sidan uppdateras
    el._key = key;
    drawTrip(el, trip.days);
  }
  function driving(d) {
    const odo = d.odometer_km == null ? null : `<span data-noi18n>${nr(d.odometer_km)} km</span>`;
    if (!trip || !trip.ok) return head("Körsträcka och laddning") + big([[odo, "mätarställning"]]) + `<div class="note">${trip ? "Körsträckan per dag kunde inte läsas från Home Assistant." : "Laddar…"}</div>`;
    const days = trip.days, has = (k) => days.some((r) => r[k] != null), kwh = days.reduce((a, r) => a + charged(r), 0), known = sum(days, "ac") + sum(days, "dc");
    const step = (to, label, sign, off) => `<button type="button" data-ts-steg="${to}" aria-label="${label}" title="${label}"${off ? " disabled" : ""}><span aria-hidden="true" data-noi18n>${sign}</span></button>`;
    const nav = `<div class="ts-steg">${step(-1, "Tidigare", "‹", !trip.older)}<span data-noi18n aria-live="polite">${period(days, trip.today)}</span>${step(1, "Senare", "›", days[days.length - 1].d >= trip.today)}</div>`;
    const key = (cls, name) => `<span class="ts-nyckel"><i class="${cls}"></i><span>${name}</span></span>`;
    return head("Körsträcka och laddning", nav)
      + big([[has("km") ? `<span data-noi18n>${nr(sum(days, "km"))} km</span>` : null, "körsträcka"], [has("ac") ? `<span data-noi18n>${nr(kwh)} kWh</span>` : null, "laddat"],
        [known > 0 && !sum(days, "okand") ? `<span data-noi18n>${fmt(sum(days, "dc") / known * 100, 0, " %")}</span>` : null, "med DC"], [days[days.length - 1].d >= trip.today ? odo : null, "mätarställning"]])
      + (has("km") || has("ac") ? `<div class="ts-nycklar">${key("km", "Körsträcka")}${LADDAT.filter(([k]) => k === "okand" ? sum(days, k) > 0 : has(k)).map(([k, name]) => key(k, name)).join("")}${has("use") ? key("use", "Förbrukning, snitt 7 dagar, kWh per 100 km") : ""}</div><div id="ts-km"></div>`
        : `<div class="note">Inga mätvärden för de här dagarna.</div>`);
  }
  // Bläddrar 30 dagar. Den gamla perioden ligger kvar tills den nya har kommit, och bara det senaste trycket gäller.
  let ask = 0;
  async function loadTrips(end) {
    const n = run, my = ++ask;
    const t = await api("api/tesla/trips" + (end ? `?end=${end}` : "")).catch(() => ({ ok: false }));
    if (!here(n) || my !== ask) return;
    if (end && !t.ok) { toast("⚠️ " + "Kunde inte läsa historiken i Home Assistant"); return; }
    trip = t;
    paint(last);
  }
  function step(dir) {
    if (!trip || !trip.ok) return;
    const l = trip.days[trip.days.length - 1].d, end = new Date(Date.parse(l + "T12:00:00Z") + dir * 30 * 864e5).toISOString().slice(0, 10);
    return loadTrips(end >= trip.today ? "" : end);
  }
  function software(d) {
    const s = d.software;
    return `<div class="ts-rad ts-ensam"><span>Programvara</span><b><span data-noi18n>${esc(s.installed)}</span>, ${s.update ? word("uppdatering finns") : word("uppdaterad")}</b></div>`;
  }

  let last = null, hist = null, trip = null, access = null, sending = null, timer = 0, run = 0;
  const PARTS = {
    lage: ["fl-svar", () => true, (d) => answer(d)], dack: ["fl-halv", (d) => d.tyres, (d) => tyres(d, hist)], laddning: ["fl-halv", (d) => d.charge.state || d.soc != null, (d) => charging(d)],
    karta: ["", (d) => d.owner, null], klimat: ["fl-halv", (d) => d.climate.on != null || d.climate.inside != null, (d) => climate(d, sending)], las: ["fl-halv", (d) => d.locks.locked != null, (d) => locks(d, access)],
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
    hist = null; trip = null; access = null;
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
    loadTrips("");
    timer = setInterval(() => { if (!here(n)) clearInterval(timer); else if (!document.hidden) refresh(); }, 60000);
  }

  // Mus: rutan följer pekaren. Finger: ett tryck visar dagen, ett tryck utanför stänger.
  const overDay = (e) => { const el = $("ts-km"), t = e.target && e.target.closest ? e.target.closest("#ts-km .dag") : null; if (el && el._geo) showDay(el, t ? Number(t.dataset.i) : -1); };
  document.addEventListener("pointerover", (e) => { if (e.pointerType === "mouse") overDay(e); });
  document.addEventListener("click", (e) => {
    overDay(e);
    const s = e.target && e.target.closest ? e.target.closest("[data-ts-steg]") : null;
    if (s) { step(Number(s.dataset.tsSteg)); return; }
    const b = e.target && e.target.closest ? e.target.closest("[data-ts-ladda], [data-ts-las]") : null;
    if (!b || !last) return;
    if (b.dataset.tsLas) { teslaAccess(b.dataset.tsLas); return; }
    const kind = b.dataset.tsLadda, heat = kind.startsWith("heat_");
    if (heat) { if (sending) return; sending = kind; paint(last); }
    postAction(`api/car/${last.id}/action`, { kind }).then(() => { if (heat) refresh(); setTimeout(refresh, 3000); }).catch(() => {})
      .finally(() => { if (heat) { sending = null; if (here(run)) paint(last); } });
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

  window.EWTesla = { climate, render, refresh, mountSettings, answer, tyres, locks, where, when, kmStep, period, tipHtml, drawTrip };
})();
