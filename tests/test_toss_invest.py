import argparse
from pathlib import Path
import stat
import sys

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import toss_invest  # noqa: E402


class _TokenResponse:
    ok = True

    def json(self):
        return {"access_token": "top-secret-token", "token_type": "Bearer", "expires_in": 3600}


class _ErrorResponse:
    status_code = 400
    reason = "Bad Request"
    headers = {"X-Request-Id": "safe-request-id"}

    def json(self):
        return {
            "error": {"code": "invalid-request", "message": "secret-account-123"},
            "access_token": "top-secret-token",
        }


def test_auth_check_never_prints_access_token(monkeypatch, capsys):
    monkeypatch.setattr(toss_invest, "issue_token", lambda no_cache=False: "top-secret-token")

    toss_invest.command_auth_check(argparse.Namespace(no_cache=False))

    output = capsys.readouterr().out
    assert "top-secret-token" not in output
    assert '"ok": true' in output


def test_token_cache_is_written_with_owner_only_permissions(monkeypatch, tmp_path):
    cache_path = tmp_path / "token.json"
    monkeypatch.setattr(toss_invest, "CACHE_PATH", cache_path)
    monkeypatch.setattr(toss_invest, "TOKEN_LOCK_PATH", tmp_path / "token.lock")
    monkeypatch.setattr(toss_invest.requests, "post", lambda *args, **kwargs: _TokenResponse())
    monkeypatch.setenv("TOSS_API_KEY", "client-id")
    monkeypatch.setenv("TOSS_SECRET_TOKEN", "client-secret")

    token = toss_invest.issue_token(no_cache=True)

    assert token == "top-secret-token"
    assert stat.S_IMODE(cache_path.stat().st_mode) == 0o600


def test_http_error_suppresses_response_body_and_sensitive_values(capsys):
    toss_invest.print_http_error(_ErrorResponse())

    output = capsys.readouterr().err
    assert "HTTP 400 Bad Request" in output
    assert "safe-request-id" in output
    assert "invalid-request" in output
    assert "secret-account-123" not in output
    assert "top-secret-token" not in output


def test_multiple_account_error_suppresses_account_identifiers(monkeypatch):
    monkeypatch.delenv("TOSS_ACCOUNT_SEQ", raising=False)
    monkeypatch.setattr(
        toss_invest,
        "api_get",
        lambda path: {"result": [{"accountSeq": "secret-one"}, {"accountSeq": "secret-two"}]},
    )

    try:
        toss_invest.selected_account(argparse.Namespace(account=None))
    except SystemExit as exc:
        message = str(exc)
    else:
        raise AssertionError("Expected selected_account to reject ambiguous accounts")

    assert "Multiple accounts found (2)" in message
    assert "secret-one" not in message
    assert "secret-two" not in message
