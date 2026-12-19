"""Provisioner HTTP surface. Server-rendered, no client-side state, no secret logging."""
from __future__ import annotations

import html
import os

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse

import receipt
from clients import Nuvio, StepError
from provisioner import Provision
from user_view import group_steps

app = FastAPI(title="Setup provisioner", docs_url=None, redoc_url=None)

STYLE = """
body{font-family:system-ui,sans-serif;max-width:720px;margin:40px auto;padding:0 16px;color:#111}
h1{font-size:1.4rem}label{display:block;margin:14px 0 4px;font-weight:600}
input{width:100%;padding:10px;font-size:1rem;border:1px solid #ccc;border-radius:8px;box-sizing:border-box}
button{margin-top:22px;padding:12px 18px;font-size:1rem;border:0;border-radius:8px;background:#111;color:#fff;cursor:pointer}
.step{display:flex;gap:10px;padding:8px 0;border-bottom:1px solid #eee}
.ok{color:#0a7d32}.bad{color:#b00020}
code{background:#f3f3f3;padding:2px 6px;border-radius:4px;word-break:break-all}
.note{color:#555;font-size:.9rem}
"""


ANALYTICS = (
    '<script defer src="https://stats.example.com/script.js" '
    'data-website-id="00000000-0000-4000-8000-000000000020" '
    'data-domains="setup.example.com" data-exclude-search="true" '
    'data-exclude-hash="true"></script>'
)


def page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(
        f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)}</title>{ANALYTICS}<style>{STYLE}</style><h1>{html.escape(title)}</h1>{body}",
        headers={"Cache-Control": "no-store"},
    )


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    body = """
    <p class="note">This sets up Nuvio for you: recommendation rows, collections, badges and streams.
    It needs your Nuvio login and a free MDBList key. A free Google Gemini key is optional —
    it makes the recommendations better, but everything works without it. Nothing is stored
    except the setup itself — your Nuvio password is used once and never saved.</p>
    <form method=post action=/api/provision>
      <label>Your name (shown in the app)</label><input name=display_name autocomplete=off>
      <label>Nuvio email</label><input name=email type=email required autocomplete=username>
      <label>Nuvio password</label><input name=password type=password required autocomplete=current-password>
      <label>MDBList API key</label><input name=mdblist required autocomplete=off>
      <label>Google Gemini API key (optional)</label><input name=gemini autocomplete=off>
      <button type=submit>Set up my Nuvio</button>
    </form>
    """
    return page("Set up your Nuvio", body)


@app.post("/api/profiles")
def profiles(email: str = Form(...), password: str = Form(...)) -> JSONResponse:
    """List a Nuvio account's profiles so the page can offer a picker (028/T3).

    The password is used once to obtain a session and is never stored, logged or echoed.
    Errors are deliberately indistinguishable from each other: telling a stranger whether
    an email exists is an account-enumeration oracle, and this endpoint is reachable by any
    signed-in member.
    """
    publishable = os.environ.get("NUVIO_SUPABASE_ANON_KEY") or os.environ.get("NUVIO_PUBLISHABLE_KEY")
    if not publishable:
        return JSONResponse(
            {"ok": False, "error": "Nuvio is not configured on this server."},
            status_code=503, headers={"Cache-Control": "no-store"},
        )
    try:
        client = Nuvio(email.strip(), password, publishable)
        client.login()
        rows = client.profiles()
    except StepError:
        return JSONResponse(
            {"ok": False, "error": "That email and password didn't work. Check them and try again."},
            status_code=400, headers={"Cache-Control": "no-store"},
        )
    except Exception:  # noqa: BLE001 - never leak the upstream failure to a member
        return JSONResponse(
            {"ok": False, "error": "Couldn't reach Nuvio. Try again in a minute."},
            status_code=502, headers={"Cache-Control": "no-store"},
        )
    finally:
        password = ""  # noqa: F841 - drop the reference as soon as the call ends

    out = []
    for row in rows or []:
        idx = row.get("profile_index", row.get("profileIndex"))
        if idx is None:
            continue
        out.append({"index": int(idx), "name": (row.get("name") or "").strip() or f"Profile {int(idx)}"})
    out.sort(key=lambda p: p["index"])
    if not out:
        return JSONResponse(
            {"ok": False, "error": "That account has no profiles yet. Open the Nuvio app once, then try again."},
            status_code=409, headers={"Cache-Control": "no-store"},
        )
    return JSONResponse({"ok": True, "profiles": out}, headers={"Cache-Control": "no-store"})


