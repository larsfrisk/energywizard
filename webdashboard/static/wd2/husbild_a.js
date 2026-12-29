// Husbild A (EnergyWizard Lokal): huset i genomskärning med elstolpe, solpaneler, rutor för det som finns,
// bilar vid laddstolpe och spabad. Egen fil, så att originalets E/F/G i wd2.js kan ändras utan krockar:
// wd2.js anropar bara EWHusA.render() och EWHusA.bind(). Standard på dator och mobil; valet sparas i webbläsaren.
(function () {
  const KEY = "ew_husbild_a";
  let on = true;
  try { on = localStorage.getItem(KEY) !== "0"; } catch (e) { /* privat läge */ }
  const set = (v) => { on = v; try { localStorage.setItem(KEY, v ? "1" : "0"); } catch (e) { /* */ } };

  // Vädret (scene.wx ur /api/flow): { night, clouds 0-100, rain 0-3, snow 0-3, thunder, wind m/s, temp, panel_snow }. Allt ritas bakom huset, så att
  // siffror och ledningar alltid går att läsa. Nederbörden slutar vid taket och faller aldrig in i huset.
  const cloud = (x, y, k, cls) => `<g transform="translate(${x} ${y}) scale(${k})"><path class="cloud ${cls || ""}" d="M-26 12H24A11 11 0 0 0 26 -9.6A15 15 0 0 0 -1 -16A12 12 0 0 0 -21 -8A10.2 10.2 0 0 0 -26 12Z"/></g>`;
  const roofY = (x) => (x < 172 || x > 508 ? 328 : 111 + (Math.abs(x - 340) / 160) * 85);
  function sky(wx, animate) {
    if (!wx) return { back: "", front: "", moon: false };
    const run = animate ? "" : "animation-play-state:paused;", c = wx.clouds || 0;
    // Klockan styr var i rörelsen varje droppe är, så att regnet inte hoppar när bilden ritas om med nya siffror.
    const clock = Date.now() / 1000;
    let back = "", front = "";
    const wet = wx.rain || wx.snow;
    if (wx.night && c < 85 && !wet) back += [[190, 30, 2.1], [222, 86, 1.5], [336, 18, 1.7], [420, 62, 2.2], [462, 24, 1.5], [516, 78, 1.8], [570, 34, 2.2], [608, 96, 1.5]]
      .slice(0, c < 40 ? 8 : 4).map(([x, y, q], i) => `<circle class="star" style="${run}animation-delay:${(-((clock + i * 0.6) % 4)).toFixed(1)}s" cx="${x}" cy="${y}" r="${q}"/>`).join("");
    for (const kind of ["snow", "rain"]) {
      const snowy = kind === "snow", n = (snowy ? [0, 30, 52, 76] : [0, 30, 56, 90])[wx[kind] || 0] || 0;
      for (let i = 0; i < n; i++) {
        const x = 150 + ((i * 197) % 480) + (i % 3) * 2, h = roofY(x) - 74, t = snowy ? h / 34 + (i % 4) * 0.5 : h / 260 + (i % 3) * 0.06, delay = -((clock + i * 0.618 * t) % t);
        const st = `style="--h:${h.toFixed(0)}px;animation-duration:${t.toFixed(2)}s;animation-delay:${delay.toFixed(2)}s;${run}"`;
        back += snowy ? `<circle class="flake" ${st} cx="${x}" cy="74" r="${[2.6, 3.4, 2.1][i % 3]}"/>` : `<path class="drop" ${st} d="M${x} 66l-2 9"/>`;
      }
    }
    const dark = wet || wx.thunder ? "dark" : "", period = Math.round(Math.max(5, 26 - 2.2 * (wx.wind || 0))), drift = `style="animation-duration:${period}s;animation-delay:${(-(clock % (2 * period))).toFixed(1)}s;${run}"`;
    const g = (list) => list.map((a) => `<g class="drift" ${drift}>${cloud(...a, dark)}</g>`).join("");
    if (c >= 85 || wet || wx.thunder) { back += g([[438, 34, 0.95], [578, 38, 1.1]]); front += g([[252, 60, 0.95], [204, 44, 0.8], [508, 54, 0.95]]); }
    else if (c >= 50) { front += g([[250, 62, 0.85]]); back += g([[480, 40, 1.0]]); }
    else if (c >= 20) front += g([[250, 62, 0.6]]);
    if (wx.thunder) front += `<path class="bolt" style="animation-delay:${(-(clock % 5)).toFixed(1)}s;${run}" d="M512 66L498 90H509L502 112L524 82H513L520 66Z"/>`;
    return { back, front, moon: !!wx.night };
  }

  function draw({ scene, d, cars, sol, nat, hus, pump, hw, spa, bat, animate, fw, short, pg, E, N, near }) {
    const W = 640, stackN = cars.length + (spa ? 1 : 0), H = 392 + Math.ceil(Math.max(0, stackN - 1) / 3) * 110;
    const sell = nat && nat.w != null && nat.w < -50;
    const wx = scene && scene.wx, home = (scene && scene.home) || {}, wt = sky(wx, animate);
    const away = (n) => !hot(n) && home[String(n.key).slice(3)] === false;      // laddar den här så är den hemma
    let s = wt.back;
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
        return `<polygon class="pan${on ? " on" : ""}" points="${q.map((p) => p.map(f1).join(",")).join(" ")}"/><path class="panl" d="M${m1.map(f1).join(" ")}L${m2.map(f1).join(" ")}"/>`
          + (wx && wx.panel_snow ? (() => {                 // snötäckt panel: ett vitt lager ovanpå, med rundad överkant
            const [u, v] = [[q[3][0], q[3][1]], [q[2][0], q[2][1]]], w = (t, h) => [u[0] + (v[0] - u[0]) * t + o[0] * h, u[1] + (v[1] - u[1]) * t + o[1] * h].map(f1).join(" ");
            return `<path class="psnow" d="M${w(0, 0)}Q${w(0, 0.75)} ${w(0.16, 0.7)}Q${w(0.34, 0.95)} ${w(0.52, 0.72)}Q${w(0.72, 0.95)} ${w(0.86, 0.68)}Q${w(1, 0.7)} ${w(1, 0)}Z"/>`;
          })() : "");
      }).join("") + (wt.moon ? `<path class="moon" d="M274 33A13.5 13.5 0 1 0 283 52A11 11 0 0 1 274 33Z"/>` : `<circle class="sun${on ? " on" : ""}" cx="270" cy="46" r="11"/>
        <path class="sunr${on ? " on" : ""}" d="M270 28V32M270 60V64M252 46H256M284 46H288M257 33L260 36M280 56L283 59M283 33L280 36M260 56L257 59"/>`) + wt.front + `
        <text class="th" x="300" y="51">Sol ${fw(sol.w)}</text>${wx && wx.temp != null ? `<text class="ts" x="300" y="70">Ute ${N(wx.temp, 1)} °C</text>` : ""}</g>`;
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
    // Andra batteriet (läses bara, t.ex. SAJ hos CheckWatt) står utanför huset, mellan stolpen och väggen.
    const b2 = scene && scene.battery2;
    if (b2) {
      const on = b2.w != null && Math.abs(b2.w) > 30, soc = b2.soc, h = soc == null ? 0 : 36 * Math.min(100, soc) / 100;
      s += `<g class="n"><title>${E(b2.label)}${soc == null ? "" : " · " + soc + " %"}</title><rect class="fillm" x="153" y="282" width="10" height="4" rx="1"/>
        <rect class="st" x="146" y="286" width="24" height="44" rx="4"/><rect class="${soc != null && soc < 20 ? "fillb" : "filla"}" x="150" y="${(326 - h).toFixed(1)}" width="16" height="${h.toFixed(1)}" rx="2"/>
        <path class="${on ? `flow buy${b2.w > 0 ? " rev" : ""}` : "wire"}"${on ? ` style="${dur(b2.w)}"` : ""} d="M170 308H200"/>
        <text class="th" x="190" y="352" text-anchor="middle">${E(b2.label)}${soc == null ? "" : ` ${soc} %`}</text><text class="ts" x="190" y="371" text-anchor="middle">${b2.w == null ? "–" : b2.w > 30 ? "laddar " + fw(b2.w) : b2.w < -30 ? "ur " + fw(b2.w) : "vilar"}</text></g>`;
    }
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
      if (away(n)) {                                    // bilen är inte hemma: stolpen står kvar med kabeln upphängd
        s += `<g class="n"${pg(n)}><title>${E(n.label)}</title><rect x="${sx}" y="${gy - 70}" width="150" height="70" fill="transparent"/>
          <rect class="st" x="${sx}" y="${gy - 46}" width="12" height="42" rx="3"/><circle class="fillm" cx="${sx + 6}" cy="${gy - 36}" r="2"/>
          <path class="cab hang" d="M${sx + 12} ${gy - 34}C${sx + 27} ${gy - 34} ${sx + 27} ${gy - 8} ${sx + 19} ${gy - 8}C${sx + 11} ${gy - 8} ${sx + 13} ${gy - 28} ${sx + 21} ${gy - 28}"/>
          <text class="th" x="${sx + 78}" y="${gy + 22}" text-anchor="middle">${E(short(n.label, 16))}</text><text class="ts" x="${sx + 78}" y="${gy + 41}" text-anchor="middle">Inte hemma${((/\d+ %/.exec(n.detail || "") || [""])[0]).replace(/^(?=.)/, " · ")}</text></g>`;
        return;
      }
      const cx = sx + 16, port = `M${sx + 12} ${gy - 26}Q${sx + 10} ${gy - 8} ${sx + 18} ${gy - 18}`;
      s += `<g class="n"${pg(n)}><title>${E(n.detail || n.label)}</title><rect x="${sx}" y="${gy - 70}" width="150" height="70" fill="transparent"/>
        <rect class="st" x="${sx}" y="${gy - 46}" width="12" height="42" rx="3"/><circle class="fillm" cx="${sx + 6}" cy="${gy - 36}" r="2"/>
        ${on ? "" : `<path class="cab" d="${port}"/>`}
        <g transform="translate(${cx} ${gy}) scale(.94) translate(-538 -330)">${/tesla|model\s*3/i.test(n.label || "") ? `<path class="car${on ? " on" : ""}" d="M541.5 324.6C541 324 539.1 322.5 538.6 321.3C538 320 538 318.6 538 317.2C538 315.8 538 313.9 538.7 312.8C539.5 311.7 540.4 311.4 542.4 310.6C544.4 309.7 547.8 308.5 550.7 307.6C553.6 306.8 556.8 306 559.8 305.4C562.9 304.8 566.4 304.3 569 303.9C571.6 303.5 574.4 303.2 575.4 303C576.2 302.5 577.9 301.2 580 299.8C582.2 298.4 585.5 296 588.3 294.7C591 293.4 593.6 292.8 596.5 292C599.4 291.3 602.6 290.7 605.7 290.3C608.8 289.8 611.8 289.6 614.9 289.5C617.9 289.3 621 289.3 624 289.5C627.1 289.8 630.2 290.3 633.2 290.9C636.3 291.6 639.3 292.5 642.4 293.4C645.5 294.3 648.5 295.5 651.6 296.5C654.6 297.5 658.5 298.7 660.7 299.3C663 299.9 664.2 300 664.9 300.2L666.4 300C666.7 300.3 667.7 300.7 668.1 301.7C668.4 302.6 668.5 304.1 668.6 305.9C668.8 307.6 669 309.7 669 312.1C669 314.5 668.9 318.6 668.7 320.4C668.5 322.2 667.9 322.4 667.7 322.8L665.1 323.9L655.8 325A11.5 11.5 0 1 0 634.8 325L569.7 325A11.5 11.5 0 1 0 548.7 325L547.4 324.8Q544.2 324.8 541.5 324.6Z"/><path class="win" d="M580.4 301.5L591 294.4Q596.5 292.3 611.8 291.4L609 301.4Z"/><path class="win" d="M614.7 291.6Q625 291.5 637.8 293.6L647.4 297.2L641.5 300L611.6 301.3Z"/><path class="st" d="M575.6 305.5Q576.2 313.9 575.9 322.2M613.4 301.5L609.2 302.2Q610.1 312.1 609.9 321.7M641.9 302.6Q638.7 312.1 628.6 321.5M635.5 293.3L632.3 300.5" stroke-width=".8" opacity=".45"/><path class="st" d="M582.3 318.3Q603.9 317.4 625.9 317.8" stroke-width=".8" opacity=".4"/><path class="st" d="M602 305.7h5.5M631.8 304.3h5.5" stroke-width="1.1"/><path class="car" d="M581.4 301.8Q581.9 299.8 585.1 299.5Q587.4 299.5 587.6 301.1L587.2 302.4L582.3 302.6Z" stroke-width="1"/><path class="lamp" d="M541.5 311.4Q546.1 309.2 549.7 309.4L548.8 310.8Q545.2 310.8 541.5 312.3Z"/><path d="M664.2 302.4L666.5 302.8L666.8 305.9L664.9 305.5Z" fill="#E24B4A"/><circle class="fillm" cx="559.2" cy="320.4" r="9.9"/><circle class="hub" cx="559.2" cy="320.4" r="6.2"/><path class="st" d="M559.2 320.4l5.4 0M559.2 320.4l2.7 4.7M559.2 320.4l-2.7 4.7M559.2 320.4l-5.4 0M559.2 320.4l-2.7 -4.7M559.2 320.4l2.7 -4.7" stroke-width="1"/><circle class="fillm" cx="559.2" cy="320.4" r="1.6"/><circle class="fillm" cx="645.3" cy="320.4" r="9.9"/><circle class="hub" cx="645.3" cy="320.4" r="6.2"/><path class="st" d="M645.3 320.4l5.4 0M645.3 320.4l2.7 4.7M645.3 320.4l-2.7 4.7M645.3 320.4l-5.4 0M645.3 320.4l-2.7 -4.7M645.3 320.4l2.7 -4.7" stroke-width="1"/><circle class="fillm" cx="645.3" cy="320.4" r="1.6"/>` : `<path class="car${on ? " on" : ""}" d="M538 320L538 306Q538 300 546 298L570 294L584 280Q590 274 600 272L628 272Q640 273 648 283L656 296L664 298Q669 301 669 308L669 320L653 320A12 12 0 0 0 629 320L577 320A12 12 0 0 0 553 320Z"/>
        <path class="win" d="M587 294L598 281Q601 278 606 278L626 278Q634 279 640 286L646 294Z"/><path class="st" d="M614 278V294" stroke-width="1"/><rect x="539" y="302" width="7" height="3" rx="1" class="lamp"/>
        <circle class="fillm" cx="565" cy="320" r="10"/><circle class="hub" cx="565" cy="320" r="4.5"/><circle class="fillm" cx="641" cy="320" r="10"/><circle class="hub" cx="641" cy="320" r="4.5"/>`}</g>
        ${on ? (() => {                            // laddkabeln ritas framför bilen, annars göms den bakom nosen
          const cable = `M${sx + 12} ${gy - 40}C${sx + 28} ${gy - 58} ${sx + 46} ${gy - 50} ${sx + 44} ${gy - 27}`;
          return `<path class="cablebg" d="${cable}"/><path class="flow buy"${n.w != null ? ` style="${dur(n.w)}"` : ""} d="${cable}"/><circle class="plug" cx="${sx + 44}" cy="${gy - 26}" r="3"/>`;
        })() : ""}
        <text class="th" x="${cx + 62}" y="${gy + 22}" text-anchor="middle">${E(short(n.label, 16))}</text><text class="ts" x="${cx + 62}" y="${gy + 41}" text-anchor="middle">${E(short(n.detail || "–", 22))}</text></g>`;
    });
    // Texten "Ute" bredvid solen beskärs bort i mobilen. Där står utetemperaturen i hörnet ovanför högra taket, på julafton under släden.
    const ute = wx && wx.temp != null ? wx.temp : d && d.outdoor_temp;
    if (near && ute != null) s += `<g class="n"${pg(pump)}><rect x="392" y="${xmas ? 122 : 76}" width="112" height="${xmas ? 28 : 54}" fill="transparent"/>`
      + (xmas ? `<text x="504" y="146" text-anchor="end"><tspan class="ts">Ute</tspan> <tspan class="th">${N(ute, 1)} °C</tspan></text></g>`
        : `<text class="ts" x="446" y="98" text-anchor="middle">Ute</text><text class="tv halo" x="446" y="120" text-anchor="middle">${N(ute, 1)} °C</text></g>`);
    // Mobilens beskurna bild (near) visar inte himlen högst upp: där åker släden mindre, i det fria hörnet ovanför högra taket.
    if (xmas) s += `<g class="w2sleigh"><g transform="${near ? "translate(378 84) scale(.68)" : `translate(${W - 250} 14)`}">
      <g fill="none" stroke="#BA7517" stroke-width="2" stroke-linecap="round">${[92, 140].map((x, i) => `<g transform="translate(${x} ${8 - i * 8})"><ellipse cx="20" cy="20" rx="14" ry="7" fill="#EF9F27" fill-opacity=".35"/><path d="M30 17L36 8M10 25L2 31M14 26L8 33M30 25L38 30M26 26L33 32"/><ellipse cx="39" cy="7" rx="5" ry="3.5" fill="#EF9F27" fill-opacity=".35"/><path d="M38 4L36 -4M36 0L33 -3M41 4L43 -4M43 0L46 -3" stroke-width="1.5"/></g>`).join("")}</g>
      <circle cx="184" cy="7" r="2.5" fill="#E24B4A"/><circle cx="136" cy="15" r="2.5" fill="#E24B4A"/>
      <path d="M62 32L96 32M96 32L136 28" stroke="var(--mut)" stroke-width="1" fill="none" opacity=".6"/>
      <path d="M4 26L58 26L52 42L12 42Z" fill="#E24B4A" stroke="#A32D2D" stroke-width="1.5" stroke-linejoin="round"/>
      <path d="M0 48H64Q70 48 68 40M14 42V48M48 42V48" fill="none" stroke="var(--mut)" stroke-width="2" stroke-linecap="round"/>
      <rect x="24" y="19" width="18" height="9" rx="2" fill="#E24B4A"/><circle cx="33" cy="14" r="5" fill="#F7C1C1"/><path d="M27 12L33 1L39 12Z" fill="#E24B4A"/><circle cx="33" cy="1" r="2" fill="#fff" stroke="var(--mut)" stroke-width=".5"/><rect x="22" y="22" width="22" height="3" rx="1.5" fill="#fff"/>
    </g></g>`;
    return `<svg class="w2-house" data-husbild="a" viewBox="0 0 ${W} ${H}" role="img" aria-label="Husets energiflöde">${s}</svg>`;
  }

  // Mobil: bilden beskärs till själva huset, så att siffrorna går att läsa. Det som står utanför (elnät, sol, bilar,
  // spabad, andra batteriet) ligger som text under.
  function close(c) {
    const b2 = c.scene && c.scene.battery2, home = (c.scene && c.scene.home) || {}, { E, fw } = c;
    const soc = (n) => (/\d+ %/.exec(n.detail || "") || [""])[0];
    const item = (n, name, big, small) => (big ? `<button type="button" class="n"${c.pg(n)}><span>${E(name)}</span><b>${E(big)}</b><span>${E(small)}</span></button>` : "");
    const rows = [
      c.nat && item(c.nat, "Elnät", c.nat.w == null ? "–" : fw(c.nat.w), c.nat.w > 50 ? "Köper" : c.nat.w < -50 ? "Säljer" : ""),
      c.sol && item(c.sol, "Sol", c.sol.w == null ? "–" : fw(c.sol.w), ""),
      ...c.cars.map((n) => (!n.active && home[String(n.key).slice(3)] === false ? item(n, n.label, soc(n) || "–", "Inte hemma")
        : item(n, n.label, soc(n) || (n.w == null ? "–" : fw(n.w)), n.active && n.w ? fw(n.w) : "Laddar inte"))),
      c.spa && item(c.spa, c.spa.label, String(c.spa.detail || "–").split(" · ")[0], c.spa.active && c.spa.w ? fw(c.spa.w) : ""),
      b2 && item({}, b2.label, b2.soc == null ? "–" : `${b2.soc} %`, b2.w == null ? "" : b2.w > 30 ? "Laddning pågår" : b2.w < -30 ? "Laddar ur" : "vilar"),
    ];
    return draw({ ...c, near: true, cars: [], spa: null, scene: { ...c.scene, battery2: null } }).replace(/viewBox="[^"]*"/, 'viewBox="172 74 336 260"') + `<div class="w2-utanfor">${rows.filter(Boolean).join("")}</div>`;
  }

  // c: det houseSvg() i wd2.js redan räknat fram.
  function render(c) {
    const btn = (attr, name, sel) => `<button type="button" ${attr} class="${sel ? "on" : ""}" aria-pressed="${!!sel}">${name}</button>`;
    const others = c.mobile ? btn("data-husa-off", "Lista", false)
      : c.variants.map(([v, t]) => `<button type="button" data-house-variant="${v}" aria-pressed="false" aria-label="${t}" title="${t}">${v.toUpperCase()}</button>`).join("");
    const choice = `<div class="w2-housechoice husa">${btn("data-husa-on", c.mobile ? "Hus" : "A", true)}${others}`
      + `<button type="button" data-house-pause aria-pressed="${c.paused}">${c.paused ? "▶ Starta" : "⏸ Pausa"}</button></div>`;
    return `<div class="w2-housewrap w2-ef">${c.mobile ? close(c) : draw(c)}${c.balance}${choice}</div>`;
  }

  // Efter varje ritning. I E/F/G läggs en knapp till, så att man hittar tillbaka till A.
  function bind(root, rerender) {
    if (!on) {
      const row = root.querySelector(".w2-housechoice"), pause = root.querySelector(".w2-housepause");
      const b = document.createElement("button");
      b.type = "button"; b.dataset.husaOn = "";
      if (row) { b.textContent = "A"; b.title = "A Huset"; row.insertBefore(b, row.querySelector("button")); }
      else if (pause) { b.textContent = "Hus"; b.className = "husa-back"; pause.parentElement.insertBefore(b, pause); }
    }
    root.querySelectorAll("[data-husa-on]").forEach((b) => (b.onclick = () => { if (!on) { set(true); rerender(); } }));
    root.querySelectorAll("[data-husa-off]").forEach((b) => (b.onclick = () => { set(false); rerender(); }));
    root.querySelectorAll("button[data-house-variant]").forEach((b) => b.addEventListener("click", () => set(false)));   // wd2.js ritar om
  }

  window.EWHusA = { on: () => on, render, bind };
})();
