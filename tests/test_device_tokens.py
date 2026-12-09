"""Enhetstester för enhetstokens (`smartbox/device_tokens.py`) och Bearer-stöd i `smartbox/webauth.py` (#785)."""
from urllib.parse import parse_qs, urlparse

from fastapi import FastAPI, Request
from asgi_client import ASGIClient
import pytest
from sqlalchemy import create_engine, text

import device_tokens
import webauth


@pytest.fixture()
def engine():
    eng = create_engine("sqlite+pysqlite:///:memory:", future=True)
    with eng.begin() as c:
        device_tokens.ensure_table(c)
    yield eng
    eng.dispose()


def test_create_verify_hash_only_and_never_leaks_raw_token(engine):
    with engine.begin() as c:
        raw, meta = device_tokens.create_token(
            c,
            name="Pixel 9 Pro",
            role="owner",
            created_by="owner",
            expires_days=90,
            now_ts=1_700_000_000,
        )
        assert raw.startswith(device_tokens.TOKEN_PREFIX)
        assert meta["id"].startswith("tok_")
        assert meta["role"] == "owner"
        assert meta["prefix"] == raw[:12]
        assert "token" not in meta and "token_hash" not in meta

        # Råtoken får aldrig lagras i databasen — bara SHA-256-hashen.
        row = c.execute(text("SELECT token_hash, token_prefix, name FROM device_tokens WHERE id = :id"), {"id": meta["id"]}).mappings().first()
        assert row is not None
        assert row["token_hash"] != raw
        assert len(row["token_hash"]) == 64
        assert raw not in str(dict(row))

        # Verifiering fungerar och uppdaterar last_used_at / last_used_ip.
        verified = device_tokens.verify_token(c, raw, client_ip="192.168.1.42", now_ts=1_700_000_100)
        assert verified is not None
        assert verified["id"] == meta["id"]
        assert verified["role"] == "owner"
        assert verified["user"] == "owner"

        # Listning innehåller metadata men aldrig råtoken eller hash.
        listed = device_tokens.list_tokens(c)
        assert len(listed) == 1
        assert listed[0]["last_used_ip"] == "192.168.1.42"
        assert listed[0]["last_used_at"] is not None
        assert "token_hash" not in listed[0]
        assert raw not in str(listed[0])


def test_verify_rejects_wrong_expired_and_revoked_tokens(engine):
    with engine.begin() as c:
        raw, meta = device_tokens.create_token(
            c,
            name="Gästplatta",
            role="guest",
            created_by="owner",
            expires_days=1,
            now_ts=1_700_000_000,
        )
        assert device_tokens.verify_token(c, raw + "x", now_ts=1_700_000_010) is None
        assert device_tokens.verify_token(c, "invalid_prefix", now_ts=1_700_000_010) is None
        # Utgången efter 1 dag (86400 s).
        assert device_tokens.verify_token(c, raw, now_ts=1_700_086_400) is None
        # Giltig innan utgångstid.
        assert device_tokens.verify_token(c, raw, now_ts=1_700_086_399)["role"] == "guest"

        # Återkalla token — ogiltig omedelbart.
        assert device_tokens.revoke_token(c, meta["id"], revoked_by="owner", now_ts=1_700_001_000) is True
        assert device_tokens.revoke_token(c, meta["id"], revoked_by="owner", now_ts=1_700_001_001) is False
        assert device_tokens.verify_token(c, raw, now_ts=1_700_001_005) is None
        assert device_tokens.list_tokens(c, include_revoked=False) == []
        all_rows = device_tokens.list_tokens(c, include_revoked=True)
        assert len(all_rows) == 1 and all_rows[0]["revoked_at"] is not None


def test_validation_rejects_bad_inputs(engine):
    with engine.begin() as c:
        with pytest.raises(ValueError):
            device_tokens.create_token(c, name="   ", role="owner")
        with pytest.raises(ValueError):
            device_tokens.create_token(c, name="x" * 81, role="owner")
        with pytest.raises(ValueError):
            device_tokens.create_token(c, name="Test", role="superadmin")
        with pytest.raises(ValueError):
            device_tokens.create_token(c, name="Test", role="family", expires_days=0)
        with pytest.raises(ValueError):
            device_tokens.create_token(c, name="Test", role="family", expires_days=9999)


def test_extract_bearer_and_pairing_uri_security():
    raw = "ewt_abc123XYZ_token"
    assert device_tokens.extract_bearer(f"Bearer {raw}") == raw
    assert device_tokens.extract_bearer(f"bearer   {raw}  ") == raw
    assert device_tokens.extract_bearer("Basic dXNlcjpwYXNz") is None
    assert device_tokens.extract_bearer("Bearer wrongprefix_123") is None
    assert device_tokens.extract_bearer(None) is None

    uri = device_tokens.pairing_uri(
        raw,
        local_url="http://192.168.1.50:8088/",
        remote_url="https://home.example.se/m/",
        name="Hemma",
    )
    parsed = urlparse(uri)
    qs = parse_qs(parsed.query)
    assert parsed.scheme == "ewpair" and parsed.netloc == "v1"
    assert qs["token"] == [raw]
    assert qs["local"] == ["http://192.168.1.50:8088"]
    assert qs["remote"] == ["https://home.example.se/m"]
    assert qs["name"] == ["Hemma"]

    # Fjärr-URL måste vara https; farliga scheman nekas helt.
    with pytest.raises(ValueError):
        device_tokens.pairing_uri(raw, remote_url="http://home.example.se/m")
    with pytest.raises(ValueError):
        device_tokens.pairing_uri(raw, local_url="javascript:alert(1)")
    with pytest.raises(ValueError):
        device_tokens.pairing_uri(raw, local_url="file:///etc/passwd")


