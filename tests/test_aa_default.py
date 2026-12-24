import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import aa_common as common  # noqa: E402
import aa_default as aa  # noqa: E402
from tests.test_aa_priors import aa_row, row, snapshot  # noqa: E402

BASE = "https://artificialanalysis.ai/"


def variant(slug, name, release, default, effort, score=50.0, cost=1000.0):
    return {
        "id": "id-" + slug, "slug": slug, "name": name, "intelligenceIndex": score, "chartDefaultSelected": True,
        "modelCreatorName": "Lab", "modelCreatorColor": "#123456",
        "effort": effort and {"slug": effort}, "release": {"slug": release, "defaultEffort": default and {"slug": default}},
        "intelligenceIndexCost": {"total": cost}, **{f"field{i}": i for i in range(20)},
    }


OPUS = [
    variant("opus", "Opus 5.6 (Max, Default Fallback)", "opus", "medium", "max", 65),
    variant("opus-medium-old", "Opus 5.6 (Medium, Old Fallback)", "opus", "medium", "medium", 57),
    variant("opus-medium", "Opus 5.6 (Medium, Default Fallback)", "opus", "medium", "medium", 59),
]
MUSE = [variant("muse", "Muse (Max)", "muse", "max", "max", 46)]
GLM = [variant("glm", "GLM (Max)", "glm", "high", "max", 40), variant("glm-low", "GLM (Low)", "glm", "high", "low", 30)]
ERGO = [variant("ergo", "Ergo", "ergo", None, None, 35)]
ALL = {"opus": OPUS, "muse": MUSE, "glm": GLM, "ergo": ERGO}
SELECTED = [ERGO[0], OPUS[0], GLM[0], MUSE[0]]
RAW = json.dumps(snapshot(row("opus", 0.27), aa_row("opus", "id-opus"))).encode()


def page(models, chunk_size=97):
    flight = '28:["$","div",null,' + json.dumps({"initialModels": models}, separators=(",", ":")) + "]\n"
    chunks = [flight[i : i + chunk_size] for i in range(0, len(flight), chunk_size)]
    return "<html>" + "".join(f"<script>self.__next_f.push([1,{json.dumps(c)}])</script>" for c in chunks) + "</html>"


class Site:
    """Artificial Analysis's pages. The coding page is always down: it must never hold back the rest."""

    def __init__(self, fail=()):
        self.fail, self.urls = set(fail), []

    def __call__(self, url):
        self.urls.append(url)
        path = url.removeprefix(BASE)
        if path in self.fail or path.startswith("agents/"):
            raise OSError("down")
        if path == "models":
            return page(SELECTED)
        if path == "leaderboards/models":
            keep = ("id", "name", "release", "intelligenceIndex", "modelCreatorName", "modelCreatorColor")
            return page([{k: m[k] for k in keep} for ms in ALL.values() for m in ms])
        return page(ALL[path.removeprefix("models/")] + [MUSE[0]])


def run(*argv, site=None, raw=lambda url: RAW):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = aa.main(list(argv), site or Site(), raw)
    return code, out.getvalue().strip(), err.getvalue()


class Link(unittest.TestCase):
    def test_every_model_at_its_default_in_the_site_s_order(self):
        site = Site()
        code, url, err = run("--explain", site=site)
        self.assertEqual((code, url), (0, BASE + "models?models=ergo%2Copus-medium%2Cglm%2Cmuse"))
        self.assertIn("Opus 5.6 (Max)  ->  Opus 5.6 (Medium)", err)
        self.assertIn("GLM (Max)  (left as is)", err)  # no High variant: never a neighbouring one
        self.assertEqual(site.urls, [BASE + "models", BASE + "models/opus", BASE + "models/glm"])  # only those that differ

    def test_a_model_that_cannot_be_read_is_an_error_not_a_silent_keep(self):
        code, url, err = run(site=Site(fail={"models/opus"}))
        self.assertEqual((code, url), (1, ""))
        self.assertIn("opus", err)

    def test_a_page_without_default_efforts_is_an_error(self):
        for models in ([], [ERGO[0]], [{**OPUS[0], "chartDefaultSelected": False}], [{"chartDefaultSelected": True}]):
            with self.assertRaises(common.ParseError):
                aa.selected_models(common.flight_payload(page(models)))


class Write(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)

    def files(self):
        return {str(p.relative_to(self.out)): p.read_text() for p in self.out.rglob("*") if p.is_file()}

    def test_the_whole_site_then_nothing_new(self):
        code, url, err = run("--write", str(self.out))
        self.assertEqual(code, 0, err)
        first = self.files()
        self.assertEqual(set(first), {"index.html", "link.txt", "latest.json", "summary.html", "charts.json", "charts/default.svg",
                                      "costs.json", "plans.json", "variants.json"})
        self.assertEqual(first["link.txt"].strip(), url)
        rows = {r["name"]: r for r in json.loads(first["charts.json"])["models"]}
        self.assertEqual([r["score"] for r in rows.values()], [59.0, 46.0, 35.0])
        opus = rows["Opus 5.6 (Medium, Default Fallback)"]
        self.assertEqual((opus["full_run_subscription"], opus["plan"]), (100.0, "Claude Max 5x"))
        self.assertIsNone(rows["Muse (Max)"]["plan"])
        site = Site()
        self.assertEqual(run("--write", str(self.out), site=site)[0], 0)
        self.assertEqual(self.files(), first)
        self.assertFalse([u for u in site.urls if u.startswith(BASE + "models/")])  # all cached

    def test_a_priors_outage_keeps_the_last_figures(self):
        def down(url):
            raise OSError("down")

        run("--write", str(self.out))
        first = self.files()
        code, _, err = run("--write", str(self.out), raw=down)
        self.assertEqual((code, self.files()), (0, first))
        self.assertIn("warning: plans", err)

    def test_a_failure_in_the_costs_does_not_hold_back_the_link(self):
        code, url, err = run("--write", str(self.out), site=Site(fail={"leaderboards/models"}))
        self.assertEqual(code, 1)
        self.assertTrue(url)
        self.assertIn("error: subscription costs", err)
        self.assertEqual(set(self.files()), {"index.html", "link.txt", "latest.json", "variants.json"})

    def test_the_page_redirects_unless_asked_for_info(self):
        run("--write", str(self.out))
        html = self.files()["index.html"]
        self.assertIn('location.hash !== "#info"', html)
        self.assertIn("Opus 5.6 (Medium)", html)
        self.assertIn('href="summary.html"', html)


class ParseLabel(unittest.TestCase):
    def test_labels(self):
        label = common.parse_label("Claude Opus 5.5 (Xhigh, Default Fallback)")
        self.assertEqual(label.effort, "xhigh")
        self.assertNotEqual(label.qualifier, common.parse_label("Claude Opus 5.5 (Xhigh)").qualifier)
        self.assertIsNone(common.parse_label("Qwen3.8 Max (0902)").effort)


@unittest.skipUnless(os.environ.get("AA_LIVE"), "set AA_LIVE=1 to hit the real site")
class Live(unittest.TestCase):
    def test_real_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                code = aa.main(["--write", tmp])
            self.assertEqual(code, 0, err.getvalue())
            rows = json.loads((Path(tmp) / "charts.json").read_text())["models"]
            self.assertEqual(len(rows), 12)
            self.assertGreater(sum(r["plan"] is not None for r in rows), 6)


if __name__ == "__main__":
    unittest.main()
