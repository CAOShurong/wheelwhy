"""Assert that release archives contain the licenses for bundled code."""

from __future__ import annotations

import argparse
from pathlib import Path
from zipfile import BadZipFile, ZipFile


def check(path: Path) -> None:
    project = Path(__file__).resolve().parents[1]
    packaging_license = (
        project / "src" / "wheelwhy" / "_licenses" / "packaging" / "LICENSE.BSD"
    ).read_bytes()
    packaging_notice = (
        project / "src" / "wheelwhy" / "_licenses" / "packaging" / "NOTICE.txt"
    ).read_bytes()
    with ZipFile(path) as archive:
        names = set(archive.namelist())
        expected = {
            "wheelwhy/_licenses/packaging/LICENSE.BSD": packaging_license,
            "wheelwhy/_licenses/packaging/NOTICE.txt": packaging_notice,
        }
        if path.suffix == ".whl":
            own_license = next(
                (name for name in names if name.endswith(".dist-info/licenses/LICENSE")), None
            )
            if (
                own_license is None
                or archive.read(own_license) != (project / "LICENSE").read_bytes()
            ):
                raise ValueError(f"{path.name}: WheelWhy MIT license is missing or changed")
        else:
            expected["wheelwhy/_licenses/wheelwhy/LICENSE"] = (project / "LICENSE").read_bytes()
        for member, source_bytes in expected.items():
            if member not in names or archive.read(member) != source_bytes:
                raise ValueError(f"{path.name}: {member} is missing or changed")
    print(f"{path}: bundled license check passed")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("artifacts", nargs="+", type=Path)
    args = parser.parse_args()
    try:
        for artifact in args.artifacts:
            check(artifact)
    except (BadZipFile, OSError, ValueError) as exc:
        parser.error(str(exc))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
