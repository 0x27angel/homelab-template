"""A Provision: eight idempotent steps that build one Member's Setup."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from pathlib import Path


from clients import AIOMetadata, AIOStreams, Manager, Nuvio, StepError, Watchly, addon_entry
import receipt
from poster_config import apply_posters, watchly_template

ASSETS = Path(__file__).parent / "assets"
BADGE_URL = "https://raw.githubusercontent.com/owner/nuvio-template/main/badge.json"
OPENSUBTITLES = "https://opensubtitles-v3.strem.io/manifest.json"
# Public AIOMetadata twin: the same config, the same Member keys, on the instance used when
# example.com is unreachable (ADR 027). Unset means "no twin yet" and the chain is single-member.
AIOM_PUBLIC_BASE = os.environ.get("AIOM_PUBLIC_BASE", "").rstrip("/")
# Shared streams config: no per-Member key lives in AIOStreams (debrid is instance-wide), so every
# Member points at the same pair. Unset keeps the legacy per-Member creation path.
AIO_SHARED_URL = os.environ.get("AIO_SHARED_URL", "")
AIO_SHARED_BACKUP_URL = os.environ.get("AIO_SHARED_BACKUP_URL", "")
# The single AIOManager tenant every Managed Account belongs to (ADR 028). One account, many
# Nuvio accounts — never a second login.
SYNC_USER = os.environ.get("AIOM_SYNC_USER", "00000000-0000-4000-8000-000000000023")
# Full reference config (Owner's live AIOStreams config), exported to the setup
# service's data volume. Contains the shared debrid credentials, so it lives
# outside git. A presets-only pack cannot work: with no services, Meteor falls
# back to P2P streams and the formatter/sort/filter layers are missing.
BASE_CONFIG = Path(os.environ.get("AIO_BASE_CONFIG", "/data/streams-base.json"))

# Member-facing failure text. The exact upstream error still goes into the
# receipt's `raw` field for Owner, but the page only says which step stopped and
# what the member can do about it.
FAIL_HINTS = {
    "config": "This service is missing a setting. Send Owner the code.",
    "keys": "That MDBList key is Owner's. Make your own free key at mdblist.com and paste that one.",
    "login": "Nuvio didn't accept that email and password. Check them at nuvio.tv, then try again.",
    "aiometadata": "The catalog setup couldn't be saved. Try again in a minute.",
    "aiostreams": "The stream setup couldn't be created. Try again in a minute.",
    "watchly": "The recommendations add-on couldn't be created. Try again in a minute.",
    "addons": "The add-ons couldn't be saved to your Nuvio account. Try again.",
    "collections": "The collections couldn't be imported. Try again.",
    "badges": "The badge settings couldn't be saved. You can still paste the badge address in the app (step 5).",
    # No retry worker exists (#113), so this must not promise one. It says what the member can
    # actually do: press the button again, which re-runs the same update-in-place path.
    "register": "Your setup was built, but it couldn't be switched on yet. Press the button again in a couple of minutes — it updates this same setup rather than making a new one.",
}
DEFAULT_FAIL_HINT = "That step didn't finish. Try again; if it repeats, send Owner the code."

# Profile naming. The Nuvio client shows "Profile 1" when the backend has no
# row, so that pattern is the default we are willing to overwrite; anything else
# is left alone unless it is the name this setup wrote on a previous run.
DEFAULT_PROFILE_RE = re.compile(r"^profile( \d+)?$", re.IGNORECASE)
DEFAULT_PROFILE_NAMES = {"", "default", "main", "my profile"}
PROFILE_COLORS = ("#3B82F6", "#8B5CF6", "#EC4899", "#EF4444",
                  "#F59E0B", "#10B981", "#14B8A6", "#6366F1")


def profile_color(name: str) -> str:
    digest = int(hashlib.sha256(name.encode("utf-8")).hexdigest(), 16)
    return PROFILE_COLORS[digest % len(PROFILE_COLORS)]


def member_stream_config(display_name: str) -> dict:
    if not BASE_CONFIG.exists():
        raise StepError("aiostreams-base", f"reference config missing at {BASE_CONFIG}")
    config = json.loads(BASE_CONFIG.read_text())
    for key in ("uuid", "linkedAccounts"):
        config.pop(key, None)
    config["addonName"] = f"Owner's Setup — {display_name}"
    return config


def _uuid_from_url(url: str | None) -> str | None:
    """The config uuid inside an install URL, so a re-run updates the same config."""
    if not url:
        return None
    parts = [p for p in url.split("?")[0].split("/") if p]
    if "stremio" in parts:
        i = parts.index("stremio")
        if i + 1 < len(parts):
            return parts[i + 1]
    return None


def build_config(keys: dict) -> dict:
    base = json.loads((ASSETS / "base-config.json").read_text())
    # The pattern carries the PostersPlus access key, so the asset holds a sentinel and the
    # real URL arrives as POSTERS_URL (sops -> .env). See poster_config.py.
    apply_posters(base, os.environ)
    template = json.loads((ASSETS / "aiometadata-setup.json").read_text())["template"]
    lineup = set((template.get("lineup") or {}).get("catalogIds") or [])
    catalogs = []
    present = set()
    for cat in template["catalogs"]:
        entry = dict(cat)
        entry["showInHome"] = f"{entry['id']}:{entry['type']}" in lineup
        catalogs.append(entry)
        present.add((entry["id"], entry["type"]))
    # The template is a curated subset: it can name lineup rows it does not
    # itself carry (tmdb.trending, tmdb.top). Restore those from the base config
    # so the home rows the lineup asks for actually exist.
    for cat in base.get("catalogs") or []:
        key = f"{cat.get('id')}:{cat.get('type')}"
        if key in lineup and (cat.get("id"), cat.get("type")) not in present:
            entry = dict(cat)
            entry["showInHome"] = True
            catalogs.append(entry)
            present.add((entry.get("id"), entry.get("type")))
    base["catalogs"] = catalogs
    base["catalogSetupComplete"] = True
    for name in ("providers", "artProviders", "search", "mal", "tmdb", "language", "ageRating", "sfw", "includeAdult"):
        if name in template.get("settings", {}):
            base[name] = template["settings"][name]
    base.setdefault("apiKeys", {}).update(
        {
            "tmdb": keys.get("tmdb", ""),
            "tvdb": keys.get("tvdb", ""),
            "mdblist": keys.get("mdblist", ""),
            "gemini": keys.get("gemini", ""),
        }
    )
    return base


def _badge_key(blob: dict) -> str | None:
    settings = ((blob.get("features") or {}).get("stream_badge_settings") or {})
    for key, value in settings.items():
        if isinstance(value, str) and value.endswith(".json"):
            return key
    return None


class Provision:
    def __init__(self, email: str, password: str, mdblist: str, gemini: str, display_name: str = "",
                 profile_index: int = 1):
        self.email = email
        self._password = password
        # Spec 031: where the browser-importable file lives (host: ./data/pending-accounts.json).
        self.mdblist = mdblist
        self.gemini = gemini
        self.display_name = display_name or email.split("@")[0]
        # ADR 028: one Nuvio profile = one Managed Account. The form carries the choice; a run
        # that predates the picker provisions profile 1, which is what it always did.
        self.profile_index = int(profile_index or 1)
        self._access_token = None
        self.steps: list[dict] = []
        self.nuvio = None
        self.aiom = None
        self.aio = None
        self.watchly = None
        self.manager = None
        self.key_fingerprint = hashlib.sha256(f"{mdblist}\n{gemini}".encode()).hexdigest()[:16]
        self._previous_fingerprint = ""
        self._previous_display_name = None
        self.record: dict = {}

    def _build_clients(self) -> None:
        """Build the HTTP clients only once the cheap checks have passed.

        A run refused at `step_keys` must not have constructed a Nuvio session or read the
        instance secrets — the guard's whole point is that nothing happens before it.
        """
        publishable = os.environ.get("NUVIO_SUPABASE_ANON_KEY") or os.environ.get("NUVIO_PUBLISHABLE_KEY")
        base = os.environ.get("NUVIO_SUPABASE_URL") or "https://api.nuvio.tv"
        if not publishable:
            raise StepError("config", "NUVIO_SUPABASE_ANON_KEY is not set for this service")
        self.nuvio = Nuvio(self.email, self._password, publishable, base)
        # Two services, two names (#109/#104). AIOM_BASE is the internal AIOManager chain API
        # (http://aiomanager:1610); AIOMetadata is a different app on the public host. Both used
        # to read AIOM_BASE, so fixing one broke the other: the metadata save landed on
        # aiomanager and came back 404 "API route POST:/api/config/save not found".
        metadata_base = (os.environ.get("AIOM_METADATA_BASE")
                         or os.environ.get("AIOM_PUBLIC_BASE")
                         or "https://aiometadata.example.com")
        self.aiom = AIOMetadata(metadata_base, os.environ["AIOM_ADMIN_KEY"])
        self.aio = AIOStreams(os.environ.get("AIO_BASE", "https://aiostreams.example.com"), os.environ["AIO_ACCESS_KEY"])
        self.watchly = Watchly(os.environ.get("WATCHLY_BASE", "https://watchly.example.com"))
        secret = os.environ.get("INTERNAL_CHAIN_SECRET")
        self.manager = Manager(os.environ.get("MANAGER_BASE", "http://aiomanager:1610"), secret) if secret else None

    # -- plumbing ---------------------------------------------------------
    def _step(self, name: str, ok: bool, detail: str) -> None:
        self.steps.append({"step": name, "ok": ok, "detail": detail[:300]})
        uid = self.record.get("nuvio_user_id")
        if uid:
            receipt.save(uid, steps=self.steps, status="running")

    def _fail(self, step: str, detail: str) -> dict:
        hint = FAIL_HINTS.get(step, DEFAULT_FAIL_HINT)
        self.steps.append({"step": step, "ok": False, "detail": hint, "raw": detail[:300]})
        uid = self.record.get("nuvio_user_id")
        if uid:
            receipt.save(uid, status="failed", steps=self.steps)
        return {"ok": False, "steps": self.steps, "record": self.record}

    def run(self) -> dict:
        for fn in (
            self.step_keys,
            self.step_login,
            self.step_aiometadata,
            self.step_aiostreams,
            self.step_watchly,
            self.step_addons,
            self.step_collections,
            self.step_badges,
            self.step_register,
            self.step_cloud_state,
            self.step_session_live,
            self.step_visible,
        ):
            try:
                fn()
            except StepError as exc:
                name = fn.__name__[5:]
                detail = str(exc) if exc.step == name else f"{exc.step}: {exc}"
                return self._fail(name, detail)
            except Exception as exc:  # noqa: BLE001 - report, never leak secrets
                return self._fail(fn.__name__[5:], f"{type(exc).__name__}: {str(exc)[:200]}")
        self._save(status="done", steps=self.steps)
        return {"ok": True, "steps": self.steps, "record": self.record}

    def _save(self, **fields) -> None:
        receipt.save(self.record["nuvio_user_id"], self.record.get("profile_index", 1), **fields)

    # -- steps ------------------------------------------------------------
    def step_keys(self) -> None:
        """Refuse Owner's own MDBList key before any write: a shared key spends everyone's quota."""
        owner = (os.environ.get("OWNER_MDBLIST_KEY") or "").strip()
        if owner and hmac.compare_digest(self.mdblist.strip(), owner):
            raise StepError("keys", "that MDBList key is Owner's")
        self._step("keys", True, "own keys")

    def step_login(self) -> None:
        self._build_clients()
        try:
            session = self.nuvio.login()
        except StepError as exc:
            if "invalid_credentials" in str(exc):
                raise StepError(
                    "login",
                    "Nuvio rejected that email and password. Check both. If you sign in to "
                    "nuvio.tv with Google or Apple, set a password on the account first — "
                    "the setup uses the email/password login.",
                ) from None
            raise
        self.record["nuvio_user_id"] = session["user_id"]
        # Held for this request only: the account-creation call needs the member's Nuvio session.
        self._access_token = session.get("access_token")
        self._session = session
        existing = receipt.get(session["user_id"], self.profile_index) or {}
        # Capture what a previous run wrote before overwriting it: that is the
        # only name this setup is allowed to change on a re-run.
        self._previous_display_name = existing.get("display_name")
        self._previous_fingerprint = existing.get("key_fingerprint")
        self.record.update({k: v for k, v in existing.items() if v})
        self.record["email"] = self.email
        self.record["display_name"] = self.display_name
        self.record["profile_index"] = self.profile_index
        self._save(email=self.email, display_name=self.display_name, steps=self.steps)
        self.steps.append({"step": "login", "ok": True, "detail": f"profile {self.record['profile_index']}"})

    def step_aiometadata(self) -> None:
        config = build_config(
            {
                "tmdb": os.environ["TMDB_KEY"],
                "tvdb": os.environ["TVDB_KEY"],
                "mdblist": self.mdblist,
                "gemini": self.gemini,
            }
        )
        config["addonName"] = f"Owner's Setup — {self.display_name}"
        password = self.record.get("aiom_password") or secrets.token_urlsafe(18)
        saved = self.aiom.save(config, password, self.record.get("aiom_uuid"))
        self.record.update(aiom_uuid=saved["user_uuid"], aiom_password=password, aiom_url=saved["install_url"])
        self._save(aiom_uuid=saved["user_uuid"], aiom_password=password,
                     aiom_url=saved["install_url"], key_fingerprint=self.key_fingerprint)
        # The public twin: same config, same Member keys, on the instance that serves when
        # example.com is unreachable. Reusing the stored uuid keeps one twin per Member across
        # re-runs instead of a new one each time.
        twin_note = ""
        if AIOM_PUBLIC_BASE:
            try:
                twin = AIOMetadata(AIOM_PUBLIC_BASE, "").save(
                    config, password, _uuid_from_url(self.record.get("aiom_backup_url")))
            except StepError as exc:
                # Failover is best-effort; registration is the point. A member whose twin could not
                # be written still gets their own keys, with streams-only failover until it exists.
                self.record.pop("aiom_backup_url", None)
                twin_note = f", twin skipped ({str(exc)[:60]})"
            else:
                self.record.update(aiom_backup_url=twin["install_url"])
                self._save(aiom_backup_url=twin["install_url"])
                twin_note = "+ twin"
        self._step("aiometadata", True, f"{len(config['catalogs'])} catalogs{twin_note}")

    def step_aiostreams(self) -> None:
        # Streams carry no per-Member key: the debrid credentials are instance-wide, so every
        # Member points at the same pair (ADR 027). Creating a config per run only made orphans.
        if AIO_SHARED_URL:
            self.record["aio_url"] = AIO_SHARED_URL
            self._save(aio_url=AIO_SHARED_URL)
            self._step("aiostreams", True, "shared streams config")
            return
        password = self.record.get("aio_password") or secrets.token_urlsafe(18)
        config = member_stream_config(self.display_name)
        made = self.aio.create(config, password)
        self.record.update(aio_uuid=made["uuid"], aio_password=password, aio_url=made["url"])
        self._save(aio_uuid=made["uuid"], aio_password=password, aio_url=made["url"])
        self._step("aiostreams", True, f"{len(config.get('presets') or [])} sources, {len(config.get('services') or {})} services")

    def step_watchly(self) -> None:
        # Unchanged keys reuse the token. A changed MDBList key forces a new token (Watchly has no
        # update path) and the identity is keyed on Nuvio user+profile, so nothing is lost.
        if self.record.get("watchly_url") and self._previous_fingerprint == self.key_fingerprint:
            self._step("watchly", True, "reused with unchanged keys")
            return
        payload = {
            "nuvio_access_token": self.nuvio.session["access_token"],
            "nuvio_refresh_token": self.nuvio.session["refresh_token"],
            "nuvio_expires_at": self.nuvio.session["expires_at"],
            "nuvio_profile_id": self.record["profile_index"],
            "nuvio_profile_name": self.display_name,
            "watch_history_source": "nuvio",
            "tmdb_api_key": os.environ["TMDB_KEY"],
            "mdblist_api_key": self.mdblist,
            # empty is legal: Watchly then uses its own art instead of a pattern that cannot fill
            "poster_rating": {"provider": "custom",
                              "url_template": watchly_template(os.environ.get("POSTERS_URL", ""))},
        }
        if self.gemini:
            payload["llm"] = {"provider": "gemini", "api_key": self.gemini, "model": "gemini-3.5-flash"}
        made = self.watchly.create(payload)
        self.record.update(watchly_token=made["token"], watchly_url=made["url"])
        self._save(watchly_token=made["token"], watchly_url=made["url"])
        self._step("watchly", True, "account linked to Nuvio history")

    def step_addons(self) -> None:
        order = [
            ("Watchly", self.record["watchly_url"]),
            ("AIOMetadata", self.record["aiom_url"]),
            ("AIOStreams", self.record["aio_url"]),
            ("OpenSubtitles", OPENSUBTITLES),
        ]
        self.nuvio.push_addons(self.record["profile_index"], [{"name": n, "url": u} for n, u in order])
        # The push above is the first write that guarantees profile 1 exists, so
        # naming happens here rather than at login. A cosmetic failure must never
        # fail a setup that otherwise worked.
        try:
            note = self.name_profile()
        except Exception:  # noqa: BLE001 - naming is best-effort
            note = ""
        self._step("addons", True, "4 addons ordered" + (f", profile {note}" if note else ""))

    def name_profile(self) -> str:
        """Name profile 1 after the member, without ever renaming a profile they own."""
        target = self.record["profile_index"]
        rows = self.nuvio.profiles()
        if len(rows) != 1:
            return f"left alone ({len(rows)} profiles)"
        row = rows[0]
        if row.get("profile_index") != target:
            return f"left alone (profile {row.get('profile_index')})"
        current = (row.get("name") or "").strip()
        previous = getattr(self, "_previous_display_name", None)
        is_default = current.lower() in DEFAULT_PROFILE_NAMES or bool(DEFAULT_PROFILE_RE.match(current))
        if not is_default and current != (previous or ""):
            return f"left as {current!r}"
        wanted = self.display_name.strip()[:32]
        if current == wanted:
            return f"named {wanted!r}"
        updated = self.nuvio.patch_profile(target, name=wanted, avatar_color_hex=profile_color(wanted))
        if not updated:
            return "not found"
        if (updated.get("name") or "").strip() != wanted:
            return "rename unconfirmed"
        return f"named {wanted!r}"

    def step_collections(self) -> None:
        collections = json.loads((ASSETS / "collections.json").read_text())
        self.nuvio.push_collections(self.record["profile_index"], collections)
        folders = sum(len(c.get("folders") or []) for c in collections)
        self._step("collections", True, f"{len(collections)} collections / {folders} folders")

    def step_badges(self) -> None:
        for platform in ("tv", "mobile"):
            blob, updated_at = self.nuvio.pull_settings(self.record["profile_index"], platform)
            features = blob.setdefault("features", {})
            badges = features.setdefault("stream_badge_settings", {})
            key = _badge_key(blob) or "custom_badge_url"
            badges[key] = BADGE_URL
            self.nuvio.push_settings(self.record["profile_index"], blob, platform, updated_at)
        self._step("badges", True, "badge URL set on tv + mobile")

    def step_cloud_state(self) -> None:
        """Spec 030 R2 — the account must also exist where the dashboard reads it.

        Best effort by design: no tenant key, a duplicate identity, or a slow blob must never
        undo a member whose chain is already registered and enforcing.
        """
        if not self.manager:
            self.steps.append({"step": "cloud state", "ok": True, "detail": "skipped (no registration)"})
            return
        account_id = self.record.get("aiomanager_account_id")
        if not account_id:
            self.steps.append({"step": "cloud state", "ok": True, "detail": "skipped (no account id)"})
            return
        session = getattr(self, "_session", {}) or {}
        payload = {
            "sync_user": os.environ.get("AIOM_SYNC_USER", SYNC_USER),
            "account_id": account_id,
            "sub": self.record.get("nuvio_user_id"),
            "profile_index": self.profile_index,
            "name": self.display_name,
            "email": self.email,
            "nuvio_auth_key": session.get("access_token") or self._access_token,
            "refresh_token": session.get("refresh_token"),
            "expires_at": session.get("expires_at"),
            "connection_id": getattr(self, "_connection_id", "") or session.get("connection_id") or "",
            "addons": getattr(self, "_canonical_addons", []) or [],
            "chains": getattr(self, "_chains", []) or [],
        }
        try:
            out = self.manager.sync_state(**payload)
        except (StepError, AttributeError) as exc:
            self.steps.append({"step": "cloud state", "ok": True, "detail": f"skipped ({exc})"})
            return
        detail = "merged" if out.get("written") else f"skipped ({out.get('skipped', 'no change')})"
        self.steps.append({"step": "cloud state", "ok": True, "detail": detail})

    def step_visible(self) -> None:
        """Spec 032 T4 — the account must be findable, scored against the store that enforces it.

        The original check asked only the tenant blob (the decrypt the dashboard performs on
        load). That read can legitimately fail: a tenant row carrying no `data` envelope means the
        browser never pushed an E2E blob, which ADR 029 records as normal — the dashboard list is
        client-side and server writes do not move it. Scoring that as "not visible" red-flags a
        member who is registered and enforcing, so the route now also reports `server_present`
        (the canonical row the reconciler reads) and this step passes on it, naming the blob gap
        in the detail instead of hiding it.

        Best effort like cloud state: a failed check never undoes a member whose chain is already
        registered and enforcing — but a member absent from *both* stores is recorded with
        `ok: False`, so an invisible member is visible on the receipt too, and the hourly
        reconciliation re-asserts it (ADR 030).
        """
        account_id = self.record.get("aiomanager_account_id")
        if not self.manager or not account_id:
            self._step("visible in AIOManager", True, "skipped (not registered)")
            return
        try:
            out = self.manager.verify_visible(account_id, os.environ.get("AIOM_SYNC_USER", SYNC_USER))
        except (StepError, AttributeError) as exc:
            self._step("visible in AIOManager", False, f"unverified ({exc})")
            return
        blob_gap = out.get("skipped")
        if out.get("present"):
            self._step("visible in AIOManager", True,
                       f"account {account_id[:8]} in {out.get('accounts', '?')} accounts")
        elif out.get("server_present"):
            self._step("visible in AIOManager", True,
                       f"server-known; client blob not readable ({blob_gap or 'no data envelope'})")
        else:
            self._step("visible in AIOManager", False,
                       f"{account_id[:8]} is not in the canonical store ({blob_gap or 'missing'})")

    def step_session_live(self) -> None:
        """Spec 032 T5 — liveness is a fact about the credential, not a stored string.

        Registration stores a token; a token in a row proves nothing about whether the session
        still works. This asks AIOManager to refresh it through the same refresher the reconciler
        uses, so a run records `session live` only when a refresh actually returned a token. Same
        best-effort contract as visibility: red on the receipt, never undoes a registered member.
        """
        account_id = self.record.get("aiomanager_account_id")
        connection_id = getattr(self, "_connection_id", "")
        if not self.manager or not account_id or not connection_id:
            self._step("session live", True, "skipped (not registered)")
            return
        try:
            out = self.manager.session_live(account_id, connection_id)
        except (StepError, AttributeError) as exc:
            self._step("session live", False, f"unverified ({exc})")
            return
        if out.get("live"):
            self._step("session live", True, f"refreshed (token {out.get('token_length', '?')} chars)")
        else:
            self._step("session live", False, f"refresh failed: {out.get('error') or 'no token returned'}")

    def step_register(self) -> None:
        """Make this Setup the manager's canonical chain (ADR 027).

        AIOManager replays its own stored addon list on every scan, so a Setup it does not know
        about is reverted within the hour. This is the step that makes the Member's own keys stick.
        """
        if not self.manager:
            raise StepError("register", "registration is not configured (INTERNAL_CHAIN_SECRET)")
        aiom = self.record.get("aiom_url") or ""
        if not aiom or not self.record.get("watchly_url"):
            raise StepError("register", "receipt is missing the Watchly or AIOMetadata URL")

        # Real manifests, not bare urls: the dashboard renders v0.0.0 and refuses to match the
        # addon library when only {name,url} is stored (measured on the example account).
        rows = [addon_entry("Watchly", self.record["watchly_url"]),
                addon_entry("AIOMetadata", aiom)]
        aiom_chain = [aiom]
        if self.record.get("aiom_backup_url"):
            rows.append(addon_entry("AIOMetadata (Backup)", self.record["aiom_backup_url"]))
            aiom_chain.append(self.record["aiom_backup_url"])

        stream = self.record.get("aio_url") or ""
        stream_chain: list[str] = []
        if stream:
            rows.append(addon_entry("AIOStreams", stream))
            stream_chain = [stream]
            if AIO_SHARED_BACKUP_URL:
                rows.append(addon_entry("AIOStreams (Backup)", AIO_SHARED_BACKUP_URL))
                stream_chain.append(AIO_SHARED_BACKUP_URL)
        rows.append(addon_entry("OpenSubtitles v3", OPENSUBTITLES))

        chains = [{"urls": aiom_chain, "active": aiom}]
        if stream_chain:
            chains.append({"urls": stream_chain, "active": stream})

        # Kept for the cloud-state step: the same addons and the same chain pairs.
        self._canonical_addons = rows
        self._chains = chains

        try:
            out = self.manager.ensure(
                watchly_url=self.record["watchly_url"],
                sync_user=os.environ.get("AIOM_SYNC_USER", SYNC_USER),
                sub=self.record["nuvio_user_id"],
                profile_index=int(self.record.get("profile_index") or 1),
                # The member's Nuvio session, held for this request only (ADR 028): creating the
                # account means creating its rules, and a rule carries the account's auth key.
                nuvio_auth_key=self._access_token or "",
                # The whole session, not just the access token: server_credentials stores a
                # bundle so AIOManager can refresh it. A bare token reads as an expired session
                # as soon as it ages out.
                nuvio_refresh_token=(self.nuvio.session or {}).get("refresh_token") or "",
                nuvio_expires_at=(self.nuvio.session or {}).get("expires_at"),
                nuvio_base_url=self.nuvio.base,
                nuvio_publishable_key=self.nuvio.publishable_key,
                nuvio_profile_id=self.nuvio.profile_uuid(int(self.record.get("profile_index") or 1)),
                account_name=self.display_name,
                rows=rows,
                chains=chains,
                addon_list=rows,
            )
        except StepError as exc:
            # Pause the account's rules so nothing replays the old chain while this is retried.
            try:
                self.manager.set_paused(self.record["watchly_url"], True)
            except StepError:
                pass
            raise exc
        account_id = out.get("accountId")
        self.record["aiomanager_account_id"] = account_id
        self._save(aiomanager_account_id=account_id)
        # The session goes to AIOManager's own login path: it stores the credential exactly as
        # the dashboard does (nuvio type, nuvio:<account>:<connection> row, refresh token). A
        # hand-written row is a foreign object to the app's sync and token management.
        if not out.get("connectionId"):
            raise StepError("register", "registration returned no connection id, so the session has no owner")
        self._connection_id = out["connectionId"]
        try:
            self._session = self.manager.native_session(
                out["accountId"], out["connectionId"], self.email, self._password,
                int(self.record.get("profile_index") or 1),
                sync_user=os.environ.get("AIOM_SYNC_USER", SYNC_USER))
        except StepError as exc:
            raise StepError("register", f"session handover failed: {exc}") from None

        self._step("register", True, f"chain registered ({'updated' if out.get('changed') else 'unchanged'})")
