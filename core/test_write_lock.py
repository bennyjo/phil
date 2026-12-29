#!/usr/bin/env python3
"""Offline tests for overlapping writes to journal/forecasts.jsonl and
journal/ledger.jsonl, and for the read-only `forecast.py check`.

PROTECTED CORE - the trading agent must not edit files under core/.

On 2026-12-13 a forecast recorded while a slow core/resolve.py was fetching
markets vanished: resolve rewrote the file from the copy it read before the
fetches. Each Overlap test reproduces one such overlap with no timing in it:
the stubbed market fetch of one command runs the other command to completion.
The Lock tests pin the rest of the contract: each writer reads again once it
holds the lock, and a killed holder blocks nobody. Nothing touches the network
or the real journal. CI runs it on every push. FunnelLock does the same for
strategy/funnel.jsonl.

Usage: python3 core/test_write_lock.py
"""
import contextlib
import datetime as dt
import fcntl
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import forecast  # noqa: E402
import funnel  # noqa: E402
import ledger  # noqa: E402
import pmapi  # noqa: E402
import resolve  # noqa: E402

REPO = pathlib.Path(__file__).resolve().parent.parent
OPEN = {"question": "Will it happen?", "slug": "q", "endDate": "2026-12-30T00:00:00Z",
        "outcomes": json.dumps(["Yes", "No"]), "clobTokenIds": json.dumps(["111", "222"]),
        "version": "v1", "feesEnabled": False}
CLOSED = dict(OPEN, closed=True, outcomePrices=json.dumps(["1", "0"]),
              closedTime="2026-12-13 20:00:00+00")
BOOK = {"bid": 0.49, "ask": 0.51, "asks": [(0.51, 1000.0)], "min_order_size": 5.0}


