from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from wheelwhy.cli import EXIT_INCOMPATIBLE, EXIT_INPUT_ERROR, EXIT_OK, main

from .wheel_factory import make_wheel


def target_args() -> list[str]:
    return ["--python", "3.12", "--platform", "win_amd64"]


def replace_wheel_metadata(path: Path, lines: list[str]) -> None:
    replace_member(path, ".dist-info/WHEEL", "\n".join(lines).encode("utf-8"))


def replace_member(path: Path, suffix: str, replacement: bytes) -> None:
    with ZipFile(path) as archive:
        members = [(info.filename, archive.read(info)) for info in archive.infolist()]
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, data in members:
            if name.endswith(suffix):
                data = replacement
            archive.writestr(name, data)


def patch_zip_headers(
    path: Path, *, encrypted: bool = False, compression: int | None = None
) -> None:
    data = bytearray(path.read_bytes())
    for signature, flag_offset, compression_offset in (
        (b"PK\x03\x04", 6, 8),
        (b"PK\x01\x02", 8, 10),
    ):
        position = 0
        while (position := data.find(signature, position)) >= 0:
            if encrypted:
                flags = int.from_bytes(
                    data[position + flag_offset : position + flag_offset + 2], "little"
                )
                data[position + flag_offset : position + flag_offset + 2] = (flags | 1).to_bytes(
                    2, "little"
                )
            if compression is not None:
                data[position + compression_offset : position + compression_offset + 2] = (
                    compression.to_bytes(2, "little")
                )
            position += len(signature)
    path.write_bytes(data)


def test_shorthand_explain_success(tmp_path: Path, capsys: object) -> None:
    path = make_wheel(tmp_path, "demo-1.0-cp312-cp312-win_amd64.whl")
    assert main([str(path), *target_args(), "--no-color"]) == EXIT_OK
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "PASS" in output
    assert "supported rank #1" in output


def test_explain_failure_exit_and_json(tmp_path: Path, capsys: object) -> None:
    path = make_wheel(tmp_path, "demo-1.0-cp313-cp313-win_amd64.whl")
    assert main(["explain", str(path), *target_args(), "--json"]) == EXIT_INCOMPATIBLE
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["compatible"] is False
    assert payload["axes"][0]["name"] == "Python"


def test_explain_correlated_tags_in_human_and_json_output(capsys: object) -> None:
    target = ["--python", "3.14", "--platform", "win_amd64"]
    rejected = "demo-1.0-cp38-cp38-win_amd64.whl"

    assert (
        main(["explain", rejected, "--filename", *target, "--no-color"])
        == EXIT_INCOMPATIBLE
    )
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "  ~ Python   cp38" in output
    assert "  + Python   cp38" not in output
    assert "only in other supported complete tags" in output
    assert "cp38-abi3-win_amd64" in output
    assert "cp314-cp314-win_amd64" in output
    assert "py3-none-any" in output

    assert main(["explain", rejected, "--filename", *target, "--json"]) == EXIT_INCOMPATIBLE
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    axes = {axis["name"]: axis for axis in payload["axes"]}
    assert axes["Python"]["compatible"] is False
    assert axes["Python"]["status"] == "contextual"
    assert "cp38-abi3-win_amd64" in axes["Python"]["related_target_tags"]
    assert axes["ABI"]["status"] == "mismatch"

    accepted = "demo-1.0-cp38-abi3-win_amd64.whl"
    assert main(["explain", accepted, "--filename", *target, "--json"]) == EXIT_OK
    accepted_payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert accepted_payload["compatible_tags"] == ["cp38-abi3-win_amd64"]
    assert all(axis["status"] == "match" for axis in accepted_payload["axes"])


def test_choose_selects_best_and_lists_rejection(tmp_path: Path, capsys: object) -> None:
    make_wheel(tmp_path, "demo-1.0-cp313-cp313-win_amd64.whl")
    make_wheel(tmp_path, "demo-1.0-cp312-cp312-win_amd64.whl")
    assert main(["choose", str(tmp_path), *target_args(), "--no-color"]) == EXIT_OK
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "SELECT demo-1.0-cp312-cp312-win_amd64.whl" in output
    assert "Rejected" in output


def test_choose_without_wheels_is_input_error(tmp_path: Path, capsys: object) -> None:
    assert main(["choose", str(tmp_path), *target_args()]) == EXIT_INPUT_ERROR
    assert "no .whl files" in capsys.readouterr().err  # type: ignore[attr-defined]


def test_tags_json(tmp_path: Path, capsys: object) -> None:
    del tmp_path
    assert main(["tags", *target_args(), "--limit", "2", "--json"]) == EXIT_OK
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert len(payload["target"]["tags"]) == 2


def test_doctor_json(capsys: object) -> None:
    assert main(["doctor", "--json"]) == EXIT_OK
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["wheelwhy"] == "0.3.1"
    assert payload["target"]["supported_tag_count"] > 0


def test_doctor_and_tags_text(capsys: object) -> None:
    assert main(["doctor", "--no-color"]) == EXIT_OK
    assert "supported wheel tags detected" in capsys.readouterr().out  # type: ignore[attr-defined]
    assert main(["tags", *target_args(), "--limit", "1", "--no-color"]) == EXIT_OK
    assert "1. cp312-cp312-win_amd64" in capsys.readouterr().out  # type: ignore[attr-defined]


def test_filename_mode_and_invalid_filename(capsys: object) -> None:
    assert (
        main(
            [
                "explain",
                "not-a-wheel.whl",
                "--filename",
                *target_args(),
                "--json",
            ]
        )
        == EXIT_INPUT_ERROR
    )
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert "invalid wheel filename" in payload["error"]


