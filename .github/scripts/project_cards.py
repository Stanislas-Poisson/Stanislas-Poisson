#!/usr/bin/env python3
# Kept identical to .gitlab/project_cards.py of https://gitlab.com/zairakai/gitlab-profile: change both together.
"""Builds one statistics card per project, an overview card and the history in a JSON file.

The projects are listed in `.github/projects.json`, with optionally the `name`, `description` and `topics` to show
(they win over the repository). For each one, the script reads the hosting platform (GitHub
or GitLab, public data) and the package registry (Packagist or npm), then writes `<slug>.svg` in OUT_DIR.

Environment:
    PLATFORM         github, gitlab or all (default): the projects to build
    OUT_DIR          directory of the cards and of `stats.json`, which keeps the history (default assets/projects)
    GH_TOKEN         GitHub token. Reading the traffic of a repository needs the Administration permission on it
    GITLAB_API_TOKEN GitLab token that can read the group (open issues are hidden without one)
    PROJECTS         path of the project list (default .github/projects.json)
    LOCAL_ROOT       folder that holds the clones of the repositories: their icon is read there instead of the platform
    GITLAB_MIN_INTERVAL  seconds between two requests to gitlab.com (default 0.8)
"""

from __future__ import annotations

import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from html import escape
from pathlib import Path

import cards_ui as ui

PLATFORM = os.environ.get("PLATFORM", "all")
OUT_DIR = Path(os.environ.get("OUT_DIR", "assets/projects"))
GH_TOKEN = os.environ.get("GH_TOKEN", "")
GITLAB_TOKEN = os.environ.get("GITLAB_API_TOKEN", "")
PROJECTS = Path(os.environ.get("PROJECTS", ".github/projects.json"))
LOCAL_ROOT = Path(os.environ["LOCAL_ROOT"]) if os.environ.get("LOCAL_ROOT") else None

# Transient statuses worth retrying: rate limit and server-side errors.
RETRY_STATUSES = (429, 500, 502, 503, 504)
MAX_ATTEMPTS = 4
MAX_WAIT = 60
# GitLab.com limits an authenticated user to a burst of 100 requests a minute: stay below it.
GITLAB_MIN_INTERVAL = float(os.environ.get("GITLAB_MIN_INTERVAL", "0.8"))
_last_gitlab_call = 0.0



def throttle(url: str) -> None:
    """Spaces the requests sent to gitlab.com."""
    global _last_gitlab_call
    if url.startswith("https://gitlab.com/"):
        wait = GITLAB_MIN_INTERVAL - (time.monotonic() - _last_gitlab_call)
        if wait > 0:
            time.sleep(wait)
        _last_gitlab_call = time.monotonic()


def fetch(url: str, headers: dict | None = None, *, binary: bool = False, quiet: bool = False):
    """Returns the decoded JSON (or the raw bytes) of a URL, None when it cannot be read.

    With `quiet`, a 404 is an expected answer (the file is not there) and is not reported."""
    request = urllib.request.Request(url, headers={"User-Agent": "project-cards", **(headers or {})})
    for attempt in range(1, MAX_ATTEMPTS + 1):
        throttle(url)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = response.read()
            break
        except urllib.error.HTTPError as error:
            if error.code in RETRY_STATUSES and attempt < MAX_ATTEMPTS:
                retry_after = error.headers.get("Retry-After", "")
                time.sleep(min(int(retry_after) if retry_after.isdigit() else 2**attempt, MAX_WAIT))
                continue
            if quiet and error.code == 404:
                return None
            # The response body of an HTTP error says which permission is missing.
            detail = error.read().decode("utf-8", errors="replace")[:300]
            print(f"warning: cannot read {url}: {error} {detail}", file=sys.stderr)
            return None
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt < MAX_ATTEMPTS:
                time.sleep(min(2**attempt, MAX_WAIT))
                continue
            print(f"warning: cannot read {url}: {error}", file=sys.stderr)
            return None
    try:
        return body if binary else json.loads(body)
    except json.JSONDecodeError:
        return None


def github(path: str, quiet: bool = False):
    headers = {"Accept": "application/vnd.github+json"}
    if GH_TOKEN:
        headers["Authorization"] = f"Bearer {GH_TOKEN}"
    return fetch(f"https://api.github.com{path}", headers, quiet=quiet)


