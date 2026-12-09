"""Enhetstokens med roller och återkallning för mobilklienter och widgets (#785).

Endast SHA-256-hashen av en token sparas i databasen (`device_tokens`).
Råtoken returneras EN gång när den skapas och loggas aldrig.
Verifiering sker i konstant tid och kontrollerar roll, utgångsdatum och återkallning.
"""
from datetime import datetime, timezone
import hashlib
import hmac
import secrets
import time
from urllib.parse import urlencode, urlparse

from sqlalchemy import text

TOKEN_PREFIX = "ewt_"
VALID_ROLES = ("owner", "family", "guest")
_LAST_USED_THROTTLE_S = 60

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS device_tokens (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    role         TEXT NOT NULL,
    user_name    TEXT NOT NULL,
    token_prefix TEXT NOT NULL,
    token_hash   TEXT NOT NULL UNIQUE,
    created_by   TEXT NOT NULL,
    created_at   BIGINT NOT NULL,
    expires_at   BIGINT,
    revoked_at   BIGINT,
    revoked_by   TEXT,
    last_used_at BIGINT,
    last_used_ip TEXT
)
"""


def _iso_utc(epoch):
    if epoch is None:
        return None
    return datetime.fromtimestamp(int(epoch), tz=timezone.utc).isoformat(timespec="seconds")


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def ensure_table(conn) -> None:
    """Skapar tabellen `device_tokens` om den saknas.

    Katalogkoll först på Postgres: CREATE TABLE i het väg tar lås och
    krockade med dashboardens läsningar (#788/#789), så när tabellen
    redan finns körs ingen DDL alls. Verifiering sker per API-anrop.
    """
    try:
        if conn.dialect.name == "postgresql":
            exists = conn.execute(text("SELECT to_regclass('device_tokens')")).scalar()
            if exists:
                return
    except Exception:
        pass
    conn.execute(text(_CREATE_TABLE_SQL))


def extract_bearer(header_value) -> str | None:
    """Plockar ut token ur `Authorization: Bearer <token>`, eller None."""
    if not header_value:
        return None
    parts = str(header_value).strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    if not token or len(token) > 256 or not token.startswith(TOKEN_PREFIX):
        return None
    return token


def _validate_url(url: str, *, allow_http: bool = False) -> str:
    cleaned = str(url or "").strip().rstrip("/")
    if not cleaned:
        return ""
    parsed = urlparse(cleaned)
    allowed_schemes = ("https", "http") if allow_http else ("https",)
    if parsed.scheme.lower() not in allowed_schemes or not parsed.netloc:
        raise ValueError(f"Ogiltig URL-adress: {cleaned}")
    if parsed.scheme.lower() == "http":
        # Klartext bara mot hemmanätet (kontraktet): en QR-kod ska aldrig
        # kunna skicka råtoken över http till en publik adress.
        import ipaddress

        host = (parsed.hostname or "").lower()
        private = host == "localhost" or host.endswith(".local")
        if not private:
            try:
                private = ipaddress.ip_address(host).is_private
            except ValueError:
                private = False
        if not private:
            raise ValueError("Lokal adress över http måste vara ett privat nätverk eller .local")
    return cleaned


def pairing_uri(raw_token: str, *, local_url: str = "", remote_url: str = "", name: str = "EnergyWizard") -> str:
    """Bygger en versionsmärkt `ewpair://v1`-länk för QR-kodsparning i Android-appen."""
    if not raw_token or not raw_token.startswith(TOKEN_PREFIX):
        raise ValueError("Ogiltig enhetstoken")
    params = {"token": raw_token}
    loc = _validate_url(local_url, allow_http=True)
    rem = _validate_url(remote_url, allow_http=False)
    if loc:
        params["local"] = loc
    if rem:
        params["remote"] = rem
    label = str(name or "EnergyWizard").strip()[:60]
    if label:
        params["name"] = label
    return "ewpair://v1?" + urlencode(params)


def _row_to_meta(row: dict) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "role": row["role"],
        "user": row["user_name"],
        "prefix": row["token_prefix"],
        "created_by": row["created_by"],
        "created_at": _iso_utc(row["created_at"]),
        "expires_at": _iso_utc(row["expires_at"]),
        "revoked_at": _iso_utc(row["revoked_at"]),
        "revoked_by": row["revoked_by"],
        "last_used_at": _iso_utc(row["last_used_at"]),
        "last_used_ip": row["last_used_ip"],
    }


def create_token(
    conn,
    *,
    name: str,
    role: str = "owner",
    created_by: str = "owner",
    user_name: str | None = None,
    expires_days: int | None = 365,
    now_ts: int | None = None,
) -> tuple[str, dict]:
    """Skapar och lagrar en ny enhetstoken (endast hash i DB). Returnerar `(raw_token, metadata)`."""
    ensure_table(conn)
    clean_name = str(name or "").strip()
    if not clean_name or len(clean_name) > 80:
        raise ValueError("Namnet måste vara 1–80 tecken")
    clean_role = str(role or "").strip().lower()
    if clean_role not in VALID_ROLES:
        raise ValueError("Ogiltig roll (tillåtna: owner, family, guest)")
    clean_user = str(user_name or created_by or clean_role).strip()[:60]
    clean_creator = str(created_by or "owner").strip()[:60]

    ts = int(time.time()) if now_ts is None else int(now_ts)
    expires_at = None
    if expires_days is not None:
        days = int(expires_days)
        if not 1 <= days <= 3650:
            raise ValueError("Giltighetstid måste vara 1–3650 dagar")
        expires_at = ts + days * 86400

    token_id = "tok_" + secrets.token_hex(6)
    raw_token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    token_prefix = raw_token[:12]
    token_hash = _hash_token(raw_token)

    conn.execute(
        text(
            """
            INSERT INTO device_tokens (
                id, name, role, user_name, token_prefix, token_hash,
                created_by, created_at, expires_at, revoked_at, revoked_by,
                last_used_at, last_used_ip
            ) VALUES (
                :id, :name, :role, :user_name, :token_prefix, :token_hash,
                :created_by, :created_at, :expires_at, NULL, NULL,
                NULL, NULL
            )
            """
        ),
        {
            "id": token_id,
            "name": clean_name,
            "role": clean_role,
            "user_name": clean_user,
            "token_prefix": token_prefix,
            "token_hash": token_hash,
            "created_by": clean_creator,
            "created_at": ts,
            "expires_at": expires_at,
        },
    )
    meta = _row_to_meta(
        {
            "id": token_id,
            "name": clean_name,
            "role": clean_role,
            "user_name": clean_user,
            "token_prefix": token_prefix,
            "created_by": clean_creator,
            "created_at": ts,
            "expires_at": expires_at,
            "revoked_at": None,
            "revoked_by": None,
            "last_used_at": None,
            "last_used_ip": None,
        }
    )
    return raw_token, meta


def verify_token(
    conn,
    raw_token: str | None,
    *,
    client_ip: str | None = None,
    now_ts: int | None = None,
    update_usage: bool = True,
) -> dict | None:
    """Verifierar en rå Bearer-token. Returnerar `{id, name, role, user, expires_at}` eller None."""
    if not raw_token or not isinstance(raw_token, str) or not raw_token.startswith(TOKEN_PREFIX):
        return None
    ensure_table(conn)
    digest = _hash_token(raw_token)
    row = conn.execute(
        text(
            """
            SELECT id, name, role, user_name, token_hash, expires_at, revoked_at, last_used_at
            FROM device_tokens
            WHERE token_hash = :h
            LIMIT 1
            """
        ),
        {"h": digest},
    ).mappings().first()
    if row is None:
        return None
    if not hmac.compare_digest(str(row["token_hash"]), digest):
        return None
    if row["revoked_at"] is not None:
        return None
    ts = int(time.time()) if now_ts is None else int(now_ts)
    if row["expires_at"] is not None and int(row["expires_at"]) <= ts:
        return None
    role = str(row["role"])
    if role not in VALID_ROLES:
        return None

    if update_usage:
        prev_used = row["last_used_at"]
        if prev_used is None or ts - int(prev_used) >= _LAST_USED_THROTTLE_S:
            ip_val = str(client_ip)[:64] if client_ip else None
            conn.execute(
                text(
                    """
                    UPDATE device_tokens
                    SET last_used_at = :ts, last_used_ip = :ip
                    WHERE id = :id
                    """
                ),
                {"ts": ts, "ip": ip_val, "id": row["id"]},
            )
    return {
        "id": row["id"],
        "name": row["name"],
        "role": role,
        "user": row["user_name"],
        "expires_at": _iso_utc(row["expires_at"]),
    }


def list_tokens(conn, *, include_revoked: bool = False) -> list[dict]:
    """Returnerar metadata för enhetstokens (aldrig råtoken eller hash)."""
    ensure_table(conn)
    sql = """
        SELECT id, name, role, user_name, token_prefix, created_by,
               created_at, expires_at, revoked_at, revoked_by,
               last_used_at, last_used_ip
        FROM device_tokens
    """
    if not include_revoked:
        sql += " WHERE revoked_at IS NULL"
    sql += " ORDER BY created_at DESC"
    rows = conn.execute(text(sql)).mappings().all()
    return [_row_to_meta(dict(r)) for r in rows]


def revoke_token(conn, token_id: str, *, revoked_by: str = "owner", now_ts: int | None = None) -> bool:
    """Återkallar en aktiv enhetstoken omedelbart. Returnerar True om en aktiv token återkallades."""
    ensure_table(conn)
    tid = str(token_id or "").strip()
    if not tid or len(tid) > 64:
        return False
    ts = int(time.time()) if now_ts is None else int(now_ts)
    res = conn.execute(
        text(
            """
            UPDATE device_tokens
            SET revoked_at = :ts, revoked_by = :by
            WHERE id = :id AND revoked_at IS NULL
            """
        ),
        {"ts": ts, "by": str(revoked_by or "owner")[:60], "id": tid},
    )
    return (res.rowcount or 0) > 0


def create_token_with_pairing(conn, *, body: dict, created_by: str, render_qr) -> dict:
    """Skapar token + parnings-URI + QR i anroparens transaktion (#785).

    Ogiltig URL/roll/namn kastar ValueError innan commit, så transaktionen
    rullar tillbaka utan föräldralösa tokens. Råtoken finns bara i svaret.
    """
    body = body if isinstance(body, dict) else {}
    role = str(body.get("role") or "owner").strip().lower()
    name = str(body.get("name") or "").strip()
    expires = body.get("expires_days", 365)
    if expires is not None:
        try:
            expires = int(expires)
        except (TypeError, ValueError):
            raise ValueError("Giltighetstid måste vara ett antal dagar")
    user_name = str(body.get("user") or "").strip() or (created_by if role == "owner" else name)
    raw, meta = create_token(
        conn, name=name, role=role, created_by=created_by,
        user_name=user_name, expires_days=expires,
    )
    uri = pairing_uri(
        raw,
        local_url=str(body.get("local_url") or ""),
        remote_url=str(body.get("remote_url") or ""),
        name=str(body.get("pairing_name") or body.get("app_name") or "EnergyWizard"),
    )
    return {"ok": True, "token": raw, "pairing_uri": uri,
            "qr_svg": render_qr(uri, size_px=240), "meta": meta}