@app.post("/api/provision", response_class=HTMLResponse)
def provision(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    mdblist: str = Form(...),
    gemini: str = Form(""),
    display_name: str = Form(""),
    profile_index: int = Form(1),
) -> HTMLResponse:
    wants_json = "application/json" in (request.headers.get("accept") or "").lower()

    def respond(body: str, payload: dict) -> HTMLResponse:
        # watch.html posts here with Accept: application/json and renders the
        # rows inline; a direct visit to setup.example.com still gets the page.
        if wants_json:
            return JSONResponse(payload, headers={"Cache-Control": "no-store"})
        return page("Setup result", body)

    try:
        run = Provision(email.strip(), password, mdblist.strip(), gemini.strip(), display_name.strip(),
                        profile_index=profile_index)
        result = run.run()
    except Exception as exc:  # noqa: BLE001 - never show a bare 500 to a member
        name = type(exc).__name__
        return respond(
            f"<p><b>Setup could not start.</b> Nothing was changed. Try again in a minute.</p>"
            f"<p class=note>Support code: <code>start</code></p>",
            {"ok": False, "steps": [{"step": "start", "ok": False,
                                     "detail": "The setup couldn't start. Try again in a minute."}],
             "support": "start", "code": "start"},
        )
    finally:
        password = ""  # noqa: F841 - drop the reference as soon as the run ends
    # `raw` stays server-side (receipt only): members see five grouped rows, not the full trail.
    public_steps = group_steps(result["steps"])
    rows = []
    for step in public_steps:
        cls = "ok" if step["ok"] else "bad"
        rows.append(f"<div class=step><span class={cls}>{'PASS' if step['ok'] else 'FAIL'}</span>"
                    f"<span><b>{html.escape(step['step'])}</b> — {html.escape(step['detail'])}</span></div>")
    failed = [s for s in result["steps"] if not s["ok"]]
    # A Setup whose only unfinished step is registration is saved: the object graph exists and the
    # manager retries the switch-on in the background. Report it as saved, not as a failure.
    pending_sync = len(failed) == 1 and failed[0]["step"] == "register"
    if result["ok"] or pending_sync:
        rec = result["record"]
        tail = (
            "<p>Your setup is live. Install the Nuvio app on the device you watch on, sign in with "
            "your Nuvio account, and your rows will be there.</p>"
            if result["ok"] else
            "<p>Your setup is saved, but it is not switched on yet. Press the button again in a "
            "couple of minutes — nothing is lost, and a re-run updates this setup instead of "
            "making a new one.</p>"
        )
        # 028/T3: name the profile that was provisioned, so a member with several profiles
        # can tell which one this run touched. Best effort: a failed lookup must not fail a
        # successful setup.
        prof_index = int(rec.get("profile_index") or 1)
        prof_name = f"Profile {prof_index}"
        try:
            for row in (run.nuvio.profiles() or []):
                idx = row.get("profile_index", row.get("profileIndex"))
                if idx is not None and int(idx) == prof_index and row.get("name"):
                    prof_name = str(row["name"]).strip() or prof_name
                    break
        except Exception:  # noqa: BLE001 - the setup already succeeded
            pass
        tail += (f"<p class=note>Profile: <b>{html.escape(prof_name)}</b> (index {prof_index})"
                 f" · Support code: <code>{html.escape(rec['nuvio_user_id'])}</code></p>")
        payload = {"ok": True, "steps": public_steps, "support": rec["nuvio_user_id"],
                   "pending_sync": bool(pending_sync),
                   "profile": {"index": prof_index, "name": prof_name}}
    else:
        code = failed[0]["step"] if failed else "unknown"
        tail = (
            f"<p>Setup stopped at <b>{html.escape(code)}</b>. Everything before it is saved — press "
            "Retry, and if it fails again send Owner the support code below.</p>"
            f"<p class=note>Support code: <code>{html.escape(code)} / {html.escape(result['record'].get('nuvio_user_id', 'n/a'))}</code></p>"
        )
        payload = {
            "ok": False,
            "steps": public_steps,
            "support": f"{code} / {result['record'].get('nuvio_user_id', 'n/a')}",
            "code": code,
        }
    return respond("".join(rows) + tail, payload)


@app.get("/receipts", response_class=HTMLResponse)
def receipts_page() -> HTMLResponse:
    rows = receipt.all_receipts()
    body = "<table style='width:100%;border-collapse:collapse'><tr><th align=left>Member</th><th align=left>Status</th><th align=left>Updated</th></tr>"
    for row in rows:
        body += (f"<tr><td>{html.escape(row.get('email') or row['nuvio_user_id'])}</td>"
                 f"<td>{html.escape(row.get('status') or '')}</td><td>{html.escape(row.get('updated_at') or '')}</td></tr>")
    body += "</table>"
    return page("Setup receipts", body)


# ADR 029: the admin page. Imported last: it needs `app` and `page` to exist.
from admin import register_admin  # noqa: E402

register_admin(app)
