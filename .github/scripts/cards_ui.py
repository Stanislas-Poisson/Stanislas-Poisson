# Kept identical to .gitlab/cards_ui.py of https://gitlab.com/zairakai/gitlab-profile: change both together.
"""Drawing of the cards of the profiles: same size and same identity as the banners (1280 x 640).

A card is a dark tinted panel with, from top to bottom: the logo and the name (the logo of the platform in the
corner), a text, pills, the languages, then one row of figures. GitLab is the Zairakai identity (violet), GitHub
the Stanislas-Poisson one (blue); see the identity of the icons and banners in the knowledge base.
"""

from __future__ import annotations

import textwrap
from html import escape

WIDTH = 1280
HEIGHT = 640
MARGIN = 64
INNER = WIDTH - 2 * MARGIN
GAP = 24

GITHUB_ICON = (
    "M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04"
    "-3.338.724-4.042-1.61-4.042-1.61-.546-1.387-1.333-1.756-1.333-1.756-1.089-.745.084-.729.084-.729 1.205.084 1.838 "
    "1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-"
    "1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 "
    "2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-"
    "2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 "
    "17.592 24 12.297c0-6.627-5.373-12-12-12"
)
GITLAB_ICON = "M12 22.4 1.5 14.8l1.6-4.9L6.2 2.4l2.2 6.6h7.2l2.2-6.6 3.1 7.5 1.6 4.9z"
BOX_ICON = "M12 1 3 5.5v9L12 19l9-4.5v-9zm0 2.2 5.9 2.9L12 9 6.1 6.1zM5 7.7l6 3v6.5l-6-3zm14 0v6.5l-6 3v-6.5z"

# Per platform: card gradient (top, bottom) and icon tile gradient (start, end).
THEMES = {
    "gitlab": ("#2E1450", "#150A26", "#A855F7", "#DB2777"),
    "github": ("#10245A", "#08122F", "#3B82F6", "#1D4ED8"),
}

# Colors of GitHub for the usual languages.
LANGUAGE_COLORS = {
    "PHP": "#4f5d95", "JavaScript": "#f1e05a", "TypeScript": "#3178c6", "Vue": "#41b883", "SCSS": "#c6538c",
    "CSS": "#563d7c", "HTML": "#e34c26", "Shell": "#89e051", "Makefile": "#427819", "Blade": "#f7523f",
    "Dockerfile": "#384d54", "Python": "#3572a5",
}
FALLBACK_LANGUAGE_COLOR = "#8b949e"

FONT = "-apple-system,'Segoe UI',Helvetica,Arial,sans-serif"


def frame(platform: str, label: str, content: str) -> str:
    """The dark panel of the identity, with the content inside."""
    top, bottom, start, end = THEMES[platform]
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" '
        f'role="img" aria-label="{escape(label)}"><defs>'
        f'<linearGradient id="card-bg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/></linearGradient>'
        f'<linearGradient id="icon-bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{start}"/><stop offset="1" stop-color="{end}"/></linearGradient>'
        f'<clipPath id="card-clip"><rect width="{WIDTH}" height="{HEIGHT}" rx="32"/></clipPath></defs>'
        f'<rect width="{WIDTH}" height="{HEIGHT}" rx="32" fill="url(#card-bg)"/>'
        f'<g clip-path="url(#card-clip)"><ellipse cx="640" cy="-140" rx="820" ry="300" fill="#fff" fill-opacity=".09"/></g>'
        f'<rect x="2" y="2" width="{WIDTH - 4}" height="{HEIGHT - 4}" rx="30" fill="none" stroke="#94A3B8" stroke-opacity=".55" stroke-width="4"/>'
        f'<g font-family="{FONT}" fill="#fff">{content}</g></svg>\n'
    )


def glyph_tile(path: str, scale: float = 3.2) -> str:
    """A 24 x 24 glyph in white on the rounded gradient tile of the icons."""
    offset = (108 - 24 * scale) / 2
    return (
        f'<rect x="{MARGIN}" y="44" width="108" height="108" rx="30" fill="url(#icon-bg)"/>'
        f'<rect x="{MARGIN + 1}" y="45" width="106" height="106" rx="29" fill="none" stroke="#fff" stroke-opacity=".22" stroke-width="2"/>'
        f'<g transform="translate({MARGIN + offset:g} {44 + offset:g}) scale({scale})"><path d="{path}"/></g>'
    )


def image_icon(uri: str) -> str:
    """The icon of a repository (a rounded tile already), as a data URI."""
    return f'<image x="{MARGIN}" y="44" width="108" height="108" href="{uri}"/>'


def white_icon(uri: str) -> str:
    """A logo on a white rounded tile (data.gouv.fr)."""
    return (
        f'<rect x="{MARGIN}" y="44" width="108" height="108" rx="30" fill="#fff"/>'
        f'<image x="{MARGIN + 12}" y="56" width="84" height="84" href="{uri}"/>'
    )


def corner(path: str) -> str:
    """The logo of the platform, top right."""
    return f'<g transform="translate({WIDTH - MARGIN - 80} 64) scale(3.3)" opacity=".85"><path d="{path}"/></g>'


