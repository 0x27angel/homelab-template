#!/usr/bin/env python3
"""Set the B2 bucket's hide window so pruned restic versions stop billing.

WHY: Backblaze B2 bills every object version, including versions hidden by a
`restic forget --prune`, for `daysFromHidingToDeleting` days. A nightly prune
with a 30-day window therefore bills a month of churn *on top of* the live
repository. Measured 2026-10-09: 9.47 GiB billed vs 6.31 GiB live, of which
3.16 GiB (33%) was hidden prune output — that is what re-tripped the account
storage cap and killed every offsite write for 11 nights.

The cap value itself is console-only (B2 exposes no API to read it), so the
lever is to keep the bill tracking the live repo rather than fighting a
ceiling we cannot see.

Credentials are read from the running `zerobyte` container, so nothing is
passed on the command line and no secret is printed. Idempotent.

Usage:
  python3 b2-hide-window.py                 # read-only: print current rules
  python3 b2-hide-window.py --apply         # set the 1-day window, then read back
  python3 b2-hide-window.py --apply --days 3
"""
import argparse
import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

BUCKET = os.environ.get("B2_BUCKET") or "your-b2-bucket-name"
AUTH = "https://api.backblazeb2.com/b2api/v3/b2_authorize_account"


def container_env(name):
    out = subprocess.run(
        ["docker", "inspect", "zerobyte", "--format", "{{range .Config.Env}}{{println .}}{{end}}"],
        capture_output=True, text=True, check=True).stdout
    for line in out.splitlines():
        if line.startswith(name + "="):
            return line.split("=", 1)[1]
    sys.exit("missing %s in the zerobyte container env" % name)


def call(url, payload=None, headers=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers or {},
                                 method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.status, json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:600].decode(errors="replace")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=1, help="daysFromHidingToDeleting (default 1)")
    ap.add_argument("--cancel-unfinished-days", type=int, default=7,
                    help="daysFromStartingToCancelingUnfinishedLargeFiles (default 7)")
    ap.add_argument("--apply", action="store_true", help="without this the script only reads")
    a = ap.parse_args()

    key_id, key = container_env("B2_ACCOUNT_ID"), container_env("B2_ACCOUNT_KEY")
    st, d = call(AUTH, headers={"Authorization": "Basic " + base64.b64encode(
        (key_id + ":" + key).encode()).decode()})
    if st != 200:
        sys.exit("b2_authorize_account -> %s %s" % (st, d))
    api = d["apiInfo"]["storageApi"]["apiUrl"]
    acct = d["accountId"]
    hdr = {"Authorization": d["authorizationToken"], "Content-Type": "application/json"}

    st, b = call(api + "/b2api/v3/b2_list_buckets", {"accountId": acct}, hdr)
    buckets = [x for x in b["buckets"] if x["bucketName"] == BUCKET]
    if not buckets:
        sys.exit("bucket %s not found" % BUCKET)
    bk = buckets[0]
    print("current lifecycleRules:", json.dumps(bk.get("lifecycleRules")))

    if not a.apply:
        print("read-only pass — re-run with --apply to set daysFromHidingToDeleting=%d" % a.days)
        return 0

    rules = [{"daysFromHidingToDeleting": a.days,
              "daysFromStartingToCancelingUnfinishedLargeFiles": a.cancel_unfinished_days,
              "daysFromUploadingToHiding": None,
              "fileNamePrefix": ""}]
    st, res = call(api + "/b2api/v3/b2_update_bucket",
                   {"accountId": acct, "bucketId": bk["bucketId"],
                    "lifecycleRules": rules}, hdr)
    print("b2_update_bucket ->", st, json.dumps(res)[:400] if st != 200 else "OK")
    if st != 200:
        return 1

    st, b = call(api + "/b2api/v3/b2_list_buckets", {"accountId": acct}, hdr)
    now = [x for x in b["buckets"] if x["bucketName"] == BUCKET][0].get("lifecycleRules")
    print("lifecycleRules now:", json.dumps(now))
    ok = bool(now) and now[0].get("daysFromHidingToDeleting") == a.days
    print("VERIFIED" if ok else "NOT APPLIED — read-back disagrees with the request")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
