"""HTTP clients for the four systems a Provision touches. No secrets are logged."""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

TIMEOUT = 45


class StepError(Exception):
    def __init__(self, step: str, message: str, status: int | None = None):
        super().__init__(message)
        self.step = step
        self.status = status


def _post(url: str, payload: dict, headers: dict, timeout: int = TIMEOUT) -> tuple[int, dict]:
    return _request("POST", url, payload, headers, timeout)


def _request(method: str, url: str, payload: dict, headers: dict, timeout: int = TIMEOUT) -> tuple[int, dict]:
    body = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("Content-Type", "application/json")
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw or b"{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read()[:400].decode("utf-8", "replace")
        raise StepError("http", f"{exc.code}: {raw}", exc.code) from None
    except urllib.error.URLError as exc:
        raise StepError("network", f"unreachable: {exc.reason}") from None


def _get(url: str, headers: dict, timeout: int = TIMEOUT) -> tuple[int, dict]:
    req = urllib.request.Request(url, method="GET")
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        raise StepError("http", f"{exc.code}: {exc.read()[:300].decode(errors='replace')}", exc.code) from None
    except urllib.error.URLError as exc:
        raise StepError("network", f"unreachable: {exc.reason}") from None


def addon_entry(name: str, url: str, timeout: int = 15) -> dict:
    """The real manifest, so the dashboard shows a version instead of 0.0.0.

    Nuvio stores `manifestId: "<id>:<version>"` and the manifest itself; a row built from a
    bare url renders as v0.0.0 and does not match the library. Falls back to the old shape if
    the addon cannot be reached — a slow addon must not fail the setup.
    """
    entry = {
        "name": name,
        "url": url,
        "transportUrl": url,
        "manifestId": "",
        "manifest": {},
        "flags": {"enabled": "backup" not in name.lower()},
        "metadata": {"customName": name, "lastUpdated": int(time.time() * 1000)},
    }
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            manifest = json.loads(response.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - best effort, the url still installs
        return entry
    if isinstance(manifest, dict) and manifest.get("id"):
        entry["manifest"] = manifest
        entry["manifestId"] = f"{manifest.get('id')}:{manifest.get('version') or '0.0.0'}"
        entry["manifest"] = {**manifest, "version": manifest.get("version") or "0.0.0"}
        if manifest.get("name"):
            entry["metadata"]["customName"] = name or manifest["name"]
    return entry


class Nuvio:
    """Nuvio's account API: Supabase-compatible auth + sync_* RPCs."""

    def __init__(self, email: str, password: str, publishable_key: str, base: str = "https://api.nuvio.tv"):
        self.base = base.rstrip("/")
        self.publishable_key = publishable_key
        self._email = email
        self._password = password
        self.session: dict = {}

    def login(self) -> dict:
        status, data = _post(
            f"{self.base}/auth/v1/token?grant_type=password",
            {"email": self._email, "password": self._password},
            {"apikey": self.publishable_key},
        )
        self.session = {
            "access_token": data.get("access_token"),
            "refresh_token": data.get("refresh_token"),
            "expires_at": data.get("expires_at"),
            "user_id": (data.get("user") or {}).get("id"),
        }
        if not self.session["access_token"] or not self.session["user_id"]:
            raise StepError("nuvio-login", "login returned no session")
        return self.session

    def _auth(self) -> dict:
        return {"apikey": self.publishable_key, "Authorization": f"Bearer {self.session['access_token']}"}

    def rpc(self, fn: str, payload: dict) -> dict:
        status, data = _post(f"{self.base}/rest/v1/rpc/{fn}", payload, self._auth())
        return data

    def profiles(self) -> list[dict]:
        rows = self.rpc("sync_pull_profiles", {})
        if isinstance(rows, list):
            return rows
        return (rows.get("data") or []) if isinstance(rows, dict) else []

    def profile_uuid(self, index: int) -> str:
        """The profile's uuid, the value a healthy credential bundle carries as profileId."""
        for row in self.profiles():
            idx = row.get("profile_index", row.get("profileIndex"))
            if idx == index:
                for key in ("id", "profile_id", "uuid"):
                    val = row.get(key)
                    if isinstance(val, str) and len(val) >= 32:
                        return val
        return ""

    def profile_index(self) -> int:
        items = self.profiles()
        for row in items:
            idx = row.get("profile_index", row.get("profileIndex"))
            if idx == 1:
                return 1
        return items[0].get("profile_index", 1) if items else 1

    def patch_profile(self, profile_id: int, name: str | None = None,
                      avatar_color_hex: str | None = None) -> dict | None:
        """Rename a profile / set its colour. Null means "leave this field alone"."""
        payload = {
            "p_profile_id": profile_id,
            "p_name": name,
            "p_avatar_color_hex": avatar_color_hex,
            "p_uses_primary_addons": None,
            "p_uses_primary_plugins": None,
            "p_avatar_url": None,
            "p_avatar_url_provided": False,
            "p_avatar_id": None,
            "p_avatar_id_provided": False,
            "p_profile_background_id": None,
            "p_profile_background_id_provided": False,
            "p_profile_background_url": None,
            "p_profile_background_url_provided": False,
        }
        data = self.rpc("sync_patch_profile", payload)
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            rows = data.get("data") if isinstance(data.get("data"), list) else [data]
        else:
            rows = []
        return rows[0] if rows else None

    def push_addons(self, profile_index: int, addons: list[dict]) -> dict:
        payload = {
            "p_profile_id": profile_index,
            "p_addons": [
                {"url": a["url"], "name": a["name"], "enabled": a.get("enabled", True), "sort_order": i}
                for i, a in enumerate(addons)
            ],
        }
        return self.rpc("sync_push_addons", payload)

    def push_collections(self, profile_index: int, collections: list) -> dict:
        return self.rpc("sync_push_collections", {"p_profile_id": profile_index, "p_collections_json": collections})

    def pull_settings(self, profile_index: int, platform: str) -> tuple[dict, str | None]:
        data = self.rpc("sync_pull_profile_settings_blob", {"p_profile_id": profile_index, "p_platform": platform})
        row = data if isinstance(data, dict) else {}
        if isinstance(row.get("data"), list) and row["data"]:
            row = row["data"][0]
        blob = row.get("settings_json") or {}
        return blob, row.get("updated_at")

    def push_settings(self, profile_index: int, blob: dict, platform: str, updated_at: str | None) -> dict:
        payload = {"p_profile_id": profile_index, "p_settings_json": blob, "p_platform": platform}
        if updated_at:
            payload["p_expected_updated_at"] = updated_at
            return self.rpc("sync_push_profile_settings_blob_guarded", payload)
        return self.rpc("sync_push_profile_settings_blob", payload)


class AIOMetadata:
    def __init__(self, base: str, admin_key: str):
        self.base = base.rstrip("/")
        self.admin_key = admin_key

    def save(self, config: dict, password: str, user_uuid: str | None = None) -> dict:
        payload = {"config": config, "password": password}
        if user_uuid:
            # `/api/config/save` only creates: a second POST with the same password is refused with
            # "Saving creates a new configuration; change an existing one through
            # /api/config/update/:userUUID". A re-run therefore updates in place, which is also what
            # keeps one Member on one configuration instead of minting a new one per run.
            status, data = _request("PUT", f"{self.base}/api/config/update/{user_uuid}", payload,
                                    {"x-admin-key": self.admin_key}, timeout=120)
        else:
            status, data = _post(f"{self.base}/api/config/save", payload,
                                 {"x-admin-key": self.admin_key}, timeout=120)
        if not data.get("installUrl"):
            raise StepError("aiometadata-save", f"no installUrl (http {status})")
        return {"user_uuid": data.get("userUUID") or user_uuid, "install_url": data.get("installUrl")}

    def delete(self, user_uuid: str, password: str) -> None:
        req = urllib.request.Request(
            f"{self.base}/api/config/delete-user/{user_uuid}",
            data=json.dumps({"password": password}).encode(),
            method="DELETE",
        )
        req.add_header("Content-Type", "application/json")
        req.add_header("x-admin-key", self.admin_key)
        try:
            urllib.request.urlopen(req, timeout=TIMEOUT).close()
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise StepError("aiometadata-delete", f"{exc.code}") from None


class AIOStreams:
    def __init__(self, base: str, access_key: str):
        self.base = base.rstrip("/")
        self.access_key = access_key

    def create(self, config: dict, password: str) -> dict:
        """Create a member config from a full config body (not a presets-only pack).

        The body is a clone of the reference config with identity fields stripped:
        a presets-only body leaves the member with no debrid services, which makes
        Meteor fall back to P2P and strips the formatter/sort/filter layers.
        """
        body = dict(config)
        body["accessKey"] = self.access_key
        _status, data = _post(f"{self.base}/api/v1/user", {"config": body, "password": password}, {}, timeout=180)
        data = data.get("data") or data
        uuid = data.get("uuid")
        enc = data.get("encryptedPassword")
        if not uuid or not enc:
            raise StepError("aiostreams-create", "create returned no uuid/encryptedPassword")
        return {"uuid": uuid, "url": f"{self.base}/stremio/{uuid}/{enc}/manifest.json"}


class Manager:
    """AIOManager's internal chain-registration route (ADR 027, `aiomanager` on sharednet).

    Reached container-to-container on the port the app actually listens on (1610), never through
    Godoxy. A 409 means the Watchly URL matched no managed account; that is a hard failure, because
    a Setup that is not registered is reverted within one scan.
    """

    def __init__(self, base: str, secret: str):
        self.base = base.rstrip("/")
        self._secret = secret

    def _call(self, payload: dict) -> dict:
        try:
            _status, data = _post(
                f"{self.base}/api/internal/account-chain", payload,
                {"x-internal-secret": self._secret}, timeout=30,
            )
        except StepError as exc:
            raise StepError("register", f"manager refused the chain: {exc}") from None
        if not data.get("ok"):
            raise StepError("register", f"manager refused the chain: {data}")
        return data

    def register(self, watchly_url: str, rows: list[dict], chains: list[dict]) -> dict:
        return self._call({"action": "register", "watchly_url": watchly_url, "rows": rows, "chains": chains})

    def ensure(self, **payload) -> dict:
        """ADR 028: resolve or create the Managed Account, then register the chain (one call)."""
        return self._call({"action": "ensure", **payload})

    def native_session(self, account_id: str, connection_id: str, email: str, password: str,
                       profile_index: int, sync_user: str = "") -> dict:
        """Hand the session to AIOManager's own login path (no hand-written credentials).

        POST /api/providers/nuvio/auth authenticates, then
        POST /api/providers/connections/:id/credentials stores it exactly as the dashboard does:
        credential_type 'nuvio', row id 'nuvio:<account>:<connection>', bundle with a refresh
        token. Anything else is a foreign object to the app's sync and token management.
        """
        headers = {"x-internal-secret": self._secret,
                   "x-sync-user": sync_user or os.environ.get("AIOM_SYNC_USER", "")}
        _status, auth = _post(f"{self.base}/api/providers/nuvio/auth",
                              {"email": email, "password": password}, headers, timeout=60)
        tokens = (auth or {}).get("tokens") or {}
        if not tokens.get("accessToken"):
            raise StepError("register", f"manager could not authenticate the member: {auth}")
        profile_id = None
        for row in auth.get("profiles") or []:
            idx = row.get("profile_index", row.get("profileIndex"))
            if idx == profile_index:
                profile_id = row.get("id") or row.get("uuid")
                break
        credential = {
            "accessToken": tokens.get("accessToken"),
            "refreshToken": tokens.get("refreshToken"),
            "expiresAt": tokens.get("expiresAt"),
            "profileId": profile_id,
            "baseUrl": None,
            "publishableKey": None,
        }
        _status, stored = _post(f"{self.base}/api/providers/connections/{connection_id}/credentials",
                                {"accountId": account_id, "credentialType": "nuvio", "credential": credential},
                                headers, timeout=60)
        if not (stored or {}).get("ok"):
            raise StepError("register", f"manager refused the session: {stored}")
        # The tokens stay in memory for this request only (ADR 028): later steps need them to
        # describe the same session to the cloud-state and import-file builders.
        return {"account_id": account_id, "connection_id": connection_id,
                "access_token": credential["accessToken"],
                "refresh_token": credential["refreshToken"],
                "expires_at": credential["expiresAt"],
                "has_refresh": bool(credential["refreshToken"]), "profile_id": profile_id}

    def list(self) -> dict:
        """ADR 029: every Managed Account with its chains and drift (no secrets)."""
        return self._call({"action": "list"})

    def sync_state(self, **payload) -> dict:
        """Spec 030 R2: put the account into the tenant's cloud state (best effort)."""
        return self._call({"action": "sync-state", **payload})

    def session_live(self, account_id: str, connection_id: str) -> dict:
        """Spec 032 T5: prove the session works by refreshing it, not by reading a stored token."""
        return self._call({"action": "session-live", "account_id": account_id, "connection_id": connection_id})

    def verify_visible(self, account_id: str, sync_user: str = "") -> dict:
        """Spec 032 T4: read the account list back out of the tenant blob.

        The write returning ok is not evidence; this asks AIOManager to decrypt the row the
        dashboard renders and say whether the account id is in it.
        """
        return self._call({"action": "verify-visible", "account_id": account_id, "sync_user": sync_user})

    def set_paused_by_account(self, account_id: str, paused: bool) -> dict:
        return self._call({"action": "pause" if paused else "resume", "account_id": account_id})

    def set_paused(self, watchly_url: str, paused: bool) -> dict:
        return self._call({"action": "pause" if paused else "resume", "watchly_url": watchly_url})


class Watchly:
    def __init__(self, base: str):
        self.base = base.rstrip("/")

    def create(self, payload: dict) -> dict:
        _status, data = _post(f"{self.base}/tokens/", payload, {}, timeout=120)
        token = data.get("token")
        if not token:
            raise StepError("watchly-create", "no token returned")
        return {"token": token, "url": data.get("manifestUrl") or f"{self.base}/{token}/manifest.json"}
