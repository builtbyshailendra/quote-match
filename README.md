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

## Limits

- 21 products, 40 request lines, one writer. This shows the method, not real accuracy.
- Text only. Scanned PDFs would need text extraction first; doc-intake-pipeline does that part for invoices.
- Rules, not a model. Every new abbreviation is a code change with a test.
- No prices, stock or customer history, and no rounding decisions. Those stay with a person.

## Data

`data/catalog.json` 21 synthetic items with variants and pack sizes. `data/dev.json` and `data/holdout.json` requests with expected items, box counts or review reasons. `results/` the recorded runs.

MIT licence. Built with AI coding assistance.
