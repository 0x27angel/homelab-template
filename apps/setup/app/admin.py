"""ADR 029 — the Managed Accounts admin page.

Served by setup on its OIDC-protected admin host (Godoxy, `allowed_groups: admin`). The read
model comes from aiomanager's internal route; identity comes from the setup receipts. Read-only
plus pause/resume: AIOManager remains the enforcement engine, and we never write its client blob.
"""
from __future__ import annotations

import html
import os
from datetime import datetime, timezone

try:  # FastAPI is absent on the host, where only the pure functions are tested
    from fastapi import Request
    from fastapi.responses import HTMLResponse, RedirectResponse
except ImportError:  # pragma: no cover - exercised by the host test runner
    Request = object
    HTMLResponse = None
    RedirectResponse = None

from clients import Manager, StepError

DEFAULT_ADMIN_HOSTS = "setup.example.com,localhost,127.0.0.1"


def _page(title: str, body: str) -> HTMLResponse:
    import main  # imported here: main imports this module to register the routes
    return main.page(title, body)


def admin_hosts() -> set[str]:
    raw = os.environ.get("ADMIN_HOSTS", DEFAULT_ADMIN_HOSTS)
    return {h.strip().lower() for h in raw.split(",") if h.strip()}


def host_allowed(host_header: str | None, allowed: set[str] | None = None) -> bool:
    """The members' host proxies the same app, so /admin is gated on the Host it arrived for."""
    host = (host_header or "").split(":")[0].strip().lower()
    return host in (allowed if allowed is not None else admin_hosts())


def join_receipts(accounts: list[dict], receipts: list[dict]) -> list[dict]:
    """Attach owner identity to an account. An account with no receipt is shown, not hidden."""
    by_account = {}
    by_identity = {}
    for row in receipts:
        if row.get("aiomanager_account_id"):
            by_account[row["aiomanager_account_id"]] = row
        if row.get("nuvio_user_id"):
            by_identity[(row["nuvio_user_id"], int(row.get("profile_index") or 1))] = row

    out = []
    for account in accounts:
        match = by_account.get(account.get("account_id"))
        if not match and account.get("sub"):
            match = by_identity.get((account["sub"], int(account.get("profile_index") or 1)))
        out.append({**account, "receipt": match or None})
    return out


def owner_of(account: dict) -> str:
    """Receipt first, then the credential's display name, then the Nuvio sub.

    Legacy accounts carry neither a receipt nor `account_name` — the name only ever lived in
    Nuvio — so they are identified by their sub instead of being labelled unknown.
    """
    row = account.get("receipt") or {}
    named = row.get("display_name") or row.get("email") or account.get("account_name")
    if named:
        return named
    sub = (account.get("sub") or "").strip()
    return f"sub {sub[:8]}" if sub else ""


def is_orphan(account: dict) -> bool:
    """A canonical row with no rules and no profile: nothing enforces it."""
    return not (account.get("rules") or []) and not account.get("sub")


