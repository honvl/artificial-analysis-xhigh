import gzip
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import aa_common as common  # noqa: E402
import aa_priors as pr  # noqa: E402

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
AFTER = datetime(2027, 1, 5, tzinfo=timezone.utc)
MIX = {"cache": 0.9, "input": 0.08, "output": 0.02}
LIST = {"cached": 1.0, "input": 10.0, "output": 50.0}  # $2.70 a million at MIX
LABS = {"opus": "anthropic", "opus-go": "anthropic", "haiku": "anthropic", "sol": "openai", "luna": "openai", "terra": "openai",
        "carbon": "google", "argon": "google", "kimi": "kimi", "ember": "meta"}


def row(model, value, plan="Claude Max 5x", source="https://example.com/post", aa_id=None, **details):
    d = {"plan": plan, "feeUsd": 100, "mix": MIX, "listPrice": LIST, **details}
    return {"benchmarkId": pr.PRICE_ROWS, "variantId": f"{model}@default", "value": value, "sourceUrl": source,
            "details": {k: v for k, v in d.items() if v is not None}}


def codex(model):
    return {"benchmarkId": pr.CODEX_ROWS, "variantId": f"{model}@default", "value": 50}


def aa_row(model, aa_id, effort="max"):
    return {"benchmarkId": "aa-index", "variantId": f"{model}@{effort}", "value": 50, "sourceModelId": aa_id}


def snapshot(*observations, resets=(), prices=None):
    variants = [{"id": f"{m}@{e}", "modelId": m} for m in LABS for e in ("default", "max")]
    for m, meta in (prices or {}).items():
        variants.append({"id": f"{m}@aa", "modelId": m, "sourceModel": {"metadata": meta}})
    return {"date": "2026-12-24T10:00:00Z", "models": [{"id": m, "name": m.title(), "labId": lab} for m, lab in LABS.items()],
            "variants": variants, "observations": list(observations), "planResets": list(resets)}


def one(observation, **kw):
    plans = pr.model_plans(snapshot(observation, **kw))
    return next(iter(plans.values()), None)


class Multiples(unittest.TestCase):
    def test_api_price_at_the_row_s_mix_over_the_plan_price(self):
        p = one(row("opus", 0.27))
        self.assertAlmostEqual(p.base_multiple, 10.0)
        self.assertEqual((p.name, p.fee_usd, p.status, p.source), ("Claude Max 5x", 100, pr.MEASURED, "https://example.com/post"))

    def test_cache_prices_default_to_the_usual_convention(self):
        mix = {"cache": 0.5, "cacheWrite": 0.1, "input": 0.3, "output": 0.1}
        p = one(row("opus", 1.0, mix=mix, listPrice={"input": 10.0, "output": 50.0}))
        self.assertAlmostEqual(p.base_multiple, 0.5 * 1 + 0.1 * 12.5 + 0.3 * 10 + 0.1 * 50)

    def test_a_row_without_list_prices_uses_artificial_analysis_s(self):
        meta = {"price1mInputTokens": 10.0, "price1mOutputTokens": 50.0, "cacheHitPrice": 1.0}
        self.assertAlmostEqual(one(row("opus", 0.27, listPrice=None), prices={"opus": meta}).base_multiple, 10.0)
        self.assertIsNone(one(row("opus", 0.27, listPrice=None)))

    def test_a_published_share_of_the_api_price_wins(self):
        self.assertAlmostEqual(one(row("opus", 0.27, ratio=0.25)).base_multiple, 4.0)

    def test_rows_that_are_not_a_plan_price_are_skipped(self):
        self.assertIsNone(one(row("opus", 0.27, listOnly=True)))
        self.assertIsNone(one(row("opus", 0.27, plan=None)))
        self.assertIsNone(one(row("opus", 0.0)))
        self.assertIsNone(one(row("opus", 0.0001)))  # 27,000x is a mistake

    def test_a_free_model_uses_its_paid_plan(self):
        paid = {"plan": "Muse Code", "feeUsd": 20, "value": 0.54, "mix": MIX, "listPrice": LIST, "source": "https://example.com/paid"}
        p = one(row("ember", 0, plan="Free", free=True, paid=paid))
        self.assertEqual((p.name, p.source), ("Muse Code", "https://example.com/paid"))
        self.assertAlmostEqual(p.base_multiple, 5.0)
        self.assertIsNone(one(row("ember", 0, plan="Free", free=True)))

    def test_caveats_become_a_status_and_a_note(self):
        est = one(row("opus", 0.27, preliminary={"label": "Estimated", "short": "Opus 5.5's figures."}))
        self.assertEqual((est.status, est.note), (pr.ESTIMATED, "Opus 5.5's figures."))
        self.assertEqual(one(row("opus", 0.27, preliminary={"label": "Preliminary"})).status, pr.PRELIMINARY)


