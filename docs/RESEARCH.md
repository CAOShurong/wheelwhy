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

## Post-0.1.0 integrity gap review

The next feature was selected through a second research and experiment pass on 2026-08-11. A first
candidate, portable target snapshots, was rejected for this release after exercising PEX 2.100.2.
PEX already emits a maintained `complete platform` JSON document through
`pex3 interpreter inspect --markers --tags`; its 45 ordered tags exactly matched WheelWhy on the
tested Windows CPython 3.13 interpreter. Importing that format may still be useful interoperability,
but it was not the strongest differentiated gap.

The stronger failure was local and reproducible. WheelWhy 0.1.0 returned exit `0` for synthetic
wheels with an empty `RECORD`, no WHEEL `Tag`, `Wheel-Version: 9.9`, or duplicate conflicting
METADATA `Name` fields. A non-ZIP file with a valid wheel filename returned `1`, contradicting the
documented unreadable-input exit `2`.

This matters beyond synthetic linting:

- [pip #13873](https://github.com/pypa/pip/issues/13873), opened in March 2026 and still open with
  `state: awaiting PR` when checked, documents phantom RECORD rows surviving installation and later
  targeting unrelated files during uninstall or upgrade.
- [pip #7982](https://github.com/pypa/pip/issues/7982) and
  [pip #6198](https://github.com/pypa/pip/issues/6198) remain open requests for stricter wheel and
  RECORD validation.
- [uv #17711](https://github.com/astral-sh/uv/issues/17711) documents real PyTorch and NVIDIA wheels
  whose filename and internal WHEEL tags disagreed, causing repeated uninstall/reinstall behavior.
- [PEP 427](https://peps.python.org/pep-0427/) requires METADATA, WHEEL, and RECORD and specifies
  SHA-256-or-stronger hashes for recorded files.

### Maintained integrity alternatives

Versions, licenses, Python requirements, dependency declarations, and repository activity were
checked through the PyPI and GitHub APIs on 2026-08-11.

| Alternative | Version / license | What is reused or remains complementary | Why WheelWhy still has a narrow role |
| --- | --- | --- | --- |
| [`wheel`](https://github.com/pypa/wheel) | 0.47.0 / MIT | `WheelFile` validates RECORD while members are read; `wheel info` and `wheel unpack` were exercised against the malformed fixtures. | It stops at the first error; full verification is tied to reading/unpacking and does not combine stable all-errors JSON with target-tag diagnosis. |
| [`installer`](https://installer.pypa.io/en/stable/api/sources/) | 1.0.1 / MIT | Its source API exposes `validate_record`; it is the closest library-level installer primitive. | It targets installer authors, requires Python 3.10+, and does not provide WheelWhy's end-user compatibility explanation or stable issue taxonomy. |
| [`check-wheel-contents`](https://github.com/jwodder/check-wheel-contents) | 0.6.3 / MIT | Strong wheel layout and content-policy checks. | It brings attrs, click, pydantic, packaging, and wheel-filename and does not stream every archive member against RECORD hashes. |
| [`pydistcheck`](https://github.com/jameslamb/pydistcheck) | 0.11.3 / BSD-3-Clause | Distribution portability, size, and suspicious-content checks. | It is a broader complementary linter, not a target compatibility plus RECORD contract verifier. |
| [`twine check`](https://twine.readthedocs.io/en/stable/index.html#twine-check) | 7.0.0 / Apache-2.0 | Essential upload/readme validation. | Its larger upload/network stack and rendered-description focus do not validate RECORD integrity. |
| `auditwheel`, `delocate`, `delvewheel`, `abi3audit` | Maintained specialist tools | ELF, Mach-O, PE/DLL, and CPython stable-ABI analysis respectively. | Reimplementing binary dependency or ABI analysis would duplicate deeper platform-specific tools. |

The implementation therefore reuses supported `packaging.metadata` and `packaging.tags` APIs and
uses only standard-library ZIP, CSV, base64, and hashing primitives for deterministic aggregation.
It does not add another runtime dependency or copy installer internals. The migration cost remains
one optional command in an existing WheelWhy installation; operating cost remains zero and local.
The validator does not claim pip or uv equivalence, publisher identity, malware detection, binary
ABI correctness, or provenance.

## Post-0.2.0 index-availability gap review

A third research pass asked a different everyday question: before obtaining a local wheel, can a
developer get a deterministic answer for why one indexed release has no ready-to-install wheel for
an explicit target? This was selected only after two nearby ideas were rejected. A wheel-coverage
matrix overlaps maintained `wheel-matrix` and cibuildwheel build identifiers, while installed-
environment drift overlaps `pip inspect`, `pip check`, uv, and dependency-audit tools.

The remaining gap is narrower than a resolver. PyPI's PEP 691 response already provides filenames,
`Requires-Python`, yanked state, versions, hashes, and project status in JSON designed to be parsed
with the standard library. The specification explicitly says file order is unspecified, so stable
diagnostic output must impose its own ordering.

The user pain and limitations are documented in both installer projects:

- [pip #10421](https://github.com/pypa/pip/issues/10421) remains an open umbrella request for
  errors that identify whether the package, network, index page, or platform caused failure.
- [pip #11664](https://github.com/pypa/pip/issues/11664) documents that pip's cross-target index
  flags do not redefine dependency-marker evaluation, making a full resolver-equivalence claim
  especially misleading.
- [uv #18169](https://github.com/astral-sh/uv/issues/18169), opened in 2026 and still open when
  checked, shows a real Alpine/musllinux case where an otherwise detailed wheel-availability hint
  listed a manylinux wheel that was not actually compatible with the musl target.

### Maintained availability alternatives

Versions, licenses, dependencies, and behavior were checked from official documentation, PyPI JSON,
repositories, and real commands on 2026-08-11.

| Alternative | Version / license / weight | Strength | Why a small ledger remains useful |
| --- | --- | --- | --- |
| [`pip index versions`](https://pip.pypa.io/en/stable/cli/pip_index/) | pip 26.2.1 / MIT / already present for pip users | Accepts Python, ABI, implementation, and platform filters and can emit JSON. | The observed JSON listed versions that survived filtering, not the rejected files and their per-axis reasons. It remains the installer of record, and WheelWhy does not replace it. |
| [`uv pip compile`](https://docs.astral.sh/uv/concepts/resolution/) | uv 0.12.3 / Apache-2.0 or MIT / standalone package manager | Produced strong `Requires-Python` and missing-platform explanations in the real experiments. | It performs resolution and Python discovery. The tested cross-Python command downloaded a 21.7 MiB CPython 3.9 runtime before resolving; adopting that workflow is disproportionate when only a one-project metadata ledger is wanted. |
| [`pypi-simple`](https://pypi.org/project/pypi-simple/) | 1.8.0 / MIT / requests, Beautiful Soup, Pydantic, mailbits, packaging | Maintained, typed Simple API client with broad HTML/JSON support. | Those dependencies and client breadth are unnecessary for one bounded JSON GET; the standard explicitly supports standard-library parsing. |
| [`unearth`](https://pypi.org/project/unearth/) | 0.18.2 / MIT / httpx and packaging | Maintained package finder with index and candidate semantics. | Reusing finder/resolver policy would invite installer-equivalence claims and add an HTTP stack. WheelWhy only consumes declared evidence. |
| [`wheel-matrix`](https://pypi.org/project/wheel-matrix/0.4.0/) | 0.4.0 / MIT / Python 3.10+, httpx, defopt, packaging, wcwidth | Shows project wheel coverage as a matrix. | It answers coverage rather than one explicit target's rejection ledger and, in the observed run, hit the unauthenticated GitHub API rate limit while discovering CPython branches. |
| [`cibuildwheel`](https://cibuildwheel.pypa.io/en/latest/options/) | BSD-2-Clause / CI build system | Defines and builds intended interpreter/platform identifiers. | It is the right prevention tool for maintainers, not a read-only explanation of files already exposed by an index. |

The selected composition therefore adds no runtime dependency. It uses one standard-library HTTPS
request plus the existing PyPA `packaging` requirement parser, version parser, filename parser, and
tag implementation. Operating cost is one project metadata response; migration cost is one optional
subcommand. The explicit stop boundary is authenticated indexes, multiple-index precedence,
dependencies, extras, markers, direct URLs, artifact downloads, metadata sidecars, and source builds.

## Post-0.3.0 correlated-tag correction

A [pip maintainer review](https://github.com/pypa/pip/issues/10793#issuecomment-5257779219)
identified a real ambiguity in WheelWhy 0.3.0: a rejected `cp38-cp38-win_amd64` wheel on CPython
3.14 displayed `cp38` as a supported Python component because that value occurs in a different
supported triple, `cp38-abi3-win_amd64`. The reviewer explicitly did not claim to have run or
adopted WheelWhy; this correction treats the comment as technical feedback only.

The official sources support the narrower interpretation:

- The [PyPA compatibility-tag specification](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/#use)
  says installers maintain an ordered list of Python/ABI/platform tuples and install a wheel only
  when one expanded complete tag is in that list.
- The [`packaging.tags.cpython_tags` contract](https://packaging.pypa.io/en/latest/tags.html#packaging.tags.cpython_tags)
  generates older CPython interpreter values only with the stable ABI. For a CPython 3.14 Windows
  target this includes `cp38-abi3-win_amd64`, not `cp38-cp38-win_amd64`.
- pip's [`Wheel.supported`](https://github.com/pypa/pip/blob/main/src/pip/_internal/models/wheel.py)
  checks whether the set of complete wheel tags intersects the target tag set; its preference
  method ranks those same complete tags.

The resulting contract keeps the complete-tag verdict and preference rank authoritative. A `+`
axis now means that the value participates in an actual matching complete tag; `~` means it appears
only in other supported complete tags, which are shown as bounded evidence; `x` means no supported
complete tag uses it. Suggestions name complete valid triples and warn against relabeling a wheel
unless the resulting tag truthfully describes its contents.

### Reproducible index experiments

Against live PyPI on 2026-08-11:

- `numpy==2.0.2` for CPython 3.9 / `win_amd64` returned `0` and named the matching wheel.
- `numpy==2.3.0` for that target returned `1`; all 51 files were excluded by
  `Requires-Python >=3.11`, including the source distribution, and no artifact was downloaded.
- `torch==2.8.0` for CPython 3.13 / `win_arm64` returned `1` and reported platform mismatch for all
  24 wheels, with ABI mismatch as additional evidence on 16 older-Python wheels.
- A deliberately nonexistent project returned the stable `project.not_found` result and exit `1`;
  an HTTP index URL returned input-error exit `2`.

Deterministic fixtures reverse the server's file order and cover yanked files, source-only releases,
all three tag axes, invalid `Requires-Python`, malformed filenames/JSON/schema/API versions,
oversized responses, 404, 401/403, TLS/network failures, and the `0/1/2` CLI contract. Live index
contents are time-varying evidence; the fixtures define the regression contract.

## Selected scope

WheelWhy composes `packaging.tags` and adds five deliberately narrow behaviors. It does not call
pip or uv's full resolver and does not claim exact behavioral equivalence with either installer:

1. Explain Python, ABI, and platform evidence separately while still deciding on the full tag
   triple.
2. Check `Requires-Python` and contradictions between the filename and internal metadata.
3. Rank compatible candidates from a directory using installer preference order.
4. Emit stable JSON and documented exit codes without installing, extracting, or executing wheel
   contents.
5. Make one bounded PEP 691 request to explain candidate rejection for one project requirement and
   one explicit target without downloading artifacts or resolving dependencies.

This scope requires no WheelWhy server, account, telemetry, or database. Local commands remain
offline; only `availability` makes its explicit single registry query. Installation is one universal
wheel or one self-contained zipapp. Migration cost remains low because it does not alter package-
manager configuration.

## Security and failure modes

- Tags can lie. A passing result is not native-code validation or a runtime test.
- Synthetic targets are only as correct as the explicit platform tag supplied by the user.
- A wheel can be a hostile ZIP. WheelWhy never extracts or imports it and caps each metadata read at
  1 MiB, but callers should still avoid granting the process unnecessary filesystem rights.
- Index responses are untrusted and time-varying. `availability` accepts only anonymous HTTPS JSON,
  caps the response at 8 MiB, limits timeouts to 60 seconds, validates the API major and project
  name, sorts all evidence, and never dereferences artifact URLs.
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
