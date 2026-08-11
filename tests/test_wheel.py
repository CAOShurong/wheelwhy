from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

import pytest

from wheelwhy.wheel import WheelInputError, inspect_archive, parse_filename

from .wheel_factory import make_wheel


def test_parse_filename_expands_compressed_tags() -> None:
    name, version, build, tags = parse_filename("demo-1.0-py2.py3-none-any.whl")
    assert name == "demo"
    assert version == "1.0"
    assert build is None
    assert {str(tag) for tag in tags} == {"py2-none-any", "py3-none-any"}


def test_archive_metadata_agrees_with_filename(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, "demo-1.0-py3-none-any.whl")
    _, _, _, tags = parse_filename(path.name)
    metadata = inspect_archive(path, "demo", "1.0", tags)
    assert metadata.name == "demo"
    assert metadata.version == "1.0"
    assert metadata.requires_python == ">=3.9"
    assert metadata.issues == ()


def test_archive_reports_internal_tag_mismatch(tmp_path: Path) -> None:
    path = make_wheel(
        tmp_path,
        "demo-1.0-py3-none-any.whl",
        internal_tag="cp312-cp312-win_amd64",
    )
    _, _, _, tags = parse_filename(path.name)
    metadata = inspect_archive(path, "demo", "1.0", tags)
    assert "filename tags do not match" in metadata.issues[0]


def test_archive_reports_bad_zip(tmp_path: Path) -> None:
    path = tmp_path / "demo-1.0-py3-none-any.whl"
    path.write_text("not a zip", encoding="utf-8")
    _, _, _, tags = parse_filename(path.name)
    with pytest.raises(WheelInputError, match="cannot read wheel archive"):
        inspect_archive(path, "demo", "1.0", tags)


def test_archive_reports_name_and_version_disagreement(tmp_path: Path) -> None:
    path = make_wheel(
        tmp_path,
        "renamed-2.0-py3-none-any.whl",
        name="actual",
        version="1.0",
    )
    _, _, _, tags = parse_filename(path.name)
    metadata = inspect_archive(path, "renamed", "2.0", tags)
    assert len(metadata.issues) == 2


def test_archive_reports_missing_metadata_members(tmp_path: Path) -> None:
    path = tmp_path / "demo-1.0-py3-none-any.whl"
    with ZipFile(path, "w") as archive:
        archive.writestr("demo/__init__.py", "")
    _, _, _, tags = parse_filename(path.name)
    metadata = inspect_archive(path, "demo", "1.0", tags)
    assert len(metadata.issues) == 2


def test_archive_rejects_oversized_metadata(tmp_path: Path) -> None:
    path = tmp_path / "demo-1.0-py3-none-any.whl"
    with ZipFile(path, "w") as archive:
        archive.writestr("demo-1.0.dist-info/WHEEL", "X" * 1_048_577)
        archive.writestr(
            "demo-1.0.dist-info/METADATA",
            "Metadata-Version: 2.4\nName: demo\nVersion: 1.0\n",
        )
    _, _, _, tags = parse_filename(path.name)
    metadata = inspect_archive(path, "demo", "1.0", tags)
    assert metadata.issues == (
        "refusing metadata member larger than 1 MiB: demo-1.0.dist-info/WHEEL",
    )


def test_archive_lightweight_wheel_header_validation(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, "demo-1.0-py3-none-any.whl")
    with ZipFile(path, "a") as archive:
        archive.writestr(
            "other-1.0.dist-info/WHEEL",
            "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
    _, _, _, tags = parse_filename(path.name)
    metadata = inspect_archive(path, "demo", "1.0", tags)
    assert "expected one .dist-info/WHEEL file, found 2" in metadata.issues


def test_archive_reports_duplicate_and_invalid_singleton_headers(tmp_path: Path) -> None:
    path = tmp_path / "demo-1.0-py3-none-any.whl"
    dist_info = "demo-1.0.dist-info"
    with ZipFile(path, "w") as archive:
        archive.writestr(
            f"{dist_info}/METADATA",
            "Metadata-Version: 2.4\nName: demo\nName: other\nVersion: 1.0\n",
        )
        archive.writestr(
            f"{dist_info}/WHEEL",
            "Wheel-Version: bad\nRoot-Is-Purelib: maybe\nTag: py3-none-any\n",
        )
        archive.writestr(f"{dist_info}/RECORD", "")
    _, _, _, tags = parse_filename(path.name)

    metadata = inspect_archive(path, "demo", "1.0", tags)

    assert "WHEEL has invalid Wheel-Version 'bad'" in metadata.issues
    assert "WHEEL has invalid Root-Is-Purelib 'maybe'" in metadata.issues
    assert "METADATA repeats singleton field Name" in metadata.issues
