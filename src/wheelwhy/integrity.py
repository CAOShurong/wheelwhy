"""Strict, non-extracting validation of wheel structure and RECORD integrity."""

from __future__ import annotations

import base64
import csv
import hashlib
import re
from email.parser import BytesParser
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile, ZipInfo

from packaging.metadata import Metadata, parse_email
from packaging.tags import Tag, parse_tag
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

from .models import IntegrityIssue, IntegrityReport
from .wheel import WheelInputError

MAX_ARCHIVE_MEMBERS = 100_000
MAX_TOTAL_UNCOMPRESSED_BYTES = 8 * 1024 * 1024 * 1024
MAX_METADATA_BYTES = 1_048_576
MAX_RECORD_BYTES = 16 * 1024 * 1024
_DRIVE_PATH = re.compile(r"^[A-Za-z]:")
_WHEEL_VERSION = re.compile(r"^(\d+)\.(\d+)$")
_WEAK_HASHES = {"md5", "sha1", "sha224"}
_ALLOWED_HASHES = {
    "sha256",
    "sha384",
    "sha512",
    "sha3_256",
    "sha3_384",
    "sha3_512",
    "blake2s",
    "blake2b",
}


def verify_archive(
    path: Path,
    filename_name: str,
    filename_version: str,
    filename_tags: tuple[Tag, ...],
) -> IntegrityReport:
    """Validate wheel declarations and RECORD without extracting or importing code."""

    issues: list[IntegrityIssue] = []
    verified_members = 0
    verified_bytes = 0
    try:
        with ZipFile(path) as archive:
            infos = archive.infolist()
            _enforce_resource_limits(infos)
            _validate_archive_members(infos, issues)
            wheel_info = _one_dist_info_member(infos, "WHEEL", "wheel", issues)
            metadata_info = _one_dist_info_member(infos, "METADATA", "metadata", issues)
            record_info = _one_dist_info_member(infos, "RECORD", "record", issues)
            _validate_dist_info_directory(
                wheel_info,
                metadata_info,
                record_info,
                filename_name,
                filename_version,
                issues,
            )
            if wheel_info:
                wheel_bytes = _read_small_member(archive, wheel_info, MAX_METADATA_BYTES)
                _validate_wheel_metadata(wheel_bytes, wheel_info.filename, filename_tags, issues)
            if metadata_info:
                metadata_bytes = _read_small_member(archive, metadata_info, MAX_METADATA_BYTES)
                _validate_core_metadata(
                    metadata_bytes,
                    metadata_info.filename,
                    filename_name,
                    filename_version,
                    issues,
                )
            if record_info:
                record_bytes = _read_small_member(archive, record_info, MAX_RECORD_BYTES)
                verified_members, verified_bytes = _validate_record(
                    archive, infos, record_info, record_bytes, issues
                )
    except (BadZipFile, OSError, RuntimeError, NotImplementedError) as exc:
        raise WheelInputError(f"cannot read wheel archive: {exc}") from exc

    ordered = tuple(sorted(issues, key=lambda item: (item.code, item.member or "", item.message)))
    return IntegrityReport(
        issues=ordered,
        verified_members=verified_members,
        verified_bytes=verified_bytes,
    )


def _issue(code: str, message: str, member: str | None = None) -> IntegrityIssue:
    return IntegrityIssue(code=code, message=message, member=member)


def _enforce_resource_limits(infos: list[ZipInfo]) -> None:
    if len(infos) > MAX_ARCHIVE_MEMBERS:
        raise WheelInputError(f"wheel archive has more than {MAX_ARCHIVE_MEMBERS} members")
    total = sum(info.file_size for info in infos)
    if total > MAX_TOTAL_UNCOMPRESSED_BYTES:
        raise WheelInputError(
            "wheel archive declares more than 8 GiB of uncompressed content; refusing verification"
        )
    encrypted = next((info.filename for info in infos if info.flag_bits & 0x1), None)
    if encrypted:
        raise WheelInputError(f"encrypted wheel member cannot be verified: {encrypted}")


def _validate_archive_members(infos: list[ZipInfo], issues: list[IntegrityIssue]) -> None:
    seen: set[str] = set()
    root_dist_info: set[str] = set()
    for info in infos:
        name = info.orig_filename
        if name in seen:
            issues.append(
                _issue("archive.duplicate_member", "archive contains a duplicate member", name)
            )
        seen.add(name)
        reason = _unsafe_path_reason(name, directory=info.is_dir())
        if reason:
            issues.append(_issue("archive.unsafe_path", reason, name))
        parts = PurePosixPath(info.filename).parts
        if parts and parts[0].endswith(".dist-info") and (len(parts) > 1 or info.is_dir()):
            root_dist_info.add(parts[0])
    if len(root_dist_info) > 1:
        issues.append(
            _issue(
                "wheel.multiple_dist_info",
                "archive contains multiple root .dist-info directories: "
                + ", ".join(sorted(root_dist_info)),
            )
        )


