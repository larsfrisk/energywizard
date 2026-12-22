// Flikarna i översiktens stil (EnergyWizard Lokal). Byggstenarna ligger här, sidorna i app.js anropar dem.
// Varje del är ett eget barn i #main med data-del eller ett eget id, så att Konfigurera (ordning.js) kan flytta och dölja den.
(function () {
  const P = {
    varme: '<path d="M12 3c1 4 5 6 5 11a5 5 0 0 1-10 0c0-2 1-3 2-4 0 2 1 3 2 3 1-3-1-6 1-10z"/>',
    bil: '<path d="M4 16v-4l2-5h12l2 5v4zM4 12h16"/><circle cx="7.5" cy="16.5" r="1.8"/><circle cx="16.5" cy="16.5" r="1.8"/>',
    ovr: '<path d="M4 11l8-7 8 7M6 9.5V20h12V9.5M10 20v-6h4v6"/>',
    sol: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.4 1.4M17.6 17.6L19 19M19 5l-1.4 1.4M6.4 17.6L5 19"/>',
    bat: '<rect x="3" y="8" width="16" height="9" rx="2"/><path d="M22 11v3M7 11v3M11 11v3"/>',
    vatten: '<path d="M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z"/>',
    lampa: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c1 1 1 1.5 1 2.5h6c0-1 0-1.5 1-2.5A6 6 0 0 0 12 3z"/>',
    pris: '<circle cx="12" cy="12" r="9"/><path d="M12 7v10M15 9.5c0-1-1.3-1.7-3-1.7s-3 .8-3 2 1.3 1.8 3 2.2 3 1 3 2.2-1.3 2-3 2-3-.7-3-1.7"/>',
  };
  const EMOJI = /^[\s\p{Extended_Pictographic}\u{FE0F}\u{200D}Σ]+/u;
  const ren = (s) => String(s).replace(EMOJI, "");                                         // etikett utan ikontecken först
  const renaRubriker = (html) => String(html).replace(/(<h2[^>]*>)([^<]+)/g, (_, tag, text) => tag + ren(text));
  const farg = (sak) => getComputedStyle(document.documentElement).getPropertyValue(sak.startsWith("--") ? sak : `--e-${sak}`).trim();

  const ico = (sak) => `<span class="fl-ico" style="--c:var(--e-${sak})"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${P[sak] || P.ovr}</svg></span>`;
  const svar = (del, rubrik, text, varde, enhet, under) => `<section class="card fl fl-svar" data-del="${del}"><div><h1>${rubrik}</h1>${text ? `<p>${text}</p>` : ""}</div>${
    varde == null ? "" : `<div><div class="fl-tal"><span data-noi18n>${varde}</span>${enhet ? ` <small>${enhet}</small>` : ""}</div>${under ? `<div class="fl-under">${under}</div>` : ""}</div>`}</section>`;
  const tal = (varde, enhet, under) => `<div><b><span data-noi18n>${varde}</span> <small class="fl-under">${enhet}</small></b><div class="fl-under">${under}</div></div>`;
  function rad(sak, namn, pct, varde, varde2) {
    const p = pct == null || !isFinite(pct) ? 0 : Math.max(0, Math.min(100, pct));
    return `<div class="fl-rad${varde2 === undefined ? " utan2" : ""}">${ico(sak)}<span>${namn}</span><div class="fl-spar"><div class="fl-stapel" style="width:${p}%;--c:var(--e-${sak})"></div></div><b>${varde}</b>${varde2 === undefined ? "" : `<em>${varde2}</em>`}</div>`;
  }
  const mer = (rubrik, html, extra) => html ? `<details class="fl-mer"${extra && extra.id ? ` id="${extra.id}"` : ""}${extra && extra.open ? " open" : ""}><summary><span>${rubrik}</span>${extra && extra.under ? ` <small>${extra.under}</small>` : ""}</summary><div>${html}</div></details>` : "";
  const lankar = (...html) => `<div class="fl-lankar">${html.join("")}</div>`;

  // Elpriset som staplar, som på översikten. nu = stapeln som gäller nu, farger = {index: färg} för tider då något laddar.
  function prisStaplar(elId, serie, opts) {
    const el = document.getElementById(elId);
    if (!el || !serie || !serie.length) return null;
    const o = opts || {}, mut = "#93a0b8", smal = el.clientWidth < 560, dec = o.decimals == null ? 2 : o.decimals;
    const tid = (p) => p.t.slice(11, 16), dag = (p) => `${p.t.slice(8, 10)}/${p.t.slice(5, 7)}`;
    const varje = o.varje || (serie.length > 120 ? (smal ? 12 : 6) : serie.length > 50 ? (smal ? 6 : 3) : smal ? 2 : 1);
    const nu = Date.now();
    let nuIdx = -1;
    if (!o.farger) serie.forEach((p, i) => { const t = new Date(p.t).getTime(); if (t <= nu && nu - t < 36e5) nuIdx = i; });
    const chart = echarts.init(el, null, { renderer: "svg" });
    chart.setOption({
      grid: { left: 40, right: 6, top: 26, bottom: 28 },
      tooltip: { trigger: "axis", confine: true, formatter: (ps) => {
        const i = ps[0].dataIndex, p = serie[i];
        return o.tips ? o.tips(i) : `<b>${dag(p)} ${tid(p)}</b><br>${fmt(p.p, dec, " " + o.unit)}`; } },
      xAxis: { type: "category", data: serie.map((_, i) => i), axisTick: { show: false }, axisLine: { onZero: true, lineStyle: { color: mut } },
        axisLabel: { color: mut, hideOverlap: true, formatter: (i) => tid(serie[i]), interval: (i) => serie[i].t.slice(14, 16) === "00" && Number(serie[i].t.slice(11, 13)) % varje === 0 } },
      yAxis: { type: "value", name: o.unit, splitNumber: 3, nameTextStyle: { color: mut, align: "left" }, axisLabel: { color: mut }, splitLine: { lineStyle: { color: "rgba(148,163,184,.18)" } } },
      series: [{ type: "bar", barCategoryGap: serie.length > 120 ? "8%" : "18%", data: serie.map((p, i) => ({ value: p.p, itemStyle: {
        color: (o.farger && o.farger[i]) || (i === nuIdx ? farg("--txt") : farg("pris")), borderRadius: p.p < 0 ? [0, 0, 2, 2] : [2, 2, 0, 0] } })) }],
    });
    new ResizeObserver(() => chart.resize()).observe(el);
    return chart;
  }

  window.EWFlik = { ren, renaRubriker, farg, ico, svar, tal, rad, mer, lankar, prisStaplar };
})();
