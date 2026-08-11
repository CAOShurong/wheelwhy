"""Command-line entry point for WheelWhy."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import packaging

from . import __version__
from .analyze import analyze_wheel
from .availability import DEFAULT_INDEX_URL, analyze_availability
from .models import Target
from .render import render_analysis, render_choice, render_tags
from .targets import current_target, custom_target
from .wheel import WheelInputError

EXIT_OK = 0
EXIT_INCOMPATIBLE = 1
EXIT_INPUT_ERROR = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="wheelwhy",
        description="Explain why a Python wheel is or is not compatible.",
    )
    parser.add_argument("--version", action="version", version=f"wheelwhy {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    explain = subparsers.add_parser("explain", help="explain one wheel against a target")
    explain.add_argument("wheel", help="path to a .whl file, or a filename with --filename")
    explain.add_argument(
        "--filename",
        action="store_true",
        help="analyze tags in a filename without opening an archive",
    )
    _add_target_arguments(explain)
    _add_output_arguments(explain)

    verify = subparsers.add_parser(
        "verify", help="verify wheel structure, RECORD integrity, and target compatibility"
    )
    verify.add_argument("wheel", help="path to a .whl file")
    _add_target_arguments(verify)
    _add_output_arguments(verify)

    availability = subparsers.add_parser(
        "availability",
        help="explain wheel availability for one requirement from one PEP 691 index",
    )
    availability.add_argument("requirement", help="one PEP 508 project requirement")
    availability.add_argument(
        "--index-url",
        default=DEFAULT_INDEX_URL,
        help="HTTPS Simple API base URL (default: https://pypi.org/simple)",
    )
    availability.add_argument(
        "--timeout", type=float, default=10.0, help="request timeout in seconds (default: 10)"
    )
    _add_target_arguments(availability)
    _add_output_arguments(availability)

    choose = subparsers.add_parser("choose", help="select the best compatible wheel")
    choose.add_argument("paths", nargs="+", help="wheel files or directories containing wheels")
    _add_target_arguments(choose)
    _add_output_arguments(choose)

    tags = subparsers.add_parser("tags", help="show supported tags for a target")
    tags.add_argument("--limit", type=int, default=20, help="number of tags to show (default: 20)")
    _add_target_arguments(tags)
    _add_output_arguments(tags)

    doctor = subparsers.add_parser("doctor", help="show WheelWhy runtime details")
    _add_output_arguments(doctor)
    return parser


def _add_target_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--python", metavar="MAJOR.MINOR", help="analyze a synthetic Python target")
    parser.add_argument(
        "--implementation",
        default="cp",
        choices=("cp", "pp", "gp"),
        help="implementation for --python (default: cp)",
    )
    parser.add_argument(
        "--platform",
        action="append",
        default=[],
        help="wheel platform tag for --python; repeat for multiple tags",
    )
    parser.add_argument(
        "--abi",
        action="append",
        default=[],
        help="ABI tag for --python; defaults to the implementation ABI",
    )


def _add_output_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--json", action="store_true", help="emit stable JSON instead of text")
    parser.add_argument("--no-color", action="store_true", help="disable ANSI color")


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    known_commands = {"explain", "verify", "availability", "choose", "tags", "doctor"}
    if arguments and arguments[0] not in known_commands and not arguments[0].startswith("-"):
        arguments.insert(0, "explain")

    parser = build_parser()
    args = parser.parse_args(arguments)
    try:
        if args.command == "doctor":
            return _doctor(args)
        target = _target_from_args(args)
        if args.command == "explain":
            return _explain(args, target)
        if args.command == "verify":
            return _verify(args, target)
        if args.command == "availability":
            return _availability(args, target)
        if args.command == "choose":
            return _choose(args, target)
        if args.command == "tags":
            return _tags(args, target)
    except (WheelInputError, ValueError) as exc:
        if getattr(args, "json", False):
            print(json.dumps({"schema_version": 1, "error": str(exc)}, indent=2))
        else:
            print(f"wheelwhy: error: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR
    parser.error("unknown command")
    return EXIT_INPUT_ERROR


def _target_from_args(args: argparse.Namespace) -> Target:
    if args.python:
        return custom_target(args.python, args.platform, args.implementation, args.abi)
    if args.platform or args.abi or args.implementation != "cp":
        raise ValueError("--platform, --abi, and non-default --implementation require --python")
    return current_target()


def _color_enabled(args: argparse.Namespace) -> bool:
    return not args.no_color and "NO_COLOR" not in os.environ and sys.stdout.isatty()


def _explain(args: argparse.Namespace, target: Target) -> int:
    analysis = analyze_wheel(args.wheel, target, filename_only=args.filename)
    if args.json:
        print(json.dumps(analysis.to_dict(), indent=2))
    else:
        print(render_analysis(analysis, _color_enabled(args)))
    return EXIT_OK if analysis.compatible else EXIT_INCOMPATIBLE


def _verify(args: argparse.Namespace, target: Target) -> int:
    analysis = analyze_wheel(args.wheel, target, verify_integrity=True)
    if args.json:
        print(json.dumps(analysis.to_dict(), indent=2))
    else:
        print(render_analysis(analysis, _color_enabled(args)))
    return EXIT_OK if analysis.compatible else EXIT_INCOMPATIBLE


def _availability(args: argparse.Namespace, target: Target) -> int:
    report = analyze_availability(
        args.requirement,
        target,
        index_url=args.index_url,
        timeout=args.timeout,
    )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(report.render_text())
    return EXIT_OK if report.available else EXIT_INCOMPATIBLE


def _choose(args: argparse.Namespace, target: Target) -> int:
    paths = _expand_wheel_paths(args.paths)
    if not paths:
        raise WheelInputError("no .whl files found in the supplied paths")
    analyses = [analyze_wheel(str(path), target) for path in paths]
    compatible = [item for item in analyses if item.compatible]
    compatible.sort(key=lambda item: (item.best_rank or 10**9, item.filename))
    if args.json:
        payload: dict[str, Any] = {
            "schema_version": 1,
            "target": target.to_dict(),
            "selected": compatible[0].filename if compatible else None,
            "wheels": [item.to_dict() for item in analyses],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(render_choice(analyses, target, _color_enabled(args)))
    return EXIT_OK if compatible else EXIT_INCOMPATIBLE


def _tags(args: argparse.Namespace, target: Target) -> int:
    if args.limit < 1:
        raise ValueError("--limit must be at least 1")
    selected = target.tags[: args.limit]
    if args.json:
        payload = target.to_dict()
        payload["tags"] = [str(tag) for tag in selected]
        print(json.dumps({"schema_version": 1, "target": payload}, indent=2))
    else:
        print(render_tags(target, selected, _color_enabled(args)))
    return EXIT_OK


def _doctor(args: argparse.Namespace) -> int:
    target = current_target()
    payload = {
        "wheelwhy": __version__,
        "packaging": packaging.__version__,
        "python": platform_python_version(),
        "executable": sys.executable,
        "target": target.to_dict(),
    }
    if args.json:
        print(json.dumps({"schema_version": 1, **payload}, indent=2))
    else:
        print(f"WheelWhy {payload['wheelwhy']}")
        print(f"packaging {payload['packaging']}")
        print(f"Python {payload['python']} at {payload['executable']}")
        print(target.label)
        print(f"{len(target.tags)} supported wheel tags detected")
    return EXIT_OK


def platform_python_version() -> str:
    return ".".join(str(part) for part in sys.version_info[:3])


def _expand_wheel_paths(arguments: list[str]) -> list[Path]:
    found: list[Path] = []
    for argument in arguments:
        path = Path(argument)
        if path.is_dir():
            found.extend(sorted(path.glob("*.whl")))
        elif path.is_file():
            found.append(path)
        else:
            raise WheelInputError(f"path does not exist: {path}")
    unique: dict[Path, None] = {}
    for path in found:
        if path.suffix != ".whl":
            raise WheelInputError(f"not a .whl file: {path}")
        unique[path.resolve()] = None
    return list(unique)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
