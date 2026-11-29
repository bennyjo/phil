#!/usr/bin/env bash
# Release gate: release.yml and container.yml run this on a v* tag before they
# build or publish anything. It needs a full-history checkout of the tagged
# commit (actions/checkout with fetch-depth: 0, which also fetches origin/main).
#
# The checks here stop a mistaken tag. They can't stop a tagged commit that
# rewrites this file or the workflows that call it: the human approval on the
# "release" environment, which both publishing jobs wait for, covers that.
set -euo pipefail

# Releases started at this commit (the PR that added release.yml). History
# before it went out unreleased, so only the commits after it are checked.
# The agent adds about 35 commits a day, and boundary.sh takes up to 0.1 s a
# commit, so the check slows as the range grows. When it nears the jobs'
# 15-minute timeout, an operator commit can move BASELINE to the commit of the
# newest published release, which already passed this gate.
BASELINE=71338b0a71135e934b6ba803b3d25d30126c9a97

TAG="${GITHUB_REF_NAME:?GITHUB_REF_NAME is not set}"

fail() {
  echo "::error::$1"
  exit 1
}

[[ "$TAG" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "tag '$TAG' is not vMAJOR.MINOR.PATCH"

git rev-parse --verify --quiet origin/main > /dev/null \
  || fail "origin/main is missing: check out with fetch-depth: 0"
git merge-base --is-ancestor HEAD origin/main || fail "the tagged commit is not on main"
git merge-base --is-ancestor "$BASELINE" HEAD \
  || fail "the tagged commit is older than the first releasable commit $BASELINE"

# ci.yml runs the boundary guard on each push to main, but a failed check
# doesn't take the commit back out of main. Check every commit since the
# baseline here, so a release never carries an agent change to an
# operator-owned path.
bash .github/scripts/boundary.sh "$BASELINE" HEAD
python3 core/validate.py
