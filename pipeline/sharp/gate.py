"""Which sharp-money signals have earned a probability.

Every graded snapshot side (ledger.py) is described by:

    gap      % handle - % bets on that side: money (+) or public (-) side
    state    the line before the snapshot: unmoved, moved with the side,
             moved against it (DraftKings open -> snapshot, 0.5 point steps)
    timing   minutes before the start: early (6h+), mid (1-6h), late (<1h)

A segment is sport x market x gap bucket x state x timing. Each game side
counts once per segment, at its first qualifying snapshot, so a game logged
forty times is still one bet. Every segment is scored the same way, at the
price that snapshot could have been bet at (DraftKings, from the splits):

    win %, ROI per unit, mean closing-line value (points the line moved
    further toward the side after the snapshot), a bootstrap 90% interval on
    ROI, and a one-sided bootstrap p that ROI <= 0.

Many segments are tested, so Benjamini-Hochberg controls the false-discovery
rate across all of them (q = 0.10). A segment is PROVEN only with at least
MIN_BETS bets, an FDR-surviving p, and a lower ROI bound above zero. Nothing
else is called an edge; the rest is reported as evidence accumulating.
"""
from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

GAPS = (("money 10+", 10, None), ("money 20+", 20, None), ("money 30+", 30, None), ("public 10+", None, -10))
MIN_BETS = 100
FDR_Q = 0.10
BOOTSTRAP = 2000


def state_of(moved: float | None) -> str:
    if moved is None:
        return "no opener"
    return "unmoved" if abs(moved) < 0.5 else ("moved with" if moved > 0 else "moved against")


def timing_of(minutes: float) -> str:
    return "early (6h+)" if minutes >= 360 else ("mid (1-6h)" if minutes >= 60 else "late (<1h)")


def segments(rows: list[dict]) -> dict[tuple, list[dict]]:
    """{(sport, market, gap, state, timing): first qualifying snapshot per game side}."""
    out: dict[tuple, dict[tuple, dict]] = defaultdict(dict)
    for r in sorted(rows, key=lambda r: r["ts"]):
        gap = r["handle"] - r["bets"]
        st, tm = state_of(r.get("moved_before")), timing_of(r["minutes"])
        for label, lo, hi in GAPS:
            if (lo is not None and gap < lo) or (hi is not None and gap > hi):
                continue
            for sport in (r["sport"], "all"):
                for state in (st, "any"):
                    for timing in (tm, "any"):
                        key = (sport, r["market"], label, state, timing)
                        out[key].setdefault((r["event_id"], r["market"], r["side"]), r)
    return {k: list(v.values()) for k, v in out.items()}


def score(bets: list[dict], rng: np.random.Generator) -> dict:
    decided = [b for b in bets if b["result"] != 0]
    n = len(bets)
    profits = np.array([b["profit"] for b in bets], dtype=float)
    roi = float(profits.mean())
    boot = np.sort(rng.choice(profits, size=(BOOTSTRAP, n)).mean(axis=1)).tolist()
    clv = [b["clv"] for b in bets if b.get("clv") is not None]
    return {"bets": n, "wins": sum(b["result"] > 0 for b in bets),
            "win_pct": round(sum(b["result"] > 0 for b in decided) / len(decided), 4) if decided else None,
            "roi": round(roi, 4), "roi_90": [round(boot[int(0.05 * BOOTSTRAP)], 4), round(boot[int(0.95 * BOOTSTRAP) - 1], 4)],
            "p": round(sum(b <= 0 for b in boot) / BOOTSTRAP, 4),
            "clv_mean": round(sum(clv) / len(clv), 3) if clv else None}


def benjamini_hochberg(ps: list[float], q: float = FDR_Q) -> list[bool]:
    order = sorted(range(len(ps)), key=lambda i: ps[i])
    m, cutoff = len(ps), -1
    for rank, i in enumerate(order, 1):
        if ps[i] <= q * rank / m:
            cutoff = rank
    passed = [False] * m
    for rank, i in enumerate(order, 1):
        passed[i] = rank <= cutoff
    return passed


def report(rows: list[dict], seed: int = 20261201) -> dict:
    rng = np.random.default_rng(seed)
    segs = segments(rows)
    scored = []
    for key, bets in segs.items():
        if len(bets) >= 20:
            scored.append({"sport": key[0], "market": key[1], "gap": key[2], "state": key[3], "timing": key[4],
                           **score(bets, rng)})
    passed = benjamini_hochberg([s["p"] for s in scored])
    for s, ok in zip(scored, passed):
        s["fdr_pass"] = ok
        s["proven"] = ok and s["bets"] >= MIN_BETS and s["roi_90"][0] > 0
    scored.sort(key=lambda s: (not s["proven"], -s["roi"]))
    days = sorted({r["day"] for r in rows})
    return {"generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "graded_snapshots": len(rows), "games": len({r["event_id"] for r in rows}),
            "days": [days[0], days[-1]] if days else None,
            "rule": {"min_bets": MIN_BETS, "fdr_q": FDR_Q, "bootstrap": BOOTSTRAP,
                     "proven": "FDR-surviving p, at least min_bets, lower 90% ROI bound above zero"},
            "proven": [s for s in scored if s["proven"]], "segments": scored}


def run(root: Path) -> dict:
    rows = [json.loads(line) for p in sorted((root / "graded").glob("*/*.jsonl"))
            for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    out = report(rows)
    (root / "report.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
    return {"graded_snapshots": out["graded_snapshots"], "segments": len(out["segments"]), "proven": len(out["proven"])}
