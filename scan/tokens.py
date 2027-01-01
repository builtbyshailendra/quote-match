"""Make the OCR tokens the reader works from, in the order an engine would emit them.

python scan/tokens.py known [dev|holdout]       scripted tokens from the saved boxes (no OCR, no packages)
python scan/tokens.py tesseract [dev|holdout]   run the local Tesseract engine on scan/images (needs tesseract)

A token is {"text", "conf" 0-1, "box" [left, top, right, bottom], "line"}. "line" is the
engine's own line id. Both sources get the same control (S6): the quantity lines of two
rows are emitted in each other's place, with their boxes untouched.
"""
from __future__ import annotations
import csv, io, json, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def overlap(a, b):
    """Share of box b covered by box a."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / ((b[2] - b[0]) * (b[3] - b[1]))


def known(t, scan):
    """Tokens straight from the drawn boxes. Columns come out as separate blocks, as
    many engines emit a two-column table, with the faults the scan describes."""
    toks = [{"text": w["text"], "conf": 0.97, "box": w["box"], "line": "b1.head"} for w in t["header"]["item"]]
    for r in t["rows"]:
        toks += [{"text": w["text"], "conf": 0.97, "box": w["box"], "line": f"b1.r{r['row']}"} for w in r["item_words"]]
    toks += [{"text": w["text"], "conf": 0.97, "box": w["box"], "line": "b2.head"} for w in t["header"]["qty"]]
    qty_lines = []
    for r in t["rows"]:
        line = [{"text": w["text"], "conf": 0.97, "box": w["box"], "line": f"b2.r{r['row']}"} for w in r["qty_words"]]
        if scan["type"] == "faint" and r["row"] == scan["faint_qty_row"]:
            line = []  # too light to register at all
        if scan["type"] == "poor":
            for tok in line:
                tok["conf"] = 0.91
                if r["row"] == scan["blur_row"]:
                    tok["text"], tok["conf"] = tok["text"].replace("6", "8"), 0.58
        qty_lines.append(line)
    if scan["type"] == "poor":
        for tok in toks:
            tok["conf"] = 0.91
    return toks + [tok for line in qty_lines for tok in line]


def tesseract(scan_id):
    img = HERE / "images" / f"{scan_id}.png"
    out = subprocess.run(["tesseract", str(img), "stdout", "--psm", "3", "tsv"],
                         capture_output=True, text=True, check=True).stdout
    toks = []
    for row in csv.DictReader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if row["level"] != "5" or not text:
            continue
        l, t, w, h = (int(row[k]) for k in ("left", "top", "width", "height"))
        toks.append({"text": text, "conf": round(max(float(row["conf"]), 0) / 100, 3), "box": [l, t, l + w, t + h],
                     "line": f"b{row['block_num']}.p{row['par_num']}.l{row['line_num']}"})
    return toks


def swap_lines(toks, t, rows):
    """Emit the quantity lines of two rows in each other's place (the S6 control)."""
    def line_of(n):
        box = next(r["qty_box"] for r in t["rows"] if r["row"] == n)
        hits = [tok["line"] for tok in toks if overlap(tok["box"], box) > 0.5]
        return hits[0] if hits else None
    a, b = (line_of(n) for n in rows)
    if not a or not b or a == b:
        return toks  # the engine read both rows as one line; nothing to swap
    la = [tok for tok in toks if tok["line"] == a]
    lb = [tok for tok in toks if tok["line"] == b]
    out = []
    for tok in toks:
        if tok["line"] == a and tok is la[0]:
            out += lb
        elif tok["line"] == b and tok is lb[0]:
            out += la
        if tok["line"] not in (a, b):
            out.append(tok)
    return out


SETS = {"dev": "pages.json", "holdout": "holdout.json"}


def main(source, which="dev"):
    spec = json.loads((HERE / SETS[which]).read_text())
    truth = json.loads((HERE / f"truth-{which}.json").read_text())
    folder = HERE / "tokens" / source
    folder.mkdir(parents=True, exist_ok=True)
    version = None
    if source == "tesseract":
        version = subprocess.run(["tesseract", "--version"], capture_output=True, text=True).stdout.splitlines()[0]
    for scan in spec["scans"]:
        t = truth[scan["id"]]
        toks = known(t, scan) if source == "known" else tesseract(scan["id"])
        if scan["type"] == "control_swap":
            toks = swap_lines(toks, t, scan["swap_rows"])
        (folder / f"{scan['id']}.json").write_text(json.dumps({"scan": scan["id"], "source": source, "engine": version, "tokens": toks}) + "\n")
    print("wrote", folder, version or "")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "known", sys.argv[2] if len(sys.argv) > 2 else "dev")
