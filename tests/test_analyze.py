from __future__ import annotations

from pathlib import Path

import pytest

from wheelwhy.analyze import analyze_wheel
from wheelwhy.targets import custom_target
from wheelwhy.wheel import WheelInputError

from .wheel_factory import make_wheel

WINDOWS_312 = custom_target("3.12", ["win_amd64"])


def test_compatible_wheel_reports_matching_axes(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, "demo-1.0-cp312-cp312-win_amd64.whl")
    result = analyze_wheel(str(path), WINDOWS_312)
    assert result.compatible is True
    assert str(result.compatible_tags[0]) == "cp312-cp312-win_amd64"
    assert all(axis.compatible for axis in result.axes)
    assert result.best_rank == 1


def test_python_and_abi_mismatch_are_explained(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, "demo-1.0-cp313-cp313-win_amd64.whl")
    result = analyze_wheel(str(path), WINDOWS_312)
    assert result.compatible is False
    failed = {axis.name for axis in result.axes if axis.status == "mismatch"}
    assert failed == {"Python", "ABI"}
    assert any("Python" in suggestion for suggestion in result.suggestions)


def test_platform_mismatch_is_explained(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, "demo-1.0-cp312-cp312-manylinux_2_17_x86_64.whl")
    result = analyze_wheel(str(path), WINDOWS_312)
    assert result.compatible is False
    assert [axis.name for axis in result.axes if axis.status == "mismatch"] == ["Platform"]
    assert any("win_amd64" in suggestion for suggestion in result.suggestions)


def test_abi3_from_older_cpython_is_compatible(tmp_path: Path) -> None:
    target = custom_target("3.13", ["win_amd64"])
    path = make_wheel(tmp_path, "demo-1.0-cp312-abi3-win_amd64.whl")
    result = analyze_wheel(str(path), target)
    assert result.compatible is True


def test_correlated_tags_distinguish_context_from_complete_compatibility() -> None:
    target = custom_target("3.14", ["win_amd64"])

    rejected = analyze_wheel(
        "demo-1.0-cp38-cp38-win_amd64.whl", target, filename_only=True
    )
    assert rejected.compatible is False
    rejected_axes = {axis.name: axis for axis in rejected.axes}
    assert rejected_axes["Python"].compatible is False
    assert rejected_axes["Python"].status == "contextual"
    assert "cp38-abi3-win_amd64" in rejected_axes["Python"].related_target_tags
    assert rejected_axes["ABI"].status == "mismatch"
    assert rejected_axes["ABI"].related_target_tags == ()
    assert rejected_axes["Platform"].status == "contextual"
    assert any(
        all(
            tag in suggestion
            for tag in ("cp38-abi3-win_amd64", "cp314-cp314-win_amd64", "py3-none-any")
        )
        for suggestion in rejected.suggestions
    )

    accepted = analyze_wheel(
        "demo-1.0-cp38-abi3-win_amd64.whl", target, filename_only=True
    )
    assert accepted.compatible is True
    assert str(accepted.compatible_tags[0]) == "cp38-abi3-win_amd64"
    assert all(axis.compatible and axis.status == "match" for axis in accepted.axes)


def test_requires_python_can_block_matching_tags(tmp_path: Path) -> None:
    path = make_wheel(
        tmp_path,
        "demo-1.0-cp312-cp312-win_amd64.whl",
        requires_python=">=3.13",
    )
    result = analyze_wheel(str(path), WINDOWS_312)
    assert result.compatible is False
    assert result.requires_python_compatible is False
    assert any("Requires-Python" in suggestion for suggestion in result.suggestions)


def test_metadata_mismatch_blocks_otherwise_compatible_wheel(tmp_path: Path) -> None:
    path = make_wheel(
        tmp_path,
        "demo-1.0-cp312-cp312-win_amd64.whl",
        internal_tag="py3-none-any",
    )
    result = analyze_wheel(str(path), WINDOWS_312)
    assert result.compatible is False
    assert result.compatible_tags
    assert result.metadata and result.metadata.issues


def test_filename_only_does_not_touch_filesystem() -> None:
    result = analyze_wheel("demo-1.0-cp312-cp312-win_amd64.whl", WINDOWS_312, filename_only=True)
    assert result.compatible is True
    assert result.path is None
    assert result.metadata is None


def test_missing_wheel_requires_explicit_filename_mode() -> None:
    with pytest.raises(WheelInputError, match="does not exist"):
        analyze_wheel("demo-1.0-py3-none-any.whl", WINDOWS_312)


def test_json_shape_has_stable_schema(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, "demo-1.0-cp312-cp312-win_amd64.whl")
    payload = analyze_wheel(str(path), WINDOWS_312).to_dict()
    assert payload["schema_version"] == 1
    assert payload["compatible"] is True
    assert payload["target"]["python_version"] == "3.12"
