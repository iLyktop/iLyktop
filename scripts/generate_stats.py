#!/usr/bin/env python3
"""Generate Liquid Glass dark & light GitHub Stats + Top Languages SVG cards."""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import sys
import urllib.request
from pathlib import Path

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    createdAt
    followers { totalCount }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      totalCount
      nodes {
        name
        stargazerCount
        forkCount
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
  }
}
"""

FALLBACK_COLORS = [
    "#38BDF8",
    "#A855F7",
    "#2DD4BF",
    "#F59E0B",
    "#F43F5E",
    "#6366F1",
]


def fetch_github_stats(username: str, token: str) -> dict:
    payload = json.dumps(
        {"query": GRAPHQL_QUERY, "variables": {"login": username}}
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "iLyktop-profile-stats",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GitHub GraphQL errors: {data['errors']}")
    return data


def parse_stats(raw: dict) -> dict:
    user = raw["data"]["user"]
    contrib = user["contributionsCollection"]
    repos = user["repositories"]
    nodes = repos["nodes"]

    total_stars = sum(r.get("stargazerCount", 0) for r in nodes)
    total_forks = sum(r.get("forkCount", 0) for r in nodes)
    # Exclude the profile repo itself from original project count if present
    project_repos = sum(1 for r in nodes if r.get("name", "").lower() != user["login"].lower())

    lang_sizes: dict[str, int] = {}
    lang_colors: dict[str, str] = {}
    for repo in nodes:
        if repo.get("name", "").lower() == user["login"].lower():
            continue
        for edge in repo.get("languages", {}).get("edges", []):
            name = edge["node"]["name"]
            color = edge["node"].get("color") or "#64748B"
            lang_sizes[name] = lang_sizes.get(name, 0) + int(edge.get("size", 0))
            lang_colors[name] = color

    total_bytes = sum(lang_sizes.values()) or 1
    sorted_langs = sorted(lang_sizes.items(), key=lambda item: item[1], reverse=True)
    top_langs = []
    for idx, (name, size) in enumerate(sorted_langs[:6]):
        top_langs.append(
            {
                "name": name,
                "pct": round(size * 100.0 / total_bytes, 1),
                "color": lang_colors.get(name) or FALLBACK_COLORS[idx % len(FALLBACK_COLORS)],
            }
        )
    if len(sorted_langs) > 6:
        used_pct = sum(item["pct"] for item in top_langs[:5])
        other_pct = max(0.1, round(100.0 - used_pct, 1))
        top_langs = top_langs[:5] + [
            {"name": "Others", "pct": other_pct, "color": "#94A3B8"}
        ]

    created_year = (user.get("createdAt") or "2025")[:4]
    return {
        "login": user["login"],
        "created_year": created_year,
        "followers": user["followers"]["totalCount"],
        "stars": total_stars,
        "forks": total_forks,
        "repos": project_repos,
        "commits": contrib["totalCommitContributions"],
        "prs": contrib["totalPullRequestContributions"],
        "contributions": contrib["contributionCalendar"]["totalContributions"],
        "languages": top_langs,
        "updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d"),
    }


def render_svg(stats: dict, theme: str) -> str:
    is_dark = theme == "dark"
    if is_dark:
        bg_stops = ("#060B18", "#0B1224", "#080E1F")
        card_fill_top = "#FFFFFF"
        card_fill_top_op = "0.08"
        card_fill_bot = "#C4B5FD"
        card_fill_bot_op = "0.04"
        tile_fill = "#0F172A"
        tile_fill_op = "0.52"
        tile_stroke = "#FFFFFF"
        tile_stroke_op = "0.10"
        border_stops = ("#7DD3FC", "#FFFFFF", "#A78BFA", "#2DD4BF")
        border_ops = ("0.55", "0.22", "0.42", "0.50")
        text_primary = "#F8FAFC"
        text_secondary = "#CBD5E1"
        text_muted = "#94A3B8"
        bar_track = "#1E293B"
        orb_op = ("0.34", "0.30", "0.26")
    else:
        bg_stops = ("#F0F7FF", "#F5F3FF", "#ECFDF5")
        card_fill_top = "#FFFFFF"
        card_fill_top_op = "0.86"
        card_fill_bot = "#F8FAFC"
        card_fill_bot_op = "0.68"
        tile_fill = "#FFFFFF"
        tile_fill_op = "0.78"
        tile_stroke = "#CBD5E1"
        tile_stroke_op = "0.85"
        border_stops = ("#FFFFFF", "#38BDF8", "#8B5CF6", "#14B8A6")
        border_ops = ("0.95", "0.40", "0.35", "0.40")
        text_primary = "#0F172A"
        text_secondary = "#334155"
        text_muted = "#64748B"
        bar_track = "#E2E8F0"
        orb_op = ("0.26", "0.22", "0.20")

    # Build stacked language bar segments (total width = 376, x=484..860)
    bar_x = 484.0
    bar_w = 376.0
    bar_y = 74
    bar_h = 12
    lang_list = stats["languages"] or [{"name": "Code", "pct": 100.0, "color": "#38BDF8"}]
    pct_sum = sum(item["pct"] for item in lang_list) or 100.0

    segments_svg = []
    cur_x = bar_x
    for idx, lang in enumerate(lang_list):
        seg_w = (lang["pct"] / pct_sum) * bar_w
        if idx == len(lang_list) - 1:
            seg_w = max(0.0, bar_x + bar_w - cur_x)
        segments_svg.append(
            f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{seg_w:.2f}" height="{bar_h}" fill="{html.escape(lang["color"])}"/>'
        )
        cur_x += seg_w

    # Build 2-column x 3-row language legend
    legend_svg = []
    for idx, lang in enumerate(lang_list[:6]):
        col = idx % 2
        row = idx // 2
        lx = 486 + col * 200
        ly = 116 + row * 28
        name_esc = html.escape(lang["name"])
        pct_str = f'{lang["pct"]:.1f}%'
        color_esc = html.escape(lang["color"])
        legend_svg.append(
            f"""
    <g transform="translate({lx}, {ly})">
      <circle cx="5" cy="-4" r="5" fill="{color_esc}"/>
      <text x="17" y="0" class="lang-name">{name_esc}</text>
      <text x="172" y="0" text-anchor="end" class="lang-pct">{pct_str}</text>
    </g>"""
        )

    sfx = "D" if is_dark else "L"
    shadow_attr = '' if is_dark else ' filter="url(#softShadowL)"'

    return f"""<svg width="900" height="232" viewBox="0 0 900 232" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{html.escape(stats['login'])} GitHub Stats &amp; Top Languages">
  <defs>
    <linearGradient id="sBg{sfx}" x1="0" y1="0" x2="900" y2="232" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{bg_stops[0]}"/>
      <stop offset="50%" stop-color="{bg_stops[1]}"/>
      <stop offset="100%" stop-color="{bg_stops[2]}"/>
    </linearGradient>
    <radialGradient id="sOrb1{sfx}" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#38BDF8" stop-opacity="{orb_op[0]}"/>
      <stop offset="100%" stop-color="#38BDF8" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="sOrb2{sfx}" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#A855F7" stop-opacity="{orb_op[1]}"/>
      <stop offset="100%" stop-color="#A855F7" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="sOrb3{sfx}" cx="50%" cy="50%" r="50%">
      <stop offset="0%" stop-color="#2DD4BF" stop-opacity="{orb_op[2]}"/>
      <stop offset="100%" stop-color="#2DD4BF" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="sCard{sfx}" x1="0" y1="0" x2="0" y2="232" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{card_fill_top}" stop-opacity="{card_fill_top_op}"/>
      <stop offset="100%" stop-color="{card_fill_bot}" stop-opacity="{card_fill_bot_op}"/>
    </linearGradient>
    <linearGradient id="sBorder{sfx}" x1="0" y1="0" x2="900" y2="232" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{border_stops[0]}" stop-opacity="{border_ops[0]}"/>
      <stop offset="32%" stop-color="{border_stops[1]}" stop-opacity="{border_ops[1]}"/>
      <stop offset="68%" stop-color="{border_stops[2]}" stop-opacity="{border_ops[2]}"/>
      <stop offset="100%" stop-color="{border_stops[3]}" stop-opacity="{border_ops[3]}"/>
    </linearGradient>
    <filter id="softShadowL" x="-4%" y="-6%" width="108%" height="118%">
      <feDropShadow dx="0" dy="6" stdDeviation="10" flood-color="#0F172A" flood-opacity="0.06"/>
    </filter>
    <clipPath id="sOuterClip{sfx}">
      <rect width="900" height="232" rx="20"/>
    </clipPath>
    <clipPath id="barClip{sfx}">
      <rect x="484" y="74" width="376" height="12" rx="6"/>
    </clipPath>
  </defs>

  <style>
    .panel-title {{
      font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
      font-size: 15px;
      font-weight: 700;
      fill: {text_primary};
      letter-spacing: 0.2px;
    }}
    .metric-val {{
      font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Display', 'Segoe UI', sans-serif;
      font-size: 21px;
      font-weight: 800;
      fill: {text_primary};
    }}
    .metric-lbl {{
      font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif;
      font-size: 11.5px;
      font-weight: 500;
      fill: {text_muted};
    }}
    .lang-name {{
      font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Text', 'Segoe UI', sans-serif;
      font-size: 13px;
      font-weight: 600;
      fill: {text_secondary};
    }}
    .lang-pct {{
      font-family: 'SF Mono', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px;
      font-weight: 500;
      fill: {text_muted};
    }}
    .foot-note {{
      font-family: 'SF Mono', 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 11px;
      fill: {text_muted};
    }}
  </style>

  <g clip-path="url(#sOuterClip{sfx})">
    <rect width="900" height="232" fill="url(#sBg{sfx})"/>
    <circle cx="140" cy="40" r="170" fill="url(#sOrb1{sfx})"/>
    <circle cx="760" cy="60" r="185" fill="url(#sOrb2{sfx})"/>
    <circle cx="450" cy="215" r="160" fill="url(#sOrb3{sfx})"/>

    <!-- Left Panel: GitHub Overview -->
    <g{shadow_attr}>
      <rect x="18" y="18" width="422" height="196" rx="16" fill="url(#sCard{sfx})" stroke="url(#sBorder{sfx})" stroke-width="1.15"/>
    </g>
    <text x="40" y="48" class="panel-title">📊 GitHub 数据概览</text>

    <!-- 2x2 Bento Metric Tiles -->
    <g transform="translate(38, 64)">
      <rect x="0" y="0" width="184" height="54" rx="12" fill="{tile_fill}" fill-opacity="{tile_fill_op}" stroke="{tile_stroke}" stroke-opacity="{tile_stroke_op}" stroke-width="1"/>
      <circle cx="18" cy="27" r="5" fill="#F59E0B"/>
      <text x="34" y="25" class="metric-val">{stats["stars"]}</text>
      <text x="34" y="42" class="metric-lbl">Stars 获得</text>

      <rect x="196" y="0" width="184" height="54" rx="12" fill="{tile_fill}" fill-opacity="{tile_fill_op}" stroke="{tile_stroke}" stroke-opacity="{tile_stroke_op}" stroke-width="1"/>
      <circle cx="214" cy="27" r="5" fill="#38BDF8"/>
      <text x="230" y="25" class="metric-val">{stats["commits"]}</text>
      <text x="230" y="42" class="metric-lbl">近一年提交 (Commits)</text>

      <rect x="0" y="64" width="184" height="54" rx="12" fill="{tile_fill}" fill-opacity="{tile_fill_op}" stroke="{tile_stroke}" stroke-opacity="{tile_stroke_op}" stroke-width="1"/>
      <circle cx="18" cy="91" r="5" fill="#A855F7"/>
      <text x="34" y="89" class="metric-val">{stats["repos"]}</text>
      <text x="34" y="106" class="metric-lbl">原创公开项目</text>

      <rect x="196" y="64" width="184" height="54" rx="12" fill="{tile_fill}" fill-opacity="{tile_fill_op}" stroke="{tile_stroke}" stroke-opacity="{tile_stroke_op}" stroke-width="1"/>
      <circle cx="214" cy="91" r="5" fill="#2DD4BF"/>
      <text x="230" y="89" class="metric-val">{stats["contributions"]}</text>
      <text x="230" y="106" class="metric-lbl">年度活跃贡献</text>
    </g>

    <text x="40" y="200" class="foot-note">Since {html.escape(stats["created_year"])} · PRs: {stats["prs"]} · Followers: {stats["followers"]}</text>

    <!-- Right Panel: Top Languages -->
    <g{shadow_attr}>
      <rect x="460" y="18" width="422" height="196" rx="16" fill="url(#sCard{sfx})" stroke="url(#sBorder{sfx})" stroke-width="1.15"/>
    </g>
    <text x="484" y="48" class="panel-title">💻 常用编程语言分布</text>

    <!-- Stacked Liquid Progress Bar -->
    <rect x="484" y="74" width="376" height="12" rx="6" fill="{bar_track}"/>
    <g clip-path="url(#barClip{sfx})">
      {"".join(segments_svg)}
    </g>

    <!-- 2x3 Language Legend -->
    {"".join(legend_svg)}

    <text x="484" y="200" class="foot-note">Auto-updated via GitHub Actions · {html.escape(stats["updated"])} UTC</text>
  </g>
</svg>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Liquid Glass GitHub stats SVGs.")
    parser.add_argument("--username", default=os.environ.get("GITHUB_USERNAME", "iLyktop"))
    parser.add_argument("--input", help="Optional path to pre-fetched GraphQL JSON payload")
    parser.add_argument("--out-dir", default="assets", help="Output directory for SVGs")
    args = parser.parse_args()

    if args.input:
        raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        if not token:
            print("Error: GITHUB_TOKEN or --input is required.", file=sys.stderr)
            return 1
        raw = fetch_github_stats(args.username, token)

    stats = parse_stats(raw)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "stats-dark.svg").write_text(render_svg(stats, "dark"), encoding="utf-8")
    (out_dir / "stats-light.svg").write_text(render_svg(stats, "light"), encoding="utf-8")
    print(f"Generated stats-dark.svg and stats-light.svg for {stats['login']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
