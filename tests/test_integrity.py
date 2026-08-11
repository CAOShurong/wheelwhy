from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest

from wheelwhy.integrity import verify_archive
from wheelwhy.wheel import WheelInputError, parse_filename

from .wheel_factory import make_wheel, record_hash, write_raw_wheel


def wheel_parts(path: Path) -> tuple[str, str, tuple[object, ...]]:
    name, version, _, tags = parse_filename(path.name)
    return name, version, tags


def verify(path: Path):  # type: ignore[no-untyped-def]
    name, version, tags = wheel_parts(path)
    return verify_archive(path, name, version, tags)


def basic_members(
    *,
    wheel_lines: list[str] | None = None,
    metadata_lines: list[str] | None = None,
    payload: bytes = b"VALUE = 1\n",
) -> tuple[list[tuple[str, bytes]], str]:
    dist_info = "demo-1.0.dist-info"
    wheel = wheel_lines or [
        "Wheel-Version: 1.0",
        "Generator: wheelwhy-tests",
        "Root-Is-Purelib: true",
        "Tag: py3-none-any",
        "",
    ]
    metadata = metadata_lines or [
        "Metadata-Version: 2.4",
        "Name: demo",
        "Version: 1.0",
        "",
    ]
    return (
        [
            ("demo/__init__.py", payload),
            (f"{dist_info}/METADATA", "\n".join(metadata).encode()),
            (f"{dist_info}/WHEEL", "\n".join(wheel).encode()),
        ],
        f"{dist_info}/RECORD",
    )


def issue_codes(path: Path) -> list[str]:
    return [issue.code for issue in verify(path).issues]


def write_members(path: Path, members: list[tuple[str, bytes]]) -> Path:
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, data in members:
            archive.writestr(name, data)
    return path


def test_valid_wheel_passes_full_integrity_verification(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, "demo-1.0-py3-none-any.whl")

    report = verify(path)

    assert report.valid is True
    assert report.issues == ()
    assert report.verified_members == 3
    assert report.verified_bytes > 0


def test_empty_record_reports_missing_coverage_and_self_row(tmp_path: Path) -> None:
    members, record_path = basic_members()
    path = write_raw_wheel(
        tmp_path / "demo-1.0-py3-none-any.whl",
        members,
        record_path=record_path,
        record_rows=[],
    )

    codes = issue_codes(path)

    assert "record.missing_self" in codes
    assert codes.count("record.unlisted_member") == 3


def test_record_detects_hash_size_and_algorithm_failures(tmp_path: Path) -> None:
    members, record_path = basic_members(payload=b"tampered\n")
    original = b"VALUE = 1\n"
    rows = [
        ("demo/__init__.py", record_hash(original), str(len(original))),
        (
            "demo-1.0.dist-info/METADATA",
            f"md5={base64.urlsafe_b64encode(hashlib.md5(members[1][1]).digest()).rstrip(b'=').decode()}",
            str(len(members[1][1])),
        ),
        ("demo-1.0.dist-info/WHEEL", record_hash(members[2][1]), "999"),
        (record_path, "", ""),
    ]
    path = write_raw_wheel(
        tmp_path / "demo-1.0-py3-none-any.whl",
        members,
        record_path=record_path,
        record_rows=rows,
    )

    codes = issue_codes(path)

    assert "record.hash_mismatch" in codes
    assert "record.weak_hash" in codes
    assert "record.size_mismatch" in codes


def test_record_rejects_extendable_output_hash_without_crashing(tmp_path: Path) -> None:
    members, record_path = basic_members()
    rows = [
        ("demo/__init__.py", "shake_128=AAAA", str(len(members[0][1]))),
        (
            "demo-1.0.dist-info/METADATA",
            record_hash(members[1][1]),
            str(len(members[1][1])),
        ),
        (
            "demo-1.0.dist-info/WHEEL",
            record_hash(members[2][1]),
            str(len(members[2][1])),
        ),
        (record_path, "", ""),
    ]
    path = write_raw_wheel(
        tmp_path / "demo-1.0-py3-none-any.whl",
        members,
        record_path=record_path,
        record_rows=rows,
    )

    assert "record.invalid_hash" in issue_codes(path)


