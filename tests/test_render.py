from __future__ import annotations

from pathlib import Path

from wheelwhy.analyze import analyze_wheel
from wheelwhy.render import render_analysis, render_choice, render_tags
from wheelwhy.targets import custom_target

from .wheel_factory import make_wheel

TARGET = custom_target("3.12", ["win_amd64"])


def test_compatible_analysis_renders_metadata_and_color(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, "demo-1.0-cp312-cp312-win_amd64.whl")
    output = render_analysis(analyze_wheel(str(path), TARGET), color=True)
    assert "\x1b[" in output
    assert "PASS" in output
    assert "Metadata  demo 1.0 | Requires-Python >=3.9" in output


def test_incompatible_choice_has_no_match(tmp_path: Path) -> None:
    path = make_wheel(tmp_path, "demo-1.0-cp313-cp313-manylinux_2_17_x86_64.whl")
    analysis = analyze_wheel(str(path), TARGET)
    output = render_choice([analysis], TARGET, color=False)
    assert "NO MATCH" in output
    assert "Python, ABI, Platform" in output


def test_tags_render_includes_order() -> None:
    output = render_tags(TARGET, TARGET.tags[:2], color=False)
    assert f"{len(TARGET.tags)} supported tags" in output
    assert "showing 2" in output
    assert "  1. cp312-cp312-win_amd64" in output
