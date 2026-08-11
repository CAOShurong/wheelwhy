# WheelWhy

[![CI](https://github.com/CAOShurong/wheelwhy/actions/workflows/ci.yml/badge.svg)](https://github.com/CAOShurong/wheelwhy/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.9–3.14](https://img.shields.io/badge/python-3.9%E2%80%933.14-3776AB.svg)](pyproject.toml)

**Stop guessing which part of a Python wheel is incompatible.** WheelWhy explains the Python,
ABI, and platform decision separately, checks the wheel's internal metadata, and can select the
best wheel from a release directory. It never installs the wheel or sends project data anywhere.

![WheelWhy terminal demonstration](docs/explain.png)

The screenshot uses synthetic demo wheels created by [`scripts/make_demo_wheels.py`](scripts/make_demo_wheels.py).

## The problem

`pip` can reject a local artifact with one sentence:

```text
ERROR: ... is not a supported wheel on this platform.
```

That sentence hides distinct fixes: use the right Python, download the right CPU build, choose a
compatible operating-system wheel, avoid a debug ABI, or repair contradictory wheel metadata.
[pip issue #10793](https://github.com/pypa/pip/issues/10793) has requested cause-specific errors
since January 2022 and remains open. The issue documents five independent causes; the same failure
continues to recur in [recent user reports](https://www.reddit.com/r/ROCm/comments/1qoqw8a/error_message_unsupported_wheel_when_downloading/).

WheelWhy turns the declared tag/metadata decision into inspectable evidence:

```console
$ wheelwhy explain tensor_demo-1.0-cp313-cp313-win_amd64.whl \
    --python 3.12 --platform win_amd64
WheelWhy  BLOCKED
tensor_demo-1.0-cp313-cp313-win_amd64.whl
Declared tags/metadata: NO MATCH for CPython 3.12 on win_amd64

  x Python   cp313
  x ABI      cp313
  + Platform win_amd64

Next
  1. Use the Python family/version named by the wheel, or obtain a cp312 or py3 wheel.
  2. Obtain a wheel built for this interpreter ABI (cp312), abi3, or none.
```

## Install

WheelWhy has one runtime dependency: PyPA's [`packaging`](https://github.com/pypa/packaging), the
same maintained tag implementation used throughout Python packaging.

Install the verified wheel from the latest GitHub release:

```powershell
python -m pip install https://github.com/CAOShurong/wheelwhy/releases/download/v0.1.0/wheelwhy-0.1.0-py3-none-any.whl
```

Or download the self-contained zipapp and run it without installing:

```powershell
python wheelwhy.pyz doctor
python wheelwhy.pyz explain path\to\package.whl
```

Release assets include `SHA256SUMS` and GitHub build-provenance attestations. WheelWhy is not yet
published on PyPI; `pip install wheelwhy` is therefore **not** a documented install path.

## Use

### Explain a real wheel on this machine

```console
wheelwhy package-1.0-cp312-cp312-win_amd64.whl
```

The `explain` subcommand is optional when the first argument is a wheel path.

### Explain only a filename

```console
wheelwhy explain package-1.0-cp312-cp312-win_amd64.whl --filename
```

`--filename` is explicit because a misspelled path should not silently become a successful
filename-only check. Archive metadata is marked uninspected in this mode.

### Test a different target

```console
wheelwhy explain package.whl --python 3.12 --platform manylinux_2_17_x86_64
wheelwhy explain package.whl --python 3.10 --implementation pp \
  --abi pypy310_pp73 --platform manylinux_2_17_x86_64
```

Synthetic targets are driven by explicit wheel platform tags. WheelWhy does not pretend to detect
a remote machine's libc, macOS deployment target, or CPU.

### Choose from a release directory

```console
wheelwhy choose dist/
wheelwhy choose dist/ --python 3.12 --platform win_amd64 --json
```

The selected wheel is the compatible artifact with the highest preference in `packaging.tags`.
Rejected candidates retain per-axis reasons.

![WheelWhy selecting the best release artifact](docs/choose.png)

### Inspect the current target

```console
wheelwhy tags --limit 30
wheelwhy doctor --json
```

## Exit codes and automation

| Code | Meaning |
| ---: | --- |
| `0` | The wheel or at least one candidate matches the selected target's declared tags/metadata. |
| `1` | Valid input, but declared tags/metadata do not match or no candidate matches. |
| `2` | Invalid filename, missing input, unreadable archive, or invalid target arguments. |

`--json` emits `schema_version: 1` and sends expected incompatibility results to stdout. Human input
errors go to stderr; JSON input errors remain JSON on stdout for reliable automation.

## What is checked

- The complete wheel tag triple, in installer preference order.
- The Python/interpreter, ABI, and platform axes as separate evidence.
- `Requires-Python` against the selected target.
- Filename project/version against `.dist-info/METADATA`.
- Filename tags against `.dist-info/WHEEL` `Tag` fields.
- A 1 MiB read limit for each inspected metadata member; wheel contents are never extracted or run.

## Boundaries

WheelWhy explains **declared tag and inspected-metadata compatibility** using PyPA `packaging`. It
does not call pip or uv's complete resolver and does not claim exact behavioral equivalence with
either installer. Index selection, dependency resolution, yanked releases, build policy, installer
version, and other installer checks can still change the outcome. It also does not prove that native
code is safe or functional, inspect shared-library dependencies, repair/build/install wheels, or
replace testing on real target systems. A malicious or incorrectly compiled binary can carry
plausible tags. Use
[`auditwheel`](https://github.com/pypa/auditwheel),
[`delocate`](https://github.com/matthew-brett/delocate), or platform testing for those jobs.

The design decision and alternative comparison are documented in
[`docs/RESEARCH.md`](docs/RESEARCH.md). Security reporting is in [`SECURITY.md`](SECURITY.md).

## Develop

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
.\.venv\Scripts\python -m pytest --cov=wheelwhy --cov-report=term-missing
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m mypy
.\.venv\Scripts\python -m build
```

See [`CONTRIBUTING.md`](CONTRIBUTING.md) for the compatibility-fixture rules and contribution flow.

## License

WheelWhy is available under the [MIT License](LICENSE). The self-contained zipapp bundles PyPA
`packaging` and its upstream license notices.
