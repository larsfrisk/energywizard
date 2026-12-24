// Översikten "Svaret först" (EnergyWizard Lokal): läget, huset med Härnäst, en enda plan (tidslinje eller klocka) och
// fyra siffror. Egen fil, så att originalets wd2.js kan ändras utan krockar: wd2.js anropar bara EWOversikt.html() och
// bind(). Allt kommer ur samma API:er som förut (overview, plan, planclock, savings, lokal-mpc); inget räknas om här.
(function () {
  const $ = (id) => document.getElementById(id);
  const T = (s) => (window.I18N ? I18N.tr(s) : s);
  const VY = "ew_planvy";
  let vy = "tid";
  try { if (localStorage.getItem(VY) === "klocka") vy = "klocka"; } catch (e) { /* privat läge */ }

  // ---------- Läget nu ----------
  function statusHtml({ d, plan, unit, E, N, decisionHtml }) {
    const [dot, price] = d.mode === "CHEAP" ? ["cheap", "Billig el nu."] : d.mode === "EXPENSIVE" ? ["exp", "Dyr el nu."] : ["", "Normalt elpris nu."];
    const now = ((plan && plan.ok && plan.items) || []).find((i) => i.active && i.kind === "battery" && ["charge", "discharge", "export"].includes(i.action));
    const end = now ? String(now.end).slice(11, 16) : "";
    const bat = now ? `${now.action === "charge" ? "Batteriet laddar till" : "Batteriet laddar ur till"} ${end}.` : "";
    // Batteriet står redan i rubriken, så den meningen upprepas inte på raden under.
    const why = String(d.decision || "").split(/(?<=[.!?])\s+/).filter((s) => s && !(bat && /^Batteriet laddar/.test(s)));
    const items = Array.isArray(d.decision_items) ? d.decision_items : [];
    const total = d.total_purchase_price != null, kr = total ? d.total_purchase_price : d.price;
    return `<div class="card w2-status"><span class="w2-dot ${dot}"></span><div class="w2-lage">
        <h1><span>${price}</span>${bat ? ` <span>${bat}</span>` : ""}</h1>
        ${why.length ? `<p>${why.map((s) => `<span>${E(s)}</span>`).join(" ")}</p>` : ""}
        ${d.decision || items.length ? `<details class="w2-why"><summary>Varför?</summary><div class="body">${d.decision ? decisionHtml(d.decision) : ""}${items.length
          ? `<ul>${items.map((i) => `<li>${E(typeof i === "string" ? i : i.text || i.title || "")}</li>`).join("")}</ul>` : ""}</div></details>` : ""}
      </div>${kr == null ? "" : `<div class="w2-pris"><b data-noi18n>${N(kr, 2)}</b> <span data-noi18n>${E(unit)}/kWh</span>
        <small>${total ? "inklusive avgifter" : "spotpris"}</small></div>`}</div>`;
  }

  // ---------- Härnäst ----------
  const KIND = { battery: ["battery", "bat"], heat: ["heat", "varme"], ev: ["car", "bil"], hot_water: ["drop", "vatten"] };
  function nextHtml({ plan, E, ico }) {
    const items = (plan && plan.ok && plan.items) || [], SHOW = 5;
    const row = (i, k) => {
      const [icon, cls] = KIND[i.kind] || ["list", ""];
      const title = String(i.title || "").replace(/^[^\p{L}\p{N}]+/u, "");           // linjeikon i stället för emoji
      const detail = String(i.detail || "").split(" · ").slice(0, 2);
      return `<li${k >= SHOW ? " hidden" : ""}><time>${i.active ? "<b>Nu</b> " : ""}<span>${E(i.when || "")}</span></time><span class="w2-ent ${cls}">${ico(icon)}</span>
        <div><b>${E(title)}</b>${detail[0] ? `<small>${detail.map((p) => `<span>${E(p)}</span>`).join(" · ")}</small>` : ""}</div></li>`;
    };
    return `<div class="card w2-next"><h2>Härnäst</h2>${items.length ? `<ol>${items.map(row).join("")}</ol>` : `<div class="note">Ingen plan att visa just nu.</div>`}
      ${items.length > SHOW ? `<button type="button" class="w2-link" data-visa-alla><span>Visa alla</span> <span data-noi18n>(${items.length})</span></button>` : ""}</div>`;
  }

  // ---------- Planen ----------
  function planHtml({ pc, plan, jour, strip, deviceHtml, E }) {
    const has = pc && pc.ok && pc.slots && pc.slots.length;
    const devs = ((jour && jour.devices) || []).filter((x) => x.pct != null), bad = devs.filter((x) => x.pct < 95).length;
    const tab = (k, t) => `<button type="button" data-planvy="${k}" aria-pressed="${vy === k}">${t}</button>`;
    return `<div class="card w2-plan"><div class="w2-cardhead"><h2>Planen framåt</h2>${has ? `<div class="w2-vy">${tab("tid", "Tidslinje")}${tab("klocka", "Klocka")}</div>` : ""}</div>
      ${strip || ""}
      ${has ? `<div id="w2tid"><div class="w2-avlas" aria-live="off"></div><div class="w2-tidsvg" data-noi18n></div></div><div id="w2clock"></div>` : `<div class="note">Ingen plan att visa just nu.</div>`}
      ${has && plan && plan.note ? `<div class="note w2-plannot">${plan.note.split(/(?<=\.)\s+/).map((s) => `<span>${E(s)}</span>`).join(" ")}</div>` : ""}
      <details class="w2-foljer"><summary><span>Följer enheterna planen idag?</span>${devs.length ? ` <span class="pill ${bad ? "warn" : "ok"}">${bad ? `${bad} enhet${bad > 1 ? "er" : ""} avviker` : "Alla enheter följer planen"}</span>` : ""}</summary>
        ${deviceHtml(jour)}</details></div>`;
  }

  // Sammanhängande kvartar med samma värde: [värde, från, till)
  function runs(slots, f) {
    const out = [];
    slots.forEach((s, i) => { const v = f(s), last = out[out.length - 1]; if (last && last[0] === v) last[2] = i + 1; else out.push([v, i, i + 1]); });
    return out.filter((r) => r[0]);
  }
  // Jämna steg på prisaxeln, högst fyra linjer: 0,05 0,1 0,2 0,5 1 2 5 ...
  function step(range) {
    const raw = range / 4, p = Math.pow(10, Math.floor(Math.log10(raw)));
    return [1, 2, 5, 10].map((k) => k * p).find((s) => s >= raw);
  }

  // "Laddar" betyder "läser in" i katalogen för de andra språken, så där används "Laddning pågår" (samma som planklockan).
  const BAT = () => ({ charge: !window.I18N || I18N.lang === "sv" ? "Laddar" : T("Laddning pågår"), discharge: T("Laddar ur"), export: T("Laddar ur"), hold: T("Sparas") });
  function lanes(pc) {
    const S = pc.slots, out = [], kwh = (r, f) => S.slice(r[1], r[2]).reduce((a, s) => a + (f(s) || 0) / 4, 0);
    const add = (name, cls, segs) => out.push({ name, cls, segs });
    if (pc.has_battery) add(T("Batteri"), "bat", runs(S, (s) => (["charge", "discharge", "export", "hold"].includes(s.bat) ? s.bat : "")).map((r) => {
      const soc = r[2] < S.length ? S[r[2]].soc : S[r[2] - 1].soc;
      return [r[1], r[2], [BAT()[r[0]], soc != null && r[0] !== "hold" ? `→ ${Math.round(soc)} %` : ""], r[0] === "charge"];
    }));
    (pc.cars || []).forEach((c) => {
      const kw = (s) => (s.ev || {})[c.id];
      add(c.name, "bil", runs(S, (s) => kw(s) > 0.05).map((r) => [r[1], r[2], ["", `${num(kwh(r, kw), 0)} kWh`], true]));
    });
    const HEAT = { CHEAP: "Värmer på", EXPENSIVE: "Värmen sänkt", AWAY: "Borta" };
    if (S.some((s) => HEAT[s.heat])) add(T("Värme"), "varme", runs(S, (s) => (HEAT[s.heat] ? s.heat : ""))
      .map((r) => [r[1], r[2], [T(HEAT[r[0]]), r[0] === "AWAY" ? "15 °C" : ""], r[0] === "CHEAP"]));
    [["hw", "Varmvatten", "vatten"], ["spa", "Spabad", "vatten"], ["disk", "Disk", "vatten"]].forEach(([k, name, cls]) => {
      if (S.some((s) => s[k])) add(T(name), cls, runs(S, (s) => !!s[k]).map((r) => [r[1], r[2], ["", ""], true]));
    });
    if (S.some((s) => s.sun_w > 50)) add(T("Sol"), "sol", runs(S, (s) => s.sun_w > 50).map((r) => [r[1], r[2], ["", `${num(kwh(r, (s) => s.sun_w / 1000), 1)} kWh`], false]));
    return out;
  }
  let num = (v, n) => Number(v).toFixed(n);

  function drawTimeline(box, pc, { E, N, unit }) {
    num = N;
    const S = pc.slots, n = S.length, W = Math.floor(box.clientWidth);
    if (!W || !n) return;
    const mob = W < 560, L = mob ? 0 : 104, R = mob ? 34 : 8, PH = mob ? 90 : 116, LH = mob ? 26 : 30, top = 12;
    const w = W - L - R, x = (i) => L + (i * w) / n, f1 = (v) => v.toFixed(1);
    const P = S.map((s) => s.price).filter((v) => v != null), hi = Math.max(0.01, ...P), lo = Math.min(0, ...P);
    const y = (v) => top + ((hi - v) / (hi - lo)) * PH, st = step(hi - lo), dec = st < 0.1 ? 2 : st < 1 ? 1 : 0, bottom = top + PH;
    let o = "";
    for (let k = Math.ceil(lo / st); k * st <= hi; k++) {
      o += `<line class="g" x1="${L}" x2="${L + w}" y1="${f1(y(k * st))}" y2="${f1(y(k * st))}"/><text class="t" x="${mob ? W : L - 10}" y="${f1(y(k * st) + 4)}" text-anchor="end">${N(k * st, dec)}</text>`;
    }
    const bw = w / n, gap = bw > 6 ? 2 : 0.6;
    S.forEach((s, i) => {
      if (s.price == null) return;
      const a = Math.min(y(s.price), y(0)), h = Math.max(1, Math.abs(y(s.price) - y(0)));
      o += `<rect class="p${i ? "" : " nu"}" x="${f1(x(i))}" y="${f1(a)}" width="${f1(bw - gap)}" height="${f1(h)}" rx="${bw > 6 ? 2 : 0}"/>`;
    });
    let at = bottom + 14;
    lanes(pc).forEach((ln) => {
      o += `<text class="n" x="0" y="${mob ? at + 12 : at + LH / 2 + 5}">${E(!mob && ln.name.length > 13 ? ln.name.slice(0, 12) + "…" : ln.name)}</text>`;
      if (mob) at += 18;
      o += `<rect class="bana" x="${L}" y="${at}" width="${f1(w)}" height="${LH}" rx="6"/>`;
      ln.segs.forEach(([a, b, [word, value], solid]) => {
        const sw = Math.max(2, x(b) - x(a) - 2), fits = (t) => t.length * 6.7 + 14 < sw;
        const text = [[word, value].filter(Boolean).join(" "), value, word].find((t) => t && fits(t));
        o += `<g class="seg ${ln.cls}${solid ? " hel" : ""}"><rect x="${f1(x(a) + 1)}" y="${at}" width="${f1(sw)}" height="${LH}" rx="${Math.min(6, sw / 2)}"/>${text
          ? `<text x="${f1(x(a) + 8)}" y="${at + LH / 2 + 4.5}">${E(text)}</text>` : ""}</g>`;
      });
      at += LH + 8;
    });
    S.forEach((s, i) => {
      const h = Number(s.t.slice(11, 13));
      if (s.t.slice(14, 16) === "00" && h % (mob ? 6 : 3) === 0 && x(i) > L + 14 && x(i) < L + w - 14) o += `<text class="t" x="${f1(x(i))}" y="${at + 12}" text-anchor="middle">${s.t.slice(11, 16)}</text>`;
    });
    const H = at + 18;
    box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="slider" tabindex="0" aria-label="${E(T("Elpris och plan för kommande dygn"))}" aria-valuemin="0" aria-valuemax="${n - 1}">${o}<line class="cur" y1="${top}" y2="${at - 6}" hidden/></svg>`;
    const svg = box.firstChild, cur = svg.querySelector(".cur"), out = box.previousElementSibling;
    let idx = 0;
    const show = (i, moving) => {
      idx = Math.max(0, Math.min(n - 1, i));
      const s = S[idx], c = x(idx) + (bw - gap) / 2, part = (name, v) => `<span><span>${E(name)}</span> <b data-noi18n>${E(v)}</b></span>`;
      const kw = (v) => `${N(Math.abs(v), 1)} kW`;
      out.innerHTML = `<span><b${idx ? " data-noi18n" : ""}>${idx ? s.t.slice(11, 16) : "Nu"}</b> <span data-noi18n>${s.price == null ? "–" : N(s.price, 2)} ${E(unit)}/kWh</span></span>`
        + (s.soc != null ? part("Batteri", `${Math.round(s.soc)} %`) : "")
        + (pc.cars || []).filter((q) => (s.ev || {})[q.id] > 0.05).map((q) => `<span data-noi18n>${E(q.name)} <b>${kw(s.ev[q.id])}</b></span>`).join("")
        + (s.sun_w > 50 ? part("Sol", kw(s.sun_w / 1000)) : "");
      cur.toggleAttribute("hidden", !moving);
      cur.setAttribute("x1", f1(c)); cur.setAttribute("x2", f1(c));
      svg.setAttribute("aria-valuenow", idx);
      svg.setAttribute("aria-valuetext", out.textContent);
    };
    show(0, false);
    const point = (e) => { const r = svg.getBoundingClientRect(); show(Math.floor(((e.clientX - r.left) * (W / r.width) - L) / bw), true); };
    svg.onpointermove = point; svg.onpointerdown = point;
    svg.onpointerleave = () => show(0, false);
    svg.onblur = () => show(0, false);
    svg.onkeydown = (e) => {
      const to = { ArrowRight: idx + 1, ArrowUp: idx + 1, ArrowLeft: idx - 1, ArrowDown: idx - 1, PageUp: idx + 4, PageDown: idx - 4, Home: 0, End: n - 1 }[e.key];
      if (to == null) return;
      e.preventDefault(); show(to, true);
    };
  }

  // ---------- Siffror ----------
  function figuresHtml({ d, sav, plan, mpc, unit, E, N, verdict }) {
    const per = (sav && sav.ok && sav.periods) || {}, out = [];
    const fig = (attr, label, value, u, sub, cls) => out.push(`<button type="button" class="w2-kpi" ${attr}><span class="l">${label}</span><span class="v ${cls || ""}">${value}${u ? ` <small data-noi18n>${E(u)}</small>` : ""}</span><span class="s">${sub}</span></button>`);
    const wk = per.week;
    if (wk && wk.kwh > 0 && wk.saved_kr != null) fig('data-sida="ekonomi"', "<span>Sparat</span> · <span>7 dagar</span>", `<span data-noi18n>${N(wk.saved_kr, 0)}</span>`, unit,
      wk.pct == null ? "" : `${N(Math.abs(wk.pct), 0)} % ${wk.pct >= 0 ? "lägre än utan styrning" : "högre än utan styrning"}`, wk.saved_kr < 0 ? "bad" : "");
    const day = per.today && per.today.kwh > 0.2 ? ["idag", per.today] : wk && wk.kwh > 0 ? ["7 dagar", wk] : null;
    if (day) fig('data-sida="ekonomi"', `<span>Ditt snittpris</span> · <span>${day[0]}</span>`, `<span data-noi18n>${N(day[1].paid_kr / day[1].kwh, 2)}</span>`, `${unit}/kWh`,
      `<span>Marknadssnitt</span> <span data-noi18n>${N((day[1].paid_kr + day[1].saved_kr) / day[1].kwh, 2)}</span>`);
    else fig('data-sida="ekonomi"', "Ditt snittpris", "–", "", "Samlar förbrukning…");
    const sun = plan && plan.ok && plan.solar_days;
    if (sun && sun.today_kwh != null) fig('data-sida="solceller"', "<span>Solel</span> · <span>idag</span>", `<span data-noi18n>${N(sun.produced_today_kwh != null ? sun.produced_today_kwh : sun.today_kwh, 1)}</span>`, "kWh",
      sun.tomorrow_kwh == null ? "" : `<span>Imorgon</span> <span data-noi18n>${N(sun.tomorrow_kwh, 1)} kWh</span>`);
    if (mpc && mpc.ok) fig("data-till-mpc", "Lokal MPC", mpc.enabled ? (mpc.battery && mpc.battery.enabled && mpc.battery.why === "mpc" ? "Styr batteriet" : "Provkör") : "Av", "", mpc.total ? E(verdict(mpc.total.saving)) : "");
    return `<div class="w2-kpis">${out.join("")}</div>`;
  }

  // ---------- Hela översikten ----------
  function html(c) {
    return statusHtml(c)
      + `<div class="w2-two"><div class="card"><h2>Huset just nu</h2><div id="w2house">${c.house}</div></div>${nextHtml(c)}</div>`
      + planHtml(c) + figuresHtml(c);
  }

  let ro = null;
  function bind(root, c) {
    const all = root.querySelector("[data-visa-alla]");
    if (all) all.onclick = () => { root.querySelectorAll(".w2-next li[hidden]").forEach((r) => { r.hidden = false; }); all.remove(); };
    root.querySelectorAll("[data-sida]").forEach((b) => (b.onclick = () => { if (PAGES.some((p) => p.id === b.dataset.sida)) openPage(b.dataset.sida); }));
    const mpc = root.querySelector("[data-till-mpc]");
    if (mpc) mpc.onclick = () => { const s = $("lokalmpcslot"); if (s) s.scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); };
    const tid = $("w2tid"), clock = $("w2clock");
    if (ro) { ro.disconnect(); ro = null; }
    if (!tid) return;
    const box = tid.querySelector(".w2-tidsvg");
    let drawn = 0, mounted = false;
    const draw = () => { if (box.clientWidth && box.clientWidth !== drawn) { drawn = box.clientWidth; drawTimeline(box, c.pc, c); } };
    const show = () => {
      tid.hidden = vy !== "tid"; clock.hidden = vy !== "klocka";
      root.querySelectorAll("[data-planvy]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.planvy === vy)));
      if (vy === "tid") draw();
      else if (!mounted && window.EWPlanClock) { mounted = true; EWPlanClock.mount(clock, c.pc, { lang: (window.I18N && I18N.lang) || "sv", unit: c.unit }); }
    };
    root.querySelectorAll("[data-planvy]").forEach((b) => (b.onclick = () => { vy = b.dataset.planvy; try { localStorage.setItem(VY, vy); } catch (e) { /* */ } show(); }));
    show();
    if (window.I18N && I18N.ready) I18N.ready.then(() => { drawn = 0; if (vy === "tid") draw(); });   // språkfilen kan komma efter första ritningen
    ro = new ResizeObserver(draw);
    ro.observe(box);
  }

  window.EWOversikt = { html, bind, runs, step };
})();
