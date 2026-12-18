"""Vy A: Tesla som Model 3
Användning i behållaren:
   python3 hotpatch/wd2_vy_a_tesla.py [--dry] [--undo]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .wd2-vy-a-tesla.orig-backup, avbryter utan ändring om något ankare inte stämmer.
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
   "        }\n        const cx = sx + 16, port = `M${sx + 12} ${gy - 26}Q${sx + 10} ${gy - 8} ${sx + 18} ${gy - 18}`;\n        s += `<g class=\"n\"${pg(n)}><title>${E(n.detail || n.label)}</title><rect x=\"${sx}\" y=\"${gy - 70}\" width=\"150\" height=\"70\" fill=\"transparent\"/>\n          <rect class=\"st\" x=\"${sx}\" y=\"${gy - 46}\" width=\"12\" height=\"42\" rx=\"3\"/><circle class=\"fillm\" cx=\"${sx + 6}\" cy=\"${gy - 36}\" r=\"2\"/>\n          <path class=\"${on ? \"flow buy\" : \"cab\"}\"${on && n.w != null ? ` style=\"${dur(n.w)}\"` : \"\"} d=\"${port}\"/>\n          <g transform=\"translate(${cx} ${gy}) scale(.94) translate(-538 -330)\"><path class=\"car${on ? \" on\" : \"\"}\" d=\"M538 320L538 306Q538 300 546 298L570 294L584 280Q590 274 600 272L628 272Q640 273 648 283L656 296L664 298Q669 301 669 308L669 320L653 320A12 12 0 0 0 629 320L577 320A12 12 0 0 0 553 320Z\"/>\n          <path class=\"win\" d=\"M587 294L598 281Q601 278 606 278L626 278Q634 279 640 286L646 294Z\"/><path class=\"st\" d=\"M614 278V294\" stroke-width=\"1\"/><rect x=\"539\" y=\"302\" width=\"7\" height=\"3\" rx=\"1\" class=\"lamp\"/>\n          <circle class=\"fillm\" cx=\"565\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"565\" cy=\"320\" r=\"4.5\"/><circle class=\"fillm\" cx=\"641\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"641\" cy=\"320\" r=\"4.5\"/></g>\n          <text class=\"th\" x=\"${cx + 62}\" y=\"${gy + 22}\" text-anchor=\"middle\">${E(short(n.label, 16))}</text><text class=\"ts\" x=\"${cx + 62}\" y=\"${gy + 41}\" text-anchor=\"middle\">${E(short(n.detail || \"–\", 22))}</text></g>`;\n      });\n      if (xmas) s += `<g class=\"w2sleigh\"><g transform=\"translate(${W - 250} 14)\">\n        <g fill=\"none\" stroke=\"#BA7517\" stroke-width=\"2\" stroke-linecap=\"round\">${[92, 140].map((x, i) => `<g transform=\"translate(${x} ${8 - i * 8})\"><ellipse cx=\"20\" cy=\"20\" rx=\"14\" ry=\"7\" fill=\"#EF9F27\" fill-opacity=\".35\"/><path d=\"M30 17L36 8M10 25L2 31M14 26L8 33M30 25L38 30M26 26L33 32\"/><ellipse cx=\"39\" cy=\"7\" rx=\"5\" ry=\"3.5\" fill=\"#EF9F27\" fill-opacity=\".35\"/><path d=\"M38 4L36 -4M36 0L33 -3M41 4L43 -4M43 0L46 -3\" stroke-width=\"1.5\"/></g>`).join(\"\")}</g>\n        <circle cx=\"184\" cy=\"7\" r=\"2.5\" fill=\"#E24B4A\"/><circle cx=\"136\" cy=\"15\" r=\"2.5\" fill=\"#E24B4A\"/>\n",
   "        }\n        const cx = sx + 16, port = `M${sx + 12} ${gy - 26}Q${sx + 10} ${gy - 8} ${sx + 18} ${gy - 18}`;\n        s += `<g class=\"n\"${pg(n)}><title>${E(n.detail || n.label)}</title><rect x=\"${sx}\" y=\"${gy - 70}\" width=\"150\" height=\"70\" fill=\"transparent\"/>\n          <rect class=\"st\" x=\"${sx}\" y=\"${gy - 46}\" width=\"12\" height=\"42\" rx=\"3\"/><circle class=\"fillm\" cx=\"${sx + 6}\" cy=\"${gy - 36}\" r=\"2\"/>\n          <path class=\"${on ? \"flow buy\" : \"cab\"}\"${on && n.w != null ? ` style=\"${dur(n.w)}\"` : \"\"} d=\"${port}\"/>\n          <g transform=\"translate(${cx} ${gy}) scale(.94) translate(-538 -330)\">${/tesla|model\\s*3/i.test(n.label || \"\") ? `<path class=\"car${on ? \" on\" : \"\"}\" d=\"M540 320L540 311Q540 306.5 546 306Q567 304.5 588 302Q601 297.5 613 291Q622 288.5 634 289Q650 290.5 658 299L666 301Q669 302 669 307L669 320L654 320A12 12 0 0 0 630 320L574 320A12 12 0 0 0 550 320Z\"/>\n          <path class=\"win\" d=\"M594 300.5L613 291.8Q622 290 634 290.5Q649 292 656 299.5Z\"/><path class=\"st\" d=\"M627 290.5V300.5\" stroke-width=\"1\"/><rect x=\"539.5\" y=\"307.5\" width=\"6\" height=\"2.5\" rx=\"1\" class=\"lamp\"/><rect x=\"663\" y=\"303\" width=\"5\" height=\"2.5\" rx=\"1\" fill=\"#E24B4A\"/>\n          <circle class=\"fillm\" cx=\"562\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"562\" cy=\"320\" r=\"4.5\"/><circle class=\"fillm\" cx=\"642\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"642\" cy=\"320\" r=\"4.5\"/>` : `<path class=\"car${on ? \" on\" : \"\"}\" d=\"M538 320L538 306Q538 300 546 298L570 294L584 280Q590 274 600 272L628 272Q640 273 648 283L656 296L664 298Q669 301 669 308L669 320L653 320A12 12 0 0 0 629 320L577 320A12 12 0 0 0 553 320Z\"/>\n          <path class=\"win\" d=\"M587 294L598 281Q601 278 606 278L626 278Q634 279 640 286L646 294Z\"/><path class=\"st\" d=\"M614 278V294\" stroke-width=\"1\"/><rect x=\"539\" y=\"302\" width=\"7\" height=\"3\" rx=\"1\" class=\"lamp\"/>\n          <circle class=\"fillm\" cx=\"565\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"565\" cy=\"320\" r=\"4.5\"/><circle class=\"fillm\" cx=\"641\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"641\" cy=\"320\" r=\"4.5\"/>`}</g>\n          <text class=\"th\" x=\"${cx + 62}\" y=\"${gy + 22}\" text-anchor=\"middle\">${E(short(n.label, 16))}</text><text class=\"ts\" x=\"${cx + 62}\" y=\"${gy + 41}\" text-anchor=\"middle\">${E(short(n.detail || \"–\", 22))}</text></g>`;\n      });\n      if (xmas) s += `<g class=\"w2sleigh\"><g transform=\"translate(${W - 250} 14)\">\n        <g fill=\"none\" stroke=\"#BA7517\" stroke-width=\"2\" stroke-linecap=\"round\">${[92, 140].map((x, i) => `<g transform=\"translate(${x} ${8 - i * 8})\"><ellipse cx=\"20\" cy=\"20\" rx=\"14\" ry=\"7\" fill=\"#EF9F27\" fill-opacity=\".35\"/><path d=\"M30 17L36 8M10 25L2 31M14 26L8 33M30 25L38 30M26 26L33 32\"/><ellipse cx=\"39\" cy=\"7\" rx=\"5\" ry=\"3.5\" fill=\"#EF9F27\" fill-opacity=\".35\"/><path d=\"M38 4L36 -4M36 0L33 -3M41 4L43 -4M43 0L46 -3\" stroke-width=\"1.5\"/></g>`).join(\"\")}</g>\n        <circle cx=\"184\" cy=\"7\" r=\"2.5\" fill=\"#E24B4A\"/><circle cx=\"136\" cy=\"15\" r=\"2.5\" fill=\"#E24B4A\"/>\n"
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
    bak = p + ".wd2-vy-a-tesla.orig"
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
    if not undo and not os.path.exists(p + ".wd2-vy-a-tesla.orig"):
        open(p + ".wd2-vy-a-tesla.orig", "w", encoding="utf-8").write(read(p))
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if not dry:
    print("klart - starta om appen (docker restart)")
