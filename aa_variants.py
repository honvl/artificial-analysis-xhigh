"""Every effort variant of a model, read from that model's own page and cached.

Until November 2026 the /models page carried the whole model selector list (every variant's
slug, name and ``releaseSlug``). It now carries only the default chart selection, and the
leaderboard page carries ids instead of slugs. A model's own page, ``/models/<release>``, still
lists each of its variants with id, slug and name (and its full-run cost), so that is where
variants come from now: one request per model, cached in ``variants.json`` and refreshed once a
day, or sooner when a variant id we need is not in the cache yet.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Callable

from aa_common import ParseError, fetch, flight_payload, read_json, write_text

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


def release_variants(page: str, release: str) -> list[dict]:
    """The variants of ``release`` on its model page, as ``{id, slug, name, releaseSlug}``.

    The page also charts a few other models next to it; those are left out.
    """
    out = []
    for m in initial_models(flight_payload(page), f"{release} model page"):
        if release_of(m) != release or not all(isinstance(m.get(k), str) for k in ("id", "slug", "name")):
            continue
        out.append({"id": m["id"], "slug": m["slug"], "name": m["name"], "releaseSlug": release})
    if not out:
        raise ParseError(f"no variants of {release} on its model page")
    return out


# --- the cache ---------------------------------------------------------------


def load(path: Path | None) -> dict[str, dict]:
    """``{release: {"fetched": "YYYY-MM-DD", "variants": [{id, slug, name}, ...]}}``."""
    data = (read_json(path) if path else None) or {}
    releases = data.get("releases")
    if not isinstance(releases, dict):
        return {}
    return {r: v for r, v in releases.items() if _valid_entry(v)}


def _valid_entry(v: object) -> bool:
    if not (isinstance(v, dict) and isinstance(v.get("fetched"), str) and isinstance(v.get("variants"), list)):
        return False
    try:
        date.fromisoformat(v["fetched"])
    except ValueError:
        return False
    return all(isinstance(x, dict) and all(isinstance(x.get(k), str) for k in ("id", "slug", "name")) for x in v["variants"])


def save(cache: dict[str, dict], path: Path) -> bool:
    """Write the cache if it changed. True if the file changed."""
    return write_text(path, json.dumps({"releases": dict(sorted(cache.items()))}, indent=2) + "\n")


def index(cache: dict[str, dict]) -> list[dict]:
    """Every cached variant as ``{id, slug, name, releaseSlug}``."""
    return [{**v, "releaseSlug": r} for r, entry in cache.items() for v in entry["variants"]]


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
            found = release_variants(fetcher(RELEASE_URL.format(release=release)), release)
        except (ParseError, OSError) as exc:
            problems.append(f"{release}: {exc}")
            continue
        new[release] = {
            "fetched": today.isoformat(),
            "variants": [{k: v[k] for k in ("id", "slug", "name")} for v in found],
        }
    return new, problems


def memo(fetcher: Fetcher = fetch) -> Fetcher:
    """A fetcher that asks for each URL once per run (the links, charts and costs share pages)."""
    seen: dict[str, str] = {}

    def get(url: str) -> str:
        if url not in seen:
            seen[url] = fetcher(url)
        return seen[url]

    return get
