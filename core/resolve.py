#!/usr/bin/env python3
"""Settle open paper positions AND forecasts against official Polymarket resolutions.

PROTECTED CORE — the trading agent must not edit files under core/.

For each open row (bets in journal/ledger.jsonl, stake-free forecasts in
journal/forecasts.jsonl), fetch the market; if it is closed with a decisive
outcome price (>=0.99 for one side), settle won/lost. Polymarket resolves a
market with no applicable outcome 50/50, each token redeeming for $0.50
(docs.polymarket.com/concepts/resolution): once the grace period passes, a
closed market whose settled prices are all 0.50 settles as void and a bet
pays shares x 0.50. A market with no outcome prices at all settles as void
with the stake returned; any other undecided prices leave the row open.
Void forecasts are excluded from scoring.

The fetches can take minutes and hold no lock. The settlements are then applied
by row id to a fresh read of both files under the writers' lock (jsonl_store.py),
so a row that ledger.py or forecast.py added or changed meanwhile survives.

Usage: python3 core/resolve.py
"""
import datetime as dt
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import jsonl_store  # noqa: E402
import pmapi  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
LEDGER = ROOT / "journal" / "ledger.jsonl"
FORECASTS = ROOT / "journal" / "forecasts.jsonl"
VOID_GRACE_HOURS = 48
VOID_PAYOUT_PER_SHARE = 0.50


def load_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def _iso_z(value):
    """Normalise a gamma timestamp ('2026-09-21 06:12:04+00', ISO with Z or an
    offset) to the journal's 'YYYY-MM-DDTHH:MM:SSZ' form. None when unparseable."""
    if not value or not isinstance(value, str):
        return None
    s = value.strip().replace(" ", "T").replace("Z", "+00:00")
    if s[-3:] in ("+00", "-00"):
        s += ":00"
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=dt.timezone.utc)
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def settlement_ts(m, now):
    """The market's own close time, so two runners settling the same row write
    identical rows (2026-09-21: the cloud routine and the operator loop settled
    the same forecast in the same minute, differed only in a wall-clock
    settled_ts, and forecasts.jsonl is deliberately not union-merged, so the
    operator loop's rebase aborted). Falls back to the wall clock when gamma
    carries no close time."""
    return (_iso_z(m.get("closedTime")) or _iso_z(m.get("umaEndDate"))
            or now.strftime("%Y-%m-%dT%H:%M:%SZ"))


def settle_against_market(e, m, now):
    """Settle one open row against a fetched gamma market. Returns True if settled.

    Bet rows (those with "shares") also get pnl_usd; forecast rows don't.
    settled_ts is the market's close time, so the row is identical whichever
    runner settles it. Nothing runner-specific (no wall clock) goes on the
    row: the cycle log already records which tick noticed a settlement, and
    a per-runner field would recreate the merge conflict this avoids.
    """
    if not m.get("closed"):
        return False
    outcomes = json.loads(m.get("outcomes", "[]"))
    prices = [float(p) for p in json.loads(m.get("outcomePrices") or "[]")]
    decisive = {o: p for o, p in zip(outcomes, prices) if p >= 0.99}
    if decisive:
        won = e["outcome"] in decisive
        e["status"] = "won" if won else "lost"
        e["settled_ts"] = settlement_ts(m, now)
        if "shares" in e:
            e["pnl_usd"] = round(e["shares"] - e["stake_usd"], 4) if won else -e["stake_usd"]
        e["outcome_won"] = max(zip(prices, outcomes))[1]
        return True
    # "Market resolves 50/50 - each token redeems for $0.50". Pay that only
    # when the settled prices say so; with no prices at all, return the stake.
    split = bool(prices) and all(p == VOID_PAYOUT_PER_SHARE for p in prices)
    if prices and not split:
        return False
    end = dt.datetime.fromisoformat(e["end_date"].replace("Z", "+00:00"))
    if now - end > dt.timedelta(hours=VOID_GRACE_HOURS):
        e["status"] = "void"
        # Deterministic too: the void boundary is a pure function of end_date.
        e["settled_ts"] = (end + dt.timedelta(hours=VOID_GRACE_HOURS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        if "shares" in e:
            payout = e["shares"] * VOID_PAYOUT_PER_SHARE if split else e["stake_usd"]
            e["pnl_usd"] = round(payout - e["stake_usd"], 4)
        return True
    return False


def main():
    entries = load_jsonl(LEDGER)
    forecasts = load_jsonl(FORECASTS)
    if not entries and not forecasts:
        print("resolve: no ledger yet")
        return
    now = dt.datetime.now(dt.timezone.utc)

    open_rows = [r for r in entries + forecasts if r["status"] == "open"]
    markets = {}
    for market_id in dict.fromkeys(r["market_id"] for r in open_rows):
        try:
            markets[market_id] = pmapi.gamma_market(market_id)
        except RuntimeError as err:
            print(f"resolve: fetch failed for {market_id}: {err}", file=sys.stderr)
    fetched = {r["id"]: markets[r["market_id"]] for r in open_rows
               if r["market_id"] in markets}

    def settle(rows):
        return [r for r in rows if r["status"] == "open" and r["id"] in fetched
                and settle_against_market(r, fetched[r["id"]], now)]

    with jsonl_store.locked(LEDGER):
        entries, forecasts = load_jsonl(LEDGER), load_jsonl(FORECASTS)
        settled, fsettled = settle(entries), settle(forecasts)
        if settled:
            jsonl_store.replace_rows(LEDGER, entries)
        if fsettled:
            jsonl_store.replace_rows(FORECASTS, forecasts)

    for e in settled:
        print(f"{e['status'].upper():5} {e['pnl_usd']:+7.2f}  est={e['est_prob']:.2f} "
              f"mkt={e['entry_price']:.2f}  [{e['category']}] {e['question'][:70]}")
    for r in fsettled:
        # Spell out the side and the Brier delta: WON/LOST is about the recorded
        # outcome token, not about whether the estimate beat the market
        # (proposals DEEP-11-21: a retro read "FCAST LOST" backwards).
        if r["status"] == "void":
            verdict = "void"
        else:
            y = 1 if r["status"] == "won" else 0
            dbrier = (r["est_prob"] - y) ** 2 - (r["market_prob_at_record"] - y) ** 2
            verdict = (f"resolved={r.get('outcome_won', '?')} dBrier={dbrier:+.3f} "
                       f"({'own better' if dbrier < 0 else 'market better' if dbrier > 0 else 'tie'})")
        print(f"FCAST {r['status'].upper():5} {r['outcome']} est={r['est_prob']:.2f} "
              f"mkt={r['market_prob_at_record']:.2f} {verdict}  [{r['category']}] {r['question'][:70]}")
    print(f"resolve: settled {len(settled)} of {sum(1 for e in entries if e['status'] != 'open') + len(settled)} "
          f"({sum(1 for e in entries if e['status'] == 'open')} still open); "
          f"forecasts settled {len(fsettled)} "
          f"({sum(1 for r in forecasts if r['status'] == 'open')} still open)")


if __name__ == "__main__":
    main()
