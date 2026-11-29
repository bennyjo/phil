#!/usr/bin/env bash
# CI boundary guard: no agent commit may touch operator-owned files.
#
# Operator commits are prefixed "operator:"; every other commit is held to
# the boundary. This mirrors the local enforcement in loop.sh, but as an
# independent, publicly visible check — the loop could be bypassed or buggy,
# CI on the pushed range cannot.
set -euo pipefail

BEFORE="${1:?usage: boundary.sh <before-sha> <after-sha>}"
AFTER="${2:?usage: boundary.sh <before-sha> <after-sha>}"

# .gitattributes at any depth: git archive in release.yml and the checkout
# that builds the container image both apply it, so it can drop or rewrite
# files in a published release.
PROTECTED='^(core/|config/|\.github/|\.claude/|CYCLE\.md|REAL\.md|loop\.sh|CLAUDE\.md|LICENSE|README\.md|\.gitignore)|(^|/)\.gitattributes$'
# Written by core/touch_replay.py, core/edge_board.py and core/scan.py, and the
# agent's experiment ledger (graded by core/experiments.py) and idea log; an
# agent commit may only append to them.
APPEND_ONLY='^(journal/(replay/(touch-prices|runs|trials)|archive/books/[0-9-]+)|strategy/(experiments|ideas))\.jsonl$'
# Written once by core/archive.py; an agent commit may only add them.
WRITE_ONCE='^journal/archive/prices/'

if [[ "$BEFORE" =~ ^0+$ ]]; then
  # Branch creation: no meaningful range; check only the head commit.
  COMMITS=$(git rev-list --no-merges -n 1 "$AFTER")
else
  COMMITS=$(git rev-list --no-merges "$BEFORE..$AFTER")
fi

fail=0
for sha in $COMMITS; do
  subject=$(git log -1 --format=%s "$sha")
  [[ "$subject" == operator:* ]] && continue
  # GitHub web-flow commits (committer = GitHub) are a human in the UI, not
  # the agent — the agents push over git and can never have this committer.
  committer=$(git log -1 --format=%ce "$sha")
  [[ "$committer" == "noreply@github.com" ]] && continue
  touched=$(git diff-tree --no-commit-id --name-only -r "$sha" | grep -E "$PROTECTED" || true)
  if [[ -n "$touched" ]]; then
    echo "::error::agent commit $sha ('$subject') touches operator-owned paths:"
    echo "$touched" | sed 's/^/    /'
    fail=1
  fi
  rewritten=$(git diff-tree --no-commit-id --numstat -r "$sha" \
    | awk -v re="$APPEND_ONLY" '$3 ~ re && $2 != "0" {print $3}')
  if [[ -n "$rewritten" ]]; then
    echo "::error::agent commit $sha ('$subject') changes or deletes lines in append-only files:"
    echo "$rewritten" | sed 's/^/    /'
    fail=1
  fi
  changed=$(git diff-tree --no-commit-id --name-only --diff-filter=a -r "$sha" | grep -E "$WRITE_ONCE" || true)
  if [[ -n "$changed" ]]; then
    echo "::error::agent commit $sha ('$subject') changes or deletes write-once archive files:"
    echo "$changed" | sed 's/^/    /'
    fail=1
  fi
done

if [[ "$fail" -eq 0 ]]; then
  echo "OK — no agent commit in the pushed range touches operator-owned paths"
fi
exit "$fail"
