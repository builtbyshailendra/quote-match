"""Write docs/scan-data.js and copy the page images for docs/scan.html.

python scan/demo.py
"""
from __future__ import annotations
import json, shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REASONS = {"quantity_unreadable": "quantity could not be read", "unreadable_token": "a word or digit read without confidence",
           "row_mismatch": "quantity sits between rows", "unit_conflict": "pack size needs a person to round",
           "ambiguous_variant": "more than one variant fits", "missing_quantity": "no quantity", "no_match": "not in the catalog"}


def main():
    out = {"reasons": REASONS, "scans": []}
    (ROOT / "docs" / "scan").mkdir(parents=True, exist_ok=True)
    for which, spec_file in (("dev", "pages.json"), ("holdout", "holdout.json")):
        spec = json.loads((HERE / spec_file).read_text())
        truth = json.loads((HERE / f"truth-{which}.json").read_text())
        result = json.loads((ROOT / "results" / f"scan-{which}.json").read_text())
        for scan in spec["scans"]:
            sid, t, e = scan["id"], truth[scan["id"]], result["scans"][scan["id"]]
            shutil.copyfile(HERE / "images" / f"{sid}.png", ROOT / "docs" / "scan" / f"{sid}.png")
            runs = {}
            for key, r in e["runs"].items():
                runs[key] = {"summary": r["summary"], "rows": [
                    {k: g.get(k) for k in ("text", "sku", "qty", "review", "item_box", "qty_box", "verdict", "truth_row", "evidence_ok")}
                    for g in r["rows"]]}
            out["scans"].append({"id": sid, "set": which, "type": scan["type"], "why": scan.get("why", ""),
                                 "from": spec["pages"][scan["page"]]["from"], "size": t["size"],
                                 "qty_header": t["header"]["qty"][0]["box"], "runs": runs})
    (ROOT / "docs" / "scan-data.js").write_text("window.SCAN = " + json.dumps(out, separators=(",", ":")) + ";\n")
    print("wrote docs/scan-data.js and", len(out["scans"]), "images")


if __name__ == "__main__":
    main()