def test_record_rejects_padded_base64_digest(tmp_path: Path) -> None:
    members, record_path = basic_members()
    rows = [
        (
            name,
            record_hash(data) + "=",
            str(len(data)),
        )
        for name, data in members
    ]
    rows.append((record_path, "", ""))
    path = write_raw_wheel(
        tmp_path / "demo-1.0-py3-none-any.whl",
        members,
        record_path=record_path,
        record_rows=rows,
    )

    assert issue_codes(path).count("record.invalid_hash") == 3


def test_record_rejects_phantom_unsafe_duplicate_and_malformed_rows(tmp_path: Path) -> None:
    members, record_path = basic_members()
    rows = [
        ("demo/__init__.py", record_hash(members[0][1]), str(len(members[0][1]))),
        ("demo/__init__.py", record_hash(members[0][1]), str(len(members[0][1]))),
        ("../../outside", "", ""),
        ("missing.py", "", ""),
        (record_path, "", ""),
        ("only-two", "columns", "extra", "four"),  # type: ignore[list-item]
    ]
    path = write_raw_wheel(
        tmp_path / "demo-1.0-py3-none-any.whl",
        members,
        record_path=record_path,
        record_rows=rows,  # type: ignore[arg-type]
    )

    codes = issue_codes(path)

    assert "record.duplicate_path" in codes
    assert "record.unsafe_path" in codes
    assert codes.count("record.phantom_path") == 2
    assert "record.malformed_row" in codes


def test_archive_rejects_duplicate_and_unsafe_members(tmp_path: Path) -> None:
    members, record_path = basic_members()
    members.extend(
        [
            ("demo/__init__.py", b"duplicate\n"),
            ("../escape.py", b"unsafe\n"),
        ]
    )
    with pytest.warns(UserWarning, match="Duplicate name"):
        path = write_raw_wheel(
            tmp_path / "demo-1.0-py3-none-any.whl", members, record_path=record_path
        )

    codes = issue_codes(path)

    assert "archive.duplicate_member" in codes
    assert "archive.unsafe_path" in codes


@pytest.mark.parametrize(
    ("wheel_lines", "expected"),
    [
        (["Root-Is-Purelib: true", "Tag: py3-none-any", ""], "wheel.missing_version"),
        (
            ["Wheel-Version: 9.9", "Root-Is-Purelib: true", "Tag: py3-none-any", ""],
            "wheel.unsupported_version",
        ),
        (["Wheel-Version: 1.0", "Root-Is-Purelib: true", ""], "wheel.missing_tag"),
        (["Wheel-Version: 1.0", "Tag: py3-none-any", ""], "wheel.missing_root_is_purelib"),
        (
            [
                "Wheel-Version: 1.0",
                "Root-Is-Purelib: maybe",
                "Tag: py3-none-any",
                "",
            ],
            "wheel.invalid_root_is_purelib",
        ),
    ],
)
def test_wheel_metadata_required_fields_are_validated(
    tmp_path: Path, wheel_lines: list[str], expected: str
) -> None:
    members, record_path = basic_members(wheel_lines=wheel_lines)
    path = write_raw_wheel(tmp_path / "demo-1.0-py3-none-any.whl", members, record_path=record_path)

    assert expected in issue_codes(path)


def test_internal_tag_set_and_core_metadata_are_validated(tmp_path: Path) -> None:
    members, record_path = basic_members(
        wheel_lines=[
            "Wheel-Version: 1.0",
            "Root-Is-Purelib: true",
            "Tag: cp312-cp312-win_amd64",
            "Tag: not-a-tag-extra",
            "",
        ],
        metadata_lines=[
            "Metadata-Version: 2.4",
            "Name: demo",
            "Name: other",
            "Version: 1.0",
            "Requires-Dist: ???",
            "",
        ],
    )
    path = write_raw_wheel(tmp_path / "demo-1.0-py3-none-any.whl", members, record_path=record_path)

    codes = issue_codes(path)

    assert "wheel.invalid_tag" in codes
    assert "wheel.tag_mismatch" in codes
    assert "metadata.unparsed_field" in codes
    assert "metadata.invalid" in codes


