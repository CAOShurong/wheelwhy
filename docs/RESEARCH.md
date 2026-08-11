# Research and project selection

Research was performed on 2026-08-11 before implementation. WheelWhy was selected only after a
broader developer-reliability scan rejected two weaker lanes: PATH shadowing now has a purpose-built
new entrant, `whichway`, and Docker Compose already exposes interpolation values through
`docker compose config --environment`. Neither justified another clone.

## Evidence of the wheel-diagnosis gap

The wheel specification encodes installability as three fields—Python, ABI, and platform—in the
filename. The [PyPA compatibility-tag specification](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/)
also defines compressed tag sets and stable-ABI behavior. Installers compare the wheel's expanded
tag triples with the target interpreter's ordered supported tags.

The gap is not the absence of this mechanism; it is the absence of a small explanation layer:

- [pypa/pip#10793](https://github.com/pypa/pip/issues/10793) is an open, accepted feature request
  labeled “awaiting PR.” A binary-wheel maintainer lists wrong interpreter, OS, OS version, CPU,
  and debug ABI as five causes hidden behind the same error.
- A long-lived [Stack Overflow question](https://stackoverflow.com/questions/38866758/filename-whl-is-not-a-supported-wheel-on-this-platform)
  sends users to manually inspect the large `pip debug --verbose` tag list.
- A [2026 ROCm report](https://www.reddit.com/r/ROCm/comments/1qoqw8a/error_message_unsupported_wheel_when_downloading/)
  again reached the same message because the wrong Python was active. This is anecdotal evidence,
  but it shows the failure remains current rather than merely historical.
- The [wheel format guide](https://packaging.python.org/en/latest/discussions/package-formats/)
  explains what `py3-none-any` means, confirming that the filename contains enough evidence for a
  deterministic first diagnosis.

## Maintained alternatives

| Alternative | License | What it does well | Why the gap remains | Adoption / migration cost |
| --- | --- | --- | --- | --- |
| `pip` and `pip debug --verbose` | MIT | Installer of record; prints the target's supported tags. | The rejection remains generic; users manually compare tag lists. `pip debug` is diagnostic output rather than a stable, reason-structured API. | Already installed, but output interpretation is manual. |
| PyPA `packaging.tags` | Apache-2.0 or BSD-2-Clause | Canonical maintained API for generating and parsing compatibility tags. | It is a library, not an end-user explanation or release-directory selector. | One small pure-Python dependency. WheelWhy reuses it. |
| `uv` | Apache-2.0 or MIT | Fast package manager; validates filename/metadata consistency and resolves required environments. | It owns the full install/resolve workflow, not a read-only per-axis explanation for an arbitrary local wheel. | Larger tool and workflow migration if the user only needs diagnosis. |
| `auditwheel` | MIT | Inspects and repairs Linux binary wheels and external ELF dependencies. | Linux-focused binary repair does not explain Python/ABI/platform mismatch on Windows or macOS. | Requires platform-specific native-wheel workflow. |
| `cibuildwheel` | BSD-2-Clause | Builds and tests wheel matrices in CI across Linux, macOS, and Windows. | Prevents missing artifacts; does not explain an end user's rejected local file. | CI adoption and build capacity rather than a local read-only check. |
| `check-wheel-contents` | MIT | Finds unwanted, missing, or misplaced archive contents. | Content quality and target compatibility are different questions. | Multiple Python dependencies; complementary, not substitutable. |

Repository activity was checked through the GitHub API on 2026-08-11. All six alternatives above
had current 2026 repository activity; this project does not rely on abandonment as its rationale.
The point is task separation, not superiority over those tools.

### Reproducible alternative experiment

The synthetic fixtures in `scripts/make_demo_wheels.py` were exercised on Windows AMD64 with
CPython 3.13.1 on 2026-08-11:

- `pip 26.2.1 install --dry-run --no-deps` rejected the CPython 3.12 wheel with exit `1` and the
  generic `is not a supported wheel on this platform` message.
- `pip 26.2.1 debug --verbose` returned exit `0`, a warning that its output/options may change, and
  45 ordered target tags beginning with `cp313-cp313-win_amd64`. It supplies authoritative raw
  evidence, but the caller must compare it with the wheel.
- `uv 0.12.3 pip install --dry-run --no-deps` gave materially better diagnostics than pip: it named
  the missing `cp313` Python tag for a CPython 3.12 wheel and identified Linux-versus-Windows for a
  `manylinux_2_17_x86_64` wheel. For a synthetic `cp313-cp312-win_amd64` ABI mismatch, however, it
  reported no matching Python version tag rather than isolating the ABI axis.

This narrows WheelWhy's defensible gap. It is not “the only tool with useful errors.” Its distinct
contract is a read-only filename/archive explainer with the same three axes on every run, stable
JSON and exit codes, explicit metadata contradictions, and best-candidate selection without
adopting a package manager. The experiment records observed versions, not a permanent claim about
future pip or uv behavior.

## Selected scope

WheelWhy composes `packaging.tags` and adds four deliberately narrow behaviors. It does not call
pip or uv's full resolver and does not claim exact behavioral equivalence with either installer:

1. Explain Python, ABI, and platform evidence separately while still deciding on the full tag
   triple.
2. Check `Requires-Python` and contradictions between the filename and internal metadata.
3. Rank compatible candidates from a directory using installer preference order.
4. Emit stable JSON and documented exit codes without installing, extracting, or executing wheel
   contents.

This scope keeps operating cost at zero: there is no server, account, telemetry, registry query, or
database. Installation is one universal wheel or one self-contained zipapp. Migration cost is also
low because it wraps existing artifacts and does not alter package-manager configuration.

## Security and failure modes

- Tags can lie. A passing result is not native-code validation or a runtime test.
- Synthetic targets are only as correct as the explicit platform tag supplied by the user.
- A wheel can be a hostile ZIP. WheelWhy never extracts or imports it and caps each metadata read at
  1 MiB, but callers should still avoid granting the process unnecessary filesystem rights.
- Future tag standards can change. Bounding `packaging` to the tested major range and running CI on
  CPython 3.9–3.14 makes drift visible; dependency updates remain reviewable.

## Acceptance criteria

- A wheel whose declared tags and inspected metadata match returns `0` with the matching tag and
  preference rank.
- Python/ABI/platform mismatch and `Requires-Python` mismatch return `1` with distinct reasons.
- Invalid/missing/corrupt input returns `2` without a traceback.
- A directory containing mixed artifacts selects the best compatible wheel and lists rejections.
- Human and JSON modes are tested; the wheel and zipapp are installed/run from clean environments.
- CI covers Windows, macOS, and Linux; release assets are downloaded and hash-verified after
  publication.
