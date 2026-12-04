#!/usr/bin/env python3
"""Tests for core/experiments.py (offline, temporary git repos).

PROTECTED CORE - the trading agent must not edit files under core/.

Covers propose (the computed baseline), grade (COLLECTING, KEEP, DOUBLE DOWN,
ROLL BACK, INCONCLUSIVE, BLOCKED; n and days windows; the as-of cutoff;
secondary-metric clauses), status, the check_ledger rules core/validate.py
enforces, and core/score.py --since.

Usage: python3 core/test_experiments.py [-v]
"""
import contextlib
import datetime as dt
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import experiments as E  # noqa: E402
import score  # noqa: E402

T0 = dt.datetime(2026, 11, 1, tzinfo=dt.timezone.utc)
COMMIT_AT = T0 + dt.timedelta(days=1)          # 2026-11-02T00:00:00Z
H = dt.timedelta(hours=1)
MIN = dt.timedelta(minutes=1)
RISK = {"default_stake_usd": 5.0, "min_edge": 0.04, "max_spread": 0.06}


def iso(t):
    return E.iso(t)


class Repo:
    """A throwaway repo with Phil's layout and a controllable clock."""

    def __init__(self, tmp):
        self.root = pathlib.Path(tmp)
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "test@example.invalid")
        self.git("config", "user.name", "test")
        self.fulls, self.forecasts, self.ledger = [], [], []
        self.commit({"strategy/playbook.md": "# playbook\n" + "line\n" * 9,
                     "strategy/risk.json": json.dumps(RISK),
                     "strategy/policy.py": "def decide(row, state=None):\n"
                                           "    return {'side': 'yes', 'stake_usd': 1}\n",
                     "core/placeholder.py": "",
                     "journal/.keep": ""},
                    "operator: init", T0 - 10 * H)

    def git(self, *args, when=None):
        env = dict(os.environ)
        if when is not None:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = iso(when)
        return subprocess.run(["git", "-C", str(self.root), *args], env=env,
                              check=True, capture_output=True, text=True).stdout.strip()

    def write(self, rel, text):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def commit(self, files, msg, when):
        for rel, text in files.items():
            self.write(rel, text)
        self.git("add", "--", *files)
        self.git("commit", "-q", "-m", msg, when=when)
        return self.git("rev-parse", "HEAD")

    def full(self, when, n_rows, category="cat"):
        self.fulls.append({"cycle": iso(when), "tick_type": "FULL",
                           "researched": [{"forecast_id": f"f{when:%d%H}{i}",
                                           "category": category}
                                          for i in range(n_rows)]})
        self.write("strategy/funnel.jsonl",
                   "".join(json.dumps(r) + "\n" for r in self.fulls))

    def forecast(self, rid, when, settled_at, won, est=0.6, mid=0.5,
                 category="cat", rule=None, spread=0.02):
        row = {"id": rid, "ts": iso(when), "market_id": rid, "question": "q?",
               "outcome": "Yes", "token_id": "t", "est_prob": est,
               "market_prob_at_record": mid,
               "best_bid_at_record": round(mid - spread / 2, 4),
               "best_ask_at_record": round(mid + spread / 2, 4),
               "liquidity_at_record": 100000.0, "category": category,
               "skip_reason": "no-edge", "end_date": iso(settled_at),
               "status": "won" if won else "lost", "settled_ts": iso(settled_at)}
        if rule:
            row.update(rule=rule, raw_prob=mid, rule_prob=est)
        self.forecasts.append(row)
        self.write("journal/forecasts.jsonl",
                   "".join(json.dumps(r) + "\n" for r in self.forecasts))

    def ledger_rows(self, rows):
        self.write(E.LEDGER_REL, "".join(json.dumps(r) + "\n" for r in rows))


def open_row(rid, sha, baseline, metric="rows_per_full", window=None,
             keep_if=">= 6.5", rollback_if="< 3", lever=None, prior=None,
             asof=COMMIT_AT + 2 * H, ts=COMMIT_AT + 2 * H):
    return {"event": "open", "id": rid, "ts": iso(ts),
            "hypothesis": "more rows per FULL", "commit": sha,
            "lever": lever or ["strategy/playbook.md#floor"],
            "metric": metric, "window": window or {"n": 4},
            "baseline": baseline, "baseline_asof": iso(asof),
            "keep_if": keep_if, "rollback_if": rollback_if,
            "prior": prior or [], "blocked_by_core": None}


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.r = Repo(self._tmp.name)
        # Baseline: four FULLs before the commit with 4, 6, 4, 6 rows (mean 5).
        for i, n in enumerate((4, 6, 4, 6)):
            self.r.full(COMMIT_AT - (8 - 2 * i) * H, n)
        self.r.commit({"strategy/funnel.jsonl":
                       (self.r.root / "strategy/funnel.jsonl").read_text()},
                      "cycle: baseline", COMMIT_AT - H)
        self.sha = self.r.commit({"strategy/playbook.md": "# playbook\nnew rule\n"},
                                 "experiment: E-1 more rows", COMMIT_AT)

    def tearDown(self):
        self._tmp.cleanup()

    def forward(self, counts, start=1):
        for i, n in enumerate(counts):
            self.r.full(COMMIT_AT + (start + 2 * i) * H, n)

    def grade(self, row, asof=COMMIT_AT + 3 * E.DAY):
        return E.grade_one(self.r.root, row, asof)


