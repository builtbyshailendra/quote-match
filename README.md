# quote-match

[![tests](https://github.com/builtbyshailendra/quote-match/actions/workflows/tests.yml/badge.svg)](https://github.com/builtbyshailendra/quote-match/actions/workflows/tests.yml)

**A distributor's inside-sales desk gets quote requests like "200 x M8x30 hex bolts zinc". This picks the catalog item and the number of boxes, or sends the line to a person with the reason and the likely items.**

It never prices, quotes or replies to anyone. Every company, address and product here is made up.

## Start in 60 seconds

Python 3.10 or newer, no packages.

```sh
python match.py --line "200 x M8x30 hex bolts zinc"   # HB-M8-30-Z, 2 boxes of 100
python match.py --line "M8 hex bolts x 100"           # review: three M8 bolts fit, all three shown
python match.py data/holdout.json                     # score the held-back requests
python match.py data/holdout.json --naive             # the negative control
python -m unittest -q
```

## What goes to a person

| Reason | Example |
|---|---|
| `ambiguous_variant` | "nitrile gloves 4 boxes": sizes M and L both fit |
| `unit_conflict` | "M10 x 50 bolts zinc 120 pcs": sold in boxes of 50, so someone has to round |
| `missing_quantity` | "4mm2 cable": the size is not a quantity |
| `no_match` | "M12 hex nuts 2 boxes": not in the catalog, so nothing is forced |
| `duplicate_request` | the same email from the same sender a second time |

## Results

Development and held-back requests were written together, before any matching code (commit 725b4bb). The code was frozen (cd85833) and run once on the held-back set.

| Set | Lines | Correct accepts | False accepts | Unneeded reviews | Right review reason |
|---|---:|---:|---:|---:|---:|
| Development | 20 | 9 | 0 | 0 | 11 of 11 |
| **Held back, first run** | 20 | **5** | **0** | **4** | 10 of 11 |
| Held back, after fixing what it showed | 20 | 9 | 0 | 0 | 10 of 11 |
| Negative control: best word overlap, first number | 20 | 2 | **18** | 0 | — |

The first run missed "single core" as a cable, a roll of tape as one item, "bx" and "specs". Those four lines now have tests and count as development data. "safety glasses" with no quantity goes to review as two variants rather than as missing quantity: still a person, different reason.

What matters for a distributor is the false-accept column. A wrong item that reaches a quote costs more than a line a person has to read.

## Scanned requests: every accepted line points at its row

A faint scan can drop a quantity, and a reader that pairs columns in the order the OCR engine emits them moves the next row's quantity up. The line still looks plausible and the matcher accepts it. `scan/` adds a reader that rebuilds rows from where the words sit on the page, straightened by the header, and accepts a line only when:

- its item words and its quantity words sit on the same row,
- no digit was read with less than 0.80 confidence, and
- any unsure word without a digit changes nothing: the line gives the same item and quantity with it taken out.

Every accepted line keeps the page and the two boxes it came from. The matcher is `match.decide`, unchanged. [docs/scan.html](docs/scan.html) shows it: click a proposed line to light up its item and quantity on the scan, and switch to a poor scan to see where a person takes over.

The pages are synthetic: two-column requests drawn with Pillow, with every word's box saved before any OCR runs. Six scans per set: two clean, a faint quantity, one rotated, one blurred (a 6 that can read as an 8), and a control where the engine emits two quantity lines in each other's place. Row 1 on every page is an exact catalog name, to catch a reader that sends too much to a person. Tokens come from two places: scripted from the saved boxes, and from Tesseract 5.3.4 on the same images.

Held-back pages were written after the rules were set and run once (commit 61eb48e). First run, 36 rows per reader:

| Tokens | Reader | Right accepts | Wrong accepts | To a person | Accepts pointing at the right row |
|---|---|---:|---:|---:|---:|
| Scripted | rows by position | 31 | **0** | 5 | 31 of 31 |
| Scripted | pair by order (control) | 25 | **3** | 8 | 26 of 28 |
| Tesseract | rows by position | 21 | **0** | 15 | 21 of 21 |
| Tesseract | pair by order (control) | 28 | 0 | 8 | 28 of 28 |
| Typed text, no scan | matcher alone | 33 | 0 | 3 | — |

By scan type, the control's three wrong accepts are one each on the faint quantity, the blurred 6 read as 8, and the swapped order. The row reader sent all three to a person.

What this costs: on Tesseract the row reader sent 15 of 36 rows to a person, against 8 for the control. Seven of those 15 were read correctly, but a digit such as "10mm" came back below 0.80 confidence. Tesseract kept each row as one line on these pages, so the control had nothing to pair wrongly there; the control only fails when an engine emits the columns separately, as the scripted tokens do. At 0.70 the row reader would have taken 3 more Tesseract lines with no wrong accepts in this set; the threshold stays at 0.80 because that was seen only after the run. Development pages: `results/scan-dev.json`.

```sh
python scan/read.py --set holdout              # re-score the recorded tokens (no packages)
python scan/read.py --set holdout --scan H2    # one scan, row by row
python scan/render.py holdout && python scan/tokens.py tesseract holdout   # redraw and re-OCR (Pillow, tesseract)
```

## Limits

- 21 products, 40 request lines, one writer. This shows the method, not real accuracy.
- Scans: 12 synthetic pages in one two-column layout, one font, one OCR engine. A page without an Item and Qty header goes to a person whole. A confident misread digit that still converts to whole boxes would not be caught; only a low confidence or a pack-size conflict stops it.
- Rules, not a model. Every new abbreviation is a code change with a test.
- No prices, stock or customer history, and no rounding decisions. Those stay with a person.

## Data

`data/catalog.json` 21 synthetic items with variants and pack sizes. `data/dev.json` and `data/holdout.json` requests with expected items, box counts or review reasons. `results/` the recorded runs.

MIT licence. Built with AI coding assistance.
