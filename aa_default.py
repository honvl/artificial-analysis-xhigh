#!/usr/bin/env python3
"""Artificial Analysis at API default effort: a /models link, and what the top models cost on a plan.

The site's /models page charts most models at their highest effort. Its home page has an "API
Default" switch, but /models has not. It does take ``?models=slug1,slug2,...``, and every effort
level of a model is its own slug (``claude-opus-5-5`` is Max, ``claude-opus-5-5-high`` is High), so
the link is the page's own selection with each model swapped for its variant at the effort
Artificial Analysis records as the API's default. A model without one stays as it is.

Standard library only.
"""
from __future__ import annotations

import argparse
import html
import json
import sys
import webbrowser
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import aa_charts
import aa_coding
import aa_costs
import aa_priors
import aa_variants
from aa_common import SOURCE, ParseError, display_name, fetch, fetch_bytes, flight_payload, parse_label, read_json, write_text


# --- the link ----------------------------------------------------------------


@dataclass(frozen=True)
class Swap:
    slug: str
    name: str
    to_slug: str
    to_name: str


@dataclass
class Result:
    slugs: list[str] = field(default_factory=list)
    swapped: list[Swap] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)  # no variant at their default effort, left as they are

    @property
    def url(self) -> str:
        return f"{SOURCE}?models={quote(','.join(self.slugs), safe='')}"


def selected_models(payload: str) -> list[dict]:
    """The models the site charts by default, in the site's own order."""
    chosen = [m for m in aa_variants.initial_models(payload) if m.get("chartDefaultSelected")]
    if not chosen:
        raise ParseError("no models flagged chartDefaultSelected")
    for m in chosen:
        if not all(isinstance(m.get(k), str) for k in ("id", "slug", "name")) or not aa_variants.release_of(m):
            raise ParseError(f"selected model missing id, slug, name or release: {sorted(m)[:8]}")
    if not any(aa_variants.default_effort(m) for m in chosen):
        raise ParseError("no selected model gives its default effort")
    return chosen


def select(selected: list[dict], lookup: Callable[[str, set[str]], dict]) -> Result:
    """Swap every selected model for its variant at the API's default effort.

    ``lookup(release, variant_ids)`` returns the model's ``aa_variants`` cache entry; it is asked
    only about models that are not at their default already. Of several variants at the default,
    the one with the same qualifier ("Default Fallback") is taken.
    """
    result = Result()
    for m in selected:
        default = aa_variants.default_effort(m)
        if default is None or aa_variants.effort_of(m) == default:
            result.slugs.append(m["slug"])
            continue
        options = aa_variants.at_default(lookup(aa_variants.release_of(m), {m["id"]}))
        qualifier = parse_label(m["name"]).qualifier
        target = next((v for v in options if parse_label(v["name"]).qualifier == qualifier), options[0] if options else None)
        if target is None:
            result.unmatched.append(m["name"])
            result.slugs.append(m["slug"])
            continue
        result.slugs.append(target["slug"])
        result.swapped.append(Swap(m["slug"], m["name"], target["slug"], target["name"]))
    result.slugs = list(dict.fromkeys(result.slugs))
    return result


# --- output ------------------------------------------------------------------


def explain(result: Result) -> str:
    lines = [f"{len(result.slugs)} models, {len(result.swapped)} swapped"]
    lines += [f"  swapped  {display_name(s.name)}  ->  {display_name(s.to_name)}" for s in result.swapped]
    lines += [f"  no variant at its default  {display_name(n)}  (left as is)" for n in result.unmatched]
    return "\n".join(lines)


