"""Skriver stable-pekaren i docs/data/channels.json (steg 7b av uppdelningen). Används av workflowen promote-stable.

    python scripts/set_stable_pointer.py <app_version> <sha> [fil]

app_version är bildens APP_VERSION ("1.<körningsnummer>"), sha är den byggda commiten. Pekaren går bara framåt eller står still om inte
--allow-older anges: att råka flytta stable bakåt till en äldre version ska vara ett medvetet val. Skriver aldrig en halv fil."""
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone

DEFAULT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "docs", "data", "channels.json")


def set_pointer(path, app_version, sha, allow_older=False, now=None):
    if not re.fullmatch(r"1\.\d+", app_version or ""):
        raise ValueError(f"app_version ska vara 1.<tal>, fick {app_version!r}")
    if not re.fullmatch(r"[0-9a-f]{40}", sha or ""):
        raise ValueError("sha ska vara hela commit-hashen (40 tecken)")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        data = {}
    cur = (data.get("stable") or {}).get("app_version") if isinstance(data.get("stable"), dict) else None
    if cur and not allow_older and int(app_version.split(".")[1]) < int(cur.split(".")[1]):
        raise ValueError(f"stable pekar redan på {cur}, nyare än {app_version}: använd --allow-older om det är meningen")
    data["schema"] = 1
    data["stable"] = {"app_version": app_version, "sha": sha, "promoted": (now or datetime.now(timezone.utc)).isoformat(timespec="seconds")}
    data.pop("note", None)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(path)), suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, path)
    return data


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--allow-older"]
    if len(args) < 2:
        sys.exit(__doc__)
    try:
        d = set_pointer(args[2] if len(args) > 2 else DEFAULT, args[0], args[1], allow_older="--allow-older" in sys.argv)
    except ValueError as e:
        sys.exit(f"FEL: {e}")
    print(f"stable -> {d['stable']['app_version']} ({d['stable']['sha'][:8]})")
