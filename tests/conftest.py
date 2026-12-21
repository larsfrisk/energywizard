"""Tester för smartbox: en riktig Postgres (i GitHub som tjänst, lokalt i en behållare) och inga mockade databasanrop,
så att samma SQL som körs i drift också körs här."""
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import psycopg
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "smartbox"))
sys.path.insert(0, str(ROOT / "tests"))
# Databasvariablerna först: moduler som logger och settings läser dem vid import, och vakten nedan importerar dem.
os.environ.setdefault("POSTGRES_USER", "postgres")
os.environ.setdefault("POSTGRES_PASSWORD", "test")
os.environ.setdefault("POSTGRES_DB", "smartbox_test")
# Enhetstesterna mockar HA-svar och förutsätter ett kopplat hus. Utan adress
# gör homeassistant numera inga nätverksförsök alls (EW-NSW4R), så testmiljön
# får en giltig låtsasadress; tester för okopplat läge sätter om fälten själva.
os.environ.setdefault("HA_URL", "http://ha.local:8123")
os.environ.setdefault("HA_TOKEN", "test-token")
from contract_guard import _contract_guard_install, contract_guard  # noqa: E402,F401  (kontraktsvakten: autouse-fixturer, se tests/contract_guard.py)
try:                                             # installeras redan här: testmoduler som gör "from battery_control import decide" ska få den vaktade funktionen
    import contract_guard as _cg
    _cg.install()
except Exception:                                # saknas något beroende är vakten bara av, inte ett fel för resten av sviten
    pass

@pytest.fixture(autouse=True)
def _originalets_beteende(request, monkeypatch):
    """Lokal utgåva: originalets tester prövar moln och telemetri med låtsade svar. De körs med
    låset (lokal.LOKAL) av, så att de fortsätter skydda koden vid sammanslagningar. Det som
    gäller i drift, att allt är avstängt, prövas i test_lokal.py (markören lokal_drift)."""
    if request.node.get_closest_marker("lokal_drift"):
        yield
        return
    import lokal
    import telemetry
    monkeypatch.setattr(lokal, "LOKAL", False)
    if not telemetry.ENDPOINT:
        monkeypatch.setattr(telemetry, "ENDPOINT", "https://samlare.test/telemetry")
        monkeypatch.setattr(telemetry, "OPT_IN", True)
    import update_check
    monkeypatch.setattr(update_check, "COLLECTOR_LATEST_URL", "https://samlare.test/telemetry/api/latest-version")
    yield


# Originalets tester som kräver just det den lokala utgåvan har tagit bort. Listan är exakt med flit:
# ett annat test som faller efter en sammanslagning ska synas.
_BORTTAGET = {
    "appens namn och adress är egna": (
        "test_addon_config.py::test_marketplace_repository_yaml",
        "test_addon_config.py::test_marketplace_config_kravfalt"),
    "felrapporten är ersatt av Kopiera logg": (
        "test_felrapport.py::test_formular_vid_felstallen_wd_och_app",
        "test_husbatteri_auto_pavan.py::test_autofound_kort_aven_pa_system_och_tom_sokning_cachas_kort",
        "test_issue_774_installningar.py::test_installningar_har_fyra_grupper_och_status_ligger_pa_system",
        "test_skicka_logg_felstallen.py::test_wd_sendlog_helper_och_felstallen",
        "test_skicka_logg_felstallen.py::test_verifiering_och_systemtest"),
    "den lokala utgåvans egna texter finns bara på svenska": (
        "test_i18n_coverage.py::test_alla_synliga_texter_är_översatta",
        "test_ui_translations.py::test_rendered_ui_translations"),
    "telemetrin är borttagen": tuple("test_telemetry.py::" + n for n in (
        "test_pa_som_standard_utan_nagon_env_variabel", "test_obligatorisk_gar_inte_att_stanga_av",
        "test_tom_endpoint_betyder_standardadressen", "test_daglig_signal_en_gang_per_dygn",
        "test_driver_snapshot_skickar_bara_tillatna_falt", "test_report_error_skickar_bara_tillatna_falt_inte_feltexten",
        "test_report_error_avdubblar_inom_timmen", "test_felkroken_skickar_plats_och_typ_aldrig_texten",
        "test_kvarstaende_fel_rapporteras_igen_efter_en_timme", "test_besparingen_skickas_avrundad_bara_i_dygnsrapporten")),
}


def pytest_collection_modifyitems(items):
    skal = {n: s for s, namn in _BORTTAGET.items() for n in namn}
    for item in items:
        s = skal.get(f"{item.path.name}::{getattr(item, 'originalname', item.name)}")
        if s:
            item.add_marker(pytest.mark.skip(reason="lokal utgåva: " + s))


