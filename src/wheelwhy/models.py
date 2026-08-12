"""Data models shared by analysis, rendering, and JSON output."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from packaging.tags import Tag


@dataclass(frozen=True)
class Target:
    """A concrete Python wheel installation target."""

    label: str
    implementation: str
    python_version: tuple[int, int]
    tags: tuple[Tag, ...]
    current: bool = False

    @property
    def tag_set(self) -> frozenset[Tag]:
        return frozenset(self.tags)

    @property
    def interpreters(self) -> tuple[str, ...]:
        return _ordered_unique(tag.interpreter for tag in self.tags)

    @property
    def abis(self) -> tuple[str, ...]:
        return _ordered_unique(tag.abi for tag in self.tags)

    @property
    def platforms(self) -> tuple[str, ...]:
        return _ordered_unique(tag.platform for tag in self.tags)

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "implementation": self.implementation,
            "python_version": ".".join(str(part) for part in self.python_version),
            "current": self.current,
            "supported_tag_count": len(self.tags),
            "top_supported_tags": [str(tag) for tag in self.tags[:10]],
        }


@dataclass(frozen=True)
class AxisResult:
    """Correlated evidence for one component of a complete wheel tag."""

    name: str
    compatible: bool
    status: str
    wheel_values: tuple[str, ...]
    target_values: tuple[str, ...]
    related_target_tags: tuple[str, ...]
    explanation: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class WheelMetadata:
    """Relevant metadata read from inside a wheel archive."""

    name: str | None = None
    version: str | None = None
    requires_python: str | None = None
    internal_tags: tuple[str, ...] = ()
    issues: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class IntegrityIssue:
    """One stable, machine-readable wheel integrity finding."""

    code: str
    message: str
    member: str | None = None
    severity: str = "error"

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "kind": self.code.split(".", 1)[0],
            "severity": self.severity,
            "member": self.member,
            "message": self.message,
        }


@dataclass(frozen=True)
class IntegrityReport:
    """Aggregate non-extracting validation result for a wheel archive."""

    issues: tuple[IntegrityIssue, ...]
    verified_members: int
    verified_bytes: int

    @property
    def valid(self) -> bool:
        return not self.issues

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "verified_members": self.verified_members,
            "verified_bytes": self.verified_bytes,
            "issues": [issue.to_dict() for issue in self.issues],
        }


@dataclass
class WheelAnalysis:
    """Complete explanation of one wheel against one target."""

    argument: str
    filename: str
    path: Path | None
    distribution: str
    version: str
    build: str | None
    wheel_tags: tuple[Tag, ...]
    target: Target
    compatible_tags: tuple[Tag, ...]
    axes: tuple[AxisResult, ...]
    metadata: WheelMetadata | None
    requires_python_compatible: bool | None
    best_rank: int | None
    integrity: IntegrityReport | None = None
    suggestions: tuple[str, ...] = field(default_factory=tuple)

    @property
    def compatible(self) -> bool:
        metadata_ok = not (self.metadata and self.metadata.issues)
        requires_ok = self.requires_python_compatible is not False
        integrity_ok = not self.integrity or self.integrity.valid
        return bool(self.compatible_tags) and metadata_ok and requires_ok and integrity_ok

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "argument": self.argument,
            "filename": self.filename,
            "path": str(self.path) if self.path else None,
            "distribution": self.distribution,
            "version": self.version,
            "build": self.build,
            "compatible": self.compatible,
            "wheel_tags": [str(tag) for tag in self.wheel_tags],
            "compatible_tags": [str(tag) for tag in self.compatible_tags],
            "best_supported_tag_rank": self.best_rank,
            "target": self.target.to_dict(),
            "axes": [axis.to_dict() for axis in self.axes],
            "metadata": self.metadata.to_dict() if self.metadata else None,
            "integrity": self.integrity.to_dict() if self.integrity else None,
            "requires_python_compatible": self.requires_python_compatible,
            "suggestions": list(self.suggestions),
        }


def _ordered_unique(values: Any) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))
