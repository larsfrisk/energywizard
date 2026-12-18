/* wd2 – parallellt skal. Laddas EFTER klassiska app.js: alla sidor, inloggning, inställningar m.m. är samma kod
   som i /wd/. Här byts bara menyn (linjeikoner + bottenmeny på mobil), Översikt får ett kortare huvud med KPI och hus,
   och sidan Kurvlabb läggs till. /wd/ påverkas inte alls. */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const E = (s) => (typeof esc === "function" ? esc(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])));
  // Talformat följer valt språk (engelska: punkt som decimaltecken, inte svenskt komma).
  const N = (v, d) => (v == null || isNaN(v) ? "–" : Number(v).toLocaleString(({ en: "en-GB", cs: "cs-CZ" })[(window.I18N && I18N.lang) || "sv"] || "sv-SE", { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 }));

  // ---------- Linjeikoner (ingen emoji i menyn) ----------
  const P = {
    home: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>',
    coins: '<circle cx="12" cy="12" r="9"/><path d="M14.8 9.2c-.6-.8-1.6-1.2-2.8-1.2-1.7 0-3 .8-3 2s1.1 1.7 3 2 3 .8 3 2-1.3 2-3 2c-1.2 0-2.3-.4-2.9-1.3M12 6v2m0 8v2"/>',
    bolt: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
    car: '<path d="M5 17h14M3 17v-4l2-5h14l2 5v4"/><circle cx="7.5" cy="17" r="1.5"/><circle cx="16.5" cy="17" r="1.5"/><path d="M5 13h14"/>',
    heat: '<path d="M12 3c1 4 5 5 5 10a5 5 0 0 1-10 0c0-2 1-3 2-4 .3 1.4 1 2 2 2-1-3-.5-5 1-8z"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"/>',
    spa: '<path d="M3 14c2 0 2-2 4-2s2 2 4 2 2-2 4-2 2 2 4 2 2-2 2-2M3 19c2 0 2-2 4-2s2 2 4 2 2-2 4-2 2 2 4 2M8 8c0-2 2-2 2-4M13 8c0-2 2-2 2-4"/>',
    therm: '<path d="M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0z"/>',
    cloud: '<path d="M7 18a4 4 0 0 1-.5-8A6 6 0 0 1 18 9a4.5 4.5 0 0 1-.5 9z"/>',
    chart: '<path d="M4 20V4M4 20h16"/><path d="M8 16l4-5 3 3 5-7"/>',
    list: '<path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01"/>',
    phone: '<rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/>',
    sliders: '<path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0"/><circle cx="16" cy="6" r="2"/><circle cx="10" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>',
    bell: '<path d="M6 8a6 6 0 0 1 12 0c0 7 3 8 3 8H3s3-1 3-8M10 21a2 2 0 0 0 4 0"/>',
    news: '<path d="M4 5h13v14H6a2 2 0 0 1-2-2zM17 9h3v8a2 2 0 0 1-2 2M8 9h5M8 13h5"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
    build: '<path d="M4 21V4h10v17M14 9h6v12M8 8h2M8 12h2M8 16h2M3 21h18"/>',
    lab: '<path d="M3 17l5-6 4 4 4-8 5 6"/><path d="M3 21h18"/>',
    more: '<circle cx="5" cy="12" r="1.5"/><circle cx="12" cy="12" r="1.5"/><circle cx="19" cy="12" r="1.5"/>',
    grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
    out: '<path d="M10 17l5-5-5-5M15 12H3M14 4h5a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-5"/>',
    back: '<path d="M15 6l-6 6 6 6"/>',
    moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  };
  const ico = (k) => `<svg class="ic" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[k] || P.grid}</svg>`;
  const PAGE_ICON = { oversikt: "home", ekonomi: "coins", elforbrukning: "bolt", elbil: "car", varmepump: "heat", solceller: "sun", spabad: "spa", temperaturer: "therm", prognos: "cloud", historik: "chart", logg: "list", app: "phone", installningar: "sliders", aviseringar: "bell", nyheter: "news", system: "cpu", installationer: "build", kurvlabb: "lab" };

  // ---------- Kurvlabb som extra sida (bara i wd2) ----------
  function allPages() {
    const list = (typeof PAGES !== "undefined" ? PAGES : []).slice();
    if (!list.length || list.some((p) => p.id === "kurvlabb")) return list;
    const at = list.findIndex((p) => ["prognos", "historik", "temperaturer", "ekonomi"].includes(p.id));
    const ref = at >= 0 ? list[at] : list[list.length - 1];
    list.splice(at >= 0 ? at : list.length, 0, { id: "kurvlabb", name: "Kurvlabb", group: ref.group, icon: "" });
    return list;
  }

  // ---------- Meny ----------
  function navItem(p, cur) { return `<button class="navitem${p.id === cur ? " on" : ""}" data-page="${E(p.id)}">${ico(PAGE_ICON[p.id])}<span>${E(p.name)}</span></button>`; }
  window.renderSidebar = function () {
    const pages = allPages();
    const groups = navGroups(pages);
    const head = groups.length > 1;
    const nav = $("sidebar");
    nav.innerHTML = groups.map((g) => (head ? `<div class="navgroup">${E(g.name)}</div>` : "") + g.pages.map((p) => navItem(p, currentPage)).join("")).join("")
      + `<div class="sub"><a class="w2-sub-mobile" href="mobile/">${ico("phone")}<span>Mobilappen</span></a>`
      + `<button type="button" class="w2-sub-mobile w2-sub-btn" id="w2-themebtn">${ico("moon")}<span>Växla tema</span></button>`
      + `<button type="button" class="w2-sub-mobile w2-sub-btn" id="w2-logoutbtn">${ico("out")}<span>Logga ut</span></button>`
      + `<a href="./">${ico("back")}<span>Klassisk vy (wd)</span></a>`
      + `<a href="${typeof SPONSOR_URL !== "undefined" ? SPONSOR_URL : "https://github.com/sponsors/murre87"}" target="_blank" rel="noopener"><span>Sponsra EnergyWizard</span></a></div>`;
    nav.querySelectorAll(".navitem[data-page]").forEach((b) => (b.onclick = () => openPage(b.dataset.page)));
    const wt = $("w2-themebtn"); if (wt) wt.onclick = () => toggleTheme();
    const wl = $("w2-logoutbtn"); if (wl) wl.onclick = () => $("logoutbtn").click();
    renderBnav();
  };

  const BNAV = [
    { id: "oversikt", name: "Hem", icon: "home", ids: ["oversikt", "installationer"] },
    { id: "enheter", name: "Enheter", icon: "grid", ids: ["varmepump", "elbil", "solceller", "spabad", "temperaturer"] },
    { id: "analys", name: "Analys", icon: "chart", ids: ["kurvlabb", "ekonomi", "elforbrukning", "prognos", "historik"] },
    { id: "mer", name: "Mer", icon: "more", ids: [] },
  ];
  function renderBnav() {
    const pages = allPages();
    const has = (id) => pages.some((p) => p.id === id);
    const items = BNAV.filter((b) => b.id === "mer" || b.ids.some(has));
    $("bnav").style.gridTemplateColumns = `repeat(${items.length},1fr)`;
    $("bnav").innerHTML = items.map((b) => `<button data-b="${b.id}" class="${b.ids.includes(currentPage) ? "on" : ""}">${ico(b.icon)}<span>${b.name}</span></button>`).join("");
    $("bnav").querySelectorAll("button").forEach((btn) => (btn.onclick = () => {
      const b = BNAV.find((x) => x.id === btn.dataset.b);
      closeSheet();
      if (b.id === "oversikt") return openPage(has("oversikt") ? "oversikt" : b.ids.find(has));
      if (b.id === "mer") { $("sidebar").classList.toggle("open"); $("sidebarbackdrop").classList.toggle("open"); return; }
      const mine = pages.filter((p) => b.ids.includes(p.id));
      const sh = $("sheet");
      sh.innerHTML = `<div class="panel"><h3>${E(b.name)}</h3>${mine.map((p) => navItem(p, currentPage)).join("")}</div>`;
      sh.hidden = false;
      sh.onclick = (ev) => { if (ev.target === sh) closeSheet(); };
      sh.querySelectorAll(".navitem").forEach((n) => (n.onclick = () => { closeSheet(); openPage(n.dataset.page); }));
    }));
  }
  function closeSheet() { const s = $("sheet"); if (s) { s.hidden = true; s.innerHTML = ""; } }

  // ---------- Sidrouter: lägg till Kurvlabb, resten är klassiskt ----------
  const classicOpen = window.openPage;
  window.openPage = function (id, opts) {
    hideOversiktSkeleton();   // navigerar man bort mitt i laddningen ska skelettet inte ligga kvar över nästa sida
    if (id !== "kurvlabb") { classicOpen(id, opts); return; }
    opts = opts || {};
    pendingAnchor = "";
    currentPage = "kurvlabb";
    setPageTitle("Kurvlabb");
    if (!opts.fromHash) writePageHash("kurvlabb");
    renderSidebar();
    closeMobileMenu();
    renderKurvlabb();
  };

  // ---------- Tema ----------
  function applyTheme(t) {
    if (t) document.documentElement.setAttribute("data-theme", t); else document.documentElement.removeAttribute("data-theme");
    const dark = (t || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark")) === "dark";
    $("themebtn").innerHTML = ico(dark ? "sun" : "moon");
  }
  let theme = null; try { theme = localStorage.getItem("ew_wd2_theme"); } catch (e) { /* privat läge */ }
  applyTheme(theme);
  function toggleTheme() {
    const cur = document.documentElement.getAttribute("data-theme") || (matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark");
    theme = cur === "dark" ? "light" : "dark";
    try { localStorage.setItem("ew_wd2_theme", theme); } catch (e) { /* */ }
    applyTheme(theme);
  }
  $("themebtn").onclick = toggleTheme;
  $("logoutbtn").innerHTML = ico("out") + "<span>Logga ut</span>";
  $("logoutbtn").setAttribute("aria-label", "Logga ut");
  const mobA = document.querySelector('.topbar a[href="mobile/"]');
  if (mobA) mobA.setAttribute("aria-label", "Mobilappen");
  // Header A (mobil): titel + temperaturpill + en ⋯-knapp som öppnar Mer-menyn,
  // där mobilapp/tema/logga ut bor med textetiketter (se renderSidebar).
  const moreBtn = document.createElement("button");
  moreBtn.type = "button";
  moreBtn.id = "w2-morebtn";
  moreBtn.className = "icobtn w2-morebtn";
  moreBtn.setAttribute("aria-label", "Fler åtgärder");
  moreBtn.innerHTML = ico("more");
  moreBtn.onclick = () => { $("sidebar").classList.toggle("open"); $("sidebarbackdrop").classList.toggle("open"); };
  const topbar = document.querySelector(".topbar");
  if (topbar) topbar.appendChild(moreBtn);
  const hdrTemps = document.createElement("div");
  hdrTemps.id = "w2-temps";
  hdrTemps.className = "w2-hdr-temps";
  hdrTemps.hidden = true;
  if (topbar) {
    const mobLink = topbar.querySelector('a[href="mobile/"]');
    topbar.insertBefore(hdrTemps, mobLink || $("themebtn") || null);
  }
  function updateHeaderTemps(d) {
    if (!d || !d.ok) return;
    const parts = [];
    if (d.indoor_temp != null) parts.push(`<span>Inne <b>${N(d.indoor_temp, 1)}°</b></span>`);
    if (d.outdoor_temp != null) parts.push(`<span>Ute <b>${N(d.outdoor_temp, 1)}°</b></span>`);
    if (!parts.length) { hdrTemps.hidden = true; return; }
    hdrTemps.innerHTML = parts.join('<span class="sep">·</span>');
    hdrTemps.hidden = false;
  }
  if (typeof api === "function") {
    api("api/overview").then(updateHeaderTemps).catch(() => {});
    setInterval(() => { api("api/overview").then(updateHeaderTemps).catch(() => {}); }, 60000);
  }

  // ---------- Översikt: kort rubrik + KPI + hus, klassiska korten under ----------
  // Klassiska översikten renderar först (stort beslutskort + "Just nu") och byts sedan ut av
  // enhanceOversikt() efter fem API-anrop – på telefon syntes den gamla stora texten i sekunder
  // innan den bra vyn kom (Emil 2026-12-17). Därför: skelett över innehållet tills wd2-huvudet
  // är på plats. visibility (inte display) så diagram som monteras under tiden får rätt storlek.
  // Hänger API:erna visas klassiska vyn efter 6 s i stället för skelett för evigt.
  let w2SkelTimer = null;
  function hideOversiktSkeleton() {
    clearTimeout(w2SkelTimer); w2SkelTimer = null;
    const skel = $("w2-skeleton"); if (skel) skel.remove();
    const main = $("main");
    if (main) { main.classList.remove("w2-loading"); main.removeAttribute("aria-busy"); }
  }
  function showOversiktSkeleton() {
    hideOversiktSkeleton();
    const main = $("main");
    if (!main || !main.parentNode) return;
    const skel = document.createElement("div");
    skel.id = "w2-skeleton";
    skel.setAttribute("aria-hidden", "true");
    skel.innerHTML = `<div class="w2-skel-card w2-skel-status"><i></i><div><b></b><span></span></div></div>`
      + `<div class="w2-kpis">${"<div class=\"w2-skel-card w2-skel-kpi\"><b></b><span></span></div>".repeat(4)}</div>`
      + `<div class="w2-skel-card w2-skel-house"></div>`;
    main.parentNode.insertBefore(skel, main);
    main.classList.add("w2-loading");
    main.setAttribute("aria-busy", "true");
    w2SkelTimer = setTimeout(hideOversiktSkeleton, 6000);
  }
  const classicOversikt = window.renderOversikt;
  window.renderOversikt = async function () {
    showOversiktSkeleton();
    try {
      await classicOversikt();
      try { await enhanceOversikt(); } catch (e) { /* klassiska vyn räcker */ }
    } finally {
      hideOversiktSkeleton();
    }
  };

  const ok = (p) => p.catch(() => null);
  async function enhanceOversikt() {
    const main = $("main");
    const dh = main.querySelector(".dhead");
    if (!dh || currentPage !== "oversikt" || $("w2top")) return;
    await loadHousePref();
    const [d, sav, jour, cons, flow] = await Promise.all([ok(api("api/overview")), ok(api("api/savings")), ok(api("api/control-journal?back=0")), ok(api("api/consumption")), ok(api("api/flow"))]);
    // Dubbelkörning (t.ex. hash + klick samtidigt): första körningen har redan bytt ut kortet,
    // andra ska inte bygga ett andra huvud eller flytta slotar ur dokumentet.
    if (!d || !d.ok || currentPage !== "oversikt" || !dh.isConnected || $("w2top")) return;
    updateHeaderTemps(d);
    const unit = typeof moneyUnit === "function" ? moneyUnit() : "kr";
    const mode = d.mode === "CHEAP" ? ["cheap", "Billig el nu – huset laddar värme och elbil"] : d.mode === "EXPENSIVE" ? ["exp", "Dyr el nu – huset drar ner och använder lagrad värme"] : ["", "Normal drift"];
    const items = Array.isArray(d.decision_items) ? d.decision_items : [];
    const head = `<div class="card w2-status"><span class="w2-dot ${mode[0]}"></span><div style="min-width:0">
      <h1>${E(mode[1])}</h1>
      <div class="sub w2-sub-chips"><span>Spotpris ${N(d.price, 2)} ${unit}/kWh</span>${d.indoor_temp != null ? `<span>Inne ${N(d.indoor_temp, 1)} °C (mål ${N(d.indoor_target, 1)})</span>` : ""}${d.outdoor_temp != null ? `<span>Ute ${N(d.outdoor_temp, 1)} °C</span>` : ""}</div>
      ${d.decision || items.length ? `<details class="w2-why"><summary>Visa motorns motivering</summary><div class="body">${d.decision ? (typeof decisionHeadlineHtml === "function" ? decisionHeadlineHtml(d.decision) : E(d.decision)) : ""}${items.length ? `<ul>${items.map((i) => `<li>${E(typeof i === "string" ? i : i.text || i.title || JSON.stringify(i))}</li>`).join("")}</ul>` : ""}</div></details>` : ""}
    </div></div>`;
    const card = dh.closest(".card");
    const wrap = document.createElement("div");
    wrap.id = "w2top";
    wrap.innerHTML = head + kpiHtml(d, sav, jour, cons, unit) + `<div class="w2-two"><div class="card"><h2>Huset just nu</h2><div id="w2house">${flow && flow.ok ? houseSvg(flow, d) : `<div class="note">Ingen flödesdata just nu.</div>`}</div></div><div class="card"><h2>Följer enheterna planen idag?</h2>${deviceHtml(jour)}</div></div>`;
    if (card) { card.replaceWith(wrap); } else main.prepend(wrap);
    const savSlot = $("savingsslot");
    const kpisEl = wrap.querySelector(".w2-kpis");
    if (savSlot && kpisEl) {
      savSlot.style.marginBottom = "16px";
      kpisEl.insertAdjacentElement("afterend", savSlot);
      const numEl = savSlot.querySelector("#savnum");
      if (numEl && typeof renderOdometer === "function") renderOdometer(numEl, numEl.dataset.val, "savingsslot", true);
      const numEl2 = savSlot.querySelector("#savnum2");
      if (numEl2 && typeof renderOdometer === "function") renderOdometer(numEl2, numEl2.dataset.val, "savingsslot_total", true);
    }
    // Promo/nudge-banners (app, moln, mätare, innegivare) efter hus/följsamhet så de
    // inte begraver status+KPI på första skärmen. Larm/skuggläge/uppdatering stannar överst.
    const twoEl = wrap.querySelector(".w2-two");
    if (twoEl) ["androidpromoslot", "plannerslot", "meterslot", "indoorslot"].forEach((id) => {
      const s = $(id); if (s) twoEl.insertAdjacentElement("afterend", s);
    });
    const slot = $("w2top");
    slot.querySelectorAll("[data-rcpt]").forEach((b) => (b.onclick = () => {
      const r = $("rc-" + b.dataset.rcpt); if (r) r.hidden = !r.hidden;
    }));
    document.querySelectorAll(".card .dhead").forEach((x) => x.closest(".card") && x.closest(".card").remove());
    bindHouse();
    clearInterval(w2HouseTimer);
    w2HouseTimer = setInterval(async () => {
      if (!$("w2house") || currentPage !== "oversikt") { clearInterval(w2HouseTimer); return; }
      const f = await ok(api("api/flow"));
      if (f && f.ok && $("w2house")) { $("w2house").innerHTML = houseSvg(f, d); bindHouse(); }
    }, 15000);
  }

  function kpiHtml(d, sav, jour, cons, unit) {
    const per = sav && sav.ok && sav.periods ? ((sav.periods.today && sav.periods.today.kwh > 0.2 ? ["idag", sav.periods.today] : null) || (sav.periods.week && sav.periods.week.kwh > 0 ? ["7 dagar", sav.periods.week] : null)) : null;
    let k1 = `<div class="v">–</div><div class="s">Samlar förbrukning…</div>`;
    if (per) {
      const you = per[1].paid_kr / per[1].kwh, mkt = (per[1].paid_kr + per[1].saved_kr) / per[1].kwh;
      const diff = mkt - you;
      k1 = `<div class="v ${diff >= 0 ? "good" : "bad"}">${N(you, 2)} <small>${unit}/kWh</small></div><div class="s">Marknadssnitt ${N(mkt, 2)} · ${diff >= 0 ? "du ligger " + N(diff, 2) + " under" : "du ligger " + N(-diff, 2) + " över"} (${per[0]})</div>`;
    }
    const ind = d.indoor_temp, tgt = d.indoor_target;
    const dev = ind != null && tgt != null ? ind - tgt : null;
    const k2 = ind == null ? `<div class="v">–</div>` : `<div class="v ${dev != null && Math.abs(dev) > 1 ? "warn" : "good"}">${N(ind, 1)} <small>°C</small></div><div class="s">Mål ${N(tgt, 1)} °C${dev != null ? ` · ${dev >= 0 ? "+" : "−"}${N(Math.abs(dev), 1)}` : ""}</div>`;
    let k3 = `<div class="v">${d.net_power_w != null ? N(Math.abs(d.net_power_w) / 1000, 1) : "–"} <small>kW ${d.net_power_w != null && d.net_power_w < 0 ? "säljer" : "köper"}</small></div>`;
    if (cons && cons.ok && cons.fuse_size_a) {
      const ph = [cons.phase_a_l1 ?? cons.avg_w_l1, cons.phase_a_l2 ?? cons.avg_w_l2, cons.phase_a_l3 ?? cons.avg_w_l3].filter((x) => x != null); // ampere, inte watt
      const mx = ph.length ? Math.max(...ph) : null;
      if (mx != null) k3 += `<div class="s">Högsta fas ${N(mx, 0)} A av ${N(cons.fuse_size_a, 0)} A</div><div class="w2-bar"><i style="width:${Math.min(100, mx / cons.fuse_size_a * 100)}%;${mx / cons.fuse_size_a > 0.85 ? "background:var(--warn)" : ""}"></i></div>`;
    }
    const devs = (jour && jour.devices) || [];
    const withPct = devs.filter((x) => x.pct != null);
    const avg = withPct.length ? Math.round(withPct.reduce((a, x) => a + x.pct, 0) / withPct.length) : null;
    const bad = devs.filter((x) => x.pct != null && x.pct < 95).length;
    const k4 = avg == null ? `<div class="v">–</div><div class="s">Samlar dagens journal…</div>` : `<div class="v ${bad ? "warn" : "good"}">${avg} <small>%</small></div><div class="s">${bad ? bad + " enhet" + (bad > 1 ? "er" : "") + " avviker" : "Alla enheter följer planen"}</div>`;
    const t = (l, b) => `<div class="w2-kpi"><div class="l">${l}</div>${b}</div>`;
    return `<div class="w2-kpis">${t("Ditt snittpris", k1)}${t("Komfort inne", k2)}${t("Effekt nu", k3)}${t("Följsamhet idag", k4)}</div>`;
  }

  function deviceHtml(jour) {
    const devs = (jour && jour.devices) || [];
    if (!devs.length) return `<div class="note">Dagens journal fylls på när motorn har styrt något.</div>`;
    return `<div class="w2-dev">${devs.map((x, i) => {
      const cls = x.pct == null ? "na" : x.pct >= 95 ? "ok" : x.pct >= 80 ? "warn" : "bad";
      const label = x.pct == null ? "Ingen styrning" : x.pct >= 95 ? "Följer" : "Avviker";
      const devi = (x.deviations || []).slice(0, 5).map((v) => `<div>${E(String(v.start || "").slice(11, 16))}–${E(String(v.end || "").slice(11, 16))}: ${E(v.note || "Avvikelse")}${v.ordered ? ` (beställt ${E(v.ordered)}, blev ${E(v.actual)})` : ""}</div>`).join("");
      return `<div class="row"><div><div class="nm">${E(x.device)}</div><div class="st">${x.minutes || 0} min styrt${x.deviation_minutes ? ` · ${x.deviation_minutes} min avvikelse · <button class="w2-link" data-rcpt="${i}">Visa</button>` : ""}</div></div>
        <span class="pill ${cls}">${label}${x.pct != null ? " " + x.pct + " %" : ""}</span>
        <div class="rcpt" id="rc-${i}" hidden>${devi || "Inga detaljer sparade."}</div></div>`;
    }).join("")}</div>`;
  }

  // ---------- Husbild #956: fyra varianter, användarens val direkt under bilden ----------
  // A Tvärsnitt (förvald/rekommenderas) · B Flödesschema · C Snett uppifrån · D Planritning.
  // Alla visar samtidigt det huset har: sol, elnät, värmepump, varmvatten, bil(ar), spabad, batteri.
  // Prickarna går åt elens håll; farten följer effekten (kW). Pausknapp + prefers-reduced-motion stoppar dem.
  // Valet sparas per användare i config (api/ui-prefs, ew_settings) med localStorage som reserv.
  let w2HouseTimer = null;
  let houseVariant = "a", housePaused = false, housePrefLoaded = false;
  try { houseVariant = localStorage.getItem("ew_house_variant") || "a"; housePaused = localStorage.getItem("ew_house_paused") === "1"; } catch (e) { /* privat läge */ }
  if (!["a", "b", "c", "d"].includes(houseVariant)) houseVariant = "a";
  const HOUSE_VARIANTS = [["a", "A Tvärsnitt"], ["b", "B Flödesschema"], ["c", "C Snett uppifrån"], ["d", "D Planritning"]];
  function saveHousePref() {
    try { localStorage.setItem("ew_house_variant", houseVariant); localStorage.setItem("ew_house_paused", housePaused ? "1" : "0"); } catch (e) { /* */ }
    if (typeof api === "function") api("api/ui-prefs", { method: "POST", body: JSON.stringify({ house_variant: houseVariant, house_paused: housePaused }) }).catch(() => {});
  }
  async function loadHousePref() {
    if (housePrefLoaded || typeof api !== "function") return;
    housePrefLoaded = true;
    try {
      const p = await api("api/ui-prefs");
      if (p && ["a", "b", "c", "d"].includes(p.house_variant)) houseVariant = p.house_variant;
      if (p && typeof p.house_paused === "boolean") housePaused = p.house_paused;
    } catch (e) { /* localStorage-värdet gäller */ }
  }
  function houseSvg(flow, d) {
    const nodes = (flow && flow.nodes) || [];
    const by = (k) => nodes.find((n) => n.key === k);
    const cars = nodes.filter((n) => String(n.key).startsWith("ev_"));
    const sol = by("sol"), nat = by("nat"), hus = by("hus"), pump = by("varmepump"), hw = by("varmvatten"),
      spa = by("spabad"), bat = by("batteri");
    const fw = (w) => (w == null ? "–" : Math.abs(w) >= 1000 ? N(Math.abs(w) / 1000, 1) + " kW" : Math.round(Math.abs(w)) + " W");
    const short = (t, n) => { t = String(t || ""); return t.length > n ? t.slice(0, n - 1) + "…" : t; };
    const reduced = (() => { try { return matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) { return false; } })();
    const animate = !housePaused && !reduced;
    let uid = 0;
    // Flödeslinje med prickar: riktning rev=true vänder prickarna (t.ex. sälj till nätet), fart efter kW.
    const flowLine = (x1, y1, x2, y2, n, rev, cls) => {
      if (!n) return "";
      const id = "hf" + (++uid), kw = Math.abs(n.w || 0) / 1000;
      const dur = Math.max(0.9, 4.2 - kw * 0.4).toFixed(2), cnt = kw > 3 ? 3 : 2;
      let dots = "";
      if (animate && n.active) for (let j = 0; j < cnt; j++)
        dots += `<circle class="flowdot ${cls || ""}" r="${(3 + Math.min(2, kw / 3)).toFixed(1)}"><animateMotion dur="${dur}s" begin="${(-j * dur / cnt).toFixed(2)}s" repeatCount="indefinite" keyPoints="${rev ? "1;0" : "0;1"}" keyTimes="0;1" calcMode="linear"><mpath href="#${id}"/></animateMotion></circle>`;
      return `<path id="${id}" class="flowline" d="M${x1} ${y1} Q${(x1 + x2) / 2} ${y1} ${x2} ${y2}" ${n.active ? 'stroke="var(--primary)"' : ""}/>${dots}`;
    };
    const pg = (n) => (n && n.page ? ` data-page="${E(n.page)}"` : "");
    const label = (n, x, y, anchor) => n ? `<g class="n"${pg(n)}><title>${E(n.detail || n.label)}</title><text class="th" x="${x}" y="${y}" text-anchor="${anchor || "middle"}">${E(short(n.label, 18))}</text><text class="ts" x="${x}" y="${y + 17}" text-anchor="${anchor || "middle"}">${fw(n.w)}${n.detail ? " · " + E(short(String(n.detail).split(" · ")[0], 16)) : ""}</text></g>` : "";
    const sell = nat && nat.w != null && nat.w < -50;
    // #901: förbrukningen under taket, och nät/sol/batteri var för sig så en urladdning
    // inte ser ut som att samma watt köps från nätet. Delarna är nodernas egna texter.
    const balanceBits = [];
    if (nat && nat.w != null && Math.abs(nat.w) > 50 && nat.detail && nat.detail !== "–") balanceBits.push(nat.detail);
    if (sol && sol.w != null && sol.w > 50 && sol.detail && sol.detail !== "–") balanceBits.push("Sol " + sol.detail);
    else if (hus && String(hus.detail || "").indexOf("sol okänd") >= 0) balanceBits.push("sol okänd");
    if (bat && bat.w != null && Math.abs(bat.w) > 30 && bat.detail) balanceBits.push(bat.detail);
    const balance = `<div class="w2-balance"><b>Hemmet ${hus && hus.w != null ? fw(hus.w) : "–"}</b>${balanceBits.length ? `<span>${E(balanceBits.join(" · "))}</span>` : ""}</div>`;
    const W = 640; const stackN = cars.length + (spa ? 1 : 0); const H = houseVariant === 'a' ? 392 + Math.ceil(Math.max(0, stackN - 1) / 3) * 110 : houseVariant === 'c' ? Math.max(360, 190 + Math.max(0, stackN - 1) * 75 + 36) : houseVariant === 'd' ? Math.max(360, 80 + Math.max(0, stackN - 1) * 80 + 42) : 360;
    let s = "";
    if (houseVariant === "b") {
      // B Flödesschema: källor vänster, Hemmet mitten, förbrukare höger.
      const left = [sol, nat, bat].filter(Boolean), right = [pump, hw, spa, ...cars].filter(Boolean);
      const pos = (arr, x) => arr.map((n, i) => ({ n, x, y: arr.length === 1 ? 170 : 60 + i * (220 / Math.max(1, arr.length - 1)) }));
      const L = pos(left, 95), R = pos(right, 545);
      L.forEach(({ n, x, y }) => { s += flowLine(x + 70, y, 285, 170, n, n === nat && sell || n === bat && (n.w || 0) > 30, n === sol ? "sun" : sell && n === nat ? "sell" : ""); });
      R.forEach(({ n, x, y }) => { s += flowLine(355, 170, x - 70, y, n, false, ""); });
      const box = ({ n, x, y }) => `<g class="n"${pg(n)}><rect class="box${n.active ? " on" : ""}" x="${x - 70}" y="${y - 27}" width="140" height="54" rx="14"/><text class="th" x="${x}" y="${y - 2}" text-anchor="middle">${E(short(n.label, 16))}</text><text class="ts" x="${x}" y="${y + 16}" text-anchor="middle">${fw(n.w)}</text></g>`;
      s += L.map(box).join("") + R.map(box).join("");
      s += `<rect class="box on" x="285" y="128" width="70" height="84" rx="14"/><path class="st" d="M300 168L320 150L340 168V196H300Z"/><text class="th" x="320" y="232" text-anchor="middle">Hemmet</text><text class="ts" x="320" y="249" text-anchor="middle">${hus ? fw(hus.w) : "–"}</text>`;
    } else if (houseVariant === "d") {
      // D Planritning: uppifrån, rum med etiketter, garage + altan.
      s += `<rect class="wall" x="150" y="50" width="330" height="230" rx="6"/>`;
      const rooms = [[pump, 150, 50, 165, 115], [hw, 315, 50, 165, 115], [bat, 150, 165, 165, 115]].filter(([n]) => n);
      rooms.forEach(([n, x, y, w, h]) => { s += `<rect class="room${n.active ? " on" : ""}" x="${x}" y="${y}" width="${w}" height="${h}"/>` + label(n, x + w / 2, y + h / 2 - 4); });
      s += `<rect class="room" x="315" y="165" width="165" height="115"/>${d && d.indoor_temp != null ? `<text class="th" x="397" y="218" text-anchor="middle">Inne ${N(d.indoor_temp, 1)} °C</text>` : ""}<text class="ts" x="397" y="237" text-anchor="middle">Hemmet ${hus ? fw(hus.w) : ""}</text>`;
      if (sol) s += `<g class="n"${pg(sol)}><rect class="room${sol.active ? " on" : ""}" x="150" y="14" width="330" height="28"/><text class="th" x="315" y="33" text-anchor="middle">☀ Solpaneler ${fw(sol.w)}</text></g>` + flowLine(315, 42, 315, 90, sol, false, "sun");
      if (nat) s += label(nat, 72, 160) + flowLine(120, 165, 150, 165, nat, sell, sell ? "sell" : "");
      cars.forEach((n, i) => { const y = 80 + i * 80; s += `<rect class="room${n.active ? " on" : ""}" x="500" y="${y - 34}" width="128" height="68" rx="8"/>` + label(n, 564, y - 2) + flowLine(480, y, 500, y, n, false, ""); });
      if (spa) { const y = 80 + cars.length * 80; s += `<rect class="room${spa.active ? " on" : ""}" x="500" y="${y - 34}" width="128" height="68" rx="20"/>` + label(spa, 564, y - 2) + flowLine(480, y, 500, y, spa, false, ""); }
      [pump, hw, bat].filter(Boolean).forEach((n, i) => { s += flowLine(397, 222, [232, 397, 232][i], [107, 107, 222][i], n, n === bat && (n.w || 0) < -30, ""); });
    } else if (houseVariant === "c") {
      // C Snett uppifrån: takyta i perspektiv, gård med bil/spa, nät i hörnet.
      s += `<polygon class="roof" points="190,150 330,80 500,150 360,220"/><polygon class="wall" points="190,150 360,220 360,300 190,230"/><polygon class="wall" points="360,220 500,150 500,230 360,300"/>`;
      if (sol) s += `<g class="n"${pg(sol)}><polygon class="room${sol.active ? " on" : ""}" points="235,140 330,95 445,140 350,185"/><text class="th" x="340" y="138" text-anchor="middle">☀ Sol ${fw(sol.w)}</text></g>` + flowLine(340, 185, 340, 240, sol, false, "sun");
      const inner = [pump, hw, bat].filter(Boolean);
      inner.forEach((n, i) => { const x = 245 + i * 95, y = 262; s += label(n, x, y) + flowLine(340, 240, x, y - 22, n, n === bat && (n.w || 0) < -30, ""); });
      s += `<text class="ts" x="340" y="322" text-anchor="middle">Hemmet ${hus ? fw(hus.w) : ""}${d && d.indoor_temp != null ? " · inne " + N(d.indoor_temp, 1) + " °C" : ""}</text>`;
      if (nat) s += label(nat, 80, 120) + flowLine(130, 128, 220, 190, nat, sell, sell ? "sell" : "");
      cars.forEach((n, i) => { const x = 545, y = 190 + i * 75; s += `<rect class="box${n.active ? " on" : ""}" x="${x - 62}" y="${y - 28}" width="124" height="56" rx="14"/>` + label(n, x, y - 2) + flowLine(470, 250, x - 62, y, n, false, ""); });
      if (spa) { const x = 545, y = 190 + cars.length * 75; s += `<rect class="box${spa.active ? " on" : ""}" x="${x - 62}" y="${y - 28}" width="124" height="56" rx="24"/>` + label(spa, x, y - 2) + flowLine(470, 270, x - 62, y, spa, false, ""); }
    } else {
      // A Tvärsnitt (förvald): huset i genomskärning med elstolpe, solpaneler på det vänsterlutande taket, rutor för det som finns
      // (batteri, värmepump, varmvatten, inne) och bil(ar) med laddstolpe + spabad på gården. Fler än en sak utomhus ställs på rader under.
      const hot = (n) => !!(n && n.active);
      const dur = (w) => `animation-duration:${Math.max(0.3, 2.2 / (1 + Math.abs(w || 0) / 1500)).toFixed(2)}s;${animate ? "" : "animation-play-state:paused;"}`;
      const mI = pump && /inne ([\d.,]+) °C/.exec(pump.detail || "");
      const indoor = mI ? parseFloat(mI[1].replace(",", ".")) : d && d.indoor_temp;
      const inner = [bat, pump, hw].filter(Boolean);
      if (indoor != null && !isNaN(indoor)) inner.push({ key: "inne", label: "Inne", w: null, active: false, page: "", indoor });
      const xmas = (() => { try {   // julafton i svensk tid
        const q = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Stockholm", month: "numeric", day: "numeric" }).formatToParts(new Date()).map((x) => [x.type, x.value]));
        return q.month === "12" && q.day === "24";
      } catch (e) { return false; } })();
      s += `<line class="st" x1="20" y1="330" x2="630" y2="330" stroke-width="1" opacity=".5"/>`;
      // elnät: gitterstolpe + två ledningar (farten följer effekten)
      const wire = hot(nat) ? `flow ${sell ? "rev sell" : "buy"}` : "wire";
      const wsty = hot(nat) && nat.w != null ? ` style="${dur(nat.w)}"` : "";
      s += `<g class="n"${pg(nat)}><rect x="30" y="60" width="100" height="270" fill="transparent"/>
        <g class="st"><path d="M52 330L74 96M108 330L86 96M74 96H86M80 96V66M48 100H112M56 130H104"/>
        <path d="M52 330L102.4 270M108 330L57.6 270M57.6 270L96.7 210M102.4 270L63.3 210M63.3 210L91.1 150M96.7 210L68.9 150M68.9 150L86 96M91.1 150L74 96"/>
        <path d="M57.6 270H102.4M63.3 210H96.7M68.9 150H91.1" stroke-width="1"/></g>
        <circle cx="112" cy="100" r="2.5" class="fillm"/><circle cx="104" cy="130" r="2.5" class="fillm"/></g>
        <path class="${wire}"${wsty} d="M112 100Q145 190 200 232"/><path class="${wire}"${wsty} d="M104 130Q145 205 200 246"/>
        <text class="th" x="80" y="352" text-anchor="middle">Elnät</text><text class="ts" x="80" y="371" text-anchor="middle">${nat ? E(short(nat.detail || fw(nat.w), 20)) : "–"}</text>`;
      // tak med solpaneler som lutar åt vänster, och solen
      s += `<path class="st" d="M180 200L340 115L500 200" stroke-width="2.2"/>`;
      if (sol && sol.w != null) {
        const P = (t) => [180 + 160 * t, 200 - 85 * t], o = [-5.8, -11.6], on = hot(sol), f1 = (v) => v.toFixed(1);
        s += `<g class="n"${pg(sol)}>` + [[0.07, 0.35], [0.37, 0.65], [0.67, 0.95]].map(([a, b]) => {
          const p1 = P(a), p2 = P(b), q = [p1, p2, [p2[0] + o[0], p2[1] + o[1]], [p1[0] + o[0], p1[1] + o[1]]];
          const m1 = [(q[0][0] + q[3][0]) / 2, (q[0][1] + q[3][1]) / 2], m2 = [(q[1][0] + q[2][0]) / 2, (q[1][1] + q[2][1]) / 2];
          return `<polygon class="pan${on ? " on" : ""}" points="${q.map((p) => p.map(f1).join(",")).join(" ")}"/><path class="panl" d="M${m1.map(f1).join(" ")}L${m2.map(f1).join(" ")}"/>`;
        }).join("") + `<circle class="sun${on ? " on" : ""}" cx="270" cy="46" r="11"/>
          <path class="sunr${on ? " on" : ""}" d="M270 28V32M270 60V64M252 46H256M284 46H288M257 33L260 36M280 56L283 59M283 33L280 36M260 56L257 59"/>
          <text class="th" x="292" y="51">Sol ${fw(sol.w)}</text></g>`;
      }
      // huset: väggar och rutor
      s += `<rect class="st" x="200" y="200" width="280" height="130" stroke-width="2.2"/><path class="st" d="M340 200V330M200 265H480" stroke-width="1" opacity=".6"/>`;
      inner.forEach((n, i) => {
        const x = 200 + (i % 2) * 140, y = 200 + Math.floor(i / 2) * 65, ix = x + 10, iy = y + 14, tx = x + 54;
        let ic = "", v = "", l3 = "";
        if (n.key === "batteri") {
          const m = /(\d+)\s*%/.exec(n.detail || ""), soc = m ? +m[1] : null;
          ic = `<rect class="st" x="${ix}" y="${iy + 8}" width="32" height="20" rx="3"/><rect class="fillm" x="${ix + 32}" y="${iy + 13}" width="3" height="10" rx="1"/>
            <rect class="${soc != null && soc < 20 ? "fillb" : "filla"}" x="${ix + 3}" y="${iy + 11}" width="${soc == null ? 0 : (26 * Math.min(100, soc) / 100).toFixed(1)}" height="14" rx="1.5"/>`;
          v = soc == null ? "–" : soc + " %";
          l3 = n.w > 30 ? "laddar " + fw(n.w) : n.w < -30 ? "ur " + fw(n.w) : "vilar";
        } else if (n.key === "varmepump") {
          ic = `<rect class="st" x="${ix}" y="${iy + 2}" width="34" height="32" rx="4"/><circle class="st" cx="${ix + 17}" cy="${iy + 18}" r="11" stroke-width="1"/>
            <g class="${n.active && animate ? "w2spin" : ""}" style="transform-origin:${ix + 17}px ${iy + 18}px"><path class="st" d="M${ix + 17} ${iy + 9}V${iy + 27}M${ix + 8} ${iy + 18}H${ix + 26}" stroke-width="1.8"/></g>`;
          v = E(short(String(n.detail || "–").split(" · ")[0], 12));
          l3 = n.w ? fw(n.w) : "";
        } else if (n.key === "varmvatten") {
          ic = `<rect class="st" x="${ix + 5}" y="${iy}" width="22" height="36" rx="8"/><rect class="${n.active ? "fillb" : "fillc"}" x="${ix + 7}" y="${iy + 14}" width="18" height="20" rx="6" opacity=".6"/>`;
          v = E(short(String(n.detail || "–").split(" · ")[0], 12));
          l3 = n.active ? "värms" + (n.w ? " " + fw(n.w) : "") : "vilar";
        } else {
          ic = `<rect class="st" x="${ix + 12}" y="${iy + 1}" width="7" height="25" rx="3.5"/><rect class="fillw" x="${ix + 14}" y="${iy + 12}" width="3" height="14"/><circle class="fillw st" cx="${ix + 15.5}" cy="${iy + 30}" r="6"/>`;
          v = N(n.indoor, 1) + " °C";
          l3 = d && d.indoor_target != null ? "mål " + N(d.indoor_target, 1) : "";
        }
        s += `<g class="n"${pg(n)}><title>${E(n.detail || n.label)}</title><rect x="${x}" y="${y}" width="140" height="65" class="cell${n.active ? " on" : ""}"/>${ic}
          <text class="ts" x="${tx}" y="${y + 20}">${E(n.label)}</text><text class="tv" x="${tx}" y="${y + 41}">${v}</text><text class="ts" x="${tx}" y="${y + 58}">${E(l3)}</text></g>`;
      });
      s += `<text class="th" x="340" y="352" text-anchor="middle">Hemmet</text><text class="ts" x="340" y="371" text-anchor="middle">${hus ? fw(hus.w) : "–"}</text>`;
      // gården: bil(ar) med laddstolpe och spabad. Första sakerna står bredvid huset, resten på rader under.
      [...cars, ...(spa ? [spa] : [])].forEach((n, k) => {
        const row = k === 0 ? 0 : 1 + Math.floor((k - 1) / 3), sx = 490 - (k === 0 ? 0 : (k - 1) % 3) * 160, gy = 330 + row * 110, on = hot(n);
        if (k > 0 && (k - 1) % 3 === 0) s += `<line class="st" x1="20" y1="${gy}" x2="630" y2="${gy}" stroke-width="1" opacity=".5"/>`;
        if (n === spa) {
          const cx = sx + 70;
          s += `<g class="n"${pg(n)}><title>${E(n.detail || n.label)}</title><rect x="${sx}" y="${gy - 70}" width="150" height="70" fill="transparent"/>
            <rect class="tub${on ? " on" : ""}" x="${sx + 10}" y="${gy - 34}" width="120" height="34" rx="10"/><ellipse class="water${on ? " on" : ""}" cx="${cx}" cy="${gy - 34}" rx="56" ry="7"/>
            <circle class="fillm" cx="${sx + 38}" cy="${gy - 16}" r="2.5"/><circle class="fillm" cx="${cx}" cy="${gy - 16}" r="2.5"/><circle class="fillm" cx="${sx + 102}" cy="${gy - 16}" r="2.5"/>
            ${on && animate ? [-24, 0, 24].map((q, j) => `<path class="steam" style="animation-delay:${j * 0.5}s" d="M${cx + q} ${gy - 44}q-5-6 0-12t0-12"/>`).join("") : ""}
            <text class="th" x="${cx}" y="${gy + 22}" text-anchor="middle">${E(short(n.label, 16))}</text><text class="ts" x="${cx}" y="${gy + 41}" text-anchor="middle">${E(short(n.detail || "–", 22))}</text></g>`;
          return;
        }
        const cx = sx + 16, port = `M${sx + 12} ${gy - 26}Q${sx + 10} ${gy - 8} ${sx + 18} ${gy - 18}`;
        s += `<g class="n"${pg(n)}><title>${E(n.detail || n.label)}</title><rect x="${sx}" y="${gy - 70}" width="150" height="70" fill="transparent"/>
          <rect class="st" x="${sx}" y="${gy - 46}" width="12" height="42" rx="3"/><circle class="fillm" cx="${sx + 6}" cy="${gy - 36}" r="2"/>
          <path class="${on ? "flow buy" : "cab"}"${on && n.w != null ? ` style="${dur(n.w)}"` : ""} d="${port}"/>
          <g transform="translate(${cx} ${gy}) scale(.94) translate(-538 -330)">${/tesla|model\s*3/i.test(n.label || "") ? `<path class="car${on ? " on" : ""}" d="M541.5 324.6C541 324 539.1 322.5 538.6 321.3C538 320 538 318.6 538 317.2C538 315.8 538 313.9 538.7 312.8C539.5 311.7 540.4 311.4 542.4 310.6C544.4 309.7 547.8 308.5 550.7 307.6C553.6 306.8 556.8 306 559.8 305.4C562.9 304.8 566.4 304.3 569 303.9C571.6 303.5 574.4 303.2 575.4 303C576.2 302.5 577.9 301.2 580 299.8C582.2 298.4 585.5 296 588.3 294.7C591 293.4 593.6 292.8 596.5 292C599.4 291.3 602.6 290.7 605.7 290.3C608.8 289.8 611.8 289.6 614.9 289.5C617.9 289.3 621 289.3 624 289.5C627.1 289.8 630.2 290.3 633.2 290.9C636.3 291.6 639.3 292.5 642.4 293.4C645.5 294.3 648.5 295.5 651.6 296.5C654.6 297.5 658.5 298.7 660.7 299.3C663 299.9 664.2 300 664.9 300.2L666.4 300C666.7 300.3 667.7 300.7 668.1 301.7C668.4 302.6 668.5 304.1 668.6 305.9C668.8 307.6 669 309.7 669 312.1C669 314.5 668.9 318.6 668.7 320.4C668.5 322.2 667.9 322.4 667.7 322.8L665.1 323.9L655.8 325A11.5 11.5 0 1 0 634.8 325L569.7 325A11.5 11.5 0 1 0 548.7 325L547.4 324.8Q544.2 324.8 541.5 324.6Z"/><path class="win" d="M580.4 301.5L591 294.4Q596.5 292.3 611.8 291.4L609 301.4Z"/><path class="win" d="M614.7 291.6Q625 291.5 637.8 293.6L647.4 297.2L641.5 300L611.6 301.3Z"/><path class="st" d="M575.6 305.5Q576.2 313.9 575.9 322.2M613.4 301.5L609.2 302.2Q610.1 312.1 609.9 321.7M641.9 302.6Q638.7 312.1 628.6 321.5M635.5 293.3L632.3 300.5" stroke-width=".8" opacity=".45"/><path class="st" d="M582.3 318.3Q603.9 317.4 625.9 317.8" stroke-width=".8" opacity=".4"/><path class="st" d="M602 305.7h5.5M631.8 304.3h5.5" stroke-width="1.1"/><path class="car" d="M581.4 301.8Q581.9 299.8 585.1 299.5Q587.4 299.5 587.6 301.1L587.2 302.4L582.3 302.6Z" stroke-width="1"/><path class="lamp" d="M541.5 311.4Q546.1 309.2 549.7 309.4L548.8 310.8Q545.2 310.8 541.5 312.3Z"/><path d="M664.2 302.4L666.5 302.8L666.8 305.9L664.9 305.5Z" fill="#E24B4A"/><circle class="fillm" cx="559.2" cy="320.4" r="9.9"/><circle class="hub" cx="559.2" cy="320.4" r="6.2"/><path class="st" d="M559.2 320.4l5.4 0M559.2 320.4l2.7 4.7M559.2 320.4l-2.7 4.7M559.2 320.4l-5.4 0M559.2 320.4l-2.7 -4.7M559.2 320.4l2.7 -4.7" stroke-width="1"/><circle class="fillm" cx="559.2" cy="320.4" r="1.6"/><circle class="fillm" cx="645.3" cy="320.4" r="9.9"/><circle class="hub" cx="645.3" cy="320.4" r="6.2"/><path class="st" d="M645.3 320.4l5.4 0M645.3 320.4l2.7 4.7M645.3 320.4l-2.7 4.7M645.3 320.4l-5.4 0M645.3 320.4l-2.7 -4.7M645.3 320.4l2.7 -4.7" stroke-width="1"/><circle class="fillm" cx="645.3" cy="320.4" r="1.6"/>` : `<path class="car${on ? " on" : ""}" d="M538 320L538 306Q538 300 546 298L570 294L584 280Q590 274 600 272L628 272Q640 273 648 283L656 296L664 298Q669 301 669 308L669 320L653 320A12 12 0 0 0 629 320L577 320A12 12 0 0 0 553 320Z"/>
          <path class="win" d="M587 294L598 281Q601 278 606 278L626 278Q634 279 640 286L646 294Z"/><path class="st" d="M614 278V294" stroke-width="1"/><rect x="539" y="302" width="7" height="3" rx="1" class="lamp"/>
          <circle class="fillm" cx="565" cy="320" r="10"/><circle class="hub" cx="565" cy="320" r="4.5"/><circle class="fillm" cx="641" cy="320" r="10"/><circle class="hub" cx="641" cy="320" r="4.5"/>`}</g>
          <text class="th" x="${cx + 62}" y="${gy + 22}" text-anchor="middle">${E(short(n.label, 16))}</text><text class="ts" x="${cx + 62}" y="${gy + 41}" text-anchor="middle">${E(short(n.detail || "–", 22))}</text></g>`;
      });
      if (xmas) s += `<g class="w2sleigh"><g transform="translate(${W - 250} 14)">
        <g fill="none" stroke="#BA7517" stroke-width="2" stroke-linecap="round">${[92, 140].map((x, i) => `<g transform="translate(${x} ${8 - i * 8})"><ellipse cx="20" cy="20" rx="14" ry="7" fill="#EF9F27" fill-opacity=".35"/><path d="M30 17L36 8M10 25L2 31M14 26L8 33M30 25L38 30M26 26L33 32"/><ellipse cx="39" cy="7" rx="5" ry="3.5" fill="#EF9F27" fill-opacity=".35"/><path d="M38 4L36 -4M36 0L33 -3M41 4L43 -4M43 0L46 -3" stroke-width="1.5"/></g>`).join("")}</g>
        <circle cx="184" cy="7" r="2.5" fill="#E24B4A"/><circle cx="136" cy="15" r="2.5" fill="#E24B4A"/>
        <path d="M62 32L96 32M96 32L136 28" stroke="var(--mut)" stroke-width="1" fill="none" opacity=".6"/>
        <path d="M4 26L58 26L52 42L12 42Z" fill="#E24B4A" stroke="#A32D2D" stroke-width="1.5" stroke-linejoin="round"/>
        <path d="M0 48H64Q70 48 68 40M14 42V48M48 42V48" fill="none" stroke="var(--mut)" stroke-width="2" stroke-linecap="round"/>
        <rect x="24" y="19" width="18" height="9" rx="2" fill="#E24B4A"/><circle cx="33" cy="14" r="5" fill="#F7C1C1"/><path d="M27 12L33 1L39 12Z" fill="#E24B4A"/><circle cx="33" cy="1" r="2" fill="#fff" stroke="var(--mut)" stroke-width=".5"/><rect x="22" y="22" width="22" height="3" rx="1.5" fill="#fff"/>
      </g></g>`;
    }
    const chips = nodes.filter((n) => n.key !== "hus").map((n) => `<span class="w2-chip${n.active ? " on" : ""}"><b>${E(n.label)}</b> ${E(n.detail || "–")}</span>`).join("");
    const choice = `<div class="w2-housechoice" role="group" aria-label="Välj husbild"><span class="lbl">Husbild:</span>`
      + HOUSE_VARIANTS.map(([v, t]) => `<button type="button" data-house-variant="${v}" class="${houseVariant === v ? "on" : ""}" aria-pressed="${houseVariant === v}" aria-label="${t}" title="${t}"><span class="vlet">${v.toUpperCase()}</span><span class="vname"> ${t.slice(2)}${v === "a" ? " ★" : ""}</span></button>`).join("")
      + `<button type="button" data-house-pause aria-pressed="${housePaused}">${housePaused ? "▶ Starta" : "⏸ Pausa"}</button></div>`;
    return `<div class="w2-housewrap"><svg class="w2-house" data-house-variant="${houseVariant}" viewBox="0 0 ${W} ${H}" role="img" aria-label="Husets energiflöde, variant ${houseVariant.toUpperCase()}">${s}</svg>${balance}${choice}<div class="w2-chips">${chips}</div></div>`;
  }

  function bindHouse() {
    const root = $("w2house");
    if (!root) return;
    root.querySelectorAll(".n[data-page]").forEach((g) => (g.onclick = () => {
      const p = g.dataset.page;
      if (p && p !== "oversikt" && typeof PAGES !== "undefined" && PAGES.some((x) => x.id === p)) openPage(p);
    }));
    const rerender = async () => {
      const f = await ok(api("api/flow"));
      const ov = await ok(api("api/overview"));
      if (f && f.ok && $("w2house")) { $("w2house").innerHTML = houseSvg(f, ov || {}); bindHouse(); }
    };
    root.querySelectorAll("[data-house-variant]").forEach((b) => (b.onclick = () => { houseVariant = b.dataset.houseVariant; saveHousePref(); rerender(); }));
    root.querySelectorAll("[data-house-pause]").forEach((b) => (b.onclick = () => { housePaused = !housePaused; saveHousePref(); rerender(); }));
  }

  // ---------- Kurvlabb ----------
  let klDay = 0;
  const KL = { price: ["Elpris", "#D97706"], indoor: ["Rumstemp", "#1E7A4C"], target: ["Börvärde", "#0F4C81"], outdoor: ["Utetemp", "#1D6FB8"] };
  let klOn = { price: true, indoor: true, target: true, outdoor: true };
  let klChart = null;

  async function renderKurvlabb() {
    const main = $("main");
    main.innerHTML = `<div class="placeholder">Laddar…</div>`;
    let c, cons, cap, jour;
    try {
      [c, cons, cap, jour] = await Promise.all([api("api/curves?day=" + klDay), ok(api("api/consumption")), ok(api("api/capacity-tariff")), ok(api("api/control-journal?back=0"))]);
    } catch (e) { main.innerHTML = `<div class="placeholder">${E(e.message)}</div>`; return; }
    if (currentPage !== "kurvlabb") return;
    const hrs = c.hours || [];
    const dayName = klDay === 0 ? "Idag" : klDay === -1 ? "Igår" : klDay === 1 ? "Imorgon" : c.date;
    main.innerHTML = `
      <div class="kl-head"><div><div style="font-size:1.25rem;font-weight:750">Kurvlabb</div><div class="note">Elpris, inomhustemperatur och styrningens börvärde i samma bild – så syns varför huset gör som det gör.</div></div>
        <div class="kl-days">${[["‹", Math.max(-7, klDay - 1)], ["Igår", -1], ["Idag", 0], ["Imorgon", 1], ["›", Math.min(1, klDay + 1)]].map(([l, v]) => `<button data-d="${v}" class="${l.length > 1 && v === klDay ? "on" : ""}">${l}</button>`).join("")}</div></div>
      <div class="card"><div style="display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px">${Object.entries(KL).map(([k, [n, col]]) => `<button class="kl-tog ${klOn[k] ? "on" : ""}" data-k="${k}"><i style="background:${col}"></i>${n}</button>`).join("")}</div>
        <div class="note" style="margin-bottom:4px">${E(dayName)} · ${E(c.date)}</div>
        ${hrs.length ? `<div id="klchart" class="kl-chart"></div>` : `<div class="placeholder">Ingen data för den dagen.</div>`}</div>
      <div class="kl-grid" id="klgrid"></div>`;
    main.querySelectorAll(".kl-days button").forEach((b) => (b.onclick = () => { klDay = Number(b.dataset.d); renderKurvlabb(); }));
    main.querySelectorAll(".kl-tog").forEach((b) => (b.onclick = () => { klOn[b.dataset.k] = !klOn[b.dataset.k]; renderKurvlabb(); }));
    if (hrs.length && window.echarts) drawCurves(hrs);
    $("klgrid").innerHTML = insightCard(hrs) + loadCard(cons) + strategyCard(cons, cap) + deviceTable(jour);
  }

  function drawCurves(hrs) {
    const el = $("klchart");
    const cs = getComputedStyle(document.documentElement);
    const mut = cs.getPropertyValue("--mut").trim() || "#8e9bb5", line = "rgba(148,163,184,.16)";
    const xs = hrs.map((h) => h.t.slice(11, 13) + ":00");
    const ser = [];
    if (klOn.price) ser.push({ name: "Elpris", type: "line", step: "end", yAxisIndex: 1, data: hrs.map((h) => h.price), symbol: "none", lineStyle: { color: KL.price[1], width: 2 }, areaStyle: { color: "rgba(251,191,36,.10)" } });
    if (klOn.indoor) ser.push({ name: "Rumstemp", type: "line", smooth: true, data: hrs.map((h) => h.indoor), symbol: "none", lineStyle: { color: KL.indoor[1], width: 2.5 } });
    if (klOn.target) ser.push({ name: "Börvärde", type: "line", step: "end", data: hrs.map((h) => h.target), symbol: "none", lineStyle: { color: KL.target[1], width: 2, type: "dashed" } });
    if (klOn.outdoor) {
      ser.push({ name: "Utetemp", type: "line", smooth: true, data: hrs.map((h) => h.outdoor), symbol: "none", lineStyle: { color: KL.outdoor[1], width: 2 } });
      if (hrs.some((h) => h.outdoor_forecast != null && h.outdoor == null)) ser.push({ name: "Utetemp (prognos)", type: "line", smooth: true, data: hrs.map((h) => (h.outdoor == null ? h.outdoor_forecast : null)), symbol: "none", lineStyle: { color: KL.outdoor[1], width: 2, type: "dotted" } });
    }
    if (klChart) klChart.dispose();
    klChart = echarts.init(el, null, { renderer: "svg" });
    klChart.setOption({
      grid: { left: 40, right: 48, top: 14, bottom: 28 }, tooltip: { trigger: "axis" },
      xAxis: { type: "category", data: xs, axisLabel: { color: mut, interval: 2 }, axisLine: { lineStyle: { color: line } } },
      yAxis: [{ type: "value", name: "°C", scale: true, nameTextStyle: { color: mut }, axisLabel: { color: mut }, splitLine: { lineStyle: { color: line } } },
              { type: "value", name: "kr/kWh", nameTextStyle: { color: mut }, axisLabel: { color: mut }, splitLine: { show: false } }],
      series: ser,
    });
    new ResizeObserver(() => klChart && klChart.resize()).observe(el);
  }

  function insightCard(hrs) {
    const out = [];
    const pr = hrs.filter((h) => h.price != null);
    if (pr.length) {
      const cheap = pr.reduce((a, b) => (b.price < a.price ? b : a)), dear = pr.reduce((a, b) => (b.price > a.price ? b : a));
      out.push(`<div class="kl-ins">Billigaste timmen ${E(cheap.t.slice(11, 16))} (${N(cheap.price, 2)} kr/kWh), dyraste ${E(dear.t.slice(11, 16))} (${N(dear.price, 2)} kr/kWh).</div>`);
    }
    const ep = hrs.filter((h) => h.elpatron_pct != null && h.elpatron_pct > 0).length;
    const hasPump = hrs.some((h) => h.compressor != null);
    if (hasPump) out.push(`<div class="kl-ins ${ep ? "warn" : "good"}">${ep ? "Elpatron/tillsatsvärme var på under " + ep + " timmar." : "Ingen tillsatsvärme (elpatron) användes."}</div>`);
    const ind = hrs.filter((h) => h.indoor != null), tg = hrs.filter((h) => h.indoor != null && h.target != null);
    if (tg.length) {
      const dev = Math.max(...tg.map((h) => Math.abs(h.indoor - h.target)));
      out.push(`<div class="kl-ins ${dev > 1.5 ? "warn" : "good"}">Störst avvikelse från börvärdet: ${N(dev, 1)} °C.${dev <= 1.5 ? " Komforten hölls." : ""}</div>`);
    } else if (ind.length) out.push(`<div class="kl-ins">Rumstemp ${N(Math.min(...ind.map((h) => h.indoor)), 1)}–${N(Math.max(...ind.map((h) => h.indoor)), 1)} °C.</div>`);
    const run = hrs.filter((h) => h.compressor != null);
    if (run.length) out.push(`<div class="kl-ins">Kompressorn gick ungefär ${N(run.reduce((a, h) => a + h.compressor, 0), 0)} av ${run.length} timmar.</div>`);
    return `<div class="card"><h2>Insikter</h2>${out.join("") || '<div class="note">Inget att visa för dagen än.</div>'}</div>`;
  }

  function loadCard(cons) {
    const b = cons && cons.ok && cons.breakdown;
    if (!b) return `<div class="card"><h2>Vad drar effekt just nu?</h2><div class="note">Ingen uppdelning tillgänglig.</div></div>`;
    const rows = [["Värmepump", b.pump_w], ["Elbil", b.ev_w], ["Spabad", b.spa_w], ["Övrigt i huset", b.unexplained_w]].filter((r) => r[1] != null);
    const tot = Math.max(1, b.total_w || rows.reduce((a, r) => a + Math.max(0, r[1]), 0));
    return `<div class="card"><h2>Vad drar effekt just nu?</h2>${rows.map((r) => `<div class="kl-row"><span>${r[0]}</span><b>${N(Math.max(0, r[1]) / 1000, 1)} kW <span class="note">(${N(Math.max(0, r[1]) / tot * 100, 0)} %)</span></b></div>`).join("")}<div class="kl-row"><span>Totalt</span><b>${N(tot / 1000, 1)} kW</b></div></div>`;
  }

  function strategyCard(cons, cap) {
    const fuse = cons && cons.ok ? cons.fuse_size_a : null;
    const ph = cons && cons.ok ? [["L1", cons.phase_a_l1 ?? cons.avg_w_l1], ["L2", cons.phase_a_l2 ?? cons.avg_w_l2], ["L3", cons.phase_a_l3 ?? cons.avg_w_l3]] : []; // ampere, inte watt
    const phases = fuse ? ph.filter((p) => p[1] != null).map((p) => `<div class="kl-phase"><div class="t"><span>${p[0]}</span><span>${N(p[1], 0)} A / ${N(fuse, 0)} A</span></div><div class="w2-bar"><i style="width:${Math.min(100, p[1] / fuse * 100)}%;${p[1] / fuse > 0.85 ? "background:var(--warn)" : ""}"></i></div></div>`).join("") : "";
    const guard = cons && cons.ok ? `<div class="kl-row"><span>Effektvakt</span><b>${cons.peak_shaving_active ? "Stryper just nu" : "Inte aktiv"}</b></div>` : "";
    let tariff = "";
    if (cap && cap.ok) {
      const top = (cap.status && cap.status.top_days) || [];
      tariff = `<div class="kl-row"><span>Effektavgift</span><b>${cap.enabled ? "På" : "Av"}</b></div>` +
        (cap.target_kw != null ? `<div class="kl-row"><span>Mål för effekttopp</span><b>${N(cap.target_kw, 1)} kW</b></div>` : "") +
        (top.length ? `<div class="kl-row"><span>Månadens högsta timmar</span><b>${top.map((t) => N(t[1], 1)).join(" · ")} kW</b></div>` : "");
    }
    return `<div class="card"><h2>Strategi och effekttak</h2>${guard}${tariff}${phases}<div class="note" style="margin-top:10px">Ordning vid effektbrist: spabad, elbilar och batteri stryps först; värmepumpen skyddas. Inställningar finns under Inställningar.</div></div>`;
  }

  function deviceTable(jour) {
    const devs = (jour && jour.devices) || [];
    return `<div class="card"><h2>Enheter idag</h2>${devs.length ? devs.map((x) => {
      const cls = x.pct == null ? "na" : x.pct >= 95 ? "ok" : x.pct >= 80 ? "warn" : "bad";
      return `<div class="kl-row"><span>${E(x.device)}</span><span class="pill ${cls}">${x.pct == null ? "Ingen styrning" : (x.pct >= 95 ? "Följer " : "Avviker ") + x.pct + " %"}</span></div>`;
    }).join("") : '<div class="note">Ingen styrning loggad ännu idag.</div>'}</div>`;
  }

  // klick utanför stänger sheet; hashchange fungerar via classic handler -> openPage
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheet(); });
})();
