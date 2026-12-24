"""What each model costs on a subscription, pulled from Adam Holter's Priors.

Priors (https://mypriors.com, https://github.com/adamholter/priors, MIT) builds its plan figures
from SemiAnalysis's published measurements, which it types in by hand and which win, and from Real
API Pricing's dataset (https://realapipricing.com), which it scrapes, plus a few labelled
estimates. It publishes the result as one file, rebuilt about every 15 minutes, and that file is
what this reads. Each ``subscription-token-price`` row has a plan, what a million tokens cost on it
(the monthly fee over the tokens it allows) and the API list price. The multiplier is the API price
over the plan price at the row's own token mix: how much further the plan goes than the API.

``plans_by_variant`` follows Priors' own ``subscriptionPrices`` (``src/data/subscription.ts``) at
its default settings, so these are the figures its subscription cost view uses:

* the plan is Priors' default for the model, a common plan near the best value;
* Fable, which may use only half of Claude's weekly limit, is charged for what it takes from it;
* a model assumed to match another gets that model's multiplier, and an OpenAI model that Codex
  lists but nobody has measured gets the median of the measured ones;
* a promotion that is running (Claude's doubled holiday usage) counts until its stated end.

One difference: Priors prices a model that has a free tier at $0. This is about subscriptions, so
its paid plan is used instead.

Models are matched by Artificial Analysis's own variant ids, which Priors keeps on the rows it
reads from there. What was found is cached in ``plans.json``, and a failed fetch falls back to it.
"""
from __future__ import annotations

import gzip
import json
import math
import statistics
import zlib
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from aa_common import ParseError, fetch_bytes, read_json, write_text

SNAPSHOT_URL = "https://raw.githubusercontent.com/adamholter/priors/data-live/data/snapshots/latest.json.gz"
PRICE_ROWS = "subscription-token-price"
CODEX_ROWS = "codex-plus-messages"
MAX_MULTIPLE = 1000  # beyond this a figure is a mistake, not a plan

# How far a figure can be trusted. Anything but MEASURED is drawn dashed.
MEASURED, PRELIMINARY, ESTIMATED = "measured", "preliminary", "estimated"


@dataclass(frozen=True)
class Plan:
    name: str  # "Claude Max 5x"
    fee_usd: float | None  # per month
    base_multiple: float  # API value over the fee, without any promotion
    status: str  # MEASURED, PRELIMINARY or ESTIMATED
    note: str = ""  # why it is not simply measured
    source: str = ""  # where Priors has it from
    promo_multiple: float = 1.0
    promo_from: str = ""  # ISO times
    promo_until: str = ""

    def promo_on(self, now: datetime) -> bool:
        if self.promo_multiple == 1 or not self.promo_until:
            return False
        return _time(self.promo_from) <= now < _time(self.promo_until)

    def multiple(self, now: datetime) -> float:
        return self.base_multiple * (self.promo_multiple if self.promo_on(now) else 1)