def feature_off(info: dict, feature: str) -> bool:
    """True when the project turned a feature off (`releases`, `builds`, `merge_requests`): GitLab answers 403 to it."""
    return info.get(f"{feature}_access_level") == "disabled"


def gitlab(path: str):
    headers = {"PRIVATE-TOKEN": GITLAB_TOKEN} if GITLAB_TOKEN else {}
    return fetch(f"https://gitlab.com/api/v4{path}", headers)


def compact(value: float | None) -> str:
    """49806 -> 49.8K, 1147 -> 1.1K, 3 -> 3."""
    if value is None:
        return "–"
    value = int(value)
    for limit, suffix in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if value >= limit:
            return f"{value / limit:.1f}".rstrip("0").rstrip(".") + suffix
    return str(value)


def month_year(iso: str | None) -> str:
    if not iso:
        return "–"
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%b %Y")


def data_uri(content: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(content).decode()}"


def registry(spec: str | None) -> dict:
    """Version and downloads of a package: `packagist:vendor/name` or `npm:@scope/name`."""
    if not spec:
        return {}
    kind, name = spec.split(":", 1)
    if kind == "packagist":
        package = (fetch(f"https://packagist.org/packages/{name}.json") or {}).get("package", {})
        releases = ((fetch(f"https://repo.packagist.org/p2/{name}.json") or {}).get("packages", {}).get(name)) or [{}]
        downloads = package.get("downloads", {})
        return {
            "version": releases[0].get("version"),
            "monthly": downloads.get("monthly"),
            "total": downloads.get("total"),
            "stars": package.get("favers"),
            "details": {
                "name": name,
                "downloads": {"daily": downloads.get("daily"), "monthly": downloads.get("monthly"), "total": downloads.get("total")},
                "favers": package.get("favers"),
                "dependents": package.get("dependents"),
                "suggesters": package.get("suggesters"),
                "versions": len(package.get("versions", {})),
                "latest_release_at": (releases[0] or {}).get("time"),
                "language": package.get("language"),
            },
        }
    quoted = urllib.parse.quote(name, safe="@")
    latest = fetch(f"https://registry.npmjs.org/{quoted.replace('/', '%2f')}/latest") or {}
    month = fetch(f"https://api.npmjs.org/downloads/point/last-month/{quoted}") or {}
    year = fetch(f"https://api.npmjs.org/downloads/point/last-year/{quoted}") or {}
    meta = fetch(f"https://registry.npmjs.org/{quoted.replace('/', '%2f')}") or {}
    day = fetch(f"https://api.npmjs.org/downloads/point/last-day/{quoted}") or {}
    week = fetch(f"https://api.npmjs.org/downloads/point/last-week/{quoted}") or {}
    return {
        "version": latest.get("version"),
        "monthly": month.get("downloads"),
        "total": year.get("downloads"),
        "total_label": "downloads / year",
        "details": {
            "name": name,
            "downloads": {"daily": day.get("downloads"), "weekly": week.get("downloads"), "monthly": month.get("downloads"), "yearly": year.get("downloads")},
            "versions": len(meta.get("versions", {})),
            "created_at": meta.get("time", {}).get("created"),
            "latest_release_at": meta.get("time", {}).get(latest.get("version", "")),
            "license": latest.get("license"),
            "maintainers": len(meta.get("maintainers", [])),
            "unpacked_size": (latest.get("dist") or {}).get("unpackedSize"),
            "dependencies": len(latest.get("dependencies", {})),
        },
    }


def merge_traffic(history: dict, kind: str, payload: dict | None) -> None:
    """Merges the daily values of a traffic endpoint into the history, one entry per day."""
    if not payload:
        return
    days = history.setdefault(kind, {})
    for entry in payload.get(kind, []):
        days[entry["timestamp"][:10]] = {"count": entry["count"], "uniques": entry["uniques"]}


def read_traffic(repo: str, history: dict) -> tuple[dict, dict | None]:
    """Adds the last 14 days of views and clones to the history, returns it with the raw views of the period."""
    views = github(f"/repos/{repo}/traffic/views")
    merge_traffic(history, "views", views)
    merge_traffic(history, "clones", github(f"/repos/{repo}/traffic/clones"))
    return history, views


def since_at(history: dict) -> str | None:
    """Datetime of the first day of the traffic history."""
    first = min(history.get("views", {}) | history.get("clones", {}), default=None)
    return f"{first}T00:00:00Z" if first else None


