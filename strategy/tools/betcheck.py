#!/usr/bin/env python3
"""Pre-bet gate check - AGENT-EDITABLE (strategy/tools/). Read-only.

Added DEEP-2026-12-06 (I-20261206-0600-7). Paper bet c49d1a168196
(2026-12-06 04:16Z, NVDA 10-Q, No @0.3205) bought a token inside the
Live-rules bet-price dead zone (0.20 <= price < 0.45, DEEP-2026-12-04) one
cycle-day after the rule was enacted: the rule lives in a 7,600-line
playbook and nothing checks it mechanically. Run this before every
`core/` bet placement and paste its line into the cycle log:

  python3 strategy/tools/betcheck.py --price 0.3205 --est 0.62 --bid 0.28 --ask 0.32

--price  the fill price of the token you would buy (the ask of that side)
--est    your probability that THAT token pays (for a No bet: 1 - est_yes)
--bid/--ask  the book of that token at record
--devig  pass when the estimate is a bookmaker devig (min_edge_book_devig)
--token  the outcome token id: fetch the LIVE book (strategy/tools/quote.py)
         and check the live best ask/bid instead of --price/--bid/--ask.
         Added DEEP-2026-12-24 (I-20261223-2015-3): 1d1d2c994721 was checked
         at a rounded ask .78 (edge .04) and filled at .782 (edge .038 <
         min_edge); 1a55411c05ef passed betcheck on gamma's bestBid/bestAsk (spread .025) and filled
         with best bid .70 (spread .119 > max_spread). Use --token as the last
         command before core/ledger.py place.

Exits 1 and prints FAIL with every breached gate; exits 0 with OK.
Thresholds come from strategy/risk.json; the dead zone from the playbook
Live rules (and strategy/policy.py rule 4).
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEAD_ZONE = (0.20, 0.45)


def live_book(token):
    sys.path.insert(0, str(ROOT / "strategy" / "tools"))
    import quote
    url = quote.BOOK_URL.format(token)
    try:
        req = quote.urllib.request.Request(url, headers=quote.HEADERS)
        with quote.urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)
    except Exception:
        return quote.fetch_curl(url)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--price", type=float)
    ap.add_argument("--est", type=float, required=True)
    ap.add_argument("--bid", type=float)
    ap.add_argument("--ask", type=float)
    ap.add_argument("--devig", action="store_true")
    ap.add_argument("--token", help="token id: check the live book instead")
    a = ap.parse_args()
    live = ""
    if a.token:
        try:
            book = live_book(a.token)
        except Exception as e:
            print(f"betcheck FAIL: no live book ({e})")
            return 1
        asks = sorted(float(x["price"]) for x in book.get("asks", []))
        bids = sorted((float(x["price"]) for x in book.get("bids", [])), reverse=True)
        if not asks or not bids:
            print("betcheck FAIL: live book has no ask or no bid")
            return 1
        a.price, a.ask, a.bid = asks[0], asks[0], bids[0]
        live = " (live book)"
    elif a.price is None or a.bid is None or a.ask is None:
        ap.error("give --token, or all of --price --bid --ask")
    risk = json.loads((ROOT / "strategy" / "risk.json").read_text())
    edge = a.est - a.price
    spread = round(a.ask - a.bid, 4)
    floor = risk["min_edge_book_devig"] if a.devig else risk["min_edge"]
    fails = []
    if DEAD_ZONE[0] <= a.price < DEAD_ZONE[1]:
        fails.append(f"dead-zone: price {a.price:.4f} in [{DEAD_ZONE[0]}, {DEAD_ZONE[1]})")
    if edge < floor:
        fails.append(f"min_edge: edge {edge:.4f} < {floor}")
    if spread > risk["max_spread"] and edge < risk["min_edge_wide_book"]:
        fails.append(f"wide-book: spread {spread:.4f} > {risk['max_spread']} needs edge >= {risk['min_edge_wide_book']}")
    if fails:
        print("betcheck FAIL: " + "; ".join(fails))
        return 1
    print(f"betcheck OK: price {a.price:.4f} edge {edge:.4f} spread {spread:.4f}{live}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