class Assumed(unittest.TestCase):
    def test_a_model_assumed_to_match_another(self):
        plans = pr.model_plans(snapshot(
            row("argon", 1, plan="Google AI Ultra 20x (assumed same as Carbon)", sameAs="carbon"),
            row("carbon", 0.135, plan="Google AI Ultra 20x"),
        ))
        self.assertAlmostEqual(plans["argon"].base_multiple, 20.0)
        self.assertEqual((plans["argon"].name, plans["argon"].status), ("Google AI Ultra 20x", pr.ESTIMATED))
        self.assertIn("Carbon", plans["argon"].note)

    def test_its_own_plan_option_is_preferred_and_the_pool_rate_counts(self):
        options = [{"plan": "Ultra", "usdPerMtok": 0.27, "feeUsd": 250}]
        p = one(row("argon", 1, plan="Ultra (assumed same as Carbon)", sameAs="carbon", plans=options, poolRate=2))
        self.assertAlmostEqual(p.base_multiple, 5.0)
        self.assertEqual(p.fee_usd, 250)

    def test_with_nothing_to_match_there_is_no_figure(self):
        self.assertIsNone(one(row("argon", 1, sameAs="carbon")))

    def test_an_unmeasured_codex_model_gets_the_median_share(self):
        plans = pr.model_plans(snapshot(
            row("sol", 0.27, plan="ChatGPT Pro 20x"), row("luna", 0.54, plan="ChatGPT Pro 20x"),
            codex("sol"), codex("luna"), codex("terra"),
        ))
        self.assertAlmostEqual(plans["terra"].base_multiple, 1 / 0.15)  # shares 0.1 and 0.2
        self.assertEqual(plans["terra"].status, pr.ESTIMATED)
        self.assertEqual(plans["sol"].status, pr.MEASURED)


class Promos(unittest.TestCase):
    RESET = {"labId": "anthropic", "plan": "Claude",
             "promos": [{"from": "2026-12-21T19:00:00Z", "until": "2027-01-04T00:00:00Z", "multiple": 2}]}

    def test_counts_only_while_it_runs(self):
        p = one(row("opus", 0.27), resets=[self.RESET])
        self.assertAlmostEqual(p.multiple(NOW), 20.0)
        self.assertAlmostEqual(p.multiple(AFTER), 10.0)
        self.assertAlmostEqual(p.multiple(datetime(2026, 12, 1, tzinfo=timezone.utc)), 10.0)

    def test_only_on_the_lab_s_own_plans(self):
        self.assertAlmostEqual(one(row("opus", 0.27, plan="Devin Pro"), resets=[self.RESET]).multiple(NOW), 10.0)
        self.assertAlmostEqual(one(row("kimi", 0.27, plan="Claude Max 5x"), resets=[self.RESET]).multiple(NOW), 10.0)


