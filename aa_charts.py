"""The top models at their API default effort, and what a run costs on a subscription.

Scores, lab names and lab colors come from the leaderboard that Artificial Analysis embeds in its
``/leaderboards/models`` page. Each model is shown once, at the effort its lab's API uses when none
is given, which Artificial Analysis records on the model's own page (see ``aa_variants``). That is
the view of the "API Default" switch on its home page.

Every column wears its lab's own color, the one Artificial Analysis uses for that lab. Beside each
model that Priors has a plan for (see ``aa_priors``) there is a thin bar: what one full run of the
index costs on that plan. It is a second measure, so it has its own labelled axis on the right, and
the figure is printed under the column because the cheapest bars are too short to read. The chart is a white card like Artificial Analysis's, with thin columns that have a 4px rounded cap,
the value on the cap, a solid hairline grid, and a legend. Because lab colors can be close to each
other, the lab is also named in each column's tooltip and in the table on the summary page.
"""
from __future__ import annotations

import html
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from aa_common import ParseError, display_name, flight_payload, parse_label, read_json, write_text
from aa_priors import MEASURED, Plan, Plans
from aa_variants import at_default, initial_models, release_of

LEADERBOARD_URL = "https://artificialanalysis.ai/leaderboards/models"
TOP_N = 12  # as many as Artificial Analysis's own home page shows
NEUTRAL = "#898781"  # a lab the site gives no usable color
THIN_COLOR = "#52514e"  # the cost bars: one neutral, since they are a measure, not a lab
THIN_LABEL = "Cost of one full index run on a subscription (right axis)"
DASHED_LABEL = "Dashed: estimated or preliminary plan figure"
TITLE = "Top models at API default effort"

# Geometry of the chart, in SVG user units. The plot starts lower when the legend wraps.
W, LEFT, RIGHT = 760, 128, 24
RIGHT_AXIS = 60  # room on the right for the dollar axis when cost bars are drawn
TOP, PLOT_H, LABEL_BAND = 92, 240, 150
COST_ROW = 20  # the line of dollar figures between the baseline and the model names
LEGEND_ROW = 16
MAX_BAR = 24  # columns are capped at 24px; the rest of the slot is air
THIN_BAR = 8
BAR_GAP = 2  # surface gap between the two touching bars
LABEL_CHARS = 34

# Always light: a white card with a hairline border, like Artificial Analysis.
STYLE = """
.aa-chart{--surface:#ffffff;--ink:#0b0b0b;--ink2:#52514e;--muted:#898781;--grid:#e1e0d9;--axis:#c3c2b7;--border:#e1e0d9}
.aa-chart text{font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
.aa-chart .surface{fill:var(--surface);stroke:var(--border)}
.aa-chart .grid{stroke:var(--grid);stroke-width:1}
.aa-chart .axis{stroke:var(--axis);stroke-width:1}
.aa-chart .title{fill:var(--ink);font-size:16px;font-weight:600}
.aa-chart .sub,.aa-chart .tick,.aa-chart .credit{fill:var(--muted);font-size:11px}
.aa-chart .sub{font-size:12px;fill:var(--ink2)}
.aa-chart .lbl{fill:var(--ink2);font-size:11px}
.aa-chart .val{fill:var(--ink);font-size:12px;font-weight:600}
.aa-chart .cost{fill:var(--ink);font-size:11px}
.aa-chart .legend{fill:var(--ink2);font-size:12px}
""".strip()

_HEX = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})")


def clean_color(value: object) -> str:
    """A hex color from the site, or the neutral gray. The value is remote data that ends up in
    an SVG attribute, so anything that is not a plain hex color is dropped."""
    if isinstance(value, str) and _HEX.fullmatch(value.strip()):
        v = value.strip().lower()
        if len(v) == 4:
            v = "#" + "".join(ch * 2 for ch in v[1:])
        return v
    return NEUTRAL


