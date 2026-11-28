import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import aa_common as common  # noqa: E402
import aa_variants  # noqa: E402
import aa_xhigh as aa  # noqa: E402

TODAY = date(2026, 11, 28)


def variant(slug, name, release):
    return {"slug": slug, "name": name, "releaseSlug": release}


def default(slug, name, release=None):
    return {"id": "id-" + slug, "slug": slug, "name": name, "chartDefaultSelected": True, "release": {"slug": release or slug}}


def flight_page(models, chunk_size=97):
    """A page shaped like the real ones: RSC text split into push([1,"..."]) chunks."""
    flight = '28:["$","div",null,{"initialModels":' + json.dumps(models) + "}]\n"
    chunks = [flight[i : i + chunk_size] for i in range(0, len(flight), chunk_size)]
    pushes = "".join(f"<script>self.__next_f.push([1,{json.dumps(c)}])</script>" for c in chunks)
    return "<html><script>self.__next_f.push([0])</script>" + pushes + "</html>"


def make_page(defaults, chunk_size=97):
    """The /models page: only the default selection, as the site has served it since November 2026."""
    return flight_page(defaults, chunk_size)


def release_page(variants, release, extra=()):
    """A model's own page: all of its variants, plus a few other models charted beside it."""
    records = [
        {"id": "id-" + v["slug"], "slug": v["slug"], "name": v["name"], "chartDefaultSelected": False,
         "release": {"slug": v["releaseSlug"]}}
        for v in variants
        if v["releaseSlug"] == release
    ]
    return flight_page(records + list(extra))


class FakeSite:
    """Serves model pages for VARIANTS and records every request."""

    def __init__(self, variants=None, fail=()):
        self.variants = VARIANTS if variants is None else variants
        self.fail, self.urls = set(fail), []

    def __call__(self, url):
        self.urls.append(url)
        release = url.removeprefix("https://artificialanalysis.ai/models/")
        if release in self.fail:
            raise OSError("site is down")
        return release_page(self.variants, release)

    def releases(self):
        return [u.rsplit("/", 1)[1] for u in self.urls]


VARIANTS = [
    variant("opus", "Claude Opus 5.5 (Max, Default Fallback)", "opus"),
    variant("opus-xhigh", "Claude Opus 5.5 (Xhigh, Default Fallback)", "opus"),
    variant("opus-high", "Claude Opus 5.5 (High, Default Fallback)", "opus"),
    variant("opus-medium", "Claude Opus 5.5 (Medium, Default Fallback)", "opus"),
    variant("fable", "Claude Fable 5 (Max, Opus 4.8 Fallback)", "fable"),
    variant("fable-xhigh", "Claude Fable 5 (Xhigh)", "fable"),  # different qualifier: not a match
    variant("glm", "GLM-5.3 (Max)", "glm"),
    variant("glm-low", "GLM-5.3 (Low)", "glm"),
    variant("grok", "Grok 4.7 (Xhigh)", "grok"),
    variant("grok-high", "Grok 4.7 (High)", "grok"),
    variant("gem", "Gemini 4 Argon (High)", "gem"),
    variant("plain", "MiMo-V2.6-Pro", "plain"),
    variant("qwen", "Qwen3.8 Max (0902)", "qwen-0902"),
]
DEFAULTS = [
    default("plain", "MiMo-V2.6-Pro"),
    default("opus", "Claude Opus 5.5 (Max, Default Fallback)"),
    default("fable", "Claude Fable 5 (Max, Opus 4.8 Fallback)"),
    default("glm", "GLM-5.3 (Max)"),
    default("grok", "Grok 4.7 (Xhigh)"),
    default("gem", "Gemini 4 Argon (High)"),
    default("qwen", "Qwen3.8 Max (0902)", "qwen-0902"),
]