def fetch_total(url: str, headers: dict | None = None) -> int | None:
    """Number of items of a paginated list: reads the last page of `per_page=1` (GitHub) or `X-Total` (GitLab)."""
    request = urllib.request.Request(url, headers={"User-Agent": "project-cards", **(headers or {})})
    throttle(url)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.headers.get("X-Total"):
                return int(response.headers["X-Total"])
            last = re.search(r'[?&]page=(\d+)[^>]*>; rel="last"', response.headers.get("Link", ""))
            if last:
                return int(last.group(1))
            body = json.loads(response.read())
            return len(body) if isinstance(body, list) else None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None


def github_headers() -> dict:
    headers = {"Accept": "application/vnd.github+json"}
    if GH_TOKEN:
        headers["Authorization"] = f"Bearer {GH_TOKEN}"
    return headers


def share(languages: dict) -> dict:
    """Bytes of code by language -> {language: {"bytes": n, "percent": p}}."""
    total = sum(languages.values()) or 1
    return {name: {"bytes": size, "percent": round(size * 100 / total, 1)} for name, size in sorted(languages.items(), key=lambda i: -i[1])}


def github_details(repo: str, info: dict, releases: list, history: dict | None) -> dict:
    """Everything useful that GitHub says about a repository, for the JSON file (the cards use a part of it)."""
    api = f"https://api.github.com/repos/{repo}"
    headers = github_headers()
    community = github(f"/repos/{repo}/community/profile") or {}
    details = {
        "id": f"github:{repo}",
        "description": info.get("description"),
        "homepage": info.get("homepage") or None,
        "topics": info.get("topics", []),
        "license": (info.get("license") or {}).get("spdx_id"),
        "visibility": info.get("visibility"),
        "default_branch": info.get("default_branch"),
        "is_fork": info.get("fork"),
        "is_archived": info.get("archived"),
        "created_at": info.get("created_at"),
        "pushed_at": info.get("pushed_at"),
        "updated_at": info.get("updated_at"),
        "size_kb": info.get("size"),
        "language": info.get("language"),
        "languages": share(github(f"/repos/{repo}/languages") or {}),
        "counts": {
            "stars": info.get("stargazers_count"),
            "forks": info.get("forks_count"),
            "watchers": info.get("subscribers_count"),
            "open_issues_and_prs": info.get("open_issues_count"),
            "open_pull_requests": fetch_total(f"{api}/pulls?state=open&per_page=1", headers),
            "pull_requests": fetch_total(f"{api}/pulls?state=all&per_page=1", headers),
            "commits": fetch_total(f"{api}/commits?per_page=1", headers),
            "contributors": fetch_total(f"{api}/contributors?per_page=1&anon=1", headers),
            "branches": fetch_total(f"{api}/branches?per_page=1", headers),
            "tags": fetch_total(f"{api}/tags?per_page=1", headers),
            "releases": len(releases),
        },
        "community_health_percent": community.get("health_percentage"),
        "releases": [
            {
                "tag": r.get("tag_name"),
                "published_at": r.get("published_at"),
                "prerelease": r.get("prerelease"),
                "downloads": sum(a["download_count"] for a in r.get("assets", [])),
                "assets": [{"name": a["name"], "size": a["size"], "downloads": a["download_count"]} for a in r.get("assets", [])],
            }
            for r in releases
        ],
    }
    if history is not None:
        details["traffic"] = {
            "since_at": since_at(history),
            "referrers": github(f"/repos/{repo}/traffic/popular/referrers") or [],
            "paths": github(f"/repos/{repo}/traffic/popular/paths") or [],
        }
    return details