def test_target_options_need_python(capsys: object) -> None:
    assert main(["tags", "--platform", "win_amd64"]) == EXIT_INPUT_ERROR
    assert "require --python" in capsys.readouterr().err  # type: ignore[attr-defined]


def test_invalid_tag_limit_is_input_error(capsys: object) -> None:
    assert main(["tags", "--limit", "0", "--json"]) == EXIT_INPUT_ERROR
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert "at least 1" in payload["error"]


def test_choose_json_and_missing_path(tmp_path: Path, capsys: object) -> None:
    path = make_wheel(tmp_path, "demo-1.0-cp312-cp312-win_amd64.whl")
    assert main(["choose", str(path), *target_args(), "--json"]) == EXIT_OK
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert payload["selected"] == path.name
    assert main(["choose", str(tmp_path / "missing.whl"), "--json"]) == EXIT_INPUT_ERROR
    assert "does not exist" in json.loads(capsys.readouterr().out)["error"]  # type: ignore[attr-defined]


def test_verify_real_wheel_success_incompatibility_and_tamper(
    tmp_path: Path, capsys: object
) -> None:
    compatible = make_wheel(tmp_path, "demo-1.0-cp312-cp312-win_amd64.whl")
    incompatible = make_wheel(tmp_path, "demo-1.0-cp313-cp313-win_amd64.whl")

    assert main(["verify", str(compatible), *target_args(), "--json"]) == EXIT_OK
    success = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert success["compatible"] is True
    assert success["integrity"]["valid"] is True

    assert main(["verify", str(incompatible), *target_args(), "--json"]) == EXIT_INCOMPATIBLE
    rejected = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert rejected["compatible"] is False
    assert rejected["integrity"]["valid"] is True

    with ZipFile(compatible) as archive:
        members = [(info.filename, archive.read(info)) for info in archive.infolist()]
    with ZipFile(compatible, "w", ZIP_DEFLATED) as archive:
        for name, data in members:
            archive.writestr(name, b"tampered\n" if name == "demo/__init__.py" else data)
    assert main(["verify", str(compatible), *target_args(), "--json"]) == EXIT_INCOMPATIBLE
    tampered = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert tampered["integrity"]["valid"] is False


def test_verify_bad_zip_uses_exit_two_without_traceback(tmp_path: Path, capsys: object) -> None:
    path = tmp_path / "demo-1.0-py3-none-any.whl"
    path.write_bytes(b"not a zip")

    assert main(["verify", str(path), "--json"]) == EXIT_INPUT_ERROR
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert "cannot read wheel archive" in payload["error"]


def test_verify_text_renders_integrity_section(tmp_path: Path, capsys: object) -> None:
    path = make_wheel(tmp_path, "demo-1.0-py3-none-any.whl")

    assert main(["verify", str(path), "--no-color"]) == EXIT_OK
    output = capsys.readouterr().out  # type: ignore[attr-defined]
    assert "Integrity  PASS" in output
    assert "payload members verified against RECORD hashes and sizes" in output


def test_verify_encrypted_and_unsupported_compression_are_exit_two(
    tmp_path: Path, capsys: object
) -> None:
    encrypted = make_wheel(tmp_path, "encrypted-1.0-py3-none-any.whl", name="encrypted")
    patch_zip_headers(encrypted, encrypted=True)
    assert main(["verify", str(encrypted), "--json"]) == EXIT_INPUT_ERROR
    encrypted_error = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert "encrypted" in encrypted_error["error"]

    unsupported = make_wheel(tmp_path, "unsupported-1.0-py3-none-any.whl", name="unsupported")
    patch_zip_headers(unsupported, compression=99)
    assert main(["verify", str(unsupported), "--json"]) == EXIT_INPUT_ERROR
    compression_error = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert "compression" in compression_error["error"].lower()


def test_verify_invalid_utf8_metadata_is_exit_one(tmp_path: Path, capsys: object) -> None:
    path = make_wheel(tmp_path, "demo-1.0-py3-none-any.whl")
    replace_member(path, ".dist-info/WHEEL", b"Wheel-Version: 1.0\nTag: \xff\n")

    assert main(["verify", str(path), "--json"]) == EXIT_INCOMPATIBLE
    payload = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert "wheel.invalid_encoding" in {issue["code"] for issue in payload["integrity"]["issues"]}


def test_explain_bad_zip_is_input_error(tmp_path: Path, capsys: object) -> None:
    path = tmp_path / "demo-1.0-py3-none-any.whl"
    path.write_bytes(b"not a zip")

    assert main(["explain", str(path), "--json"]) == EXIT_INPUT_ERROR
    assert "cannot read wheel archive" in json.loads(capsys.readouterr().out)["error"]  # type: ignore[attr-defined]


def test_explain_rejects_missing_tag_and_unsupported_wheel_version(
    tmp_path: Path, capsys: object
) -> None:
    path = make_wheel(tmp_path, "demo-1.0-py3-none-any.whl")
    replace_wheel_metadata(
        path,
        ["Wheel-Version: 1.0", "Root-Is-Purelib: true", ""],
    )

    assert main(["explain", str(path), "--json"]) == EXIT_INCOMPATIBLE
    missing_tag = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert any("missing Tag" in issue for issue in missing_tag["metadata"]["issues"])

    replace_wheel_metadata(
        path,
        ["Wheel-Version: 9.9", "Root-Is-Purelib: true", "Tag: py3-none-any", ""],
    )
    assert main(["explain", str(path), "--json"]) == EXIT_INCOMPATIBLE
    future = json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]
    assert any("unsupported Wheel-Version" in issue for issue in future["metadata"]["issues"])
