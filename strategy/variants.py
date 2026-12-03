"""Agent variants for core/edge_board.py (contract in its header).

tight-cap10 (DEEP-2026-11-27; variant removed 12-03, I-20261203-0600-5, because
mid10-cap05 supersedes it - the live rule E-2026-11-28-a is graded on its tags,
not on this file; code in git history): on a tight book (ask - bid <= 0.06) the recorded
estimate is clipped to mid +/- 0.10. Evidence: 30-day tight-book dBrier is
+0.0043 [+0.0011, +0.0074] (scoreboard 2026-11-27, n=1359, 369 events), and
the 116 rows with |est - mid| >= 0.10 carry +5.61 of the +5.78 summed deficit;
rows under 0.10 net to ~0. Held-out paired test on rows settled before that
window: -0.0251 [-0.0525, +0.0024] over 124 events (225 rows). The rule slot
test is E-2026-11-28-a.

tight-cap05 (DEEP-2026-11-28): clip to mid +/- 0.05 on tight books; reserved
PASS n=148 events=64 (11-28). Removed 12-02 (I-20261202-0545-5): on tight books
it is exactly mid10-cap05, which supersedes it; code in git history.

mid10-cap05 (DEEP-2026-12-01, I-20261201-0545-3): clip to mid +/- 0.05 on
books up to 0.10 wide (tight-cap05 plus the 0.06-0.10 books; edge board
spread=5-10c Negative +0.0125 [+0.0005,+0.0245]). Development vs raw -0.0025
[-0.0044,-0.0007], H1 -0.0026, H2 -0.0034; reserved check PASS n=197
events=78 (12-01). Forward test E-2026-12-01-a (variant_forward:mid10-cap05):
predict_mid10_cap05 and its VARIANTS entry are that experiment's lever and stay
as committed until it closes.

Dropped candidates leave this file the same day; their code is in git history
(tight-soft10, stack-spread, stack-horizon, tail-defer: 11-28; tight-llo,
veto-defer, cap10-veto, tight-near-cap05, tight-day-cap05: 11-29;
tight-cap05-strong, tight-cap03, lowevent-mid: 11-30; stack-recent: 12-01,
commit b24b7c9d; mid10-uncert, mid10-asym, mid10-asymr, mid10-news,
mid10-news-unc: 12-02, replayed then removed before the DEEP-2026-12-02 commit;
mid10-hz, mid10-sport6h, mid10-stwhalf, mid10-thinraw, mid10-6to24c02,
mid10-6to72, mid10-0to24: 12-03, same).

mid10-6to24 (DEEP-2026-12-03, I-20261203-0600-4): mid10-cap05, but books up to
0.10 wide recorded 6-24h before the end go to the mid (edge board hours=6-24h
is the worst hours cell, +0.0041 [-0.0017,+0.0100]). Development vs raw
-0.0027 [-0.0048,-0.0007] vs mid10-cap05 -0.0021; H1 -0.0026 (no gain), H2
-0.0045. Held for a reserved check when the weekly budget frees (5/5 on 12-03).
"""

def fit_none(history):
    return None


def predict_mid10_cap05(row, _state):
    # Failure log (I-20261201-0545-3): edge board spread=5-10c is Negative
    # (+0.0125 [+0.0005,+0.0245], 252 rows, 152 events); clip to mid +/- 0.05
    # on books up to 0.10 wide instead of 0.06.
    bid, ask = row.get("best_bid_at_record"), row.get("best_ask_at_record")
    if bid is None or ask is None or round(ask - bid, 4) > 0.10:
        return None
    mid, est = row["market_prob_at_record"], row["est_prob"]
    return min(max(est, mid - 0.05), mid + 0.05)


def _hours_to_end(row):
    from datetime import datetime
    try:
        parse = lambda t: datetime.fromisoformat(t.replace("Z", "+00:00"))
        return (parse(row["end_date"]) - parse(row["ts"])).total_seconds() / 3600
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def predict_mid10_6to24(row, _state):
    hours = _hours_to_end(row)
    bid, ask = row.get("best_bid_at_record"), row.get("best_ask_at_record")
    if (hours is not None and 6 <= hours < 24 and bid is not None and ask is not None
            and round(ask - bid, 4) <= 0.10):
        return row["market_prob_at_record"]
    return predict_mid10_cap05(row, _state)


VARIANTS = {
    "mid10-cap05": (fit_none, predict_mid10_cap05),
    "mid10-6to24": (fit_none, predict_mid10_6to24),
}
# Reserved checks: tight-cap10 SHADOW n=49 events=27 (11-27); tight-cap05 PASS n=148
# events=64 and tail-defer SHADOW n=225 events=100 (11-28); mid10-cap05 PASS n=197
# events=78 (12-01); mid10-news-unc SHADOW n=320 events=106 (12-02);
# journal/replay/trials.jsonl.
RESERVED = []