class Journal(unittest.TestCase):
    """A temporary journal and a stubbed market API."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = pathlib.Path(tmp.name)
        self.journal = root / "journal"
        self.journal.mkdir()
        self.forecasts = self.journal / "forecasts.jsonl"
        self.ledger = self.journal / "ledger.jsonl"
        self.funnel = root / "strategy" / "funnel.jsonl"
        self.closed = set()     # market ids that have resolved Yes
        self.during_fetch = {}  # market id -> what another process does meanwhile
        for p in (mock.patch.object(forecast, "FORECASTS", self.forecasts),
                  mock.patch.object(resolve, "FORECASTS", self.forecasts),
                  mock.patch.object(resolve, "LEDGER", self.ledger),
                  mock.patch.object(ledger, "LEDGER", self.ledger),
                  mock.patch.object(funnel, "FUNNEL", self.funnel),
                  mock.patch.object(funnel, "WATCH_TRIGGERS", self.journal / "fires.jsonl"),
                  mock.patch.object(pmapi, "gamma_market", self.fetch),
                  mock.patch.object(pmapi, "book_quote", lambda _t: BOOK),
                  mock.patch.object(pmapi, "clarifications", lambda _id: []),
                  mock.patch.dict(os.environ, {"PHIL_RUNNER": "test"})):
            p.start()
            self.addCleanup(p.stop)

    def fetch(self, market_id):
        market = CLOSED if market_id in self.closed else OPEN
        self.during_fetch.pop(market_id, lambda: None)()
        return market

    def run_main(self, module, *argv):
        out = io.StringIO()
        with mock.patch.object(sys, "argv", [module.__name__, *argv]), \
                contextlib.redirect_stdout(out):
            module.main()
        return out.getvalue()

    def record(self, market_id, est="0.55", *extra):
        return json.loads(self.run_main(
            forecast, "record", "--market-id", market_id, "--outcome", "Yes",
            "--est-prob", est, "--category", "test", "--skip-reason", "no-edge",
            *extra))["recorded"]

    def place(self, market_id, stake="5"):
        return json.loads(self.run_main(
            ledger, "place", "--market-id", market_id, "--outcome", "Yes",
            "--est-prob", "0.6", "--stake", stake, "--category", "test",
            "--edge-class", "other", "--rationale", "test"))["placed"]

    def settle(self):
        return self.run_main(resolve)

    def check(self, market_id, outcome="Yes"):
        return json.loads(self.run_main(forecast, "check", "--market-id", market_id,
                                        "--outcome", outcome))

    @staticmethod
    def rows(path):
        return {r["id"]: r for r in map(json.loads, path.read_text().splitlines())}

    def snapshot(self):
        return {p: p.read_bytes() for p in self.journal.parent.rglob("*") if p.is_file()}


class Overlap(Journal):
    def test_forecast_recorded_while_resolve_fetches_survives(self):
        first = self.record("1")
        self.closed.add("1")
        added = []
        self.during_fetch["1"] = lambda: added.append(self.record("2"))
        self.settle()
        rows = self.rows(self.forecasts)
        self.assertEqual({k: r["status"] for k, r in rows.items()},
                         {first: "won", added[0]: "open"})

    def test_bet_placed_while_resolve_fetches_survives(self):
        first = self.place("1")
        self.closed.add("1")
        added = []
        self.during_fetch["1"] = lambda: added.append(self.place("2"))
        self.settle()
        rows = self.rows(self.ledger)
        self.assertEqual({k: r["status"] for k, r in rows.items()},
                         {first: "won", added[0]: "open"})

    def test_supersede_while_resolve_fetches_keeps_both_links(self):
        old = self.record("1", "0.55")
        self.record("2")
        self.closed.add("2")
        new = []
        self.during_fetch["2"] = lambda: new.append(self.record("1", "0.65", "--supersede"))
        self.settle()
        rows = self.rows(self.forecasts)
        self.assertEqual(rows[old].get("superseded_by"), new[0])
        self.assertEqual(rows[new[0]]["supersedes"], old)

    def test_forecast_recorded_while_a_supersede_fetches_survives(self):
        old = self.record("1", "0.55")
        added = []
        self.during_fetch["1"] = lambda: added.append(self.record("2"))
        new = self.record("1", "0.65", "--supersede")
        self.assertEqual(set(self.rows(self.forecasts)), {old, added[0], new})

    def test_settlement_while_a_supersede_fetches_is_not_undone(self):
        old = self.record("1", "0.55")

        def resolves():
            self.closed.add("1")
            self.settle()
        self.during_fetch["1"] = resolves
        with self.assertRaisesRegex(SystemExit, "no live open forecast"):
            self.record("1", "0.65", "--supersede")
        rows = self.rows(self.forecasts)
        self.assertEqual({k: r["status"] for k, r in rows.items()}, {old: "won"})

    def test_second_forecast_on_one_market_is_refused_after_its_fetch(self):
        added = []
        self.during_fetch["1"] = lambda: added.append(self.record("1"))
        with self.assertRaisesRegex(SystemExit, "already have an open forecast"):
            self.record("1")
        self.assertEqual(list(self.rows(self.forecasts)), added)

    def test_overlapping_bets_cannot_pass_the_position_cap(self):
        added = []
        self.during_fetch["1"] = lambda: added.append(self.place("2"))
        with mock.patch.dict(ledger.PROTECTED, {"max_open_positions": 1}), \
                self.assertRaisesRegex(SystemExit, "max_open_positions"):
            self.place("1")
        self.assertEqual(list(self.rows(self.ledger)), added)


    def test_a_row_settled_while_resolve_fetches_is_left_alone(self):
        # Review of PR 56, finding 4: nothing failed with resolve's open-status
        # check removed.
        self.record("1")
        self.place("1")
        self.closed.add("1")
        other = []

        def another_resolve():
            self.settle()
            other.append(self.snapshot())
        self.during_fetch["1"] = another_resolve
        out = self.settle()
        self.assertEqual(self.snapshot(), other[0])
        self.assertIn("resolve: settled 0 of 1", out)
        self.assertIn("forecasts settled 0 ", out)

    def test_a_reader_of_a_file_being_rewritten_never_sees_a_part_of_it(self):
        # Review of PR 56, finding 4: a plain rewrite in place passed every test.
        self.record("1")
        self.closed.add("1")
        before = self.forecasts.read_text()
        with self.forecasts.open() as reader:
            self.settle()
            self.assertEqual(reader.read(), before)
        self.assertNotEqual(self.forecasts.read_text(), before)


class FunnelLock(Journal):
    """Every funnel writer locks strategy/, then reads, then writes (review of
    PR 56, finding 7: nine overlapping records left one funnel entry)."""

    def setUp(self):
        super().setUp()
        self.cycle = funnel.open_row(dt.datetime.now(dt.timezone.utc), "test", {})

    def land_at_lock(self):
        """Add another process's entry just before this one gets the funnel lock."""
        real, landed = fcntl.flock, []

        def flock(fd, op):
            if not landed and os.path.samestat(os.fstat(fd), self.funnel.parent.stat()):
                row = json.loads(self.funnel.read_text())
                row["researched"].append({"forecast_id": "foreign"})
                self.funnel.write_text(json.dumps(row) + "\n")
                landed.append(op)
            return real(fd, op)
        patch = mock.patch.object(fcntl, "flock", flock)
        patch.start()
        self.addCleanup(patch.stop)
        return landed

    def researched(self):
        row = json.loads(self.funnel.read_text())
        return [e.get("forecast_id") for e in row["researched"]]

    def test_record(self):
        landed = self.land_at_lock()
        fid = self.record("1")
        self.assertEqual(landed, [fcntl.LOCK_EX])
        self.assertEqual(self.researched(), ["foreign", fid])

    def test_prepare_run_again(self):
        landed = self.land_at_lock()
        funnel.open_row(dt.datetime.now(dt.timezone.utc), "test", {"screened": 3})
        self.assertEqual(landed, [fcntl.LOCK_EX])
        self.assertEqual(self.researched(), ["foreign"])

    def test_merge(self):
        landed = self.land_at_lock()
        funnel.update_row(self.cycle, {"mode": "normal"})
        self.assertEqual(landed, [fcntl.LOCK_EX])
        self.assertEqual(self.researched(), ["foreign"])


