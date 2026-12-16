#!/usr/bin/env python3
"""Where the primary metric's deficit sits, by deviation size and revision state.

I-20261216-0600-7 (DEEP-2026-12-16). Read-only: splits the rows behind
`core/experiments.py scoreboard`'s primary line (tight books, ask - bid <= 0.06,
settled in the last N days, superseded rows counted) by |est - mid| and by
first-pass / revised / later-superseded, and prints each cell's row count, sum
and mean of dBrier = (est - y)^2 - (mid - y)^2. A diagnostic for the hourly
retro, not a decision tool: decisions quote core tools. On 2026-12-16 it
matched the scoreboard exactly (n=1775, +0.0052) and showed the rows with
|est - mid| >= 0.10 carrying +8.16 of the +9.21 summed deficit.

Usage: python3 strategy/tools/devsplit.py [--days 30]
"""
import argparse
import collections
import datetime as dt
import json
from pathlib import Path

FORECASTS = Path(__file__).resolve().parents[2] / "journal" / "forecasts.jsonl"


def _t(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def _size(dev):
    a = abs(dev)
    if a < 0.005:
        return "0"
    if a < 0.03:
        return "<.03"
    if a < 0.05:
        return "<.05"
    if a < 0.10:
        return "<.10"
    return ">=.10"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=float, default=30)
    args = ap.parse_args()
    cut = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=args.days)
    cells = {"size": collections.defaultdict(list), "state": collections.defaultdict(list)}
    total = []
    for line in FORECASTS.read_text().splitlines():
        r = json.loads(line)
        if r.get("status") not in ("won", "lost") or not r.get("settled_ts"):
            continue
        if _t(r["settled_ts"]) < cut:
            continue
        try:
            bid = float(r["best_bid_at_record"])
            ask = float(r["best_ask_at_record"])
            est = float(r["est_prob"])
        except (KeyError, TypeError, ValueError):
            continue
        if ask - bid > 0.06 + 1e-9 or ask <= 0:
            continue
        mid = (ask + bid) / 2
        y = 1.0 if r["status"] == "won" else 0.0
        d = (est - y) ** 2 - (mid - y) ** 2
        total.append(d)
        cells["size"][_size(est - mid)].append(d)
        state = ("revision" if r.get("supersedes") else "first-pass") + (
            ", later superseded" if r.get("superseded_by") else "")
        cells["state"][state].append(d)
    if not total:
        print("devsplit: no rows")
        return
    print(f"devsplit: {len(total)} tight-book rows settled in {args.days:g}d, "
          f"sum {sum(total):+.3f}, mean {sum(total) / len(total):+.4f}")
    for name, g in cells.items():
        print(f"by {name}:")
        for k, v in sorted(g.items()):
            print(f"  {k:30s} n={len(v):5d} sum={sum(v):+.3f} mean={sum(v) / len(v):+.4f}")


if __name__ == "__main__":
    main()
