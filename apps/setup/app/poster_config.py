"""The poster pattern, kept out of provisioner so it can be tested without the app's deps.

The pattern carries the PostersPlus access key, so `assets/base-config.json` stores a sentinel
and the real URL arrives as POSTERS_URL (sops -> .env). Ticket #127.
"""
from __future__ import annotations

SENTINEL = "__POSTERS_URL__"


def apply_posters(base: dict, env: dict) -> dict:
    """Return `base` with the real pattern substituted, or with no pattern at all.

    A literal `{shape}` the addon cannot fill would render broken posters, so an unset pattern
    removes the key entirely — the addon then falls back to its own art.
    """
    pattern = (env.get("POSTERS_URL") or "").strip()
    if pattern:
        base["customPosterUrlPattern"] = pattern
        base["posterRatingProvider"] = "custom"
    else:
        base.pop("customPosterUrlPattern", None)
    return base


def watchly_template(url: str) -> str:
    """Watchly's own contract differs from AIOMetadata's.

    PosterRatingConfig requires the literal token `{imdb_id}` (a `{imdb_id?}` template is
    rejected with 422) and substitutes only imdb_id/type/api_key/language/language_short, so
    `{shape}` would be left in the URL as literal text. Portrait is the shape its posters want.
    """
    return (url or "").replace("{imdb_id?}", "{imdb_id}").replace("{shape}", "poster")