class ProposeTest(Base):
    def test_baseline_is_the_window_before_the_commit(self):
        self.forward([100])  # after the commit: never in the baseline
        out = E.propose(self.r.root, "rows_per_full", {"n": 4}, self.sha,
                        COMMIT_AT + 5 * H)
        self.assertEqual(out["baseline"], 5.0)
        self.assertEqual(out["baseline_n"], 4)
        self.assertEqual(out["commit"], self.sha)
        self.assertEqual(out["baseline_asof"], iso(COMMIT_AT + 5 * H))

    def test_n_window_takes_the_last_k_units(self):
        out = E.propose(self.r.root, "rows_per_full", {"n": 2}, self.sha,
                        COMMIT_AT)
        self.assertEqual(out["baseline"], 5.0)  # 4 and 6
        out = E.propose(self.r.root, "min_rows_per_full", {"n": 4}, self.sha,
                        COMMIT_AT)
        self.assertEqual(out["baseline"], 4.0)

    def test_days_window_rate(self):
        out = E.propose(self.r.root, "fulls_per_day", {"days": 1}, self.sha,
                        COMMIT_AT)
        self.assertEqual(out["baseline"], 4.0)

    def test_asof_hides_rows_not_yet_known(self):
        out = E.propose(self.r.root, "rows_per_full", {"n": 4}, self.sha,
                        COMMIT_AT - 5 * H)  # only the first two FULLs exist
        self.assertEqual(out["baseline"], 5.0)
        self.assertEqual(out["baseline_n"], 2)

    def test_refusals(self):
        with self.assertRaisesRegex(ValueError, "not in the catalog"):
            E.propose(self.r.root, "vibes", {"n": 4}, self.sha, COMMIT_AT)
        with self.assertRaisesRegex(ValueError, "does not resolve"):
            E.propose(self.r.root, "rows_per_full", {"n": 4}, "deadbeef", COMMIT_AT)
        with self.assertRaisesRegex(ValueError, "days window only"):
            E.propose(self.r.root, "fulls_per_day", {"n": 4}, self.sha, COMMIT_AT)
        with self.assertRaisesRegex(ValueError, "no baseline"):
            E.propose(self.r.root, "tight_dbrier", {"days": 1}, self.sha, COMMIT_AT)

    def test_null_baseline_for_a_new_paired_metric(self):
        # A rule slug never tagged before the commit: no data, baseline null.
        out = E.propose(self.r.root, "rule_verdict:new-rule", {"n": 20},
                        self.sha, COMMIT_AT + 5 * H)
        self.assertIsNone(out["baseline"])
        self.assertEqual(out["baseline_n"], 0)
        # A slug with rows before the commit still gets its number.
        self.r.forecast("old", COMMIT_AT - 3 * H, COMMIT_AT - 2 * H, won=True,
                        rule="old-rule")
        out = E.propose(self.r.root, "rule_verdict:old-rule", {"n": 20},
                        self.sha, COMMIT_AT + 5 * H)
        self.assertAlmostEqual(out["baseline"], -0.09)

    def test_power_of_a_count_metric(self):
        # Baseline FULLs 4, 6, 4, 6: sd 1.1547, se 0.5774. A numeric baseline
        # compares two windows, so the detectable effect is 2.8 * sqrt(2) * se.
        out = E.propose(self.r.root, "rows_per_full", {"n": 4}, self.sha, COMMIT_AT)
        self.assertAlmostEqual(out["mde"], 2.8 * 2 ** 0.5 * (4 / 3) ** 0.5 / 2, places=4)
        self.assertIsNone(out["baseline_events"])
        self.assertIn("smallest effect this window detects at 80% power: 2.2862; "
                      "set keep_if at least that far from 5", E.power_note(out))

    def test_power_of_a_rule_counts_events(self):
        # Four events before the commit: three wins (-0.09) and a loss (+0.11).
        for i in range(4):
            self.r.forecast(f"o{i}", COMMIT_AT - (9 - i) * H, COMMIT_AT - (8 - i) * H,
                            won=i != 0, rule="knife", category=f"c{i}")
        out = E.propose(self.r.root, "rule_verdict:knife", {"n": 20}, self.sha,
                        COMMIT_AT)
        self.assertAlmostEqual(out["baseline"], -0.04)
        self.assertEqual(out["baseline_events"], 4)
        # Clustered se: sqrt(4/3 * (0.15^2 + 3 * 0.05^2)) / 4 = 0.05.
        self.assertAlmostEqual(out["mde"], 2.8 * 2 ** 0.5 * 0.05, places=4)
        self.assertIn("held 4 events, and grade gives no verdict below 10",
                      E.power_note(out))

    def test_no_history_no_power(self):
        out = E.propose(self.r.root, "rule_verdict:new-rule", {"n": 20}, self.sha,
                        COMMIT_AT)
        self.assertEqual((out["mde"], out["baseline_events"]), (None, 0))
        self.assertIn("no standard error from history", E.power_note(out))