class Lock(Journal):
    """Every writer locks the journal directory, then reads, then writes."""

    def foreign_row_at_lock(self, path, template_id):
        """Land another process's row just before this one gets the lock. Returns
        the (is the journal directory, operation) of each lock taken."""
        row = dict(self.rows(path)[template_id], id="foreign", market_id="99")
        real, taken = fcntl.flock, []

        def flock(fd, op):
            if not taken:
                with path.open("a") as fh:
                    fh.write(json.dumps(row) + "\n")
            taken.append((os.path.samestat(os.fstat(fd), self.journal.stat()), op))
            return real(fd, op)
        patch = mock.patch.object(fcntl, "flock", flock)
        patch.start()
        self.addCleanup(patch.stop)
        return taken

    def assert_kept(self, path, taken, *ids):
        self.assertEqual([op for on_journal, op in taken if on_journal], [fcntl.LOCK_EX])
        self.assertEqual(set(self.rows(path)), {*ids, "foreign"})

    def test_record(self):
        old = self.record("1")
        taken = self.foreign_row_at_lock(self.forecasts, old)
        self.assert_kept(self.forecasts, taken, old, self.record("2"))

    def test_supersede(self):
        old = self.record("1", "0.55")
        taken = self.foreign_row_at_lock(self.forecasts, old)
        new = self.record("1", "0.65", "--supersede")
        self.assert_kept(self.forecasts, taken, old, new)

    def test_place(self):
        old = self.place("1")
        taken = self.foreign_row_at_lock(self.ledger, old)
        self.assert_kept(self.ledger, taken, old, self.place("2"))

    def test_resolve(self):
        for path, add in ((self.forecasts, self.record), (self.ledger, self.place)):
            with self.subTest(path=path.name):
                market_id = path.stem
                old = add(market_id)
                self.closed.add(market_id)
                taken = self.foreign_row_at_lock(path, old)
                self.settle()
                self.assert_kept(path, taken, old)
                self.assertEqual(self.rows(path)[old]["status"], "won")

    def test_a_killed_holder_blocks_nobody_and_leaves_no_file(self):
        holder = subprocess.Popen(
            [sys.executable, "-c",
             "import pathlib, sys, time; sys.path.insert(0, sys.argv[1]); import jsonl_store\n"
             "with jsonl_store.locked(pathlib.Path(sys.argv[2])):\n"
             "    print('held', flush=True); time.sleep(600)",
             str(REPO / "core"), str(self.forecasts)], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline(), "held\n")
            fd = os.open(self.journal, os.O_RDONLY)
            self.addCleanup(os.close, fd)
            with self.assertRaises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            holder.kill()
            holder.wait()
            holder.stdout.close()
        self.record("1")
        self.record("1", "0.65", "--supersede")
        self.assertEqual([p.name for p in self.journal.iterdir()], ["forecasts.jsonl"])

    def test_a_temporary_file_from_a_killed_rewrite_is_never_committed(self):
        for name in ("forecasts", "ledger"):
            proc = subprocess.run(["git", "-C", str(REPO), "check-ignore", "-q",
                                   f"journal/.{name}.jsonl.tmp"])
            self.assertEqual(proc.returncode, 0, name)


class Check(Journal):
    """forecast.py check answers record's "already open?" without a write."""

    def assert_check(self, market_id, expected, outcome="Yes"):
        before = self.snapshot()
        self.assertEqual(self.check(market_id, outcome),
                         {"market_id": market_id, "outcome": outcome,
                          "open_forecasts": expected})
        self.assertEqual(self.snapshot(), before)

    def test_no_row_and_no_file(self):
        self.assert_check("1", [])
        self.record("2")
        self.assert_check("1", [])
        self.assert_check("2", [], outcome="No")

    def test_open_row(self):
        fid = self.record("1", "0.55")
        self.assert_check("1", [{"id": fid, "est_prob": 0.55,
                                 "ts": self.rows(self.forecasts)[fid]["ts"]}])

    def test_every_live_row_is_listed_oldest_first(self):
        # Review of PR 56, finding 2: market 5194672 Yes held 0.98 and 0.25, and
        # check showed only the older one.
        live = [{"id": "2f44af6c54bd", "est_prob": 0.98, "ts": "2026-10-02T22:17:39Z"},
                {"id": "3efa06a90e09", "est_prob": 0.25, "ts": "2026-10-14T10:20:02Z"}]
        self.forecasts.write_text("".join(
            json.dumps(dict(r, market_id="5194672", outcome="Yes", status="open")) + "\n"
            for r in live))
        self.assert_check("5194672", live)

    def test_superseded_row_gives_way_to_the_live_one(self):
        self.record("1", "0.55")
        new = self.record("1", "0.65", "--supersede")
        self.assert_check("1", [{"id": new, "est_prob": 0.65,
                                 "ts": self.rows(self.forecasts)[new]["ts"]}])

    def test_superseded_row_alone_is_not_live(self):
        old = self.record("1")
        row = self.rows(self.forecasts)[old]
        self.forecasts.write_text(json.dumps(dict(row, superseded_by="gone")) + "\n")
        self.assert_check("1", [])

    def test_settled_row(self):
        self.record("1")
        self.closed.add("1")
        self.settle()
        self.assert_check("1", [])


if __name__ == "__main__":
    unittest.main()