def collect_github(project: dict, previous: dict) -> dict:
    repo = project["repo"]
    info = github(f"/repos/{repo}") or {}
    release = github(f"/repos/{repo}/releases/latest", quiet=True) or {}
    issues = github(f"/search/issues?q=repo:{repo}+is:issue+is:open") or {}
    releases = github(f"/repos/{repo}/releases?per_page=100") or []
    hosted = {
        "version": release.get("tag_name"),
        "stars": info.get("stargazers_count"),
        "forks": info.get("forks_count"),
        "open_issues": issues.get("total_count"),
        "last_activity": info.get("pushed_at"),
        "last_release_at": release.get("published_at"),
        "release_downloads": sum(a["download_count"] for r in releases for a in r.get("assets", [])),
        # People with a GitHub account other than the owner: the several addresses of the owner count for nothing.
        "external_contributors": sum(
            1 for c in (github(f"/repos/{repo}/contributors?per_page=100") or []) if c.get("type") == "User" and c.get("login") != repo.split("/")[0]
        ),
        "url": f"https://github.com/{repo}",
    }
    # The traffic is read for public repositories only, so a private one can never reach a public card.
    # Without a token the history of the previous run is kept as it is.
    history = previous.get("traffic") or {"views": {}, "clones": {}}
    visitors = previous.get("visitors_14d")
    if GH_TOKEN and info.get("private") is False:
        history, views = read_traffic(repo, history)
        visitors = (views or {}).get("uniques", visitors)
    if info.get("private") is not True and (history.get("views") or history.get("clones")):
        hosted |= {
            "traffic": history,
            "visitors_14d": visitors,
            "views_total": sum(d["count"] for d in history.get("views", {}).values()) or None,
            "clones_total": sum(d["count"] for d in history.get("clones", {}).values()) or None,
            "traffic_since_at": since_at(history),
        }
    # Nothing of a private repository goes into the JSON file, which is public.
    if info.get("private") is not True:
        hosted["details"] = github_details(repo, info, releases, history if GH_TOKEN else None)
    return hosted


def gitlab_details(encoded: str, info: dict) -> dict:
    """Everything useful that GitLab says about a project, for the JSON file."""
    api = f"https://gitlab.com/api/v4/projects/{encoded}"
    headers = {"PRIVATE-TOKEN": GITLAB_TOKEN} if GITLAB_TOKEN else {}
    statistics = (gitlab(f"/projects/{encoded}?statistics=true") or {}).get("statistics") or {}
    # A project that turned CI off answers 403 to this request: there is nothing to read.
    pipeline = [{}] if feature_off(info, "builds") else (gitlab(f"/projects/{encoded}/pipelines?ref={info.get('default_branch', 'main')}&per_page=1") or [{}])
    return {
        "id": f"gitlab:{info.get('path_with_namespace')}",
        "description": info.get("description"),
        "topics": info.get("topics", []),
        "visibility": info.get("visibility"),
        "default_branch": info.get("default_branch"),
        "is_fork": bool(info.get("forked_from_project")),
        "is_archived": info.get("archived"),
        "created_at": info.get("created_at"),
        "pushed_at": info.get("last_activity_at"),
        "size_kb": round(statistics["repository_size"] / 1024) if statistics.get("repository_size") is not None else None,
        "languages": {name: {"percent": percent} for name, percent in (gitlab(f"/projects/{encoded}/languages") or {}).items()},
        "counts": {
            "stars": info.get("star_count"),
            "forks": info.get("forks_count"),
            "open_issues": info.get("open_issues_count"),
            "open_merge_requests": None if feature_off(info, "merge_requests") else fetch_total(f"{api}/merge_requests?state=opened&per_page=1", headers),
            "merged_merge_requests": None if feature_off(info, "merge_requests") else fetch_total(f"{api}/merge_requests?state=merged&per_page=1", headers),
            "commits": statistics.get("commit_count"),
            "contributors": fetch_total(f"{api}/repository/contributors?per_page=1", headers),
            "branches": fetch_total(f"{api}/repository/branches?per_page=1", headers),
            "tags": fetch_total(f"{api}/repository/tags?per_page=1", headers),
            "releases": None if feature_off(info, "releases") else fetch_total(f"{api}/releases?per_page=1", headers),
        },
        "last_pipeline": {"status": pipeline[0].get("status"), "at": pipeline[0].get("updated_at")} if pipeline and pipeline[0] else None,
    }


def collect_gitlab(project: dict) -> dict:
    encoded = urllib.parse.quote(project["repo"], safe="")
    info = gitlab(f"/projects/{encoded}") or {}
    releases = [{}] if feature_off(info, "releases") else (gitlab(f"/projects/{encoded}/releases?per_page=1") or [{}])
    tags = gitlab(f"/projects/{encoded}/repository/tags?per_page=1") or [{}]
    return {
        "version": (releases or [{}])[0].get("tag_name") or (tags or [{}])[0].get("name"),
        "stars": info.get("star_count"),
        "forks": info.get("forks_count"),
        "open_issues": info.get("open_issues_count"),
        "last_activity": info.get("last_activity_at"),
        "last_release_at": (releases or [{}])[0].get("released_at"),
        "url": f"https://gitlab.com/{project['repo']}",
        "details": gitlab_details(encoded, info) if info.get("visibility") == "public" else None,
    }


