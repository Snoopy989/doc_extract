# Instructions for coding agents

This repository is doc_extract, the extraction package for documents (PDF, Word, PowerPoint and images). It is being rebuilt on Docling as the only extractor. It does extraction only: no database, no chunk storage, no embeddings.

## Before you finish any task

Run these from the repository root. All of them must pass.

1. `pip install -e ".[dev]"`
2. `ruff check .`
3. `ruff format --check .`
4. `mypy`
5. `pytest` (coverage must stay at 95 percent or higher)

## Pull requests

1. One issue is one pull request. Do not add work from other issues.
2. The pull request title starts with a conventional commit prefix: `feat:` for a feature, `fix:` for a fix, `docs:` for documentation only, `chore:` or `ci:` for upkeep. A breaking change uses `feat!:` and says what breaks. Squash merges use the title, and Release Please builds the version and changelog from it.
3. Update the docs in the same pull request: README, SETUP, ENHANCEMENTS and any env example that the change touches.
4. In the description, say what you tried, what you could not try, and what a person must check by hand.

## Do not change

1. Version numbers, CHANGELOG.md, `.release-please-manifest.json` and `release-please-config.json`. Release Please owns them.
2. Anything under `.github/workflows`, `.github/rulesets` or `.github/scripts`, unless the issue says to.
3. Dependency pins for Docling, PyTorch and the other machine learning packages, unless the issue says to.

## Rules for the code

1. Never commit secrets, keys, model files or large test files. Models download on first run into a cache folder that the caller sets.
2. Tests must run on a plain CPU runner with no GPU and no network. Use small sample files and stubs for the embedder, the grader and Docling itself where needed. The GPU path is checked by a person on the Unraid server, so list it in the pull request description.
3. When extraction cannot do what the settings ask for, raise a structured error that says what was asked for and what was found. Never fall back quietly to something else.
4. Keep type hints strict. Keep functions small, and put a short docstring on each public function.

## Writing style

1. Write plain, short sentences in docs, comments, commit messages and pull request text.
2. Do not use dashes in prose: no hyphens used as punctuation and no long dashes. Use a comma, a period or the word "to" instead. Hyphens inside code, file names, flags and package names are fine.

## When the issue is unclear

If the issue disagrees with the code, or a decision is missing, stop and ask in a comment on the issue. Do not guess on anything that changes behavior or the database.
