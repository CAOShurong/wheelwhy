# ruff: noqa: E501
"""Render README terminal images from actual WheelWhy command output."""

from __future__ import annotations

import html
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

PROJECT = Path(__file__).resolve().parents[1]
WHEELS = PROJECT / "examples" / "wheels"
DOCS = PROJECT / "docs"


def capture(arguments: list[str], expected_exit: int) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "wheelwhy", *arguments],
        cwd=PROJECT,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != expected_exit:
        raise RuntimeError(
            f"expected exit {expected_exit}, got {result.returncode}: {result.stderr}"
        )
    return result.stdout.rstrip()


def line_color(line: str) -> str:
    if "PASS" in line or line.lstrip().startswith(("+", "SELECT")):
        return "#75e6a4"
    if "BLOCKED" in line or "NO WHEEL" in line or line.lstrip().startswith(("x", "NO MATCH")):
        return "#ff7b86"
    if line.lstrip().startswith("~") or line.startswith(
        ("Next", "Rejected", "Candidate evidence", "Alternative")
    ):
        return "#ffd166"
    if line.startswith("WheelWhy") or line.startswith("Target:"):
        return "#d7e4ff"
    return "#b9c7df"


def render_svg(title: str, command: str, output: str, destination: Path) -> None:
    lines = output.splitlines()
    width = 1200
    height = 126 + max(10, len(lines)) * 30 + 36
    text_nodes = []
    for index, line in enumerate(lines):
        text_nodes.append(
            f'<text x="42" y="{142 + index * 30}" fill="{line_color(line)}">'
            f"{html.escape(line)}</text>"
        )
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#101726"/>
      <stop offset="1" stop-color="#17243a"/>
    </linearGradient>
    <filter id="shadow"><feDropShadow dx="0" dy="10" stdDeviation="14" flood-opacity="0.35"/></filter>
  </defs>
  <rect width="1200" height="{height}" fill="#edf2f8"/>
  <rect x="20" y="20" width="1160" height="{height - 40}" rx="15" fill="url(#bg)" filter="url(#shadow)"/>
  <circle cx="50" cy="51" r="7" fill="#ff6b6b"/>
  <circle cx="74" cy="51" r="7" fill="#ffd166"/>
  <circle cx="98" cy="51" r="7" fill="#75e6a4"/>
  <text x="600" y="57" text-anchor="middle" fill="#8fa6c7" font-family="ui-monospace, SFMono-Regular, Consolas, monospace" font-size="18">{html.escape(title)}</text>
  <text x="42" y="101" fill="#78c6ff" font-family="ui-monospace, SFMono-Regular, Consolas, monospace" font-size="18">$ {html.escape(command)}</text>
  <g font-family="ui-monospace, SFMono-Regular, Consolas, monospace" font-size="18">
    {"".join(text_nodes)}
  </g>
