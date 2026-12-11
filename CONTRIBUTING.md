# Contributing to Prompt Regression Studio

Thanks for helping. Prompt Regression Studio is maintained by K11 Software Solutions and welcomes issues and pull requests.

## Before you start

- For anything bigger than a small fix, open an issue first so we can agree on the approach.
- Security problems go through [SECURITY.md](SECURITY.md), not issues.

## Development setup

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e . pytest
python -m pytest -q
```

## Pull requests

- Keep each pull request to one change, with tests for new behaviour.
- `python -m pytest -q` must pass; CI also runs the Action against the examples.
- Update the README or user manual when behaviour or options change, and add a line under
  **Unreleased** in [CHANGELOG.md](CHANGELOG.md).
- Use clear commit messages in the imperative ("Add SARIF output", not "Added").

## Licensing of contributions

By submitting a contribution you agree that it is licensed under the project's
[Apache License 2.0](LICENSE) (section 5 of the license), and that you have the right to submit it.

## Releases

Maintainers release by pushing a tag `vX.Y.Z`. The release workflow runs the tests, publishes a GitHub
release and moves the major tag (for example `v0`) so `uses: K11-Software-Solutions/prompt-regression-studio@v0` picks it up.
