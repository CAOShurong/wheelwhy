"""Create clearly labeled synthetic wheels for the README demonstration."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def record_row(path: str, data: bytes) -> tuple[str, str, str]:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
    return path, f"sha256={digest.decode('ascii')}", str(len(data))


def make_wheel(root: Path, tag: str) -> Path:
    filename = f"tensor_demo-1.0-{tag}.whl"
    path = root / filename
    dist_info = "tensor_demo-1.0.dist-info"
    members = {
        "tensor_demo/__init__.py": b"DEMO_DATA = True\n",
        f"{dist_info}/METADATA": (
            b"Metadata-Version: 2.4\nName: tensor-demo\nVersion: 1.0\nRequires-Python: >=3.9\n"
        ),
        f"{dist_info}/WHEEL": (
            f"Wheel-Version: 1.0\nGenerator: wheelwhy-demo\nRoot-Is-Purelib: false\nTag: {tag}\n"
        ).encode(),
    }
    rows = [record_row(name, data) for name, data in members.items()]
    rows.append((f"{dist_info}/RECORD", "", ""))
    record = io.StringIO(newline="")
    csv.writer(record, lineterminator="\n").writerows(rows)
    members[f"{dist_info}/RECORD"] = record.getvalue().encode()

    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return path


def main() -> int:
    root = Path(__file__).resolve().parents[1] / "examples" / "wheels"
    root.mkdir(parents=True, exist_ok=True)
    for path in root.glob("*.whl"):
        path.unlink()
    make_wheel(root, "cp312-cp312-win_amd64")
    make_wheel(root, "cp313-cp313-win_amd64")
    make_wheel(root, "cp312-cp312-manylinux_2_17_x86_64")
    print(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
