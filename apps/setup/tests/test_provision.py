"""Provisioner seam: `Provision.run()` with all five HTTP clients faked.

No network, no FastAPI, no cryptography — `receipt` is replaced with an in-memory double before
`provisioner` is imported, so this runs on a bare python3.

    python3 -m unittest discover -s docker/compose/setup/tests -v
"""
from __future__ import annotations

import os
import sys
import types
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(APP))

OWNER_KEY = "owner-mdblist-key"
os.environ.update({
    "NUVIO_SUPABASE_ANON_KEY": "anon",
    "AIOM_ADMIN_KEY": "admin",
    "AIO_ACCESS_KEY": "access",
    "TMDB_KEY": "tmdb",
    "TVDB_KEY": "tvdb",
    "POSTERS_URL": "https://posters.example/{imdb}.jpg",
    "AIOM_BASE": "https://local.example",
    "AIOM_PUBLIC_BASE": "https://public.example",
    # The metadata app is a different service from the internal chain API, so it has its own
    # base; without this the client falls back to the real public host.
    "AIOM_METADATA_BASE": "https://local.example",
    "AIO_SHARED_URL": "https://streams.example/stremio/shared/pw/manifest.json",
    "AIO_SHARED_BACKUP_URL": "https://streams-backup.example/stremio/backup/pw/manifest.json",
    "MANAGER_BASE": "http://manager:1610",
    "INTERNAL_CHAIN_SECRET": "secret",
    "OWNER_MDBLIST_KEY": OWNER_KEY,
})

# In-memory receipt, installed before `provisioner` imports it.
RECEIPTS: dict[str, dict] = {}
receipt_mod = types.ModuleType("receipt")


def _get(uid, profile_index=1):
    key = (uid, int(profile_index))
    return dict(RECEIPTS[key]) if key in RECEIPTS else None


def _save(uid, profile_index=1, **fields):
    RECEIPTS.setdefault((uid, int(profile_index)), {"nuvio_user_id": uid, "profile_index": int(profile_index)}).update(fields)


receipt_mod.get = _get
receipt_mod.save = _save
sys.modules["receipt"] = receipt_mod

import provisioner  # noqa: E402


class FakeNuvio:
    instances: list["FakeNuvio"] = []

    def __init__(self, email, password, publishable, base):
        self.email = email
        self.session = {}
        self.addons = []
        self.base = base
        self.publishable_key = publishable
        FakeNuvio.instances.append(self)

    def login(self):
        self.session = {"access_token": "a", "refresh_token": "r", "expires_at": 1, "user_id": "u1"}
        return self.session

    def profiles(self):
        return [{"profile_index": 1, "name": "Profile 1"}]

    def profile_index(self):
        return 1

    def profile_uuid(self, index):
        return "0e5f2a44-1111-4c3d-9a01-abcdef123456"

    def push_addons(self, index, addons):
        self.addons = addons

    def patch_profile(self, *a, **k):
        return {"name": k.get("name")}

    def push_collections(self, *a, **k):
        pass

    def pull_settings(self, index, platform):
        return {}, None

    def push_settings(self, *a, **k):
        pass


class FakeAIOM:
    calls: list[dict] = []
    fail_public = False

    def __init__(self, base, key):
        self.base = base

    def save(self, config, password, user_uuid=None):
        if FakeAIOM.fail_public and "public" in self.base:
            raise provisioner.StepError("aiometadata", "401 unauthorized")
        self.calls.append({"base": self.base, "uuid": user_uuid, "mdblist": config["apiKeys"]["mdblist"]})
        uuid = user_uuid or ("public-uuid" if "public" in self.base else "local-uuid")
        return {"user_uuid": uuid, "install_url": f"{self.base}/stremio/{uuid}/pw/manifest.json"}


class FakeAIOStreams:
    created: list[dict] = []

    def __init__(self, base, key):
        self.base = base

    def create(self, config, password):
        FakeAIOStreams.created.append({"base": self.base})
        return {"uuid": "streams-uuid", "url": f"{self.base}/stremio/streams-uuid/pw/manifest.json"}


class FakeWatchly:
    created = 0

    def __init__(self, base):
        self.base = base

    def create(self, payload):
        FakeWatchly.created += 1
        return {"token": f"tok{FakeWatchly.created}", "url": f"{self.base}/tok{FakeWatchly.created}/manifest.json"}


