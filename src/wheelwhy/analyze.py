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
    axes = _axis_results(wheel_tags, compatible_tags, target)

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
        suggestions.extend(_compatibility_suggestions(axes, wheel_tags, target))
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


def _axis_results(
    wheel_tags: tuple[Tag, ...], compatible_tags: tuple[Tag, ...], target: Target
) -> tuple[AxisResult, ...]:
    wheel_interpreters = tuple(sorted({tag.interpreter for tag in wheel_tags}))
    wheel_abis = tuple(sorted({tag.abi for tag in wheel_tags}))
    wheel_platforms = tuple(sorted({tag.platform for tag in wheel_tags}))
    return (
        _axis_result(
            "Python",
            "interpreter",
            wheel_interpreters,
            target.interpreters,
            compatible_tags,
            target,
        ),
        _axis_result(
            "ABI", "abi", wheel_abis, target.abis, compatible_tags, target
        ),
        _axis_result(
            "Platform",
            "platform",
            wheel_platforms,
            target.platforms,
            compatible_tags,
            target,
        ),
    )


def _axis_result(
    name: str,
    attribute: str,
    wheel_values: tuple[str, ...],
    target_values: tuple[str, ...],
    compatible_tags: tuple[Tag, ...],
    target: Target,
) -> AxisResult:
    wheel_value_set = set(wheel_values)
    matching_complete_tags = tuple(
        str(tag) for tag in compatible_tags if getattr(tag, attribute) in wheel_value_set
    )
    related_target_tags = tuple(
        str(tag) for tag in target.tags if getattr(tag, attribute) in wheel_value_set
    )
    if matching_complete_tags:
        status = "match"
        compatible = True
        evidence = matching_complete_tags[:3]
    elif related_target_tags:
        status = "contextual"
        compatible = False
        evidence = related_target_tags[:3]
    else:
        status = "mismatch"
        compatible = False
        evidence = ()
    return AxisResult(
        name=name,
        compatible=compatible,
        status=status,
        wheel_values=wheel_values,
        target_values=_compact_target_values(target_values),
        related_target_tags=evidence,
        explanation=_axis_explanation(attribute, wheel_values, target, status, evidence),
    )


def _compact_target_values(values: tuple[str, ...], limit: int = 5) -> tuple[str, ...]:
    if len(values) <= limit:
        return values
    return (*values[:limit], f"+{len(values) - limit} more")


def _axis_explanation(
    axis: str,
    wheel_values: tuple[str, ...],
    target: Target,
    status: str,
    related_target_tags: tuple[str, ...],
) -> str:
    joined = ", ".join(wheel_values)
    if status == "match":
        return (
            f"wheel {axis} value {joined} participates in a supported complete tag: "
            f"{', '.join(related_target_tags)}"
        )
    if status == "contextual":
        return (
            f"wheel {axis} value {joined} appears only in other supported complete tags for "
            f"{target.label}, such as {', '.join(related_target_tags)}; component overlap does "
            "not make this wheel's complete tag compatible"
        )
    return f"no supported complete tag for {target.label} uses wheel {axis} value {joined}"


def _requires_python_result(metadata: WheelMetadata, target: Target) -> bool | None:
    if not metadata.requires_python:
        return None
    try:
        specifier = SpecifierSet(metadata.requires_python)
    except InvalidSpecifier:
        return False
    version = f"{target.python_version[0]}.{target.python_version[1]}"
    return specifier.contains(version, prereleases=True)


def _compatibility_suggestions(
    axes: tuple[AxisResult, ...], wheel_tags: tuple[Tag, ...], target: Target
) -> list[str]:
    suggestions: list[str] = []
    failed = {axis.name for axis in axes if axis.status == "mismatch"}
    interpreter = f"{target.implementation}{target.python_version[0]}{target.python_version[1]}"
    if "Python" in failed:
        suggestions.append(
            "No supported complete target tag uses this Python component; obtain a wheel for "
            f"{interpreter} or a truthful cross-version Python tag."
        )
    if "ABI" in failed:
        suggestions.append(
            "No supported complete target tag uses this ABI component; rebuild for the target "
            f"ABI ({interpreter}), a truthful stable ABI, or no ABI as part of a valid triple."
        )
    if "Platform" in failed:
        preferred = next((value for value in target.platforms if value != "any"), "any")
        suggestions.append(
            "No supported complete target tag uses this platform component; obtain a wheel "
            f"truthfully tagged for {preferred}, or a platform-independent wheel."
        )
    complete_tags = _complete_tag_suggestions(wheel_tags, target)
    if complete_tags:
        suggestions.append(
            "Obtain or build a wheel with a supported complete tag such as "
            f"{_format_examples(complete_tags)}; use a tag only if it truthfully describes "
            "the wheel."
        )
    return suggestions


def _complete_tag_suggestions(
    wheel_tags: tuple[Tag, ...], target: Target, limit: int = 3
) -> tuple[str, ...]:
    def overlap(candidate: Tag) -> int:
        return max(
            sum(
                (
                    candidate.interpreter == wheel_tag.interpreter,
                    candidate.abi == wheel_tag.abi,
                    candidate.platform == wheel_tag.platform,
                )
            )
            for wheel_tag in wheel_tags
        )

    ranked = sorted(enumerate(target.tags), key=lambda item: (-overlap(item[1]), item[0]))
    selected: list[Tag] = []
    if ranked and overlap(ranked[0][1]) > 0:
        selected.append(ranked[0][1])
    if target.tags and target.tags[0] not in selected:
        selected.append(target.tags[0])
    pure = Tag(f"py{target.python_version[0]}", "none", "any")
    if pure in target.tag_set and pure not in selected:
        selected.append(pure)
    for _, tag in ranked:
        if len(selected) >= limit:
            break
        if tag not in selected:
            selected.append(tag)
    return tuple(str(tag) for tag in selected[:limit])


def _format_examples(values: tuple[str, ...]) -> str:
    if len(values) == 1:
        return values[0]
    if len(values) == 2:
        return f"{values[0]} or {values[1]}"
    return f"{', '.join(values[:-1])}, or {values[-1]}"
