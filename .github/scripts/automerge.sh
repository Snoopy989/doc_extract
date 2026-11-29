#!/usr/bin/env bash
# Decides whether a bot pull request may merge itself, and merges it if so.
# Called by .github/workflows/automerge.yml after CI finishes.
#
# A pull request merges only when ALL of these hold:
#   1. It is not a draft and comes from this repo, not a fork.
#   2. The checks ran on the pull request's current head commit.
#   3. Every required check succeeded on that commit.
#   4. It is one of two kinds:
#        release     opened by release-please and changing ONLY version files
#        dependabot  opened by Dependabot and ONLY patch or minor updates
# Anything else is left for a human. Set the repo variable AUTOMERGE to "off" to stop all of it.
#
# Test without merging:  DRY_RUN=1 PR_NUMBER=20 SHA=<head sha> REPO=owner/name ./automerge.sh
set -euo pipefail

: "${GH_TOKEN:?GH_TOKEN is required}" "${REPO:?REPO is required}" "${SHA:?SHA is required}"
REQUIRED="${REQUIRED:-check secrets}"
DRY_RUN="${DRY_RUN:-0}"

skip() {
  echo "SKIP: $1"
  exit 0
}

if [ -n "${PR_NUMBER:-}" ]; then
  N="$PR_NUMBER"
else
  [ -n "${BRANCH:-}" ] || skip "no branch name"
  N=$(gh api "repos/$REPO/pulls?state=open&head=${REPO%%/*}:$BRANCH" --jq '.[0].number // empty')
  [ -n "$N" ] || skip "no open pull request for $BRANCH"
fi

PR=$(gh api "repos/$REPO/pulls/$N")
HEAD_SHA=$(jq -r .head.sha <<<"$PR")
HEAD_REPO=$(jq -r .head.repo.full_name <<<"$PR")
AUTHOR=$(jq -r .user.login <<<"$PR")
REF=$(jq -r .head.ref <<<"$PR")

[ "$(jq -r .draft <<<"$PR")" = "false" ] || skip "#$N is a draft"
[ "$HEAD_REPO" = "$REPO" ] || skip "#$N comes from a fork"
[ "$HEAD_SHA" = "$SHA" ] || skip "checks ran on ${SHA:0:7} but #$N is now at ${HEAD_SHA:0:7}"

KIND=""
if [ "$AUTHOR" = "github-actions[bot]" ] && [[ "$REF" == release-please--* ]]; then
  while read -r f; do
    case "$f" in
      pyproject.toml | CHANGELOG.md | .release-please-manifest.json) ;;
      *) skip "release PR #$N changes $f, which is not a version file" ;;
    esac
  done < <(gh api "repos/$REPO/pulls/$N/files" --paginate --jq '.[].filename')
  KIND=release
elif [ "$AUTHOR" = "dependabot[bot]" ]; then
  MESSAGES=$(gh api "repos/$REPO/pulls/$N/commits" --paginate --jq '.[].commit.message')
  TYPES=$(grep -oE 'update-type: version-update:semver-[a-z]+' <<<"$MESSAGES" | sort -u || true)
  [ -n "$TYPES" ] || skip "#$N has no update type, so it is left for a human"
  if grep -vqE 'semver-(patch|minor)$' <<<"$TYPES"; then
    skip "#$N needs a human review: $(tr '\n' ' ' <<<"$TYPES")"
  fi
  KIND=dependabot
else
  skip "#$N is not a release or Dependabot pull request (author: $AUTHOR)"
fi

RUNS=$(gh api "repos/$REPO/commits/$SHA/check-runs?per_page=100" --jq '.check_runs')
for name in $REQUIRED; do
  conclusion=$(jq -r --arg n "$name" '[.[] | select(.name == $n)] | sort_by(.started_at) | last | .conclusion // "missing"' <<<"$RUNS")
  [ "$conclusion" = "success" ] || skip "required check '$name' is $conclusion on #$N"
done

if [ "$DRY_RUN" = "1" ]; then
  echo "WOULD MERGE #$N ($KIND)"
  exit 0
fi

# The sha makes GitHub refuse the merge if anyone pushed to the branch meanwhile.
gh api -X PUT "repos/$REPO/pulls/$N/merge" -f merge_method=squash -f sha="$SHA" --jq '"merged: " + (.merged | tostring)'
echo "MERGED #$N ($KIND)"

# Merges made with the built in token do not start other workflows, so ask for the release.
if [ "$KIND" = "release" ]; then
  gh workflow run release.yml --repo "$REPO" --ref main
  echo "Started the release workflow."
fi