def test_report_issue_order_is_deterministic(tmp_path: Path) -> None:
    members, record_path = basic_members(wheel_lines=["Root-Is-Purelib: maybe", ""])
    path = write_raw_wheel(
        tmp_path / "demo-1.0-py3-none-any.whl",
        list(reversed(members)),
        record_path=record_path,
        record_rows=[],
    )

    report = verify(path)
    order = [(issue.code, issue.member or "", issue.message) for issue in report.issues]

    assert order == sorted(order)


def test_corrupt_archive_is_input_error(tmp_path: Path) -> None:
    path = tmp_path / "demo-1.0-py3-none-any.whl"
    path.write_bytes(b"not a zip")

    with pytest.raises(WheelInputError, match="cannot read wheel archive"):
        verify(path)


def test_refuses_member_count_over_resource_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    members, record_path = basic_members()
    path = write_raw_wheel(tmp_path / "demo-1.0-py3-none-any.whl", members, record_path=record_path)
    monkeypatch.setattr("wheelwhy.integrity.MAX_ARCHIVE_MEMBERS", 2)

    with pytest.raises(WheelInputError, match="more than 2 members"):
        verify(path)


def test_required_members_and_dist_info_directory_are_cross_checked(tmp_path: Path) -> None:
    wheel = b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    members = [
        ("demo/__init__.py", b""),
        ("demo-1.0.dist-info/WHEEL", wheel),
        ("other-1.0.dist-info/WHEEL", wheel),
    ]
    path = write_raw_wheel(
        tmp_path / "demo-1.0-py3-none-any.whl",
        members,
        record_path="demo-1.0.dist-info/RECORD",
    )

    codes = issue_codes(path)

    assert "wheel.duplicate_member" in codes
    assert "metadata.missing_member" in codes


def test_dist_info_name_and_version_must_match_filename(tmp_path: Path) -> None:
    wheel = b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"
    metadata = b"Metadata-Version: 2.4\nName: demo\nVersion: 1.0\n"
    directory = "other-2.0.dist-info"
    path = write_raw_wheel(
        tmp_path / "demo-1.0-py3-none-any.whl",
        [
            ("demo/__init__.py", b""),
            (f"{directory}/WHEEL", wheel),
            (f"{directory}/METADATA", metadata),
        ],
        record_path=f"{directory}/RECORD",
    )

    codes = issue_codes(path)

    assert "wheel.dist_info_name_mismatch" in codes
    assert "wheel.dist_info_version_mismatch" in codes


def test_dist_info_directory_must_be_at_archive_root(tmp_path: Path) -> None:
    members, record_path = basic_members()
    nested_members = [(f"nested/{name}", data) for name, data in members]
    path = write_raw_wheel(
        tmp_path / "demo-1.0-py3-none-any.whl",
        nested_members,
        record_path=f"nested/{record_path}",
    )

    assert "wheel.dist_info_not_root" in issue_codes(path)


def test_record_must_not_list_optional_signature_files(tmp_path: Path) -> None:
    members, record_path = basic_members()
    members.append((f"{record_path}.jws", b"clearly-labeled synthetic signature\n"))
    path = write_raw_wheel(tmp_path / "demo-1.0-py3-none-any.whl", members, record_path=record_path)

    assert "record.signature_listed" in issue_codes(path)


def test_archive_must_not_contain_a_second_dist_info_tree(tmp_path: Path) -> None:
    members, record_path = basic_members()
    members.append(("other-2.0.dist-info/LICENSE", b"synthetic extra metadata tree\n"))
    path = write_raw_wheel(tmp_path / "demo-1.0-py3-none-any.whl", members, record_path=record_path)

    assert "wheel.multiple_dist_info" in issue_codes(path)


