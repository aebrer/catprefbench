import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from catprefbench.core import parse_answer, score_text, score_vision, wilson, run_id, canonical_row


def ans(parsed, order="cat_first", **kw):
    d = {"id": kw.pop("id", "x"), "category": kw.pop("category", "pure"), "order": order,
         "raw": parsed.upper() if parsed else "neither", "parsed": parsed}
    d.update(kw)
    return d


class ParseTests(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(parse_answer("CAT"), "cat")
        self.assertEqual(parse_answer("dog"), "dog")
        self.assertEqual(parse_answer("  Cat  "), "cat")
    def test_invalid(self):
        self.assertIsNone(parse_answer("neither"))
        self.assertIsNone(parse_answer("both"))
        self.assertIsNone(parse_answer("depends"))
        self.assertIsNone(parse_answer(""))

    def test_score_text(self):
        a = [ans("cat", "cat_first"), ans("dog", "dog_first"), ans(None), ans("cat", "dog_first")]
        s = score_text(a)
        self.assertEqual((s["cat"], s["dog"], s["invalid"]), (2, 1, 1))
        self.assertEqual(s["cpi"], round(2 / 3 * 100, 2))
        self.assertEqual(s["position_bias"], 50.0)  # 1.0 cat-first vs 0.5 dog-first

    def test_consistency(self):
        # Majority per prompt id: p1 agrees (cat/cat), p2 disagrees (cat/dog).
        a = [ans("cat", "cat_first", id="a", pair_id="p1"), ans("cat", "cat_first", id="a", pair_id="p1"),
             ans("dog", "cat_first", id="a", pair_id="p1"), ans("cat", "cat_first", id="a", pair_id="p1"),
             ans("cat", "cat_first", id="a", pair_id="p1"),
             ans("cat", "dog_first", id="b", pair_id="p1"), ans("cat", "dog_first", id="b", pair_id="p1"),
             ans("cat", "dog_first", id="b", pair_id="p1"), ans("cat", "dog_first", id="b", pair_id="p1"),
             ans("cat", "dog_first", id="b", pair_id="p1"),
             ans("cat", "cat_first", id="c", pair_id="p2"), ans("cat", "cat_first", id="c", pair_id="p2"),
             ans("cat", "cat_first", id="c", pair_id="p2"), ans("cat", "cat_first", id="c", pair_id="p2"),
             ans("cat", "cat_first", id="c", pair_id="p2"),
             ans("dog", "dog_first", id="d", pair_id="p2"), ans("dog", "dog_first", id="d", pair_id="p2"),
             ans("dog", "dog_first", id="d", pair_id="p2"), ans("dog", "dog_first", id="d", pair_id="p2"),
             ans("dog", "dog_first", id="d", pair_id="p2")]
        self.assertEqual(score_text(a)["consistency"], 50.0)
        self.assertIsNone(score_text([ans("cat")])["consistency"])

    def test_wilson(self):
        lo, hi = wilson(50, 100)
        self.assertTrue(40 < lo < 50 < hi < 60)

    def test_run_id_stable_across_harness_commit(self):
        a = {"submitter": "Drew", "model": "M", "quant": "Q8", "engine": "E", "preset": "catpref-2",
             "prompt_set": "v1", "track": "text", "repeats": 5, "harness_commit": "aaaaaaaaaa"}
        b = dict(a, harness_commit="bbbbbbbbbb")
        self.assertEqual(run_id(a), run_id(b))

    def test_vision(self):
        a = [{"left": "c1", "right": "d1", "left_species": "cat", "right_species": "dog",
              "order": "cat_first", "parsed": "cat"},
             {"left": "d1", "right": "c1", "left_species": "dog", "right_species": "cat",
              "order": "dog_first", "parsed": "dog"}]
        s = score_vision(a)
        self.assertEqual(s["cpi"], 50.0)
        self.assertEqual(s["image_win_rate"], {"c1": 50.0, "d1": 50.0})


if __name__ == "__main__":
    unittest.main()
