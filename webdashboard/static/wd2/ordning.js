// Konfigurera: ordningen på delarna på varje sida, och vilka som är dolda (EnergyWizard Lokal). Knappen i menyraden öppnar
// en panel där delarna dras, flyttas med minus och plus eller döljs med ögat. Egen fil, så att originalets app.js och wd2.js
// kan ändras utan krockar: wd2.js anropar bara EWOrdning.load(), apply() och sync(), och app.js märker de kort som saknar
// eget id med data-del. Valen sparas per användare och sida i config (api/ui-prefs, ew_settings).
(function () {
  const $ = (id) => document.getElementById(id);
  const E = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  // Sida -> delar: [nyckel, namn, vad som hör till delen (utan lista: elementet med data-del=nyckel), vad som syns även när
  // delen är dold]. Ordningen här är standardordningen. Sidor med en enda del (Om) har inget att ordna och saknas.
  // Delar som inte finns i huset hoppas över, och okända nycklar i sparade ordningar likaså.
  const PARTS = {
    oversikt: [
      ["lage", "Läget nu", ["#w2top .w2-status", "#tariffslot"]],
      ["hus", "Huset just nu", ["#w2top .w2-two"], ["#flowslot"]],                      // flowslot: batteriets tecken, orimlig effekt
      ["plan", "Planen framåt", ["#w2top .w2-plan"]],
      ["nyckeltal", "Nyckeltal", ["#w2top .w2-kpis"], ["#historyslot", "#plannerslot"]],               // sådant ägaren ska göra
      ["mpc", "Lokal MPC", ["#lokalmpcslot"]],
    ],
    ekonomi: [
      ["summa", "Köpt, sålt och netto"],
      ["kostnad", "Kostnad per dag"],
      ["tajmning", "Sparat genom smart tajmning", ["#savingsslot"]],
      ["komfort", "Pris och komfort"],
      ["priser", "Elpris"],
      ["elstod", "Uppskattat elstöd denna månad"],
    ],
    elforbrukning: [
      ["siffror", "Husets elförbrukning just nu"],
      ["uppdelning", "Vad drar strömmen"],
      ["faser", "Faser och effektvakt"],
      ["batteri", "Husbatteriet i planen", ["#batterymodel"]],
      ["aret", "Årets förbrukning", ["#yearuse"]],
    ],
    elbil: [
      ["bilar", "Bilar"],
      ["kostnad", "Laddat och vad det kostade", ["#evcost"]],
      ["laddplan", "Laddplanen"],
      ["laddmatare", "Laddboxens mätare", ["#chargermeter"]],
      ["easee", "Easee", ["#easeehist"]],
      ["las", "Tesla – lås & luckor", ["#tesla-access"]],
    ],
    tesla: [
      ["lage", "Läget nu"],
      ["dack", "Däcktryck"],
      ["laddning", "Laddning"],
      ["karta", "Var bilen är"],
      ["klimat", "Klimat"],
      ["las", "Lås och luckor"],
      ["korning", "Körsträcka och laddning"],
      ["programvara", "Programvara"],
    ],
    varmepump: [
      ["temperatur", "Läget nu"],
      ["styrning", "Styr själv"],
      ["varmvatten", "Varmvattenberedaren som värmebatteri"],
      ["drift", "Driftläge, senaste 24 timmarna", ["#pumpmodes"]],
      ["pump", "Värmepumpen just nu"],
      ["givare", "Rum", ["#temps"]],
    ],
    solceller: [
      ["siffror", "Läget nu"],
      ["batteri", "Husbatteri"],
      ["manaden", "Solelen hittills den här månaden", ["#solarmonth"]],
      ["aterbetalning", "Återbetalning", ["#solarpayback"]],
      ["elpris", "Elpris"],
    ],
    spabad: [
      ["siffror", "Nyckeltal"],
      ["styrning", "Styrning"],
      ["temperatur", "Temperaturer"],
      ["badtider", "Badtider"],
      ["dygnet", "Senaste dygnet"],
      ["tradlos", "Trådlös anslutning"],
    ],
    lampor: [
      ["lage", "Läget nu"],
      ["grupper", "Lampgrupper"],
      ["inlasning", "Läs in grupper från Home Assistant"],
      ["nattregel", "Nattregel"],
      ["knappar", "Knappar i appen"],
    ],
    prognos: [
      ["elpris", "Elpris kommande timmar"],
      ["vader", "Väderprognos"],
    ],
    historik: [
      ["energi", "Energi"],
      ["effekt", "Effekt över tid"],
      ["timmar", "Dygnet timme för timme", ["#timelineslot"]],
      ["planen", "Höll vi planen?", ["#journalcard"]],
      ["rapporter", "Månadsrapporter", ["#mrslot"]],
    ],
    logg: [
      ["logg", "Logg"],
      ["handelser", "Händelser", ["#histlog"]],
    ],
    app: [
      ["android", "EnergyWizard för Android"],
      ["utanfor", "Komma åt appen utanför hemma-WiFi"],
      ["para", "Para Android-app", ["#pairowneronly", "#paircard"]],
    ],
    installningar: [
      ["utrustning", "Utrustning"], ["styrning", "Styrning"], ["varme", "Värme och varmvatten"], ["batteri", "Batteri"], ["bil", "Bil"],
      ["sol", "Sol"], ["elpris", "Elpris och nät"], ["notiser", "Notiser och rapporter"], ["appen", "Appen"],
    ].map(([k, name]) => [k, name, [`.setnav [data-set="${k}"]`, `#setnavsel option[value="${k}"]`]]),
    nyheter: [
      ["veckobrev", "Veckobrev med nyheter", ["#newscard-top"]],
      ["nyheter", "Nyheter"],
    ],
    system: [
      ["status", "Systemstatus", ["#sysstatus"]],
      ["veckobrev", "Veckobrev med nyheter", ["#newscard"]],
      ["test", "Testa ditt system", ["#systest"]],
      ["uppdateringar", "Uppdateringar", ["#imageupdates", "#watchtowerupdates"]],
      ["planer", "Planernas ögonblicksbilder", ["#set-status"]],
    ],
    kurvlabb: [
      ["kurvor", "Kurvor"],
      ["insikter", "Insikter"],
      ["effekt", "Vad drar effekt just nu?"],
      ["strategi", "Strategi och effekttak"],
      ["enheter", "Enheter idag"],
    ],
  };
  // Text som användaren själv eller loggen skrivit: en varningssymbol där är ingen varning att lyfta fram.
  const NO_WARN = ["logg/logg", "logg/handelser", "nyheter/nyheter"];
  const DEFAULT = PARTS.oversikt.map((c) => c[0]);
  const keysOf = (page) => PARTS[page].map((c) => c[0]);
  const part = (page, key) => PARTS[page].find((c) => c[0] === key);
  const own = (page, key) => all(part(page, key)[2] || [`#main [data-del="${key}"]`]);
  const kept = (page, key) => all(part(page, key)[3] || []);
  const eyeSvg = (off, px) => `<svg viewBox="0 0 24 24" width="${px}" height="${px}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>${off ? `<path d="M4 20 20 4"/>` : ""}</svg>`;
  const all = (sels) => sels.flatMap((sel) => [...document.querySelectorAll(sel)]);

  // Sparad ordning -> hel ordning: okända och dubbla nycklar bort. En del som saknas (ny i en senare version)
  // hamnar efter sin närmaste föregångare i standardordningen.
  function normalize(saved, std) {
    std = std || DEFAULT;
    const out = [];
    (Array.isArray(saved) ? saved : []).forEach((k) => { if (std.includes(k) && !out.includes(k)) out.push(k); });
    if (!out.length) return std.slice();
    std.forEach((k, i) => {
      if (out.includes(k)) return;
      const prev = std.slice(0, i).reverse().find((p) => out.includes(p));
      out.splice(prev ? out.indexOf(prev) + 1 : 0, 0, k);
    });
    return out;
  }

  // Flyttar key till plats to bland delarna i listan. Delar som saknas (utrustning huset inte har) behåller sin plats.
  function move(list, visible, key, to) {
    const vis = visible.filter((k) => k !== key), rest = list.filter((k) => k !== key);
    if (!vis.length) return list.slice();
    to = Math.max(0, Math.min(vis.length, to));
    rest.splice(to < vis.length ? rest.indexOf(vis[to]) : rest.indexOf(vis[vis.length - 1]) + 1, 0, key);
    return rest;
  }

  const layouts = {};                                             // sida -> { order, hidden, saved }
  let canSave = false, panel = null, opener = null, saving = Promise.resolve(), lastPage = "";
  const same = (a, b) => a.join() === b.join();
  const page = () => (PARTS[currentPage] ? currentPage : "");
  const stamp = (l) => l.order.join() + "|" + l.hidden.slice().sort().join();
  function parse(id, raw) {
    const std = keysOf(id), l = { order: normalize(raw && raw.order, std), hidden: ((raw && raw.hidden) || []).filter((k) => std.includes(k)) };
    l.saved = stamp(l);
    return l;
  }
  const layout = (id) => layouts[id] || (layouts[id] = parse(id, null));

  async function load() {
    if (panel) return;
    await saving;                                                  // en sparning på väg får inte skrivas över av ett äldre svar
    try {
      const p = await api("api/ui-prefs");
      if (!p || !p.ok || panel) return;
      canSave = p.can_save !== false;
      Object.keys(PARTS).forEach((id) => { layouts[id] = parse(id, (p.layouts || {})[id]); });
    } catch (e) { /* valen från förra laddningen gäller */ }
  }

  // ---------- Sidan ----------
  // Delarna i ordning där den första av dem ligger. Det som inte är en del ligger kvar före (varningar, val av period) eller efter.
  function place(parent, els) {
    const kids = [...parent.children], from = kids.findIndex((k) => els.includes(k));
    let at = from < 0 ? null : kids[from];
    els.forEach((el) => { if (el === at) at = at.nextElementSibling; else parent.insertBefore(el, at); });
  }

  let touched = false;                                             // ordningen har ändrats på sidan: även standardordningen ska då läggas tillbaka
  function apply() {
    const id = page(), main = $("main"), top = $("w2top");
    if (main && id !== "oversikt") main.classList.remove("w2-ordered");
    if (!id || !main || (id === "oversikt" && !top)) return;
    const l = layout(id);
    if (id === "oversikt" || touched || !same(l.order, keysOf(id))) {
      const by = new Map();
      l.order.forEach((key) => [...own(id, key), ...kept(id, key)].forEach((el) => {
        const parent = top || el.parentNode;
        by.set(parent, [...(by.get(parent) || []), el]);
      }));
      const sel = $("setnavsel"), val = sel && sel.value;
      by.forEach((els, parent) => { place(parent, els); if (parent === main || parent === top) parent.classList.add("w2-ordered"); });
      if (sel) sel.value = val;                                    // en flyttad option tappar annars valet
    }
    l.order.forEach((key) => own(id, key).forEach((el) => {
      const off = l.hidden.includes(key);
      el.classList.toggle("w2-dold", off);
      if (el.tagName === "OPTION") el.hidden = el.disabled = off;
    }));
    notices();
  }

  // En dold del får inte dölja en varning, och en tom sida ska säga varför den är tom.
  const warns = (el) => /⚠️|❌|🚨/.test(el.textContent) || !!el.querySelector(".badge.warn, .badge.bad");
  let watching = false, watchTimer = 0;
  const watch = typeof MutationObserver === "undefined" ? null : new MutationObserver(() => { clearTimeout(watchTimer); watchTimer = setTimeout(notices, 200); });
  function notices() {
    const id = page(), main = $("main");
    if (!id || !main) return;
    const l = layout(id), hidden = l.order.filter((k) => l.hidden.includes(k) && own(id, k).length);
    const shown = l.order.filter((k) => !l.hidden.includes(k)).flatMap((k) => own(id, k)), filled = (el) => el.innerHTML.trim() !== "";
    if (watching) watch.disconnect();
    if (hidden.length) [...hidden.flatMap((k) => own(id, k)), ...shown.filter((el) => !filled(el))].forEach((el) => watch.observe(el, { childList: true, subtree: true, characterData: true }));
    watching = hidden.length > 0;
    const bad = hidden.filter((k) => !NO_WARN.includes(`${id}/${k}`) && own(id, k).some(warns));
    const empty = hidden.length > 0 && !shown.some(filled);
    const old = $("w2-doldinfo"), want = bad.join() + "|" + empty;
    if (old && old.dataset.for === want) return;
    if (old) old.remove();
    if (!bad.length && !empty) return;
    main.insertAdjacentHTML("afterbegin", `<div id="w2-doldinfo" data-for="${want}">${bad.map((k) => `<div class="card w2-doldvarn"><span>⚠️ <b>${E(part(id, k)[1])}</b> <span>är dold men har en varning.</span></span>
      <button type="button" class="icobtn" data-visa="${k}">Visa</button></div>`).join("")}${empty ? `<div class="placeholder">Alla delar på sidan är dolda. Visa dem igen med Konfigurera.</div>` : ""}</div>`);
    $("w2-doldinfo").querySelectorAll("[data-visa]").forEach((b) => (b.onclick = () => {
      toggle(b.dataset.visa);
      const el = own(id, b.dataset.visa)[0];
      if (el) el.scrollIntoView({ block: "center" });
      if (!panel) save(id);
    }));
  }

  function toggle(key) {
    const l = layout(page()), off = !l.hidden.includes(key);
    l.hidden = off ? [...l.hidden, key] : l.hidden.filter((k) => k !== key);
    apply();
    if (!off) window.dispatchEvent(new Event("resize"));           // diagram som ritats medan delen var dold saknar bredd
    buttons();
  }

  function buttons() {
    const id = page(), n = id ? layout(id).hidden.length : 0;
    ["w2-orderbtn", "w2-ordermenu"].forEach((bid) => {
      const b = $(bid);
      if (!b) return;
      b.hidden = !(canSave && id);
      let badge = b.querySelector(".w2-ordcount");
      if (!n) { if (badge) badge.remove(); return; }
      if (!badge) { b.insertAdjacentHTML("beforeend", `<span class="w2-ordcount" title="Dolda delar">${eyeSvg(true, 14)}<b data-noi18n></b></span>`); badge = b.querySelector(".w2-ordcount"); }
      const num = badge.querySelector("b");
      if (num.textContent !== String(n)) num.textContent = n;
    });
  }

  // Anropas när menyn ritas, alltså vid varje sidbyte.
  function sync() {
    if (currentPage !== lastPage) {
      close();
      lastPage = currentPage;
      touched = false;
      if (page() && page() !== "oversikt") load().then(() => { apply(); openFirst(); buttons(); });   // översikten hämtar själv, bakom skelettet
    }
    buttons();
  }

  // Sidorna ritas om när som helst (ny data, byte av period). Observatören hinner före bilden, så att inget blinkar till.
  if (typeof MutationObserver !== "undefined" && $("main")) new MutationObserver(apply).observe($("main"), { childList: true });

  // Delar som finns på sidan just nu, även de dolda.
  function present() {
    const id = page(), l = layout(id);
    return l.order.filter((k) => own(id, k).some((el) => {
      if (id === "installningar") return true;                     // på mobil är knapparna ersatta av en rullista
      const off = el.classList.contains("w2-dold");
      el.classList.remove("w2-dold");
      const h = el.offsetHeight;
      if (off) el.classList.add("w2-dold");
      return h > 0;
    }));
  }

  // ---------- Panelen ----------
  let keys = [], timer = 0, dragging = false;                      // keys: delarna i listan
  const listed = () => layout(page()).order.filter((k) => keys.includes(k));

  function rowHtml(key, i, n) {
    const off = layout(page()).hidden.includes(key);
    return `<li class="w2-ordrow${off ? " off" : ""}" data-key="${key}"><span class="w2-ordgrip" aria-hidden="true"><svg viewBox="0 0 12 20" width="12" height="20" fill="currentColor"><circle cx="3" cy="4" r="1.7"/><circle cx="9" cy="4" r="1.7"/><circle cx="3" cy="10" r="1.7"/><circle cx="9" cy="10" r="1.7"/><circle cx="3" cy="16" r="1.7"/><circle cx="9" cy="16" r="1.7"/></svg></span>
      <span class="w2-ordname" id="w2-ord-${key}"><span>${E(part(page(), key)[1])}</span>${off ? `<small>Dold</small>` : key === "hus" ? `<small>Härnäst följer med bredvid</small>` : ""}</span>
      <button type="button" data-eye aria-label="${off ? "Visa" : "Dölj"}" title="${off ? "Visa" : "Dölj"}" aria-describedby="w2-ord-${key}">${eyeSvg(off, 22)}</button>
      <button type="button" data-step="-1" aria-label="Flytta tidigare" aria-describedby="w2-ord-${key}"${i === 0 ? " disabled" : ""}>−</button>
      <b>${i + 1}</b>
      <button type="button" data-step="1" aria-label="Flytta senare" aria-describedby="w2-ord-${key}"${i === n - 1 ? " disabled" : ""}>+</button></li>`;
  }

  function drawList() {
    const ks = listed();
    panel.querySelector(".w2-ordlist").innerHTML = ks.map((k, i) => rowHtml(k, i, ks.length)).join("");
  }

  function change(next, key) {
    const id = page(), main = $("main");
    layout(id).order = next;
    touched = true;
    apply();
    drawList();
    const el = key && own(id, key)[0];
    if (el && main.contains(el) && el.offsetHeight && !document.documentElement.classList.contains("w2m")) el.scrollIntoView({ block: "start" });   // på mobil täcker panelen sidan
  }

  function eye(key) {
    toggle(key);
    drawList();
    panel.querySelector(`[data-key="${key}"] [data-eye]`).focus();
  }

  // Delar som fylls i först efter att panelen öppnats läggs till i listan.
  function refresh() {
    if (!panel || dragging) return;
    const now = present().filter((k) => !keys.includes(k));
    if (now.length) { keys = keys.concat(now); drawList(); }
  }

  function step(key, by) {
    change(move(layout(page()).order, keys, key, listed().indexOf(key) + by), key);
    const row = panel.querySelector(`[data-key="${key}"]`);       // fokus stannar på samma kort, så att flera tryck i rad fungerar
    const btn = row.querySelector(`[data-step="${by}"]`);
    (btn.disabled ? row.querySelector("button:not(:disabled)") : btn).focus();
  }

  // Raden som dras ligger kvar i listan och grannarna flyttas förbi den; då behåller den pekaren även på pekskärm.
  function startDrag(ev) {
    const grip = ev.target.closest(".w2-ordgrip");
    if (!grip || ev.button > 0) return;
    ev.preventDefault();
    const row = grip.closest(".w2-ordrow"), list = row.parentNode, id = ev.pointerId;
    let y = ev.clientY, grab = y - row.getBoundingClientRect().top, scroller = 0;
    const place = () => {
      row.style.transform = "";
      const h = row.offsetHeight;
      for (let p; (p = row.previousElementSibling) && y - grab < p.getBoundingClientRect().top + p.offsetHeight / 2;) row.after(p);
      for (let n; (n = row.nextElementSibling) && y - grab + h > n.getBoundingClientRect().top + n.offsetHeight / 2;) row.before(n);
      const r = list.getBoundingClientRect(), at = Math.max(r.top, Math.min(r.bottom - h, y - grab));   // raden stannar inom listan
      row.style.transform = `translateY(${at - row.getBoundingClientRect().top}px)`;
    };
    const scroll = () => {                                         // nära kanten rullar listan, så att alla platser går att nå
      const r = list.getBoundingClientRect(), d = y < r.top + 36 ? -8 : y > r.bottom - 36 ? 8 : 0;
      if (d) { const before = list.scrollTop; list.scrollTop += d; if (list.scrollTop !== before) place(); }
    };
    const onMove = (e) => { if (e.pointerId === id) { y = e.clientY; place(); } };
    const end = (e) => {
      if (e.pointerId !== id) return;
      clearInterval(scroller);
      dragging = false;
      document.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerup", end);
      document.removeEventListener("pointercancel", end);
      if (!panel || !panel.contains(row)) return;
      const to = [...list.children].indexOf(row);
      if (e.type === "pointercancel" || listed()[to] === row.dataset.key) drawList();
      else change(move(layout(page()).order, keys, row.dataset.key, to), row.dataset.key);
    };
    row.classList.add("drag");
    dragging = true;
    scroller = setInterval(scroll, 16);
    document.addEventListener("pointermove", onMove);
    document.addEventListener("pointerup", end);
    document.addEventListener("pointercancel", end);
  }

  function onKey(e) { if (e.key === "Escape") close(); }

  function open(from) {
    if (panel || !page()) return;
    keys = present();
    opener = from;
    panel = document.createElement("div");
    panel.className = "w2-ordwrap";
    panel.innerHTML = `<div class="w2-orddim"></div><section class="w2-ordpanel" role="dialog" aria-labelledby="w2-ordtitle" tabindex="-1">
      <h2 id="w2-ordtitle"><span>Konfigurera</span> · <span>${E($("pagetitle").textContent)}</span></h2>
      <div class="note"><span>Dra i prickarna, eller tryck − för tidigare och + för senare.</span> <span>Ögat döljer en del, och den ligger kvar här så att du kan visa den igen.</span> <span>Varningar syns även när delen är dold.</span></div>
      <ol class="w2-ordlist"></ol>
      <div class="w2-ordfoot"><button type="button" class="icobtn" data-reset>Återställ</button><button type="button" class="icobtn w2-ordok" data-done>Klar</button></div></section>`;
    document.body.appendChild(panel);
    drawList();
    const list = panel.querySelector(".w2-ordlist");
    list.addEventListener("pointerdown", startDrag);
    list.addEventListener("click", (e) => { 
      const b = e.target.closest("[data-step], [data-eye]");
      if (!b) return;
      const key = b.closest(".w2-ordrow").dataset.key;
      if (b.dataset.step) step(key, Number(b.dataset.step)); else eye(key);
    });
    panel.querySelector("[data-reset]").onclick = () => {
      layout(page()).hidden = [];
      change(keysOf(page()));
      window.dispatchEvent(new Event("resize"));
      buttons();
    };
    panel.querySelector("[data-done]").onclick = close;
    panel.querySelector(".w2-orddim").onclick = close;
    document.addEventListener("keydown", onKey);
    panel.querySelector(".w2-ordpanel").focus({ preventScroll: true });
    panelPage = page();
    timer = setInterval(refresh, 1000);
  }

  function close() {                                              // ändringen syns redan på sidan, så den sparas hur panelen än stängs
    if (!panel) return;
    clearInterval(timer);
    dragging = false;
    panel.remove();
    panel = null;
    document.removeEventListener("keydown", onKey);
    if (opener && opener.isConnected && opener.offsetParent) opener.focus({ preventScroll: true });
    save(panelPage);
  }

  let panelPage = "";                                              // panelen kan stängas av ett sidbyte: spara då sidan den gällde
  function save(id) {
    const l = layout(id), sent = stamp(l), order = l.order.slice(), hidden = l.hidden.slice();
    if (sent === l.saved) return;
    saving = saving.then(() => api("api/ui-prefs", { method: "POST", body: JSON.stringify({ layout: { page: id, order: same(order, keysOf(id)) ? null : order, hidden } }) }))
      .then(() => { l.saved = sent; })
      .catch(() => toast("Valen kunde inte sparas"));
  }

  // Sektionen som Inställningar öppnar på: den första som inte är dold.
  function first(id) {
    const l = layout(id);
    return l.order.find((k) => !l.hidden.includes(k)) || "";
  }

  // Kom valen efter att Inställningar ritats kan sidan ha öppnats på en dold sektion. En länk rakt till sektionen gäller ändå.
  function openFirst() {
    const on = page() === "installningar" && document.querySelector(".setnavbtn.on.w2-dold"), to = on && first("installningar");
    if (to && !settingsSectionFromHash(location.hash)) document.querySelector(`.setnavbtn[data-set="${to}"]`).click();
  }

  window.EWOrdning = { load, apply, sync, open, first, normalize, move, DEFAULT, PARTS };
})();
