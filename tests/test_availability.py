from __future__ import annotations

import json
from email.message import Message
from urllib.error import HTTPError, URLError

import pytest

from wheelwhy.availability import MAX_INDEX_BYTES, analyze_availability
from wheelwhy.cli import EXIT_INCOMPATIBLE, EXIT_INPUT_ERROR, EXIT_OK, main
from wheelwhy.targets import custom_target
from wheelwhy.wheel import WheelInputError

WINDOWS_312 = custom_target("3.12", ["win_amd64"])


def index_payload(*, reverse: bool = False) -> dict[str, object]:
    files: list[dict[str, object]] = [
        {
            "filename": "demo-1.0-cp312-cp312-win_amd64.whl",
            "url": "https://files.example.invalid/demo-1.0-win.whl",
            "hashes": {"sha256": "1" * 64},
            "requires-python": ">=3.9",
            "yanked": False,
        },
        {
            "filename": "demo-1.0.tar.gz",
            "url": "https://files.example.invalid/demo-1.0.tar.gz",
            "hashes": {"sha256": "2" * 64},
            "requires-python": ">=3.9",
            "yanked": False,
        },
        {
            "filename": "demo-2.0-cp313-cp313-win_amd64.whl",
            "url": "https://files.example.invalid/demo-2.0-py313.whl",
            "hashes": {"sha256": "3" * 64},
            "requires-python": ">=3.13",
            "yanked": False,
        },
        {
            "filename": "demo-2.0-cp312-cp312-manylinux_2_17_x86_64.whl",
            "url": "https://files.example.invalid/demo-2.0-linux.whl",
            "hashes": {"sha256": "4" * 64},
            "requires-python": ">=3.9",
            "yanked": False,
        },
        {
            "filename": "demo-2.0.tar.gz",
            "url": "https://files.example.invalid/demo-2.0.tar.gz",
            "hashes": {"sha256": "5" * 64},
            "requires-python": ">=3.13",
            "yanked": False,
        },
        {
            "filename": "demo-3.0-cp312-cp312-win_amd64.whl",
            "url": "https://files.example.invalid/demo-3.0-win.whl",
            "hashes": {"sha256": "6" * 64},
            "requires-python": ">=3.9",
            "yanked": "critical regression",
        },
    ]
    if reverse:
        files.reverse()
    return {
        "meta": {"api-version": "1.4"},
        "name": "demo",
        "project-status": {"status": "active"},
        "versions": ["3.0", "1.0", "2.0"],
        "files": files,
    }


class FakeResponse:
    def __init__(
        self,
        payload: dict[str, object] | bytes,
        *,
        content_type: str = "application/vnd.pypi.simple.v1+json",
        url: str = "https://pypi.org/simple/demo/",
    ) -> None:
        self.body = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        self.headers["Content-Length"] = str(len(self.body))
        self.url = url

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, size: int = -1) -> bytes:
        return self.body[:size] if size >= 0 else self.body

    def geturl(self) -> str:
        return self.url


def opener_for(
    payload: dict[str, object] | bytes,
    *,
    content_type: str = "application/vnd.pypi.simple.v1+json",
) -> tuple[list[tuple[object, float]], object]:
    calls: list[tuple[object, float]] = []

    def opener(request: object, *, timeout: float) -> FakeResponse:
        calls.append((request, timeout))
        return FakeResponse(payload, content_type=content_type)

    return calls, opener


def test_one_request_is_deterministic_and_explains_selected_release() -> None:
    calls, opener = opener_for(index_payload())
    report = analyze_availability("demo>=1", WINDOWS_312, opener=opener)
    _, reversed_opener = opener_for(index_payload(reverse=True))
    reversed_report = analyze_availability("demo>=1", WINDOWS_312, opener=reversed_opener)

    assert report.to_dict() == reversed_report.to_dict()
    assert report.selected_version == "2.0"
    assert report.available is False
    assert report.newest_compatible_version == "1.0"
    assert [item.filename for item in report.files] == sorted(
        item.filename for item in report.files
    )
    assert {finding.code: finding.count for finding in report.findings} == {
        "file.requires_python": 2,
        "file.sdist": 1,
        "wheel.platform_mismatch": 1,
    }
    assert len(calls) == 1
    request, timeout = calls[0]
    assert request.full_url == "https://pypi.org/simple/demo/"  # type: ignore[attr-defined]
    assert request.headers["Accept"] == "application/vnd.pypi.simple.v1+json"  # type: ignore[attr-defined]
    assert timeout == 10.0


