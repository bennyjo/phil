#!/usr/bin/env python3
"""Offline tests for the stale-repeat down-rank in core/screen.py collect.

PROTECTED CORE - the trading agent must not edit files under core/.

Experiment E-2026-11-28-b: collect escalates fresh rows first and stale
repeats (a forecast under stale_repeat_hours old whose mid moved less than
stale_repeat_max_mid_move) after them, and writes stale_down_ranked into the
funnel row. The unit tests drive the helpers in-process; the end-to-end test
runs prepare and collect through the real CLI in a temporary copy, so the
real journal, funnel and filters file are never touched. CI runs it on every
push.

Usage: python3 core/test_screen_stale.py
"""
import contextlib
import datetime as dt
import importlib.util
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
COPIED = ("core/screen.py", "core/funnel.py", "core/jsonl_store.py", "config/protected.json",
          "strategy/screener-prompt.md", "strategy/screener-strata.json",
          "strategy/screener-filters.json")
NOW = dt.datetime(2026, 11, 30, 12, 0, tzinfo=dt.timezone.utc)


def load_screen():
    spec = importlib.util.spec_from_file_location("screen", REPO / "core" / "screen.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def iso(when):
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def forecast(fid, market_id, hours_ago, bid=None, ask=None, prob=None,
             outcome="Yes", now=NOW):
    row = {"id": fid, "ts": iso(now - dt.timedelta(hours=hours_ago)),
           "market_id": market_id, "outcome": outcome, "est_prob": 0.5}
    if bid is not None:
        row["best_bid_at_record"] = bid
    if ask is not None:
        row["best_ask_at_record"] = ask
    if prob is not None:
        row["market_prob_at_record"] = prob
    return row


def ranked_row(market_id, divergence, yes_mid):
    return {"market_id": market_id, "divergence": divergence,
            "mids": {"Yes": yes_mid, "No": round(1 - yes_mid, 4)}}


class Helpers(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp(prefix="phil-stale-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.screen = load_screen()
        self.screen.FILTERS_FILE = self.tmp / "screener-filters.json"
        self.screen.FORECASTS_FILE = self.tmp / "forecasts.jsonl"

    def spec_with(self, text):
        self.screen.FILTERS_FILE.write_text(text)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            spec = self.screen.stale_repeat_spec()
        return spec, err.getvalue()

    def write_forecasts(self, rows):
        self.screen.FORECASTS_FILE.write_text(
            "".join(json.dumps(r) + "\n" for r in rows) + "not json\n")

    def test_shipped_filters_file_sets_48h_and_003(self):
        self.screen.FILTERS_FILE = REPO / "strategy" / "screener-filters.json"
        self.assertEqual(self.screen.stale_repeat_spec(),
                         {"stale_repeat_hours": 48.0,
                          "stale_repeat_max_mid_move": 0.03})

    def test_spec_reads_overrides(self):
        spec, err = self.spec_with('{"stale_repeat_hours": 24, '
                                   '"stale_repeat_max_mid_move": 0.05}')
        self.assertEqual(spec, {"stale_repeat_hours": 24.0,
                                "stale_repeat_max_mid_move": 0.05})
        self.assertEqual(err, "")

    def test_bad_values_keep_the_defaults_loudly(self):
        spec, err = self.spec_with('{"stale_repeat_hours": "48", '
                                   '"stale_repeat_max_mid_move": 1.5}')
        self.assertEqual(spec, self.screen.STALE_REPEAT_DEFAULTS)
        self.assertIn("stale_repeat_hours = '48'", err)
        self.assertIn("stale_repeat_max_mid_move = 1.5", err)
        spec, err = self.spec_with('{"stale_repeat_hours": true, '
                                   '"stale_repeat_max_mid_move": -0.01}')
        self.assertEqual(spec, self.screen.STALE_REPEAT_DEFAULTS)
        self.assertEqual(err.count("keeping"), 2)

    def test_unusable_file_keeps_the_defaults_loudly(self):
        spec, err = self.spec_with("[1, 2]")
        self.assertEqual(spec, self.screen.STALE_REPEAT_DEFAULTS)
        self.assertIn("unusable", err)

    def test_recent_forecasts_keeps_the_newest_inside_the_window(self):
        self.write_forecasts([
            forecast("old", "1", 50, bid=0.3, ask=0.3),
            forecast("a", "2", 30, bid=0.3, ask=0.3),
            forecast("b", "2", 5, bid=0.4, ask=0.4),
            forecast("c", "2", 10, bid=0.5, ask=0.5),
            forecast("future", "3", -1, bid=0.3, ask=0.3),
        ])
        recent = self.screen.recent_forecasts(NOW, 48)
        self.assertEqual(sorted(recent), ["2"])
        age, row = recent["2"]
        self.assertEqual(row["id"], "b")
        self.assertAlmostEqual(age, 5.0)
        self.assertEqual(self.screen.recent_forecasts(NOW, 0), {})

    def test_no_forecast_file_means_no_stale_rows(self):
        self.assertEqual(self.screen.recent_forecasts(NOW, 48), {})

    def test_recorded_mid_falls_back_to_market_prob(self):
        mid = self.screen.recorded_mid
        self.assertAlmostEqual(mid({"best_bid_at_record": 0.6,
                                    "best_ask_at_record": 0.62,
                                    "market_prob_at_record": 0.9}), 0.61)
        self.assertEqual(mid({"best_bid_at_record": 0.6,
                              "market_prob_at_record": 0.7}), 0.7)
        self.assertIsNone(mid({"best_bid_at_record": None}))

    def test_stale_repeat_rule(self):
        stale = self.screen.stale_repeat
        fc = forecast("f1", "9", 12, bid=0.40, ask=0.42)  # recorded mid 0.41
        tag = stale(ranked_row("9", 0.3, 0.43), (12.04, fc), 0.03)
        self.assertEqual(tag, {"forecast_id": "f1", "age_h": 12.0,
                               "outcome": "Yes", "mid_at_record": 0.41,
                               "mid_move": 0.02})
        # A move of exactly 0.03 is not under 0.03: the row is fresh.
        self.assertIsNone(stale(ranked_row("9", 0.3, 0.44), (12, fc), 0.03))
        self.assertIsNone(stale(ranked_row("9", 0.3, 0.41), None, 0.03))
        # The forecast's outcome is compared, not always Yes.
        fc_no = forecast("f2", "9", 3, bid=0.57, ask=0.59, outcome="No")
        self.assertIsNotNone(stale(ranked_row("9", 0.3, 0.42), (3, fc_no), 0.03))
        # An outcome the row has no mid for counts as fresh.
        fc_odd = forecast("f3", "9", 3, prob=0.4, outcome="Maybe")
        self.assertIsNone(stale(ranked_row("9", 0.3, 0.4), (3, fc_odd), 0.03))
        # 0 turns the rule off.
        self.assertIsNone(stale(ranked_row("9", 0.3, 0.41), (12, fc), 0.0))

    def test_escalation_puts_fresh_first_and_counts_the_top_n(self):
        ranked = [ranked_row("1", 0.6, 0.30), ranked_row("2", 0.5, 0.30),
                  ranked_row("3", 0.4, 0.30), ranked_row("4", 0.3, 0.30),
                  ranked_row("5", 0.2, 0.30)]
        recent = {"1": (2, forecast("f1", "1", 2, bid=0.29, ask=0.31)),
                  "3": (2, forecast("f3", "3", 2, prob=0.31)),
                  "5": (2, forecast("f5", "5", 2, prob=0.30))}
        top, down = self.screen.escalation(ranked, recent, 0.03, 3)
        self.assertEqual([r["market_id"] for r in top], ["2", "4", "1"])
        self.assertEqual(down, 2, "1 and 3 sat in the divergence top 3")
        self.assertEqual(top[2]["stale_repeat"]["forecast_id"], "f1")
        self.assertNotIn("stale_repeat", ranked[0], "logged rows stay as logged")
        top, down = self.screen.escalation(ranked, recent, 0.03, 10)
        self.assertEqual([r["market_id"] for r in top], ["2", "4", "1", "3", "5"])
        self.assertEqual(down, 3)
        top, down = self.screen.escalation(ranked, {}, 0.03, 3)
        self.assertEqual([r["market_id"] for r in top], ["1", "2", "3"])
        self.assertEqual(down, 0)


class CollectEndToEnd(unittest.TestCase):
    """prepare, answered batches and collect through the real CLI."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="phil-stale-e2e-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        for rel in COPIED:
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(REPO / rel, self.root / rel)
        self.funnel = self.root / "strategy" / "funnel.jsonl"
        self.funnel.write_text("")
        now = dt.datetime.now(dt.timezone.utc)
        end = iso(now + dt.timedelta(days=5))
        cands = [{"market_id": str(2000 + i), "question": f"Will event {i} happen?",
                  "end_date": end, "outcomes": ["Yes", "No"],
                  "outcome_prices": [0.3, 0.7], "volume_24h": 100.0 * i,
                  "liquidity": 1000.0 * i, "description": "test market",
                  "query": "test"} for i in range(1, 5)]
        self.cands = self.root / "candidates.jsonl"
        self.cands.write_text("".join(json.dumps(c) + "\n" for c in cands))
        # 2001 was forecast 2h ago at the same mid: a stale repeat.
        # 2002 was forecast 2h ago, but the mid has moved 0.10 since: fresh.
        # 2003 was forecast 50h ago: outside the 48h window, fresh.
        forecasts = [forecast("f2001", "2001", 2, bid=0.29, ask=0.31, now=now),
                     forecast("f2002", "2002", 2, bid=0.39, ask=0.41, now=now),
                     forecast("f2003", "2003", 50, bid=0.29, ask=0.31, now=now)]
        journal = self.root / "journal"
        journal.mkdir(exist_ok=True)
        (journal / "forecasts.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in forecasts))
        self.env = dict(os.environ, PHIL_RUNNER="test")
        self.env.pop("PHIL_PUSH_BY_LOOP", None)

    def run_core(self, *args, ok=True):
        proc = subprocess.run([sys.executable, *args], cwd=self.root, env=self.env,
                              capture_output=True, text=True, timeout=60)
        if ok:
            self.assertEqual(proc.returncode, 0, proc.stderr)
        return proc

    def screen_cycle(self, top_n):
        proc = self.run_core("core/screen.py", "prepare", "--file", str(self.cands),
                             "--batch-size", "2")
        header = json.loads(proc.stdout)
        work = self.root / header["work_dir"]
        # Divergence falls with the market id: 2001 0.6, 2002 0.5, 2003 0.4, 2004 0.3.
        yes = {"2001": 0.9, "2002": 0.8, "2003": 0.7, "2004": 0.6}
        for b in header["batches"]:
            batch = json.loads((work / b["batch_file"]).read_text())
            out = [{"market_id": m["market_id"],
                    "prob": {"Yes": yes[m["market_id"]],
                             "No": round(1 - yes[m["market_id"]], 4)},
                    "confidence": "low", "reason": "test"} for m in batch["markets"]]
            (work / b["out_file"]).write_text(json.dumps(out))
        proc = self.run_core("core/screen.py", "collect", "--dir", str(work),
                             "--top-n", str(top_n))
        printed = [json.loads(line) for line in proc.stdout.splitlines()]
        row = [json.loads(line) for line in self.funnel.read_text().splitlines()
               if line.strip()][-1]
        return printed, row, proc.stderr

    def test_stale_repeat_moves_behind_fresh_rows(self):
        printed, row, err = self.screen_cycle(top_n=2)
        self.assertEqual([r["market_id"] for r in printed], ["2002", "2003"])
        self.assertTrue(all("stale_repeat" not in r for r in printed))
        self.assertEqual(row["escalated"], 2)
        self.assertEqual(row["stale_down_ranked"], 1)
        self.assertIn("stale_down_ranked: 1", row["screener"])
        self.assertIn("stale_down_ranked 1", err)
        logged = [json.loads(line) for path in
                  sorted((self.root / "journal" / "screener").glob("*.jsonl"))
                  for line in path.read_text().splitlines()]
        self.assertEqual(len(logged), 4, "the screener log keeps every row")
        self.assertTrue(all("stale_repeat" not in r for r in logged))

    def test_stale_row_that_makes_the_cut_carries_its_field(self):
        printed, row, _err = self.screen_cycle(top_n=4)
        self.assertEqual([r["market_id"] for r in printed],
                         ["2002", "2003", "2004", "2001"])
        tag = printed[-1]["stale_repeat"]
        self.assertEqual(tag["forecast_id"], "f2001")
        self.assertEqual(tag["mid_at_record"], 0.3)
        self.assertEqual(tag["mid_move"], 0.0)
        self.assertEqual(row["stale_down_ranked"], 1)

    def test_zero_window_turns_the_down_rank_off(self):
        path = self.root / "strategy" / "screener-filters.json"
        filters = json.loads(path.read_text())
        filters["stale_repeat_hours"] = 0
        path.write_text(json.dumps(filters))
        printed, row, _err = self.screen_cycle(top_n=2)
        self.assertEqual([r["market_id"] for r in printed], ["2001", "2002"])
        self.assertEqual(row["stale_down_ranked"], 0)

    def test_agent_merge_cannot_write_stale_down_ranked(self):
        _printed, row, _err = self.screen_cycle(top_n=2)
        proc = self.run_core("core/funnel.py", "merge", "--cycle", row["cycle"],
                             "--json", '{"stale_down_ranked": 0}', ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("core-owned", proc.stderr)


if __name__ == "__main__":
    unittest.main()
