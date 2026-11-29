# GitHub setup

This repo is public, so anyone can read it and open pull requests. Do these once. Settings are not copied by anything, so redo them for any repo made like this one.

1. **Settings, Actions, General, Workflow permissions:** choose "Read repository contents and packages permissions", and tick "Allow GitHub Actions to create and approve pull requests". Release pull requests cannot open without the second.
2. **Settings, Actions, General, Fork pull request workflows:** choose "Require approval for all outside collaborators".
3. **Settings, General, Pull Requests:** tick "Automatically delete head branches".
4. **Settings, Advanced Security:** turn on Dependabot alerts and security updates, secret scanning, push protection and private vulnerability reporting.
5. **Settings, Rules, Rulesets:** new branch ruleset named `main`, Active, targeting the default branch. Tick restrict deletions, block force pushes, and require a pull request with 0 approvals. Add "require status checks" with `check` and `secrets` once CI has run once. Rulesets are free on public repos.
6. **On your computer:** `pip install pre-commit && pre-commit install`.

Release and Dependabot pull requests merge themselves once every check passes and the change touches only version files (releases) or is a patch or minor update (Dependabot). To pause that, add a repository variable named `AUTOMERGE` with the value `off`. No token is needed.

Never commit real documents or secrets. Tests build their own files.