def collect(project: dict, previous: dict) -> dict:
    hosted = collect_github(project, previous) if project["platform"] == "github" else collect_gitlab(project)
    package = registry(project.get("registry"))
    return {**project, **hosted, "package": package, "version": package.get("version") or hosted.get("version")}


# Where the icon of a repository can be (the knowledge base names the first one, the others are the existing places).
# Where a repository keeps its icon: `assets/` for most, `resources/images/` for the Laravel applications.
ICON_PATHS = ("assets/icon.svg", "assets/svg/logo.svg", "store-assets/svg/logo.svg", "resources/images/icon.svg")


def local_dir(root: Path, repo: str) -> Path | None:
    """Clone of `owner/name` or `group/sub-group/name` under root: the folder of a sub-group is named like it, whatever the case."""
    parts = repo.split("/")[1:]
    if len(parts) == 1:
        return root / parts[0] if (root / parts[0]).is_dir() else None
    folder = next((p for p in root.iterdir() if p.is_dir() and p.name.lower() == parts[0].lower()), None)
    return folder / parts[1] if folder and (folder / parts[1]).is_dir() else None


def local_icon(repo: str) -> str | None:
    """The icon read from the clone of the repository, None when there is no clone or no icon in it."""
    directory = local_dir(LOCAL_ROOT, repo) if LOCAL_ROOT else None
    for path in ICON_PATHS:
        file = directory / path if directory else None
        if file and file.is_file() and file.read_bytes().lstrip().startswith((b"<svg", b"<?xml")):
            return data_uri(file.read_bytes(), "image/svg+xml")
    return None


def repo_icon(platform: str, repo: str, branch: str = "main") -> str | None:
    """The icon of a repository as a data URI, None when it has none (the card then shows the logo of the platform)."""
    if icon := local_icon(repo):
        return icon
    # With a clone at hand and no icon in it, there is none to fetch.
    if LOCAL_ROOT and local_dir(LOCAL_ROOT, repo):
        return None
    for path in ICON_PATHS:
        headers = {}
        if platform == "github":
            url = f"https://raw.githubusercontent.com/{repo}/{branch}/{path}"
        elif GITLAB_TOKEN:
            # The API with a token has a higher limit than the public raw route, which answers 429 per address.
            url = f"https://gitlab.com/api/v4/projects/{urllib.parse.quote(repo, safe='')}/repository/files/{urllib.parse.quote(path, safe='')}/raw?ref={branch}"
            headers = {"PRIVATE-TOKEN": GITLAB_TOKEN}
        else:
            url = f"https://gitlab.com/{repo}/-/raw/{branch}/{path}"
        content = fetch(url, headers, binary=True, quiet=True)
        if content and content.lstrip().startswith((b"<svg", b"<?xml")):
            return data_uri(content, "image/svg+xml")
    return None


def platform_glyph(platform: str) -> str:
    return ui.GITHUB_ICON if platform == "github" else ui.GITLAB_ICON


def repo_icon_svg(platform: str, repo: str, branch: str = "main") -> str:
    """The icon of the repository, or the logo of the platform on a tile when it has none yet."""
    uri = repo_icon(platform, repo, branch)
    return ui.image_icon(uri) if uri else ui.glyph_tile(platform_glyph(platform))


def project_card(data: dict) -> str:
    """Logo and name, the description, the topics as pills, the languages, then the version and the dates."""
    platform, details = data["platform"], data.get("details") or {}
    glyph = platform_glyph(platform)
    uri = repo_icon(platform, data["repo"], details.get("default_branch") or "main")
    content = ui.header(ui.image_icon(uri) if uri else ui.glyph_tile(glyph), data["name"], ui.corner(glyph) if uri else "")
    # What the project list says wins over the repository; GitLab descriptions end with "Docs: URL", a link and not a text.
    rows = ui.wrap(re.sub(r"\s*Docs:.*$", "", data.get("description") or details.get("description") or "").strip())
    content += ui.text_block(rows)
    languages = {name.lower() for name in (details.get("languages") or {})}
    topics = data.get("topics") or [topic for topic in details.get("topics", []) if topic.lower() not in languages]
    content += ui.pills(topics, 214 + 44 * (max(len(rows), 1) - 1) + 30)
    content += ui.languages_bar([(name, entry["percent"]) for name, entry in (details.get("languages") or {}).items()])
    candidates = [
        (data.get("version"), "latest version"),
        (month_year(data["last_release_at"]) if data.get("last_release_at") else None, "last release"),
        (month_year(data["last_activity"]) if data.get("last_activity") else None, "last activity"),
    ]
    content += ui.tiles([(value, label) for value, label in candidates if value])
    return ui.frame(platform, f"Statistics of {data['name']}", content)


