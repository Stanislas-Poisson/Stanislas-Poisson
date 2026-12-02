#!/usr/bin/env python3
# Kept identical to .gitlab/charts.py of https://gitlab.com/zairakai/gitlab-profile: change both together.
"""Charts drawn on the cards of the profile, in the identity of `cards_ui.py` (1280 x 640).

    activity.svg        commits per day over 53 weeks, like the contributions of GitHub
    punch-card.svg      commits by day of the week and hour (UTC)
    releases.svg        releases per month
    merge-requests.svg  merge requests merged per month, with the median time before the merge
    downloads.svg       package downloads of the month over time (history of stats-gitlab.json)
    top-packages.svg    downloads of the month of the best packages
    freshness.svg       the most recently active projects, with their last release and pipeline
    registries.svg      npm, Packagist and Docker over time (history of stats.json, needs two runs)

Every chart exists for the whole group, for each sub-group and for each project, with the overview card of the group.
With PLATFORM=github (the profile repository) only the first three exist, for the whole profile and for each project.
Only the public projects of the group are read. The commits, releases and merge requests are collected once
and kept in a JSON file, so the cards can be drawn again without asking GitLab.

With CHARTS_LOCAL_ROOT set to the folder that holds the clones of the group (Dockers/, NPM-Packages/, handbook/ ...),
the commits and the releases (tags) are read from the local repositories after a `git fetch`, which is instant and
has no rate limit. The merge requests only exist in GitLab, so they still come from the API.

Usage (from the root of the repository):
    python .gitlab/charts.py [OUT_DIR] [DATA_FILE]
OUT_DIR defaults to assets/charts (all/, groups/<group>/, projects/<slug>/), PROJECT_STATS is the file the project
cards keep (assets/projects/stats-gitlab.json), DATA_FILE to OUT_DIR/charts-data.json (read when it exists, written otherwise).
"""

from __future__ import annotations

import base64
import json
import os
import statistics
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import cards_ui as ui
import project_cards as pc

# The same list as project_cards.py reads (PROJECTS), the one of the GitHub profile by default.
CONFIG = Path(os.environ.get("PROJECTS", ".github/projects.json"))
# The platform whose projects are drawn: gitlab (the group, its sub-groups and projects) or github (the profile and its projects).
PLATFORM = os.environ.get("PLATFORM", "gitlab")
PROJECT_STATS = Path(os.environ.get("PROJECT_STATS", f"assets/projects/stats-{PLATFORM}.json"))
GROUP_STATS = Path("assets/stats.json")
# Same projects as generate_stats.py leaves out, and the commits of the bot that refreshes the cards.
EXCLUDED_PROJECTS = {"gitlab-profile", "tooling"}
BOT = {"gitlab": "GitLab CI", "github": "github-actions[bot]"}[PLATFORM]
# On GitHub only the three validated charts are drawn (activity, punch card, releases): no sub-groups, merge requests
# or registry history.

