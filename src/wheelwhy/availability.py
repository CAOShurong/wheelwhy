"""Bounded, read-only wheel availability analysis for one package index project."""

from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from packaging.requirements import InvalidRequirement, Requirement
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.tags import Tag
from packaging.utils import (
    InvalidSdistFilename,
    InvalidWheelFilename,
    canonicalize_name,
    parse_sdist_filename,
    parse_wheel_filename,
)
from packaging.version import InvalidVersion, Version

from .models import Target
from .wheel import WheelInputError

DEFAULT_INDEX_URL = "https://pypi.org/simple"
DEFAULT_TIMEOUT = 10.0
MAX_TIMEOUT = 60.0
MAX_INDEX_BYTES = 8 * 1024 * 1024
SIMPLE_JSON = "application/vnd.pypi.simple.v1+json"
SUPPORTED_CONTENT_TYPES = frozenset((SIMPLE_JSON, "application/json"))

Opener = Callable[..., Any]


@dataclass(frozen=True)
class AvailabilityFinding:
    """A stable aggregate reason why files were not usable as target wheels."""

    code: str
    count: int
    examples: tuple[str, ...]
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "kind": self.code.split(".", 1)[0],
            "count": self.count,
            "examples": list(self.examples),
            "message": self.message,
        }


@dataclass(frozen=True)
class AvailabilityFile:
    """One file decision from the selected release in the Simple API response."""

    filename: str
    kind: str
    version: str
    compatible: bool
    yanked: bool
    yanked_reason: str | None
    requires_python: str | None
    reasons: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "filename": self.filename,
            "kind": self.kind,
            "version": self.version,
            "compatible": self.compatible,
            "yanked": self.yanked,
            "yanked_reason": self.yanked_reason,
            "requires_python": self.requires_python,
            "reasons": list(self.reasons),
        }


@dataclass(frozen=True)
class AvailabilityReport:
    """Deterministic candidate ledger for one requirement and one target."""

    requirement: str
    project: str
    index_url: str
    api_version: str | None
    project_status: str | None
    selected_version: str | None
    target: Target
    available: bool
    compatible_wheels: tuple[str, ...]
    newest_compatible_version: str | None
    not_found: bool
    files: tuple[AvailabilityFile, ...]
    findings: tuple[AvailabilityFinding, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "requirement": self.requirement,
            "project": self.project,
            "index_url": self.index_url,
            "api_version": self.api_version,
            "project_status": self.project_status,
            "selected_version": self.selected_version,
            "target": self.target.to_dict(),
            "available": self.available,
            "compatible_wheels": list(self.compatible_wheels),
            "newest_compatible_version": self.newest_compatible_version,
            "not_found": self.not_found,
            "files": [item.to_dict() for item in self.files],
            "findings": [finding.to_dict() for finding in self.findings],
        }

    def render_text(self) -> str:
        verdict = "AVAILABLE" if self.available else "NO WHEEL"
        lines = [
            f"WheelWhy availability  {verdict}",
            f"Requirement: {self.requirement}",
            f"Target: {self.target.label}",
            f"Index: {self.index_url}",
        ]
        if self.not_found:
            lines.append("Selected release: project not found")
        else:
            lines.append(f"Selected release: {self.selected_version or 'none'}")
        if self.compatible_wheels:
            lines.extend(["", "Compatible wheels"])
            lines.extend(f"  + {filename}" for filename in self.compatible_wheels)
        if self.findings:
            lines.extend(["", "Candidate evidence"])
            for finding in self.findings:
                lines.append(f"  x {finding.code} ({finding.count}): {finding.message}")
                lines.extend(f"    {example}" for example in finding.examples)
        yanked_reasons = tuple(
            (item.filename, item.yanked_reason)
            for item in self.files
            if item.yanked_reason is not None
        )
        if yanked_reasons:
            lines.extend(["", "Yanked reasons"])
            lines.extend(f"  {filename}: {reason}" for filename, reason in yanked_reasons)
        if not self.available and self.newest_compatible_version:
            lines.extend(
                [
                    "",
                    "Alternative",
                    "  Newest compatible wheel release within the same requirement: "
                    f"{self.newest_compatible_version}",
                ]
            )
        lines.extend(
            [
                "",
                "Scope: index metadata and declared wheel tags only; no artifact was downloaded.",
                "A source distribution is reported as source distribution evidence, not as "
                "buildable for this target.",
            ]
        )
        return "\n".join(lines)


@dataclass(frozen=True)
class _IndexFile:
    filename: str
    version: Version
    kind: str
    wheel_tags: tuple[Tag, ...]
    requires_python: str | None
    yanked: bool
    yanked_reason: str | None