def ago(ms) -> str:
    """Coarse relative time; the page is scanned, not read."""
    try:
        delta = max(0, int(datetime.now(timezone.utc).timestamp() * 1000 - int(ms)) // 1000)
    except (TypeError, ValueError):
        return "—"
    if delta < 60:
        return f"{delta}s ago"
    if delta < 3600:
        return f"{delta // 60}m ago"
    if delta < 86400:
        return f"{delta // 3600}h ago"
    return f"{delta // 86400}d ago"


def _host_of(url: str | None) -> str:
    if not url:
        return "—"
    try:
        return url.split("/")[2]
    except IndexError:
        return url[:24]


def _chain_cell(account: dict) -> str:
    cells = []
    for rule in account.get("rules") or []:
        chain = rule.get("chain") or []
        if not chain:
            cells.append(f"<li>{html.escape(rule.get('name') or 'rule')}: none</li>")
            continue
        hosts = " → ".join(html.escape(_host_of(u)) for u in chain)
        state = "on" if rule.get("is_active") else "paused"
        cells.append(f"<li>{html.escape(rule.get('name') or 'rule')}: {hosts} <b>({state})</b></li>")
    return "<ul>" + "".join(cells) + "</ul>" if cells else "—"


def _receipt_cell(account: dict) -> str:
    row = account.get("receipt") or {}
    code = str(row.get("nuvio_user_id") or "")
    if not code:
        return "<small>—</small>"
    status = row.get("status") or ""
    label = f"{code[:8]}…" + (f" · {status}" if status else "")
    return f"<small title='{html.escape(code)}'>{html.escape(label)}</small>"


def render_accounts(rows: list[dict], error: str | None = None) -> str:
    banner = f"<p class=bad>{html.escape(error)}</p>" if error else ""
    drifted = sum(1 for a in rows if a.get("drift") and not is_orphan(a))
    orphans = sum(1 for a in rows if is_orphan(a))
    head = (f"<p>{len(rows)} managed accounts · <b>{drifted}</b> with drift · {orphans} orphan(s)</p>"
            "{%TABLE%}")
    body = []
    for a in rows:
        owner = owner_of(a)
        owner_html = html.escape(owner) if owner else "<i>no identity</i>"
        profile = a.get("profile_index")
        drift = a.get("drift")
        key = (a.get("receipt") or {}).get("key_fingerprint") or ""
        if is_orphan(a):
            status = "<span class=warn>orphan</span>"
        elif drift:
            status = f"<span class=bad>{html.escape(drift)}</span>"
        else:
            status = "<span class=ok>clean</span>"
        paused = (a.get("rules") or [])
        all_paused = bool(paused) and not any(r.get("is_active") for r in paused)
        action = "resume" if all_paused else "pause"
        body.append(
            "<tr>"
            f"<td><code>{html.escape(str(a.get('account_id') or '')[:8])}</code><br><small>{owner_html}</small></td>"
            f"<td>p{profile if profile is not None else '—'}<br><small>{html.escape(key[:12])}</small></td>"
            f"<td>{_chain_cell(a)}</td>"
            f"<td>{a.get('addon_count') if a.get('addon_count') is not None else '?'}</td>"
            f"<td><small>{html.escape(ago(a.get('last_enforced_at') or a.get('updated_at')))}</small></td>"
            f"<td>{status}</td>"
            f"<td>{_receipt_cell(a)}</td>"
            f"<td><form method=post action='/admin/{action}'>"
            f"<input type=hidden name=account_id value='{html.escape(str(a.get('account_id') or ''))}'>"
            f"<button>{action}</button></form></td>"
            "</tr>"
        )
    table = ("<table><tr><th>account</th><th>profile</th><th>chains</th><th>addons</th>"
             "<th>enforced</th><th>drift</th><th>receipt</th><th></th></tr>"
             + "".join(body) + "</table>")
    return banner + head.replace("{%TABLE%}", table)


def _manager() -> Manager:
    return Manager(os.environ.get("MANAGER_BASE", "http://aiomanager:1610"),
                   os.environ.get("INTERNAL_CHAIN_SECRET", ""))


def _render(request: Request, error: str | None = None) -> HTMLResponse:
    if not host_allowed(request.headers.get("host")):
        return HTMLResponse("<h1>Not found</h1>", status_code=404)
    try:
        data = _manager().list()
        accounts = data.get("accounts") or []
    except StepError as exc:
        accounts, error = [], f"aiomanager: {exc}"
    import receipt  # local: the receipt module needs `cryptography`, kept out of import time
    rows = join_receipts(accounts, receipt.all_receipts())
    return _page("Managed accounts", render_accounts(rows, error))


def register_admin(app) -> None:
    @app.get("/admin", response_class=HTMLResponse)
    async def admin_page(request: Request):  # noqa: ANN001 - FastAPI handler
        return _render(request)

    @app.post("/admin/pause", response_class=HTMLResponse)
    async def admin_pause(request: Request):  # noqa: ANN001
        return await _toggle(request, paused=True)

    @app.post("/admin/resume", response_class=HTMLResponse)
    async def admin_resume(request: Request):  # noqa: ANN001
        return await _toggle(request, paused=False)

    async def _toggle(request: Request, paused: bool) -> HTMLResponse:
        if not host_allowed(request.headers.get("host")):
            return HTMLResponse("<h1>Not found</h1>", status_code=404)
        form = await request.form()
        account_id = str(form.get("account_id") or "")
        error = None
        try:
            _manager().set_paused_by_account(account_id, paused)
        except StepError as exc:
            error = f"{'pause' if paused else 'resume'} failed: {exc}"
        return RedirectResponse("/admin" + ("" if not error else "?error=1"), status_code=303)
