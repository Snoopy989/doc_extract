# GitHub setup

This repo is public, so anyone can read it and open pull requests. Do these once. Settings are not copied by anything, so redo them for any repo made like this one.

1. **Settings, Actions, General, Workflow permissions:** choose "Read repository contents and packages permissions", and tick "Allow GitHub Actions to create and approve pull requests". Release pull requests cannot open without the second.
2. **Settings, Actions, General, Fork pull request workflows:** choose "Require approval for all outside collaborators".
3. **Settings, General, Pull Requests:** tick "Automatically delete head branches".
4. **Settings, Advanced Security:** turn on Dependabot alerts and security updates, secret scanning, push protection and private vulnerability reporting.
5. **Settings, Rules, Rulesets:** choose New ruleset, then Import a ruleset, and upload `.github/rulesets/main.json`. It restricts deletions, blocks force pushes, requires a pull request (0 approvals, squash only) and requires the `check` and `secrets` checks. Import it after CI has run once, so the checks exist. Rulesets are free on public repos.
6. **On your computer:** `pip install pre-commit && pre-commit install`.

Release and Dependabot pull requests merge themselves once every check passes and the change touches only version files (releases) or is a patch or minor update (Dependabot). To pause that, add a repository variable named `AUTOMERGE` with the value `off`. No token is needed.

## Running Docling for real

The first PDF or image read downloads Docling's models into the cache folder, so it needs network access to Hugging Face and a folder to keep them in. Set `DOC_EXTRACT_MODEL_CACHE` to that folder, and mount it as a volume in a container. For a GPU run, the machine needs an NVIDIA GPU, and PyTorch must be a CUDA build. With `DOC_EXTRACT_DEVICE=gpu` and no GPU, extraction stops with an error. Set `DOC_EXTRACT_DEVICE=cpu` only on purpose. The retry ladder also fetches the EasyOCR models into the same folder, and a page that stays poor is flagged in the result.

Never commit real documents, secrets or model files. Tests build their own files.
