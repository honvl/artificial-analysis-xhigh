import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import aa_common as common  # noqa: E402
import aa_variants as av  # noqa: E402

TODAY = date(2026, 11, 28)


def record(slug, name, release, effort=None, default="medium"):
    return {
        "id": "id-" + slug,
        "slug": slug,
        "name": name,
        "effort": effort and {"slug": effort, "label": effort, "level": 1},
        "release": {"slug": release, "defaultEffort": default and {"slug": default, "label": default}},
    }


def page(models, chunk_size=53):
    flight = '7:["$","x",null,{"initialModels":' + json.dumps(models) + "}]\n"
    chunks = [flight[i : i + chunk_size] for i in range(0, len(flight), chunk_size)]
    return "<html>" + "".join(f"<script>self.__next_f.push([1,{json.dumps(c)}])</script>" for c in chunks) + "</html>"


OPUS = [
    record("opus", "Claude Opus 5.5 (Max, Default Fallback)", "opus", "max"),
    record("opus-medium", "Claude Opus 5.5 (Medium, Default Fallback)", "opus"),  # effort only in the name
]
BESIDE = record("astra", "GPT-6.2 Astra (Max)", "astra")  # charted next to it, not one of its variants


class Site:
    def __init__(self, pages, fail=()):
        self.pages, self.fail, self.urls = pages, set(fail), []

    def __call__(self, url):
        self.urls.append(url)
        release = url.rsplit("/", 1)[1]
        if release in self.fail:
            raise OSError("down")
        return page(self.pages.get(release, []))


class ReleaseInfo(unittest.TestCase):
    def test_only_the_release_s_own_variants_and_its_default(self):
        got = av.release_info(page(OPUS + [BESIDE]), "opus")
        self.assertEqual(got["default_effort"], "medium")
        self.assertEqual([(v["slug"], v["effort"]) for v in got["variants"]], [("opus", "max"), ("opus-medium", "medium")])

    def test_the_effort_field_wins_over_the_name(self):
        got = av.release_info(page([record("beam", "Beam 1.0", "beam", "max", "max")]), "beam")
        self.assertEqual(got["variants"][0]["effort"], "max")

    def test_a_page_without_them_is_a_parse_error(self):
        with self.assertRaises(common.ParseError):
            av.release_info(page([BESIDE]), "opus")
        with self.assertRaises(common.ParseError):
            av.release_info("<html></html>", "opus")


class AtDefault(unittest.TestCase):
    def pick(self, default, *efforts):
        variants = [{"id": str(i), "slug": f"m{i}", "name": "M", "effort": e} for i, e in enumerate(efforts)]
        return [v["slug"] for v in av.at_default({"default_effort": default, "variants": variants})]

    def test_the_variant_at_the_default(self):
        self.assertEqual(self.pick("medium", "max", "medium", "low"), ["m1"])
        self.assertEqual(self.pick("high", "max", "low"), [])  # never a neighbouring level

    def test_no_default_given(self):
        self.assertEqual(self.pick(None, None), ["m0"])  # a single setting is the default
        self.assertEqual(self.pick(None, "max", "low"), [])  # no telling which


class Refresh(unittest.TestCase):
    def test_fetched_once_then_cached_for_a_day(self):
        site = Site({"opus": OPUS})
        cache, problems = av.refresh({}, {"opus": {"id-opus"}}, TODAY, site)
        self.assertEqual(problems, [])
        self.assertEqual(site.urls, ["https://artificialanalysis.ai/models/opus"])
        av.refresh(cache, {"opus": {"id-opus"}}, TODAY, site)
        self.assertEqual(len(site.urls), 1)
        av.refresh(cache, {"opus": {"id-opus"}}, date(2026, 11, 29), site)
        self.assertEqual(len(site.urls), 2)  # a day old

    def test_an_id_the_cache_lacks_fetches_again(self):
        site = Site({"opus": OPUS})
        cache, _ = av.refresh({}, {"opus": set()}, TODAY, site)
        av.refresh(cache, {"opus": {"id-new"}}, TODAY, site)
        self.assertEqual(len(site.urls), 2)

    def test_a_failure_keeps_the_cached_list_and_is_reported(self):
        cache, _ = av.refresh({}, {"opus": set()}, date(2026, 11, 1), Site({"opus": OPUS}))
        new, problems = av.refresh(cache, {"opus": set(), "gone": set()}, TODAY, Site({}, fail={"opus"}))
        self.assertEqual(new["opus"], cache["opus"])
        self.assertNotIn("gone", new)
        self.assertEqual(len(problems), 2)

    def test_round_trip(self):
        cache, _ = av.refresh({}, {"opus": set()}, TODAY, Site({"opus": OPUS}))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "variants.json"
            self.assertTrue(av.save(cache, path))
            self.assertFalse(av.save(cache, path))
            self.assertEqual(av.load(path), cache)
            path.write_text(json.dumps({"releases": {
                "bad": {"fetched": "x", "default_effort": None, "variants": []},
                "from-before-defaults": {"fetched": "2026-11-28", "variants": []},
                "ok": cache["opus"],
            }}))
            self.assertEqual(set(av.load(path)), {"ok"})
        self.assertEqual(av.load(None), {})

    def test_memo_asks_once_per_url(self):
        site = Site({"opus": OPUS})
        get = av.memo(site)
        get("https://artificialanalysis.ai/models/opus")
        get("https://artificialanalysis.ai/models/opus")
        self.assertEqual(len(site.urls), 1)


if __name__ == "__main__":
    unittest.main()
