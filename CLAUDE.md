# Working rules for this repo (people and AI agents)

These are standing rules from the repo owner (Phillip). Follow them without being asked.

## Pull requests and CI minutes

GitHub Actions minutes are paid and shared across this repo and the other template
repos (analytics-app-azure-template, analytics-app-template, rag-worker, doc_extract). So:

1. **No stacked PRs that each run CI.** Do not open a chain of pull requests where
   each one triggers its own CI run.
2. **One integration branch per batch.** Collect related work on one branch (merge
   the pieces in, do not rebase), and open **one** pull request from it into `main`.
   One CI run per batch.
3. **Run the checks locally before every push** (lint, type check, tests; see the
   README and `.github/workflows/ci.yml` for the commands). Fix failures locally,
   not by pushing and waiting for CI.
4. **Push sparingly.** Every push to a branch with an open pull request starts CI
   again. Commit locally, push once when the batch is ready.
5. **Never merge into `main` without Phillip.** Only Phillip merges, and he merges
   several pull requests at once so the image is built once per batch.

More on builds and releases: [docs/BRANCHING_AND_BUILDS.md](docs/BRANCHING_AND_BUILDS.md).
