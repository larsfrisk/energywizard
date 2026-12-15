"""Tomten på julafton + kabelhastighet
Användning i behållaren:
   python3 hotpatch/wd2_tomte_kabel.py [--dry] [--undo]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .wd2-tomte-kabel.orig-backup, avbryter utan ändring om något ankare inte stämmer.
Starta om appen efteråt (docker restart). Patchen försvinner när appen byggs om från officiell image."""
import json, os, sys

args = sys.argv[1:]
def opt(name, default):
    return args[args.index(name) + 1] if name in args else default
dry, undo = "--dry" in args, "--undo" in args
SB, WEB = opt("--smartbox", "/smartbox"), opt("--web", "/webdashboard")

JOBS = {
 "webdashboard/static/wd2/wd2.js": [
  [
   "    const pump = by(\"varmepump\");\n    const mI = pump && /inne ([\\d.,]+) °C/.exec(pump.detail || \"\");\n    const indoor = mI ? parseFloat(mI[1].replace(\",\", \".\")) : d && d.indoor_temp;\n    const inner = [by(\"batteri\"), pump, by(\"varmvatten\")].filter(Boolean);\n    if (indoor != null && !isNaN(indoor)) inner.push({ key: \"inne\", label: \"Inne\", w: null, active: false, page: \"\", indoor });\n    const W = Math.max(560, 535 + cars.length * 170 + (spa ? 150 : 0) + 15);\n    const hot = (n) => !!(n && n.active);\n    const pg = (n) => (n && n.page ? ` data-page=\"${E(n.page)}\"` : \"\");\n    let s = \"\";\n    // ---- elnät: gitterstolpe + två ledningar\n    const buy = nat && nat.w != null && nat.w > 50, sell = nat && nat.w != null && nat.w < -50;\n",
   "    const pump = by(\"varmepump\");\n    const mI = pump && /inne ([\\d.,]+) °C/.exec(pump.detail || \"\");\n    const indoor = mI ? parseFloat(mI[1].replace(\",\", \".\")) : d && d.indoor_temp;\n    const inner = [by(\"batteri\"), pump, by(\"varmvatten\")].filter(Boolean);\n    if (indoor != null && !isNaN(indoor)) inner.push({ key: \"inne\", label: \"Inne\", w: null, active: false, page: \"\", indoor });\n    const xmas = (() => { try {   // julafton i svensk tid\n      const q = Object.fromEntries(new Intl.DateTimeFormat(\"en-GB\", { timeZone: \"Europe/Stockholm\", month: \"numeric\", day: \"numeric\" }).formatToParts(new Date()).map((x) => [x.type, x.value]));\n      return q.month === \"12\" && q.day === \"24\";\n    } catch (e) { return false; } })();\n    const W = Math.max(xmas ? 650 : 560, 535 + cars.length * 170 + (spa ? 150 : 0) + 15);\n    const hot = (n) => !!(n && n.active);\n    const pg = (n) => (n && n.page ? ` data-page=\"${E(n.page)}\"` : \"\");\n    let s = \"\";\n    // ---- elnät: gitterstolpe + två ledningar\n    const buy = nat && nat.w != null && nat.w > 50, sell = nat && nat.w != null && nat.w < -50;\n"
  ],
  [
   "    // ---- bilar utomhus: en laddstolpe och en bil per laddbox\n    cars.forEach((n, i) => {\n      const sx = 535 + i * 170, cx = sx + 30, dx = cx - 538, on = hot(n);\n      s += `<g class=\"n\"${pg(n)}><title>${E(n.detail || n.label)}</title><rect x=\"${sx}\" y=\"262\" width=\"${165}\" height=\"70\" fill=\"transparent\"/>\n        <rect class=\"st\" x=\"${sx}\" y=\"284\" width=\"12\" height=\"42\" rx=\"3\"/><circle class=\"fillm\" cx=\"${sx + 6}\" cy=\"294\" r=\"2\"/>\n        <path class=\"${on ? \"flow buy\" : \"cab\"}\" d=\"M${sx + 12} 304Q${sx + 20} 318 ${sx + 33} 309\"/>\n        <g transform=\"translate(${dx} 0)\"><path class=\"car${on ? \" on\" : \"\"}\" d=\"M538 320L538 306Q538 300 546 298L570 294L584 280Q590 274 600 272L628 272Q640 273 648 283L656 296L664 298Q669 301 669 308L669 320L653 320A12 12 0 0 0 629 320L577 320A12 12 0 0 0 553 320Z\"/>\n        <path class=\"win\" d=\"M587 294L598 281Q601 278 606 278L626 278Q634 279 640 286L646 294Z\"/><path class=\"st\" d=\"M614 278V294\" stroke-width=\"1\"/>\n        <rect x=\"539\" y=\"302\" width=\"7\" height=\"3\" rx=\"1\" class=\"lamp\"/>\n        <circle class=\"fillm\" cx=\"565\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"565\" cy=\"320\" r=\"4.5\"/><circle class=\"fillm\" cx=\"641\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"641\" cy=\"320\" r=\"4.5\"/></g>\n        <text class=\"th\" x=\"${cx + 65}\" y=\"352\" text-anchor=\"middle\">${E(n.label)}</text><text class=\"ts\" x=\"${cx + 65}\" y=\"371\" text-anchor=\"middle\">${E(n.detail || \"–\")}</text></g>`;\n",
   "    // ---- bilar utomhus: en laddstolpe och en bil per laddbox\n    cars.forEach((n, i) => {\n      const sx = 535 + i * 170, cx = sx + 30, dx = cx - 538, on = hot(n);\n      s += `<g class=\"n\"${pg(n)}><title>${E(n.detail || n.label)}</title><rect x=\"${sx}\" y=\"262\" width=\"${165}\" height=\"70\" fill=\"transparent\"/>\n        <rect class=\"st\" x=\"${sx}\" y=\"284\" width=\"12\" height=\"42\" rx=\"3\"/><circle class=\"fillm\" cx=\"${sx + 6}\" cy=\"294\" r=\"2\"/>\n        <path class=\"${on ? \"flow buy\" : \"cab\"}\"${on && n.w != null ? ` style=\"animation-duration:${Math.max(0.3, 2.2 / (1 + Math.abs(n.w) / 1500)).toFixed(2)}s\"` : \"\"} d=\"M${sx + 12} 304Q${sx + 20} 318 ${sx + 33} 309\"/>\n        <g transform=\"translate(${dx} 0)\"><path class=\"car${on ? \" on\" : \"\"}\" d=\"M538 320L538 306Q538 300 546 298L570 294L584 280Q590 274 600 272L628 272Q640 273 648 283L656 296L664 298Q669 301 669 308L669 320L653 320A12 12 0 0 0 629 320L577 320A12 12 0 0 0 553 320Z\"/>\n        <path class=\"win\" d=\"M587 294L598 281Q601 278 606 278L626 278Q634 279 640 286L646 294Z\"/><path class=\"st\" d=\"M614 278V294\" stroke-width=\"1\"/>\n        <rect x=\"539\" y=\"302\" width=\"7\" height=\"3\" rx=\"1\" class=\"lamp\"/>\n        <circle class=\"fillm\" cx=\"565\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"565\" cy=\"320\" r=\"4.5\"/><circle class=\"fillm\" cx=\"641\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"641\" cy=\"320\" r=\"4.5\"/></g>\n        <text class=\"th\" x=\"${cx + 65}\" y=\"352\" text-anchor=\"middle\">${E(n.label)}</text><text class=\"ts\" x=\"${cx + 65}\" y=\"371\" text-anchor=\"middle\">${E(n.detail || \"–\")}</text></g>`;\n"
  ],
  [
   "        <rect class=\"tub${on ? \" on\" : \"\"}\" x=\"${sx + 10}\" y=\"296\" width=\"120\" height=\"34\" rx=\"10\"/><ellipse class=\"water${on ? \" on\" : \"\"}\" cx=\"${cxm}\" cy=\"296\" rx=\"56\" ry=\"7\"/>\n        <circle class=\"fillm\" cx=\"${sx + 38}\" cy=\"314\" r=\"2.5\"/><circle class=\"fillm\" cx=\"${cxm}\" cy=\"314\" r=\"2.5\"/><circle class=\"fillm\" cx=\"${sx + 102}\" cy=\"314\" r=\"2.5\"/>\n        ${on ? [-24, 0, 24].map((o, k) => `<path class=\"steam\" style=\"animation-delay:${k * 0.5}s\" d=\"M${cxm + o} 286q-5-6 0-12t0-12\"/>`).join(\"\") : \"\"}\n        <text class=\"th\" x=\"${cxm}\" y=\"352\" text-anchor=\"middle\">${E(spa.label)}</text><text class=\"ts\" x=\"${cxm}\" y=\"371\" text-anchor=\"middle\">${E(spa.detail || \"–\")}</text></g>`;\n    }\n    const chips = nodes.filter((n) => n.key !== \"hus\").map((n) => `<span class=\"w2-chip${n.active ? \" on\" : \"\"}\"><b>${E(n.label)}</b> ${E(n.detail || \"–\")}</span>`).join(\"\");\n    return `<svg class=\"w2-house\" viewBox=\"0 0 ${W} 392\" style=\"max-width:${Math.round(W * 1.25)}px\" role=\"img\" aria-label=\"Husets energiflöde\"><line class=\"st\" x1=\"20\" y1=\"330\" x2=\"${W - 10}\" y2=\"330\" stroke-width=\"1\" opacity=\".5\"/>${s}</svg><div class=\"w2-chips\">${chips}</div>`;\n  }\n\n  function bindHouse() {\n",
   "        <rect class=\"tub${on ? \" on\" : \"\"}\" x=\"${sx + 10}\" y=\"296\" width=\"120\" height=\"34\" rx=\"10\"/><ellipse class=\"water${on ? \" on\" : \"\"}\" cx=\"${cxm}\" cy=\"296\" rx=\"56\" ry=\"7\"/>\n        <circle class=\"fillm\" cx=\"${sx + 38}\" cy=\"314\" r=\"2.5\"/><circle class=\"fillm\" cx=\"${cxm}\" cy=\"314\" r=\"2.5\"/><circle class=\"fillm\" cx=\"${sx + 102}\" cy=\"314\" r=\"2.5\"/>\n        ${on ? [-24, 0, 24].map((o, k) => `<path class=\"steam\" style=\"animation-delay:${k * 0.5}s\" d=\"M${cxm + o} 286q-5-6 0-12t0-12\"/>`).join(\"\") : \"\"}\n        <text class=\"th\" x=\"${cxm}\" y=\"352\" text-anchor=\"middle\">${E(spa.label)}</text><text class=\"ts\" x=\"${cxm}\" y=\"371\" text-anchor=\"middle\">${E(spa.detail || \"–\")}</text></g>`;\n    }\n    if (xmas) s += `<g class=\"w2sleigh\"><g transform=\"translate(${W - 250} 22)\">\n        <g fill=\"none\" stroke=\"#BA7517\" stroke-width=\"2\" stroke-linecap=\"round\">\n        ${[92, 140].map((x, i) => `<g transform=\"translate(${x} ${8 - i * 8})\"><ellipse cx=\"20\" cy=\"20\" rx=\"14\" ry=\"7\" fill=\"#EF9F27\" fill-opacity=\".35\"/><path d=\"M30 17L36 8M10 25L2 31M14 26L8 33M30 25L38 30M26 26L33 32\"/><ellipse cx=\"39\" cy=\"7\" rx=\"5\" ry=\"3.5\" fill=\"#EF9F27\" fill-opacity=\".35\"/><path d=\"M38 4L36 -4M36 0L33 -3M41 4L43 -4M43 0L46 -3\" stroke-width=\"1.5\"/></g>`).join(\"\")}</g>\n        <circle cx=\"184\" cy=\"7\" r=\"2.5\" fill=\"#E24B4A\"/><circle cx=\"136\" cy=\"15\" r=\"2.5\" fill=\"#E24B4A\"/>\n        <path d=\"M62 32L96 32M96 32L136 28\" stroke=\"var(--mut)\" stroke-width=\"1\" fill=\"none\" opacity=\".6\"/>\n        <path d=\"M4 26L58 26L52 42L12 42Z\" fill=\"#E24B4A\" stroke=\"#A32D2D\" stroke-width=\"1.5\" stroke-linejoin=\"round\"/>\n        <path d=\"M0 48H64Q70 48 68 40M14 42V48M48 42V48\" fill=\"none\" stroke=\"var(--mut)\" stroke-width=\"2\" stroke-linecap=\"round\"/>\n        <rect x=\"24\" y=\"19\" width=\"18\" height=\"9\" rx=\"2\" fill=\"#E24B4A\"/><circle cx=\"33\" cy=\"14\" r=\"5\" fill=\"#F7C1C1\"/><path d=\"M27 12L33 1L39 12Z\" fill=\"#E24B4A\"/><circle cx=\"33\" cy=\"1\" r=\"2\" fill=\"#fff\" stroke=\"var(--mut)\" stroke-width=\".5\"/><rect x=\"22\" y=\"22\" width=\"22\" height=\"3\" rx=\"1.5\" fill=\"#fff\"/>\n      </g></g>`;\n    const chips = nodes.filter((n) => n.key !== \"hus\").map((n) => `<span class=\"w2-chip${n.active ? \" on\" : \"\"}\"><b>${E(n.label)}</b> ${E(n.detail || \"–\")}</span>`).join(\"\");\n    return `<svg class=\"w2-house\" viewBox=\"0 0 ${W} 392\" style=\"max-width:${Math.round(W * 1.25)}px\" role=\"img\" aria-label=\"Husets energiflöde\"><line class=\"st\" x1=\"20\" y1=\"330\" x2=\"${W - 10}\" y2=\"330\" stroke-width=\"1\" opacity=\".5\"/>${s}</svg><div class=\"w2-chips\">${chips}</div>`;\n  }\n\n  function bindHouse() {\n"
  ]
 ],
 "webdashboard/static/wd2/wd2.css": [
  [
   ".w2-house .w2spin { animation:w2spin 2.5s linear infinite; }\n@keyframes w2dash { to { stroke-dashoffset:-12; } }\n@keyframes w2spin { to { transform:rotate(360deg); } }\n@keyframes w2steam { 0%,100% { opacity:.15; } 50% { opacity:.7; } }\n@media (prefers-reduced-motion: reduce) { .w2-house .flow, .w2-house .w2spin, .w2-house .steam { animation:none; } }\n.w2-chips { display:none; flex-wrap:wrap; gap:6px; margin-top:10px; }\n.w2-chip { font-size:.8rem; padding:4px 9px; border-radius:999px; border:1px solid var(--line); color:var(--mut); }\n.w2-chip.on { border-color:var(--acc); color:var(--txt); }\nhtml.w2m .w2-chips { display:flex; }\n#flowslot .flow-graphic { display:none; }\n",
   ".w2-house .w2spin { animation:w2spin 2.5s linear infinite; }\n@keyframes w2dash { to { stroke-dashoffset:-12; } }\n@keyframes w2spin { to { transform:rotate(360deg); } }\n@keyframes w2steam { 0%,100% { opacity:.15; } 50% { opacity:.7; } }\n@media (prefers-reduced-motion: reduce) { .w2-house .flow, .w2-house .w2spin, .w2-house .steam { animation:none; } }\n.w2-house .w2sleigh { animation:w2glide 7s ease-in-out infinite; }\n@keyframes w2glide { 0%,100% { transform:translate(0,6px); } 50% { transform:translate(-26px,-6px); } }\n@media (prefers-reduced-motion: reduce) { .w2-house .w2sleigh { animation:none; } }\n.w2-chips { display:none; flex-wrap:wrap; gap:6px; margin-top:10px; }\n.w2-chip { font-size:.8rem; padding:4px 9px; border-radius:999px; border:1px solid var(--line); color:var(--mut); }\n.w2-chip.on { border-color:var(--acc); color:var(--txt); }\nhtml.w2m .w2-chips { display:flex; }\n#flowslot .flow-graphic { display:none; }\n"
  ]
 ]
}
NEW = {}

