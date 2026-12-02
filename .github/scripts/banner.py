#!/usr/bin/env python3
# Kept identical to .gitlab/banner.py of https://gitlab.com/zairakai/gitlab-profile: change both together.
"""Builds the banner of the profile from the icon that already exists: banner.svg, banner.png and banner.webp.

The texts and the pills come from the `banner` block of the project list (`projects.json`); the icon is the one of the repository
(`assets/icon.svg` by default), embedded as it is. The layout follows the identity of the banners (1280 x 640,
dark tinted panel, icon at scale 0.5, title, subtitle, pills): see zairakai/packages/identite-icones in the
knowledge base.

With --projects (and LOCAL_ROOT set to the folder of the clones, PLATFORM to the platform of those clones), the banner of each
project of the list is rebuilt in its own clone, in the colors of its platform, from what its card shows: the name as the title, the description as the subtitle and the topics as the
pills. Only the files that the clone already has (svg, png, webp) are replaced, in assets/ or in resources/images/ (the Laravel
applications); nothing is committed.

Usage (from the root of the repository):
    python .gitlab/banner.py [OUT_DIR]       OUT_DIR defaults to assets
    python .gitlab/banner.py --projects

The PNG and the WebP need `cairosvg` and `pillow`; without them only the SVG is written.
"""

from __future__ import annotations

import json
import os
import re
import sys
from html import escape
from pathlib import Path

import cards_ui as ui

# The same list as the cards read (PROJECTS), the one of the GitHub profile by default.
CONFIG = Path(os.environ.get("PROJECTS", ".github/projects.json"))
FONT_TITLE = "'Segoe UI', 'DejaVu Sans', sans-serif"
FONT_PILL = "'DejaVu Sans', sans-serif"
PILL_HEIGHT, PILL_GAP, PILL_FIRST_ROW, PILL_ROW_STEP = 52, 16, 458, 68
LEFT, RIGHT = 120, 1160
TITLE_X, SUBTITLE_X = 440, 444
IMAGE_FOLDERS = ("assets", "resources/images")
# The fonts the PNG is drawn with, to measure the texts: the same width as the picture, so nothing overflows.
FONT_REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def width(text: str, size: int, bold: bool = False) -> float:
    from PIL import ImageFont

    return ImageFont.truetype(FONT_BOLD if bold else FONT_REGULAR, size).getlength(text)


def title_size(title: str) -> int:
    """72 px, smaller for a long title so that it stays inside the banner."""
    size = 72
    while size > 44 and width(title, size, True) > RIGHT - TITLE_X:
        size -= 2
    return size


def wrap(text: str) -> tuple[list[str], int, int]:
    """The subtitle on 2 lines of 34 px or, for a longer text, 3 lines of a smaller size: (lines, size, step)."""
    for size, step, limit in ((34, 44, 2), (30, 40, 3), (28, 38, 3)):
        lines, line = [], ""
        for word in text.split():
            candidate = f"{line} {word}".strip()
            if line and width(candidate, size) > RIGHT - SUBTITLE_X:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
        if len(lines) <= limit:
            return lines, size, step
    raise SystemExit(f"subtitle too long for the banner: {text}")


def icon_content(path: Path) -> str:
    """What is inside the <svg> of the icon, so that it can be placed in the banner."""
    text = path.read_text(encoding="utf-8")
    match = re.search(r"<svg[^>]*>(.*)</svg>", text, re.S)
    if not match:
        raise SystemExit(f"{path} is not an SVG")
    return match.group(1)


def pills(labels: list[str]) -> str:
    out, x, y = [], LEFT, PILL_FIRST_ROW
    for label in labels:
        width = int(len(label) * 15.5 + 56)
        if x + width > RIGHT:
            x, y = LEFT, y + PILL_ROW_STEP
        out.append(
            f'<rect x="{x}" y="{y}" width="{width}" height="{PILL_HEIGHT}" rx="{PILL_HEIGHT // 2}" fill="#FFFFFF" fill-opacity=".18" '
            f'stroke="#FFFFFF" stroke-opacity=".40" stroke-width="2"/>'
            f'<text x="{x + width / 2:g}" y="{y + 35}" text-anchor="middle" font-family="{FONT_PILL}" font-size="24" '
            f'fill="#FFFFFF">{escape(label)}</text>'
        )
        x += width + PILL_GAP
    return "\n".join(out)