def test_webauth_auth_accepts_bearer_token_verifier_and_enforces_rbac(engine):
    with engine.begin() as c:
        t_owner, _ = device_tokens.create_token(c, name="Owner Phone", role="owner", created_by="owner")
        t_family, _ = device_tokens.create_token(c, name="Family Phone", role="family", created_by="owner", user_name="elin")
        t_guest, _ = device_tokens.create_token(c, name="Guest Tablet", role="guest", created_by="owner", user_name="gast")

    def verifier(req: Request):
        raw = device_tokens.extract_bearer(req.headers.get("authorization"))
        if not raw:
            return None
        with engine.begin() as conn:
            info = device_tokens.verify_token(conn, raw)
        return (info["role"], info["user"]) if info else None

    auth = webauth.Auth(salt="test-salt", family_write_prefixes=("/api/car/",), token_verifier=verifier)
    app = FastAPI()

    @app.middleware("http")
    async def mw(request: Request, call_next):
        denied = auth.guard_response(request)
        if denied is not None:
            return denied
        return await call_next(request)

    @app.get("/api/ping")
    def ping(request: Request):
        r, u = auth.session(request)
        return {"role": r, "user": u}

    @app.post("/api/car/test/action")
    def car_act():
        return {"ok": True}

    @app.post("/api/admin/settings")
    def admin_act():
        return {"ok": True}

    client = ASGIClient(app)
    assert client.get("/api/ping").status_code == 401
    assert client.get("/api/ping", headers={"Authorization": f"Bearer {t_owner}"}).json() == {"role": "owner", "user": "owner"}
    assert client.get("/api/ping", headers={"Authorization": f"Bearer {t_family}"}).json() == {"role": "family", "user": "elin"}
    assert client.get("/api/ping", headers={"Authorization": f"Bearer {t_guest}"}).json() == {"role": "guest", "user": "gast"}

    # RBAC-skrivkontroller
    assert client.post("/api/car/test/action", headers={"Authorization": f"Bearer {t_family}"}).status_code == 200
    assert client.post("/api/admin/settings", headers={"Authorization": f"Bearer {t_family}"}).status_code == 403
    assert client.post("/api/car/test/action", headers={"Authorization": f"Bearer {t_guest}"}).status_code == 403
    assert client.post("/api/admin/settings", headers={"Authorization": f"Bearer {t_owner}"}).status_code == 200


def test_webdashboard_tokens_owner_cookie_only(monkeypatch, tmp_path):
    """#785: /wd/ hanterar tokens bara för ägaren via kaka – Bearer accepteras inte där."""
    import importlib
    import sys
    import time
    from pathlib import Path

    from sqlalchemy.pool import StaticPool

    root = Path(__file__).resolve().parent.parent
    (tmp_path / "static").mkdir()
    monkeypatch.chdir(tmp_path)  # webdashboard monterar static/ relativt
    monkeypatch.setenv("DASHBOARD_PASSWORD", "test-owner-pw")
    wd = str(root / "webdashboard")
    if wd not in sys.path:
        sys.path.insert(0, wd)
    sys.modules.pop("app", None)
    mod = importlib.import_module("app")
    try:
        eng = create_engine("sqlite+pysqlite:///:memory:",
                            connect_args={"check_same_thread": False},
                            poolclass=StaticPool, future=True)
        with eng.begin() as c:
            device_tokens.ensure_table(c)
            raw_owner, _ = device_tokens.create_token(c, name="Telefon", role="owner", created_by="owner")
        monkeypatch.setattr(mod, "ENGINE", eng)
        client = ASGIClient(mod.app)
        exp = int(time.time()) + 3600
        owner = {"Cookie": f"ew_web={mod.AUTH.sign(exp, 'owner', 'owner')}"}
        family = {"Cookie": f"ew_web={mod.AUTH.sign(exp, 'family', 'elin')}"}
        guest = {"Cookie": f"ew_web={mod.AUTH.sign(exp, 'guest', 'gast')}"}

        assert client.get("/api/tokens").status_code == 401
        # Enhetstoken (även owner) ger ingen åtkomst i webdashboarden.
        assert client.get("/api/tokens", headers={"Authorization": f"Bearer {raw_owner}"}).status_code == 401
        assert client.get("/api/tokens", headers=family).status_code == 403
        assert client.get("/api/tokens", headers=guest).status_code == 403
        assert client.post("/api/tokens", json={"name": "X"}, headers=family).status_code == 403

        r = client.post("/api/tokens", headers=owner, json={
            "name": "Min Android", "role": "family",
            "remote_url": "https://ew.example.se/m", "local_url": "http://192.168.1.50:8502"})
        assert r.status_code == 200, r.text
        created = r.json()
        assert created["pairing_uri"].startswith("ewpair://v1?")
        assert "<svg" in created["qr_svg"]
        listed = client.get("/api/tokens", headers=owner).json()["tokens"]
        assert {t["name"] for t in listed} == {"Telefon", "Min Android"}
        assert all("token_hash" not in t for t in listed)

        tid = created["meta"]["id"]
        assert client.delete(f"/api/tokens/{tid}", headers=family).status_code == 403
        assert client.delete(f"/api/tokens/{tid}", headers=owner).status_code == 200
        assert client.delete(f"/api/tokens/{tid}", headers=owner).status_code == 404
        eng.dispose()
    finally:
        sys.modules.pop("app", None)