def render_page(result: Result, changed_at: str) -> str:
    url = html.escape(result.url)
    rows = "".join(
        f"<tr><td>{html.escape(display_name(s.name))}</td><td>{html.escape(display_name(s.to_name))}</td></tr>" for s in result.swapped
    )
    rows += "".join(
        f'<tr><td>{html.escape(display_name(n))}</td><td class="muted">no variant at its default, unchanged</td></tr>'
        for n in result.unmatched
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Artificial Analysis at API default effort</title>
<link rel="canonical" href="{url}">
<noscript><meta http-equiv="refresh" content="0; url={url}"></noscript>
<script>if (location.hash !== "#info") location.replace({json.dumps(result.url)});</script>
<style>
  :root {{ color-scheme: light; }}
  body {{ background: #fff; color: #0b0b0b; font: 16px/1.5 system-ui, sans-serif; max-width: 42rem; margin: 3rem auto; padding: 0 1rem; }}
  a {{ color: #2a78d6; }}
  td {{ padding: .25rem .75rem .25rem 0; vertical-align: top; }}
  .muted {{ color: #52514e; }}
  code {{ word-break: break-all; }}
</style>
</head>
<body>
<h1>Artificial Analysis at API default effort</h1>
<p><a href="{url}">Open the chart</a> with every model at the effort its API uses when none is given.
Link last changed {html.escape(changed_at)}.</p>
<p class="muted"><a href="summary.html">Subscription costs</a> · <a href="bookmark.html">bookmark</a></p>
<table>{rows}</table>
<p class="muted"><code>{url}</code></p>
</body>
</html>
"""


def write_link(result: Result, out: Path, now: datetime) -> bool:
    """Write index.html, link.txt and latest.json. False if nothing changed.

    ``changed_at`` only moves when the link itself changes, so the output is stable
    between runs and the scheduled job commits only real changes.
    """
    old = read_json(out / "latest.json")
    if old and old.get("url") == result.url and old.get("changed_at"):
        changed_at = old["changed_at"]
    else:
        changed_at = f"{now:%Y-%m-%d %H:%M} UTC"
    state = {
        "url": result.url,
        "changed_at": changed_at,
        "source": SOURCE,
        "swapped": [{"from": s.name, "to": s.to_name} for s in result.swapped],
        "unmatched": result.unmatched,
    }
    files = {
        "index.html": render_page(result, changed_at),
        "link.txt": result.url + "\n",
        "latest.json": json.dumps(state, indent=2) + "\n",
    }
    return any([write_text(out / name, text) for name, text in files.items()])


# --- the run -----------------------------------------------------------------


class Models:
    """Looks models up on their own pages, through the cache, and keeps what was used."""

    def __init__(self, cache: dict[str, dict], today: date, get: aa_variants.Fetcher) -> None:
        self.cache, self.today, self.get = cache, today, get
        self.used: dict[str, dict] = {}

    def __call__(self, release: str, ids: set[str]) -> dict:
        self.cache, problems = aa_variants.refresh(self.cache, {release: ids}, self.today, self.get)
        if release not in self.cache:
            raise ParseError(f"could not read the variants of {'; '.join(problems)}")
        for problem in problems:
            print(f"warning: variants: {problem} (using the cached list)", file=sys.stderr)
        self.used[release] = self.cache[release]
        return self.cache[release]


def coding(out: Path, now: datetime, get: aa_variants.Fetcher) -> dict:
    """The Coding Agent Index arguments of ``write_charts``, empty when its page can't be read."""
    try:
        picked = aa_coding.select_for_summary(aa_coding.coding_agents(get(aa_coding.CODING_URL)))
    except (ParseError, OSError) as exc:
        print(f"warning: coding agents: {exc}", file=sys.stderr)
        return {}
    state = aa_coding.coding_state(picked)
    old = read_json(out / "charts.json") or {}
    same = old.get("coding_agents") == state and old.get("coding_changed_at")
    changed_at = old["coding_changed_at"] if same else f"{now:%Y-%m-%d %H:%M} UTC"
    return {
        "coding_agents": state,
        "coding_changed_at": changed_at,
        "coding_section": aa_coding.render_coding_section(picked, changed_at),
    }


def write_summary(
    out: Path, now: datetime, models: Models, get: aa_variants.Fetcher, get_bytes: Callable[[str], bytes]
) -> bool:
    """Write the chart and the summary page. False when a cost that should be there is missing."""
    entries, problems = aa_charts.top_models(aa_charts.leaderboard_models(get(aa_charts.LEADERBOARD_URL)), models)
    for problem in problems:
        print(f"warning: chart: {problem}", file=sys.stderr)

    ids = {e.release: {v["id"] for v in models.used[e.release]["variants"]} for e in entries}
    plans, problems = aa_priors.refresh(aa_priors.load(out / "plans.json"), ids, get_bytes)
    aa_priors.save(plans, out / "plans.json")
    for problem in problems:
        print(f"warning: plans: {problem}", file=sys.stderr)

    releases = {e.slug: e.release for e in entries}
    cache, problems = aa_costs.refresh(aa_costs.load(out / "costs.json"), list(releases), now.date(), releases, get)
    aa_costs.save(cache, out / "costs.json")
    for problem in problems:
        print(f"warning: full-run cost: {problem}", file=sys.stderr)
    runs = aa_costs.usd_by_slug(cache)

    changed = aa_charts.write_charts(entries, out, now, runs, plans, **coding(out, now, get))
    print(f"{'updated' if changed else 'unchanged'}: subscription costs", file=sys.stderr)
    missing = [slug for slug, release in releases.items() if release in plans.by_release and slug not in runs]
    if missing:
        print(f"error: no full-run cost for {', '.join(missing)}", file=sys.stderr)
    return not missing


def main(
    argv: list[str] | None = None,
    get: aa_variants.Fetcher = fetch,
    get_bytes: Callable[[str], bytes] = fetch_bytes,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", metavar="DIR", type=Path, help="regenerate the whole Pages site in DIR: the link and the costs")
    ap.add_argument("--explain", action="store_true", help="show which models were swapped")
    ap.add_argument("--open", action="store_true", help="open the link in your browser")
    args = ap.parse_args(argv)

    get = aa_variants.memo(get)
    now = datetime.now(timezone.utc)
    variants_path = args.write / "variants.json" if args.write else None
    models = Models(aa_variants.load(variants_path), now.date(), get)
    try:
        result = select(selected_models(flight_payload(get(SOURCE))), models)
    except (ParseError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    status = 0
    if args.explain:
        print(explain(result), file=sys.stderr)
    if args.write:
        print(f"{'updated' if write_link(result, args.write, now) else 'unchanged'}: link", file=sys.stderr)
        # The costs come from other pages, so a failure there must not hold back the link.
        try:
            status = 0 if write_summary(args.write, now, models, get, get_bytes) else 1
        except (ParseError, OSError) as exc:
            print(f"error: subscription costs: {exc}", file=sys.stderr)
            status = 1
        # On a failure the rest of the cache is kept: the next run may need it to fall back on.
        aa_variants.save(models.used if status == 0 else models.cache, variants_path)
    print(result.url)
    if args.open:
        webbrowser.open(result.url)
    return status


if __name__ == "__main__":
    sys.exit(main())
