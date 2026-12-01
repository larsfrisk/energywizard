"""Release-kanaler (steg 7b): :dev bredvid :latest, :stable bara genom en manuell promovering, och en pekare som inte råkar gå bakåt."""
import importlib.util
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SHA = "a" * 40


def load_script():
    spec = importlib.util.spec_from_file_location("set_stable_pointer", ROOT / "scripts" / "set_stable_pointer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_pekaren_skrivs_och_går_inte_bakåt(tmp_path):
    m = load_script()
    f = tmp_path / "channels.json"
    f.write_text(json.dumps({"schema": 1, "stable": None, "note": "tom"}), encoding="utf-8")
    d = m.set_pointer(str(f), "1.560", SHA)
    assert d["stable"]["app_version"] == "1.560" and d["stable"]["sha"] == SHA and "note" not in d
    assert json.loads(f.read_text(encoding="utf-8"))["stable"]["app_version"] == "1.560"
    assert m.set_pointer(str(f), "1.570", "b" * 40)["stable"]["app_version"] == "1.570"
    with pytest.raises(ValueError, match="allow-older"):
        m.set_pointer(str(f), "1.565", "c" * 40)
    assert json.loads(f.read_text(encoding="utf-8"))["stable"]["app_version"] == "1.570"          # filen orörd efter avslaget
    assert m.set_pointer(str(f), "1.565", "c" * 40, allow_older=True)["stable"]["app_version"] == "1.565"


def test_pekaren_vägrar_skräp(tmp_path):
    m = load_script()
    f = str(tmp_path / "c.json")
    for ver, sha in (("1.2.196", SHA), ("dev", SHA), ("", SHA), ("1.560", "abc"), ("1.560", "G" * 40), ("1.560", "")):
        with pytest.raises(ValueError):
            m.set_pointer(f, ver, sha)
    assert not Path(f).exists()


def test_filen_i_repot_har_giltig_pekare():
    # Tom från början; sedan första promoveringen (stable -> 1.573, 2026-12-01) en giltig pekare.
    d = json.loads((ROOT / "docs" / "data" / "channels.json").read_text(encoding="utf-8"))
    st = d["stable"]
    assert d["schema"] == 1
    assert st is None or (isinstance(st.get("app_version"), str) and len(st.get("sha") or "") == 40 and st.get("promoted"))


def test_docker_workflow_pushar_dev_bredvid_latest():
    wf = (ROOT / ".github" / "workflows" / "docker.yml").read_text(encoding="utf-8")
    assert 'docker tag "$EW_IMAGE:$EW_COMMIT" "$EW_IMAGE:dev"' in wf and 'docker push "$EW_IMAGE:dev"' in wf and wf.count("energywizard:dev") == 1
    assert ":stable" not in wf                                   # stable sätts aldrig av ett vanligt bygge
    on = yaml.load(wf, Loader=yaml.BaseLoader)["on"]
    assert "docs/**" in on["push"]["paths-ignore"]                # pekaren i docs/data startar inget nytt bygg


def test_promoveringen_är_manuell_och_flyttar_bara_stable():
    text = (ROOT / ".github" / "workflows" / "promote-stable.yml").read_text(encoding="utf-8")
    wf = yaml.load(text, Loader=yaml.BaseLoader)
    assert list(wf["on"]) == ["workflow_dispatch"]
    assert wf["on"]["workflow_dispatch"]["inputs"]["sha"]["required"] == "true"
    assert wf["permissions"] == {"contents": "write", "packages": "write", "actions": "read"}
    assert "imagetools create -t \"ghcr.io/murre87/$img:stable\" \"ghcr.io/murre87/$img:$SHA\"" in text
    assert text.index("imagetools inspect") < text.index("imagetools create")     # kontrollera att alla bilder finns innan något flyttas
    for img in ("energywizard-ewapp", "energywizard-smartbox", "energywizard-webdashboard", "energywizard;"):
        assert img.rstrip(";") in text
    assert ":latest" not in text and ":dev" not in text           # rör inte de andra kanalerna
    assert "status=success" in text and "set_stable_pointer.py" in text
