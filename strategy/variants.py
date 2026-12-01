"""Agent variants for core/edge_board.py (contract in its header).

tight-cap10 (DEEP-2026-11-27): on a tight book (ask - bid <= 0.06) the recorded
estimate is clipped to mid +/- 0.10. Evidence: 30-day tight-book dBrier is
+0.0043 [+0.0011, +0.0074] (scoreboard 2026-11-27, n=1359, 369 events), and
the 116 rows with |est - mid| >= 0.10 carry +5.61 of the +5.78 summed deficit;
rows under 0.10 net to ~0. Held-out paired test on rows settled before that
window: -0.0251 [-0.0525, +0.0024] over 124 events (225 rows).

DEEP-2026-11-28 candidates (development columns only; see the retro (d)):
  tight-cap05     clip to mid +/- 0.05 on tight books (I-20261128-0600-3).
  tight-soft10    keep 25% of the excess beyond mid +/- 0.10 (I-20261128-0600-3).
  stack-spread    logit pool (stack) fitted separately on tight and wide
                  books (I-20261128-0600-1, Satopaa et al. 2014 logit pooling).
  stack-horizon   stack fitted separately for rows under and over 24h to the
                  end date (FLB worsens with horizon, Princeton thesis 2026;
                  I-20261128-0600-2).
  tail-defer      on tight books with mid <= 0.15 or >= 0.85, use the mid
                  (favourite-longshot literature, I-20261128-0600-2).
"""
import math
import re

TIGHT_SPREAD = 0.06
CAP = 0.10


def _tight(row):
    bid, ask = row.get("best_bid_at_record"), row.get("best_ask_at_record")
    return bid is not None and ask is not None and round(ask - bid, 4) <= TIGHT_SPREAD


def fit_none(history):
    return None


def _clip(row, cap, keep=0.0):
    if not _tight(row):
        return None
    mid, est = row["market_prob_at_record"], row["est_prob"]
    lo, hi = mid - cap, mid + cap
    if est > hi:
        return hi + keep * (est - hi)
    if est < lo:
        return lo - keep * (lo - est)
    return est


def predict_tight_cap10(row, _state):
    return _clip(row, CAP)


def predict_tight_cap05(row, _state):
    return _clip(row, 0.05)


def predict_tight_soft10(row, _state):
    return _clip(row, CAP, keep=0.25)


def _logit(p):
    p = min(max(p, 0.005), 0.995)
    return math.log(p / (1 - p))


def _sig(z):
    return 1 / (1 + math.exp(-z))


# DEEP-2026-11-29: stack-spread, stack-horizon and tight-soft10 were removed
# (dropped 11-28 on the development columns; their code is in git history,
# commit before this one). Simplification idea I-20261129-0545-4.

GAP_BANDS = (0.05, 0.10, 0.20)


def _band(gap):
    for i, b in enumerate(GAP_BANDS):
        if gap < b:
            return i
    return len(GAP_BANDS)


def fit_tight_llo(history):
    # Linear-in-log-odds recalibration of the deviation from the mid
    # (Turner et al. 2014): on tight books, fit k per |est - mid| band so that
    # p = sig(logit(mid) + k * (logit(est) - logit(mid))) minimises Brier.
    # Grid search over k in [0, 1.2]; bands with < 30 rows keep k = 1.
    seg = {}
    for h in history:
        if not _tight(h):
            continue
        m, e = h["market_prob_at_record"], h["est_prob"]
        seg.setdefault(_band(abs(e - m)), []).append((_logit(m), _logit(e) - _logit(m),
                                                      float(h["won"])))
    ks = {}
    for b, data in seg.items():
        if len(data) < 30:
            continue
        best = None
        for i in range(13):
            k = i / 10
            loss = sum((_sig(xm + k * dx) - y) ** 2 for xm, dx, y in data)
            if best is None or loss < best[0]:
                best = (loss, k)
        ks[b] = best[1]
    return ks


def predict_tight_llo(row, ks):
    if not _tight(row):
        return None
    m, e = row["market_prob_at_record"], row["est_prob"]
    k = ks.get(_band(abs(e - m)))
    if k is None:
        return None
    return _sig(_logit(m) + k * (_logit(e) - _logit(m)))


VETO_SKIPS = ("outside-view-veto", "yes-side-suspended", "say-the-word-yes-suspended",
              "forecast-only")


def predict_veto_defer(row, _state):
    # Failure log (I-20261129-0545-3): on a tight book, a row the cycle itself
    # vetoed or suspended for betting records the mid.
    if not _tight(row) or row.get("skip_reason") not in VETO_SKIPS:
        return None
    return row["market_prob_at_record"]


def _hours_left(row):
    import datetime as dt
    try:
        e = dt.datetime.fromisoformat((row.get("end_date") or "")[:19])
        t = dt.datetime.fromisoformat((row.get("ts") or "")[:19])
    except ValueError:
        return None
    return (e - t).total_seconds() / 3600


def predict_tight_day_cap05(row, _state):
    # Timing (I-20261129-0545-5): 6-24h before the end on a tight book, clip
    # to mid +/- 0.05; under 6h and over 24h keep tight-cap10.
    h = _hours_left(row)
    if h is not None and 6 <= h < 24:
        return _clip(row, 0.05)
    return _clip(row, CAP)


