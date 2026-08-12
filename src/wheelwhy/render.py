"""Human-readable terminal rendering with optional ANSI color."""

from __future__ import annotations

import textwrap
from collections.abc import Sequence

from packaging.tags import Tag

from .models import Target, WheelAnalysis


class Palette:
    def __init__(self, enabled: bool) -> None:
        self.enabled = enabled

    def wrap(self, code: str, text: str) -> str:
        return f"\x1b[{code}m{text}\x1b[0m" if self.enabled else text

    def green(self, text: str) -> str:
        return self.wrap("32;1", text)

    def red(self, text: str) -> str:
        return self.wrap("31;1", text)

    def yellow(self, text: str) -> str:
        return self.wrap("33;1", text)

    def cyan(self, text: str) -> str:
        return self.wrap("36;1", text)

    def bold(self, text: str) -> str:
        return self.wrap("1", text)

    def faint(self, text: str) -> str:
        return self.wrap("2", text)


def render_analysis(analysis: WheelAnalysis, color: bool) -> str:
    p = Palette(color)
    mark = p.green("PASS") if analysis.compatible else p.red("BLOCKED")
    verdict = p.green("MATCH") if analysis.compatible else p.red("NO MATCH")
    lines = [
        f"{p.bold('WheelWhy')}  {mark}",
        p.cyan(analysis.filename),
        f"Declared tags/metadata: {verdict} for {analysis.target.label}",
        "",
    ]
    for axis in analysis.axes:
        if axis.status == "match":
            icon = p.green("+")
        elif axis.status == "contextual":
            icon = p.yellow("~")
        else:
            icon = p.red("x")
        values = ", ".join(axis.wheel_values)
        lines.append(f"  {icon} {axis.name:<8} {values}")
        if axis.status != "match":
            lines.extend(p.faint(line) for line in _wrap_line(axis.explanation, "    ", "    "))

    if analysis.compatible_tags:
        tag = str(analysis.compatible_tags[0])
        lines.extend(["", f"  Best tag  {tag} (supported rank #{analysis.best_rank})"])
    else:
        lines.extend(
            [
                "",
                f"  Evidence  {len(analysis.wheel_tags)} wheel tag(s) vs "
                f"{len(analysis.target.tags)} supported target tag(s); no complete match",
            ]
        )

    metadata = analysis.metadata
    if metadata:
        if metadata.name or metadata.version:
            requires = (
                f" | Requires-Python {metadata.requires_python}" if metadata.requires_python else ""
            )
            lines.append(
                f"  Metadata  {(metadata.name or '?')} {(metadata.version or '?')}" + requires
            )
        if analysis.requires_python_compatible is False:
            lines.append(f"  {p.red('x')} Requires-Python excludes this target")
        for issue in metadata.issues:
            lines.append(f"  {p.red('x')} Integrity {issue}")
    else:
        lines.append(f"  Metadata  {p.faint('not inspected (--filename mode)')}")

    if analysis.integrity:
        report = analysis.integrity
        status = p.green("PASS") if report.valid else p.red("FAIL")
        lines.extend(["", f"Integrity  {status}"])
        if report.valid:
            lines.append(
                f"  {report.verified_members} payload members verified against RECORD hashes "
                f"and sizes ({report.verified_bytes} bytes)"
            )
        else:
            for finding in report.issues:
                member = f" [{finding.member}]" if finding.member else ""
                lines.append(f"  {p.red('x')} {finding.code}{member}: {finding.message}")

    if analysis.suggestions:
        lines.extend(["", p.yellow("Next")])
        for index, suggestion in enumerate(analysis.suggestions, 1):
            prefix = f"  {index}. "
            lines.extend(_wrap_line(suggestion, prefix, " " * len(prefix)))
    return "\n".join(lines)


def _wrap_line(text: str, first_prefix: str, following_prefix: str) -> list[str]:
    return textwrap.wrap(
        text,
        width=88,
        initial_indent=first_prefix,
        subsequent_indent=following_prefix,
        break_long_words=False,
        break_on_hyphens=False,
    )


def render_choice(analyses: Sequence[WheelAnalysis], target: Target, color: bool) -> str:
    p = Palette(color)
    compatible = sorted(
        (item for item in analyses if item.compatible),
        key=lambda item: (item.best_rank if item.best_rank is not None else 10**9, item.filename),
    )
    lines = [p.bold("WheelWhy choose"), f"Target: {target.label}", ""]
    if compatible:
        winner = compatible[0]
        lines.append(f"{p.green('SELECT')} {winner.filename}")
        lines.append(
            f"  {winner.compatible_tags[0]} is supported at rank #{winner.best_rank} "
            "for this target."
        )
    else:
        lines.append(p.red("NO MATCH  No supplied wheel is compatible with this target."))
    rejected = [item for item in analyses if not item.compatible]
    if rejected:
        lines.extend(["", p.faint("Rejected")])
        for item in rejected:
            failed = ", ".join(axis.name for axis in item.axes if axis.status == "mismatch")
            if item.metadata and item.metadata.issues:
                failed = ", ".join(filter(None, [failed, "metadata integrity"]))
            if item.requires_python_compatible is False:
                failed = ", ".join(filter(None, [failed, "Requires-Python"]))
            lines.append(f"  {p.red('x')} {item.filename} - {failed or 'tag combination'}")
    return "\n".join(lines)


def render_tags(target: Target, tags: Sequence[Tag], color: bool) -> str:
    p = Palette(color)
    lines = [
        p.bold("WheelWhy target"),
        target.label,
        f"{len(target.tags)} supported tags; showing {len(tags)} in installer preference order:",
        "",
    ]
    lines.extend(f"  {index:>3}. {tag}" for index, tag in enumerate(tags, 1))
    return "\n".join(lines)
