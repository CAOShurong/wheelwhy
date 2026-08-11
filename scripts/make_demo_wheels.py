"""Create clearly labeled synthetic wheels for the README demonstration."""

from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def make_wheel(root: Path, tag: str) -> Path:
    filename = f"tensor_demo-1.0-{tag}.whl"
    path = root / filename
    dist_info = "tensor_demo-1.0.dist-info"
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        archive.writestr("tensor_demo/__init__.py", "DEMO_DATA = True\n")
        archive.writestr(
            f"{dist_info}/METADATA",
            "Metadata-Version: 2.4\nName: tensor-demo\nVersion: 1.0\nRequires-Python: >=3.9\n",
        )
        archive.writestr(
            f"{dist_info}/WHEEL",
            f"Wheel-Version: 1.0\nGenerator: wheelwhy-demo\nRoot-Is-Purelib: false\nTag: {tag}\n",
        )
        archive.writestr(f"{dist_info}/RECORD", "")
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
