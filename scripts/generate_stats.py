#!/usr/bin/env python3
"""Generate minimalist light & dark GitHub stats SVGs for @sces5504.

Runs with zero third-party dependencies (Python 3 stdlib only).
Uses GITHUB_TOKEN automatically inside GitHub Actions to fetch live profile
metrics and exact per-repository language byte counts.
"""

from __future__ import annotations

import datetime as dt
import html
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

USERNAME = os.environ.get("GITHUB_USERNAME", "sces5504")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
OUTPUT_DIR = pathlib.Path(__file__).resolve().parent.parent / "assets"

LANG_COLORS = {
    "TypeScript": "#38bdf8",
    "JavaScript": "#fbbf24",
    "Python": "#34d399",
    "HTML": "#fb7185",
    "CSS": "#a78bfa",
    "C++": "#f472b6",
    "C": "#94a3b8",
    "Swift": "#fb923c",
    "Shell": "#4ade80",
    "Other": "#64748b",
}

THEMES = {
    "dark": {
        "bg_start": "#0d1117",
        "bg_end": "#111827",
        "border": "#21262d",
        "divider": "#21262d",
        "tile_bg": "#161b22",
        "tile_border": "#262c36",
        "text_primary": "#f0f6fc",
        "text_secondary": "#8b949e",
        "text_muted": "#6e7681",
        "accent": "#38bdf8",
        "track": "#21262d",
    },
    "light": {
        "bg_start": "#ffffff",
        "bg_end": "#f8fafc",
        "border": "#d0d7de",
        "divider": "#e2e8f0",
        "tile_bg": "#f8fafc",
        "tile_border": "#e2e8f0",
        "text_primary": "#1f2328",
        "text_secondary": "#57606a",
        "text_muted": "#8c959f",
        "accent": "#0284c7",
        "track": "#e2e8f0",
    },
}


def github_get(url: str) -> dict | list:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USERNAME}-profile-stats",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def collect_live_stats() -> dict:
    user = github_get(f"https://api.github.com/users/{USERNAME}")
    repos: list[dict] = []
    page = 1
    while True:
        batch = github_get(
            f"https://api.github.com/users/{USERNAME}/repos?per_page=100&page={page}"
        )
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    original_repos = [
        r for r in repos if not r.get("fork") and r.get("name", "").lower() != USERNAME.lower()
    ]
    live_sites = sum(1 for r in original_repos if r.get("has_pages") or r.get("homepage"))
    total_stars = sum(int(r.get("stargazers_count", 0)) for r in original_repos)

    created_str = user.get("created_at", "2020-06-10T00:00:00Z")
    created_year = int(created_str[:4])
    now = dt.datetime.now(dt.timezone.utc)
    years_active = max(1, now.year - created_year)

    lang_bytes: dict[str, int] = {}
    for repo in original_repos:
        lang_url = repo.get("languages_url")
        if not lang_url:
            continue
        try:
            langs = github_get(lang_url)
            for lang, count in langs.items():
                lang_bytes[lang] = lang_bytes.get(lang, 0) + int(count)
        except urllib.error.URLError:
            primary = repo.get("language")
            if primary:
                lang_bytes[primary] = lang_bytes.get(primary, 0) + max(1, int(repo.get("size", 1)))

    return build_summary(
        original_count=len(original_repos),
        live_sites=live_sites,
        total_stars=total_stars,
        years_active=years_active,
        lang_bytes=lang_bytes,
        updated_at=now.strftime("%Y-%m-%d"),
    )


def collect_from_local_json(repos_json_path: str) -> dict:
    raw = pathlib.Path(repos_json_path).read_text(encoding="utf-8")
    repos = json.loads(raw[raw.index("[") :])
    original_repos = [
        r for r in repos if not r.get("fork") and r.get("name", "").lower() != USERNAME.lower()
    ]
    live_sites = sum(1 for r in original_repos if r.get("has_pages") or r.get("homepage"))
    total_stars = sum(int(r.get("stargazers_count", 0)) for r in original_repos)

    lang_bytes: dict[str, int] = {}
    for repo in original_repos:
        primary = repo.get("language")
        if primary:
            lang_bytes[primary] = lang_bytes.get(primary, 0) + max(1, int(repo.get("size", 1)))

    now = dt.datetime.now(dt.timezone.utc)
    return build_summary(
        original_count=len(original_repos),
        live_sites=live_sites,
        total_stars=total_stars,
        years_active=max(1, now.year - 2020),
        lang_bytes=lang_bytes,
        updated_at=now.strftime("%Y-%m-%d"),
    )


def build_summary(
    original_count: int,
    live_sites: int,
    total_stars: int,
    years_active: int,
    lang_bytes: dict[str, int],
    updated_at: str,
) -> dict:
    total_bytes = sum(lang_bytes.values()) or 1
    sorted_langs = sorted(lang_bytes.items(), key=lambda kv: kv[1], reverse=True)
    top_langs = sorted_langs[:5]
    other_bytes = sum(v for _, v in sorted_langs[5:])
    if other_bytes > 0:
        top_langs.append(("Other", other_bytes))

    languages = [
        {
            "name": name,
            "pct": round(val * 100.0 / total_bytes, 1),
            "color": LANG_COLORS.get(name, LANG_COLORS["Other"]),
        }
        for name, val in top_langs
    ]
    # Normalize percentages cleanly to sum to 100.0
    if languages:
        diff = round(100.0 - sum(l["pct"] for l in languages), 1)
        languages[0]["pct"] = round(languages[0]["pct"] + diff, 1)

    return {
        "original_repos": original_count,
        "live_sites": live_sites,
        "total_stars": total_stars,
        "language_count": len(lang_bytes),
        "years_active": f"{years_active}+ yrs",
        "languages": languages,
        "updated_at": updated_at,
    }