@dataclass(frozen=True)
class Entry:
    slug: str
    name: str  # as the site names it, e.g. "Claude Opus 5.5 (Xhigh, Default Fallback)"
    label: str  # shorter, without the effort tag, for the axis
    lab: str
    color: str  # the lab's color, as a lowercase 6-digit hex
    score: float
    effort: str | None  # the default effort, None when Artificial Analysis gives none
    release: str  # the model it is a variant of, as Artificial Analysis slugs it


@dataclass(frozen=True)
class Cost:
    api: float  # one full index run at API prices, USD
    sub: float  # the same run paid from the subscription, USD
    plan: Plan

    @property
    def measured(self) -> bool:
        return self.plan.status == MEASURED


# --- reading the leaderboard -------------------------------------------------


def leaderboard_models(page: str) -> list[dict]:
    """The models on the leaderboard page: ``{id, name, release, intelligenceIndex, modelCreatorName,
    modelCreatorColor}`` (older pages had a ``slug`` instead of the id and release)."""
    models = initial_models(flight_payload(page), "leaderboard page")
    usable = [
        m
        for m in models
        if {"name", "intelligenceIndex"} <= m.keys() and (isinstance(m.get("slug"), str) or isinstance(m.get("id"), str))
    ]
    if not usable:
        raise ParseError("leaderboard has no entries with an Intelligence Index")
    return usable


def short_name(name: str) -> str:
    """Drop the effort tag and any fallback note from a name: "GPT-6 Astra (Xhigh)" -> "GPT-6 Astra"."""
    name = display_name(name)
    label = parse_label(name)
    if label.effort is None:
        return name
    start = name.rindex("(")
    tokens = [t.strip() for t in name[start + 1 : name.rindex(")")].split(",")]
    rest = [t for t in tokens if t.lower() != label.effort]
    base = name[:start].rstrip()
    return f"{base} ({', '.join(rest)})" if rest else base


def _score(m: dict) -> float | None:
    v = m["intelligenceIndex"]
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


def top_models(
    models: list[dict], lookup: Callable[[str, set[str]], dict], n: int = TOP_N
) -> tuple[list[Entry], list[str]]:
    """The ``n`` highest-scoring models at their API default effort, and a list of problems.

    ``lookup(release, variant_ids)`` returns the model's ``aa_variants`` cache entry; it costs a
    request, so it is asked only while a model could still make the list: a model's best score at
    any effort bounds what it can score at its default.
    """
    grouped: dict[str, list[dict]] = {}
    for m in models:
        if release_of(m) and isinstance(m.get("id"), str) and _score(m) is not None:
            grouped.setdefault(release_of(m), []).append(m)
    best = {r: max(map(_score, ms)) for r, ms in grouped.items()}
    entries: list[Entry] = []
    problems: list[str] = []
    for release in sorted(best, key=lambda r: (-best[r], r)):
        if len(entries) >= n and sorted((e.score for e in entries), reverse=True)[n - 1] >= round(best[release], 1):
            break
        info = lookup(release, {m["id"] for m in grouped[release]})
        wanted = {v["id"]: v for v in at_default(info)}
        scored = [m for m in grouped[release] if m["id"] in wanted]
        if not scored:
            problems.append(f"{release}: no score at its default effort ({info['default_effort'] or 'not given'}), left out")
            continue
        m = max(scored, key=lambda m: (_score(m), m["name"]))
        v = wanted[m["id"]]
        entries.append(
            Entry(
                slug=v["slug"],
                name=m["name"],
                label=short_name(m["name"]),
                lab=m.get("modelCreatorName") or "",
                color=clean_color(m.get("modelCreatorColor")),
                score=round(_score(m), 1),
                effort=info["default_effort"],
                release=release,
            )
        )
    if not entries:
        raise ParseError("no models with a score at their default effort")
    entries.sort(key=lambda e: (-e.score, e.name))
    return entries[:n], problems


# --- subscription cost -------------------------------------------------------


def usd(value: float) -> str:
    if value >= 100:
        return f"${value:,.0f}"
    if value >= 10:
        return f"${value:.0f}"
    return f"${value:.2f}"


