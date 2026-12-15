"""Touch-family shading rule: the probability to record from touch.py's raw output.

estimate(raw, mid, row) -> float in [0, 1]
  raw  touch.py's p_touch at the measured vol
  mid  the market's mid (displayed price) at forecast time
  row  {"spot", "barrier", "days", "ann_vol"}: the touch.py inputs, nothing more

`touch.py --mid <m>` prints this as p_rule. core/touch_replay.py (protected)
scores this file and touch.py against every resolved crypto touch market of
the last 90 days; CYCLE.md step 3 makes its PASS the bar for editing either.
The replay refuses a rule that uses anything but its arguments and `math`.

Current rule: DEEP-2026-12-15 (I-20261215-0600-6), symmetric half shade: record
the mid plus half the gap to the raw output on either side of the mid. The
DEEP-2026-10-16 rule shaded only above the mid and recorded raw at or below it;
those 1652 replay rows scored +0.0092 vs the mid. touch-replay PASS: candidate -
current -0.0048 (95% -0.0074 to -0.0025), 1652 changed rows on 283 paths, holdout
-0.0106, 3 of 4 folds at or below zero (90 days to 2026-12-15). A 0.25 shade above
the mid (I-20261215-0600-4) FAILED the same day: -0.0007 (-0.0017 to +0.0002).
"""


def estimate(raw, mid, row):
    return mid + 0.5 * (raw - mid)
