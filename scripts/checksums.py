"""Write deterministic SHA-256 checksums for release artifacts."""

from __future__ import annotations

import hashlib
from pathlib import Path


def main() -> int:
    dist = Path("dist")
    output = dist / "SHA256SUMS"
    artifacts = [path for path in sorted(dist.iterdir()) if path.is_file() and path != output]
    lines = [f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}" for path in artifacts]
    output.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