class Snapshot(unittest.TestCase):
    def test_gzipped_plain_or_wrapped(self):
        snap = snapshot(row("opus", 0.27))
        raw = json.dumps(snap).encode()
        for form in (raw, gzip.compress(raw), json.dumps({"snapshot": snap}).encode()):
            self.assertEqual(pr.parse_snapshot(form), snap)

    def test_anything_else_is_a_parse_error(self):
        good = gzip.compress(json.dumps(snapshot(row("opus", 0.27))).encode())
        for bad in (b"", b"<html>", b"[]", b"{}", good[:40], json.dumps(snapshot(codex("sol"))).encode()):
            with self.assertRaises(common.ParseError):
                pr.parse_snapshot(bad)

    def test_matched_by_artificial_analysis_id_at_any_effort(self):
        plans = pr.plans_by_variant(snapshot(row("opus", 0.27), aa_row("opus", "id-1"), aa_row("kimi", "id-2")))
        self.assertEqual(set(plans), {"id-1"})


class Refresh(unittest.TestCase):
    RAW = json.dumps(snapshot(row("opus", 0.27), aa_row("opus", "id-max"), resets=[Promos.RESET])).encode()
    WANTED = {"claude-opus": {"id-medium", "id-max"}, "unpriced": {"id-x"}}

    def test_fresh_figures_by_release_and_round_trip(self):
        plans, problems = pr.refresh(None, self.WANTED, lambda url: self.RAW)
        self.assertEqual((problems, plans.date, set(plans.by_release)), ([], "2026-12-24", {"claude-opus"}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plans.json"
            self.assertIsNone(pr.load(path))
            self.assertTrue(pr.save(plans, path))
            self.assertFalse(pr.save(plans, path))
            self.assertAlmostEqual(pr.load(path).by_release["claude-opus"].multiple(NOW), 20.0)
            path.write_text(json.dumps({"date": "x", "plans": {"a": {"other": 1}}}))
            self.assertIsNone(pr.load(path))

    def test_an_outage_uses_the_cache_and_says_so(self):
        cached, _ = pr.refresh(None, self.WANTED, lambda url: self.RAW)

        def down(url):
            raise OSError("down")

        for broken in (down, lambda url: b"<html>"):
            plans, problems = pr.refresh(cached, self.WANTED, broken)
            self.assertIs(plans, cached)
            self.assertIn("2026-12-24", problems[0])
            with self.assertRaises(common.ParseError):
                pr.refresh(None, self.WANTED, broken)


@unittest.skipUnless(os.environ.get("AA_LIVE"), "set AA_LIVE=1 to hit the real site")
class Live(unittest.TestCase):
    def test_same_multiples_as_priors_own_cost_view(self):
        import urllib.request

        def query(basis):
            out, listed = {}, sorted(names)
            for i in range(0, len(listed), 25):  # it answers with at most 200 rows
                body = {"metrics": ["cost"], "models": listed[i : i + 25], "efforts": "all", "index": {"costBasis": basis}}
                req = urllib.request.Request("https://mypriors.com/api/tools/query_data", json.dumps(body).encode(),
                                             {"content-type": "application/json", "User-Agent": common.USER_AGENT})
                with urllib.request.urlopen(req, timeout=60) as resp:
                    rows = json.load(resp)["rows"]
                out |= {(r["model"], r["effort"]): r["Cost per task"] for r in rows if r["Cost per task"]}
            return out

        snap = pr.parse_snapshot(common.fetch_bytes(pr.SNAPSHOT_URL))
        plans = pr.model_plans(snap)
        free = {o["variantId"].split("@")[0] for o in snap["observations"]
                if o.get("benchmarkId") == pr.PRICE_ROWS and (o.get("details") or {}).get("free")}
        names = {m["name"]: m["id"] for m in snap["models"] if m["id"] in plans and m["id"] not in free}
        api, sub = query("api"), query("subscription")
        now, checked, wrong = datetime.now(timezone.utc), set(), []
        for key in api.keys() & sub.keys():
            if key[0] not in names or key[0] in checked:
                continue
            checked.add(key[0])
            theirs, ours = api[key] / sub[key], plans[names[key[0]]].multiple(now)
            if abs(theirs / ours - 1) > 0.02:
                wrong.append((key[0], round(theirs, 1), round(ours, 1)))
        self.assertEqual(wrong, [])
        self.assertGreater(len(checked), 10)


if __name__ == "__main__":
    unittest.main()
