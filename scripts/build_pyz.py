"""Build a self-contained WheelWhy zipapp with the packaging dependency bundled."""

from __future__ import annotations

import argparse
import shutil
import tempfile
import zipapp
from pathlib import Path

import packaging


def build(output: Path) -> None:
    project = Path(__file__).resolve().parents[1]
    source = project / "src" / "wheelwhy"
    with tempfile.TemporaryDirectory(prefix="wheelwhy-pyz-") as temporary:
        root = Path(temporary)
        shutil.copytree(source, root / "wheelwhy")
        shutil.copytree(Path(packaging.__file__).parent, root / "packaging")
        output.parent.mkdir(parents=True, exist_ok=True)
        zipapp.create_archive(
            root,
            output,
            interpreter="/usr/bin/env python3",
            main="wheelwhy.cli:main",
            compressed=True,
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path, nargs="?", default=Path("dist/wheelwhy.pyz"))
    args = parser.parse_args()
    build(args.output.resolve())
    print(args.output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