@pytest.fixture(autouse=True)
def _restore_ha_globals():
    """homeassistant.reconfigure() skriver globaler (_BASE m.fl.) som
    monkeypatch inte återställer. Utan detta läcker ett tests okopplade
    läge (_BASE="") till efterföljande tester i full svit (EW-NSW4R)."""
    try:
        import homeassistant as ha
    except Exception:
        yield
        return
    orig = (ha._BASE, ha._HEADERS, ha._VERIFY, ha.HA_URL, ha.HA_TOKEN,
            ha._unconfigured_warned)
    yield
    (ha._BASE, ha._HEADERS, ha._VERIFY, ha.HA_URL, ha.HA_TOKEN,
     ha._unconfigured_warned) = orig


@pytest.fixture(autouse=True)
def _reset_db_breaker():
    """Databasbrytaren (env_errors) är processglobal med flit i drift. Ett test som simulerar
    databasbortfall via riktiga get_db öppnar den, och utan återställning faller efterföljande
    tester med DatabaseBackoff mot en frisk testdatabas (PR #1151: fem sådana fel)."""
    try:
        import env_errors
    except Exception:
        yield
        return
    env_errors._breaker.update(failures=[], opened_until=0.0,
                               backoff=env_errors.BREAKER_BASE_S, probe=False, probe_at=0.0)
    yield
    env_errors._breaker.update(failures=[], opened_until=0.0,
                               backoff=env_errors.BREAKER_BASE_S, probe=False, probe_at=0.0)


DB_HOST = os.environ.get("TEST_DB_HOST", "localhost")

SCHEMA = """
CREATE TABLE IF NOT EXISTS elpriser (time_start TIMESTAMPTZ PRIMARY KEY, sek_per_kwh NUMERIC);
CREATE TABLE IF NOT EXISTS weather_forecast (
    timestamp TIMESTAMPTZ PRIMARY KEY, temp NUMERIC, cloud_cover NUMERIC, wind_speed NUMERIC, wind_dir NUMERIC,
    precipitation_category NUMERIC, rain_probability NUMERIC, thunder_probability NUMERIC);
"""


@pytest.fixture(scope="session")
def db():
    """Anslutning till testdatabasen; skapar den om den saknas."""
    admin = psycopg.connect(f"host={DB_HOST} user={os.environ['POSTGRES_USER']} password={os.environ['POSTGRES_PASSWORD']} dbname=postgres", autocommit=True)
    if not admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (os.environ["POSTGRES_DB"],)).fetchone():
        admin.execute(f"CREATE DATABASE {os.environ['POSTGRES_DB']}")
    admin.close()
    conn = psycopg.connect(f"host={DB_HOST} user={os.environ['POSTGRES_USER']} password={os.environ['POSTGRES_PASSWORD']} dbname={os.environ['POSTGRES_DB']}", autocommit=True)
    conn.execute(SCHEMA)
    # Planning calls the learning code, which expects the settings table created
    # by production startup. Use that initializer on this same test connection.
    import settings

    @contextmanager
    def settings_connection():
        yield conn

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(settings, "get_db", settings_connection)
        settings.init_settings_db()
    # The initializer catches DB errors in production; make setup failures fatal here.
    assert conn.execute("SELECT id FROM system_settings WHERE id = 1").fetchone() == (1,)
    yield conn
    conn.close()


@pytest.fixture()
def smartbox(db, monkeypatch):
    """smartbox-moduler pekade mot testdatabasen (databasvärden är konstanter i modulerna)."""
    import logger

    monkeypatch.setattr(logger, "DB_HOST", DB_HOST)
    monkeypatch.setattr(logger, "_pool", None)
    logger.init_log_db()  # skapar sensor_log m.fl. som i drift
    db.execute("TRUNCATE elpriser, weather_forecast")
    yield logger
    if logger._pool is not None:
        logger._pool.close()
        logger._pool = None


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """I GitHub Actions: namnge fallerande tester som annotationer, så felet syns
    utan att öppna hela loggen (2026-12-17 föll pytest på main utan synlig orsak)."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    for report in terminalreporter.stats.get("failed", []) + terminalreporter.stats.get("error", []):
        detail = str(report.longrepr)[:1500].replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        terminalreporter.write_line(f"::error title=pytest::{report.nodeid} :: {detail}")


@pytest.fixture(autouse=True)
def _funnel_pending_isolering():
    """Kommandokvittots minnesräknare får inte läcka mellan tester: ett bekräftat
    kommando i ett test blev first_command_ok i telemetritestet i CI (2026-12-17)."""
    try:
        import funnel
        funnel._pending.clear()
    except Exception:
        pass
    yield
    try:
        import funnel
        funnel._pending.clear()
    except Exception:
        pass
