// Ordningen på korten i Översikt (EnergyWizard Lokal). "Konfigurera" i menyraden öppnar en panel där korten dras
// eller flyttas med minus och plus. Egen fil, så att originalets wd2.js kan ändras utan krockar: wd2.js anropar bara
// EWOrdning.load(), apply() och sync(). Ordningen sparas per användare i config (api/ui-prefs, ew_settings).
(function () {
  const $ = (id) => document.getElementById(id);
  const E = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  // [nyckel, namn, vad som flyttas]. Ordningen här är standardordningen. Det första elementet är kortet, resten följer med
  // direkt efter: tipskorten efter följsamheten, och varningen om batteriets tecken (flowslot) efter husbilden.
  const CARDS = [
    ["lage", "Läget nu", ["#w2top .w2-status"]],
    ["nyckeltal", "Nyckeltal", ["#w2top .w2-kpis"]],
    ["sparat", "Sparat genom smart tajmning", ["#savingsslot"]],
    ["hus", "Huset just nu", ["#w2top .w2-two", "#flowslot"]],
    ["enheter", "Följer enheterna planen idag?", ["#w2top .w2-devcard", "#indoorslot", "#historyslot", "#meterslot", "#plannerslot", "#androidpromoslot"]],
    ["plan", "Planen framåt", ["#planslot"]],
    ["tariff", "Tariff just nu", ["#tariffslot"]],
    ["detaljer", "Detaljer", ["#main .ov-details"]],
    ["dygnet", "Dygnet timme för timme", ["#timelineslot"]],
    ["mpc", "Lokal MPC", ["#lokalmpcslot"]],
  ];
  const DEFAULT = CARDS.map((c) => c[0]);
  const card = (key) => CARDS.find((c) => c[0] === key);

  // Sparad ordning -> hel ordning: okända och dubbla nycklar bort. Ett kort som saknas (nytt i en senare version)
  // hamnar efter sin närmaste föregångare i standardordningen.
  function normalize(saved) {
    const out = [];
    (Array.isArray(saved) ? saved : []).forEach((k) => { if (DEFAULT.includes(k) && !out.includes(k)) out.push(k); });
    if (!out.length) return DEFAULT.slice();
    DEFAULT.forEach((k, i) => {
      if (out.includes(k)) return;
      const prev = DEFAULT.slice(0, i).reverse().find((p) => out.includes(p));
      out.splice(prev ? out.indexOf(prev) + 1 : 0, 0, k);
    });
    return out;
  }

  // Flyttar key till plats to bland de synliga korten. Dolda kort (utrustning som saknas) behåller sin plats.
  function move(list, visible, key, to) {
    const vis = visible.filter((k) => k !== key), rest = list.filter((k) => k !== key);
    if (!vis.length) return list.slice();
    to = Math.max(0, Math.min(vis.length, to));
    rest.splice(to < vis.length ? rest.indexOf(vis[to]) : rest.indexOf(vis[vis.length - 1]) + 1, 0, key);
    return rest;
  }

  let order = DEFAULT.slice(), saved = order.slice(), canSave = true, panel = null, opener = null, saving = Promise.resolve();
  const same = (a, b) => a.join() === b.join();

  async function load() {
    if (panel) return;
    await saving;                                                  // en sparning på väg får inte skrivas över av ett äldre svar
    try {
      const p = await api("api/ui-prefs");
      if (!p || !p.ok || panel) return;
      canSave = p.can_save !== false;
      order = normalize(p.overview_order);
      saved = order.slice();
    } catch (e) { /* ordningen från förra laddningen gäller */ }
  }

  function apply() {
    const top = $("w2top");
    if (!top) return;
    top.classList.add("w2-ordered");
    order.forEach((key) => card(key)[2].forEach((sel) => { const el = document.querySelector(sel); if (el) top.appendChild(el); }));
  }

  const onPage = () => !!$("w2top") && currentPage === "oversikt";
  function sync() {
    const show = canSave && onPage();
    ["w2-orderbtn", "w2-ordermenu"].forEach((id) => { const b = $(id); if (b) b.hidden = !show; });
    if (!onPage()) close();
  }

  function visibleKeys() {
    return order.filter((k) => { const el = document.querySelector(card(k)[2][0]); return el && el.offsetHeight > 0; });
  }

  // ---------- Panelen ----------
  let keys = [];                                                  // korten i listan; bestäms när panelen öppnas
  const listed = () => order.filter((k) => keys.includes(k));

  function rowHtml(key, i, n) {
    const name = card(key)[1];
    return `<li class="w2-ordrow" data-key="${key}"><span class="w2-ordgrip" aria-hidden="true"><svg viewBox="0 0 12 20" width="12" height="20" fill="currentColor"><circle cx="3" cy="4" r="1.7"/><circle cx="9" cy="4" r="1.7"/><circle cx="3" cy="10" r="1.7"/><circle cx="9" cy="10" r="1.7"/><circle cx="3" cy="16" r="1.7"/><circle cx="9" cy="16" r="1.7"/></svg></span>
      <span class="w2-ordname" id="w2-ord-${key}"><span>${E(name)}</span>${key === "hus" ? `<small>Planklockan följer med bredvid</small>` : ""}</span>
      <button type="button" data-step="-1" aria-label="Flytta tidigare" aria-describedby="w2-ord-${key}"${i === 0 ? " disabled" : ""}>−</button>
      <b>${i + 1}</b>
      <button type="button" data-step="1" aria-label="Flytta senare" aria-describedby="w2-ord-${key}"${i === n - 1 ? " disabled" : ""}>+</button></li>`;
  }

  function drawList() {
    const ks = listed();
    panel.querySelector(".w2-ordlist").innerHTML = ks.map((k, i) => rowHtml(k, i, ks.length)).join("");
  }

  function change(next, key) {
    order = next;
    apply();
    drawList();
    const el = key && document.querySelector(card(key)[2][0]);
    if (el && !document.documentElement.classList.contains("w2m")) el.scrollIntoView({ block: "start" });   // på mobil täcker panelen sidan
  }

  function step(key, by) {
    change(move(order, keys, key, listed().indexOf(key) + by), key);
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
    let y = ev.clientY, grab = y - row.getBoundingClientRect().top, timer = 0;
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
      clearInterval(timer);
      document.removeEventListener("pointermove", onMove);
      document.removeEventListener("pointerup", end);
      document.removeEventListener("pointercancel", end);
      if (!panel || !panel.contains(row)) return;
      const to = [...list.children].indexOf(row);
      if (e.type === "pointercancel" || listed()[to] === row.dataset.key) drawList();
      else change(move(order, keys, row.dataset.key, to), row.dataset.key);
    };
    row.classList.add("drag");
    timer = setInterval(scroll, 16);
    document.addEventListener("pointermove", onMove);
    document.addEventListener("pointerup", end);
    document.addEventListener("pointercancel", end);
  }

  function onKey(e) { if (e.key === "Escape") close(); }

  function open(from) {
    if (panel || !onPage()) return;
    keys = visibleKeys();
    opener = from;
    panel = document.createElement("div");
    panel.className = "w2-ordwrap";
    panel.innerHTML = `<div class="w2-orddim"></div><section class="w2-ordpanel" role="dialog" aria-labelledby="w2-ordtitle" tabindex="-1">
      <h2 id="w2-ordtitle">Ordning på översikten</h2>
      <div class="note"><span>Dra i prickarna, eller tryck − för tidigare och + för senare.</span> <span>Larm visas alltid överst.</span></div>
      <ol class="w2-ordlist"></ol>
      <div class="w2-ordfoot"><button type="button" class="icobtn" data-reset>Återställ</button><button type="button" class="icobtn w2-ordok" data-done>Klar</button></div></section>`;
    document.body.appendChild(panel);
    drawList();
    const list = panel.querySelector(".w2-ordlist");
    list.addEventListener("pointerdown", startDrag);
    list.addEventListener("click", (e) => { const b = e.target.closest("[data-step]"); if (b) step(b.closest(".w2-ordrow").dataset.key, Number(b.dataset.step)); });
    panel.querySelector("[data-reset]").onclick = () => change(DEFAULT.slice());
    panel.querySelector("[data-done]").onclick = close;
    panel.querySelector(".w2-orddim").onclick = close;
    document.addEventListener("keydown", onKey);
    panel.querySelector(".w2-ordpanel").focus({ preventScroll: true });
  }

  function close() {                                              // ändringen syns redan på sidan, så den sparas hur panelen än stängs
    if (!panel) return;
    panel.remove();
    panel = null;
    document.removeEventListener("keydown", onKey);
    if (opener && opener.isConnected && opener.offsetParent) opener.focus({ preventScroll: true });
    if (!same(order, saved)) save();
  }

  function save() {
    const sent = order.slice();
    saving = saving.then(() => api("api/ui-prefs", { method: "POST", body: JSON.stringify({ overview_order: same(sent, DEFAULT) ? null : sent }) }))
      .then(() => { saved = sent; })
      .catch(() => toast("Ordningen kunde inte sparas"));
  }

  window.EWOrdning = { load, apply, sync, open, normalize, move, DEFAULT };
})();
