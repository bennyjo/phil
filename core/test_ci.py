#!/usr/bin/env python3
"""Offline tests for core/ci.py: how completed check runs read as a verdict.

PROTECTED CORE - the trading agent must not edit files under core/.

git and the GitHub check-runs API are stubbed, so nothing touches the network.
The cancelled-only case is the shape origin/main d882fe20 had on 2026-12-03:
"Integrity tripwires" hit the job's 5-minute timeout during a slow checkout,
its only run read "cancelled", and every other check passed.

Usage: python3 core/test_ci.py
"""
import contextlib
import importlib.util
import io
import json
import pathlib
import unittest
from unittest import mock

REPO = pathlib.Path(__file__).resolve().parent.parent
SHA = "d882fe20c9bb221178af9025e31cbb906351434d"
OLDER = "0" * 40


def load_ci():
    spec = importlib.util.spec_from_file_location("ci", REPO / "core" / "ci.py")
    ci = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ci)
    return ci


ci = load_ci()


def run(name, conclusion, job=1):
    return {
        "name": name,
        "status": "completed",
        "conclusion": conclusion,
        "html_url": f"https://github.com/o/r/actions/runs/1/job/{job}",
    }


def report(runs_by_sha):
    """Run ci.main() with origin/main at SHA (and OLDER before it)."""
    def sh(*args):
        if args[:2] == ("git", "remote"):
            return "https://github.com/o/r.git"
        if args[:2] == ("git", "log"):
            return f"{SHA}\n{OLDER}"
        if args[:2] == ("git", "rev-list"):
            return "0" if args[-1].startswith(SHA) else "1"
        raise AssertionError(f"unexpected command {args}")

    out = io.StringIO()
    with mock.patch.object(ci, "sh", sh), \
            mock.patch.object(ci, "check_runs", lambda slug, sha: runs_by_sha[sha]), \
            contextlib.redirect_stdout(out):
        ci.main()
    return json.loads(out.getvalue())


class Verdict(unittest.TestCase):
    def test_cancelled_beside_success_is_ignored(self):
        got = report({SHA: [
            run("Integrity tripwires", "cancelled", job=1),
            run("Integrity tripwires", "success", job=2),
            run("Agent/operator boundary", "success", job=3),
        ]})
        self.assertEqual(got["status"], "success")
        self.assertEqual(got["failed_checks"], [])
        self.assertEqual(got["cancelled_checks"], [])

    def test_only_cancelled_reads_unknown(self):
        got = report({SHA: [
            run("Integrity tripwires", "cancelled", job=144056115771),
            run("Agent/operator boundary", "success"),
            run("Fuzz the Gamma market parser (Atheris, 60 s)", "success"),
            run("Analyze (python)", "success"),
        ]})
        self.assertEqual(got["sha"], SHA)
        self.assertEqual(got["status"], "unknown")
        self.assertEqual(got["failed_checks"], [])
        self.assertEqual([c["name"] for c in got["cancelled_checks"]],
                         ["Integrity tripwires"])
        self.assertTrue(got["cancelled_checks"][0]["url"].endswith("/job/144056115771"))

    def test_failure_still_reads_red(self):
        got = report({SHA: [
            run("Integrity tripwires", "failure"),
            run("Agent/operator boundary", "success"),
        ]})
        self.assertEqual(got["status"], "failure")
        self.assertEqual([c["name"] for c in got["failed_checks"]],
                         ["Integrity tripwires"])

    def test_failure_beside_success_still_reads_red(self):
        got = report({SHA: [
            run("Integrity tripwires", "failure", job=1),
            run("Integrity tripwires", "success", job=2),
        ]})
        self.assertEqual(got["status"], "failure")

    def test_failure_outranks_cancelled(self):
        got = report({SHA: [
            run("Integrity tripwires", "cancelled"),
            run("Agent/operator boundary", "timed_out"),
        ]})
        self.assertEqual(got["status"], "failure")
        self.assertEqual([c["name"] for c in got["failed_checks"]],
                         ["Agent/operator boundary"])
        self.assertEqual([c["name"] for c in got["cancelled_checks"]],
                         ["Integrity tripwires"])

    def test_neutral_and_skipped_pass(self):
        got = report({SHA: [run("a", "neutral"), run("b", "skipped"), run("c", "success")]})
        self.assertEqual(got["status"], "success")

    def test_pending_falls_back_to_older_commit(self):
        pending = dict(run("Integrity tripwires", None), status="in_progress")
        got = report({SHA: [pending], OLDER: [run("Integrity tripwires", "success")]})
        self.assertEqual((got["sha"], got["ref"], got["status"]),
                         (OLDER, "origin/main~1", "success"))


if __name__ == "__main__":
    unittest.main()