def analyze_availability(
    requirement_text: str,
    target: Target,
    *,
    index_url: str = DEFAULT_INDEX_URL,
    timeout: float = DEFAULT_TIMEOUT,
    opener: Opener | None = None,
) -> AvailabilityReport:
    """Fetch one PEP 691 project response and explain wheel availability."""

    requirement = _parse_requirement(requirement_text)
    project = canonicalize_name(requirement.name)
    normalized_index = _validate_index_url(index_url)
    _validate_timeout(timeout)
    endpoint = f"{normalized_index}/{quote(project, safe='')}/"
    request = Request(
        endpoint,
        headers={"Accept": SIMPLE_JSON, "User-Agent": "wheelwhy/availability"},
    )
    selected_opener = opener or urlopen
    try:
        response_context = selected_opener(request, timeout=timeout)
        with response_context as response:
            _validate_response_url(response.geturl())
            content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip()
            if content_type not in SUPPORTED_CONTENT_TYPES:
                raise WheelInputError(
                    "package index returned unsupported content type; expected PEP 691 JSON"
                )
            declared_length = response.headers.get("Content-Length")
            if declared_length:
                try:
                    length = int(declared_length)
                except ValueError as exc:
                    raise WheelInputError(
                        "package index returned an invalid Content-Length"
                    ) from exc
                if length > MAX_INDEX_BYTES:
                    raise WheelInputError("package index response exceeds the 8 MiB safety limit")
            body = response.read(MAX_INDEX_BYTES + 1)
    except HTTPError as exc:
        if exc.code == 404:
            return _not_found_report(requirement_text, project, normalized_index, target)
        if exc.code in (401, 403):
            raise WheelInputError(
                f"package index refused anonymous access (HTTP {exc.code}); "
                "authenticated indexes are outside this command's scope"
            ) from exc
        raise WheelInputError(f"package index request failed with HTTP {exc.code}") from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise WheelInputError(f"package index request failed: {_safe_network_reason(exc)}") from exc

    if len(body) > MAX_INDEX_BYTES:
        raise WheelInputError("package index response exceeds the 8 MiB safety limit")
    payload = _parse_response(body, project)
    api_version = payload["meta"]["api-version"]
    project_status = _project_status(payload)
    index_files, invalid_files = _parse_files(payload["files"], project)
    versions = _candidate_versions(payload, index_files)
    selected = _select_version(versions, requirement, index_files)

    if selected is None:
        no_match_findings = (
            AvailabilityFinding(
                code="release.no_match",
                count=1,
                examples=(),
                message="no release version satisfies the requirement specifier",
            ),
        )
        return AvailabilityReport(
            requirement=requirement_text,
            project=project,
            index_url=normalized_index,
            api_version=api_version,
            project_status=project_status,
            selected_version=None,
            target=target,
            available=False,
            compatible_wheels=(),
            newest_compatible_version=_newest_compatible(
                versions, requirement, index_files, target
            ),
            not_found=False,
            files=(),
            findings=no_match_findings,
        )

    selected_files = tuple(item for item in index_files if item.version == selected)
    decisions = tuple(
        sorted(
            (_decide_file(item, target) for item in selected_files),
            key=lambda item: item.filename,
        )
    )
    compatible = tuple(item.filename for item in decisions if item.compatible)
    findings: tuple[AvailabilityFinding, ...] = _aggregate_findings(decisions)
    if not selected_files:
        missing_files: tuple[AvailabilityFinding, ...] = (
            AvailabilityFinding(
                code="release.no_files",
                count=1,
                examples=(),
                message="the selected release has no files in the project response",
            ),
        )
        findings = (*_invalid_file_findings(invalid_files), *missing_files)

    return AvailabilityReport(
        requirement=requirement_text,
        project=project,
        index_url=normalized_index,
        api_version=api_version,
        project_status=project_status,
        selected_version=str(selected),
        target=target,
        available=bool(compatible),
        compatible_wheels=compatible,
        newest_compatible_version=_newest_compatible(versions, requirement, index_files, target),
        not_found=False,
        files=decisions,
        findings=findings,
    )


def _parse_requirement(value: str) -> Requirement:
    try:
        requirement = Requirement(value)
    except InvalidRequirement as exc:
        raise WheelInputError(f"invalid requirement: {exc}") from exc
    if requirement.extras:
        raise WheelInputError("requirement extras are outside availability's one-project scope")
    if requirement.marker:
        raise WheelInputError("requirement markers are outside availability's one-target scope")
    if requirement.url:
        raise WheelInputError("requirement direct URLs are outside availability's index scope")
    return requirement