WEEKS = 53
# The accent of the charts follows the platform: purple on GitLab, blue on GitHub (strong, medium, pale).
ACCENT, ACCENT_MEDIUM, ACCENT_PALE = {"gitlab": ("#A855F7", "#C77DFF", "#F0ABFC"), "github": ("#3B82F6", "#60A5FA", "#BFDBFE")}[PLATFORM]
# Heatmap: from "no commit" to "many", (color, opacity).
# Heatmap: from "no commit" to "many", (color, opacity).
HEAT = (("#FFFFFF", .12), (ACCENT, .40), (ACCENT, .70), (ACCENT_MEDIUM, .90), (ACCENT_PALE, 1))
LINE = ACCENT_PALE
OK, BAD, IDLE = "#4ADE80", "#F87171", "#94A3B8"
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def parse(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------------

def paged(path: str, limit: int = 40):
    """Every item of a GitLab list, a page of 100 at a time."""
    separator = "&" if "?" in path else "?"
    for page in range(1, limit + 1):
        batch = pc.gitlab(f"{path}{separator}per_page=100&page={page}") or []
        yield from batch
        if len(batch) < 100:
            return


def group_projects(group: str) -> dict[str, dict]:
    """The public projects of the group by path, with what GitLab says about them (the features they turned off)."""
    projects = pc.gitlab(f"/groups/{group}/projects?include_subgroups=true&visibility=public&archived=false&per_page=100") or []
    return {p["path_with_namespace"]: p for p in sorted(projects, key=lambda p: p["path_with_namespace"]) if p["path"] not in EXCLUDED_PROJECTS}


def group_repos(group: str) -> list[str]:
    return list(group_projects(group))


def git(directory: Path, *args: str) -> list[str]:
    result = subprocess.run(["git", "-C", str(directory), *args], capture_output=True, text=True, timeout=120)
    return result.stdout.splitlines() if result.returncode == 0 else []


def local_commits_releases(directory: Path, since: str) -> tuple[list[str], list[str]] | None:
    """Commits of origin/main (without the bot) and tags with their date, or None when the clone has no origin/main."""
    subprocess.run(["git", "-C", str(directory), "fetch", "-q", "--tags", "origin"], capture_output=True, timeout=120)
    log = git(directory, "log", "origin/main", f"--since={since}", "--format=%cI%x09%an")
    if not log and not git(directory, "rev-parse", "--verify", "-q", "origin/main"):
        return None
    commits = [line.split("\t")[0] for line in log if line.split("\t")[-1] != BOT]
    return commits, git(directory, "for-each-ref", "refs/tags", "--format=%(creatordate:iso-strict)")


def github_pages(path: str, limit: int = 40):
    """Every item of a GitHub list, a page of 100 at a time."""
    separator = "&" if "?" in path else "?"
    for page in range(1, limit + 1):
        batch = pc.github(f"{path}{separator}per_page=100&page={page}") or []
        yield from batch
        if len(batch) < 100:
            return


def collect(config: dict, today: date) -> dict:
    since = f"{today - timedelta(days=WEEKS * 7)}T00:00:00Z"
    data: dict = {"collected_at": str(today), "commits": {}, "releases": {}, "merge_requests": {}}
    if PLATFORM == "github":
        projects = {p["repo"]: {} for p in own_projects(config)}
    else:
        projects = group_projects(config["gitlab_group"])
    repos = list(projects)
    if not repos:
        raise SystemExit(f"no project read from {PLATFORM} (rate limit?): nothing written")
    for repo in repos:
        encoded = pc.urllib.parse.quote(repo, safe="")
        root = os.environ.get("CHARTS_LOCAL_ROOT")
        directory = pc.local_dir(Path(root), repo) if root else None
        local = local_commits_releases(directory, since) if directory else None
        if local:
            data["commits"][repo], data["releases"][repo] = local
        elif PLATFORM == "github":
            data["commits"][repo] = [c["commit"]["committer"]["date"] for c in github_pages(f"/repos/{repo}/commits?since={since}") if (c.get("author") or {}).get("login") != "github-actions[bot]"]
            data["releases"][repo] = [r["published_at"] for r in github_pages(f"/repos/{repo}/releases") if r.get("published_at") and not r.get("draft")]
        else:
            data["commits"][repo] = [c["committed_date"] for c in paged(f"/projects/{encoded}/repository/commits?since={since}") if c.get("author_name") != BOT]
            data["releases"][repo] = [] if pc.feature_off(projects[repo], "releases") else [r["released_at"] for r in paged(f"/projects/{encoded}/releases") if r.get("released_at")]
        # A project that turned merge requests off has none to count; GitHub pull requests are not drawn.
        data["merge_requests"][repo] = [] if PLATFORM == "github" or pc.feature_off(projects[repo], "merge_requests") else [[m["created_at"], m["merged_at"]] for m in paged(f"/projects/{encoded}/merge_requests?state=merged&updated_after={since}") if m.get("merged_at")]
        print(f"{repo}: {len(data['commits'][repo])} commits, {len(data['releases'][repo])} releases, {len(data['merge_requests'][repo])} merge requests", flush=True)
    return data


# ---------------------------------------------------------------------------
# Shared drawing
# ---------------------------------------------------------------------------

def card(title: str, icon: str, subtitle: str, body: str, items: list[tuple[str, str]], label: str) -> str:
    content = ui.header(icon, title, ui.corner(pc.platform_glyph(PLATFORM)))
    content += f'<text x="{ui.MARGIN}" y="214" font-size="34" fill-opacity=".85">{subtitle}</text>'
    content += body + (ui.tiles(items, y=508, height=88, per_row=3) if items else "")
    return ui.frame(PLATFORM, label, content)


def small(x: float, y: float, text: str, anchor: str = "start", opacity: str = ".72") -> str:
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="20" fill-opacity="{opacity}">{text}</text>'


def months(today: date, count: int = 12) -> list[date]:
    """First day of each of the last `count` months, the current one included."""
    first = today.replace(day=1)
    out = []
    for _ in range(count):
        out.append(first)
        first = (first - timedelta(days=1)).replace(day=1)
    return out[::-1]


def per_month(stamps: list[str], today: date) -> list[tuple[date, int]]:
    buckets = {m: 0 for m in months(today)}
    for stamp in stamps:
        key = parse(stamp).date().replace(day=1)
        if key in buckets:
            buckets[key] += 1
    return list(buckets.items())


def bars(points: list[tuple[date, int]], top: int = 262, bottom: int = 450) -> str:
    left, width = ui.MARGIN, ui.INNER
    step = width / len(points)
    peak = max((value for _, value in points), default=0) or 1
    out = f'<line x1="{left}" y1="{bottom}" x2="{left + width}" y2="{bottom}" stroke="#fff" stroke-opacity=".25" stroke-width="2"/>'
    for index, (day, value) in enumerate(points):
        x = left + index * step + step * .18
        w = step * .64
        h = (bottom - top - 30) * value / peak
        if value:
            out += f'<rect x="{x:.1f}" y="{bottom - h:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="{ACCENT}" fill-opacity="{.45 + .55 * value / peak:.2f}"/>'
            out += small(x + w / 2, bottom - h - 10, str(value), "middle", ".9")
        out += small(x + w / 2, bottom + 34, day.strftime("%b"), "middle")
    return out


def heat_level(count: int, top: int) -> int:
    return 0 if count <= 0 else min(4, 1 + int(3 * (count - 1) / max(top - 1, 1)))


def duration(hours: float) -> str:
    if hours < 1:
        return f"{hours * 60:.0f} min"
    return f"{hours:.0f} h" if hours < 48 else f"{hours / 24:.1f} days"


def rate(total: int) -> str:
    """The monthly average, with a decimal only when it is small."""
    return f"{total / 12:.0f}" if total >= 120 else f"{total / 12:.1f}"


# ---------------------------------------------------------------------------
# Cards
# ---------------------------------------------------------------------------

def activity_card(commits: list[str], today: date, title: str, icon: str) -> str:
    """The days of the last 53 weeks as a grid (a column a week, Monday on top)."""
    counts: dict[date, int] = {}
    for stamp in commits:
        day = parse(stamp).date()
        counts[day] = counts.get(day, 0) + 1
    first = today - timedelta(days=today.weekday()) - timedelta(weeks=WEEKS - 1)
    step = ui.INNER / WEEKS
    cell = step - 4
    top = sorted(counts.values())[int(len(counts) * 0.9)] if counts else 1
    grid, labels, last_month = "", "", None
    for week in range(WEEKS):
        x = ui.MARGIN + week * step
        for weekday in range(7):
            day = first + timedelta(weeks=week, days=weekday)
            if day > today:
                continue
            color, opacity = HEAT[heat_level(counts.get(day, 0), top)]
            grid += f'<rect x="{x:.1f}" y="{276 + weekday * step:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="4" fill="{color}" fill-opacity="{opacity}"/>'
        month = (first + timedelta(weeks=week)).strftime("%b")
        if month != last_month and week < WEEKS - 2:
            labels += small(x, 262, month)
            last_month = month
    legend_x = ui.MARGIN + ui.INNER - 5 * (cell + 4) - 130
    legend = small(legend_x, 474, "Less")
    for level, (color, opacity) in enumerate(HEAT):
        legend += f'<rect x="{legend_x + 56 + level * (cell + 4):.1f}" y="458" width="{cell:.1f}" height="{cell:.1f}" rx="4" fill="{color}" fill-opacity="{opacity}"/>'
    legend += small(legend_x + 56 + 5 * (cell + 4) + 8, 474, "More")
    busiest = max(counts.items(), key=lambda item: item[1]) if counts else (None, 0)
    streak = best = 0
    previous = None
    for day in sorted(counts):
        streak = streak + 1 if previous and day - previous == timedelta(days=1) else 1
        best, previous = max(best, streak), day
    items = [
        (pc.compact(len(commits)), "commits in 12 months"),
        (str(len(counts)), "active days"),
        (f"{busiest[1]} on {busiest[0].strftime('%b %-d')}" if busiest[0] else "–", "busiest day"),
    ]
    label = f"{title}: {len(commits)} commits in the last 12 months, {len(counts)} active days, longest streak {best} days"
    return card(title, icon, "Commits per day", labels + grid + legend, items, label)


def punch_card(commits: list[str], title: str, icon: str) -> str:
    """One disc per day of the week and hour, its area follows the number of commits."""
    counts: dict[tuple[int, int], int] = {}
    for stamp in commits:
        moment = parse(stamp)
        counts[(moment.weekday(), moment.hour)] = counts.get((moment.weekday(), moment.hour), 0) + 1
    peak = max(counts.values(), default=1)
    left, step_x, step_y, top = ui.MARGIN + 80, (ui.INNER - 80) / 24, 32, 262
    body = ""
    for hour in range(0, 24, 3):
        body += small(left + hour * step_x + step_x / 2, top - 14, f"{hour:02d}h", "middle")
    for weekday, name in enumerate(DAYS):
        y = top + weekday * step_y + step_y / 2
        body += small(ui.MARGIN, y + 7, name)
        for hour in range(24):
            count = counts.get((weekday, hour), 0)
            radius = 3 if not count else 4 + 11 * (count / peak) ** .5
            body += f'<circle cx="{left + hour * step_x + step_x / 2:.1f}" cy="{y:.1f}" r="{radius:.1f}" fill="{ACCENT if count else "#FFFFFF"}" fill-opacity="{.9 if count else .2}"/>'
    by_day = [sum(v for (d, _), v in counts.items() if d == day) for day in range(7)]
    by_hour = [sum(v for (_, h), v in counts.items() if h == hour) for hour in range(24)]
    total = sum(by_day) or 1
    items = [
        (DAYS[by_day.index(max(by_day))], "busiest day"),
        (f"{by_hour.index(max(by_hour)):02d}:00 UTC", "busiest hour"),
        (f"{round(100 * (by_day[5] + by_day[6]) / total)}%", "on the weekend"),
    ]
    return card(title, icon, "Commits by day of the week and hour (UTC)", body, items, f"{title}: commits by day of the week and hour, busiest {items[0][0]} around {items[1][0]}")


def releases_card(releases: list[str], today: date, title: str, icon: str) -> str:
    points = per_month(releases, today)
    total = sum(v for _, v in points)
    best = max(points, key=lambda p: p[1])
    items = [(str(total), "releases in 12 months"), (f"{best[1]} in {best[0].strftime('%b')}", "busiest month"), (rate(total), "per month")]
    return card(title, icon, "Releases per month", bars(points), items, f"{title}: {total} releases in the last 12 months")


def merge_requests_card(merged: list[list[str]], today: date, title: str, icon: str) -> str:
    points = per_month([m[1] for m in merged], today)
    hours = [(parse(m[1]) - parse(m[0])).total_seconds() / 3600 for m in merged]
    total = sum(v for _, v in points)
    items = [(f"{total:,}", "merged in 12 months"), (duration(statistics.median(hours)) if hours else "–", "median time to merge"), (rate(total), "per month")]
    return card(title, icon, "Merge requests merged per month", bars(points), items, f"{title}: {total} merge requests merged in the last 12 months")


def downloads_card(points: list[tuple[date, int]], title: str, icon: str) -> str:
    """The downloads of the month, one point a run, as a line over an area."""
    left, right, top, bottom = ui.MARGIN + 70, ui.MARGIN + ui.INNER, 262, 450
    peak = max(value for _, value in points) or 1
    # Four steps of a round size (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8 times a power of ten) that cover the peak.
    scale = 10 ** (len(str(peak // 4 or 1)) - 1)
    step = next(m * scale for m in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if m * scale * 4 >= peak)
    ceiling = int(step * 4)
    first, last = points[0][0], points[-1][0]
    span = max((last - first).days, 1)
    coords = [(left + (day - first).days / span * (right - left), bottom - value / ceiling * (bottom - top)) for day, value in points]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    body = (
        f'<defs><linearGradient id="area" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{ACCENT}" stop-opacity=".55"/>'
        f'<stop offset="1" stop-color="{ACCENT}" stop-opacity="0"/></linearGradient></defs>'
    )
    for tick in range(5):
        y = bottom - tick / 4 * (bottom - top)
        body += f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" stroke="#fff" stroke-opacity=".14" stroke-width="2"/>' + small(left - 14, y + 7, pc.compact(ceiling * tick // 4), "end")
    seen = None
    for index, (day, _) in enumerate(points):
        if (day.year, day.month) != seen:
            seen = (day.year, day.month)
            body += small(coords[index][0], bottom + 34, day.strftime("%b"))
    body += f'<polygon points="{left:.1f},{bottom} {line} {coords[-1][0]:.1f},{bottom}" fill="url(#area)"/>'
    body += f'<polyline points="{line}" fill="none" stroke="{LINE}" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"/>'
    body += f'<circle cx="{coords[-1][0]:.1f}" cy="{coords[-1][1]:.1f}" r="9" fill="#fff"/>'
    now = points[-1][1]
    # Compared with the run closest to 30 days before the last one.
    before = min(points[:-1], key=lambda p: abs((last - p[0]).days - 30))[1] if len(points) > 1 else 0
    items = [(pc.compact(now), "downloads this month"), (pc.compact(peak), "best month so far"), (f"{(now - before) / before * 100:+.0f}%" if before else "–", "vs 30 days before")]
    return card(title, icon, "Package downloads of the month", body, items, f"{title}: {pc.compact(now)} downloads this month")


def top_packages_card(packages: list[tuple[str, int]], title: str, icon: str) -> str:
    """Horizontal bars of the downloads of the month of the best packages."""
    best = sorted(packages, key=lambda p: -p[1])[:8]
    peak = best[0][1] or 1
    label_width, bar_left = 330, ui.MARGIN + 340
    bar_width = ui.INNER - 340 - 110
    body = ""
    for index, (name, value) in enumerate(best):
        y = 240 + index * 32
        body += f'<text x="{ui.MARGIN}" y="{y + 20}" font-size="22" fill-opacity=".9">{name}</text>'
        body += f'<rect x="{bar_left}" y="{y + 4}" width="{bar_width}" height="18" rx="9" fill="#fff" fill-opacity=".10"/>'
        body += f'<rect x="{bar_left}" y="{y + 4}" width="{max(bar_width * value / peak, 18):.1f}" height="18" rx="9" fill="{ACCENT}" fill-opacity=".85"/>'
        body += small(ui.MARGIN + ui.INNER, y + 20, f"{value:,}", "end", ".9")
    total = sum(v for _, v in packages)
    items = [(pc.compact(total), "downloads this month"), (str(len(packages)), "packages"), (f"{round(100 * best[0][1] / total)}%" if total else "–", f"for {best[0][0]}")]
    return card(title, icon, "Downloads of the month by package", body, items, f"{title}: the packages with the most downloads this month, {best[0][0]} first")


def freshness_card(rows: list[dict], today: date, title: str, icon: str) -> str:
    """The most recently active projects: pipeline of the default branch, last release, last activity."""
    recent = sorted(rows, key=lambda r: r["activity"], reverse=True)[:7]

    def ago(day: date | None) -> str:
        if not day:
            return "–"
        days = (today - day).days
        return "today" if days <= 0 else f"{days} day{'s' if days > 1 else ''} ago" if days < 60 else f"{days // 30} months ago"

    body = small(ui.MARGIN + 40, 250, "Project") + small(700, 250, "Version") + small(840, 250, "Last release") + small(ui.MARGIN + ui.INNER, 250, "Last activity", "end")
    for index, row in enumerate(recent):
        y = 280 + index * 29
        color = OK if row["pipeline"] == "success" else BAD if row["pipeline"] == "failed" else IDLE
        body += f'<circle cx="{ui.MARGIN + 11}" cy="{y + 10}" r="9" fill="{color}"/>'
        body += f'<text x="{ui.MARGIN + 40}" y="{y + 18}" font-size="22">{row["name"]}</text>'
        body += small(700, y + 18, row["version"] or "–", opacity=".9") + small(840, y + 18, ago(row["release"]), opacity=".9") + small(ui.MARGIN + ui.INNER, y + 18, ago(row["activity"]), "end", ".9")
    count = len(rows)
    items = [
        (f"{sum(1 for r in rows if (today - r['activity']).days <= 30)} / {count}", "active in 30 days"),
        (f"{sum(1 for r in rows if r['pipeline'] == 'success')} / {count}", "green pipelines"),
        (f"{sum(1 for r in rows if r['release'] and (today - r['release']).days <= 90)} / {count}", "released in 90 days"),
    ]
    return card(title, icon, "Most recently active projects", body, items, f"{title}: the {len(recent)} most recently active projects")


def registries_card(history: dict, title: str, icon: str) -> str | None:
    """npm, Packagist and Docker over time; needs at least two dated lines."""
    days = sorted(history)
    if len(days) < 2:
        return None
    series = (("npm / month", "npm", ACCENT_PALE), ("Packagist", "packagist", ACCENT), ("Docker pulls", "docker", "#60A5FA"))
    left, right, top, bottom = ui.MARGIN + 70, ui.MARGIN + ui.INNER, 262, 450
    peak = max(history[d].get(key, 0) for d in days for _, key, _ in series) or 1
    first, last = date.fromisoformat(days[0]), date.fromisoformat(days[-1])
    span = max((last - first).days, 1)
    body = ""
    for tick in range(5):
        y = bottom - tick / 4 * (bottom - top)
        body += f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" stroke="#fff" stroke-opacity=".14" stroke-width="2"/>' + small(left - 14, y + 7, pc.compact(peak * tick // 4), "end")
    for index, (label, key, color) in enumerate(series):
        line = " ".join(f"{left + (date.fromisoformat(d) - first).days / span * (right - left):.1f},{bottom - history[d].get(key, 0) / peak * (bottom - top):.1f}" for d in days)
        body += f'<polyline points="{line}" fill="none" stroke="{color}" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"/>'
        body += f'<circle cx="{ui.MARGIN + index * 260 + 9}" cy="{bottom + 30}" r="9" fill="{color}"/>' + small(ui.MARGIN + index * 260 + 28, bottom + 37, label, opacity=".9")
    last_entry = history[days[-1]]
    items = [(pc.compact(last_entry.get(key, 0)), label) for label, key, _ in series]
    return card(title, icon, "Downloads by registry", body, items, f"{title}: downloads by registry over time")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def group_of(repo: str) -> str | None:
    """Sub-group of `group/sub-group/name`, None for a project directly in the group."""
    parts = repo.split("/")
    return parts[1] if len(parts) >= 3 else None


def scope_icon(repo: str) -> str:
    """Icon of a repository (read from its clone when LOCAL_ROOT is set, never fetched then), the box glyph without one.

    The icon of a sub-group is the one of its profile project: `group/sub-group/gitlab-profile`."""
    uri = pc.local_icon(repo) if pc.LOCAL_ROOT else pc.repo_icon(PLATFORM, repo)
    return ui.image_icon(uri) if uri else ui.glyph_tile(ui.BOX_ICON)


def own_projects(config: dict) -> list[dict]:
    """The projects of the list that live on the platform (the others have their cards in the other profile)."""
    return [p for p in config["projects"] if p["platform"] == PLATFORM]


def project_rows(config: dict, stats: dict) -> tuple[list[dict], list[tuple[str, int]]]:
    """The figures of the projects of the list, from the file the project cards keep."""
    rows, packages = [], []
    for project in own_projects(config):
        entry = stats.get(project["slug"]) or {}
        details = entry.get("details") or {}
        rows.append({
            "repo": project["repo"],
            "name": project["name"],
            "version": entry.get("version"),
            "release": parse(entry["last_release_at"]).date() if entry.get("last_release_at") else None,
            "activity": parse(entry["last_activity"]).date() if entry.get("last_activity") else date.min,
            "pipeline": (details.get("last_pipeline") or {}).get("status"),
        })
        if (entry.get("package") or {}).get("monthly"):
            packages.append((project["repo"], project["name"], entry["package"]["monthly"]))
    return rows, packages


def scope_cards(title: str, icon: str, data: dict, repos: set[str], today: date, rows: list[dict], packages: list, full: bool = False) -> dict:
    """The charts of a set of repositories; the heavier ones only when the set has several projects."""
    commits = [s for r in repos for s in data["commits"].get(r, [])]
    releases = [s for r in repos for s in data["releases"].get(r, [])]
    cards = {
        "activity": activity_card(commits, today, title, icon),
        "punch-card": punch_card(commits, title, icon),
        "releases": releases_card(releases, today, title, icon),
    }
    if PLATFORM == "github":
        return cards
    merged = [m for r in repos for m in data["merge_requests"].get(r, [])]
    cards["merge-requests"] = merge_requests_card(merged, today, title, icon)
    if len(repos) > 1:
        group_rows = [r for r in rows if r["repo"] in repos]
        group_packages = [(name, value) for repo, name, value in packages if repo in repos]
        cards["freshness"] = freshness_card(group_rows, today, title, icon)
        cards["top-packages"] = top_packages_card(group_packages, title, icon) if group_packages else None
    return cards


def write(directory: Path, cards: dict) -> int:
    directory.mkdir(parents=True, exist_ok=True)
    count = 0
    for name, svg in cards.items():
        if svg is None:
            print(f"{directory.name}/{name}: nothing to draw, skipped")
            continue
        (directory / f"{name}.svg").write_text(svg, encoding="utf-8")
        count += 1
    return count


def main() -> None:
    args = list(sys.argv[1:])
    out_dir = Path(args[0]) if args else Path("assets/charts")
    data_file = Path(args[1]) if len(args) > 1 else out_dir / "charts-data.json"
    out_dir.mkdir(parents=True, exist_ok=True)
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    today = datetime.now(timezone.utc).date()
    if data_file.exists():
        data = json.loads(data_file.read_text(encoding="utf-8"))
    else:
        data = collect(config, today)
        data_file.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    if PLATFORM == "github":
        owner = config["github_owner"]
        projects = own_projects(config)
        written = write(out_dir / "all", scope_cards(owner, scope_icon(f"{owner}/{owner}"), data, {p["repo"] for p in projects}, today, [], []))
        for project in projects:
            written += write(out_dir / "projects" / project["slug"], scope_cards(project["name"], scope_icon(project["repo"]), data, {project["repo"]}, today, [], []))
        print(f"{written} charts written to {out_dir}")
        return
    owner = config["gitlab_group"].capitalize()
    stats_file = json.loads(PROJECT_STATS.read_text(encoding="utf-8"))
    stats = stats_file["projects"]
    rows, packages = project_rows(config, stats)
    all_repos = {p["repo"] for p in own_projects(config)}
    written = 0

    # The whole group: every chart, with the downloads of the registries over time.
    icon = scope_icon(f"{config['gitlab_group']}/gitlab-profile")
    group_history = json.loads(GROUP_STATS.read_text(encoding="utf-8")).get("history", {}) if GROUP_STATS.exists() else {}
    trend = [(date.fromisoformat(d), e["downloads_month"]) for d, e in sorted(stats_file.get("history", {}).items())]
    cards = scope_cards(owner, icon, data, all_repos, today, rows, packages)
    # Docker pulls come from the registry, which only generate_stats.py reads.
    pulls = ((json.loads(GROUP_STATS.read_text(encoding="utf-8")).get("docker_pulls_total", 0), "Docker pulls"),) if GROUP_STATS.exists() else ()
    entries_all = [{**stats[p["slug"]], **p} for p in own_projects(config) if p["slug"] in stats]
    cards |= {"downloads": downloads_card(trend, owner, icon), "registries": registries_card(group_history, owner, icon), "overview": pc.overview_card(entries_all, owner, "gitlab", icon, pulls)}
    written += write(out_dir / "all", cards)

    # Each sub-group: its overview card (the sum of its projects) and its charts.
    for group, group_title in config["groups"].items():
        repos = {r for r in all_repos if group_of(r) == group}
        if not repos:
            continue
        entries = [{**stats[p["slug"]], **p} for p in own_projects(config) if p["repo"] in repos and p["slug"] in stats]
        group_icon = scope_icon(f"{config['gitlab_group']}/{group}/gitlab-profile")
        cards = scope_cards(group_title, group_icon, data, repos, today, rows, packages)
        cards["overview"] = pc.overview_card(entries, group_title, "gitlab", group_icon, pulls if group == "dockers" else ())
        written += write(out_dir / "groups" / group, cards)

    # Each project.
    for project in own_projects(config):
        cards = scope_cards(project["name"], scope_icon(project["repo"]), data, {project["repo"]}, today, rows, packages)
        written += write(out_dir / "projects" / project["slug"], cards)
    print(f"{written} charts written to {out_dir}")


if __name__ == "__main__":
    main()
