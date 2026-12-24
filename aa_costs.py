"""What one full run of the Intelligence Index costs at API prices.

Artificial Analysis reports the cost of a full run of its index for every model variant. It sits in
the data of each model's own page (``/models/<release>``), one page for all of a model's variants.
Costs only move when Artificial Analysis re-runs a model, so they are cached in ``costs.json`` and
each entry is refreshed once it is a week old. A failed refresh keeps the old value. What the same
run costs on a subscription comes from ``aa_priors``.
"""
from __future__ import annotations

import json
import math
import re
from datetime import date
from pathlib import Path
from typing import Callable

from aa_common import ParseError, fetch, flight_payload, read_json, write_text
from aa_variants import RELEASE_URL

MAX_AGE_DAYS = 7

Fetcher = Callable[[str], str]


def _model_object(payload: str, slug: str) -> dict | None:
    """The full record for ``slug`` in a model page: the dict that has it as its slug and
    many other fields (the page also mentions the slug in small summary lists)."""
    decoder = json.JSONDecoder()
    for m in re.finditer(r'"slug":"%s"' % re.escape(slug), payload):
        for start in range(m.start(), max(0, m.start() - 3000), -1):
            if payload[start] != "{":
                continue
            try:
                obj, _ = decoder.raw_decode(payload, start)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and obj.get("slug") == slug and len(obj) > 20:
                return obj
    return None


def _num(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0:
        return float(value)
    return None


def _total(obj: dict, key: str) -> float | None:
    v = obj.get(key)
    return _num(v.get("total")) if isinstance(v, dict) else None


def full_run_costs(page: str, slugs: list[str]) -> dict[str, float]:
    """The cost in USD of one full index run for each of ``slugs`` that the page carries."""
    payload = flight_payload(page)
    found = {}
    for slug in slugs:
        cost = _total(_model_object(payload, slug) or {}, "intelligenceIndexCost")
        if cost is not None:
            found[slug] = cost
    return found


def load(path: Path) -> dict[str, dict]:
    """The cache: ``{slug: {"usd": ..., "fetched": "YYYY-MM-DD"}}``."""
    data = read_json(path) or {}
    runs = data.get("runs")
    return {k: v for k, v in runs.items() if _valid_entry(v)} if isinstance(runs, dict) else {}


def _valid_entry(v: object) -> bool:
    if not (isinstance(v, dict) and isinstance(v.get("fetched"), str)):
        return False
    if _num(v.get("usd")) is None:
        return False
    try:
        date.fromisoformat(v["fetched"])
    except ValueError:
        return False
    return True


def save(cache: dict[str, dict], path: Path) -> bool:
    """Write the cache if it changed. True if the file changed."""
    return write_text(path, json.dumps({"runs": dict(sorted(cache.items()))}, indent=2) + "\n")


def usd_by_slug(cache: dict[str, dict]) -> dict[str, float]:
    return {slug: v["usd"] for slug, v in cache.items()}


def _is_stale(entry: dict | None, today: date) -> bool:
    if entry is None:
        return True
    return (today - date.fromisoformat(entry["fetched"])).days >= MAX_AGE_DAYS


def refresh(
    cache: dict[str, dict],
    wanted: list[str],
    today: date,
    release_by_slug: dict[str, str],
    fetcher: Fetcher = fetch,
) -> tuple[dict[str, dict], list[str]]:
    """Bring the cache up to date for ``wanted``, one model page per release.

    Returns the new cache, holding only ``wanted``, and a list of problems, one per failed request
    or slug the page did not carry. Entries that could not be refreshed keep their old value.
    """
    new = {k: dict(v) for k, v in cache.items() if k in wanted}
    stale = [s for s in dict.fromkeys(wanted) if _is_stale(cache.get(s), today)]
    problems: list[str] = []
    by_release: dict[str, list[str]] = {}
    for slug in stale:
        release = release_by_slug.get(slug)
        if release is None:
            problems.append(f"{slug}: no known model page")
        else:
            by_release.setdefault(release, []).append(slug)
    for release, slugs in by_release.items():
        try:
            found = full_run_costs(fetcher(RELEASE_URL.format(release=release)), slugs)
        except (ParseError, OSError) as exc:
            problems.append(f"{release}: {exc}")
            continue
        for slug in slugs:
            if slug in found:
                new[slug] = {"usd": round(found[slug], 2), "fetched": today.isoformat()}
            else:
                problems.append(f"{slug}: no cost on its model page")
    return new, problems
