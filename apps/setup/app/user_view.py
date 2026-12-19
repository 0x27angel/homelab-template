"""The member-facing view of a setup run: five lines, not twelve.

The receipt keeps every step — it is what `/admin`, the support code and the post-mortem read.
A member does not need the twelve-step audit trail; they need to know whether it worked and, if it
did not, which phase broke. Grouping lives here, in one place, so the server-rendered page and the
`svelte`-free `watch.html` JS (which just renders whatever `steps` it is given) cannot drift apart.

Rules that matter:
  * at most five rows, always;
  * a group is red if any member step is red, and the detail then names the real step so the
    support code still points at something diagnosable;
  * every step name the provisioner emits must map to a group — a test fails if one does not, so
    a new step cannot silently vanish from the member's view.
"""

from __future__ import annotations

# (member label, member step names, what a green row says)
GROUPS: tuple[tuple[str, tuple[str, ...], str], ...] = (
    ("Your keys & Nuvio login", ("keys", "login"), "your own keys accepted, signed in"),
    ("Catalogs & streams", ("aiometadata", "aiostreams"), "catalogs and stream sources configured"),
    ("Watch history", ("watchly",), "Watchly linked to your Nuvio history"),
    (
        "Addons, collections & badges",
        ("addons", "collections", "badges"),
        "addons ordered, collections and badge set",
    ),
    (
        "Registered & live",
        ("register", "cloud state", "session live", "visible in AIOManager"),
        "registered with the manager, session refreshed",
    ),
)

# Steps that are not part of a phase: a run that never started, or a one-off fatal.
STANDALONE = ("start",)

MAX_ROWS = 5


def group_steps(steps: list[dict]) -> list[dict]:
    """Collapse the provisioner's steps into at most five member-facing rows."""
    by_name: dict[str, dict] = {}
    for step in steps or []:
        name = step.get("step")
        if name is not None and name not in by_name:
            by_name[name] = step

    rows: list[dict] = []
    # A run that never started (or hit a one-off fatal) is reported on its own, not folded away.
    for name in STANDALONE:
        step = by_name.get(name)
        if step is not None:
            rows.append({"step": name, "ok": bool(step.get("ok")), "detail": (step.get("detail") or "")[:300]})
    for label, names, blurb in GROUPS:
        present = [by_name[n] for n in names if n in by_name]
        if not present:
            continue
        failed = [s for s in present if not s.get("ok")]
        if failed:
            first = failed[0]
            detail = f"{first['step']}: {first.get('detail') or 'failed'}"
            rows.append({"step": label, "ok": False, "detail": detail})
        else:
            rows.append({"step": label, "ok": True, "detail": blurb})

    # Anything the provisioner emits that no group claims still has to be visible, but never at the
    # cost of the five-row cap: fold unknowns into the last row rather than inventing a sixth.
    known = {n for _, names, _ in GROUPS for n in names} | set(STANDALONE)
    unknown = [s for n, s in by_name.items() if n not in known]
    if unknown:
        if rows:
            last = rows[-1]
            first = unknown[0]
            if any(not s.get("ok") for s in unknown):
                last["ok"] = False
                last["detail"] = f"{first['step']}: {first.get('detail') or 'failed'}"
        else:
            first = unknown[0]
            rows.append({"step": first["step"], "ok": bool(first.get("ok")), "detail": first.get("detail") or ""})

    return rows[:MAX_ROWS]