def subscription_cost(e: Entry, runs: dict[str, float], plans: Plans | None, now: datetime) -> Cost | None:
    """What a full index run costs for ``e`` on its plan, or None without a plan or a run cost.
    ``runs`` maps a slug to the API cost."""
    plan = plans.by_release.get(e.release) if plans else None
    api = runs.get(e.slug)
    if plan is None or api is None:
        return None
    return Cost(api, api / plan.multiple(now), plan)


def _nice(top: float) -> tuple[int, int]:
    """A 1/2/5 step giving at most four steps up to ``top``, and the rounded-up maximum."""
    step = next(m * 10**p for p in range(10) for m in (1, 2, 5) if math.ceil(top / (m * 10**p)) <= 4)
    return step, math.ceil(top / step) * step


# --- drawing -----------------------------------------------------------------


def _esc(text: str) -> str:
    return html.escape(text, quote=True)


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def axis_label(e: Entry) -> str:
    """The label under a column: the model and its default effort."""
    if e.effort is None:
        return _clip(e.label, LABEL_CHARS)
    if e.label.endswith(")"):
        body, tag = e.label[:-1], f", {e.effort})"
    else:
        body, tag = e.label, f" ({e.effort})"
    return _clip(body, LABEL_CHARS - len(tag)) + tag


