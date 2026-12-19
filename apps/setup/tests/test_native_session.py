"""The session goes through AIOManager's own login path, not a hand-written credential row."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import clients  # noqa: E402


def test_native_session_uses_the_apps_own_endpoints(monkeypatch):
    calls = []

    def fake_post(url, payload, headers, timeout=30):
        calls.append((url, payload, headers))
        if url.endswith("/api/providers/nuvio/auth"):
            return 200, {"tokens": {"accessToken": "AT", "refreshToken": "RT", "expiresAt": 1767225600000},
                         "profiles": [{"id": "prof-1", "profile_index": 1}]}
        return 200, {"ok": True}

    monkeypatch.setattr(clients, "_post", fake_post)
    monkeypatch.setenv("AIOM_SYNC_USER", "tenant-1")
    manager = clients.Manager("http://aiomanager:1610", "secret")
    out = manager.native_session("acct-1", "conn-1", "member@example.com", "pw", 1)

    assert out["has_refresh"] is True
    assert out["profile_id"] == "prof-1"
    assert len(calls) == 2

    auth_url, auth_body, auth_headers = calls[0]
    assert auth_url.endswith("/api/providers/nuvio/auth")
    assert auth_body == {"email": "member@example.com", "password": "pw"}
    assert auth_headers["x-internal-secret"] == "secret"
    assert auth_headers["x-sync-user"] == "tenant-1"

    cred_url, cred_body, _ = calls[1]
    assert cred_url.endswith("/api/providers/connections/conn-1/credentials")
    assert cred_body["accountId"] == "acct-1"
    assert cred_body["credentialType"] == "nuvio"
    cred = cred_body["credential"]
    assert cred["accessToken"] == "AT" and cred["refreshToken"] == "RT"
    assert cred["profileId"] == "prof-1"
    assert cred["baseUrl"] is None and cred["publishableKey"] is None


def test_native_session_fails_loudly_when_the_app_refuses(monkeypatch):
    def fake_post(url, payload, headers, timeout=30):
        calls.append(url)
        if url.endswith("/api/providers/nuvio/auth"):
            return 200, {"tokens": {"accessToken": "AT", "refreshToken": "RT"}, "profiles": []}
        return 200, {"ok": False, "error": "nope"}

    calls = []
    monkeypatch.setattr(clients, "_post", fake_post)
    manager = clients.Manager("http://aiomanager:1610", "secret")
    try:
        manager.native_session("acct-1", "conn-1", "m@e.com", "pw", 1)
    except clients.StepError as exc:
        assert "refused" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("a refused session must raise, not be swallowed")