def _time(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def _pos(v: object) -> float | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v > 0:
        return float(v)
    return None


# --- reading the snapshot ----------------------------------------------------


def parse_snapshot(raw: bytes) -> dict:
    try:
        data = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
    except (OSError, EOFError, zlib.error, ValueError) as exc:
        raise ParseError(f"Priors snapshot is not readable: {exc}") from exc
    if isinstance(data, dict) and isinstance(data.get("snapshot"), dict):
        data = data["snapshot"]  # the form the site itself serves
    if not isinstance(data, dict) or not all(isinstance(data.get(k), list) for k in ("models", "variants", "observations")):
        raise ParseError("Priors snapshot has no models, variants and observations")
    if not any(o.get("benchmarkId") == PRICE_ROWS for o in data["observations"]):
        raise ParseError(f"Priors snapshot has no {PRICE_ROWS} rows")
    return data


def _api_price(prices: dict | None, mix: dict | None) -> float | None:
    """The API price of a million tokens at ``mix``. Unpublished cache prices follow the usual
    convention: a read costs a tenth of the input price, a write 1.25 times it."""
    if not isinstance(prices, dict) or not isinstance(mix, dict):
        return None
    inp, out = _pos(prices.get("input")), _pos(prices.get("output"))
    if inp is None or out is None:
        return None
    cached = _pos(prices.get("cached")) or inp * 0.1
    write = _pos(prices.get("cacheWrite")) or inp * 1.25
    share = {k: _pos(mix.get(k)) or 0.0 for k in ("cache", "input", "cacheWrite", "output")}
    return _pos(share["cache"] * cached + share["input"] * inp + share["cacheWrite"] * write + share["output"] * out)


def _aa_prices(variants: list[dict]) -> dict[str, dict]:
    """Artificial Analysis's list prices by model, for rows that carry none."""
    out: dict[str, dict] = {}
    for v in variants:
        meta = (v.get("sourceModel") or {}).get("metadata") or {}
        if v.get("modelId") not in out and _pos(meta.get("price1mInputTokens")) and _pos(meta.get("price1mOutputTokens")):
            out[v["modelId"]] = {
                "input": meta["price1mInputTokens"],
                "output": meta["price1mOutputTokens"],
                "cached": meta.get("cacheHitPrice"),
                "cacheWrite": meta.get("cacheWritePrice"),
            }
    return out


def _status(row: dict) -> tuple[str, str]:
    caveat = row.get("preliminary")
    if not isinstance(caveat, dict):
        return MEASURED, ""
    label = str(caveat.get("label") or "").lower()
    return (ESTIMATED if label.startswith("estimat") else PRELIMINARY), str(caveat.get("short") or "")


def model_plans(snapshot: dict) -> dict[str, Plan]:
    """The default plan of every model Priors can price on one, by Priors' model id."""
    model_of = {v["id"]: v["modelId"] for v in snapshot["variants"]}
    lab_of = {m["id"]: m.get("labId") for m in snapshot["models"]}
    names = {m["id"]: m.get("name") or m["id"] for m in snapshot["models"]}
    listed = _aa_prices(snapshot["variants"])

    def model_id(o: dict) -> str:
        return model_of.get(o["variantId"]) or o["variantId"].split("@")[0]

    out: dict[str, Plan] = {}
    assumed: list[tuple[str, dict, str]] = []
    codex: list[str] = []
    for o in snapshot["observations"]:
        if o.get("benchmarkId") == CODEX_ROWS and _pos(o.get("value")):
            codex.append(model_id(o))
        if o.get("benchmarkId") != PRICE_ROWS or not isinstance(o.get("details"), dict):
            continue
        model, row, value = model_id(o), o["details"], o.get("value")
        if row.get("free"):
            row = row.get("paid")
            if not isinstance(row, dict):
                continue
            value = row.get("value")
        source = str(row.get("source") or o.get("sourceUrl") or "")
        if row.get("listOnly") or not row.get("plan"):
            continue
        if row.get("sameAs"):
            assumed.append((model, row, source))
            continue
        ratio = _pos(row.get("ratio"))  # the plan's share of the API price, when published as such
        price, api = _pos(value), _api_price(row.get("listPrice") or listed.get(model), row.get("mix"))
        multiple = 1 / ratio if ratio else api / price if price and api else None
        if multiple and multiple <= MAX_MULTIPLE:
            status, note = _status(row)
            out[model] = Plan(str(row["plan"]), _pos(row.get("feeUsd")), multiple, status, note, source)

    for model, row, source in assumed:
        other = row["sameAs"]
        own = str(row["plan"]).split(" (assumed same as ")[0]
        on_plan = next((p for p in row.get("plans") or [] if p.get("plan") == own), None)
        if on_plan:
            price, api = _pos(on_plan.get("usdPerMtok")), _api_price(row.get("listPrice") or listed.get(other), row.get("mix"))
            multiple, fee = (api / price if price and api else None), _pos(on_plan.get("feeUsd"))
        else:
            multiple, fee = (out[other].base_multiple, out[other].fee_usd) if other in out else (None, None)
            own = out[other].name if other in out else own
        if multiple:
            multiple /= _pos(row.get("poolRate")) or 1
            out[model] = Plan(own, fee, multiple, ESTIMATED, f"Assumed to get what {names.get(other, other)} gets.", source)

    measured = [m for m in dict.fromkeys(codex) if m in out]
    share = statistics.median(1 / out[m].base_multiple for m in measured) if measured else 0
    for model in dict.fromkeys(codex):
        if model not in out and measured:
            nearest = min(measured, key=lambda m: abs(1 / out[m].base_multiple - share))
            note = "Not measured. The median of the OpenAI models that are."
            out[model] = Plan(out[nearest].name, out[nearest].fee_usd, 1 / share, ESTIMATED, note, out[nearest].source)

    for resets in snapshot.get("planResets") or []:
        for promo in resets.get("promos") or []:
            if not (_pos(promo.get("multiple")) and promo.get("from") and promo.get("until")):
                continue
            for model, plan in out.items():
                # Only the lab's own plans: "Claude Max 5x", never "Devin Pro". The latest promo wins.
                if lab_of.get(model) == resets.get("labId") and plan.name.startswith(f"{resets.get('plan')} "):
                    if promo["until"] >= plan.promo_until:
                        extra = {"promo_multiple": float(promo["multiple"]), "promo_from": promo["from"], "promo_until": promo["until"]}
                        out[model] = Plan(**{**asdict(plan), **extra})
    return out


def plans_by_variant(snapshot: dict) -> dict[str, Plan]:
    """The same, by Artificial Analysis variant id."""
    model_of = {v["id"]: v["modelId"] for v in snapshot["variants"]}
    plans = model_plans(snapshot)
    out: dict[str, Plan] = {}
    for o in snapshot["observations"]:
        aa_id, model = o.get("sourceModelId"), model_of.get(o.get("variantId"))
        if isinstance(aa_id, str) and model in plans:
            out.setdefault(aa_id, plans[model])
    return out


# --- the cache ---------------------------------------------------------------


@dataclass(frozen=True)
class Plans:
    date: str  # the Priors snapshot's own date
    by_release: dict[str, Plan]  # Artificial Analysis release slug -> plan


def load(path: Path) -> Plans | None:
    data = read_json(path)
    if not data or not isinstance(data.get("plans"), dict) or not isinstance(data.get("date"), str):
        return None
    try:
        return Plans(data["date"], {r: Plan(**p) for r, p in data["plans"].items()})
    except TypeError:
        return None  # written by another version


def save(plans: Plans, path: Path) -> bool:
    rows = {r: {**asdict(p), "base_multiple": round(p.base_multiple, 2)} for r, p in sorted(plans.by_release.items())}
    return write_text(path, json.dumps({"date": plans.date, "source": SNAPSHOT_URL, "plans": rows}, indent=2) + "\n")


def refresh(
    cached: Plans | None, wanted: dict[str, set[str]], fetcher: Callable[[str], bytes] = fetch_bytes
) -> tuple[Plans, list[str]]:
    """The plans of ``wanted`` (release -> its Artificial Analysis variant ids), read fresh.

    Returns them and a list of problems. When Priors cannot be read the cached figures are used,
    and with nothing cached the failure is raised. A model Priors has no plan for is left out.
    """
    try:
        snapshot = parse_snapshot(fetcher(SNAPSHOT_URL))
        by_id = plans_by_variant(snapshot)
    except (ParseError, OSError, KeyError, TypeError, AttributeError, ValueError) as exc:
        if cached is None:
            raise ParseError(f"Priors: {exc!r}") from exc
        return cached, [f"{exc!r} (using the figures of {cached.date})"]
    found = {}
    for release, ids in wanted.items():
        plan = next((by_id[i] for i in sorted(ids) if i in by_id), None)
        if plan:
            found[release] = plan
    return Plans(str(snapshot.get("date") or "")[:10], found), []