def test_exact_compatible_and_yanked_versions_have_stable_results() -> None:
    _, opener = opener_for(index_payload())
    compatible = analyze_availability("Demo==1.0", WINDOWS_312, opener=opener)
    _, opener = opener_for(index_payload())
    yanked = analyze_availability("demo==3.0", WINDOWS_312, opener=opener)

    assert compatible.project == "demo"
    assert compatible.selected_version == "1.0"
    assert compatible.available is True
    assert compatible.compatible_wheels == ("demo-1.0-cp312-cp312-win_amd64.whl",)
    assert yanked.available is False
    assert {finding.code for finding in yanked.findings} == {"file.yanked"}
    assert yanked.files[0].yanked_reason == "critical regression"
    assert "critical regression" in yanked.render_text()


@pytest.mark.parametrize(
    ("filename", "target", "code"),
    [
        ("demo-1.0-py313-none-any.whl", WINDOWS_312, "wheel.python_mismatch"),
        ("demo-1.0-cp312-cp313-win_amd64.whl", WINDOWS_312, "wheel.abi_mismatch"),
        (
            "demo-1.0-cp312-cp312-manylinux_2_17_x86_64.whl",
            WINDOWS_312,
            "wheel.platform_mismatch",
        ),
    ],
)
def test_wheel_axis_rejections(filename: str, target: object, code: str) -> None:
    payload = index_payload()
    payload["files"] = [
        {
            "filename": filename,
            "url": "https://files.example.invalid/candidate.whl",
            "hashes": {"sha256": "7" * 64},
            "requires-python": ">=3.9",
            "yanked": False,
        }
    ]
    _, opener = opener_for(payload)
    report = analyze_availability("demo==1.0", target, opener=opener)  # type: ignore[arg-type]
    assert report.available is False
    assert [finding.code for finding in report.findings] == [code]


def test_sdist_only_never_claims_buildability() -> None:
    payload = index_payload()
    payload["files"] = [
        {
            "filename": "demo-1.0.tar.gz",
            "url": "https://files.example.invalid/demo-1.0.tar.gz",
            "hashes": {"sha256": "8" * 64},
            "requires-python": ">=3.9",
            "yanked": False,
        }
    ]
    _, opener = opener_for(payload)
    report = analyze_availability("demo==1.0", WINDOWS_312, opener=opener)
    rendered = report.render_text()
    assert report.available is False
    assert [finding.code for finding in report.findings] == ["file.sdist"]
    assert "source distribution" in rendered
    assert "not as buildable" in rendered.lower()


def test_not_found_is_stable_unavailable_but_auth_and_network_are_input_errors() -> None:
    def missing(request: object, *, timeout: float) -> object:
        raise HTTPError("https://pypi.org/simple/missing/", 404, "Not Found", {}, None)

    report = analyze_availability("missing", WINDOWS_312, opener=missing)
    assert report.not_found is True
    assert report.available is False
    assert [finding.code for finding in report.findings] == ["project.not_found"]

    for error in (
        HTTPError("https://pypi.org/simple/demo/", 401, "Unauthorized", {}, None),
        HTTPError("https://pypi.org/simple/demo/", 403, "Forbidden", {}, None),
        URLError("timed out"),
    ):

        def failing(request: object, *, timeout: float, error: object = error) -> object:
            raise error  # type: ignore[misc]

        with pytest.raises(WheelInputError):
            analyze_availability("demo", WINDOWS_312, opener=failing)