def _validate_index_url(value: str) -> str:
    parsed = urlsplit(value)
    if parsed.scheme.lower() != "https":
        raise WheelInputError("--index-url must use HTTPS")
    if not parsed.hostname:
        raise WheelInputError("--index-url must include a host")
    if parsed.username is not None or parsed.password is not None:
        raise WheelInputError("--index-url must not contain embedded credentials")
    if parsed.query:
        raise WheelInputError("--index-url must not contain a query string")
    if parsed.fragment:
        raise WheelInputError("--index-url must not contain a fragment")
    return value.rstrip("/")


def _validate_response_url(value: str) -> None:
    parsed = urlsplit(value)
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise WheelInputError("package index redirected to a non-HTTPS URL")
    if parsed.username is not None or parsed.password is not None:
        raise WheelInputError("package index redirected to a URL containing credentials")


def _validate_timeout(value: float) -> None:
    if not math.isfinite(value) or value <= 0 or value > MAX_TIMEOUT:
        raise WheelInputError("--timeout must be greater than 0 and no more than 60 seconds")


def _parse_response(body: bytes, project: str) -> dict[str, Any]:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WheelInputError("package index returned malformed UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise WheelInputError("package index JSON must be an object")
    meta = payload.get("meta")
    if not isinstance(meta, dict) or not isinstance(meta.get("api-version"), str):
        raise WheelInputError("package index JSON is missing meta.api-version")
    api_version = meta["api-version"]
    try:
        api_major = int(api_version.split(".", 1)[0])
    except (ValueError, IndexError) as exc:
        raise WheelInputError("package index JSON has an invalid API version") from exc
    if api_major != 1:
        raise WheelInputError(f"unsupported Simple API major version {api_major}")
    name = payload.get("name")
    if not isinstance(name, str) or canonicalize_name(name) != project:
        raise WheelInputError("package index JSON project name does not match the request")
    if not isinstance(payload.get("files"), list):
        raise WheelInputError("package index JSON files must be a list")
    versions = payload.get("versions")
    if versions is not None and not isinstance(versions, list):
        raise WheelInputError("package index JSON versions must be a list when present")
    return payload


def _project_status(payload: dict[str, Any]) -> str | None:
    value = payload.get("project-status")
    if not isinstance(value, dict):
        return None
    status = value.get("status")
    return status if isinstance(status, str) else None


def _parse_files(values: list[Any], project: str) -> tuple[tuple[_IndexFile, ...], tuple[str, ...]]:
    parsed: list[_IndexFile] = []
    invalid: list[str] = []
    for value in values:
        if not isinstance(value, dict) or not isinstance(value.get("filename"), str):
            invalid.append("<missing filename>")
            continue
        filename = value["filename"]
        requires_python = value.get("requires-python")
        if requires_python is not None and not isinstance(requires_python, str):
            invalid.append(filename)
            continue
        yanked_value = value.get("yanked", False)
        if isinstance(yanked_value, str):
            yanked = True
            yanked_reason = yanked_value
        elif isinstance(yanked_value, bool):
            yanked = yanked_value
            yanked_reason = None
        else:
            invalid.append(filename)
            continue
        try:
            if filename.endswith(".whl"):
                name, version, _build, tags = parse_wheel_filename(filename)
                kind = "wheel"
                wheel_tags = tuple(sorted(tags, key=str))
            else:
                name, version = parse_sdist_filename(filename)
                kind = "sdist"
                wheel_tags = ()
        except (InvalidWheelFilename, InvalidSdistFilename, InvalidVersion):
            invalid.append(filename)
            continue
        if canonicalize_name(name) != project:
            invalid.append(filename)
            continue
        parsed.append(
            _IndexFile(
                filename=filename,
                version=version,
                kind=kind,
                wheel_tags=wheel_tags,
                requires_python=requires_python,
                yanked=yanked,
                yanked_reason=yanked_reason,
            )
        )
    return tuple(sorted(parsed, key=lambda item: (item.version, item.filename))), tuple(
        sorted(invalid)
    )


def _candidate_versions(
    payload: dict[str, Any], files: tuple[_IndexFile, ...]
) -> tuple[Version, ...]:
    versions = {item.version for item in files}
    for value in payload.get("versions") or []:
        if not isinstance(value, str):
            continue
        try:
            versions.add(Version(value))
        except InvalidVersion:
            continue
    return tuple(sorted(versions, reverse=True))


def _select_version(
    versions: tuple[Version, ...], requirement: Requirement, files: tuple[_IndexFile, ...]
) -> Version | None:
    matching = [version for version in versions if _matches(requirement.specifier, version)]
    if not matching:
        return None
    non_yanked = [
        version
        for version in matching
        if any(item.version == version and not item.yanked for item in files)
    ]
    candidates = non_yanked or matching
    stable = [version for version in candidates if not version.is_prerelease]
    return max(stable or candidates)


def _matches(specifier: SpecifierSet, version: Version) -> bool:
    try:
        return not str(specifier) or specifier.contains(version, prereleases=True)
    except InvalidSpecifier:
        return False


def _decide_file(item: _IndexFile, target: Target) -> AvailabilityFile:
    reasons: list[str] = []
    if item.yanked:
        reasons.append("file.yanked")
    else:
        python_ok = True
        if item.requires_python:
            try:
                python_ok = SpecifierSet(item.requires_python).contains(
                    ".".join(str(part) for part in target.python_version), prereleases=True
                )
            except InvalidSpecifier:
                python_ok = False
                reasons.append("file.invalid_requires_python")
            if not python_ok and not reasons:
                reasons.append("file.requires_python")
        if item.kind == "sdist":
            reasons.append("file.sdist")
        elif python_ok:
            compatible_tags = set(item.wheel_tags) & target.tag_set
            if not compatible_tags:
                wheel_interpreters = {tag.interpreter for tag in item.wheel_tags}
                wheel_abis = {tag.abi for tag in item.wheel_tags}
                wheel_platforms = {tag.platform for tag in item.wheel_tags}
                if not wheel_interpreters.intersection(target.interpreters):
                    reasons.append("wheel.python_mismatch")
                if not wheel_abis.intersection(target.abis):
                    reasons.append("wheel.abi_mismatch")
                if not wheel_platforms.intersection(target.platforms):
                    reasons.append("wheel.platform_mismatch")
                if not reasons:
                    reasons.append("wheel.tag_mismatch")
    return AvailabilityFile(
        filename=item.filename,
        kind=item.kind,
        version=str(item.version),
        compatible=not reasons and item.kind == "wheel",
        yanked=item.yanked,
        yanked_reason=item.yanked_reason,
        requires_python=item.requires_python,
        reasons=tuple(reasons),
    )


def _aggregate_findings(files: tuple[AvailabilityFile, ...]) -> tuple[AvailabilityFinding, ...]:
    counts: Counter[str] = Counter()
    examples: defaultdict[str, list[str]] = defaultdict(list)
    for item in files:
        for code in item.reasons:
            counts[code] += 1
            examples[code].append(item.filename)
    return tuple(
        AvailabilityFinding(
            code=code,
            count=counts[code],
            examples=tuple(sorted(examples[code])[:3]),
            message=_finding_message(code),
        )
        for code in sorted(counts)
    )


def _invalid_file_findings(filenames: tuple[str, ...]) -> tuple[AvailabilityFinding, ...]:
    return (
        AvailabilityFinding(
            code="file.invalid_filename",
            count=len(filenames),
            examples=filenames[:3],
            message="file names could not be parsed as project wheel or source archives",
        ),
    )


def _finding_message(code: str) -> str:
    return {
        "file.invalid_requires_python": "the file has an invalid Requires-Python specifier",
        "file.requires_python": "Requires-Python excludes the target Python version",
        "file.sdist": "this is a source distribution, not a ready-to-install wheel",
        "file.yanked": "the file is yanked by the index",
        "wheel.python_mismatch": "wheel interpreter tags exclude the target",
        "wheel.abi_mismatch": "wheel ABI tags exclude the target",
        "wheel.platform_mismatch": "wheel platform tags exclude the target",
        "wheel.tag_mismatch": "no complete wheel tag triple matches the target",
    }[code]


def _newest_compatible(
    versions: tuple[Version, ...],
    requirement: Requirement,
    files: tuple[_IndexFile, ...],
    target: Target,
) -> str | None:
    compatible_versions = {
        item.version
        for item in files
        if _matches(requirement.specifier, item.version) and _decide_file(item, target).compatible
    }
    if not compatible_versions:
        return None
    stable = [version for version in compatible_versions if not version.is_prerelease]
    return str(max(stable or compatible_versions))


def _not_found_report(
    requirement: str, project: str, index_url: str, target: Target
) -> AvailabilityReport:
    return AvailabilityReport(
        requirement=requirement,
        project=project,
        index_url=index_url,
        api_version=None,
        project_status=None,
        selected_version=None,
        target=target,
        available=False,
        compatible_wheels=(),
        newest_compatible_version=None,
        not_found=True,
        files=(),
        findings=(
            AvailabilityFinding(
                code="project.not_found",
                count=1,
                examples=(),
                message="the project endpoint returned HTTP 404",
            ),
        ),
    )


def _safe_network_reason(exc: BaseException) -> str:
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, BaseException):
        return reason.__class__.__name__
    text = str(reason)
    return text if len(text) <= 120 else f"{text[:117]}..."
