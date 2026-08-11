# Changelog

All notable changes are documented here. The format is based on Keep a Changelog and releases use
semantic versioning.

## [0.3.0] - 2026-08-11

### Added

- `wheelwhy availability REQUIREMENT` for a one-request PEP 691 wheel-candidate rejection ledger.
- Stable yanked, `Requires-Python`, source-distribution, Python, ABI, platform, malformed-file,
  missing-release, and project-404 reason codes.
- The newest compatible wheel release within the same requirement as actionable fallback evidence.
- Bounded anonymous index access with an 8 MiB response cap and 60-second maximum timeout.

### Security

- HTTPS-only index URLs reject embedded credentials, query strings, fragments, unsafe redirects,
  authentication challenges, unsupported media/API versions, and oversized responses.
- Index analysis never downloads artifact or metadata-sidecar URLs and does not resolve dependencies.

### Fixed

- The self-contained zipapp now propagates the CLI's documented `0`, `1`, and `2` process exit
  codes instead of turning every result into exit `0`.

## [0.2.0] - 2026-08-11

### Added

- `wheelwhy verify` for non-extracting wheel structure, Core Metadata, and `RECORD` validation.
- Stable integrity issue codes with deterministic human and JSON output.
- SHA-256-or-stronger hash, size, manifest coverage, duplicate, phantom, and unsafe-path checks.
- Explicit member-count, uncompressed-size, metadata-size, and RECORD-size safety limits.
- Automated license-content checks for both wheel and self-contained zipapp artifacts.
- A tested `packaging>=26` lower bound for validating current Core Metadata 2.5 artifacts.

### Changed

- Unreadable or corrupt wheel archives now consistently return input-error exit code `2`.
- Lightweight `explain` rejects missing tags, unsupported wheel-format majors, invalid
  `Root-Is-Purelib`, and repeated singleton metadata headers.
- Synthetic test wheels now contain real hashed `RECORD` rows.
- Success output now counts only payload members whose RECORD hash and size were both verified.

## [0.1.0] - 2026-08-11

### Added

- Per-axis Python, ABI, and platform explanations backed by PyPA `packaging`.
- Current and explicit synthetic targets.
- `Requires-Python` and internal wheel metadata consistency checks.
- Best-candidate selection for a wheel directory.
- Stable JSON schema version 1 and documented exit codes.
- Self-contained zipapp release path with bundled upstream license notices.