def _one_dist_info_member(
    infos: list[ZipInfo], filename: str, kind: str, issues: list[IntegrityIssue]
) -> ZipInfo | None:
    suffix = f".dist-info/{filename}"
    matches = [info for info in infos if info.filename.endswith(suffix)]
    if not matches:
        issues.append(_issue(f"{kind}.missing_member", f"wheel is missing .dist-info/{filename}"))
        return None
    if len(matches) > 1:
        issues.append(
            _issue(
                f"{kind}.duplicate_member",
                f"wheel contains {len(matches)} .dist-info/{filename} members",
            )
        )
    return matches[0]


def _validate_dist_info_directory(
    wheel_info: ZipInfo | None,
    metadata_info: ZipInfo | None,
    record_info: ZipInfo | None,
    filename_name: str,
    filename_version: str,
    issues: list[IntegrityIssue],
) -> None:
    present = [info for info in (wheel_info, metadata_info, record_info) if info]
    directories = {str(PurePosixPath(info.filename).parent) for info in present}
    if len(directories) > 1:
        issues.append(
            _issue(
                "wheel.dist_info_mismatch",
                "WHEEL, METADATA, and RECORD are not in the same .dist-info directory",
            )
        )
        return
    if not directories:
        return
    directory = directories.pop()
    if len(PurePosixPath(directory).parts) != 1:
        issues.append(
            _issue(
                "wheel.dist_info_not_root",
                "the .dist-info directory must be at the archive root",
                directory,
            )
        )
    stem = PurePosixPath(directory).name.removesuffix(".dist-info")
    if "-" not in stem:
        issues.append(
            _issue(
                "wheel.dist_info_mismatch",
                "the .dist-info directory does not encode project name and version",
                directory,
            )
        )
        return
    internal_name, internal_version = stem.rsplit("-", 1)
    if canonicalize_name(internal_name) != canonicalize_name(filename_name):
        issues.append(
            _issue(
                "wheel.dist_info_name_mismatch",
                f".dist-info project {internal_name!r} disagrees with filename project "
                f"{filename_name!r}",
                directory,
            )
        )
    try:
        version_matches = Version(internal_version) == Version(filename_version)
    except InvalidVersion:
        version_matches = False
    if not version_matches:
        issues.append(
            _issue(
                "wheel.dist_info_version_mismatch",
                f".dist-info version {internal_version!r} disagrees with filename version "
                f"{filename_version!r}",
                directory,
            )
        )


def _read_small_member(archive: ZipFile, info: ZipInfo, limit: int) -> bytes:
    if info.file_size > limit:
        label = "1 MiB" if limit == MAX_METADATA_BYTES else "16 MiB"
        raise WheelInputError(f"refusing member larger than {label}: {info.filename}")
    with archive.open(info) as stream:
        return stream.read(limit + 1)


def _validate_wheel_metadata(
    data: bytes,
    member: str,
    filename_tags: tuple[Tag, ...],
    issues: list[IntegrityIssue],
) -> None:
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as exc:
        issues.append(_issue("wheel.invalid_encoding", f"WHEEL is not UTF-8: {exc}", member))
        return
    try:
        message = BytesParser().parsebytes(data)
    except Exception as exc:
        issues.append(
            _issue("wheel.invalid_metadata", f"cannot parse WHEEL metadata: {exc}", member)
        )
        return

    version_values = message.get_all("Wheel-Version", [])
    if not version_values:
        issues.append(_issue("wheel.missing_version", "WHEEL is missing Wheel-Version", member))
    elif len(version_values) > 1:
        issues.append(_issue("wheel.duplicate_version", "WHEEL repeats Wheel-Version", member))
    else:
        match = _WHEEL_VERSION.fullmatch(version_values[0].strip())
        if not match:
            issues.append(
                _issue(
                    "wheel.invalid_version",
                    f"invalid Wheel-Version {version_values[0]!r}",
                    member,
                )
            )
        elif int(match.group(1)) > 1:
            issues.append(
                _issue(
                    "wheel.unsupported_version",
                    f"unsupported Wheel-Version major {match.group(1)}",
                    member,
                )
            )

    root_values = message.get_all("Root-Is-Purelib", [])
    if not root_values:
        issues.append(
            _issue("wheel.missing_root_is_purelib", "WHEEL is missing Root-Is-Purelib", member)
        )
    elif len(root_values) > 1:
        issues.append(
            _issue("wheel.duplicate_root_is_purelib", "WHEEL repeats Root-Is-Purelib", member)
        )
    elif root_values[0].strip().lower() not in {"true", "false"}:
        issues.append(
            _issue(
                "wheel.invalid_root_is_purelib",
                f"Root-Is-Purelib must be true or false, not {root_values[0]!r}",
                member,
            )
        )

    tag_values = message.get_all("Tag", [])
    if not tag_values:
        issues.append(_issue("wheel.missing_tag", "WHEEL does not declare any Tag", member))
        return
    internal_tags: set[Tag] = set()
    for value in tag_values:
        try:
            internal_tags.update(parse_tag(value))
        except ValueError as exc:
            issues.append(
                _issue("wheel.invalid_tag", f"invalid WHEEL Tag {value!r}: {exc}", member)
            )
    if internal_tags != set(filename_tags):
        issues.append(
            _issue(
                "wheel.tag_mismatch",
                "filename tags do not equal the complete Tag set inside WHEEL",
                member,
            )
        )


