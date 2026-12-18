"""Vy A: Model 3 v3
Användning i behållaren:
   python3 hotpatch/wd2_vy_a_tesla3.py [--dry] [--undo]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .wd2-vy-a-tesla3.orig-backup, avbryter utan ändring om något ankare inte stämmer.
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
   "        }\n        const cx = sx + 16, port = `M${sx + 12} ${gy - 26}Q${sx + 10} ${gy - 8} ${sx + 18} ${gy - 18}`;\n        s += `<g class=\"n\"${pg(n)}><title>${E(n.detail || n.label)}</title><rect x=\"${sx}\" y=\"${gy - 70}\" width=\"150\" height=\"70\" fill=\"transparent\"/>\n          <rect class=\"st\" x=\"${sx}\" y=\"${gy - 46}\" width=\"12\" height=\"42\" rx=\"3\"/><circle class=\"fillm\" cx=\"${sx + 6}\" cy=\"${gy - 36}\" r=\"2\"/>\n          <path class=\"${on ? \"flow buy\" : \"cab\"}\"${on && n.w != null ? ` style=\"${dur(n.w)}\"` : \"\"} d=\"${port}\"/>\n          <g transform=\"translate(${cx} ${gy}) scale(.94) translate(-538 -330)\">${/tesla|model\\s*3/i.test(n.label || \"\") ? `<path class=\"car${on ? \" on\" : \"\"}\" d=\"M538 320L538 313Q538 310.4 541 309.8Q544 309 547 308.4Q557 307 566 305.6Q576 298 585.5 291.2Q593 288.7 602 289Q617 289.3 630 292.3Q645 296 656.5 301.5L667 302.2Q669 302.4 669 306L669 320L654 320A12 12 0 0 0 630 320L574 320A12 12 0 0 0 550 320Z\"/>\n          <path class=\"win\" d=\"M572 301L586.5 292.2Q594 290.2 602 290.4Q616 290.6 628 293.6Q642 297 654 301Z\"/><path class=\"st\" d=\"M606 290.3V301\" stroke-width=\"1\"/><rect x=\"539.5\" y=\"308.4\" width=\"7\" height=\"2\" rx=\"1\" class=\"lamp\"/><rect x=\"664\" y=\"302.8\" width=\"5\" height=\"2.3\" rx=\"1\" fill=\"#E24B4A\"/>\n          <circle class=\"fillm\" cx=\"562\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"562\" cy=\"320\" r=\"4.5\"/><circle class=\"fillm\" cx=\"642\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"642\" cy=\"320\" r=\"4.5\"/>` : `<path class=\"car${on ? \" on\" : \"\"}\" d=\"M538 320L538 306Q538 300 546 298L570 294L584 280Q590 274 600 272L628 272Q640 273 648 283L656 296L664 298Q669 301 669 308L669 320L653 320A12 12 0 0 0 629 320L577 320A12 12 0 0 0 553 320Z\"/>\n          <path class=\"win\" d=\"M587 294L598 281Q601 278 606 278L626 278Q634 279 640 286L646 294Z\"/><path class=\"st\" d=\"M614 278V294\" stroke-width=\"1\"/><rect x=\"539\" y=\"302\" width=\"7\" height=\"3\" rx=\"1\" class=\"lamp\"/>\n          <circle class=\"fillm\" cx=\"565\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"565\" cy=\"320\" r=\"4.5\"/><circle class=\"fillm\" cx=\"641\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"641\" cy=\"320\" r=\"4.5\"/>`}</g>\n          <text class=\"th\" x=\"${cx + 62}\" y=\"${gy + 22}\" text-anchor=\"middle\">${E(short(n.label, 16))}</text><text class=\"ts\" x=\"${cx + 62}\" y=\"${gy + 41}\" text-anchor=\"middle\">${E(short(n.detail || \"–\", 22))}</text></g>`;\n      });\n      if (xmas) s += `<g class=\"w2sleigh\"><g transform=\"translate(${W - 250} 14)\">\n",
   "        }\n        const cx = sx + 16, port = `M${sx + 12} ${gy - 26}Q${sx + 10} ${gy - 8} ${sx + 18} ${gy - 18}`;\n        s += `<g class=\"n\"${pg(n)}><title>${E(n.detail || n.label)}</title><rect x=\"${sx}\" y=\"${gy - 70}\" width=\"150\" height=\"70\" fill=\"transparent\"/>\n          <rect class=\"st\" x=\"${sx}\" y=\"${gy - 46}\" width=\"12\" height=\"42\" rx=\"3\"/><circle class=\"fillm\" cx=\"${sx + 6}\" cy=\"${gy - 36}\" r=\"2\"/>\n          <path class=\"${on ? \"flow buy\" : \"cab\"}\"${on && n.w != null ? ` style=\"${dur(n.w)}\"` : \"\"} d=\"${port}\"/>\n          <g transform=\"translate(${cx} ${gy}) scale(.94) translate(-538 -330)\">${/tesla|model\\s*3/i.test(n.label || \"\") ? `<path class=\"car${on ? \" on\" : \"\"}\" d=\"M541.5 324.6C541 324 539.1 322.5 538.6 321.3C538 320 538 318.6 538 317.2C538 315.8 538 313.9 538.7 312.8C539.5 311.7 540.4 311.4 542.4 310.6C544.4 309.7 547.8 308.5 550.7 307.6C553.6 306.8 556.8 306 559.8 305.4C562.9 304.8 566.4 304.3 569 303.9C571.6 303.5 574.4 303.2 575.4 303C576.2 302.5 577.9 301.2 580 299.8C582.2 298.4 585.5 296 588.3 294.7C591 293.4 593.6 292.8 596.5 292C599.4 291.3 602.6 290.7 605.7 290.3C608.8 289.8 611.8 289.6 614.9 289.5C617.9 289.3 621 289.3 624 289.5C627.1 289.8 630.2 290.3 633.2 290.9C636.3 291.6 639.3 292.5 642.4 293.4C645.5 294.3 648.5 295.5 651.6 296.5C654.6 297.5 658.5 298.7 660.7 299.3C663 299.9 664.2 300 664.9 300.2L666.4 300C666.7 300.3 667.7 300.7 668.1 301.7C668.4 302.6 668.5 304.1 668.6 305.9C668.8 307.6 669 309.7 669 312.1C669 314.5 668.9 318.6 668.7 320.4C668.5 322.2 667.9 322.4 667.7 322.8L665.1 323.9L655.8 325A11.5 11.5 0 1 0 634.8 325L569.7 325A11.5 11.5 0 1 0 548.7 325L547.4 324.8Q544.2 324.8 541.5 324.6Z\"/><path class=\"win\" d=\"M580.4 301.5L591 294.4Q596.5 292.3 611.8 291.4L609 301.4Z\"/><path class=\"win\" d=\"M614.7 291.6Q625 291.5 637.8 293.6L647.4 297.2L641.5 300L611.6 301.3Z\"/><path class=\"st\" d=\"M575.6 305.5Q576.2 313.9 575.9 322.2M613.4 301.5L609.2 302.2Q610.1 312.1 609.9 321.7M641.9 302.6Q638.7 312.1 628.6 321.5M635.5 293.3L632.3 300.5\" stroke-width=\".8\" opacity=\".45\"/><path class=\"st\" d=\"M582.3 318.3Q603.9 317.4 625.9 317.8\" stroke-width=\".8\" opacity=\".4\"/><path class=\"st\" d=\"M602 305.7h5.5M631.8 304.3h5.5\" stroke-width=\"1.1\"/><path class=\"car\" d=\"M581.4 301.8Q581.9 299.8 585.1 299.5Q587.4 299.5 587.6 301.1L587.2 302.4L582.3 302.6Z\" stroke-width=\"1\"/><path class=\"lamp\" d=\"M541.5 311.4Q546.1 309.2 549.7 309.4L548.8 310.8Q545.2 310.8 541.5 312.3Z\"/><path d=\"M664.2 302.4L666.5 302.8L666.8 305.9L664.9 305.5Z\" fill=\"#E24B4A\"/><circle class=\"fillm\" cx=\"559.2\" cy=\"320.4\" r=\"9.9\"/><circle class=\"hub\" cx=\"559.2\" cy=\"320.4\" r=\"6.2\"/><path class=\"st\" d=\"M559.2 320.4l5.4 0M559.2 320.4l2.7 4.7M559.2 320.4l-2.7 4.7M559.2 320.4l-5.4 0M559.2 320.4l-2.7 -4.7M559.2 320.4l2.7 -4.7\" stroke-width=\"1\"/><circle class=\"fillm\" cx=\"559.2\" cy=\"320.4\" r=\"1.6\"/><circle class=\"fillm\" cx=\"645.3\" cy=\"320.4\" r=\"9.9\"/><circle class=\"hub\" cx=\"645.3\" cy=\"320.4\" r=\"6.2\"/><path class=\"st\" d=\"M645.3 320.4l5.4 0M645.3 320.4l2.7 4.7M645.3 320.4l-2.7 4.7M645.3 320.4l-5.4 0M645.3 320.4l-2.7 -4.7M645.3 320.4l2.7 -4.7\" stroke-width=\"1\"/><circle class=\"fillm\" cx=\"645.3\" cy=\"320.4\" r=\"1.6\"/>` : `<path class=\"car${on ? \" on\" : \"\"}\" d=\"M538 320L538 306Q538 300 546 298L570 294L584 280Q590 274 600 272L628 272Q640 273 648 283L656 296L664 298Q669 301 669 308L669 320L653 320A12 12 0 0 0 629 320L577 320A12 12 0 0 0 553 320Z\"/>\n          <path class=\"win\" d=\"M587 294L598 281Q601 278 606 278L626 278Q634 279 640 286L646 294Z\"/><path class=\"st\" d=\"M614 278V294\" stroke-width=\"1\"/><rect x=\"539\" y=\"302\" width=\"7\" height=\"3\" rx=\"1\" class=\"lamp\"/>\n          <circle class=\"fillm\" cx=\"565\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"565\" cy=\"320\" r=\"4.5\"/><circle class=\"fillm\" cx=\"641\" cy=\"320\" r=\"10\"/><circle class=\"hub\" cx=\"641\" cy=\"320\" r=\"4.5\"/>`}</g>\n          <text class=\"th\" x=\"${cx + 62}\" y=\"${gy + 22}\" text-anchor=\"middle\">${E(short(n.label, 16))}</text><text class=\"ts\" x=\"${cx + 62}\" y=\"${gy + 41}\" text-anchor=\"middle\">${E(short(n.detail || \"–\", 22))}</text></g>`;\n      });\n      if (xmas) s += `<g class=\"w2sleigh\"><g transform=\"translate(${W - 250} 14)\">\n"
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
    bak = p + ".wd2-vy-a-tesla3.orig"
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
    if not undo and not os.path.exists(p + ".wd2-vy-a-tesla3.orig"):
        open(p + ".wd2-vy-a-tesla3.orig", "w", encoding="utf-8").write(read(p))
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if not dry:
    print("klart - starta om appen (docker restart)")
