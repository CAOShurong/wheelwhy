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
    ignore_generated = shutil.ignore_patterns("__pycache__", "*.pyc")
    with tempfile.TemporaryDirectory(prefix="wheelwhy-pyz-") as temporary:
        root = Path(temporary)
        shutil.copytree(source, root / "wheelwhy", ignore=ignore_generated)
        shutil.copytree(
            Path(packaging.__file__).parent, root / "packaging", ignore=ignore_generated
        )
        wheelwhy_license = root / "wheelwhy" / "_licenses" / "wheelwhy" / "LICENSE"
        wheelwhy_license.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(project / "LICENSE", wheelwhy_license)
        with (root / "__main__.py").open("w", encoding="utf-8", newline="\n") as entrypoint:
            entrypoint.write("from wheelwhy.cli import main\n\nraise SystemExit(main())\n")
        output.parent.mkdir(parents=True, exist_ok=True)
        zipapp.create_archive(
            root,
            output,
            interpreter="/usr/bin/env python3",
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