class FakeManager:
    instances: list["FakeManager"] = []
    fail = False
    cloud_fail = False
    invisible = False
    blob_unreadable = False
    dead_session = False

    def __init__(self, base, secret):
        self.base = base
        self.registered = []
        self.paused = []
        FakeManager.instances.append(self)

    def ensure(self, **payload):
        if FakeManager.fail:
            raise provisioner.StepError("register", "403 denied")
        self.registered.append(payload)
        # The provisioner refuses a registration that returns no connection id ("the session has no
        # owner"), because the credential row and both rules are keyed by it. This double predates
        # that contract and returned only accountId, which made five tests red for a shape nothing
        # else in the system produces.
        return {"ok": True, "changed": True, "created": True, "accountId": "acct1", "connectionId": "conn1"}

    def register(self, watchly_url, rows, chains):
        self.registered.append({"watchly_url": watchly_url, "rows": rows, "chains": chains})
        return {"ok": True, "changed": True, "accountId": "acct1", "connectionId": "conn1"}

    def sync_state(self, **payload):
        if FakeManager.cloud_fail:
            raise provisioner.StepError("sync-state", "no tenant key")
        self.cloud = payload
        return {"ok": True, "written": True, "accounts": 8}

    def session_live(self, account_id, connection_id):
        """Spec 032 T5: liveness is the refresh returning a token."""
        self.sessions = getattr(self, "sessions", [])
        self.sessions.append({"account_id": account_id, "connection_id": connection_id})
        if getattr(FakeManager, "dead_session", False):
            return {"ok": True, "live": False, "error": "refresh rejected"}
        return {"ok": True, "live": True, "token_length": 902}

    def verify_visible(self, account_id, sync_user=""):
        """Spec 032 T4: the read-back that decides 'visible in AIOManager'."""
        self.verified = getattr(self, "verified", [])
        self.verified.append({"account_id": account_id, "sync_user": sync_user})
        if getattr(FakeManager, "blob_unreadable", False):
            return {"ok": True, "present": False, "server_present": True,
                    "skipped": "client state is not server-readable (envelope has no data)"}
        if getattr(FakeManager, "invisible", False):
            return {"ok": True, "present": False, "server_present": False, "accounts": 8}
        return {"ok": True, "present": True, "server_present": True, "accounts": 8}

    def set_paused(self, watchly_url, paused):
        self.paused.append(paused)
        return {"ok": True}

    def native_session(self, account_id, connection_id, email, password, profile_index, sync_user=""):
        # Added to the manager client when setup began handing the member's Nuvio session to
        # AIOManager's own login path. The double predates it, so every run died at 'register' with
        # AttributeError — five red tests that said nothing about the product.
        self.sessions = getattr(self, "sessions", [])
        self.sessions.append({
            "account_id": account_id, "connection_id": connection_id,
            "profile_index": profile_index, "sync_user": sync_user,
        })
        # Same shape the manager client returns: the run keeps the tokens in memory for this request
        # so the cloud-state payload can describe the same session (ADR 028).
        return {"account_id": account_id, "connection_id": connection_id,
                "access_token": "access-token-u1", "refresh_token": "refresh-token-u1",
                "expires_at": "2030-01-01T00:00:00Z", "has_refresh": True, "profile_id": "prof-1"}


