"""What one full run of the Intelligence Index costs, at API prices and on a subscription.

Artificial Analysis reports the cost of a full run of its index for every model variant. It
sits in the data of each model's own page (``/models/<release>``), one page for all of a
model's variants. (Until November 2026 it was read from comparison pages, two variants per
page, but those now exist only for some pairs.) Costs only move when
Artificial Analysis re-runs a model, so they are cached in ``costs.json`` and each entry is
refreshed once it is a week old. A failed refresh keeps the old value.

The subscription figure is Artificial Analysis's cost divided by how much more usage a plan
gives than API list prices. Where Adam Holter's Priors (https://mypriors.com/adamholter) has a
measured figure for the model itself, that is used (``MODEL_PLANS``); otherwise the lab's figure
measured by Paweł Huryn by burning real plans (https://x.com/PawelHuryn/status/2107780775558979757)
is (``PLANS``). Per-model figures matter: SemiAnalysis finds that what a $200 Claude plan buys
depends heavily on the model and workload (https://x.com/SemiAnalysis_/status/2107252022424531076),
and Holter's data shows the same (Fable 5.2 gets 27x on Claude Ultra, Opus 5.5 54x on Max 5x).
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

# Lab (as Artificial Analysis names it) -> (plan, how many times more usage than API list prices it
# gives). Only labs with a multiplier measured by burning the plan are listed. Left out on purpose:
# Meta, whose only measurements are for Muse Spark 1.3, taken before Muse Wonder launched, disagree
# with each other (about 11x to 51x for the $50 plan) and do not carry over to Muse Wonder Full,
# which burns quota far faster and has no API price; and Google, for which nothing has been
# published. Adding a lab is one line here once someone measures it.
PLANS: dict[str, tuple[str, float]] = {
    "Anthropic": ("Claude Max 20x", 45.3),
    "OpenAI": ("ChatGPT", 10.25),
    "SpaceXAI": ("SuperGrok + X Premium+", 80.0),
}

# Model (Artificial Analysis release slug) -> (plan, multiplier), from Adam Holter's Priors
# (https://mypriors.com/adamholter), snapshot of 2026-11-28. Priors' "subscription token price"
# is a plan's monthly fee divided by the tokens it allows in a month, mostly from Real API
# Pricing's measured allowances (https://github.com/Fei-Craft/real-api-pricing, MIT), on the plan
# that subsidizes the model most. The multiplier here is the model's API list price divided by
# that, both at Priors' agentic-coding token mix (97% cache reads, 2.5% input, 0.5% output).
# Fable 5.2 comes from a reading of the weekly limit it shares with Opus (Theo,
# https://x.com/theo/status/2119960608816988596): it burns that limit 2.4x as fast as Opus.
# Left out on purpose: readings only on a third-party plan, not the lab's own (GPT-6.1 Terra,
# read only on Devin Max at 2.3x), which would price the model by what is missing from the data.
# Priors' "assumed" entries are in ASSUMED_PLANS below instead. A model not listed falls back to
# its lab in PLANS. Confidence as Priors gives it is in the comment.
MODEL_PLANS: dict[str, tuple[str, float]] = {
    "claude-fable-5-2": ("Claude Ultra", 27.2),  # medium, 2026-11-11
    "claude-opus-5-5": ("Claude Max 5x", 53.9),  # medium, 2026-09-29..10-03
    "claude-sonnet-5-5": ("Claude Max 5x", 53.9),  # low
    "claude-haiku-5-5": ("Claude Max 5x", 43.7),  # low
    # OpenAI fixed a billing mistake on 2026-11-26 that had discounted GPT-6.2 Astra and Sol on its
    # plans: the same work now reaches the limits 40% faster (Tibo Sottiaux,
    # https://x.com/thsottiaux/status/2125784147889393806). Priors' Sol reading moved with it on
    # 2026-11-27 (29.9x -> 19.4x, a token 1.54x as dear), so it is used as is. Its Astra reading did
    # not (15.0x -> 15.3x), so the fix is applied here: 15.3 / 1.4.
    "gpt-6-2-astra": ("ChatGPT Pro 10x", 10.9),  # Priors 15.3x (high, 2026-11-27), adjusted for the fix
    "gpt-6-2-sol": ("ChatGPT Pro 10x", 19.4),  # high, 2026-11-27, after the fix
    "gpt-6-luna": ("ChatGPT Pro 10x", 13.5),  # medium
    "gemini-4-neon": ("Google AI Ultra 20x", 48.0),  # preliminary, 2026-11-18
    "grok-4-7": ("X Ultra", 20.2),  # low, 2026-09-22
}


# Model -> (plan, multiplier) that Priors assumes rather than measures: Gemini 4 Carbon and
# Hydrogen on Google AI Pro, taken to cost what Gemini 3.8 Flash costs per token there
# ($0.00638 per million at the mix above), so the multiplier is just the model's list price over
# that. Used only when there is no measured figure, and drawn as an outlined bar, not a solid one.
ASSUMED_PLANS: dict[str, tuple[str, float]] = {
    "gemini-4-carbon": ("Google AI Pro, assumed", 61.8),  # list $4 / $20 / $0.20 cached
    "gemini-4-hydrogen": ("Google AI Pro, assumed", 23.2),  # list $1.50 / $7.50 / $0.075 cached
}


def plan_for(lab: str, release: str) -> tuple[str, float] | None:
    """The plan and multiplier for a model: its own measured figure, else its lab's, else an
    assumed figure for the model, else None."""
    return MODEL_PLANS.get(release) or PLANS.get(lab) or ASSUMED_PLANS.get(release)


def is_assumed(lab: str, release: str) -> bool:
    """True when the model's figure is an assumption, not a measurement."""
    return release not in MODEL_PLANS and lab not in PLANS and release in ASSUMED_PLANS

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