class ScoreboardTest(Base):
    ASOF = COMMIT_AT + 5 * E.DAY

    def setUp(self):
        super().setUp()
        start = self.ASOF - 3 * E.DAY
        for i in range(10):  # ten tight events, each -0.09 against the price
            self.r.forecast(f"p{i}", start + i * H, start + E.DAY + i * H, won=True,
                            category=f"c{i}")
        self.r.forecast("wide", start, start + E.DAY, won=False, spread=0.2)
        # A revised row still counts: a revision on later news must not drop it.
        self.r.forecast("rev", start, start + E.DAY, won=True, est=0.5, category="cr")
        self.r.forecasts[-1]["superseded_by"] = "p0"
        self.r.write("journal/forecasts.jsonl",
                     "".join(json.dumps(r) + "\n" for r in self.r.forecasts))
        self.r.forecast("old", self.ASOF - 41 * E.DAY, self.ASOF - 40 * E.DAY,
                        won=False)

    def test_primary_guards_and_since(self):
        self.r.write("journal/replay/trials.jsonl", "".join(json.dumps(t) + "\n" for t in [
            {"ts": iso(self.ASOF - 2 * E.DAY), "variant": "a", "code": "1",
             "reserved": "checked"},
            {"ts": iso(self.ASOF - 9 * E.DAY), "variant": "b", "code": "2",
             "reserved": "checked"},
            {"ts": iso(self.ASOF - E.DAY), "variant": "c", "code": "3",
             "reserved": "held"}]))
        sb = E.scoreboard(self.r.root, self.ASOF,
                          since=self.ASOF - 2 * E.DAY + 5 * H + MIN)
        p = sb["primary"]
        self.assertEqual((p["n"], p["events"], p["met"]), (11, 11, True))
        self.assertAlmostEqual(p["value"], -0.9 / 11)
        self.assertEqual((sb["since"]["n"], sb["since"]["lo"]), (4, None))
        g = sb["guards"]
        self.assertEqual(g["all_books"]["n"], 12)  # the wide row, not the old one
        self.assertEqual(g["forecast_rows_per_day"], {"last_7d": 1.7, "prior_7d": 0.0})
        self.assertEqual((g["open_experiments"], g["open_cap"]), (0, E.MAX_OPEN))
        self.assertEqual(g["reserved_checks"]["used"], 1)

    def test_missed_without_an_interval_and_rendered(self):
        self.r.forecasts = self.r.forecasts[:5]  # five events: no interval yet
        self.r.write("journal/forecasts.jsonl",
                     "".join(json.dumps(r) + "\n" for r in self.r.forecasts))
        self.r.ledger_rows([open_row("E-1", self.sha, 5.0)])
        sb = E.scoreboard(self.r.root, self.ASOF)
        self.assertFalse(sb["primary"]["met"])
        self.assertEqual(sb["guards"]["open_experiments"], 1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            E.render_scoreboard(sb)
        text = out.getvalue()
        self.assertIn("-0.0900 n=5 events=5  MISSED", text)
        self.assertIn("open experiments: 1 of 3", text)
        self.assertIn("reserved checks this week: 0 of 5", text)


class GradeTest(Base):
    def test_collecting_before_the_window_fills(self):
        self.forward([7])
        g = self.grade(open_row("E-1", self.sha, 5.0))
        self.assertEqual(g["verdict"], "COLLECTING")
        self.assertIn("COLLECTING n=1/4", g["line"])

    def test_collecting_with_no_data(self):
        g = self.grade(open_row("E-1", self.sha, 5.0))
        self.assertEqual(g["verdict"], "COLLECTING")
        self.assertIn("n=0/4", g["line"])

    def test_keep(self):
        self.forward([6, 8, 6, 8])  # mean 7: past 6.5, effect 2 < twice the bar 3
        g = self.grade(open_row("E-1", self.sha, 5.0))
        self.assertEqual(g["verdict"], "KEEP")
        self.assertEqual(g["value"], 7.0)

    def test_double_down_on_effect(self):
        self.forward([10, 9, 11, 10])  # effect 5 >= twice the bar 1.5
        g = self.grade(open_row("E-1", self.sha, 5.0))
        self.assertEqual(g["verdict"], "DOUBLE DOWN")

    def test_double_down_on_interval(self):
        self.forward([7, 7, 7, 7])  # effect 2 < 3, but the interval sits at 7
        g = self.grade(open_row("E-1", self.sha, 5.0))
        self.assertEqual(g["verdict"], "DOUBLE DOWN")

    def test_roll_back_after_half_the_window(self):
        self.forward([1])
        self.assertEqual(self.grade(open_row("E-1", self.sha, 5.0))["verdict"],
                         "COLLECTING")  # under half: no early verdict
        self.forward([1], start=3)
        self.assertEqual(self.grade(open_row("E-1", self.sha, 5.0))["verdict"],
                         "ROLL BACK")

    def test_roll_back_wins_over_keep(self):
        self.forward([7, 7, 7, 7])
        row = open_row("E-1", self.sha, 5.0, rollback_if="> 6")
        self.assertEqual(self.grade(row)["verdict"], "ROLL BACK")

    def test_inconclusive(self):
        self.forward([5, 6, 5, 6])
        g = self.grade(open_row("E-1", self.sha, 5.0))
        self.assertEqual(g["verdict"], "INCONCLUSIVE")

    def test_window_ignores_units_past_n(self):
        self.forward([6, 8, 6, 8, 100])
        g = self.grade(open_row("E-1", self.sha, 5.0))
        self.assertEqual((g["verdict"], g["value"], g["n"]), ("KEEP", 7.0, 4))
        self.assertEqual(g["window_end"], iso(COMMIT_AT + 7 * H))

    def test_asof_cutoff(self):
        self.forward([6, 8, 6, 8])
        g = self.grade(open_row("E-1", self.sha, 5.0), asof=COMMIT_AT + 4 * H)
        self.assertEqual((g["verdict"], g["n"]), ("COLLECTING", 2))

    def test_days_window(self):
        self.forward([5, 5, 5, 5, 5, 5])  # FULLs at +1h .. +11h
        row = open_row("E-1", self.sha, 4.0, metric="fulls_per_day",
                       window={"days": 1}, keep_if=">= 5.5", rollback_if="< 2")
        g = self.grade(row, asof=COMMIT_AT + 12 * H)
        self.assertEqual(g["verdict"], "COLLECTING")  # half the day, rate 12/day
        self.assertIn("n=0.5/1 days", g["line"])
        g = self.grade(row, asof=COMMIT_AT + 30 * H)
        self.assertEqual((g["verdict"], g["value"]), ("KEEP", 6.0))

    def test_secondary_metric_clause(self):
        self.forward([12, 1, 12, 12])  # mean 9.25 but one FULL with 1 row
        row = open_row("E-1", self.sha, 5.0,
                       rollback_if="< 3 or min_rows_per_full < 2")
        self.assertEqual(self.grade(row)["verdict"], "ROLL BACK")
        row = open_row("E-1", self.sha, 5.0, keep_if=">= 6.5 and min_rows_per_full >= 2")
        self.assertEqual(self.grade(row)["verdict"], "INCONCLUSIVE")

    def test_blocked_row(self):
        row = {"event": "open", "id": "B-1", "ts": iso(COMMIT_AT),
               "hypothesis": "freshness filter", "lever": ["core/screen.py"],
               "commit": None, "blocked_by_core": "core/screen.py collect freshness"}
        g = self.grade(row)
        self.assertEqual(g["verdict"], "BLOCKED")

    def test_tight_dbrier_respects_settlement_time(self):
        # Recorded after the commit; one settles in the window, one after asof.
        self.r.forecast("a", COMMIT_AT + H, COMMIT_AT + 5 * H, won=True)
        self.r.forecast("b", COMMIT_AT + H, COMMIT_AT + 50 * H, won=False)
        self.r.forecast("w", COMMIT_AT + H, COMMIT_AT + 5 * H, won=True,
                        spread=0.2)  # wide book: not tight
        row = open_row("E-1", self.sha, 0.0, metric="tight_dbrier",
                       window={"n": 2}, keep_if="< 0", rollback_if="> 0.05")
        g = self.grade(row, asof=COMMIT_AT + 10 * H)
        self.assertEqual((g["verdict"], g["n"]), ("COLLECTING", 1))
        g = self.grade(row, asof=COMMIT_AT + 60 * H)
        self.assertEqual(g["n"], 2)
        # a: (0.6-1)^2-(0.5-1)^2 = -0.09; b: 0.36-0.25 = +0.11; mean +0.01
        self.assertAlmostEqual(g["value"], 0.01)
        self.assertEqual(g["verdict"], "INCONCLUSIVE")

    def rule_rows(self, n=10, lost=(7, 8, 9)):
        """n rule-tagged rows, one event each, recorded after the commit."""
        for i in range(n):
            self.r.forecast(f"r{i}", COMMIT_AT + H, COMMIT_AT + (2 + i) * H,
                            won=i not in lost, rule="knife", category=f"c{i}")

    def test_rule_verdict_and_replay(self):
        # Rule 0.6 against raw 0.5: -0.09 on each win, +0.11 on each loss.
        self.rule_rows()
        rule = open_row("E-1", self.sha, 0.0, metric="rule_verdict:knife",
                        window={"n": 10}, keep_if="< 0", rollback_if="> 0")
        g = self.grade(rule)
        self.assertEqual(g["verdict"], "KEEP")
        self.assertAlmostEqual(g["value"], -0.03)
        self.assertEqual(g["events"], 10)
        pol = open_row("E-2", self.sha, 0.0,
                       metric="replay_cw_return:strategy/policy.py",
                       window={"n": 3}, keep_if="> 0", rollback_if="< -0.5")
        g = self.grade(pol)  # a zero bar: no effect test, no interval
        self.assertEqual((g["verdict"], g["n"]), ("KEEP", 3))
        self.assertGreater(g["value"], 0)

    def test_null_baseline_grades_against_zero(self):
        row = open_row("E-1", self.sha, None, metric="rule_verdict:knife",
                       window={"n": 10}, keep_if="< -0.01", rollback_if="> 0")
        g = self.grade(row)
        self.assertEqual(g["verdict"], "COLLECTING")
        self.assertIn("COLLECTING n=0/10", g["line"])
        self.assertIn("baseline=null", g["line"])
        self.rule_rows()
        # -0.03 against a bar of -0.01 from zero: past twice the bar.
        self.assertEqual(self.grade(row)["verdict"], "DOUBLE DOWN")
        row["keep_if"] = "< -0.02"  # -0.03 is short of twice -0.02
        self.assertEqual(self.grade(row)["verdict"], "KEEP")

    def test_event_floor_holds_back_a_verdict(self):
        # Twelve rows of one event (one category, one end date) are one
        # observation: no KEEP at the window's end, no early ROLL BACK.
        for i in range(12):
            self.r.forecast(f"r{i}", COMMIT_AT + H, COMMIT_AT + 2 * H + i * MIN,
                            won=True, rule="knife")
        row = open_row("E-1", self.sha, None, metric="rule_verdict:knife",
                       window={"n": 12}, keep_if="< -0.01", rollback_if="< 0")
        g = self.grade(row)
        self.assertEqual((g["verdict"], g["events"]), ("INCONCLUSIVE", 1))
        self.assertIn("events=1/10", g["line"])
        self.assertAlmostEqual(g["value"], -0.09)  # still shown, never acted on
        g = self.grade(row, asof=COMMIT_AT + 2 * H + 7 * MIN)
        self.assertEqual(g["verdict"], "COLLECTING")  # past half, rollback_if holds

    def test_event_floor_counts_tight_dbrier_events(self):
        for i in range(10):
            self.r.forecast(f"t{i}", COMMIT_AT + H, COMMIT_AT + (2 + i) * H,
                            won=True, category="one" if i < 9 else "two")
        row = open_row("E-1", self.sha, 0.0, metric="tight_dbrier",
                       window={"n": 10}, keep_if="< 0", rollback_if="> 0.05")
        g = self.grade(row)
        self.assertEqual((g["verdict"], g["events"]), ("INCONCLUSIVE", 2))
        self.assertIn("n=10/10 events=2/10", g["line"])

    def test_count_metrics_have_no_event_floor(self):
        self.forward([6, 8, 6, 8])
        g = self.grade(open_row("E-1", self.sha, 5.0))
        self.assertEqual((g["verdict"], g["events"]), ("KEEP", None))
        self.assertNotIn("events=", g["line"])


class StatusTest(Base):
    def test_fold_and_lever_filter(self):
        self.r.ledger_rows([
            open_row("E-1", self.sha, 5.0),
            {"event": "open", "id": "B-1", "ts": iso(COMMIT_AT + 3 * H),
             "hypothesis": "h", "lever": ["core/screen.py"], "commit": None,
             "blocked_by_core": "freshness"},
            {"event": "verdict", "id": "E-1", "ts": iso(COMMIT_AT + 9 * H),
             "verdict": "KEEP", "value": 7.0, "n": 4,
             "source": "core/experiments.py grade"},
            {"event": "close", "id": "E-1", "ts": iso(COMMIT_AT + 9 * H),
             "outcome": "kept", "lesson": "the floor works"}])
        rows = {r["id"]: r for r in E.status(self.r.root)}
        self.assertEqual(rows["E-1"]["state"], "closed:kept")
        self.assertEqual(rows["E-1"]["last_verdict"], "KEEP")
        self.assertEqual(rows["B-1"]["state"], "blocked")
        only = E.status(self.r.root, "strategy/playbook.md")
        self.assertEqual([r["id"] for r in only], ["E-1"])


class CheckLedgerTest(Base):
    def errors(self, rows):
        self.r.ledger_rows(rows)
        return E.check_ledger(self.r.root)

    def assertError(self, rows, pattern):
        errs = self.errors(rows)
        self.assertTrue(any(pattern in e for e in errs),
                        f"no error matching {pattern!r} in {errs}")

    def test_absent_ledger_is_fine(self):
        self.assertEqual(E.check_ledger(self.r.root), [])

    def test_valid_ledger(self):
        self.assertEqual(self.errors([open_row("E-1", self.sha, 5.0)]), [])

    def test_parse_and_schema(self):
        self.r.write(E.LEDGER_REL, "{not json\n")
        self.assertTrue(E.check_ledger(self.r.root))
        self.assertError([{"event": "opened", "id": "x", "ts": iso(T0)}],
                         "unknown event")
        self.assertError([open_row("E-1", self.sha, 5.0, metric="vibes")],
                         "not in the catalog")
        self.assertError([open_row("E-1", self.sha, 5.0, keep_if="better")],
                         "cannot parse clause")
        row = open_row("E-1", self.sha, 5.0)
        del row["baseline_asof"]
        self.assertError([row], "baseline_asof missing")
        self.assertError([open_row("E-1", self.sha, 5.0),
                          open_row("E-1", self.sha, 5.0)], "opened twice")

    def test_baseline_must_be_computed(self):
        self.assertError([open_row("E-1", self.sha, 6.0)],
                         "is not what propose computes")
        closed = {"event": "close", "id": "E-1", "ts": iso(COMMIT_AT + 9 * H),
                  "outcome": "withdrawn", "lesson": "wrong baseline"}
        self.assertEqual(self.errors([open_row("E-1", self.sha, 6.0), closed]), [])

    def test_null_baseline(self):
        rule = dict(metric="rule_verdict:knife", window={"n": 20},
                    keep_if="< -0.01", rollback_if="> 0")
        self.assertEqual(self.errors([open_row("E-1", self.sha, None, **rule)]),
                         [])
        self.assertError([open_row("E-1", self.sha, None)],
                         "baseline null is allowed only for")
        row = open_row("E-1", self.sha, 5.0)
        del row["baseline"]
        self.assertError([row], "baseline missing or not a number")
        # Null is refused once the window before the commit has data.
        self.r.forecast("old", COMMIT_AT - 3 * H, COMMIT_AT - 2 * H, won=True,
                        rule="knife")
        self.assertError([open_row("E-1", self.sha, None, **rule)],
                         "baseline null, but propose computes -0.09")

    def test_commit_rules(self):
        self.assertError([open_row("E-1", "0" * 40, 5.0)], "does not resolve")
        core = self.r.commit({"core/placeholder.py": "x = 1\n"}, "sneaky",
                             COMMIT_AT + H)
        self.assertError([open_row("E-1", core, 5.0)], "touches ['core/placeholder.py']")
        three = self.r.commit({"strategy/a.md": "a", "strategy/b.md": "b",
                               "strategy/c.md": "c"}, "big", COMMIT_AT + H)
        self.assertError([open_row("E-1", three, 5.0)], "touches 3 files")
        led = self.r.commit({"strategy/a.md": "a2", E.LEDGER_REL: "\n"}, "ledger",
                            COMMIT_AT + H)
        self.assertError([open_row("E-1", led, 5.0)], "never the ledger itself")

    def test_commit_must_be_an_ancestor(self):
        self.r.git("checkout", "-q", "-b", "side")
        side = self.r.commit({"strategy/x.md": "x"}, "side", COMMIT_AT + H)
        self.r.git("checkout", "-q", "main")
        self.assertError([open_row("E-1", side, 5.0)], "not an ancestor of HEAD")

    def test_risk_loosening_is_refused(self):
        loose = self.r.commit({"strategy/risk.json":
                               json.dumps(dict(RISK, min_edge=0.03))},
                              "loosen", COMMIT_AT + H)
        self.assertError([open_row("E-1", loose, 5.0, lever=["strategy/risk.json"])],
                         "loosens strategy/risk.json (min_edge 0.04 -> 0.03)")
        tight = self.r.commit({"strategy/risk.json":
                               json.dumps(dict(RISK, min_edge=0.05, max_spread=0.05))},
                              "tighten", COMMIT_AT + 2 * H)
        errs = self.errors([open_row("E-1", tight, 5.0, lever=["strategy/risk.json"])])
        self.assertFalse([e for e in errs if "loosens" in e], errs)

    def test_protected_lever(self):
        self.assertError([open_row("E-1", self.sha, 5.0, lever=["CYCLE.md#step-3"])],
                         "is not an agent-owned strategy/ file")

    def test_operator_commit_anchors_the_lever_it_shipped(self):
        # E-2026-12-02-a: the operator shipped a blocked core lever in one
        # commit with its test, CI and docs; the row grades it from there.
        shipped = {"core/screen.py": "x = 1\n", "core/test_screen.py": "",
                   "CYCLE.md": "step\n", "strategy/filters.json": "{}"}
        op = self.r.commit(shipped, "operator: down-rank stale repeats (#46)",
                           COMMIT_AT)
        lever = ["core/screen.py#collect", "strategy/filters.json"]
        self.assertEqual(self.errors([open_row("E-1", op, 5.0, lever=lever)]), [])
        # The anchor covers only protected paths the commit changed.
        self.assertError([open_row("E-1", op, 5.0,
                                   lever=lever + ["core/funnel.py"])],
                         "lever 'core/funnel.py' is not an agent-owned")
        # A non-operator commit with the same files keeps every guard.
        agent = self.r.commit({"core/screen.py": "x = 2\n",
                               "core/test_screen.py": "#\n", "CYCLE.md": "s2\n"},
                              "cycle: down-rank", COMMIT_AT + H)
        for pattern in ("lever 'core/screen.py#collect' is not an agent-owned",
                        "changes only strategy/ files", "touches 3 files"):
            self.assertError([open_row("E-1", agent, 5.0, lever=lever)], pattern)
        # An operator commit that changed no protected lever path anchors
        # nothing: its row is held to the ordinary rules.
        other = self.r.commit({"core/placeholder.py": "y = 1\n",
                               "strategy/a.md": "a", "strategy/b.md": "b"},
                              "operator: unrelated", COMMIT_AT + 2 * H)
        for pattern in ("is not an agent-owned", "touches ['core/placeholder.py']",
                        "touches 3 files"):
            self.assertError([open_row("E-1", other, 5.0, lever=lever)], pattern)
        # An operator anchor still never touches the ledger itself.
        led = self.r.commit({"core/screen.py": "x = 3\n", E.LEDGER_REL: "\n"},
                            "operator: screen and ledger", COMMIT_AT + 3 * H)
        self.assertError([open_row("E-1", led, 5.0, lever=lever)],
                         "never the ledger itself")

    def test_lever_held_by_an_open_experiment(self):
        self.assertError([open_row("E-1", self.sha, 5.0),
                          open_row("E-2", self.sha, 5.0)],
                         "already held by open experiment E-1")

    def test_open_cap(self):
        rows = [open_row(f"E-{i}", self.sha, 5.0, lever=[f"strategy/playbook.md#s{i}"])
                for i in range(4)]
        self.assertError(rows, "4 experiments open, the cap is 3")
        blocked = {"event": "open", "id": "B-1", "ts": iso(COMMIT_AT),
                   "hypothesis": "h", "lever": ["core/screen.py"], "commit": None,
                   "blocked_by_core": "freshness"}
        self.assertEqual(self.errors(rows[:3] + [blocked]), [])

    def test_failed_lever_needs_prior(self):
        closed = [open_row("E-1", self.sha, 5.0),
                  {"event": "close", "id": "E-1", "ts": iso(COMMIT_AT + 9 * H),
                   "outcome": "rolled_back", "lesson": "did not help"}]
        retry = open_row("E-2", self.sha, 5.0, ts=COMMIT_AT + 10 * H)
        self.assertError(closed + [retry], "was rolled back in E-1")
        retry["prior"] = ["E-1"]
        self.assertEqual(self.errors(closed + [retry]), [])
        late = open_row("E-3", self.sha, 5.0, ts=COMMIT_AT + 40 * E.DAY)
        self.assertEqual(self.errors(closed + [late]), [])

    def test_verdict_and_close_rules(self):
        self.assertError([{"event": "verdict", "id": "E-9", "ts": iso(T0),
                           "verdict": "KEEP"}], "which is not open")
        self.assertError([open_row("E-1", self.sha, 5.0),
                          {"event": "verdict", "id": "E-1", "ts": iso(T0),
                           "verdict": "GREAT"}], "verdict 'GREAT'")
        self.assertError([open_row("E-1", self.sha, 5.0),
                          {"event": "close", "id": "E-1", "ts": iso(T0),
                           "outcome": "kept", "lesson": ""}], "one-line lesson")
        close = {"event": "close", "id": "E-1", "ts": iso(T0), "outcome": "kept",
                 "lesson": "x"}
        self.assertError([open_row("E-1", self.sha, 5.0), close, close],
                         "close for E-1, which is not open")

    def test_blocked_row_needs_a_reason(self):
        self.assertError([{"event": "open", "id": "B-1", "ts": iso(T0),
                           "hypothesis": "h", "lever": ["core/screen.py"],
                           "commit": None}], "no commit and no blocked_by_core")


VARIANTS_SRC = """\
CAP = {cap}


def clip(row, _state):
    mid = row["market_prob_at_record"]
    return min(max(row["est_prob"], mid - CAP), mid + CAP)


def fit_count(history):
    assert all("status" not in h and "won" in h for h in history)
    return len(history)


def seen(row, n):
    assert "status" not in row and "settled_ts" not in row
    return n / 10


VARIANTS = {{"clip": (None, clip), "seen": (fit_count, seen)}}
"""


class VariantForwardTest(Base):
    """variant_forward:<slug> grades a strategy/variants.py variant on every
    settled row it moves, recorded after the commit, without a rule tag."""

    def setUp(self):
        super().setUp()
        # Three settled rows before the commit: history for fit, and the
        # pre-commit check propose prints.
        for i in range(3):
            self.r.forecast(f"old{i}", COMMIT_AT - (9 - i) * H,
                            COMMIT_AT - (8 - i) * H, won=False, category=f"o{i}")
        self.vsha = self.r.commit({E.VARIANTS_REL: VARIANTS_SRC.format(cap=0.05)},
                                  "experiment: pin clip", COMMIT_AT + MIN)

    def rows(self, n=10, lost=range(10)):
        """n untagged rows, one event each, est 0.6 on a 0.5 mid: clip moves
        each to 0.55 (-0.0575 on a loss, +0.0425 on a win)."""
        for i in range(n):
            self.r.forecast(f"v{i}", COMMIT_AT + H, COMMIT_AT + (2 + i) * H,
                            won=i not in lost, category=f"c{i}")

    def row(self, slug="clip", **kw):
        kw.setdefault("window", {"n": 10})
        kw.setdefault("keep_if", "< -0.01")
        kw.setdefault("rollback_if", "> 0.01")
        kw.setdefault("lever", [f"{E.VARIANTS_REL}#{slug}"])
        return open_row("E-1", self.vsha, None, metric=f"variant_forward:{slug}", **kw)

    def test_grades_untagged_rows_after_the_commit(self):
        self.rows()
        # Not counted: a row the variant leaves alone, a placeholder book.
        self.r.forecast("same", COMMIT_AT + H, COMMIT_AT + 2 * H, won=True,
                        est=0.52, category="u")
        self.r.forecast("empty", COMMIT_AT + H, COMMIT_AT + 2 * H, won=True,
                        spread=0.95, category="p")
        # Recorded before the commit, settled after it: not a forward row.
        self.r.forecast("straddle", COMMIT_AT - H, COMMIT_AT + 3 * H, won=True,
                        category="s")
        g = self.grade(self.row())
        self.assertEqual((g["verdict"], g["n"], g["events"]), ("DOUBLE DOWN", 10, 10))
        self.assertAlmostEqual(g["value"], -0.0575)
        self.assertIn("baseline=null", g["line"])
        # The same number paired_rule_test gives on the moved rows.
        moved = [dict(r, raw_prob=0.6, rule_prob=0.55)
                 for r in self.r.forecasts if r["id"].startswith("v")]
        self.assertAlmostEqual(g["value"], score.paired_rule_test(moved)["mean_delta"])

    def test_superseded_rows_count(self):
        self.rows(n=9, lost=range(9))
        self.r.forecast("rev", COMMIT_AT + H, COMMIT_AT + 20 * H, won=True,
                        category="r")
        self.r.forecasts[-1].update(superseded_by="v0",
                                    superseded_ts=iso(COMMIT_AT + 2 * H))
        self.r.write("journal/forecasts.jsonl",
                     "".join(json.dumps(r) + "\n" for r in self.r.forecasts))
        g = self.grade(self.row())
        self.assertEqual(g["n"], 10)
        self.assertAlmostEqual(g["value"], (9 * -0.0575 + 0.0425) / 10)

    def test_variant_is_pinned_to_the_commit(self):
        self.rows()
        # A later edit that disables the clip does not change the grade.
        self.r.commit({E.VARIANTS_REL: VARIANTS_SRC.format(cap=0.5)},
                      "strategy: widen", COMMIT_AT + 30 * MIN)
        self.assertAlmostEqual(self.grade(self.row())["value"], -0.0575)

    def test_fit_sees_only_rows_settled_before_the_commit(self):
        self.rows()
        # seen predicts len(history) / 10 = 0.3: the three rows before the
        # commit, not the ten after it.
        g = self.grade(self.row("seen"))
        self.assertAlmostEqual(g["value"], (0.3 - 0) ** 2 - (0.6 - 0) ** 2)

    def test_propose_grades_against_zero(self):
        out = E.propose(self.r.root, "variant_forward:clip", {"n": 20}, self.vsha,
                        COMMIT_AT + 2 * H)
        self.assertIsNone(out["baseline"])
        self.assertAlmostEqual(out["pre_commit_value"], -0.0575)
        self.assertEqual((out["baseline_n"], out["baseline_events"]), (3, 3))
        self.assertIn("set keep_if at least that far from 0", E.power_note(out))

    def assertError(self, row, pattern):
        self.r.ledger_rows([row])
        errs = E.check_ledger(self.r.root)
        self.assertTrue(any(pattern in e for e in errs),
                        f"no error matching {pattern!r} in {errs}")

    def test_ledger_checks(self):
        # A null baseline stands although the window before the commit has rows.
        self.r.ledger_rows([self.row()])
        self.assertEqual(E.check_ledger(self.r.root), [])
        bad = self.row()
        bad["baseline"] = -0.0575
        self.assertError(bad, "is graded against zero: baseline must be null")
        self.assertError(self.row("nope"), "variant 'nope' is not a (fit, predict) pair")
        no_file = self.row()
        no_file["commit"] = self.sha
        self.assertError(no_file, "strategy/variants.py does not exist in commit")
        other = self.r.commit({"strategy/playbook.md": "# playbook\nother\n"},
                              "strategy: other", COMMIT_AT + 30 * MIN)
        no_change = self.row()
        no_change["commit"] = other
        self.assertError(no_change, "does not change strategy/variants.py")

    def test_stale_commit_is_refused(self):
        # Ten rows recorded an hour after the commit, all settled by hour 11.
        # An open row written days later that names the old commit would
        # grade rows already known: refused.
        self.rows()
        late = self.row(ts=COMMIT_AT + 121 * H, asof=COMMIT_AT + 121 * H)
        self.assertError(late, "10 rows of the forward window settled before "
                               "the open row")
        # Opened before any of them settled: accepted.
        self.r.ledger_rows([self.row(ts=COMMIT_AT + 90 * MIN)])
        self.assertEqual(E.check_ledger(self.r.root), [])

    def test_parse(self):
        with self.assertRaisesRegex(ValueError, "needs an argument"):
            E.parse_metric("variant_forward")


class ParseTest(unittest.TestCase):
    def test_conditions(self):
        self.assertEqual(E.parse_condition("< 6.0 or min_rows_per_full < 8"),
                         [[(None, "<", 6.0)], [("min_rows_per_full", "<", 8.0)]])
        self.assertEqual(E.parse_condition(">= 9 and tight_dbrier:soccer <= 0"),
                         [[(None, ">=", 9.0), ("tight_dbrier:soccer", "<=", 0.0)]])
        for bad in ("", "about 9", "nope < 3", "== 3"):
            with self.assertRaises(ValueError):
                E.parse_condition(bad)

    def test_windows(self):
        m = E.CATALOG["rows_per_full"]
        self.assertEqual(E.parse_window({"n": 14}, m), (None, 14))
        self.assertEqual(E.parse_window({"days": 30, "n": 15}, m), (30, 15))
        for bad in ({}, {"fulls": 14}, {"n": 0}, {"n": 1.5}, {"days": -1}, None):
            with self.assertRaises(ValueError):
                E.parse_window(bad, m)
        self.assertEqual(E.parse_window_spec("days=30,n=15"), {"days": 30, "n": 15})

    def test_metric_arguments(self):
        with self.assertRaisesRegex(ValueError, "needs an argument"):
            E.parse_metric("rule_verdict")
        with self.assertRaisesRegex(ValueError, "takes no argument"):
            E.parse_metric("rows_per_full:x")
        with self.assertRaisesRegex(ValueError, "policy path under strategy/"):
            E.parse_metric("replay_cw_return:core/replay.py")


class ScoreSinceTest(unittest.TestCase):
    def test_cutoffs(self):
        now = dt.datetime(2026, 11, 17, 6, tzinfo=dt.timezone.utc)
        self.assertEqual(score.since_cutoff("7d", now), "2026-11-10T06:00:00Z")
        self.assertEqual(score.since_cutoff("36h", now), "2026-11-15T18:00:00Z")
        self.assertEqual(score.since_cutoff("2026-11-16", now), "2026-11-16T00:00:00Z")
        self.assertEqual(score.since_cutoff("2026-11-16T05:40:00Z", now),
                         "2026-11-16T05:40:00Z")
        with self.assertRaises(SystemExit):
            score.since_cutoff("last week", now)

    def test_settled_since_keeps_open_rows(self):
        rows = [{"status": "open"},
                {"status": "won", "settled_ts": "2026-11-15T00:00:00Z"},
                {"status": "lost", "settled_ts": "2026-11-17T00:00:00Z"}]
        kept = score.settled_since(rows, "2026-11-16T00:00:00Z")
        self.assertEqual([r["status"] for r in kept], ["open", "lost"])


if __name__ == "__main__":
    unittest.main()