def totals(collected: list[dict]) -> dict:
    return {
        "projects": len(collected),
        "packages": sum(1 for p in collected if p["package"]),
        "downloads_month": sum(p["package"].get("monthly") or 0 for p in collected),
        "downloads_total": sum(p["package"].get("total") or 0 for p in collected if p["package"].get("total_label") is None),
        "release_downloads": sum(p.get("release_downloads") or 0 for p in collected),
        "stars": sum(p.get("stars") or 0 for p in collected),
        "open_issues": sum(p.get("open_issues") or 0 for p in collected),
    }


def detailed_totals(collected: list[dict]) -> dict:
    """The figures of every project added up, with the languages of the whole page."""
    sums: dict[str, int] = {}
    # Bytes of code on GitHub, percentages on GitLab: a page built from one platform keeps the same unit.
    languages: dict[str, float] = {}
    any_bytes = False
    for project in collected:
        details = project.get("details") or {}
        for key, value in (details.get("counts") or {}).items():
            sums[key] = sums.get(key, 0) + (value or 0)
        for name, entry in (details.get("languages") or {}).items():
            any_bytes = any_bytes or "bytes" in entry
            # Bytes on GitHub; a share of the repository on GitLab, so it counts for the size of the repository.
            languages[name] = languages.get(name, 0) + (entry.get("bytes") or (entry.get("percent") or 0) * (details.get("size_kb") or 1))
    return {
        "projects": len(collected),
        "counts": sums,
        "languages": share(languages) if any_bytes else {name: {"percent": entry["percent"]} for name, entry in share(languages).items()},
        "views": sum(p.get("views_total") or 0 for p in collected),
        "clones": sum(p.get("clones_total") or 0 for p in collected),
        "downloads_month": sum((p["package"] or {}).get("monthly") or 0 for p in collected),
        "release_downloads": sum(p.get("release_downloads") or 0 for p in collected),
    }


def overview_card(collected: list[dict], title: str, platform: str, icon: str, extra: tuple[tuple[int, str], ...] = ()) -> str | None:
    """One card for a set of projects: the languages, then at most three figures, the first of this list that are not zero.

    The same list on every platform: downloads of the month, `extra` (for instance Docker pulls), published packages, stars,
    number of projects. Without at least two figures there is nothing worth a card and None is returned."""
    sums = totals(collected)
    candidates = [(sums["downloads_month"], "downloads / month"), *extra, (sums["packages"], "published packages"), (sums["stars"], "stars"), (sums["projects"], "projects")]
    items = [(compact(number), label) for number, label in candidates if number][:3]
    if len(items) < 2:
        return None
    ranked = [(name, entry["percent"]) for name, entry in detailed_totals(collected)["languages"].items()]
    rest = sum(percent for _, percent in ranked[7:])
    languages = ranked[:7] + ([("Other", rest)] if rest >= 0.05 else [])
    place = "of this profile on GitHub" if platform == "github" else "of the group on GitLab"
    noun = "repositories" if platform == "github" else "projects"
    content = ui.header(icon, title, ui.corner(platform_glyph(platform)))
    content += f'<text x="{ui.MARGIN}" y="224" font-size="34" fill-opacity=".85">{sums["projects"]} {noun} {place}</text>'
    content += ui.languages_bar(languages, y=300, rows=2) + ui.tiles(items, y=464, height=118, value_size=46, label_size=26)
    return ui.frame(platform, f"{title}, {sums['projects']} {noun}: " + ", ".join(f"{label} {value}" for value, label in items), content)


def collect_data_gouv(dataset_id: str) -> dict:
    dataset = fetch(f"https://www.data.gouv.fr/api/1/datasets/{dataset_id}/") or {}
    metrics = dataset.get("metrics", {})
    quality = dataset.get("quality", {}).get("score")
    views_by_format: dict[str, int] = {}
    for resource in dataset.get("resources", []):
        name = resource.get("format")
        if name:
            views_by_format[name] = views_by_format.get(name, 0) + (resource.get("metrics", {}).get("views") or 0)
    return {
        "views_by_format": views_by_format,
        "downloads": metrics.get("resources_downloads"),
        "views": metrics.get("views"),
        "reuses": metrics.get("reuses"),
        "discussions": metrics.get("discussions_open"),
        "quality": None if quality is None else round(quality * 100),
        "last_update": dataset.get("last_update"),
    }