class ProvisionTest(unittest.TestCase):
    def setUp(self):
        RECEIPTS.clear()
        FakeAIOM.calls = []
        FakeAIOStreams.created = []
        FakeWatchly.created = 0
        FakeManager.instances = []
        FakeManager.fail = False
        FakeManager.cloud_fail = False
        FakeManager.invisible = False
        FakeManager.dead_session = False
        FakeAIOM.fail_public = False
        FakeNuvio.instances = []
        provisioner.Nuvio = FakeNuvio
        provisioner.AIOMetadata = FakeAIOM
        provisioner.AIOStreams = FakeAIOStreams
        provisioner.Watchly = FakeWatchly
        provisioner.Manager = FakeManager
        # no network in tests: a manifest-shaped entry without the fetch
        provisioner.addon_entry = lambda name, url: {
            "name": name, "url": url, "transportUrl": url,
            "manifestId": f"{name.lower().replace(' ', '')}:1.0.0",
            "manifest": {"id": name.lower().replace(' ', ''), "version": "1.0.0"},
            "flags": {"enabled": "backup" not in name.lower()},
            "metadata": {"customName": name, "lastUpdated": 0},
        }

    def run_setup(self, mdblist="member-key", gemini="", profile_index=1):
        return provisioner.Provision("m@example.com", "pw", mdblist, gemini, "VoiceAssistant",
                                     profile_index=profile_index).run()

    def test_full_run_registers_both_chains(self):
        result = self.run_setup()
        self.assertTrue(result["ok"], result["steps"])
        manager = FakeManager.instances[0]
        self.assertEqual(len(manager.registered), 1)
        call = manager.registered[0]
        self.assertEqual([r["name"] for r in call["rows"]],
                         ["Watchly", "AIOMetadata", "AIOMetadata (Backup)",
                          "AIOStreams", "AIOStreams (Backup)", "OpenSubtitles v3"])
        self.assertIn("watchly", call["watchly_url"])
        aiom_chain, streams_chain = call["chains"]
        self.assertTrue(aiom_chain["active"].startswith("https://local.example"))
        self.assertIn("public.example", aiom_chain["urls"][1])
        self.assertEqual(streams_chain["urls"], [
            "https://streams.example/stremio/shared/pw/manifest.json",
            "https://streams-backup.example/stremio/backup/pw/manifest.json",
        ])
        rec = RECEIPTS[("u1", 1)]
        self.assertEqual(rec["aiomanager_account_id"], "acct1")
        self.assertIn("public.example", rec["aiom_backup_url"])
        self.assertTrue(rec["key_fingerprint"])

    def test_shared_streams_create_no_config(self):
        self.run_setup()
        self.assertEqual(FakeAIOStreams.created, [])

    def test_rerun_with_same_keys_reuses_watchly_and_twin(self):
        self.run_setup()
        self.assertEqual(FakeWatchly.created, 1)
        first_public = [c for c in FakeAIOM.calls if "public" in c["base"]][0]["uuid"]
        self.run_setup()
        self.assertEqual(FakeWatchly.created, 1, "second run must not mint a new Watchly token")
        second_public = [c for c in FakeAIOM.calls if "public" in c["base"]][-1]["uuid"]
        self.assertEqual(second_public, "public-uuid", "twin uuid is reused from the stored URL")
        self.assertIn("public-uuid", RECEIPTS[("u1", 1)]["aiom_backup_url"])
        self.assertEqual(len(FakeManager.instances[-1].registered), 1)

    def test_changed_mdblist_mints_a_new_watchly_token(self):
        self.run_setup(mdblist="key-one")
        self.run_setup(mdblist="key-two")
        self.assertEqual(FakeWatchly.created, 2)

    def test_owner_key_is_refused_before_any_write(self):
        result = self.run_setup(mdblist=OWNER_KEY)
        self.assertFalse(result["ok"])
        self.assertEqual(result["steps"][-1]["step"], "keys")
        self.assertEqual(FakeNuvio.instances, [])
        self.assertEqual(FakeAIOM.calls, [])

    def test_registration_failure_pauses_rules_and_is_reported(self):
        FakeManager.fail = True
        result = self.run_setup()
        self.assertFalse(result["ok"])
        self.assertEqual(result["steps"][-1]["step"], "register")
        manager = FakeManager.instances[0]
        self.assertEqual(manager.paused, [True], "rules must be paused so nothing reverts")

    def test_unchanged_registration_result_is_recorded(self):
        self.run_setup()
        self.assertEqual(RECEIPTS[("u1", 1)]["aiomanager_account_id"], "acct1")

    def test_twin_failure_degrades_instead_of_failing(self):
        FakeAIOM.fail_public = True
        result = self.run_setup()
        self.assertTrue(result["ok"], result["steps"])
        call = FakeManager.instances[0].registered[0]
        self.assertEqual(len(call["chains"][0]["urls"]), 1, "metadata chain becomes single-member")
        self.assertEqual([r["name"] for r in call["rows"]],
                         ["Watchly", "AIOMetadata", "AIOStreams", "AIOStreams (Backup)", "OpenSubtitles v3"])
        self.assertNotIn("aiom_backup_url", RECEIPTS[("u1", 1)])
        self.assertIn("twin skipped", result["steps"][2]["detail"])

    def test_ensure_carries_the_member_identity(self):
        result = self.run_setup(profile_index=2)
        self.assertTrue(result["ok"], result["steps"])
        call = FakeManager.instances[0].registered[0]
        self.assertEqual(call["sub"], "u1", "the Nuvio user id is the account's stable sub")
        self.assertEqual(call["profile_index"], 2)
        self.assertEqual(call["nuvio_auth_key"], "a", "the member's own session, not a stored token")
        self.assertEqual(call["sync_user"], "00000000-0000-4000-8000-000000000023",
                         "one tenant: every Managed Account belongs to Owner's only login")
        self.assertTrue(call["addon_list"], "creation needs the canonical list in the same call")
        # The whole session, so the account can be refreshed later (ticket: expired session).
        self.assertEqual(call["nuvio_refresh_token"], "r", "a refresh token is what keeps the row alive")
        self.assertEqual(call["nuvio_expires_at"], 1)
        self.assertEqual(call["nuvio_publishable_key"], "anon")
        self.assertTrue(call["nuvio_base_url"].startswith("http"))

    def test_two_profiles_of_one_user_keep_separate_receipts(self):
        self.assertTrue(self.run_setup(profile_index=1)["ok"])
        self.assertTrue(self.run_setup(profile_index=2)["ok"])
        self.assertIn(("u1", 1), RECEIPTS)
        self.assertIn(("u1", 2), RECEIPTS, "profile 2 must not overwrite profile 1")


    def test_cloud_state_merges_after_a_successful_register(self):
        result = self.run_setup()
        step = [x for x in result["steps"] if x["step"] == "cloud state"][-1]
        self.assertEqual(step["detail"], "merged")
        payload = FakeManager.instances[0].cloud
        self.assertEqual(payload["account_id"], "acct1")
        self.assertEqual(payload["sub"], "u1")
        self.assertEqual(len(payload["chains"]), 2, "both failover pairs reach the dashboard")
        self.assertTrue(payload["refresh_token"])

    def test_session_live_asks_for_a_refresh(self):
        """Spec 032 T5: 'session live' must come from a refresh, not from a stored string."""
        result = self.run_setup()
        step = [x for x in result["steps"] if x["step"] == "session live"][-1]
        self.assertTrue(step["ok"], step["detail"])
        self.assertIn("902", step["detail"])
        sent = FakeManager.instances[0].sessions[-1]
        self.assertEqual(sent["connection_id"], "conn1", "the refresh names the connection it refreshes")

    def test_a_dead_session_is_red_on_the_receipt_but_not_a_failed_run(self):
        FakeManager.dead_session = True
        try:
            result = self.run_setup()
        finally:
            FakeManager.dead_session = False
        self.assertTrue(result["ok"], "a refresh failure never undoes a registered member")
        step = [x for x in result["steps"] if x["step"] == "session live"][-1]
        self.assertFalse(step["ok"])
        self.assertIn("refresh rejected", step["detail"])

    def test_visible_step_reads_the_blob_back(self):
        """Spec 032 T4: 'visible in AIOManager' is a read-back, not the write's own return value."""
        result = self.run_setup()
        step = [x for x in result["steps"] if x["step"] == "visible in AIOManager"][-1]
        self.assertTrue(step["ok"], step["detail"])
        self.assertIn("acct1", step["detail"][:20] + step["detail"], "the step names the account")
        sent = FakeManager.instances[0].verified[-1]
        self.assertEqual(sent["account_id"], "acct1")
        self.assertEqual(sent["sync_user"], "00000000-0000-4000-8000-000000000023",
                         "the read-back asks the same tenant the write used")

    def test_an_invisible_member_is_red_on_the_receipt_but_not_a_failed_run(self):
        FakeManager.invisible = True
        try:
            result = self.run_setup()
        finally:
            FakeManager.invisible = False
        self.assertTrue(result["ok"], "the chain is registered and enforcing; the member keeps it")
        step = [x for x in result["steps"] if x["step"] == "visible in AIOManager"][-1]
        self.assertFalse(step["ok"], "an account missing from the store must be visible on the receipt")
        self.assertIn("not in the canonical store", step["detail"])

    def test_an_unreadable_blob_passes_when_the_canonical_row_is_there(self):
        """ADR 029: the dashboard list is client-side, so a tenant row with no `data` envelope is
        normal. A member the reconciler can see must not be red just because the E2E blob cannot
        be read — the detail names the gap instead."""
        FakeManager.blob_unreadable = True
        try:
            result = self.run_setup()
        finally:
            FakeManager.blob_unreadable = False
        self.assertTrue(result["ok"])
        step = [x for x in result["steps"] if x["step"] == "visible in AIOManager"][-1]
        self.assertTrue(step["ok"], step["detail"])
        self.assertIn("server-known", step["detail"])
        self.assertIn("not readable", step["detail"], "the gap is named, not hidden")

    def test_cloud_state_is_best_effort(self):
        FakeManager.cloud_fail = True
        result = self.run_setup()
        self.assertTrue(result["ok"], "a blob failure never fails the member")
        step = [x for x in result["steps"] if x["step"] == "cloud state"][-1]
        self.assertIn("skipped", step["detail"])

if __name__ == "__main__":
    unittest.main()
