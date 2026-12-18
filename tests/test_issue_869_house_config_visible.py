"""#869: den som kör från källkod ska se vilken husfil motorn läser."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_env_example_pekar_pa_egen_husfil():
    env = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert "HOUSE_CONFIG_HOST_PATH=./config/house_config.yaml" in env


def test_motorn_skriver_vilken_fil_den_laser():
    main = (ROOT / "smartbox" / "main.py").read_text(encoding="utf-8")
    i = main.index("house_cfg = house_config.load_house_config(HOUSE_CONFIG_PATH)")
    assert "📄 Husets konfiguration: {HOUSE_CONFIG_PATH}" in main[i:i + 900]