def banner_svg(config: dict, icon: str, size: int = 72, subtitle_size: int = 34, step: int = 44, platform: str = "gitlab") -> str:
    slug = config["slug"]
    top, bottom = ui.THEMES[platform][:2]
    subtitle = "\n".join(
        f'<text x="{SUBTITLE_X}" y="{340 + step * index}" font-family="{FONT_TITLE}" font-size="{subtitle_size}" fill="#FFFFFF" fill-opacity=".85">{escape(line)}</text>'
        for index, line in enumerate(config["subtitle"])
    )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="640" viewBox="0 0 1280 640">
<defs><linearGradient id="bn-{slug}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient><clipPath id="rc-{slug}"><rect width="1280" height="640" rx="32"/></clipPath></defs>
<g clip-path="url(#rc-{slug})">
<rect width="1280" height="640" fill="url(#bn-{slug})"/>
<ellipse cx="640" cy="-200" rx="900" ry="320" fill="#FFFFFF" fill-opacity=".09"/>
<g transform="matrix(0.5,0,0,0.5,{LEFT},160)">{icon}</g>
<text x="{TITLE_X}" y="270" font-family="{FONT_TITLE}" font-weight="700" font-size="{size}" fill="#FFFFFF">{escape(config["title"])}</text>
{subtitle}
{pills(config["pills"])}
</g>
<rect x="2" y="2" width="1276" height="636" rx="30" fill="none" stroke="#94A3B8" stroke-opacity=".55" stroke-width="4"/>
</svg>
"""


def render_rasters(svg_path: Path, formats: tuple[str, ...] = ("png", "webp")) -> None:
    try:
        import io

        import cairosvg
        from PIL import Image
    except ImportError:
        print("cairosvg or pillow missing: only the SVG is written", file=sys.stderr)
        return
    png = cairosvg.svg2png(url=str(svg_path), output_width=1280, output_height=640)
    if "png" in formats:
        svg_path.with_suffix(".png").write_bytes(png)
    # The WebP keeps the transparent corners of the card.
    if "webp" in formats:
        Image.open(io.BytesIO(png)).convert("RGBA").save(svg_path.with_suffix(".webp"), quality=90)


def project_banners(config: dict) -> None:
    """The banner of each project of the list that lives on the platform (PLATFORM), in its own clone."""
    import project_cards as pc

    if not pc.LOCAL_ROOT:
        raise SystemExit("--projects needs LOCAL_ROOT, the folder that holds the clones")
    for project in config["projects"]:
        if pc.PLATFORM not in ("all", project["platform"]):
            continue
        directory = pc.local_dir(pc.LOCAL_ROOT, project["repo"])
        # The banner and the icon are in assets/, or in resources/images/ for the Laravel applications.
        assets = next((directory / name for name in IMAGE_FOLDERS if directory and (directory / name / "banner.svg").exists()), None)
        if not assets or not (assets / "icon.svg").exists():
            print(f"{project['slug']}: no banner or no icon in the clone, skipped")
            continue
        lines, subtitle_size, step = wrap(project["description"])
        banner = {"slug": project["slug"], "title": project["name"], "subtitle": lines, "pills": project["topics"]}
        formats = tuple(f for f in ("png", "webp") if (assets / f"banner.{f}").exists())
        svg_path = assets / "banner.svg"
        svg_path.write_text(banner_svg(banner, icon_content(assets / "icon.svg"), title_size(project["name"]), subtitle_size, step, project["platform"]), encoding="utf-8")
        render_rasters(svg_path, formats)
        print(f"{project['slug']}: title {title_size(project['name'])} px, subtitle {len(lines)} lines of {subtitle_size} px, {len(project['topics'])} pills")


def main() -> None:
    config_all = json.loads(CONFIG.read_text(encoding="utf-8"))
    if "--projects" in sys.argv:
        project_banners(config_all)
        return
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("assets")
    config = config_all["banner"]
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / "banner.svg"
    svg_path.write_text(banner_svg(config, icon_content(Path(config["icon"]))), encoding="utf-8")
    render_rasters(svg_path)
    print(f"banner written to {out_dir}")


if __name__ == "__main__":
    main()