def target(rel):
    return os.path.join(SB, rel[len("smartbox/"):]) if rel.startswith("smartbox/") else os.path.join(WEB, rel[len("webdashboard/"):])

def read(p):
    return open(p, encoding="utf-8").read()

plan = {}
for rel, content in NEW.items():
    p = target(rel)
    if undo:
        if os.path.exists(p) and not dry:
            os.remove(p); print("borttagen:", p)
        continue
    if dry:
        print("torrkörning ok (ny fil):", p)
    else:
        open(p, "w", encoding="utf-8").write(content); print("skriven:", p)
for rel, reps in JOBS.items():
    p = target(rel)
    bak = p + ".wd2-tomte-kabel.orig"
    if undo:
        if os.path.exists(bak):
            plan[p] = read(bak)
        continue
    s = read(p)
    if all(new in s for _, new in reps):
        print(rel, ": redan patchad")
        continue
    if os.path.exists(bak):
        s = read(bak)
    for old, new in reps:
        if s.count(old) != 1:
            sys.exit(f"{rel}: ankaret finns {s.count(old)} gånger - din version avviker, inget ändrat")
        s = s.replace(old, new)
    plan[p] = s
for p, s in plan.items():
    if dry:
        print("torrkörning ok:", p)
        continue
    if not undo and not os.path.exists(p + ".wd2-tomte-kabel.orig"):
        open(p + ".wd2-tomte-kabel.orig", "w", encoding="utf-8").write(read(p))
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if not dry:
    print("klart - starta om appen (docker restart)")
