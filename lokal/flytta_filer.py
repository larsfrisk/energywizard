"""Kopierar EnergyWizards data från en app till en annan. Körs av flytta.sh i en behållare utan nät.

  flytta_filer.py kontroll <gamla /config> <gamla /data> <nya /config> <nya /data>
  flytta_filer.py kopiera  <samma>

Källan läses bara. Allt kopieras först till mappen .flytt hos målet, jämförs med källan och flyttas
på plats sist, så ett avbrott lämnar aldrig en halv databas där appen letar.
"""
import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

SKIP_DATA = {"options.json"}               # appens egna val, skrivs av Supervisor
STAGE = ".flytt"
SETTINGS = "energywizard.json"
# Kopplingen till originalets servrar följer inte med. Allt annat i filen gör det.
DROP_KEYS = {"telemetry_id", "portal_signup", "premium_admin", "news_signup", "update_notified",
             "android_update_notified", "ha_support"}
DROP_PREFIXES = ("planner_", "genomlysning_")


def stop(msg):
    print("STOPP: " + msg)
    raise SystemExit(1)


def listing(root: Path, skip=()):
    """{relativ sökväg: storlek eller typ} för allt under root."""
    out = {}
    for base, dirs, files in os.walk(root):
        rel = Path(base).relative_to(root)
        if rel == Path("."):
            dirs[:] = [d for d in dirs if d not in skip and d != STAGE]
            files = [f for f in files if f not in skip]
        for d in dirs:
            out[str(rel / d) + "/"] = "mapp"
        for f in files:
            p = Path(base) / f
            st = p.lstat()
            if stat.S_ISREG(st.st_mode):
                out[str(rel / f)] = st.st_size
            elif stat.S_ISLNK(st.st_mode):
                out[str(rel / f)] = "länk:" + os.readlink(p)
    return out


def total(items):
    return sum(v for v in items.values() if isinstance(v, int))


def digest(p: Path):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def load_settings(p: Path):
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        stop(f"{SETTINGS} går inte att läsa ({type(e).__name__}).")
    if not isinstance(d, dict):
        stop(f"{SETTINGS} har fel innehåll.")
    return d


def check(old_cfg, old_data, new_cfg, new_data):
    if not (old_cfg / "pgdata" / "PG_VERSION").is_file():
        stop("hittar ingen databas i den gamla appen.")
    if not (old_cfg / "house_config.yaml").is_file():
        stop("hittar ingen house_config.yaml i den gamla appen.")
    for d in (new_cfg, new_data):
        if not d.is_dir():
            stop("den nya appens mapp saknas. Installera appen först.")
    if (new_cfg / "pgdata").exists() or (new_data / SETTINGS).exists():
        stop("den nya appen har redan data. Ingenting skrivs över.")
    a, b = listing(old_cfg), listing(old_data, SKIP_DATA)
    need = total(a) + total(b)
    free = shutil.disk_usage(new_cfg).free
    pg = (old_cfg / "pgdata" / "PG_VERSION").read_text().strip()
    saved = load_settings(old_data / SETTINGS)
    print(f"Databas: PostgreSQL {pg}")
    print(f"Att kopiera: {len(a) + len(b)} filer och mappar, {need / 1e9:.2f} GB")
    print(f"Ledigt: {free / 1e9:.1f} GB")
    print("Molnnyckel i den gamla appen: " + ("ja, följer inte med" if saved.get("planner_token") else "nej"))
    if free < need * 1.2 + 2e9:
        stop("för lite ledigt utrymme (kopian plus 2 GB marginal krävs).")
    return a, b


def copy_tree(src: Path, dst: Path, skip=()):
    stage = dst / STAGE
    if stage.exists():
        shutil.rmtree(stage)               # rest av ett avbrutet försök, aldrig appens egna filer
    stage.mkdir()
    names = [p for p in sorted(src.iterdir()) if p.name not in skip and p.name != STAGE]
    if names:
        subprocess.run(["cp", "-a", "--", *map(str, names), str(stage)], check=True)
    want, got = listing(src, skip), listing(stage)
    if want != got:
        diff = [k for k in want.keys() | got.keys() if want.get(k) != got.get(k)]
        stop(f"kopian stämmer inte: {len(diff)} skillnader, första: {sorted(diff)[0]}")
    for k, v in want.items():
        if isinstance(v, int) and digest(src / k) != digest(stage / k):
            stop(f"kopian av {k} har fel innehåll.")
    return stage


def clean_settings(p: Path):
    d = load_settings(p)
    dropped = [k for k in d if k in DROP_KEYS or k.startswith(DROP_PREFIXES)]
    for k in dropped:
        del d[k]
    d["shadow_mode"] = True                # räknar men styr inte förrän ägaren slår på det
    st = p.stat()
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(p, stat.S_IMODE(st.st_mode))
    return len(dropped)


def put_in_place(stage: Path, dst: Path):
    for p in sorted(stage.iterdir()):
        target = dst / p.name
        if target.exists():
            stop(f"{p.name} finns redan i den nya appen. Ingenting skrivs över.")
        os.rename(p, target)
    stage.rmdir()


def copy(old_cfg, old_data, new_cfg, new_data):
    check(old_cfg, old_data, new_cfg, new_data)
    print("Kopierar och kontrollerar, det kan ta flera minuter ...")
    s_cfg = copy_tree(old_cfg, new_cfg)
    s_data = copy_tree(old_data, new_data, SKIP_DATA)
    for p in s_data.glob(".*.telemetry_id"):
        p.unlink()
    n = clean_settings(s_data / SETTINGS)
    os.sync()
    put_in_place(s_data, new_data)
    put_in_place(s_cfg, new_cfg)
    os.sync()
    print(f"Klart. Databas, historik och inställningar är kopierade och kontrollerade. {n} kopplingar till originalets servrar togs bort.")


if __name__ == "__main__":
    if len(sys.argv) != 6 or sys.argv[1] not in ("kontroll", "kopiera"):
        stop("fel argument.")
    paths = [Path(a) for a in sys.argv[2:]]
    (check if sys.argv[1] == "kontroll" else copy)(*paths)