def _validate_core_metadata(
    data: bytes,
    member: str,
    filename_name: str,
    filename_version: str,
    issues: list[IntegrityIssue],
) -> None:
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as exc:
        issues.append(_issue("metadata.invalid_encoding", f"METADATA is not UTF-8: {exc}", member))
        return
    try:
        raw, unparsed = parse_email(data)
    except Exception as exc:
        issues.append(_issue("metadata.invalid", f"cannot parse METADATA: {exc}", member))
        return
    for field in sorted(unparsed):
        issues.append(
            _issue(
                "metadata.unparsed_field",
                f"METADATA field {field!r} is unknown, malformed, or repeated",
                member,
            )
        )
    try:
        Metadata.from_raw(raw, validate=True)
    except Exception as exc:
        for message in _exception_messages(exc):
            issues.append(_issue("metadata.invalid", message, member))

    name = raw.get("name")
    version = raw.get("version")
    if isinstance(name, str) and canonicalize_name(name) != canonicalize_name(filename_name):
        issues.append(
            _issue(
                "metadata.name_mismatch",
                f"METADATA Name {name!r} disagrees with filename project {filename_name!r}",
                member,
            )
        )
    if isinstance(version, str):
        try:
            version_matches = Version(version) == Version(filename_version)
        except InvalidVersion:
            version_matches = False
        if not version_matches:
            issues.append(
                _issue(
                    "metadata.version_mismatch",
                    f"METADATA Version {version!r} disagrees with filename version "
                    f"{filename_version!r}",
                    member,
                )
            )


def _exception_messages(exc: BaseException) -> tuple[str, ...]:
    nested = getattr(exc, "exceptions", None)
    if nested:
        messages: list[str] = []
        for child in nested:
            messages.extend(_exception_messages(child))
        return tuple(messages)
    return (str(exc),)


def _validate_record(
    archive: ZipFile,
    infos: list[ZipInfo],
    record_info: ZipInfo,
    data: bytes,
    issues: list[IntegrityIssue],
) -> tuple[int, int]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        issues.append(
            _issue("record.invalid_encoding", f"RECORD is not UTF-8: {exc}", record_info.filename)
        )
        return 0, 0
    rows: dict[str, tuple[str, str]] = {}
    reader = csv.reader(text.splitlines(), strict=True)
    try:
        for row in reader:
            if len(row) != 3:
                issues.append(
                    _issue(
                        "record.malformed_row",
                        f"RECORD row {reader.line_num} has {len(row)} columns instead of 3",
                        record_info.filename,
                    )
                )
                continue
            record_path, hash_value, size_value = row
            reason = _unsafe_path_reason(record_path)
            if reason:
                issues.append(_issue("record.unsafe_path", reason, record_path))
            if record_path in rows:
                issues.append(
                    _issue("record.duplicate_path", "RECORD repeats this path", record_path)
                )
                continue
            rows[record_path] = (hash_value, size_value)
    except csv.Error as exc:
        issues.append(
            _issue(
                "record.malformed_row",
                f"cannot parse RECORD row {reader.line_num}: {exc}",
                record_info.filename,
            )
        )

    info_by_name: dict[str, ZipInfo] = {}
    for info in infos:
        info_by_name.setdefault(info.filename, info)
    signature_paths = {record_info.filename + ".jws", record_info.filename + ".p7s"}
    for signature_path in sorted(signature_paths & rows.keys()):
        issues.append(
            _issue(
                "record.signature_listed",
                "optional RECORD signatures must not be listed in RECORD",
                signature_path,
            )
        )

    self_row = rows.get(record_info.filename)
    if self_row is None:
        issues.append(
            _issue("record.missing_self", "RECORD does not list itself", record_info.filename)
        )
    elif self_row != ("", ""):
        issues.append(
            _issue(
                "record.invalid_self",
                "RECORD's own row must have empty hash and size",
                record_info.filename,
            )
        )

    verified_members = 0
    verified_bytes = 0
    for record_path, (hash_value, size_value) in rows.items():
        if record_path == record_info.filename or record_path in signature_paths:
            continue
        recorded_info = info_by_name.get(record_path)
        if recorded_info is None or recorded_info.is_dir():
            issues.append(
                _issue(
                    "record.phantom_path",
                    "RECORD path has no corresponding archive file",
                    record_path,
                )
            )
            continue
        verified_size = _validate_recorded_member(
            archive, recorded_info, record_path, hash_value, size_value, issues
        )
        if verified_size is not None:
            verified_members += 1
            verified_bytes += verified_size

    for info in infos:
        if (
            info.is_dir()
            or info.filename == record_info.filename
            or info.filename in signature_paths
        ):
            continue
        if info.filename not in rows:
            issues.append(
                _issue(
                    "record.unlisted_member",
                    "archive member is not listed in RECORD",
                    info.filename,
                )
            )
    return verified_members, verified_bytes


