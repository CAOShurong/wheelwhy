# Contributing

Bug reports, platform-tag edge cases, and small focused pull requests are welcome.

## Before opening an issue

Run `wheelwhy doctor --json` and include its output. For compatibility failures, include the wheel
filename and `wheelwhy explain ... --json`. Do not upload proprietary wheels or secrets; filename
mode is usually enough to reproduce a tag problem.

For integrity failures, include `wheelwhy verify ... --json` and replace proprietary payload bytes
with a minimal synthetic fixture while preserving the relevant WHEEL, METADATA, or RECORD shape.

## Development

Use Python 3.9 or newer and keep all fixtures synthetic:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest --cov=wheelwhy --cov-report=term-missing
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m mypy
```

Tests must cover the observable exit code and output, not only an internal function. A new
compatibility rule needs at least one passing and one failing fixture. Do not add real third-party
binaries to the repository; `tests/wheel_factory.py` creates minimal labeled fixtures with genuine
RECORD hashes. Integrity changes must include both a valid control and a corrupt or contradictory
fixture, plus the observable exit code.

## Pull requests

Keep changes scoped, explain the user-visible behavior, add tests, and update the README when the
CLI contract changes. By contributing, you agree that your contribution is licensed under MIT.
