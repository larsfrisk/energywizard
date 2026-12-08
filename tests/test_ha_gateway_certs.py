"""HA-gatewayns certifikatmonteringar.

Certbot/SWAG lägger symlänkar i etc/letsencrypt/live/<domän>/ som pekar på
../../archive/<domän>/... Monterad som /certs i containern löser sig länken
till /archive/<domän>/..., så archive-mappen måste monteras dit - annars
hittar nginx inget certifikat och gatewayn startar om i loop (verifierat på
riktig installation 2026-12-08, 1613 omstarter).
"""
import os

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _volumes():
    with open(os.path.join(ROOT, "docker-compose.yml"), encoding="utf-8") as f:
        compose = yaml.safe_load(f)
    return compose["services"]["ha-gateway"]["volumes"]


def test_cert_dir_monteras_pa_certs():
    assert any(
        "HA_GATEWAY_CERT_DIR" in v and v.endswith(":/certs:ro") for v in _volumes()
    )


def test_archive_monteras_pa_archive_for_certbot_symlankar():
    assert any(
        "HA_GATEWAY_CERT_ARCHIVE_DIR" in v and v.endswith(":/archive:ro")
        for v in _volumes()
    )


def test_archive_default_ar_harmlos_for_riktiga_filer():
    # Utan HA_GATEWAY_CERT_ARCHIVE_DIR ska defaulten vara samma mapp som
    # certifikat-defaulten, så befintliga installationer med riktiga filer
    # i ./secrets/ha-gateway-certs inte påverkas (/archive används aldrig).
    archive = [v for v in _volumes() if v.endswith(":/archive:ro")][0]
    assert ":-./secrets/ha-gateway-certs}" in archive


def test_symlank_upplosning_motsvarar_containerns_sokvagar(tmp_path):
    # Simulera containern: /certs = live/<domän>, /archive = archive.
    domain = "example.se"
    archive_domain = tmp_path / "archive" / domain
    archive_domain.mkdir(parents=True)
    (archive_domain / "fullchain1.pem").write_text("CERT")
    (archive_domain / "privkey1.pem").write_text("KEY")

    # /certs ligger ett steg under containerns rot, så ../../ från /certs
    # är roten - här motsvaras det av tmp_path, med archive/ direkt under.
    certs = tmp_path / "container" / "certs"
    certs.mkdir(parents=True)
    os.symlink(f"../../archive/{domain}/fullchain1.pem", certs / "fullchain.pem")
    os.symlink(f"../../archive/{domain}/privkey1.pem", certs / "privkey.pem")

    # Utan /archive-monteringen är länkarna brutna (tmp_path/archive finns
    # visserligen här, men i containern motsvarar ../../ från /certs roten).
    # Med monteringen på plats pekar de på de riktiga filerna:
    assert (certs / "fullchain.pem").read_text() == "CERT"
    assert (certs / "privkey.pem").read_text() == "KEY"
