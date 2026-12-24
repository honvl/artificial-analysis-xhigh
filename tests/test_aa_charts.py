import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import aa_charts as ch  # noqa: E402
import aa_common as common  # noqa: E402
from aa_priors import ESTIMATED, MEASURED, Plan, Plans  # noqa: E402

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
AFTER = datetime(2027, 1, 5, tzinfo=timezone.utc)
SVG = "{http://www.w3.org/2000/svg}"


def model(id, name, score, release, lab="Anthropic", color="#cc785c"):
    return {"id": id, "name": name, "release": {"slug": release}, "intelligenceIndex": score, "modelCreatorName": lab, "modelCreatorColor": color}


def make_page(models, chunk_size=89):
    flight = '30:["$","x",null,{"initialModels":' + json.dumps(models) + "}]\n"
    chunks = [flight[i : i + chunk_size] for i in range(0, len(flight), chunk_size)]
    return "<html>" + "".join(f"<script>self.__next_f.push([1,{json.dumps(c)}])</script>" for c in chunks) + "</html>"


MODELS = [
    model("o1", "Claude Opus 5.6 (Max, Default Fallback)", 65.2, "opus"),
    model("o2", "Claude Opus 5.6 (Medium, Default Fallback)", 58.9, "opus"),
    model("n1", "Gemini 4 Neon (Xhigh)", 59.4, "neon", "Google", "#34A853"),
    model("n2", "Gemini 4 Neon (High)", 56.8, "neon", "Google", "#34A853"),
    model("k1", "Kimi K3.1 Pro", 43.2, "kimi", "Kimi", None),
    model("g1", "GLM-5.4 (Max)", 60.0, "glm", "Z AI", "red;x"),  # its default is not on the leaderboard
    model("w1", "Weak (Max)", 20.0, "weak", "Other"),
    model("bad", "Broken", None, "broken"),
    model("worse", "Boolean", True, "worse"),
]


def entry(default, *variants):
    return {"default_effort": default, "variants": [{"id": i, "slug": s, "name": s, "effort": e} for i, s, e in variants]}


INFO = {
    "opus": entry("medium", ("o1", "opus", "max"), ("o2", "opus-medium", "medium")),
    "neon": entry("high", ("n1", "neon", "xhigh"), ("n2", "neon-high", "high")),
    "kimi": entry(None, ("k1", "kimi", None)),
    "glm": entry("high", ("g1", "glm", "max"), ("g2", "glm-high", "high")),
    "weak": entry("max", ("w1", "weak", "max")),
}


def top(n=12, asked=None):
    def lookup(release, ids):
        if asked is not None:
            asked.append(release)
        return INFO[release]

    return ch.top_models(MODELS, lookup, n)


PLANS = Plans("2026-12-24", {
    "opus": Plan("Claude Max 5x", 100.0, 50.0, ESTIMATED, "Opus 5.5's figures.", "https://example.com/a?b=1&c=2",
                 2.0, "2026-12-21T19:00:00Z", "2027-01-04T00:00:00Z"),
    "neon": Plan("Google AI Ultra 20x", 199.99, 50.0, MEASURED, "", "javascript:alert(1)"),
})
RUNS = {"opus-medium": 1000.0, "neon-high": 3600.0, "kimi": 500.0}


class TopModels(unittest.TestCase):
    def test_each_model_once_at_its_default_effort(self):
        entries, problems = top()
        self.assertEqual([(e.slug, e.score, e.effort) for e in entries],
                         [("opus-medium", 58.9, "medium"), ("neon-high", 56.8, "high"), ("kimi", 43.2, None), ("weak", 20.0, "max")])
        self.assertEqual(entries[0].label, "Claude Opus 5.6")
        self.assertEqual([e.color for e in entries[:3]], ["#cc785c", "#34a853", ch.NEUTRAL])

    def test_a_model_not_scored_at_its_default_is_left_out_and_reported(self):
        self.assertEqual(len(top()[1]), 1)
        self.assertIn("glm", top()[1][0])

    def test_models_that_cannot_make_the_list_are_not_looked_up(self):
        asked = []
        entries, _ = top(2, asked)
        self.assertEqual([e.release for e in entries], ["opus", "neon"])
        self.assertEqual(asked, ["opus", "glm", "neon"])

    def test_a_default_below_a_rival_s_does_not_hide_the_rival(self):
        # Neon's best is above, but a model looked up later still outranks it at its default.
        models = [model("a1", "A (Max)", 60, "a"), model("a2", "A (Low)", 30, "a"), model("b1", "B (Max)", 50, "b")]
        info = {"a": entry("low", ("a1", "a", "max"), ("a2", "a-low", "low")), "b": entry("max", ("b1", "b", "max"))}
        self.assertEqual([e.slug for e in ch.top_models(models, lambda r, ids: info[r], 1)[0]], ["b"])

    def test_no_model_at_all_is_an_error(self):
        with self.assertRaises(common.ParseError):
            ch.top_models([MODELS[5]], lambda r, ids: INFO[r])

    def test_leaderboard_page(self):
        self.assertEqual(len(ch.leaderboard_models(make_page(MODELS, 7))), len(MODELS))
        for page in ("<html></html>", make_page([])):
            with self.assertRaises(common.ParseError):
                ch.leaderboard_models(page)

    def test_clean_color(self):
        self.assertEqual(ch.clean_color(" #0AF "), "#00aaff")
        for bad in (None, 12, "", "red", "#12", "#gggggg", "#cc785c;fill:red", '"/><script>x</script>'):
            self.assertEqual(ch.clean_color(bad), ch.NEUTRAL, bad)


