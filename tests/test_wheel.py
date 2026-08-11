from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from wheelwhy.wheel import inspect_archive, parse_filename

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
    metadata = inspect_archive(path, "demo", "1.0", tags)
    assert metadata.issues
    assert "cannot read wheel archive" in metadata.issues[0]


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
