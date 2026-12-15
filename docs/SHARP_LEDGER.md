# Sharp ledger

Owner request (2026-12-01): bolster the analysis of sharp money and its ability
to indicate an edge, and find where the probability is highest from market
history and shape.

## What the market history already says

CBB 2024-2027, 18,175 games with the DraftKings opener, close and result
(cbb-model walk-forward record):

| Line moved toward a side | That side covers the **opener** | …covers the **moved close** |
|---|---|---|
| 1-2 points | 53.2% | 49.2% |
| 2-3 points | 57.7% | 50.4% |
| 3-4.5 points | 59.2% | 49.1% |
| 4.5+ points | 69.0% | 46.1% |

The market moves toward the right side, and once it has moved it is priced in:
following steam or reverse line movement at the moved number loses at -110 in
every season. Totals, favourite size and home/neutral show the same: nothing
beats 52.38% at the close. The value of sharp money is the number before it
moves.

## What the ledger measures

No history of the betting splits exists, so the ledger builds it
(`pipeline/sharp`, `.github/workflows/sharp-ledger.yml`, every 30 minutes):

- **collect**: every not-yet-started NFL, CFB, NBA, CBB and NHL game. Both
  sides of the spread and total, with DraftKings % handle, % bets and price,
  the DraftKings open and current line, and minutes to the start.
- **grade**: once final, each snapshot's result and profit at its own line and
  price, and its closing-line value against the last line logged before the
  start.
- **gate**: segments by sport × market × money gap (money 10/20/30+, public
  10+) × line state before the snapshot (unmoved, moved with, moved against) ×
  timing (6h+, 1-6h, under 1h). Each game counts once per segment. ROI at the
  entry price, closing-line value, a bootstrap 90% interval and a one-sided p,
  with Benjamini-Hochberg false-discovery control across all segments.
  **Proven** = FDR-surviving, at least 100 bets, lower ROI bound above zero.

Data lives on the `sharp-ledger` branch: `snapshots/<sport>/<ET date>.jsonl`
(append-only), `graded/<sport>/<ET date>.jsonl` and `report.json`.

Run locally: `python scripts/sharp_ledger.py all --root <dir>`.