def predict_tight_near_cap05(row, _state):
    # Horizon (Page and Clemen 2013, I-20261129-0545-2): prices far from
    # expiry carry a favourite-longshot bias, so leave deviations on rows
    # >= 72h out unclipped and clip nearer rows to mid +/- 0.05.
    h = _hours_left(row)
    if h is not None and h >= 72:
        return None
    return _clip(row, 0.05)


def predict_cap10_veto(row, state):
    v = predict_veto_defer(row, state)
    return v if v is not None else _clip(row, CAP)


def predict_tail_defer(row, _state):
    if not _tight(row):
        return None
    mid = row["market_prob_at_record"]
    return mid if (mid <= 0.15 or mid >= 0.85) else None


# DEEP-2026-11-30 candidates (development columns; see the retro (d)).
STRONG = re.compile(r"(official|transcript|confirmed|announced|settled|filed|released|"
                    r"press release|live count|final|already (?:happened|occurred|said))", re.I)


def predict_tight_cap05_strong(row, _state):
    # Signal strength (cognitive imprecision: people under-react to strong
    # signals and over-react to weak ones; I-20261130-0545-1): clip to mid
    # +/- 0.05 unless the note cites a fact in hand, then mid +/- 0.10.
    cap = CAP if STRONG.search(row.get("note") or "") else 0.05
    return _clip(row, cap)


def predict_tight_cap03(row, _state):
    # Own data (I-20261130-0545-6): cap10 -> cap05 gained 0.0003; does a
    # tighter clip keep paying?
    return _clip(row, 0.03)


LOW_EVENT = ("box-office", "ai-model-release", "ipo", "commodities", "gas-price",
             "corporate-exit", "product-release")


def predict_lowevent_mid(row, _state):
    # Failure log (I-20261130-0545-7): on tight books in low-event categories
    # record the mid; elsewhere tight-cap05.
    if _tight(row) and row.get("category") in LOW_EVENT:
        return row["market_prob_at_record"]
    return _clip(row, 0.05)


# DEEP-2026-12-01 candidates (development columns; see the retro (d)).
from datetime import datetime

HALF_LIFE_DAYS = 21.0


def _ts(row):
    return datetime.fromisoformat(row["ts"].replace("Z", "+00:00")).timestamp()


def fit_stack_recent(history):
    # Outside (I-20261201-0545-1; Goude and Yao, MELO, arXiv 2605.06541):
    # the built-in logit pool of mid and estimate, refitted with exponential
    # forgetting (half-life 21 days) so the weights follow Phil's current skill.
    if not history:
        return None
    t_end = max(_ts(h) for h in history)
    data = []
    for h in history:
        w = 0.5 ** ((t_end - _ts(h)) / (HALF_LIFE_DAYS * 86400))
        data.append((_logit(h["market_prob_at_record"]), _logit(h["est_prob"]),
                     float(h["won"]), w))
    a, b = 1.0, 0.0
    for _ in range(25):
        ga = gb = haa = hab = hbb = 0.0
        for xm, xe, y, w in data:
            p = 1 / (1 + math.exp(-(a * xm + b * xe)))
            v = w * p * (1 - p)
            ga += w * (y - p) * xm
            gb += w * (y - p) * xe
            haa += v * xm * xm
            hab += v * xm * xe
            hbb += v * xe * xe
        haa, hbb = haa + 1e-6, hbb + 1e-6
        det = haa * hbb - hab * hab
        da, db = (hbb * ga - hab * gb) / det, (haa * gb - hab * ga) / det
        a, b = a + da, b + db
        if abs(da) + abs(db) < 1e-6:
            break
    return a, b


def predict_stack_recent(row, ab):
    if ab is None:
        return None
    z = ab[0] * _logit(row["market_prob_at_record"]) + ab[1] * _logit(row["est_prob"])
    return 1 / (1 + math.exp(-z))


def predict_mid10_cap05(row, _state):
    # Failure log (I-20261201-0545-3): edge board spread=5-10c is Negative
    # (+0.0125 [+0.0005,+0.0245], 252 rows, 152 events); clip to mid +/- 0.05
    # on books up to 0.10 wide instead of 0.06.
    bid, ask = row.get("best_bid_at_record"), row.get("best_ask_at_record")
    if bid is None or ask is None or round(ask - bid, 4) > 0.10:
        return None
    mid, est = row["market_prob_at_record"], row["est_prob"]
    return min(max(est, mid - 0.05), mid + 0.05)


VARIANTS = {
    "tight-cap10": (fit_none, predict_tight_cap10),
    "tight-cap05": (fit_none, predict_tight_cap05),
    "stack-recent": (fit_stack_recent, predict_stack_recent),
    "mid10-cap05": (fit_none, predict_mid10_cap05),
}
# Reserved checks so far: tight-cap10 SHADOW n=49 events=27 (11-27); tight-cap05 PASS n=148
# events=64 and tail-defer SHADOW n=225 events=100 (11-28); journal/replay/trials.jsonl.
# DEEP-2026-11-29: tight-llo, veto-defer, cap10-veto, tight-near-cap05 dropped on the
# development columns (none beat tight-cap05); tight-day-cap05 ties tight-cap05 and was not
# reserved. Their code stays for the record; only cap10/cap05 replay from now on.
# DEEP-2026-11-30: tight-cap05-strong (-0.0012 vs raw), tight-cap03 (-0.0014, H1 weaker) and
# lowevent-mid (-0.0013) dropped on the development columns: none beats tight-cap05 (-0.0014).
RESERVED = []
