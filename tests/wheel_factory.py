"""Small valid wheel fixtures; all packages and values are synthetic."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def record_hash(data: bytes, algorithm: str = "sha256") -> str:
    digest = hashlib.new(algorithm, data).digest()
    encoded = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return f"{algorithm}={encoded}"


def write_raw_wheel(
    path: Path,
    members: list[tuple[str, bytes]],
    *,
    record_path: str,
    record_rows: list[tuple[str, str, str]] | None = None,
) -> Path:
    if record_rows is None:
        record_rows = [
            (name, record_hash(data), str(len(data)))
            for name, data in members
            if name != record_path and not name.endswith("/")
        ]
        record_rows.append((record_path, "", ""))
    record_stream = io.StringIO(newline="")
    csv.writer(record_stream, lineterminator="\n").writerows(record_rows)
    final_members = [(name, data) for name, data in members if name != record_path] + [
        (record_path, record_stream.getvalue().encode("utf-8"))
    ]
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, data in final_members:
            archive.writestr(name, data)
    return path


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
    members = [
        ("demo/__init__.py", b"VALUE = 'clearly-labeled synthetic demo'\n"),
        (f"{dist_info}/METADATA", "\n".join(metadata).encode("utf-8")),
        (f"{dist_info}/WHEEL", "\n".join(wheel).encode("utf-8")),
    ]
    return write_raw_wheel(path, members, record_path=f"{dist_info}/RECORD")
