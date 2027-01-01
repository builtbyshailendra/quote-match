"""Rebuild request rows from OCR tokens, then match each row, keeping where every word came from.

python scan/read.py [--set holdout]          score both token sources, write results/scan-<set>.json
python scan/read.py --check [--set holdout]  recompute and compare with the recorded results (CI)
python scan/read.py --scan S3                show one scan, row by row

Two readers are compared on the same tokens:
  rows   rebuilds rows from where the words sit on the page (straightened by the header),
         and accepts a line only when the item and the quantity sit on the same row and every
         word on it was read with confidence. Anything else goes to a person, with a reason.
  order  trusts the engine's own lines and, where item and quantity come out as separate
         lines, pairs them in the order they were emitted. This is the negative control.
The matcher itself is match.decide, unchanged. Standard library only.
"""
from __future__ import annotations
import argparse, json, math, re, statistics, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import match  # noqa: E402

MIN_CONF = 0.80
SOURCES = ("known", "tesseract")


def centre(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def iou(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    if w <= 0 or h <= 0:
        return 0.0
    inter = w * h
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)


def covered(a, b):
    """Share of box b that box a covers."""
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h / ((b[2] - b[0]) * (b[3] - b[1])) if w > 0 and h > 0 else 0.0


def word(t):
    return re.sub(r"[^a-z0-9]", "", t["text"].lower())


def layout(tokens):
    """Find the header, the page's tilt and the column divider. None if there is no header."""
    item = next((t for t in tokens if word(t) == "item"), None)
    qty = next((t for t in tokens if word(t) in ("qty", "quantity")), None)
    if not item or not qty:
        return None
    (ix, iy), (qx, qy) = centre(item["box"]), centre(qty["box"])
    angle = math.atan2(qy - iy, qx - ix)
    cos, sin = math.cos(-angle), math.sin(-angle)

    def straight(b):
        x, y = centre(b)
        dx, dy = x - ix, y - iy
        return dx * cos - dy * sin, dx * sin + dy * cos

    height = statistics.median(t["box"][3] - t["box"][1] for t in tokens)
    divider = straight(qty["box"])[0] - (qty["box"][2] - qty["box"][0]) / 2 - 2 * height
    return {"straight": straight, "divider": divider, "height": height, "angle": math.degrees(angle), "header": (item, qty)}


def split(tokens, lay):
    """Body tokens below the header, as (item-column, quantity-column) lists with straightened centres."""
    items, qtys = [], []
    for t in tokens:
        if t in lay["header"]:
            continue
        x, y = lay["straight"](t["box"])
        if y < lay["height"] * 0.6:
            continue  # the title and the header line
        (qtys if x >= lay["divider"] else items).append({**t, "sx": x, "sy": y})
    return items, qtys


def decide_row(n, item_toks, qty_toks, extra=None):
    """Match one rebuilt row. Returns the proposal with its evidence boxes."""
    item_toks = sorted(item_toks, key=lambda t: t["sx"])
    qty_toks = sorted(qty_toks, key=lambda t: t["sx"])
    text = " ".join(t["text"] for t in item_toks)
    qty_text = " ".join(t["text"] for t in qty_toks)
    out = {"row": n, "text": f"{text} | {qty_text}".strip(" |"),
           "item_box": union([t["box"] for t in item_toks]),
           "qty_box": union([t["box"] for t in qty_toks]) if qty_toks else None,
           "low": [t["text"] for t in item_toks + qty_toks if t["conf"] < MIN_CONF]}
    if extra:
        return {**out, "review": extra}
    if not qty_toks:
        return {**out, "review": "quantity_unreadable"}
    if any(re.search(r"\d", w) for w in out["low"]):
        return {**out, "review": "unreadable_token"}  # a digit read without confidence
    got = match.decide(f"{text} {qty_text}")
    if out["low"]:
        # Unsure words without digits are allowed only if they change nothing: the line
        # must give the same item and quantity with them taken out.
        sure = match.decide(" ".join(t["text"] for t in item_toks + qty_toks if t["conf"] >= MIN_CONF))
        if "sku" not in got or (sure.get("sku"), sure.get("qty")) != (got["sku"], got["qty"]):
            return {**out, "review": "unreadable_token"}
        # Point at the words the decision rests on, not at the specks set aside.
        out["item_box"] = union([t["box"] for t in item_toks if t["conf"] >= MIN_CONF])
        out["qty_box"] = union([t["box"] for t in qty_toks if t["conf"] >= MIN_CONF])
    if "sku" in got:
        return {**out, "sku": got["sku"], "qty": got["qty"]}
    return {**out, "review": got["review"]}


def read_rows(tokens):
    lay = layout(tokens)
    if not lay:
        return [], {"error": "no header: the whole page goes to a person"}
    items, qtys = split(tokens, lay)
    # A row is a run of item words whose straightened vertical spans overlap. Specks of
    # dirt join the row they touch; a smear across two rows merges them, and the
    # quantity check below then sends the merged row to a person.
    items.sort(key=lambda t: t["sy"] - (t["box"][3] - t["box"][1]) / 2)
    rows, bottom = [], None
    for t in items:
        half = (t["box"][3] - t["box"][1]) / 2
        if rows and t["sy"] - half <= bottom:
            rows[-1].append(t)
            bottom = max(bottom, t["sy"] + half)
        else:
            rows.append([t])
            bottom = t["sy"] + half
    centres = [statistics.median(t["sy"] for t in r) for r in rows]
    gaps = [b - a for a, b in zip(centres, centres[1:])]
    pitch = statistics.median(gaps) if gaps else 3 * lay["height"]
    assigned = [[] for _ in rows]
    mismatch = [None for _ in rows]
    for q in qtys:
        dist = [abs(q["sy"] - c) for c in centres]
        k = min(range(len(rows)), key=dist.__getitem__)
        if dist[k] > 0.35 * pitch:
            mismatch[k] = "row_mismatch"  # a quantity that sits between rows
        else:
            assigned[k].append(q)
    out = []
    for k, (r, q) in enumerate(zip(rows, assigned)):
        if not any(re.search(r"[A-Za-z0-9]", t["text"]) for t in r + q):
            continue  # specks of punctuation: no words to read
        if q and max(t["sy"] for t in q) - min(t["sy"] for t in q) > 0.6 * lay["height"]:
            mismatch[k] = "row_mismatch"  # two quantity lines landed on one row
        out.append(decide_row(k + 1, r, q, mismatch[k]))
    return out, {"angle": round(lay["angle"], 2)}


def read_order(tokens):
    """Negative control: the engine's lines in emitted order, columns paired by position in that order."""
    lay = layout(tokens)
    if not lay:
        return [], {"error": "no header"}
    items, qtys = split(tokens, lay)
    lines = {}
    for t in items + qtys:
        lines.setdefault(t["line"], {"item": [], "qty": []})["qty" if t in qtys else "item"].append(t)
    order = list(dict.fromkeys(t["line"] for t in tokens if t["line"] in lines))
    both = [lines[l] for l in order if lines[l]["item"] and lines[l]["qty"]]
    item_only = [lines[l]["item"] for l in order if lines[l]["item"] and not lines[l]["qty"]]
    qty_only = [lines[l]["qty"] for l in order if lines[l]["qty"] and not lines[l]["item"]]
    pairs = [(l["item"], l["qty"]) for l in both] + [(i, qty_only[k] if k < len(qty_only) else [])
                                                     for k, i in enumerate(item_only)]
    out = []
    for n, (i, q) in enumerate(pairs, 1):
        i = sorted(i, key=lambda t: t["sx"])
        q = sorted(q, key=lambda t: t["sx"])
        text, qty_text = " ".join(t["text"] for t in i), " ".join(t["text"] for t in q)
        got = match.decide(f"{text} {qty_text}")
        row = {"row": n, "text": f"{text} | {qty_text}".strip(" |"), "item_box": union([t["box"] for t in i]),
               "qty_box": union([t["box"] for t in q]) if q else None, "low": []}
        out.append({**row, **({"sku": got["sku"], "qty": got["qty"]} if "sku" in got else {"review": got["review"]})})
    return out, {}


READERS = {"rows": read_rows, "order": read_order}


def grade(truth, scan, proposals):
    """Tie each proposal to the drawn row its item words came from, then score it."""
    faulted = {scan.get("faint_qty_row"), scan.get("blur_row")} - {None}
    by_row = {}
    graded = []
    for p in proposals:
        best = max(truth["rows"], key=lambda r: covered(p["item_box"], r["item_box"]))
        row = best if covered(p["item_box"], best["item_box"]) >= 0.5 else None
        g = {**p, "truth_row": row["row"] if row else None}
        if "sku" in p:
            exp = row["expected"] if row else {}
            right = exp.get("sku") == p["sku"] and exp.get("qty") == p["qty"]
            where = bool(row) and iou(p["item_box"], row["item_box"]) >= 0.5 and p["qty_box"] is not None \
                and iou(p["qty_box"], row["qty_box"]) >= 0.5
            g["verdict"] = ("correct accept" if right else "WRONG ACCEPT")
            g["evidence_ok"] = where
        else:
            g["verdict"] = "review"
        graded.append(g)
        if row:
            by_row.setdefault(row["row"], g)
    s = dict(rows=len(truth["rows"]), correct_accept=0, wrong_accept=0, review=0, unneeded_review=0,
             accepts_with_right_evidence=0, needed_review=0, read_right_but_reviewed=0)
    for r in truth["rows"]:
        g = by_row.get(r["row"])
        accept_expected = "sku" in r["expected"]
        if g and "sku" in g:
            s["correct_accept" if g["verdict"] == "correct accept" else "wrong_accept"] += 1
            s["accepts_with_right_evidence"] += g["evidence_ok"]
        else:
            s["review"] += 1
            if accept_expected and r["row"] not in faulted:
                s["unneeded_review"] += 1
                # Was every word read right? Then the reader deferred a line it could have taken.
                said = " ".join(w for w in re.findall(r"[a-z0-9.]+", (g or {}).get("text", "").lower()))
                if said.split() and said.split() == f"{r['item']} {r['qty']}".lower().split():
                    s["read_right_but_reviewed"] += 1
            else:
                s["needed_review"] += 1
    # A proposal tied to no drawn row, or a second proposal for the same row, is also graded.
    for g in graded:
        if "sku" in g and (g["truth_row"] is None or by_row.get(g["truth_row"]) is not g):
            s["wrong_accept"] += 1
            g["verdict"] = "WRONG ACCEPT"
    return s, graded


def baseline(truth):
    """The clean text baseline: the same lines typed, no scan."""
    s = dict(rows=0, correct_accept=0, wrong_accept=0, review=0)
    for r in truth["rows"]:
        got = match.decide(f"{r['item']} {r['qty']}")
        s["rows"] += 1
        if "sku" in got:
            ok = r["expected"].get("sku") == got["sku"] and r["expected"].get("qty") == got["qty"]
            s["correct_accept" if ok else "wrong_accept"] += 1
        else:
            s["review"] += 1
    return s


SETS = {"dev": "pages.json", "holdout": "holdout.json"}


def run(which="dev", min_conf=None):
    global MIN_CONF
    keep = MIN_CONF
    if min_conf is not None:
        MIN_CONF = min_conf
    spec = json.loads((HERE / SETS[which]).read_text())
    truth = json.loads((HERE / f"truth-{which}.json").read_text())
    result = {"min_conf": MIN_CONF, "scans": {}, "by_type": {}}
    for scan in spec["scans"]:
        t = truth[scan["id"]]
        entry = {"type": scan["type"], "page": scan["page"], "baseline": baseline(t), "runs": {}}
        for source in SOURCES:
            data = json.loads((HERE / "tokens" / source / f"{scan['id']}.json").read_text())
            for name, reader in READERS.items():
                props, info = reader(data["tokens"])
                s, graded = grade(t, scan, props)
                entry["runs"][f"{source}/{name}"] = {"summary": s, "info": info, "rows": graded}
        result["scans"][scan["id"]] = entry
    for sid, e in result["scans"].items():
        for key, r in e["runs"].items():
            agg = result["by_type"].setdefault(key, {}).setdefault(e["type"], {})
            for k, v in r["summary"].items():
                agg[k] = agg.get(k, 0) + v
    MIN_CONF = keep
    return result


def totals(result, key, exclude=()):
    out = {}
    for typ, s in result["by_type"][key].items():
        if typ in exclude:
            continue
        for k, v in s.items():
            out[k] = out.get(k, 0) + v
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true")
    p.add_argument("--scan")
    p.add_argument("--set", default="dev", choices=SETS)
    a = p.parse_args()
    result = run(a.set)
    result["sensitivity"] = {str(c): {k: totals(run(a.set, c), k) for k in ("known/rows", "tesseract/rows")}
                             for c in (0.7, 0.8, 0.9)}
    path = ROOT / "results" / f"scan-{a.set}.json"
    if a.scan:
        e = result["scans"][a.scan]
        for key, r in e["runs"].items():
            print(key, r["summary"], r["info"])
            for g in r["rows"]:
                shown = f'{g["sku"]} x{g["qty"]}' if "sku" in g else "review: " + g["review"]
                print(f'   {g["verdict"]:15} {shown:30} {g["text"]}')
        return 0
    text = json.dumps(result, indent=1) + "\n"
    if a.check:
        if path.read_text() != text:
            print(f"{path.name} is out of date: run python scan/read.py --set {a.set}")
            return 1
        wrong = totals(result, "known/rows")["wrong_accept"]
        print("scan results match; known-token wrong accepts by the row reader:", wrong)
        return 1 if wrong else 0
    path.write_text(text)
    for key in ("known/rows", "known/order", "tesseract/rows", "tesseract/order"):
        for typ, s in result["by_type"][key].items():
            print(f"{key:16} {typ:13} {s}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