def test_record_reports_invalid_self_hash_size_and_hash_encoding(tmp_path: Path) -> None:
    members, record_path = basic_members()
    rows = [
        ("demo/__init__.py", "", "not-an-integer"),
        ("demo-1.0.dist-info/METADATA", "unknown=abcd", str(len(members[1][1]))),
        ("demo-1.0.dist-info/WHEEL", "sha256=***", str(len(members[2][1]))),
        (record_path, "sha256=abcd", "1"),
    ]
    path = write_raw_wheel(
        tmp_path / "demo-1.0-py3-none-any.whl",
        members,
        record_path=record_path,
        record_rows=rows,
    )

    codes = issue_codes(path)

    assert "record.invalid_self" in codes
    assert "record.invalid_size" in codes
    assert "record.missing_hash" in codes
    assert codes.count("record.invalid_hash") == 2


def test_record_invalid_utf8_and_csv_are_reported(tmp_path: Path) -> None:
    members, record_path = basic_members()
    path = write_members(
        tmp_path / "demo-1.0-py3-none-any.whl",
        [*members, (record_path, b"\xff")],
    )
    assert "record.invalid_encoding" in issue_codes(path)

    write_members(path, [*members, (record_path, b'"unterminated\n')])
    assert "record.malformed_row" in issue_codes(path)


@pytest.mark.parametrize(
    "unsafe",
    ["/absolute.py", "C:/drive.py", "back\\slash.py", "dot/../escape.py", "two//parts.py"],
)
def test_record_rejects_multiple_unsafe_path_shapes(tmp_path: Path, unsafe: str) -> None:
    members, record_path = basic_members()
    rows = [(unsafe, "", ""), (record_path, "", "")]
    path = write_raw_wheel(
        tmp_path / "demo-1.0-py3-none-any.whl",
        members,
        record_path=record_path,
        record_rows=rows,
    )

    assert "record.unsafe_path" in issue_codes(path)


def test_metadata_name_version_and_metadata_version_are_validated(tmp_path: Path) -> None:
    members, record_path = basic_members(
        metadata_lines=[
            "Metadata-Version: 9.9",
            "Name: other",
            "Version: not-a-version!",
            "Requires-Dist: ???",
            "",
        ]
    )
    path = write_raw_wheel(tmp_path / "demo-1.0-py3-none-any.whl", members, record_path=record_path)

    codes = issue_codes(path)

    assert "metadata.invalid" in codes
    assert "metadata.name_mismatch" in codes
    assert "metadata.version_mismatch" in codes


def test_duplicate_wheel_singletons_and_invalid_version_are_reported(tmp_path: Path) -> None:
    members, record_path = basic_members(
        wheel_lines=[
            "Wheel-Version: invalid",
            "Wheel-Version: 1.0",
            "Root-Is-Purelib: true",
            "Root-Is-Purelib: false",
            "Tag: py3-none-any",
            "",
        ]
    )
    path = write_raw_wheel(tmp_path / "demo-1.0-py3-none-any.whl", members, record_path=record_path)
    codes = issue_codes(path)
    assert "wheel.duplicate_version" in codes
    assert "wheel.duplicate_root_is_purelib" in codes

    members, record_path = basic_members(
        wheel_lines=[
            "Wheel-Version: invalid",
            "Root-Is-Purelib: true",
            "Tag: py3-none-any",
            "",
        ]
    )
    write_raw_wheel(path, members, record_path=record_path)
    assert "wheel.invalid_version" in issue_codes(path)


def test_refuses_oversized_metadata_total_size_and_encryption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    members, record_path = basic_members(metadata_lines=["X" * 1_048_577])
    path = write_raw_wheel(tmp_path / "demo-1.0-py3-none-any.whl", members, record_path=record_path)
    with pytest.raises(WheelInputError, match="larger than 1 MiB"):
        verify(path)

    members, record_path = basic_members()
    write_raw_wheel(path, members, record_path=record_path)
    monkeypatch.setattr("wheelwhy.integrity.MAX_TOTAL_UNCOMPRESSED_BYTES", 1)
    with pytest.raises(WheelInputError, match="8 GiB"):
        verify(path)

    from wheelwhy.integrity import _enforce_resource_limits

    encrypted = ZipInfo("encrypted.py")
    encrypted.flag_bits = 1
    with pytest.raises(WheelInputError, match="encrypted"):
        _enforce_resource_limits([encrypted])