# What the cache keeps per variant, each a positive number or None when the site has none:
# usd      one full index run at API prices
# ttfat_s  median time to the first answer token, seconds (includes thinking)
# tps      median output speed, tokens per second
# e2e_s    end-to-end response time: first answer token plus a 500-token answer, seconds
FIELDS = ("usd", "ttfat_s", "tps", "e2e_s")


def _num(value: object) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0:
        return float(value)
    return None


def _total(obj: dict, key: str) -> float | None:
    v = obj.get(key)
    return _num(v.get("total")) if isinstance(v, dict) else None


def variant_facts(page: str, slugs: list[str]) -> dict[str, dict[str, float | None]]:
    """Cost and speed facts for each of ``slugs`` that the page carries any of."""
    payload = flight_payload(page)
    found: dict[str, dict[str, float | None]] = {}
    for slug in slugs:
        obj = _model_object(payload, slug)
        if obj is None:
            continue
        facts = {
            "usd": _total(obj, "intelligenceIndexCost"),
            "ttfat_s": _total(obj, "timeToFirstAnswerToken"),
            "tps": _num((obj.get("timescaleData") or {}).get("medianOutputSpeed")),
            "e2e_s": _total(obj, "endToEndResponseTime"),
        }
        if any(v is not None for v in facts.values()):
            found[slug] = facts
    return found


def full_run_costs(page: str, slugs: list[str]) -> dict[str, float]:
    """The cost in USD of one full index run for each of ``slugs`` that the page carries."""
    return {s: f["usd"] for s, f in variant_facts(page, slugs).items() if f["usd"] is not None}


def load(path: Path) -> dict[str, dict]:
    """The cache: ``{slug: {"usd": ..., "ttfat_s": ..., "tps": ..., "e2e_s": ..., "fetched": "YYYY-MM-DD"}}``."""
    data = read_json(path) or {}
    runs = data.get("runs")
    return {k: v for k, v in runs.items() if _valid_entry(v)} if isinstance(runs, dict) else {}


def _valid_entry(v: object) -> bool:
    if not (isinstance(v, dict) and isinstance(v.get("fetched"), str)):
        return False
    if any(k in v and v[k] is not None and _num(v[k]) is None for k in FIELDS):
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
    return {slug: v["usd"] for slug, v in cache.items() if v.get("usd") is not None}


def speed_by_slug(cache: dict[str, dict]) -> dict[str, dict[str, float | None]]:
    """``{slug: {"ttfat_s", "tps", "e2e_s"}}`` for variants with an end-to-end time."""
    return {
        slug: {k: v.get(k) for k in ("ttfat_s", "tps", "e2e_s")}
        for slug, v in cache.items()
        if v.get("e2e_s") is not None
    }


def _is_stale(entry: dict | None, today: date) -> bool:
    """Missing, a week old, or written before a field existed (so it is fetched again once)."""
    if entry is None or any(k not in entry for k in FIELDS):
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

    Returns the new cache and a list of problems, one per failed request or slug the page did
    not carry. Entries that could not be refreshed keep their old value.
    """
    new = {k: dict(v) for k, v in cache.items()}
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
            found = variant_facts(fetcher(RELEASE_URL.format(release=release)), slugs)
        except (ParseError, OSError) as exc:
            problems.append(f"{release}: {exc}")
            continue
        for slug in slugs:
            if slug in found:
                facts = {k: (round(v, 2) if v is not None else None) for k, v in found[slug].items()}
                new[slug] = {**facts, "fetched": today.isoformat()}
            else:
                problems.append(f"{slug}: no cost or speed data on its model page")
    return new, problems
