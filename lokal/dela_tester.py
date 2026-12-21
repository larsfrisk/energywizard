"""Delar testfilerna på flera maskiner i lokal.yml: dela_tester.py <antal> <nummer 1..antal>

Skriver filerna för en maskin, en per rad. De långsammaste filerna (testtider.json, sekunder) fördelas först,
var och en till den maskin som har minst att göra. En ny eller okänd fil räknas som en liten fil och kommer
alltid med på exakt en maskin.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OKAND_S = 0.4


def filer():
    # samma mönster som pytest: test_*.py och *_test.py under tests/
    return sorted({str(p.relative_to(ROOT)) for m in ("test_*.py", "*_test.py") for p in (ROOT / "tests").rglob(m)})


def dela(antal):
    tider = json.loads((ROOT / "lokal" / "testtider.json").read_text(encoding="utf-8"))
    hogar = [[0.0, []] for _ in range(antal)]
    for f in sorted(filer(), key=lambda f: (-tider.get(f, OKAND_S), f)):
        h = min(hogar, key=lambda h: h[0])
        h[0] += tider.get(f, OKAND_S)
        h[1].append(f)
    return [sorted(h[1]) for h in hogar]


if __name__ == "__main__":
    print("\n".join(dela(int(sys.argv[1]))[int(sys.argv[2]) - 1]))
