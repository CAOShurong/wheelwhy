# Security policy

## Supported versions

Security fixes are provided for the latest tagged release.

## Report a vulnerability

Please use GitHub's private vulnerability reporting for this repository. Do not open a public issue
for an unpatched vulnerability. Include a minimal wheel or filename, the WheelWhy version, operating
system, Python version, expected behavior, and impact. Synthetic metadata is preferred; remove
secrets and proprietary binaries.

If private reporting is unavailable, contact the maintainer through the email associated with the
GitHub profile and request a private channel before sharing exploit details.

## Threat model

Wheel files are untrusted ZIP archives. `explain` reads bounded `.dist-info` declarations;
`verify` additionally streams every recorded file to validate its digest and size. Neither command
extracts, imports, installs, or executes wheel contents, and WheelWhy makes no network requests.

Verification refuses encrypted archives, more than 100,000 members, more than 8 GiB declared
uncompressed content, metadata members over 1 MiB, and RECORD files over 16 MiB. It rejects unsafe
or phantom paths but does not resolve filesystem targets because nothing is extracted. RECORD
digests are limited to fixed-output SHA-2, SHA-3, or BLAKE2 algorithms with at least 256-bit output;
extendable-output hashes are rejected rather than invoked.

A compatibility or integrity pass is not a malware, publisher-identity, provenance,
shared-library, signature, or runtime-safety verdict. A malicious payload can have internally
consistent tags and hashes.