def render_svg(summary: dict, mode: str) -> str:
    t = THEMES[mode]
    langs = summary["languages"]

    # Build stacked horizontal bar segments (x=394, width=432, height=8)
    bar_x = 394.0
    bar_y = 66
    bar_w = 432.0
    bar_h = 8
    gap = 2.0
    usable_w = bar_w - gap * max(0, len(langs) - 1)

    bar_rects: list[str] = []
    cursor_x = bar_x
    for idx, lang in enumerate(langs):
        seg_w = max(4.0, usable_w * (lang["pct"] / 100.0))
        if idx == len(langs) - 1:
            seg_w = max(4.0, (bar_x + bar_w) - cursor_x)
        bar_rects.append(
            f'    <rect x="{cursor_x:.1f}" y="{bar_y}" width="{seg_w:.1f}" '
            f'height="{bar_h}" rx="3" fill="{lang["color"]}"/>'
        )
        cursor_x += seg_w + gap

    # Build 2-column language legend
    legend_items: list[str] = []
    for idx, lang in enumerate(langs[:6]):
        col = idx % 2
        row = idx // 2
        lx = 394 + col * 226
        ly = 104 + row * 26
        safe_name = html.escape(lang["name"])
        legend_items.append(
            f'  <circle cx="{lx + 4}" cy="{ly - 4}" r="4" fill="{lang["color"]}"/>\n'
            f'  <text x="{lx + 16}" y="{ly}" fill="{t["text_primary"]}" font-size="12.5" font-weight="500" class="font-sans">{safe_name}</text>\n'
            f'  <text x="{lx + 206}" y="{ly}" text-anchor="end" fill="{t["text_secondary"]}" font-size="12" class="font-mono">{lang["pct"]:.1f}%</text>'
        )

    third_tile = (
        ("TOTAL STARS", str(summary["total_stars"]))
        if summary["total_stars"] > 0
        else ("LANGUAGES", str(summary["language_count"]))
    )
    metrics = [
        ("ORIGINAL REPOS", str(summary["original_repos"]), 34, 58),
        ("LIVE WEB APPS", str(summary["live_sites"]), 194, 58),
        (third_tile[0], third_tile[1], 34, 120),
        ("ON GITHUB", str(summary["years_active"]), 194, 120),
    ]
    metric_tiles: list[str] = []
    for label, value, mx, my in metrics:
        metric_tiles.append(
            f'  <rect x="{mx}" y="{my}" width="146" height="50" rx="10" fill="{t["tile_bg"]}" stroke="{t["tile_border"]}" stroke-width="1"/>\n'
            f'  <text x="{mx + 14}" y="{my + 20}" fill="{t["text_muted"]}" font-size="9.5" letter-spacing="0.9" class="font-mono">{label}</text>\n'
            f'  <text x="{mx + 14}" y="{my + 41}" fill="{t["text_primary"]}" font-size="18" font-weight="600" class="font-sans">{html.escape(value)}</text>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 860 192" width="860" height="192" role="img" aria-label="GitHub snapshot and top languages for @{USERNAME}">
  <defs>
    <linearGradient id="st-bg-{mode}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{t['bg_start']}"/>
      <stop offset="100%" stop-color="{t['bg_end']}"/>
    </linearGradient>
    <clipPath id="bar-clip-{mode}">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="4"/>
    </clipPath>
  </defs>

  <style>
    .font-sans {{
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Helvetica, Arial, sans-serif;
    }}
    .font-mono {{
      font-family: ui-monospace, "SFMono-Regular", "SF Mono", Menlo, Consolas, monospace;
    }}
  </style>

  <!-- Outer card -->
  <rect x="0.5" y="0.5" width="859" height="191" rx="14" fill="url(#st-bg-{mode})" stroke="{t['border']}" stroke-width="1"/>

  <!-- Left panel: Snapshot -->
  <text x="34" y="38" fill="{t['text_secondary']}" font-size="11" letter-spacing="1.3" class="font-mono">GITHUB SNAPSHOT</text>
{chr(10).join(metric_tiles)}

  <!-- Vertical divider -->
  <line x1="366" y1="24" x2="366" y2="168" stroke="{t['divider']}" stroke-width="1"/>

  <!-- Right panel: Top Languages -->
  <text x="394" y="38" fill="{t['text_secondary']}" font-size="11" letter-spacing="1.3" class="font-mono">LANGUAGE DISTRIBUTION</text>
  <text x="826" y="38" text-anchor="end" fill="{t['text_muted']}" font-size="10" letter-spacing="0.8" class="font-mono">UPDATED {html.escape(summary['updated_at'])}</text>

  <!-- Stacked progress bar -->
  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="4" fill="{t['track']}"/>
  <g clip-path="url(#bar-clip-{mode})">
{chr(10).join(bar_rects)}
  </g>

  <!-- Legend -->
{chr(10).join(legend_items)}
</svg>
"""


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if len(sys.argv) > 1 and sys.argv[1] == "--from-json":
        summary = collect_from_local_json(sys.argv[2])
    else:
        summary = collect_live_stats()

    for mode in ("dark", "light"):
        out_path = OUTPUT_DIR / f"stats-{mode}.svg"
        out_path.write_text(render_svg(summary, mode), encoding="utf-8")
        print(f"Wrote {out_path}")


if __name__ == "__main__":
    main()
