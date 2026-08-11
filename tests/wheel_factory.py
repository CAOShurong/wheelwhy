"""Small valid wheel fixtures; all packages and values are synthetic."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def make_wheel(
    root: Path,
    filename: str,
    *,
    name: str = "demo",
    version: str = "1.0",
    internal_tag: str | None = None,
    requires_python: str | None = ">=3.9",
) -> Path:
    path = root / filename
    filename_tag = "-".join(path.stem.split("-")[-3:])
    tag = internal_tag or filename_tag
    dist_info = f"{name.replace('-', '_')}-{version}.dist-info"
    metadata = ["Metadata-Version: 2.4", f"Name: {name}", f"Version: {version}"]
    if requires_python:
        metadata.append(f"Requires-Python: {requires_python}")
    metadata.append("")
    wheel = [
        "Wheel-Version: 1.0",
        "Generator: wheelwhy-tests",
        "Root-Is-Purelib: false",
        f"Tag: {tag}",
        "",
    ]
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        archive.writestr("demo/__init__.py", "VALUE = 'clearly-labeled synthetic demo'\n")
        archive.writestr(f"{dist_info}/METADATA", "\n".join(metadata))
        archive.writestr(f"{dist_info}/WHEEL", "\n".join(wheel))
        archive.writestr(f"{dist_info}/RECORD", "")
    return path