def _validate_recorded_member(
    archive: ZipFile,
    info: ZipInfo,
    record_path: str,
    hash_value: str,
    size_value: str,
    issues: list[IntegrityIssue],
) -> int | None:
    declared_size: int | None = None
    try:
        declared_size = int(size_value)
        if declared_size < 0:
            raise ValueError
    except ValueError:
        issues.append(
            _issue("record.invalid_size", f"invalid RECORD size {size_value!r}", record_path)
        )
    if declared_size is not None and declared_size != info.file_size:
        issues.append(
            _issue(
                "record.size_mismatch",
                f"RECORD size {declared_size} does not match archive size {info.file_size}",
                record_path,
            )
        )

    if not hash_value or "=" not in hash_value:
        issues.append(_issue("record.missing_hash", "RECORD row has no usable hash", record_path))
        return None
    algorithm, encoded = hash_value.split("=", 1)
    normalized = algorithm.lower()
    if normalized in _WEAK_HASHES:
        issues.append(
            _issue(
                "record.weak_hash",
                f"RECORD uses forbidden weak hash algorithm {algorithm}",
                record_path,
            )
        )
        return None
    if normalized not in _ALLOWED_HASHES:
        issues.append(
            _issue(
                "record.invalid_hash",
                f"RECORD hash algorithm {algorithm!r} is not an allowed fixed-output algorithm",
                record_path,
            )
        )
        return None
    if "=" in encoded:
        issues.append(
            _issue(
                "record.invalid_hash",
                "RECORD hashes must use unpadded URL-safe Base64",
                record_path,
            )
        )
        return None
    try:
        expected = base64.b64decode(
            encoded.encode("ascii") + b"=" * (-len(encoded) % 4),
            altchars=b"-_",
            validate=True,
        )
        digest = hashlib.new(normalized)
        if len(expected) != digest.digest_size:
            raise ValueError(
                f"decoded digest has {len(expected)} bytes; {normalized} requires "
                f"{digest.digest_size}"
            )
    except (TypeError, UnicodeEncodeError, ValueError) as exc:
        issues.append(
            _issue(
                "record.invalid_hash",
                f"invalid RECORD hash {hash_value!r}: {exc}",
                record_path,
            )
        )
        return None
    with archive.open(info) as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    if digest.digest() != expected:
        issues.append(
            _issue("record.hash_mismatch", "RECORD hash does not match file bytes", record_path)
        )
        return None
    if declared_size != info.file_size:
        return None
    return info.file_size


def _unsafe_path_reason(path: str, *, directory: bool = False) -> str | None:
    candidate = path[:-1] if directory and path.endswith("/") else path
    if not candidate:
        return "path is empty"
    if "\x00" in candidate:
        return "path contains a NUL byte"
    if "\\" in candidate:
        return "path contains a backslash instead of a ZIP separator"
    if candidate.startswith("/") or _DRIVE_PATH.match(candidate):
        return "path is absolute or drive-prefixed"
    if any(part in {"", ".", ".."} for part in candidate.split("/")):
        return "path contains an empty, dot, or parent segment"
    return None
