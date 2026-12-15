"""Ledningsanimation följer effekten
Användning i behållaren:
   python3 hotpatch/wd2_ledning.py [--dry] [--undo]
Standard: /smartbox och /webdashboard. Andra platser: --smartbox DIR --web DIR.
Idempotent, .wd2-ledning.orig-backup, avbryter utan ändring om något ankare inte stämmer.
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
   "    const pg = (n) => (n && n.page ? ` data-page=\"${E(n.page)}\"` : \"\");\n    let s = \"\";\n    // ---- elnät: gitterstolpe + två ledningar\n    const buy = nat && nat.w != null && nat.w > 50, sell = nat && nat.w != null && nat.w < -50;\n    const wire = hot(nat) ? `flow ${sell ? \"rev sell\" : \"buy\"}` : \"wire\";\n    s += `<g class=\"n\"${pg(nat)}><rect x=\"30\" y=\"60\" width=\"100\" height=\"270\" fill=\"transparent\"/>\n      <g class=\"st\"><path d=\"M52 330L74 96M108 330L86 96M74 96H86M80 96V66M48 100H112M56 130H104\"/>\n      <path d=\"M52 330L102.4 270M108 330L57.6 270M57.6 270L96.7 210M102.4 270L63.3 210M63.3 210L91.1 150M96.7 210L68.9 150M68.9 150L86 96M91.1 150L74 96\"/>\n      <path d=\"M57.6 270H102.4M63.3 210H96.7M68.9 150H91.1\" stroke-width=\"1\"/></g>\n      <circle cx=\"112\" cy=\"100\" r=\"2.5\" class=\"fillm\"/><circle cx=\"104\" cy=\"130\" r=\"2.5\" class=\"fillm\"/></g>\n      <path class=\"${wire}\" d=\"M112 100Q150 190 220 232\"/><path class=\"${wire}\" d=\"M104 130Q150 205 220 246\"/>\n      <text class=\"th\" x=\"80\" y=\"352\" text-anchor=\"middle\">Elnät</text><text class=\"ts\" x=\"80\" y=\"371\" text-anchor=\"middle\">${nat ? E(nat.detail) : \"–\"}</text>`;\n    // ---- tak, solpaneler (lutar åt vänster) och sol\n    s += `<path class=\"st\" d=\"M200 200L370 115L540 200\" stroke-width=\"2.2\"/>`;\n    if (sol && sol.w != null) {\n      const P = (t) => [200 + 170 * t, 200 - 85 * t], o = [-5.8, -11.6];\n",
   "    const pg = (n) => (n && n.page ? ` data-page=\"${E(n.page)}\"` : \"\");\n    let s = \"\";\n    // ---- elnät: gitterstolpe + två ledningar\n    const buy = nat && nat.w != null && nat.w > 50, sell = nat && nat.w != null && nat.w < -50;\n    const wire = hot(nat) ? `flow ${sell ? \"rev sell\" : \"buy\"}` : \"wire\";\n    // mer effekt = snabbare rörelse: ~2,1 s per streck vid 50 W, ~1,1 s vid 1,5 kW, ~0,5 s vid 5 kW, lägst 0,3 s\n    const wsty = hot(nat) && nat.w != null ? ` style=\"animation-duration:${Math.max(0.3, 2.2 / (1 + Math.abs(nat.w) / 1500)).toFixed(2)}s\"` : \"\";\n    s += `<g class=\"n\"${pg(nat)}><rect x=\"30\" y=\"60\" width=\"100\" height=\"270\" fill=\"transparent\"/>\n      <g class=\"st\"><path d=\"M52 330L74 96M108 330L86 96M74 96H86M80 96V66M48 100H112M56 130H104\"/>\n      <path d=\"M52 330L102.4 270M108 330L57.6 270M57.6 270L96.7 210M102.4 270L63.3 210M63.3 210L91.1 150M96.7 210L68.9 150M68.9 150L86 96M91.1 150L74 96\"/>\n      <path d=\"M57.6 270H102.4M63.3 210H96.7M68.9 150H91.1\" stroke-width=\"1\"/></g>\n      <circle cx=\"112\" cy=\"100\" r=\"2.5\" class=\"fillm\"/><circle cx=\"104\" cy=\"130\" r=\"2.5\" class=\"fillm\"/></g>\n      <path class=\"${wire}\"${wsty} d=\"M112 100Q150 190 220 232\"/><path class=\"${wire}\"${wsty} d=\"M104 130Q150 205 220 246\"/>\n      <text class=\"th\" x=\"80\" y=\"352\" text-anchor=\"middle\">Elnät</text><text class=\"ts\" x=\"80\" y=\"371\" text-anchor=\"middle\">${nat ? E(nat.detail) : \"–\"}</text>`;\n    // ---- tak, solpaneler (lutar åt vänster) och sol\n    s += `<path class=\"st\" d=\"M200 200L370 115L540 200\" stroke-width=\"2.2\"/>`;\n    if (sol && sol.w != null) {\n      const P = (t) => [200 + 170 * t, 200 - 85 * t], o = [-5.8, -11.6];\n"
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
    bak = p + ".wd2-ledning.orig"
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
    if not undo and not os.path.exists(p + ".wd2-ledning.orig"):
        open(p + ".wd2-ledning.orig", "w", encoding="utf-8").write(read(p))
    open(p, "w", encoding="utf-8").write(s)
    print("ändrad:", p)
if not dry:
    print("klart - starta om appen (docker restart)")
