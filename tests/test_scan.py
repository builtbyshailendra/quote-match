import json, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scan"))
import read  # noqa: E402

DEV = read.run("dev")


def rows(scan, key):
    return DEV["scans"][scan]["runs"][key]["rows"]


def by_truth(scan, key):
    return {r["truth_row"]: r for r in rows(scan, key) if r["truth_row"]}


def tok(text, x, y, conf=0.97, line="l"):
    return {"text": text, "conf": conf, "box": [x, y, x + 12 * len(text), y + 30], "line": line}


def page(item_words, qty_words, y=220):
    """Header plus one row, laid out like the drawn pages."""
    toks = [tok("Item", 80, 150, line="h"), tok("Qty", 880, 150, line="h")]
    x = 80
    for w, c in item_words:
        toks.append(tok(w, x, y, c, "r"))
        x += 12 * len(w) + 10
    x = 880
    for w, c in qty_words:
        toks.append(tok(w, x, y, c, "r"))
        x += 12 * len(w) + 10
    return toks


class ScannedRequests(unittest.TestCase):
    def test_row_reader_never_accepts_a_wrong_line_on_known_tokens(self):
        for typ, s in DEV["by_type"]["known/rows"].items():
            self.assertEqual(s["wrong_accept"], 0, typ)

    def test_every_accept_points_at_the_right_item_and_quantity(self):
        for typ, s in DEV["by_type"]["known/rows"].items():
            self.assertEqual(s["accepts_with_right_evidence"], s["correct_accept"], typ)

    def test_the_exact_catalog_row_is_accepted_on_every_known_scan(self):
        for scan in DEV["scans"]:
            self.assertEqual(by_truth(scan, "known/rows")[1]["sku"], "HB-M8-30-Z", scan)

    def test_faint_quantity_goes_to_a_person_instead_of_borrowing_the_next_one(self):
        self.assertEqual(by_truth("S3", "known/rows")[2]["review"], "quantity_unreadable")
        shifted = by_truth("S3", "known/order")[2]
        self.assertEqual((shifted["sku"], shifted["qty"]), ("HB-M8-40-Z", 5))  # row 3's "5 boxes"

    def test_blurred_six_goes_to_review(self):
        self.assertEqual(by_truth("S5", "known/rows")[3]["review"], "unreadable_token")
        self.assertEqual(by_truth("S5", "known/order")[3]["qty"], 4)  # 800 read as if sure

    def test_control_catches_the_reader_that_pairs_by_order(self):
        self.assertEqual(DEV["by_type"]["known/order"]["control_swap"]["wrong_accept"], 2)
        self.assertEqual(DEV["by_type"]["known/rows"]["control_swap"]["wrong_accept"], 0)

    def test_tilt_is_measured_from_the_header(self):
        self.assertAlmostEqual(DEV["scans"]["S4"]["runs"]["known/rows"]["info"]["angle"], -3.0, delta=0.5)

    def test_unsure_word_that_changes_nothing_is_set_aside(self):
        out, _ = read.read_rows(page([("safety", .97), ("glasses", .97), ("tinted", .97), ("oe", .05)], [("10", .97)]))
        self.assertEqual((out[0]["sku"], out[0]["qty"]), ("SG-TNT", 10))

    def test_unsure_word_that_changes_the_item_goes_to_review(self):
        out, _ = read.read_rows(page([("safety", .97), ("glasses", .97), ("tinted", .55)], [("10", .97)]))
        self.assertEqual(out[0]["review"], "unreadable_token")

    def test_unsure_digit_always_goes_to_review(self):
        out, _ = read.read_rows(page([("safety", .97), ("glasses", .97), ("tinted", .97)], [("10", .70)]))
        self.assertEqual(out[0]["review"], "unreadable_token")

    def test_page_without_a_header_is_not_guessed(self):
        out, info = read.read_rows([tok("M8", 80, 220), tok("nuts", 130, 220), tok("400", 880, 220)])
        self.assertEqual(out, [])
        self.assertIn("error", info)

    def test_recorded_results_are_current(self):
        for which in ("dev", "holdout"):
            if (ROOT / "results" / f"scan-{which}.json").exists():
                r = subprocess.run([sys.executable, str(ROOT / "scan" / "read.py"), "--check", "--set", which],
                                   capture_output=True, text=True)
                self.assertIn("match", r.stdout, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
