"""#1085 (Pavan): Bad Gateway direkt efter att en laddbox sparats.

Motorn startar om sig själv när house_config.yaml ändras. I tillägget avslutade
run.sh då hela containern, så webben försvann (Bad Gateway) och tillägget stod
stoppat tills någon startade om det. Nu ger egen omstart kod 75 och run.sh
startar om bara motorn, med webben kvar.
"""
import os
import subprocess
import textwrap
from pathlib import Path

import config_watch

ROOT = Path(__file__).resolve().parents[1]
RUN = (ROOT / "ha-addon/smartbox/rootfs/run.sh").read_text(encoding="utf-8")


def test_egen_omstart_ger_egen_kod(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(config_watch, "restart_requested", False)
    monkeypatch.setattr(config_watch.os, "kill", lambda pid, sig: calls.append(sig))
    p = tmp_path / "h.yaml"
    p.write_text("a: 1")
    import time as _t
    real_sleep = _t.sleep
    monkeypatch.setattr(config_watch.time, "sleep", lambda s: real_sleep(0.05))
    t = config_watch.start(str(p), every_s=0)
    real_sleep(0.1)
    p.write_text("a: 22222")
    t.join(timeout=5)
    assert calls and config_watch.restart_requested is True
    assert config_watch.RESTART_EXIT_CODE == 75


def test_main_avslutar_med_75_vid_egen_omstart():
    main = (ROOT / "smartbox/main.py").read_text(encoding="utf-8")
    assert "SystemExit(config_watch.RESTART_EXIT_CODE if config_watch.restart_requested else 0)" in main


def _loop():
    i = RUN.index("while true; do\n  python -u main.py &")
    j = RUN.index("done", i)
    return RUN[i:j + 4]


def test_run_sh_startar_om_motorn_vid_75_och_slutar_vid_annat(tmp_path):
    loop = _loop().replace("python -u main.py &", "sh ./fake.sh &").replace("sleep 5", "true").replace("sleep 1", "true")
    (tmp_path / "fake.sh").write_text(textwrap.dedent("""
        n=$(cat count 2>/dev/null || echo 0); n=$((n+1)); echo $n > count
        [ $n -lt 3 ] && exit 75
        exit 0
    """))
    script = "say() { :; }\n" + loop + "\necho klar\n"
    r = subprocess.run(["bash", "-c", script], cwd=tmp_path, capture_output=True, text=True, timeout=20)
    assert (tmp_path / "count").read_text().strip() == "3"   # två omstarter, sedan vanlig avstängning
    assert r.returncode == 0 and "klar" not in r.stdout       # kod 0 avslutar run.sh som förut
