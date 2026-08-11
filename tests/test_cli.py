from __future__ import annotations

import json
from pathlib import Path

from wheelwhy.cli import EXIT_INCOMPATIBLE, EXIT_INPUT_ERROR, EXIT_OK, main

from .wheel_factory import make_wheel


def target_args() -> list[str]:
    return ["--python", "3.12", "--platform", "win_amd64"]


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
    assert payload["wheelwhy"] == "0.1.0"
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