</svg>
"""
    destination.write_text(svg, encoding="utf-8", newline="\n")


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        Path("C:/Windows/Fonts/consolab.ttf" if bold else "C:/Windows/Fonts/consola.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf")
        if bold
        else Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default(size=size)


def render_png(title: str, command: str, output: str, destination: Path) -> None:
    lines = output.splitlines()
    width = 1200
    height = 150 + max(10, len(lines)) * 34 + 44
    image = Image.new("RGB", (width, height), "#edf2f8")
    shadow = Image.new("RGBA", image.size, (0, 0, 0, 0))
    shadow_draw = ImageDraw.Draw(shadow)
    shadow_draw.rounded_rectangle(
        (27, 30, width - 13, height - 10), radius=18, fill=(15, 23, 38, 105)
    )
    shadow = shadow.filter(ImageFilter.GaussianBlur(12))
    image.paste(shadow, (0, 0), shadow)

    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((20, 20, width - 20, height - 20), radius=18, fill="#121d30")
    draw.ellipse((43, 43, 57, 57), fill="#ff6b6b")
    draw.ellipse((67, 43, 81, 57), fill="#ffd166")
    draw.ellipse((91, 43, 105, 57), fill="#75e6a4")
    regular = _font(20)
    bold = _font(20, bold=True)
    title_font = _font(18)
    title_box = draw.textbbox((0, 0), title, font=title_font)
    title_width = title_box[2] - title_box[0]
    draw.text(((width - title_width) / 2, 39), title, font=title_font, fill="#8fa6c7")
    draw.text((42, 91), f"$ {command}", font=regular, fill="#78c6ff")
    for index, line in enumerate(lines):
        color = line_color(line)
        font = bold if line.startswith(("WheelWhy", "SELECT", "Next")) else regular
        draw.text((42, 139 + index * 34), line, font=font, fill=color)
    image.save(destination, format="PNG", optimize=True)


def main() -> int:
    explain_args = [
        "explain",
        str(WHEELS / "tensor_demo-1.0-cp313-cp313-win_amd64.whl"),
        "--python",
        "3.12",
        "--platform",
        "win_amd64",
        "--no-color",
    ]
    explain_output = capture(explain_args, expected_exit=1)
    (DOCS / "explain-output.txt").write_text(explain_output + "\n", encoding="utf-8", newline="\n")
    render_svg(
        "WheelWhy - exact incompatibility",
        "wheelwhy explain tensor_demo-1.0-cp313-cp313-win_amd64.whl --python 3.12 --platform win_amd64",
        explain_output,
        DOCS / "explain.svg",
    )
    render_png(
        "WheelWhy - exact incompatibility",
        "wheelwhy explain tensor_demo-1.0-cp313-cp313-win_amd64.whl --python 3.12 --platform win_amd64",
        explain_output,
        DOCS / "explain.png",
    )

    choose_args = [
        "choose",
        str(WHEELS),
        "--python",
        "3.12",
        "--platform",
        "win_amd64",
        "--no-color",
    ]
    choose_output = capture(choose_args, expected_exit=0)
    (DOCS / "choose-output.txt").write_text(choose_output + "\n", encoding="utf-8", newline="\n")
    render_svg(
        "WheelWhy - release artifact selection",
        "wheelwhy choose dist/ --python 3.12 --platform win_amd64",
        choose_output,
        DOCS / "choose.svg",
    )
    render_png(
        "WheelWhy - release artifact selection",
        "wheelwhy choose dist/ --python 3.12 --platform win_amd64",
        choose_output,
        DOCS / "choose.png",
    )
    verify_args = [
        "verify",
        str(WHEELS / "tensor_demo-1.0-cp312-cp312-win_amd64.whl"),
        "--python",
        "3.12",
        "--platform",
        "win_amd64",
        "--no-color",
    ]
    verify_output = capture(verify_args, expected_exit=0)
    (DOCS / "verify-output.txt").write_text(verify_output + "\n", encoding="utf-8", newline="\n")
    render_svg(
        "WheelWhy - compatibility and integrity",
        "wheelwhy verify tensor_demo-1.0-cp312-cp312-win_amd64.whl --python 3.12 --platform win_amd64",
        verify_output,
        DOCS / "verify.svg",
    )
    render_png(
        "WheelWhy - compatibility and integrity",
        "wheelwhy verify tensor_demo-1.0-cp312-cp312-win_amd64.whl --python 3.12 --platform win_amd64",
        verify_output,
        DOCS / "verify.png",
    )
    availability_args = [
        "availability",
        "numpy==2.3.0",
        "--python",
        "3.9",
        "--platform",
        "win_amd64",
        "--no-color",
    ]
    availability_output = capture(availability_args, expected_exit=1)
    (DOCS / "availability-output.txt").write_text(
        availability_output + "\n", encoding="utf-8", newline="\n"
    )
    render_svg(
        "WheelWhy - one-request index evidence",
        'wheelwhy availability "numpy==2.3.0" --python 3.9 --platform win_amd64',
        availability_output,
        DOCS / "availability.svg",
    )
    render_png(
        "WheelWhy - one-request index evidence",
        'wheelwhy availability "numpy==2.3.0" --python 3.9 --platform win_amd64',
        availability_output,
        DOCS / "availability.png",
    )
    print(DOCS / "explain.svg")
    print(DOCS / "choose.svg")
    print(DOCS / "verify.svg")
    print(DOCS / "explain.png")
    print(DOCS / "choose.png")
    print(DOCS / "verify.png")
    print(DOCS / "availability.svg")
    print(DOCS / "availability.png")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