@pytest.mark.parametrize(
    ("requirement", "message"),
    [
        ("not a requirement !!!", "invalid requirement"),
        ("demo[fast]", "extras"),
        ('demo; python_version < "3.13"', "markers"),
        ("demo @ https://example.invalid/demo.whl", "direct URLs"),
    ],
)
def test_requirement_scope_is_explicit(requirement: str, message: str) -> None:
    _, opener = opener_for(index_payload())
    with pytest.raises(WheelInputError, match=message):
        analyze_availability(requirement, WINDOWS_312, opener=opener)


@pytest.mark.parametrize(
    ("index_url", "message"),
    [
        ("http://pypi.org/simple", "HTTPS"),
        ("https://user:secret@example.invalid/simple", "credentials"),
        ("https://example.invalid/simple?token=secret", "query"),
    ],
)
def test_index_url_rejects_unsafe_forms(index_url: str, message: str) -> None:
    _, opener = opener_for(index_payload())
    with pytest.raises(WheelInputError, match=message):
        analyze_availability("demo", WINDOWS_312, index_url=index_url, opener=opener)


@pytest.mark.parametrize(
    ("payload", "content_type", "message"),
    [
        (b"{", "application/vnd.pypi.simple.v1+json", "JSON"),
        (
            {"meta": {"api-version": "2.0"}, "name": "demo", "files": []},
            "application/vnd.pypi.simple.v1+json",
            "major",
        ),
        (
            {"meta": {"api-version": "1.4"}, "name": "demo", "files": "wrong"},
            "application/vnd.pypi.simple.v1+json",
            "files",
        ),
        (index_payload(), "text/html", "content type"),
    ],
)
def test_malformed_index_responses_are_input_errors(
    payload: dict[str, object] | bytes, content_type: str, message: str
) -> None:
    _, opener = opener_for(payload, content_type=content_type)
    with pytest.raises(WheelInputError, match=message):
        analyze_availability("demo", WINDOWS_312, opener=opener)


def test_oversized_index_response_is_refused() -> None:
    _, opener = opener_for(b"x" * (MAX_INDEX_BYTES + 1))
    with pytest.raises(WheelInputError, match="8 MiB"):
        analyze_availability("demo", WINDOWS_312, opener=opener)


def test_malformed_file_is_evidence_when_selected_release_has_no_parseable_files() -> None:
    payload = {
        "meta": {"api-version": "1.4"},
        "name": "demo",
        "versions": ["1.0"],
        "files": [
            {
                "filename": "not-a-valid-distribution.whl",
                "url": "https://files.example.invalid/not-valid.whl",
                "hashes": {"sha256": "9" * 64},
                "yanked": False,
            }
        ],
    }
    _, opener = opener_for(payload)
    report = analyze_availability("demo==1.0", WINDOWS_312, opener=opener)
    assert report.selected_version == "1.0"
    assert [finding.code for finding in report.findings] == [
        "file.invalid_filename",
        "release.no_files",
    ]


def test_cli_availability_preserves_zero_one_two_exit_semantics(
    monkeypatch: pytest.MonkeyPatch, capsys: object
) -> None:
    _, compatible_opener = opener_for(index_payload())
    monkeypatch.setattr("wheelwhy.availability.urlopen", compatible_opener)
    assert main(["availability", "demo==1.0", *target_args(), "--json"]) == EXIT_OK
    assert json.loads(capsys.readouterr().out)["available"] is True  # type: ignore[attr-defined]

    _, blocked_opener = opener_for(index_payload())
    monkeypatch.setattr("wheelwhy.availability.urlopen", blocked_opener)
    assert main(["availability", "demo==2.0", *target_args(), "--no-color"]) == EXIT_INCOMPATIBLE
    assert "NO WHEEL" in capsys.readouterr().out  # type: ignore[attr-defined]

    monkeypatch.setattr(
        "wheelwhy.availability.urlopen",
        lambda request, timeout: (_ for _ in ()).throw(URLError("offline")),
    )
    assert main(["availability", "demo", *target_args(), "--json"]) == EXIT_INPUT_ERROR
    assert "error" in json.loads(capsys.readouterr().out)  # type: ignore[attr-defined]


def target_args() -> list[str]:
    return ["--python", "3.12", "--platform", "win_amd64"]
