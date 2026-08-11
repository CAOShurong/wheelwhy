"""Build current and synthetic wheel compatibility targets."""

from __future__ import annotations

import platform
import sys
from collections.abc import Iterable

from packaging.tags import (
    INTERPRETER_SHORT_NAMES,
    Tag,
    compatible_tags,
    cpython_tags,
    generic_tags,
    sys_tags,
)

from .models import Target


def current_target() -> Target:
    """Return the target represented by the running interpreter."""

    implementation = INTERPRETER_SHORT_NAMES.get(sys.implementation.name, sys.implementation.name)
    python_version = (sys.version_info.major, sys.version_info.minor)
    machine = platform.machine() or "unknown architecture"
    label = f"{implementation_label(implementation)} {python_version[0]}.{python_version[1]}"
    label += f" on {platform.system() or sys.platform} {machine}"
    return Target(
        label=label,
        implementation=implementation,
        python_version=python_version,
        tags=tuple(sys_tags()),
        current=True,
    )


def custom_target(
    python_version: str,
    target_platforms: Iterable[str],
    implementation: str = "cp",
    abis: Iterable[str] | None = None,
) -> Target:
    """Build packaging-compatible tags for an explicitly described target."""

    version = parse_python_version(python_version)
    platforms = tuple(target_platforms)
    if not platforms:
        raise ValueError("at least one --platform is required with --python")
    normalized_impl = implementation.lower()
    interpreter = f"{normalized_impl}{version[0]}{version[1]}"
    abi_values = tuple(abis or ())

    generated: list[Tag] = []
    if normalized_impl == "cp":
        requested_abis = abi_values or (interpreter,)
        generated.extend(cpython_tags(version, abis=requested_abis, platforms=platforms))
    else:
        requested_abis = abi_values or ("none",)
        generated.extend(
            generic_tags(interpreter=interpreter, abis=requested_abis, platforms=platforms)
        )
    generated.extend(compatible_tags(version, interpreter=interpreter, platforms=platforms))
    tags = tuple(dict.fromkeys(generated))
    label = f"{implementation_label(normalized_impl)} {version[0]}.{version[1]}"
    label += f" on {', '.join(platforms)}"
    return Target(
        label=label,
        implementation=normalized_impl,
        python_version=version,
        tags=tags,
        current=False,
    )


def parse_python_version(value: str) -> tuple[int, int]:
    """Parse a major.minor Python version without silently accepting ambiguity."""

    parts = value.split(".")
    if len(parts) != 2 or not all(part.isdigit() for part in parts):
        raise ValueError("--python must be a major.minor version such as 3.12")
    major, minor = (int(part) for part in parts)
    if major < 2 or minor < 0:
        raise ValueError("--python is not a plausible Python version")
    return major, minor


def implementation_label(value: str) -> str:
    return {
        "cp": "CPython",
        "pp": "PyPy",
        "gp": "GraalPy",
        "py": "Python",
    }.get(value, value)
