# Branching and builds

This file records how this repository spends GitHub Actions minutes, which branching
approach was chosen and why, and how merges are batched. It is written for Phillip and
for Claude: read it before changing a workflow, opening a pull request, or merging.

Decided on 2026-12-12. The same file exists in `analytics-app-template`, `rag-worker` and
`doc_extract`; the Azure deploy repo has its own notes.

## The rule: hold pull requests and merge them in batches

Pull requests are **not merged one at a time**. They are held (reviewed, CI green, left open)
and merged together, so a batch produces **one release and one image build** instead of one
per pull request. Claude never merges a pull request on its own; Phillip says when a batch goes.

## How builds run today

This repository is **public**, so its runs on GitHub hosted standard runners do not use
Actions minutes. It is a Python library with no image; `rag-worker` installs it by git tag.

| Workflow | Trigger | What runs |
| --- | --- | --- |
| `ci.yml` | every pull request, every push to `main`, manual | `check` (ruff, mypy, pytest, `pip-audit`, package build) and `secrets` (gitleaks); `concurrency: ci-<ref>` cancels older runs |
| `release.yml` | every push to `main`, manual | release-please; then dispatches `ci.yml` on the release pull request, waits and merges it |
| | after a release is created | `publish-package`: builds the wheel and attaches it to the GitHub release |
| `automerge.yml` | when CI finishes | merges Dependabot patch and minor updates and release pull requests |
| `security.yml` | weekly, Monday | `pip-audit` |

Required checks on `main`: `check`, `secrets`. Only squash merges are allowed.

## Where today differs from the recommendation

1. **A release per merged `feat:` or `fix:`, not per batch.** Builds here are free, but every
   `doc_extract` release is a new tag that `rag-worker` must pin by hand, and moving that pin
   changes `pyproject.toml` in `rag-worker`, which triggers its image build. So batch here too,
   and move the `rag-worker` pin once per batch, inside the `rag-worker` batch.
2. There is no image, so there are no path filters; the CI here is cheap and needs none.

## The two options that were considered

**A. One `main` branch (chosen).** Pull requests run only the cheap checks (lint, type check,
tests, secret scan), with path filters so a docs only change skips the expensive jobs, and
`concurrency` so a new push cancels the old run. The expensive image build and publish runs
only when a release is tagged. Several merged pull requests become one release.

- Pros: one branch to keep in sync, no promotion merges, the fewest Actions minutes, fits
  release-please and the auto merge scripts that already exist.
- Cons: no separate place to try a batch before it is released. The batch is tested on the
  pull requests and on `main`, and a bad release is fixed by a new release (or by pinning the
  previous version tag in the deployment).

**B. `dev` -> `test` -> `main` promotion.** Pull requests merge to `dev`. A bundle of work is
promoted from `dev` to `test` for staging, then from `test` to `main` in one go, and only `main`
builds and publishes the image.

- Pros: a staging gate, and batching is built into the flow.
- Cons: three long lived branches; every promotion is another pull request with its own CI run;
  promotions must use **merge commits, not squash**, or the branches drift apart and later
  promotions show old changes again (this repo's ruleset allows only squash today, so it would
  need changing); release-please, Dependabot and the auto merge script all assume `main` and
  would need reworking.

## Recommendation

Use **A**. Add a `test` branch (B without `dev`) only if a staging gate is needed later, for
example when a client deployment must be tried before a version is promoted. Deployments
already pin a version tag per client, which gives most of what a staging branch would.

## Batched releases (recommended) and how to do it today

The recommended steady state: merged pull requests collect in the open release-please release
pull request (its version and changelog grow with each merge), and **merging that release pull
request is the one step that tags a version and builds the image**. One batch, one build.

Today the release pull request **merges itself** as soon as its CI passes (the last step of
`release.yml` calls `.github/scripts/automerge.sh`). So after almost every `feat:` or `fix:`
merge a release is cut and the publish job runs. If held pull requests are merged minutes
apart, each can become its own release. To get one release per batch today:

1. Set the repository variable `AUTOMERGE` to `off` (Settings, Secrets and variables, Actions,
   Variables). Note that this one switch pauses **both** the release pull request merge and the
   Dependabot auto merge; there is no setting today that stops only the release merge.
2. Merge every pull request in the batch (squash, as the ruleset requires). The release pull
   request collects all of them.
3. Merge the release pull request by hand once its checks pass. That push tags the version and
   runs the publish job once.
4. Set `AUTOMERGE` back to `on` (or delete the variable) if Dependabot should merge on its own again.

To make batched releases the default without pausing Dependabot, a later workflow change could
add a separate switch (for example a `RELEASE_AUTOMERGE` variable) checked only by the release
step in `release.yml` and by the `release` branch of `automerge.sh`. That change is **not** made
yet; this file only documents it.

## Changing this

Workflow files were not changed when this was written. If a gap listed above is closed,
update this file in the same pull request, so it keeps describing what the repository
actually does.

## Pull requests: one CI run per batch

Standing rule from Phillip (also in [CLAUDE.md](../CLAUDE.md) at the repo root, so AI
agents pick it up): do not open stacked pull requests that each run CI. Collect a batch
on one integration branch (merge, not rebase), run the checks locally before pushing,
push sparingly to a branch with an open pull request, and open one pull request into
`main` per batch. Never merge into `main` without Phillip.
