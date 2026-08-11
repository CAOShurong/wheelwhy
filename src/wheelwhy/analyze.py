"""Explain wheel compatibility using PyPA packaging's tag implementation."""

from __future__ import annotations

from pathlib import Path

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.tags import Tag

from .integrity import verify_archive
from .models import AxisResult, Target, WheelAnalysis, WheelMetadata
from .wheel import WheelInputError, inspect_archive, parse_filename


def analyze_wheel(
    argument: str,
    target: Target,
    *,
    filename_only: bool = False,
    verify_integrity: bool = False,
) -> WheelAnalysis:
    """Analyze a wheel file or, explicitly, a filename without opening it."""

    candidate = Path(argument)
    path: Path | None
    if filename_only:
        path = None
        filename = candidate.name
    else:
        if not candidate.is_file():
            raise WheelInputError(f"wheel file does not exist: {candidate}")
        path = candidate.resolve()
        filename = candidate.name

    distribution, version, build, wheel_tags = parse_filename(filename)
    target_ranks = {tag: index + 1 for index, tag in enumerate(target.tags)}
    compatible_tags = tuple(
        sorted(
            (tag for tag in wheel_tags if tag in target_ranks),
            key=lambda tag: target_ranks[tag],
        )
    )
    best_rank = target_ranks[compatible_tags[0]] if compatible_tags else None
    axes = _axis_results(wheel_tags, target)

    metadata: WheelMetadata | None = None
    integrity = None
    requires_python_compatible: bool | None = None
    suggestions: list[str] = []
    if path:
        metadata = inspect_archive(path, distribution, version, wheel_tags)
        if verify_integrity:
            integrity = verify_archive(path, distribution, version, wheel_tags)
        requires_python_compatible = _requires_python_result(metadata, target)

    if not compatible_tags:
        suggestions.extend(_compatibility_suggestions(axes, target))
    if requires_python_compatible is False and metadata and metadata.requires_python:
        suggestions.append(
            f"Use a Python version allowed by Requires-Python {metadata.requires_python}, "
            "or choose a different package release."
        )
    if metadata and metadata.issues:
        suggestions.append(
            "Rebuild or rename the wheel so its filename and internal metadata agree."
        )

    return WheelAnalysis(
        argument=argument,
        filename=filename,
        path=path,
        distribution=distribution,
        version=version,
        build=build,
        wheel_tags=wheel_tags,
        target=target,
        compatible_tags=compatible_tags,
        axes=axes,
        metadata=metadata,
        requires_python_compatible=requires_python_compatible,
        best_rank=best_rank,
        integrity=integrity,
        suggestions=tuple(dict.fromkeys(suggestions)),
    )


def _axis_results(wheel_tags: tuple[Tag, ...], target: Target) -> tuple[AxisResult, ...]:
    wheel_interpreters = tuple(sorted({tag.interpreter for tag in wheel_tags}))
    wheel_abis = tuple(sorted({tag.abi for tag in wheel_tags}))
    wheel_platforms = tuple(sorted({tag.platform for tag in wheel_tags}))
    target_interpreters = set(target.interpreters)
    target_abis = set(target.abis)
    target_platforms = set(target.platforms)

    interpreter_ok = bool(set(wheel_interpreters) & target_interpreters)
    abi_ok = bool(set(wheel_abis) & target_abis)
    platform_ok = bool(set(wheel_platforms) & target_platforms)
    return (
        AxisResult(
            name="Python",
            compatible=interpreter_ok,
            wheel_values=wheel_interpreters,
            target_values=_compact_target_values(target.interpreters),
            explanation=_axis_explanation(
                "interpreter", wheel_interpreters, target, interpreter_ok
            ),
        ),
        AxisResult(
            name="ABI",
            compatible=abi_ok,
            wheel_values=wheel_abis,
            target_values=_compact_target_values(target.abis),
            explanation=_axis_explanation("ABI", wheel_abis, target, abi_ok),
        ),
        AxisResult(
            name="Platform",
            compatible=platform_ok,
            wheel_values=wheel_platforms,
            target_values=_compact_target_values(target.platforms),
            explanation=_axis_explanation("platform", wheel_platforms, target, platform_ok),
        ),
    )


def _compact_target_values(values: tuple[str, ...], limit: int = 5) -> tuple[str, ...]:
    if len(values) <= limit:
        return values
    return (*values[:limit], f"+{len(values) - limit} more")


def _axis_explanation(
    axis: str, wheel_values: tuple[str, ...], target: Target, compatible: bool
) -> str:
    joined = ", ".join(wheel_values)
    if compatible:
        return f"wheel {axis} tag {joined} is supported by {target.label}"
    return f"wheel {axis} tag {joined} is not among the tags supported by {target.label}"


def _requires_python_result(metadata: WheelMetadata, target: Target) -> bool | None:
    if not metadata.requires_python:
        return None
    try:
        specifier = SpecifierSet(metadata.requires_python)
    except InvalidSpecifier:
        return False
    version = f"{target.python_version[0]}.{target.python_version[1]}"
    return specifier.contains(version, prereleases=True)


def _compatibility_suggestions(axes: tuple[AxisResult, ...], target: Target) -> list[str]:
    suggestions: list[str] = []
    failed = {axis.name for axis in axes if not axis.compatible}
    interpreter = f"{target.implementation}{target.python_version[0]}{target.python_version[1]}"
    if "Python" in failed:
        suggestions.append(
            "Use the Python family/version named by the wheel, or obtain a "
            f"{interpreter} or py3 wheel."
        )
    if "ABI" in failed:
        suggestions.append(
            f"Obtain a wheel built for this interpreter ABI ({interpreter}), abi3, or none."
        )
    if "Platform" in failed:
        preferred = next((value for value in target.platforms if value != "any"), "any")
        suggestions.append(
            f"Obtain a wheel tagged for {preferred}, or a platform-independent any wheel."
        )
    if not failed:
        suggestions.append(
            "Each axis overlaps separately, but no complete tag triple matches; use one of "
            "the target's supported tag triples."
        )
    return suggestions