class Costs(unittest.TestCase):
    def cost(self, i, now=NOW, plans=PLANS):
        return ch.subscription_cost(top()[0][i], RUNS, plans, now)

    def test_api_cost_over_the_multiple_with_the_promo_while_it_runs(self):
        self.assertAlmostEqual(self.cost(0).sub, 10.0)
        self.assertAlmostEqual(self.cost(0, AFTER).sub, 20.0)
        self.assertAlmostEqual(self.cost(1).sub, 72.0)

    def test_none_without_a_plan_or_a_run_cost(self):
        self.assertIsNone(self.cost(2))
        self.assertIsNone(self.cost(0, plans=None))
        self.assertIsNone(ch.subscription_cost(top()[0][0], {}, PLANS, NOW))

    def test_usd(self):
        self.assertEqual([ch.usd(v) for v in (0.5, 9.94, 33.4, 7218.6)], ["$0.50", "$9.94", "$33", "$7,219"])


class Drawing(unittest.TestCase):
    def setUp(self):
        self.entries = top()[0]
        self.costs = [ch.subscription_cost(e, RUNS, PLANS, NOW) for e in self.entries]
        self.svg = ch.render_svg(self.entries, self.costs)
        self.root = ET.fromstring(self.svg)

    def texts(self, cls):
        return [t.text for t in self.root.iter(SVG + "text") if t.get("class") == cls]

    def test_labels_name_the_default_effort(self):
        self.assertEqual(self.texts("lbl"), ["Claude Opus 5.6 (medium)", "Gemini 4 Neon (high)", "Kimi K3.1 Pro", "Weak (max)"])

    def test_every_column_has_its_cost_printed(self):
        self.assertEqual(self.texts("cost"), ["$10", "$72", "–", "–"])

    def test_estimates_are_dashed_and_in_the_key(self):
        groups = [g for g in self.root.iter(SVG + "g")]
        dashed = [any(p.get("stroke-dasharray") for p in g.iter(SVG + "path")) for g in groups]
        self.assertEqual(dashed, [True, False, False, False])
        self.assertIn(ch.DASHED_LABEL, self.texts("legend"))
        self.assertIn("estimated", groups[0].find(SVG + "title").text)
        measured = ch.render_svg(self.entries, [None, self.costs[1], None, None])
        self.assertNotIn(ch.DASHED_LABEL, measured)

    def test_without_costs_there_is_no_dollar_axis(self):
        root = ET.fromstring(ch.render_svg(self.entries))
        texts = [t.text or "" for t in root.iter(SVG + "text")]
        self.assertFalse([t for t in texts if "$" in t or t == ch.THIN_LABEL])

    def test_names_are_escaped(self):
        e = ch.Entry("x", "<b>&", "<b>&", "L<", "#000000", 50.0, "high", "x")
        ET.fromstring(ch.render_svg([e]))


class Writing(unittest.TestCase):
    def write(self, out, now=NOW, **kw):
        return ch.write_charts(top()[0], out, now, RUNS, PLANS, **kw)

    def test_files_content_and_idempotence(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.assertTrue(self.write(out))
            self.assertFalse(self.write(out, NOW.replace(hour=15)))  # nothing new: the timestamp stays
            self.assertEqual({str(p.relative_to(out)) for p in out.rglob("*") if p.is_file()},
                             {"summary.html", "charts.json", "charts/default.svg"})
            first = json.loads((out / "charts.json").read_text())["models"]
            self.assertEqual((first[0]["plan"], first[0]["plan_multiple"], first[0]["full_run_subscription"]), ("Claude Max 5x", 100.0, 10.0))
            self.assertEqual((first[2]["plan"], first[2]["full_run_api"]), (None, 500.0))
            page = (out / "summary.html").read_text()
            self.assertIn("Claude plans have 2x usage until January 3", page)
            self.assertIn("Estimated: Opus 5.5&#x27;s figures.", page)
            self.assertIn("https://example.com/a?b=1&amp;c=2", page)
            self.assertNotIn("javascript:", page)  # only web links from remote data
            self.assertIn("$500", page)  # the API cost is shown even with no plan
            self.assertTrue(self.write(out, AFTER))  # the promo ended, so the costs moved
            page = (out / "summary.html").read_text()
            self.assertNotIn("2x usage", page)
            self.assertIn("2027-01-05", page)

    def test_the_coding_table_is_optional(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write(Path(tmp))
            self.assertNotIn("coding-agents", (Path(tmp) / "summary.html").read_text())
            self.write(Path(tmp), coding_agents=[], coding_changed_at="then", coding_section='<section id="coding-agents"></section>')
            self.assertIn('href="#coding-agents"', (Path(tmp) / "summary.html").read_text())


if __name__ == "__main__":
    unittest.main()
