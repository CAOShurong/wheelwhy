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

Wheel files are untrusted ZIP archives. WheelWhy reads only `.dist-info/WHEEL` and
`.dist-info/METADATA`, limits each metadata member to 1 MiB, and never extracts, imports, installs,
or executes wheel contents. It makes no network requests. A compatibility pass is not a malware,
signature, shared-library, or runtime safety verdict.