def header(icon: str, title: str, corner_svg: str) -> str:
    return f'{icon}<text x="204" y="122" font-size="60" font-weight="700">{escape(title)}</text>{corner_svg}'


def wrap(text: str, lines: int = 3, width: int = 68) -> list[str]:
    """The text on at most `lines` lines; a longer one ends with an ellipsis, never in the middle of a word."""
    rows = textwrap.wrap(text, width)
    if len(rows) > lines:
        rows = rows[:lines]
        rows[-1] = " ".join(rows[-1].split()[:-1]).rstrip(" ,.(") + "…"
    return rows


def text_block(rows: list[str], y: int = 214, size: int = 34, step: int = 44) -> str:
    return "".join(
        f'<text x="{MARGIN}" y="{y + step * index}" font-size="{size}" fill-opacity=".85">{escape(row)}</text>'
        for index, row in enumerate(rows)
    )


def pills(labels: list[str], y: int, height: int = 48, size: int = 23, rows: int = 1) -> str:
    """Pills of the banners: white at 18 %, outline white at 40 %. What does not fit in `rows` rows is left out."""
    out, x, row = "", MARGIN, 1
    for label in labels:
        width = len(label) * size * 0.6 + height
        if x + width > MARGIN + INNER:
            row += 1
            if row > rows:
                break
            x, y = MARGIN, y + height + 12
        out += (
            f'<rect x="{x:g}" y="{y}" width="{width:g}" height="{height}" rx="{height / 2:g}" fill="#fff" fill-opacity=".18" '
            f'stroke="#fff" stroke-opacity=".40" stroke-width="2"/>'
            f'<text x="{x + width / 2:g}" y="{y + height / 2 + size * 0.35:g}" text-anchor="middle" font-size="{size}" '
            f'font-weight="600">{escape(label)}</text>'
        )
        x += width + 14
    return out


def visible_widths(percents: list[float], minimum: float = 8, width: float = INNER) -> list[float]:
    """Widths of the segments of a bar: a small share keeps `minimum` px, taken from the big ones (the labels keep the true share)."""
    widths = [width * percent / 100 for percent in percents]
    missing = sum(minimum - w for w in widths if w < minimum)
    if missing:
        big = sum(w for w in widths if w >= minimum * 5)
        factor = (big - missing) / big if big > missing else 1
        widths = [minimum if w < minimum else w * factor if w >= minimum * 5 else w for w in widths]
    return widths


def languages_bar(languages: list[tuple[str, float]], y: int = 424, rows: int = 1) -> str:
    """A bar split in proportion to each language, the first four (eight with two rows) named under it."""
    if not languages:
        return ""
    languages = sorted(languages, key=lambda language: -language[1])
    bar, x = "", float(MARGIN)
    for (name, _), size in zip(languages, visible_widths([percent for _, percent in languages])):
        bar += f'<rect x="{x:.1f}" y="{y}" width="{size:.1f}" height="14" fill="{LANGUAGE_COLORS.get(name, FALLBACK_LANGUAGE_COLOR)}"/>'
        x += size
    out = f'<clipPath id="bar"><rect x="{MARGIN}" y="{y}" width="{INNER}" height="14" rx="7"/></clipPath><g clip-path="url(#bar)">{bar}</g>'
    for index, (name, percent) in enumerate(languages[:4 * rows]):
        if index % 4 == 0:
            x = float(MARGIN)
        top = y + 44 + 44 * (index // 4)
        label = f"{name} {round(percent, 1):g}%"
        out += (
            f'<circle cx="{x + 9:g}" cy="{top}" r="9" fill="{LANGUAGE_COLORS.get(name, FALLBACK_LANGUAGE_COLOR)}"/>'
            f'<text x="{x + 28:g}" y="{top + 8}" font-size="24" fill-opacity=".85">{escape(label)}</text>'
        )
        x += 28 + len(label) * 13.4 + 44
    return out


def tiles(items: list[tuple[str, str]], y: int = 508, height: int = 88, per_row: int | None = None, value_size: int = 34, label_size: int = 22) -> str:
    """Tiles whose width follows the number of a row: 4 take 25 %, 3 take a third, 2 take half, 1 takes a third."""
    # No value to show: no tiles (and no division by zero below).
    if not items:
        return ""
    per_row = per_row or len(items)
    columns = {1: 3, 2: 2, 3: 3, 4: 4}.get(per_row, 3)
    width = (INNER - GAP * (columns - 1)) / columns
    out = ""
    for start in range(0, len(items), per_row):
        top = y + (start // per_row) * (height + 16)
        for index, (value, label) in enumerate(items[start:start + per_row]):
            x = MARGIN + index * (width + GAP)
            out += (
                f'<rect x="{x:g}" y="{top}" width="{width:g}" height="{height}" rx="16" fill="#fff" fill-opacity=".12" '
                f'stroke="#fff" stroke-opacity=".30" stroke-width="2"/>'
                f'<text x="{x + 28:g}" y="{top + round(height * .5)}" font-size="{value_size}" font-weight="700">{escape(value)}</text>'
                f'<text x="{x + 28:g}" y="{top + round(height * .807)}" font-size="{label_size}" fill-opacity=".72">{escape(label)}</text>'
            )
    return out