def collect_statistics(repo: str) -> dict | None:
    """Reads `statistics.json`, attached to the latest release of the builder by `make export`."""
    release = github(f"/repos/{repo}/releases/latest") or {}
    for asset in release.get("assets", []):
        if asset["name"] == "statistics.json":
            return fetch(asset["browser_download_url"])
    return None


def collect_dataset_github(repo: str, previous: dict) -> tuple[dict, dict]:
    history, views = read_traffic(repo, previous.get("traffic") or {"views": {}, "clones": {}})
    info = github(f"/repos/{repo}") or {}
    releases = github(f"/repos/{repo}/releases?per_page=100") or []
    issues = github(f"/search/issues?q=repo:{repo}+is:issue+is:open") or {}
    commits = github(f"/repos/{repo}/commits?per_page=1") or [{}]
    stats = {
        "release_downloads": sum(a["download_count"] for r in releases for a in r.get("assets", [])),
        "stars": info.get("stargazers_count"),
        "forks": info.get("forks_count"),
        "visitors_14d": (views or {}).get("uniques", previous.get("github", {}).get("visitors_14d")),
        "views_total": sum(d["count"] for d in history.get("views", {}).values()) or None,
        "clones_total": sum(d["count"] for d in history.get("clones", {}).values()) or None,
        "traffic_since_at": since_at(history),
        "open_issues": issues.get("total_count"),
        "last_commit": commits[0].get("commit", {}).get("committer", {}).get("date"),
        "details": github_details(repo, info, releases, history) if info.get("private") is False else None,
    }
    return stats, history


def collect_dataset(config: dict, previous: dict) -> dict:
    """The figures of the dataset (data.gouv.fr, GitHub, content and the daily traffic), kept in stats-<platform>.json for good: no card."""
    hub, traffic = collect_dataset_github(config["repo"], previous)
    return {
        "data_gouv": collect_data_gouv(config["data_gouv"]),
        "github": hub,
        "dataset": collect_statistics(config["repo"]),
        "traffic": traffic,
    }


def main() -> None:
    config = json.loads(PROJECTS.read_text())
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stats_file = OUT_DIR / f"stats-{PLATFORM}.json"
    previous = json.loads(stats_file.read_text()) if stats_file.exists() else {}

    wanted = [p for p in config["projects"] if PLATFORM in ("all", p["platform"])]
    collected = [collect(project, previous.get("projects", {}).get(project["slug"], {})) for project in wanted]
    for data in collected:
        (OUT_DIR / f"{data['slug']}.svg").write_text(project_card(data), encoding="utf-8")

    overview = "github" if PLATFORM != "gitlab" else "gitlab"
    # The subject of the card is the owner of the profile, with the icon of its profile repository.
    owner, profile_repo = (config["github_owner"], f"{config['github_owner']}/{config['github_owner']}") if overview == "github" else (config["gitlab_group"].capitalize(), f"{config['gitlab_group']}/gitlab-profile")
    summary = overview_card(collected, owner, overview, repo_icon_svg(overview, profile_repo))
    if summary:
        (OUT_DIR / f"overview-{PLATFORM}.svg").write_text(summary, encoding="utf-8")

    # The dataset is on GitHub: its figures are collected by the GitHub run, the other one keeps what the file holds.
    dataset = collect_dataset(config["dataset"], previous.get("dataset_data", {})) if PLATFORM in ("all", "github") else previous.get("dataset_data", {})
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    history = previous.get("history", {})
    history[today] = totals(collected)
    stats_file.write_text(
        json.dumps(
            {
                "updated_at": today,
                "totals": totals(collected),
                "totals_detailed": detailed_totals(collected),
                "projects": {p["slug"]: {k: p.get(k) for k in ("version", "stars", "forks", "open_issues", "last_activity", "package", "visitors_14d", "views_total", "clones_total", "traffic_since_at", "release_downloads", "last_release_at", "external_contributors", "traffic", "details")} for p in collected},
                "dataset_data": dataset,
                "history": history,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"{len(collected)} cards written to {OUT_DIR}")


if __name__ == "__main__":
    main()