def legend_items(
    entries: list[Entry], thin: bool = False, dashed: bool = False
) -> tuple[list[tuple[float, int, str, str, int]], int]:
    """One swatch per lab in the chart, in rank order, then the cost bar's key and the dashed one,
    wrapped to the chart width. Returns ``([(x, row, fill, name, swatch_width), ...], row_count)``."""
    labs: dict[str, str] = {}
    for e in entries:
        labs.setdefault(e.lab or "Unknown", e.color)
    keys = [(name, color, 10) for name, color in labs.items()]
    if thin:
        keys.append((THIN_LABEL, THIN_COLOR, THIN_BAR // 2))
    if thin and dashed:
        keys.append((DASHED_LABEL, "none", THIN_BAR // 2))
    items, x, row = [], 24.0, 0
    for name, color, swatch in keys:
        width = 16 + len(name) * 6.6
        if x > 24 and x + width > W - 24:
            x, row = 24.0, row + 1
        items.append((x, row, color, name, swatch))
        x += width + 20
    return items, row + 1


def _swatch(x: float, y: float, width: int, fill: str) -> str:
    if fill == "none":  # the dashed key: an outline, like its bars
        return f'<rect x="{x + 0.5:.1f}" y="{y + 0.5}" width="{width - 1}" height="9" rx="2" {DASHED}/>'
    return f'<rect x="{x:.1f}" y="{y}" width="{width}" height="10" rx="2" fill="{fill}"/>'


DASHED = f'fill="#ffffff" stroke="{THIN_COLOR}" stroke-width="1" stroke-dasharray="2 1.5"'


def _cost_bar(x: float, top: float, base: float, c: Cost) -> str:
    """The thin cost bar: solid for a measured figure, a dashed outline for any other."""
    if not c.measured:
        return f'<path {DASHED} d="{_column(x + 0.5, THIN_BAR - 1, top + 0.5, base)}"/>'
    return f'<path fill="{THIN_COLOR}" d="{_column(x, THIN_BAR, top, base)}"/>'


def _scale(top_score: float) -> tuple[int, int]:
    """Tick step and axis maximum, with headroom above the tallest column."""
    step = 10 if top_score <= 40 else 20
    return step, (math.floor(top_score / step) + 1) * step


def _column(x: float, width: float, top: float, base: float) -> str:
    """A column path: 4px rounded cap, square at the baseline."""
    r = min(4.0, base - top, width / 2)
    return (
        f"M{x:.1f},{base:.1f} V{top + r:.1f} Q{x:.1f},{top:.1f} {x + r:.1f},{top:.1f} "
        f"H{x + width - r:.1f} Q{x + width:.1f},{top:.1f} {x + width:.1f},{top + r:.1f} V{base:.1f} Z"
    )


def cost_text(c: Cost) -> str:
    kind = "" if c.measured else f", {c.plan.status}"
    return f"{usd(c.sub)} on {c.plan.name}{kind}"


def render_svg(entries: list[Entry], costs: list[Cost | None] | None = None) -> str:
    """The chart. Each entry with a cost gets a thin bar beside its column."""
    costs = costs or [None] * len(entries)
    thin = any(costs)
    axis = _nice(max(c.sub for c in costs if c)) if thin else None
    right = RIGHT_AXIS if thin else RIGHT
    legend, rows = legend_items(entries, thin, any(c and not c.measured for c in costs))
    plot_top = TOP + LEGEND_ROW * (rows - 1)
    base = plot_top + PLOT_H
    label_y = base + 12 + (COST_ROW if thin else 0)
    height = label_y - 12 + LABEL_BAND
    step, ymax = _scale(max(e.score for e in entries))
    slot = min((W - LEFT - right) / len(entries), 90)
    bar_w = min(float(MAX_BAR), slot * 0.45)
    group_w = bar_w + (BAR_GAP + THIN_BAR if thin else 0)
    desc = "; ".join(
        f"{i}. {axis_label(e)}, {e.lab}: {e.score:.1f}" + (f", full index run {cost_text(c)}" if c else "")
        for i, (e, c) in enumerate(zip(entries, costs), 1)
    )

    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" class="aa-chart" viewBox="0 0 {W} {height}" width="{W}" height="{height}"'
        ' role="img" aria-labelledby="t-default d-default">',
        f'<title id="t-default">{_esc(TITLE)}</title>',
        f'<desc id="d-default">{_esc(desc)}</desc>',
        f"<style>{STYLE}</style>",
        f'<rect class="surface" x="0.5" y="0.5" width="{W - 1}" height="{height - 1}" rx="12"/>',
        f'<text class="title" x="24" y="34">{_esc(TITLE)}</text>',
        f'<text class="credit" x="{W - 24}" y="34" text-anchor="end">Data: artificialanalysis.ai'
        + (", mypriors.com" if thin else "")
        + "</text>",
        '<text class="sub" x="24" y="54">Artificial Analysis Intelligence Index, higher is better</text>',
    ]

    for x, row, fill, name, swatch in legend:
        y = LEGEND_ROW * row
        out.append(_swatch(x, 64 + y, swatch, fill))
        out.append(f'<text class="legend" x="{x + 16:.1f}" y="{73 + y}">{_esc(name)}</text>')

    for t in range(0, ymax + 1, step):
        y = base - t / ymax * PLOT_H
        out.append(f'<line class="{"axis" if t == 0 else "grid"}" x1="{LEFT}" x2="{W - right}" y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(f'<text class="tick" x="{LEFT - 8}" y="{y + 4:.1f}" text-anchor="end">{t}</text>')

    if axis:
        cstep, cmax = axis
        out.append(f'<line class="axis" x1="{W - right}" x2="{W - right}" y1="{plot_top}" y2="{base}"/>')
        for t in range(0, cmax + 1, cstep):
            y = base - t / cmax * PLOT_H
            out.append(f'<line class="axis" x1="{W - right}" x2="{W - right + 4}" y1="{y:.1f}" y2="{y:.1f}"/>')
            out.append(f'<text class="tick" x="{W - right + 8}" y="{y + 4:.1f}">${t:,}</text>')
        out.append(f'<text class="tick" x="{LEFT - 8}" y="{base + 17}" text-anchor="end">Cost of a run</text>')

    for i, (e, c) in enumerate(zip(entries, costs)):
        slot_x = LEFT + i * slot
        left_edge = slot_x + slot / 2 - group_w / 2
        cx = left_edge + bar_w / 2
        top = base - e.score / ymax * PLOT_H
        tip = f"{axis_label(e)}, {e.lab}: {e.score:.1f}"
        shapes = f'<path fill="{e.color}" d="{_column(left_edge, bar_w, top, base)}"/>'
        if axis:
            shapes += f'<text class="cost" x="{slot_x + slot / 2:.1f}" y="{base + 17}" text-anchor="middle">{usd(c.sub) if c else "–"}</text>'
        if axis and c:
            tip += f" · one full index run costs {cost_text(c)} ({usd(c.api)} at API prices)"
            shapes += _cost_bar(left_edge + bar_w + BAR_GAP, base - c.sub / axis[1] * PLOT_H, base, c)
        out.append(
            f"<g><title>{_esc(tip)}</title>"
            f'<rect x="{slot_x:.1f}" y="{plot_top}" width="{slot:.1f}" height="{PLOT_H}" fill="transparent"/>'
            f"{shapes}"
            f'<text class="val" x="{cx:.1f}" y="{top - 6:.1f}" text-anchor="middle">{e.score:.1f}</text>'
            f'<text class="lbl" transform="translate({cx:.1f} {label_y:.1f}) rotate(-45)" text-anchor="end">'
            f"{_esc(axis_label(e))}</text></g>"
        )
    out.append("</svg>")
    return "\n".join(out)


# --- the summary page --------------------------------------------------------


def _date(d: datetime) -> str:
    return f"{d:%B} {d.day}"


def promo_notes(costs: list[Cost | None], now: datetime) -> list[str]:
    """One line per promotion the costs count, with its last day (Pacific, as labs state it)."""
    notes = []
    for c in costs:
        if c and c.plan.promo_on(now):
            until = datetime.fromisoformat(c.plan.promo_until.replace("Z", "+00:00"))
            last = _date(until - timedelta(hours=8, seconds=1))
            notes.append(f"{c.plan.name.split()[0]} plans have {c.plan.promo_multiple:g}x usage until {last}, counted here.")
    return list(dict.fromkeys(notes))


def _plan_cell(c: Cost) -> str:
    p = c.plan
    fee = f" (${p.fee_usd:g}/month)" if p.fee_usd else ""
    name = _esc(p.name + fee)
    if p.source.startswith("https://"):
        name = f'<a href="{_esc(p.source)}">{name}</a>'
    if c.measured:
        return name
    return f'{name}<br><span class="muted">{_esc(p.status.capitalize())}{": " + _esc(p.note) if p.note else ""}</span>'


def render_summary(
    entries: list[Entry],
    costs: list[Cost | None],
    changed_at: str,
    now: datetime,
    plans_date: str = "",
    coding_section: str | None = None,
    runs: dict[str, float] | None = None,
) -> str:
    rows = []
    for i, (e, c) in enumerate(zip(entries, costs), 1):
        money = (
            f'<td class="num"><strong>{usd(c.sub)}</strong></td><td class="num">{usd(c.api)}</td>'
            f'<td class="num">{c.api / c.sub:.1f}x</td><td>{_plan_cell(c)}</td>'
            if c
            else f'<td class="num">–</td><td class="num">{usd((runs or {})[e.slug]) if e.slug in (runs or {}) else "–"}</td>'
            '<td class="num">–</td><td class="muted">No plan figure yet</td>'
        )
        rows.append(
            f'<tr><td class="num">{i}</td><td class="name">{_esc(e.label)}</td><td>{_esc(e.lab)}</td>'
            f'<td>{_esc(e.effort or "not given")}</td><td class="num">{e.score:.1f}</td>{money}</tr>'
        )
    promos = "".join(f"<p><strong>{_esc(n)}</strong></p>\n" for n in promo_notes(costs, now))
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{TITLE}</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ background: #fff; color: #0b0b0b; font: 16px/1.5 system-ui, sans-serif; max-width: 60rem; margin: 3rem auto; padding: 0 1rem; }}
  a {{ color: #2a78d6; }}
  svg {{ max-width: 100%; height: auto; }}
  section {{ margin: 2.5rem 0; }}
  summary {{ cursor: pointer; margin-top: .5rem; }}
  .scroll {{ overflow-x: auto; }}
  table {{ border-collapse: collapse; margin-top: .5rem; }}
  th, td {{ text-align: left; vertical-align: top; padding: .25rem .9rem .25rem 0; }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .name {{ white-space: nowrap; }}
  .muted {{ color: #52514e; }}
  td .muted {{ font-size: .85em; }}
</style>
</head>
<body>
<h1>{TITLE}</h1>
<p>The highest-scoring models on the Artificial Analysis Intelligence Index, each at the effort its
API uses when you don't choose one, and what one full run of the index costs on a subscription.
Data last changed {_esc(changed_at)}.</p>
{promos}<section id="default">
{render_svg(entries, costs)}
<div class="scroll"><table><thead><tr><th>#</th><th>Model</th><th>Lab</th><th>Default effort</th><th class="num">Index</th><th class="num">Run on plan</th><th class="num">Run on API</th><th class="num">Plan gives</th><th>Plan</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>
</section>
<p class="muted">The subscription cost is Artificial Analysis's cost for the run divided by how much more
usage the plan gives than its fee buys at API prices. The plan figures are
<a href="https://mypriors.com/subsidies">Adam Holter's Priors</a>'{f" of {_esc(plans_date)}" if plans_date else ""}, built from
<a href="https://newsletter.semianalysis.com/p/anthropic-subscriptions-offer-5x">SemiAnalysis</a> and
<a href="https://realapipricing.com">Real API Pricing</a> measurements, on the plan Priors prices the
model at by default. They assume the whole allowance is used, so what you pay is higher if you use less.
Dashed bars rest on an estimate or an early figure; the table says why.</p>
<p class="muted"><a href="./">Open these models on Artificial Analysis</a> ·
<a href="./#info">what the link swaps</a> · <a href="bookmark.html">bookmark</a>{' · <a href="#coding-agents">coding agents</a>' if coding_section else ""}</p>
{coding_section or ""}
</body>
</html>
"""


def write_charts(
    entries: list[Entry],
    out: Path,
    now: datetime,
    runs: dict[str, float] | None = None,
    plans: Plans | None = None,
    coding_agents: list[dict] | None = None,
    coding_changed_at: str | None = None,
    coding_section: str | None = None,
) -> bool:
    """Write summary.html, charts/default.svg and charts.json under ``out``. False if nothing changed.

    ``runs`` maps a variant slug to the cost in USD of a full index run at API prices; with
    ``plans`` it feeds the subscription costs. The ``coding_*`` arguments feed the Coding Agent
    Index table; pass None to leave it out.
    """
    costs = [subscription_cost(e, runs or {}, plans, now) for e in entries]
    rows = [
        {
            "name": e.name,
            "lab": e.lab,
            "color": e.color,
            "effort": e.effort,
            "score": e.score,
            "full_run_api": (runs or {}).get(e.slug),
            "full_run_subscription": c and round(c.sub, 2),
            "plan": c and c.plan.name,
            "plan_multiple": c and round(c.api / c.sub, 1),
            "plan_status": c and c.plan.status,
        }
        for e, c in zip(entries, costs)
    ]
    state: dict = {"models": rows}
    if coding_agents is not None:
        state |= {"coding_agents": coding_agents, "coding_changed_at": coding_changed_at}
    old = read_json(out / "charts.json")
    if old and {k: old.get(k) for k in state} == state and old.get("changed_at"):
        changed_at = old["changed_at"]
    else:
        changed_at = f"{now:%Y-%m-%d %H:%M} UTC"
    files = {
        "charts.json": json.dumps({"changed_at": changed_at, **state}, indent=2) + "\n",
        "summary.html": render_summary(entries, costs, changed_at, now, plans.date if plans else "", coding_section, runs),
        "charts/default.svg": '<?xml version="1.0" encoding="UTF-8"?>\n' + render_svg(entries, costs) + "\n",
    }
    return any([write_text(out / rel, text) for rel, text in files.items()])
