"""Match quote-request lines to a distributor catalog, or route them to a person.

python match.py data/dev.json            score one request file
python match.py data/dev.json --naive    the same file with a naive top-1 matcher (negative control)
python match.py --line "200 x M8x30 hex bolts zinc"   explain one line

Nothing is sent, priced or quoted. Every line gets either one catalog item with
its evidence, or a reason for review with the ranked alternatives.
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CATALOG = json.loads((ROOT / "data" / "catalog.json").read_text())

FAMILIES = [  # longest phrase first, so "cable tie" wins over "cable"
    ("cable tie", r"cable ?ties?"), ("insulation tape", r"\btape\b"), ("flat washer", r"washers?"),
    ("hex bolt", r"\bbolts?\b"), ("hex nut", r"\bnuts?\b"), ("nitrile gloves", r"\bgloves?\b"),
    ("drill bit", r"\bdrill bits?\b|\bbits?\b"), ("safety glasses", r"\bglasses\b|\bspecs\b"), ("cable", r"\bcable\b|\bsingle core\b"),
]
COLOURS = ["black", "red", "natural"]
SIZES = {"small": "s", "medium": "m", "large": "l"}
SELL_WORDS = {"box": "box", "boxes": "box", "bx": "box", "bag": "bag", "bags": "bag", "roll": "roll", "rolls": "roll"}
PIECE_WORDS = {"pcs", "pieces", "off", "each", "units"}


def family_of(text):
    for name, pattern in FAMILIES:
        if re.search(pattern, text):
            return name
    return None


def attributes(text, family):
    a = {}
    m = re.search(r"\bm(\d+)\s*x\s*(\d+)\b", text)
    if m:
        a["thread"], a["length"] = "m" + m.group(1), m.group(2)
    elif (m := re.search(r"\bm(\d+)\b", text)):
        a["thread"] = "m" + m.group(1)
    for word in ("zinc", "stainless"):
        if word in text:
            a["finish"] = word
    for c in COLOURS:
        if re.search(rf"\b{c}\b", text):
            a["colour"] = c
    if (m := re.search(r"(\d+(?:\.\d+)?)\s*mm(?:2|²)", text)):
        a["section"] = m.group(1).rstrip("0").rstrip(".") if "." in m.group(1) else m.group(1)
    elif family == "cable" and (m := re.search(r"(\d+(?:\.\d+)?)\s*mm\b", text)):
        a["section"] = m.group(1)
    if (m := re.search(r"(\d+)\s*mm\b", text)) and family in ("cable tie", "insulation tape", "drill bit"):
        a[{"cable tie": "length", "insulation tape": "width", "drill bit": "diameter"}[family]] = m.group(1)
    for word, code in SIZES.items():
        if re.search(rf"\b{word}\b", text):
            a["size"] = code
    if family == "safety glasses":
        for lens in ("clear", "tinted"):
            if lens in text:
                a["lens"] = lens
    return a


def quantity(text, attrs):
    """Return (number, unit) where unit is a sell unit, 'piece', 'm' or None."""
    spans = []
    for pattern in [r"\bm\d+\s*x\s*\d+\b", r"\bm\d+\b", r"\d+(?:\.\d+)?\s*mm(?:2|²)?\b"]:
        spans += [m.span() for m in re.finditer(pattern, text)]
    def free(m):
        return not any(s <= m.start() < e for s, e in spans)
    for m in re.finditer(r"(\d+)\s*(boxes|box|bx|bags|bag|rolls|roll|pcs|pieces|off|each|units|m)\b", text):
        if free(m):
            word = m.group(2)
            return int(m.group(1)), SELL_WORDS.get(word, "m" if word == "m" else "piece")
    for pattern in [r"\bx\s*(\d+)\b", r"\bqty\s*(\d+)\b", r"^(\d+)\s*x\b", r"^(\d+)\b", r"(\d+)\s*$"]:
        for m in re.finditer(pattern, text):
            if free(m):
                return int(m.group(1)), None
    return None, None


def candidates(family, attrs):
    out = []
    for item in CATALOG:
        if item["family"] != family:
            continue
        clash = [k for k, v in attrs.items() if k in item["attrs"] and item["attrs"][k] != v]
        unknown = [k for k in attrs if k not in item["attrs"]]
        if not clash and not unknown:
            missing = [k for k in item["attrs"] if k not in attrs]
            out.append((len(missing), item["sku"], missing))
    return sorted(out)


def decide(line):
    text = re.sub(r"\s+", " ", line.lower().replace("×", "x")).strip()
    family = family_of(text)
    attrs = attributes(text, family) if family else {}
    trace = {"text": line, "family": family, "attributes": attrs}
    if not family:
        return {**trace, "review": "no_match", "alternatives": []}
    cands = candidates(family, attrs)
    trace["alternatives"] = [{"sku": s, "unstated": m} for _, s, m in cands[:3]]
    if not cands:
        return {**trace, "review": "no_match"}
    # An unstated attribute is fine only when the catalog has a single variant left.
    complete = cands if len(cands) == 1 else [c for c in cands if not c[2]]
    if len(complete) != 1:
        return {**trace, "review": "ambiguous_variant"}
    sku = complete[0][1]
    item = next(i for i in CATALOG if i["sku"] == sku)
    number, unit = quantity(text, attrs)
    trace.update(sku_candidate=sku, quantity_text=[number, unit])
    if number is None:
        return {**trace, "review": "missing_quantity"}
    if unit == "roll" and item["family"] == "insulation tape":
        unit = "each"  # tape is sold by the roll, one roll per item
    if unit == item["sell_unit"] or (unit is None and item["pack"] == 1) or (unit == "piece" and item["pack"] == 1):
        return {**trace, "sku": sku, "qty": number, "sell_unit": item["sell_unit"]}
    if unit in ("piece", "m", None) and (unit != "m" or item.get("base_unit") == "m"):
        if number % item["pack"] == 0:
            return {**trace, "sku": sku, "qty": number // item["pack"], "sell_unit": item["sell_unit"]}
        return {**trace, "review": "unit_conflict"}
    return {**trace, "review": "unit_conflict"}


def naive(line):
    """Negative control: best word overlap, first number as quantity, never asks."""
    words = set(re.findall(r"[a-z0-9.]+", line.lower()))
    best = max(CATALOG, key=lambda i: len(words & set(re.findall(r"[a-z0-9.]+", i["name"].lower()))))
    nums = re.findall(r"\d+", line)
    return {"text": line, "sku": best["sku"], "qty": int(nums[0]) if nums else 1}


def run(requests, matcher):
    seen, rows = {}, []
    for req in requests:
        key = (req["from"], tuple(" ".join(l["text"].lower().split()) for l in req["lines"]))
        dup = key in seen and matcher is decide
        seen.setdefault(key, req["id"])
        for n, line in enumerate(req["lines"], 1):
            got = {"text": line["text"], "review": "duplicate_request", "duplicate_of": seen[key]} if dup else matcher(line["text"])
            rows.append({"id": f'{req["id"]}.{n}', "expected": line["expected"], "got": got})
    return rows


def score(rows):
    s = dict(lines=len(rows), correct_accept=0, false_accept=0, reviewed=0, right_reason=0, unneeded_review=0)
    for r in rows:
        exp, got = r["expected"], r["got"]
        if "sku" in got:
            ok = exp.get("sku") == got["sku"] and exp.get("qty") == got["qty"]
            s["correct_accept" if ok else "false_accept"] += 1
            r["verdict"] = "correct accept" if ok else "FALSE ACCEPT"
        else:
            s["reviewed"] += 1
            if "review" in exp:
                ok = exp["review"] == got["review"]
                s["right_reason"] += ok
                r["verdict"] = "review, right reason" if ok else "review, other reason"
            else:
                s["unneeded_review"] += 1
                r["verdict"] = "unneeded review"
    return s


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("file", nargs="?")
    p.add_argument("--naive", action="store_true")
    p.add_argument("--line")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    if a.line:
        print(json.dumps(decide(a.line), indent=2)); return 0
    reqs = json.loads(Path(a.file).read_text())["requests"]
    rows = run(reqs, naive if a.naive else decide)
    s = score(rows)
    if a.json:
        print(json.dumps({"summary": s, "rows": rows}, indent=2)); return 0
    for r in rows:
        g = r["got"]
        shown = f'{g["sku"]} x{g["qty"]}' if "sku" in g else "review: " + g["review"]
        print(f'{r["id"]:5} {r["verdict"]:22} {shown:28} {g["text"]}')
    print(json.dumps(s))
    return 1 if s["false_accept"] else 0


if __name__ == "__main__":
    sys.exit(main())