class ParseLabel(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(common.parse_label("Claude Opus 5.5 (Max, Default Fallback)"), common.Label("max", ("default fallback",)))
        self.assertEqual(common.parse_label("GPT-6 Sol (Daybreak Blue, max)"), common.Label("max", ("daybreak blue",)))
        self.assertEqual(common.parse_label("Grok 4.7 (Xhigh)"), common.Label("xhigh"))
        self.assertEqual(common.parse_label("Qwen3.8 Max (0902)"), common.Label(None))
        self.assertEqual(common.parse_label("MiMo-V2.6-Pro"), common.Label(None))


class Decode(unittest.TestCase):
    def test_chunks_split_mid_value_are_rejoined(self):
        payload = common.flight_payload(make_page(DEFAULTS, chunk_size=11))
        self.assertEqual(aa.default_models(payload), DEFAULTS)

    def test_missing_data_is_a_parse_error(self):
        with self.assertRaises(common.ParseError):
            aa.build("<html>nothing here</html>", fetcher=FakeSite())
        with self.assertRaises(common.ParseError):
            aa.build(make_page([]), fetcher=FakeSite())


class Needed(unittest.TestCase):
    def test_only_models_above_the_lowest_level_are_looked_up(self):
        self.assertEqual(aa.needed_releases(DEFAULTS, ["xhigh"]), {"opus": {"id-opus"}, "fable": {"id-fable"}, "glm": {"id-glm"}})
        self.assertEqual(set(aa.needed_releases(DEFAULTS, ["xhigh", "high"])), {"opus", "fable", "glm", "grok"})
        self.assertEqual(set(aa.needed_releases(DEFAULTS, ["medium"])), {"opus", "fable", "glm", "grok", "gem"})

    def test_one_request_per_model_and_none_with_a_fresh_cache(self):
        site = FakeSite()
        cache, variants, problems = aa.resolve_variants(DEFAULTS, ["medium"], {}, TODAY, site)
        self.assertEqual(problems, [])
        self.assertEqual(sorted(site.releases()), ["fable", "gem", "glm", "grok", "opus"])
        self.assertIn(variant("opus-medium", "Claude Opus 5.5 (Medium, Default Fallback)", "opus"),
                      [{k: v[k] for k in ("slug", "name", "releaseSlug")} for v in variants])
        aa.resolve_variants(DEFAULTS, ["medium"], cache, TODAY, site)
        self.assertEqual(len(site.urls), 5)  # all cached now

    def test_a_model_that_cannot_be_read_is_an_error_not_a_silent_keep(self):
        with self.assertRaises(common.ParseError) as cm:
            aa.build(make_page(DEFAULTS), fetcher=FakeSite(fail={"opus"}))
        self.assertIn("opus", str(cm.exception))

    def test_a_failed_refresh_falls_back_to_the_cache(self):
        cache, _, _ = aa.resolve_variants(DEFAULTS, ["xhigh"], {}, date(2026, 11, 1), FakeSite())
        _, variants, problems = aa.resolve_variants(DEFAULTS, ["xhigh"], cache, TODAY, FakeSite(fail={"opus"}))
        self.assertEqual(len(problems), 1)
        self.assertIn("opus-xhigh", {v["slug"] for v in variants})


class Swap(unittest.TestCase):
    def build(self, level="xhigh", **kw):
        return aa.build(make_page(DEFAULTS), level, fetcher=FakeSite(), **kw)

    def test_xhigh_swaps_only_max(self):
        r = self.build("xhigh")
        self.assertEqual(r.slugs, ["plain", "opus-xhigh", "fable", "glm", "grok", "gem", "qwen"])
        self.assertEqual([s.slug for s in r.swapped], ["opus"])
        self.assertEqual({k.slug for k in r.unmatched}, {"fable", "glm"})

    def test_high_also_lowers_xhigh_models(self):
        r = self.build("high")
        self.assertEqual(r.slugs, ["plain", "opus-high", "fable", "glm", "grok-high", "gem", "qwen"])
        self.assertEqual([s.slug for s in r.swapped], ["opus", "grok"])

    def test_medium_keeps_models_with_no_medium_variant(self):
        r = self.build("medium")
        self.assertEqual(r.slugs, ["plain", "opus-medium", "fable", "glm", "grok", "gem", "qwen"])
        self.assertEqual({k.slug for k in r.unmatched}, {"fable", "glm", "grok", "gem"})

    def test_never_raises_a_model_above_its_level(self):
        # Gemini is High; asking for xhigh must not touch it, and low must lower it only if a low variant exists.
        self.assertIn("gem", self.build("xhigh").slugs)
        self.assertEqual(self.build("low").slugs.count("gem"), 1)
        self.assertIn("glm-low", self.build("low").slugs)

    def test_qualifier_must_match(self):
        r = self.build("xhigh")
        self.assertIn("fable", r.slugs)  # the Xhigh sibling has no fallback tag, so it is not the same thing
        self.assertNotIn("fable-xhigh", r.slugs)

    def test_drop_removes_models_with_no_variant(self):
        r = self.build("xhigh", unmatched="drop")
        self.assertNotIn("glm", r.slugs)
        self.assertNotIn("fable", r.slugs)
        self.assertIn("opus-xhigh", r.slugs)

    def test_already_present_variant_is_not_duplicated(self):
        defaults = DEFAULTS + [default("opus-xhigh", "Claude Opus 5.5 (Xhigh, Default Fallback)", "opus")]
        r = aa.build(make_page(defaults), fetcher=FakeSite())
        self.assertEqual(r.slugs.count("opus-xhigh"), 1)

    def test_bad_arguments(self):
        with self.assertRaises(ValueError):
            self.build("max")
        with self.assertRaises(ValueError):
            self.build("xhigh", unmatched="nope")

    def test_url_is_comma_encoded_and_ordered(self):
        self.assertEqual(
            self.build("xhigh").url,
            "https://artificialanalysis.ai/models?models=plain%2Copus-xhigh%2Cfable%2Cglm%2Cgrok%2Cgem%2Cqwen",
        )

    def test_above(self):
        self.assertEqual(aa.above("xhigh"), ["max"])
        self.assertEqual(aa.above("medium"), ["high", "xhigh", "max"])


class Output(unittest.TestCase):
    def results(self):
        page = make_page(DEFAULTS)
        return {lv: aa.build(page, lv, fetcher=FakeSite()) for lv in common.LEVELS}

    def test_levels_land_in_their_own_folders(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            for r in self.results().values():
                self.assertTrue(aa.write_level(r, out))
            self.assertTrue((out / "index.html").exists())  # xhigh at the root
            self.assertTrue((out / "high" / "link.txt").exists())
            self.assertTrue((out / "medium" / "latest.json").exists())
            self.assertIn("opus-high", (out / "high" / "link.txt").read_text())

    def test_write_is_idempotent_and_keeps_changed_at(self):
        r = self.results()["xhigh"]
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.assertTrue(aa.write_level(r, out, now=datetime(2030, 1, 1, tzinfo=timezone.utc)))
            self.assertFalse(aa.write_level(r, out, now=datetime(2031, 1, 1, tzinfo=timezone.utc)))
            self.assertEqual(json.loads((out / "latest.json").read_text())["changed_at"], "2030-01-01 00:00 UTC")

    def test_changed_link_rewrites_with_new_timestamp(self):
        page = make_page(DEFAULTS)
        site = FakeSite()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            aa.write_level(aa.build(page, "xhigh", fetcher=site), out, now=datetime(2030, 1, 1, tzinfo=timezone.utc))
            changed = aa.write_level(
                aa.build(page, "xhigh", unmatched="drop", fetcher=site), out, now=datetime(2031, 1, 1, tzinfo=timezone.utc)
            )
            self.assertTrue(changed)
            self.assertEqual(json.loads((out / "latest.json").read_text())["changed_at"], "2031-01-01 00:00 UTC")

    def test_page_text_and_navigation(self):
        res = self.results()
        root = aa.render_page(res["xhigh"], "T")
        high = aa.render_page(res["high"], "T", prefix="../")
        self.assertIn("every max variant swapped for xhigh", root)
        self.assertIn("every xhigh or max variant swapped for high", high)
        self.assertIn("location.replace", root)
        self.assertIn("color-scheme: light;", root)  # always a white page
        self.assertNotIn("dark", root)
        self.assertIn('href="high/#info"', root)  # root links down to the other levels, keeping the info view
        self.assertIn('href="../#info"', high)  # a level folder links back up to xhigh
        self.assertIn('href="../medium/#info"', high)
        self.assertIn('href="../summary.html"', high)
        self.assertIn("Claude Opus 5.5 (High)", high)
        self.assertNotIn("Fallback", high)


class Cli(unittest.TestCase):
    def test_prints_the_requested_level(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "page.html"
            f.write_text(make_page(DEFAULTS))
            for level, slug in (("xhigh", "opus-xhigh"), ("high", "opus-high"), ("medium", "opus-medium")):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf), mock.patch.object(aa, "fetch", FakeSite()):
                    self.assertEqual(aa.main(["--input", str(f), "--level", level]), 0)
                self.assertIn(slug, buf.getvalue())

    def test_bad_input_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "page.html"
            f.write_text("<html></html>")
            with contextlib.redirect_stderr(io.StringIO()), mock.patch.object(aa, "fetch", FakeSite()):
                self.assertEqual(aa.main(["--input", str(f)]), 1)


@unittest.skipUnless(os.environ.get("AA_LIVE"), "set AA_LIVE=1 to hit the real site")
class Live(unittest.TestCase):
    def test_real_page(self):
        for level in common.LEVELS:
            r = aa.build(common.fetch(), level)
            self.assertGreater(len(r.slugs), 5)
            self.assertGreater(len(r.swapped), 0)


if __name__ == "__main__":
    unittest.main()
