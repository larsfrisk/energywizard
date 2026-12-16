from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def test_ewapp_nordisk_bla_tokens():
    css=(ROOT/"ewapp/static/style.css").read_text()
    for token in ["#F4F7FA","#FFFFFF","#142433","#1D6FB8","#0F4C81","#E3EEF7","#D6E2EC"]:
        assert token in css
    assert "--acc:#0e9f7a" not in css
def test_sklearn_dependabot_tak():
    assert "scikit-learn" in (ROOT/".github/dependabot.yml").read_text()
