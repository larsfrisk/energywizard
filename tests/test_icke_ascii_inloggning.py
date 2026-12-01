"""Inloggning med å, ä, ö (2026-12-01): hmac.compare_digest kastar TypeError på en str med icke-ASCII-tecken, så ett felaktigt lösenord med svenska tecken
(eller en trasig kaka) gav 500 i stället för 401/avslag. Alla jämförelser går nu genom _ct_eq."""
import ast
import asyncio
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT / "smartbox"))
FILES = ["smartbox/webauth.py", "ewapp/app.py", "webdashboard/app.py", "telemetry-collector/app.py"]


def helper(path):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_ct_eq")
    ns = {}
    exec(compile(ast.Module([fn], []), path, "exec"), ns)
    return ns["_ct_eq"]


@pytest.mark.parametrize("path", FILES)
def test_hjälparen_tål_icke_ascii_och_jämför_rätt(path):
    eq = helper(path)
    assert eq("lösenord", "lösenord") is True
    assert eq("lösenord", "losenord") is False
    assert eq("ö", "Ö") is False
    assert eq("abc", "abc") is True and eq("abc", "abd") is False and eq("", "") is True
    assert eq("😀x", "😀x") is True


@pytest.mark.parametrize("path", FILES)
def test_ingen_rå_compare_digest_kvar_utanför_hjälparen(path):
    src = (ROOT / path).read_text(encoding="utf-8")
    tree = ast.parse(src)
    helper_fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_ct_eq")
    inside = {id(n) for n in ast.walk(helper_fn)}
    bad = [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "compare_digest" and id(n) not in inside]
    assert not bad, f"{path}: rå compare_digest på rad {bad}"


class Req:
    def __init__(self, body, cookies=None):
        self._b = body
        self.headers = {}
        self.cookies = cookies or {}
        self.client = type("C", (), {"host": "10.9.9.9"})()

    async def json(self):
        return self._b


def test_webbens_inloggning_ger_401_inte_krasch_för_lösenord_med_svenska_tecken(monkeypatch):
    import webauth
    from fastapi import HTTPException
    monkeypatch.setattr(webauth, "owner_password", lambda: "rätt-lösenord")
    monkeypatch.setattr(webauth, "EXTRA_USERS", {"elin": "elins-lösen"})
    auth = webauth.Auth("icke-ascii-test")
    r = asyncio.run(auth.login(Req({"user": "", "password": "rätt-lösenord"})))
    assert r.status_code == 200
    for user, pw in (("", "fel-lösenord"), ("", "åäö"), ("elin", "ö"), ("okänd", "ö"), ("", "😀")):
        with pytest.raises(HTTPException) as e:
            asyncio.run(auth.login(Req({"user": user, "password": pw})))
        assert e.value.status_code == 401, (user, pw)
    assert asyncio.run(auth.login(Req({"user": "elin", "password": "elins-lösen"}))).status_code == 200


def test_insamlaren_tål_icke_ascii_i_nyckel_och_kaka(monkeypatch, tmp_path):
    import importlib.util
    monkeypatch.setenv("TELEMETRY_DB_PATH", str(tmp_path / "t.sqlite3"))
    monkeypatch.setenv("STATS_TOKEN", "hemlig-nyckel")
    spec = importlib.util.spec_from_file_location("collector_nonascii", ROOT / "telemetry-collector" / "app.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class R(Req):
        def __init__(self, token=None, cookie=None):
            super().__init__(None, {"ew_tele_s": cookie} if cookie else {})
            self.headers = {"X-Stats-Token": token} if token else {}
    assert mod._admin_name(R(token="nyckelå")) is None
    assert mod.session_user(R(cookie="bödy.sigå")) is None
    assert asyncio.run(mod.stats(R(token="nyckelå"))).status_code == 403
    assert mod._admin_name(R(token="hemlig-nyckel")) == "emil"
