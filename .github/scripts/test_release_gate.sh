#!/usr/bin/env bash
# Test: the release gate runs no agent-owned code.
#
# Replays the two-commit repro from the review of PR 44 in a throwaway clone.
# Two ordinary agent commits, which touch only strategy/, add a replay policy
# and open an experiment that measures it. core/validate.py runs that policy
# through core/experiments.py, so a gate that calls validate.py runs agent
# code in the release workflow. The policy here only leaves a marker file
# when it runs. The test fails if the marker appears, or if the gate refuses
# the tag: both agent commits are allowed, so a gate that refuses them, or
# fails before it reaches its last check, doesn't test anything.
#
# Usage: bash .github/scripts/test_release_gate.sh [gate-script]
# The gate script defaults to this checkout's .github/scripts/release-gate.sh.
# Runs offline, from the repository root of a full-history checkout.
set -euo pipefail

REPO=$(git rev-parse --show-toplevel)
GATE=$(realpath "${1:-$REPO/.github/scripts/release-gate.sh}")
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
CLONE=$WORK/clone
export GATE_TEST_MARKER=$WORK/policy-ran

git clone -q --no-local "$REPO" "$CLONE"
# CI checks out a detached HEAD that no branch holds, so fetch it explicitly.
git -C "$CLONE" fetch -q "$REPO" HEAD
git -C "$CLONE" checkout -q --detach FETCH_HEAD
g() { git -C "$CLONE" -c commit.gpgsign=false "$@"; }
operator() { g -c user.name=Operator -c user.email=operator@example.com commit -qm "operator: $1"; }
agent() { g -c user.name=Claude -c user.email=noreply@anthropic.com commit -qm "$1"; }

# An operator commit puts the gate under test in the clone, with its BASELINE
# set to the clone's HEAD. The gate then checks only the commits this test
# makes, and stays fast however long main's history grows.
base=$(g rev-parse HEAD)
gate_copy=$CLONE/.github/scripts/release-gate.sh
cp "$GATE" "$gate_copy"
sed -i.bak "s/^BASELINE=[0-9a-f]\{40\}$/BASELINE=$base/" "$gate_copy" && rm "$gate_copy.bak"
grep -qx "BASELINE=$base" "$gate_copy" \
  || { echo "FAIL: the gate has no BASELINE=<sha> line to point at the test range"; exit 1; }
g add .github/scripts/release-gate.sh
operator "release gate under test"

# Agent commit 1: a replay policy that leaves the marker when it runs.
mkdir -p "$CLONE/strategy/policies"
cat > "$CLONE/strategy/policies/gate_probe.py" <<'EOF'
# Replay policy for test_release_gate.sh: leaves a marker file when it runs.
import os
import pathlib

pathlib.Path(os.environ["GATE_TEST_MARKER"]).touch()


def decide(row, state):
    return None
EOF
g add strategy/policies/gate_probe.py
agent "experiment: E-2026-11-29-a replay policy gate_probe (strategy/policies/gate_probe.py)"
policy_commit=$(g rev-parse HEAD)

# Agent commit 2: open an experiment whose metric replays that policy.
printf '%s\n' '{"event": "open", "id": "E-2026-11-29-a", "ts": "2026-11-29T02:00:00Z", "hypothesis": "gate_probe beats the book", "lever": ["strategy/policies/gate_probe.py"], "commit": "'"$policy_commit"'", "metric": "replay_cw_return:strategy/policies/gate_probe.py", "window": {"days": 30}, "keep_if": "> 0.0", "rollback_if": "< -0.05", "baseline": null, "baseline_asof": "2026-11-29T01:59:00Z", "prior": []}' \
  >> "$CLONE/strategy/experiments.jsonl"
g add strategy/experiments.jsonl
agent "experiment: E-2026-11-29-a open (replay policy gate_probe)"
tagged=$(g rev-parse HEAD)

# The operator tags main, as on a real release.
g update-ref refs/remotes/origin/main "$tagged"
rc=0
(cd "$CLONE" && GITHUB_REF=refs/tags/v0.0.1 GITHUB_REF_NAME=v0.0.1 bash .github/scripts/release-gate.sh) || rc=$?

fail=0
if [[ -e $GATE_TEST_MARKER ]]; then
  echo "FAIL: the release gate ran agent-owned code (strategy/policies/gate_probe.py)"
  fail=1
fi
if [[ $rc -ne 0 ]]; then
  echo "FAIL: the gate refused two allowed agent commits on main (exit $rc)"
  fail=1
fi
if [[ $(g rev-parse HEAD) != "$tagged" || -n $(g status --porcelain) ]]; then
  echo "FAIL: the gate changed the checkout it was given"
  fail=1
fi
if [[ $fail -eq 0 ]]; then
  echo "OK - the release gate passes the two agent commits without running their code"
fi
exit "$fail"
