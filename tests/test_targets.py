from __future__ import annotations

import pytest

from wheelwhy.targets import current_target, custom_target, parse_python_version


def test_current_target_has_installer_ordered_tags() -> None:
    target = current_target()
    assert target.current is True
    assert target.tags
    assert target.tags[0].interpreter.startswith(target.implementation)
    assert target.to_dict()["supported_tag_count"] == len(target.tags)


def test_custom_cpython_target_includes_exact_abi_and_pure_python() -> None:
    target = custom_target("3.12", ["win_amd64"])
    rendered = {str(tag) for tag in target.tags}
    assert "cp312-cp312-win_amd64" in rendered
    assert "py3-none-any" in rendered
    assert target.current is False


@pytest.mark.parametrize("value", ["312", "3", "3.12.1", "three.twelve", "1.0"])
def test_invalid_python_version_is_rejected(value: str) -> None:
    with pytest.raises(ValueError):
        parse_python_version(value)


def test_custom_target_requires_platform() -> None:
    with pytest.raises(ValueError, match="platform"):
        custom_target("3.12", [])


def test_generic_target_supports_explicit_abi() -> None:
    target = custom_target("3.10", ["manylinux_2_17_x86_64"], "pp", ["pypy310_pp73"])
    assert any(tag.abi == "pypy310_pp73" for tag in target.tags)
