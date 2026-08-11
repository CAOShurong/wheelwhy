from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from scripts.build_pyz import build


def run_zipapp(path: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(path), *arguments],
        check=False,
        capture_output=True,
        text=True,
    )


def test_zipapp_propagates_cli_success_and_input_error_exit_codes(tmp_path: Path) -> None:
    path = tmp_path / "wheelwhy.pyz"
    build(path)

    success = run_zipapp(path, "doctor", "--json")
    assert success.returncode == 0
    assert json.loads(success.stdout)["wheelwhy"] == "0.3.0"

    failure = run_zipapp(
        path,
        "availability",
        "demo",
        "--index-url",
        "http://pypi.org/simple",
        "--json",
    )
    assert failure.returncode == 2
    assert json.loads(failure.stdout)["error"] == "--index-url must use HTTPS"
