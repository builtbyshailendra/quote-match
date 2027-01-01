"""Draw each scan in scan/pages.json as a PNG and save where every word was drawn.

python scan/render.py [dev|holdout]   writes scan/images/<scan>.png and scan/truth-<set>.json

Needs Pillow and the DejaVu Sans font. The boxes are saved here, before any OCR
runs, so the reader is graded against where the ink really is.
"""
from __future__ import annotations
import json, math, random, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = Path(__file__).resolve().parent
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
W, H = 1240, 760
ITEM_X, QTY_X, HEAD_Y, ROW0, PITCH = 80, 880, 150, 220, 80
INK, FAINT = (25, 25, 25), (236, 236, 236)


def words_at(draw, font, text, x, y):
    out = []
    for word in text.split(" "):
        l, t, r, b = draw.textbbox((x, y), word, font=font)
        out.append({"text": word, "box": [l, t, r, b]})
        x = r + draw.textlength(" ", font=font)
    return out


def union(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def rotate_box(box, deg, cx, cy):
    """Axis-aligned box around a box turned by deg about (cx, cy), in image coordinates."""
    a = math.radians(deg)
    pts = [(box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])]
    # PIL rotates counter-clockwise on screen for positive angles (y points down).
    xs, ys = [], []
    for x, y in pts:
        dx, dy = x - cx, y - cy
        xs.append(cx + dx * math.cos(a) + dy * math.sin(a))
        ys.append(cy - dx * math.sin(a) + dy * math.cos(a))
    return [round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys))]


def render(scan, page):
    font = ImageFont.truetype(FONT, 30)
    small = ImageFont.truetype(FONT, 24)
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.text((ITEM_X, 60), f"Quote request from {page['from']}", font=small, fill=INK)
    head = {"item": words_at(d, font, "Item", ITEM_X, HEAD_Y), "qty": words_at(d, font, "Qty", QTY_X, HEAD_Y)}
    for w in head["item"] + head["qty"]:
        d.text((w["box"][0], HEAD_Y), w["text"], font=font, fill=INK)
    d.line([(ITEM_X - 20, HEAD_Y + 50), (W - 80, HEAD_Y + 50)], fill=(150, 150, 150), width=2)
    rows = []
    for n, row in enumerate(page["rows"], 1):
        y = ROW0 + (n - 1) * PITCH
        item_words = words_at(d, font, row["item"], ITEM_X, y)
        qty_words = words_at(d, font, row["qty"], QTY_X, y)
        d.text((ITEM_X, y), row["item"], font=font, fill=INK)
        faint = scan["type"] == "faint" and scan.get("faint_qty_row") == n
        d.text((QTY_X, y), row["qty"], font=font, fill=FAINT if faint else INK)
        d.line([(ITEM_X - 20, y + 60), (W - 80, y + 60)], fill=(215, 215, 215), width=1)
        rows.append({"row": n, "item": row["item"], "qty": row["qty"], "expected": row["expected"],
                     "item_words": item_words, "qty_words": qty_words})
    if scan["type"] == "poor":
        n = scan["blur_row"]
        cell = union([w["box"] for w in rows[n - 1]["qty_words"]])
        pad = [cell[0] - 6, cell[1] - 6, cell[2] + 6, cell[3] + 6]
        img.paste(img.crop(pad).filter(ImageFilter.GaussianBlur(3.2)), pad[:2])
        img = img.filter(ImageFilter.GaussianBlur(1.3))
        rnd = random.Random(7)
        px = img.load()
        for _ in range(9000):
            x, y = rnd.randrange(W), rnd.randrange(H)
            v = rnd.randrange(120, 235)
            px[x, y] = (v, v, v)
    deg = scan.get("degrees", 0)
    if deg:
        img = img.rotate(deg, resample=Image.BICUBIC, fillcolor="white")
        for w in head["item"] + head["qty"]:
            w["box"] = rotate_box(w["box"], deg, W / 2, H / 2)
        for r in rows:
            for w in r["item_words"] + r["qty_words"]:
                w["box"] = rotate_box(w["box"], deg, W / 2, H / 2)
    for r in rows:
        r["item_box"], r["qty_box"] = union([w["box"] for w in r["item_words"]]), union([w["box"] for w in r["qty_words"]])
    return img.convert("L"), {"scan": scan["id"], "page": scan["page"], "type": scan["type"], "size": [W, H],
                              "header": head, "rows": rows}


SETS = {"dev": "pages.json", "holdout": "holdout.json"}


def main(which):
    spec = json.loads((HERE / SETS[which]).read_text())
    (HERE / "images").mkdir(exist_ok=True)
    truth = {}
    for scan in spec["scans"]:
        img, t = render(scan, spec["pages"][scan["page"]])
        img.save(HERE / "images" / f"{scan['id']}.png", optimize=True)
        truth[scan["id"]] = t
    (HERE / f"truth-{which}.json").write_text(json.dumps(truth, indent=1) + "\n")
    print("wrote", ", ".join(truth))


if __name__ == "__main__":
    import sys
    main(sys.argv[1] if len(sys.argv) > 1 else "dev")
