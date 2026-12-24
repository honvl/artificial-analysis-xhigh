"""Every effort variant of a model and its API default effort, read from the model's own page.

A model's page, ``/models/<release>``, lists each of its variants with id, slug, name and effort,
and says which effort the lab's API uses when none is given (``release.defaultEffort``, what the
"API Default" switch on Artificial Analysis's home page shows). One request per model, cached in
``variants.json`` and refreshed once a day, or sooner when a variant id we need is not there yet.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Callable

from aa_common import ParseError, fetch, flight_payload, parse_label, read_json, write_text

RELEASE_URL = "https://artificialanalysis.ai/models/{release}"
MAX_AGE_DAYS = 1

Fetcher = Callable[[str], str]


def initial_models(payload: str, where: str = "page") -> list[dict]:
    """The ``initialModels`` list a page embeds: the chart's models with their full records."""
    key = '"initialModels":'
    i = payload.find(key + "[")
    if i == -1:
        raise ParseError(f'"initialModels" not found in the {where} data')
    models, _ = json.JSONDecoder().raw_decode(payload, i + len(key))
    return [m for m in models if isinstance(m, dict)]


def release_of(model: dict) -> str | None:
    release = model.get("release")
    return release.get("slug") if isinstance(release, dict) and isinstance(release.get("slug"), str) else None


def _slug_of(value: object) -> str | None:
    slug = value.get("slug") if isinstance(value, dict) else None
    return slug if isinstance(slug, str) else None


def default_effort(model: dict) -> str | None:
    """The effort the lab's API uses for this model when none is given."""
    release = model.get("release")
    return _slug_of(release.get("defaultEffort")) if isinstance(release, dict) else None


def effort_of(model: dict) -> str | None:
    return _slug_of(model.get("effort")) or parse_label(model["name"]).effort


def release_info(page: str, release: str) -> dict:
    """``{"default_effort", "variants": [{id, slug, name, effort}, ...]}`` for ``release``, from its page.

    ``default_effort`` is None when Artificial Analysis gives none, as for a model with a single
    setting. The page also charts a few other models next to it; those are left out.
    """
    default, variants = None, []
    for m in initial_models(flight_payload(page), f"{release} model page"):
        if release_of(m) != release or not all(isinstance(m.get(k), str) for k in ("id", "slug", "name")):
            continue
        default = default or default_effort(m)
        variants.append({"id": m["id"], "slug": m["slug"], "name": m["name"], "effort": effort_of(m)})
    if not variants:
        raise ParseError(f"no variants of {release} on its model page")
    return {"default_effort": default, "variants": variants}


def at_default(entry: dict) -> list[dict]:
    """The variants of a cache entry that run at the API's default effort.

    With no default given, a lone variant is the default; with several there is no telling.
    """
    if entry["default_effort"] is None:
        return entry["variants"] if len(entry["variants"]) == 1 else []
    return [v for v in entry["variants"] if v["effort"] == entry["default_effort"]]


# --- the cache ---------------------------------------------------------------


def load(path: Path | None) -> dict[str, dict]:
    """``{release: {"fetched": "YYYY-MM-DD", "default_effort": ..., "variants": [{id, slug, name, effort}, ...]}}``."""
    data = (read_json(path) if path else None) or {}
    releases = data.get("releases")
    if not isinstance(releases, dict):
        return {}
    return {r: v for r, v in releases.items() if _valid_entry(v)}


def _valid_entry(v: object) -> bool:
    if not (isinstance(v, dict) and isinstance(v.get("fetched"), str) and isinstance(v.get("variants"), list) and "default_effort" in v):
        return False  # also what an entry from before the default effort was kept looks like
    try:
        date.fromisoformat(v["fetched"])
    except ValueError:
        return False
    return all(isinstance(x, dict) and "effort" in x and all(isinstance(x.get(k), str) for k in ("id", "slug", "name")) for x in v["variants"])


def save(cache: dict[str, dict], path: Path) -> bool:
    """Write the cache if it changed. True if the file changed."""
    return write_text(path, json.dumps({"releases": dict(sorted(cache.items()))}, indent=2) + "\n")


def _needs_fetch(entry: dict | None, ids: set[str], today: date) -> bool:
    if entry is None or (today - date.fromisoformat(entry["fetched"])).days >= MAX_AGE_DAYS:
        return True
    return bool(ids - {v["id"] for v in entry["variants"]})


def refresh(
    cache: dict[str, dict], needed: dict[str, set[str]], today: date, fetcher: Fetcher = fetch
) -> tuple[dict[str, dict], list[str]]:
    """Bring the cache up to date for ``needed`` (release -> variant ids that must be in it).

    Returns the new cache and a list of problems, one per release that could not be fetched.
    A release that could not be refreshed keeps what was cached for it.
    """
    new = {k: {**v, "variants": list(v["variants"])} for k, v in cache.items()}
    problems = []
    for release, ids in needed.items():
        if not _needs_fetch(cache.get(release), set(ids), today):
            continue
        try:
            found = release_info(fetcher(RELEASE_URL.format(release=release)), release)
        except (ParseError, OSError) as exc:
            problems.append(f"{release}: {exc}")
            continue
        new[release] = {"fetched": today.isoformat(), **found}
    return new, problems


def memo(fetcher: Fetcher = fetch) -> Fetcher:
    """A fetcher that asks for each URL once per run (the link, chart and costs share pages)."""
    seen: dict[str, str] = {}

    def get(url: str) -> str:
        if url not in seen:
            seen[url] = fetcher(url)
        return seen[url]

    return get
