"""Parse wheel filenames and inspect compatibility metadata."""

from __future__ import annotations

from email.parser import Parser
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.tags import Tag, parse_tag
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

from .models import WheelMetadata


class WheelInputError(ValueError):
    """Raised when a wheel argument cannot be analyzed safely."""


MAX_METADATA_BYTES = 1_048_576


def parse_filename(filename: str) -> tuple[str, str, str | None, tuple[Tag, ...]]:
    """Parse and normalize the compatibility fields in a wheel filename."""

    try:
        distribution, version, build, tags = parse_wheel_filename(filename)
    except Exception as exc:
        raise WheelInputError(f"invalid wheel filename: {filename}: {exc}") from exc
    build_text = None if not build else "".join(str(part) for part in build)
    return str(distribution), str(version), build_text, tuple(sorted(tags, key=str))


def inspect_archive(
    path: Path,
    filename_name: str,
    filename_version: str,
    filename_tags: tuple[Tag, ...],
) -> WheelMetadata:
    """Read metadata and report contradictions that installers may reject."""

    try:
        with ZipFile(path) as archive:
            names = archive.namelist()
            wheel_files = [name for name in names if name.endswith(".dist-info/WHEEL")]
            metadata_files = [name for name in names if name.endswith(".dist-info/METADATA")]
            issues: list[str] = []
            if len(wheel_files) != 1:
                issues.append(f"expected one .dist-info/WHEEL file, found {len(wheel_files)}")
            if len(metadata_files) != 1:
                issues.append(f"expected one .dist-info/METADATA file, found {len(metadata_files)}")
            if issues:
                return WheelMetadata(issues=tuple(issues))

            for member in (wheel_files[0], metadata_files[0]):
                if archive.getinfo(member).file_size > MAX_METADATA_BYTES:
                    return WheelMetadata(
                        issues=(f"refusing metadata member larger than 1 MiB: {member}",)
                    )
            wheel_bytes = archive.read(wheel_files[0])
            metadata_bytes = archive.read(metadata_files[0])
    except (BadZipFile, OSError, RuntimeError, NotImplementedError) as exc:
        raise WheelInputError(f"cannot read wheel archive: {exc}") from exc

    try:
        wheel_text = wheel_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return WheelMetadata(issues=(f"WHEEL is not UTF-8: {exc}",))
    try:
        metadata_text = metadata_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        return WheelMetadata(issues=(f"METADATA is not UTF-8: {exc}",))
    wheel_message = Parser().parsestr(wheel_text)
    metadata_message = Parser().parsestr(metadata_text)

    issues = []
    wheel_versions = tuple(wheel_message.get_all("Wheel-Version", []))
    if not wheel_versions:
        issues.append("WHEEL is missing Wheel-Version")
    elif len(wheel_versions) > 1:
        issues.append("WHEEL repeats Wheel-Version")
    else:
        parts = wheel_versions[0].strip().split(".")
        if len(parts) != 2 or not all(part.isdigit() for part in parts):
            issues.append(f"WHEEL has invalid Wheel-Version {wheel_versions[0]!r}")
        elif int(parts[0]) > 1:
            issues.append(f"WHEEL has unsupported Wheel-Version {wheel_versions[0]!r}")

    purelib_values = tuple(wheel_message.get_all("Root-Is-Purelib", []))
    if not purelib_values:
        issues.append("WHEEL is missing Root-Is-Purelib")
    elif len(purelib_values) > 1:
        issues.append("WHEEL repeats Root-Is-Purelib")
    elif purelib_values[0].strip().lower() not in {"true", "false"}:
        issues.append(f"WHEEL has invalid Root-Is-Purelib {purelib_values[0]!r}")

    internal_tag_values = tuple(wheel_message.get_all("Tag", []))
    if not internal_tag_values:
        issues.append("WHEEL is missing Tag")
    internal_tags: set[Tag] = set()
    for value in internal_tag_values:
        try:
            internal_tags.update(parse_tag(value))
        except ValueError as exc:
            issues.append(f"invalid Tag in WHEEL metadata ({value!r}): {exc}")

    if internal_tags and internal_tags != set(filename_tags):
        issues.append("filename tags do not match Tag fields inside .dist-info/WHEEL")

    for singleton in ("Metadata-Version", "Name", "Version", "Requires-Python"):
        if len(metadata_message.get_all(singleton, [])) > 1:
            issues.append(f"METADATA repeats singleton field {singleton}")

    name = metadata_message.get("Name")
    version = metadata_message.get("Version")
    requires_python = metadata_message.get("Requires-Python")
    if not name:
        issues.append("METADATA is missing Name")
    elif canonicalize_name(name) != canonicalize_name(filename_name):
        issues.append(f"filename project {filename_name!r} disagrees with METADATA Name {name!r}")
    if not version:
        issues.append("METADATA is missing Version")
    else:
        try:
            if Version(version) != Version(filename_version):
                issues.append(
                    f"filename version {filename_version!r} disagrees with "
                    f"METADATA Version {version!r}"
                )
        except ValueError:
            issues.append(f"METADATA Version is invalid: {version!r}")
    if requires_python:
        try:
            SpecifierSet(requires_python)
        except InvalidSpecifier:
            issues.append(f"METADATA Requires-Python is invalid: {requires_python!r}")

    return WheelMetadata(
        name=name,
        version=version,
        requires_python=requires_python,
        internal_tags=tuple(sorted(str(tag) for tag in internal_tags)),
        issues=tuple(issues),
    )
