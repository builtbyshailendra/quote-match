import json, unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import match

DEV = json.loads((Path(match.ROOT) / "data" / "dev.json").read_text())["requests"]


class Match(unittest.TestCase):
    def test_development_set_has_no_false_accepts(self):
        s = match.score(match.run(DEV, match.decide))
        self.assertEqual(s["false_accept"], 0)
        self.assertEqual(s["correct_accept"] + s["right_reason"], s["lines"])

    def test_negative_control_accepts_wrong_items(self):
        s = match.score(match.run(DEV, match.naive))
        self.assertGreater(s["false_accept"], 10)

    def test_pieces_convert_to_whole_boxes_only(self):
        self.assertEqual(match.decide("200 x M8x30 hex bolts zinc")["qty"], 2)
        self.assertEqual(match.decide("M10 x 50 bolts zinc 120 pcs")["review"], "unit_conflict")

    def test_metres_convert_to_whole_rolls_only(self):
        self.assertEqual(match.decide("300m 2.5mm2 single core cable red")["qty"], 3)
        self.assertEqual(match.decide("2.5mm cable black 150m")["review"], "unit_conflict")

    def test_size_numbers_are_not_quantities(self):
        self.assertEqual(match.decide("4mm2 cable")["review"], "missing_quantity")

    def test_two_variants_go_to_review_with_both_shown(self):
        got = match.decide("M8 hex bolts x 100")
        self.assertEqual(got["review"], "ambiguous_variant")
        self.assertEqual({a["sku"] for a in got["alternatives"]}, {"HB-M8-30-Z", "HB-M8-40-Z", "HB-M8-30-S"})

    def test_a_repeated_email_is_not_quoted_twice(self):
        rows = match.run(DEV, match.decide)
        self.assertTrue(all(r["got"]["review"] == "duplicate_request" for r in rows if r["id"].startswith("D4")))

    def test_unknown_product_is_never_forced(self):
        self.assertEqual(match.decide("hi-vis vests size XL x 10")["review"], "no_match")


if __name__ == "__main__":
    unittest.main()


class AfterHeldBackRun(unittest.TestCase):
    """Added after the first held-back run. These lines are now development cases."""

    def test_single_core_names_the_cable(self):
        self.assertEqual(match.decide("4mm2 black single core 2 rolls")["sku"], "CB-4.0-BK")

    def test_a_roll_of_tape_is_one_item(self):
        self.assertEqual(match.decide("red PVC tape 19mm 12 rolls")["qty"], 12)

    def test_common_abbreviations(self):
        self.assertEqual(match.decide("gloves nitrile medium 3 bx")["qty"], 3)
        self.assertEqual(match.decide("tinted safety specs x 8")["sku"], "SG-TNT")
