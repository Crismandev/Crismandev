#!/usr/bin/env python3
"""Genera paneles SVG modernos (claro/oscuro) con telemetría real de GitHub."""

import argparse
import datetime
import json
import os
import urllib.request
import xml.etree.ElementTree as ET

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, privacy: PUBLIC, isFork: false) {
      totalCount
      nodes {
        name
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

FALLBACK_COLORS = {
    "TypeScript": "#3178C6",
    "JavaScript": "#F7DF1E",
    "HTML": "#E34C26",
    "CSS": "#663399",
    "Java": "#B07219",
    "C#": "#178600",
    "Astro": "#FF5A03",
    "PLpgSQL": "#336791",
    "TSQL": "#E38C00",
    "Otros": "#64748B",
}

MONTHS_ES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def fetch_graphql(login: str, token: str) -> dict:
    payload = json.dumps({"query": QUERY, "variables": {"login": login}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "crismandev-metrics-generator",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def smooth_path(points):
    if not points:
        return ""
    d = [f"M {points[0][0]:.1f} {points[0][1]:.1f}"]
    for i in range(1, len(points)):
        x0, y0 = points[i - 1]
        x1, y1 = points[i]
        cx = (x0 + x1) / 2.0
        d.append(f"C {cx:.1f} {y0:.1f}, {cx:.1f} {y1:.1f}, {x1:.1f} {y1:.1f}")
    return " ".join(d)


def render_svg(data: dict, theme: str = "dark") -> str:
    is_dark = theme == "dark"
    user = data["data"]["user"]
    cal = user["contributionsCollection"]["contributionCalendar"]
    weeks = cal["weeks"]
    all_days = [day for w in weeks for day in w["contributionDays"]]

    total_year = cal["totalContributions"]
    last_30 = sum(d["contributionCount"] for d in all_days[-30:])

    repos = [r for r in user["repositories"]["nodes"] if not r.get("isPrivate", False)]
    public_projects = sum(1 for r in repos if r["name"].lower() != "crismandev")

    # Weekly totals for last 16 weeks
    recent_weeks = weeks[-16:]
    weekly_counts = [sum(d["contributionCount"] for d in w["contributionDays"]) for w in recent_weeks]
    max_w = max(max(weekly_counts), 4)

    # Language breakdown across public showcase repos
    lang_sizes = {}
    lang_colors = {}
    for r in repos:
        for edge in r["languages"]["edges"]:
            name = edge["node"]["name"]
            lang_sizes[name] = lang_sizes.get(name, 0) + edge["size"]
            if edge["node"].get("color"):
                lang_colors[name] = edge["node"]["color"]

    total_bytes = sum(lang_sizes.values()) or 1
    sorted_langs = sorted(lang_sizes.items(), key=lambda kv: -kv[1])
    top5 = sorted_langs[:5]
    others_size = sum(v for _, v in sorted_langs[5:])
    lang_list = [(k, v * 100.0 / total_bytes, lang_colors.get(k, FALLBACK_COLORS.get(k, "#94A3B8"))) for k, v in top5]
    if others_size > 0:
        lang_list.append(("Otros", others_size * 100.0 / total_bytes, FALLBACK_COLORS["Otros"]))

    now = datetime.datetime.now(datetime.timezone.utc)
    updated_label = f"{now.day:02d} {MONTHS_ES[now.month - 1]} {now.year}"

    # Theme palette
    bg0 = "#07080F" if is_dark else "#FFFFFF"
    bg1 = "#0D0B1A" if is_dark else "#F8FAFC"
    card_bg = "#FFFFFF" if is_dark else "#0F172A"
    card_op = "0.035" if is_dark else "0.03"
    border_c = "#334155" if is_dark else "#CBD5E1"
    grid_c = "#94A3B8" if is_dark else "#64748B"
    title_c = "#F8FAFC" if is_dark else "#0F172A"
    muted_c = "#94A3B8" if is_dark else "#475569"
    dim_c = "#64748B" if is_dark else "#94A3B8"
    live_bg = "#14B8A6"
    live_text = "#5EEAD4" if is_dark else "#0F766E"
    dot_stroke = "#07080F" if is_dark else "#FFFFFF"

    # Chart geometry (Left panel: x=44..720, chart plot x=64..696, y=154..252)
    x_start, x_end = 68.0, 692.0
    y_top, y_bottom = 158.0, 248.0
    step_x = (x_end - x_start) / max(len(weekly_counts) - 1, 1)
    pts = []
    for idx, val in enumerate(weekly_counts):
        px = x_start + idx * step_x
        ratio = val / max_w
        py = y_bottom - ratio * (y_bottom - y_top)
        pts.append((px, py, val))

    line_d = smooth_path([(p[0], p[1]) for p in pts])
    area_d = f"{line_d} L {pts[-1][0]:.1f} {y_bottom:.1f} L {pts[0][0]:.1f} {y_bottom:.1f} Z"

    # Subtle dots on non-zero peaks + last point
    dots_svg = []
    for idx, (px, py, val) in enumerate(pts):
        if idx == len(pts) - 1:
            dots_svg.append(
                f'<circle class="pulse-end" cx="{px:.1f}" cy="{py:.1f}" r="7" fill="#2DD4BF" fill-opacity="0.35"/>'
                f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4" fill="#2DD4BF" stroke="{dot_stroke}" stroke-width="2"/>'
            )
        elif val > 0:
            dots_svg.append(
                f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3" fill="#C084FC" stroke="{dot_stroke}" stroke-width="1.5"/>'
            )

    # Language segmented bar (Right panel: x=768..1136, width=368)
    bar_x, bar_y, bar_w, bar_h = 772.0, 126.0, 364.0, 12.0
    segs_svg = []
    cur_x = bar_x
    for idx, (name, pct, color) in enumerate(lang_list):
        w = max((pct / 100.0) * bar_w, 3.0)
        if idx == len(lang_list) - 1:
            w = max(bar_x + bar_w - cur_x, 2.0)
        segs_svg.append(f'<rect x="{cur_x:.1f}" y="{bar_y:.1f}" width="{w:.1f}" height="{bar_h:.1f}" fill="{color}"/>')
        cur_x += w

    # Language legend (2 columns x 3 rows)
    legend_svg = []
    for idx, (name, pct, color) in enumerate(lang_list):
        col = idx % 2
        row = idx // 2
        lx = 772 + col * 188
        ly = 166 + row * 32
        legend_svg.append(
            f'<g transform="translate({lx}, {ly})">'
            f'<circle cx="5" cy="-4" r="4.5" fill="{color}"/>'
            f'<text x="17" y="0" class="f-sans" font-size="13" font-weight="600" fill="{title_c}">{name}</text>'
            f'<text x="172" y="0" text-anchor="end" class="f-mono" font-size="12.5" fill="{muted_c}">{pct:.1f}%</text>'
            f'</g>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 300" width="1200" height="300" role="img" aria-label="Telemetría de Ingeniería y Lenguajes de Crismandev">
  <defs>
    <linearGradient id="dash-bg-{theme}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{bg0}"/>
      <stop offset="100%" stop-color="{bg1}"/>
    </linearGradient>
    <linearGradient id="line-grad-{theme}" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#A855F7"/>
      <stop offset="55%" stop-color="#EC4899"/>
      <stop offset="100%" stop-color="#2DD4BF"/>
    </linearGradient>
    <linearGradient id="area-grad-{theme}" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#A855F7" stop-opacity="0.32"/>
      <stop offset="65%" stop-color="#2DD4BF" stop-opacity="0.08"/>
      <stop offset="100%" stop-color="#2DD4BF" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="outer-border-{theme}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#A855F7" stop-opacity="0.45"/>
      <stop offset="50%" stop-color="{border_c}" stop-opacity="0.45"/>
      <stop offset="100%" stop-color="#2DD4BF" stop-opacity="0.45"/>
    </linearGradient>
    <clipPath id="bar-clip-{theme}">
      <rect x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="6"/>
    </clipPath>
  </defs>

  <style>
    .f-sans {{ font-family: 'Segoe UI', -apple-system, BlinkMacSystemFont, Inter, Arial, sans-serif; }}
    .f-mono {{ font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }}
    @keyframes draw-curve {{
      from {{ stroke-dashoffset: 1100; }}
      to {{ stroke-dashoffset: 0; }}
    }}
    @keyframes pulse-live {{
      0%, 100% {{ opacity: 1; transform: scale(1); }}
      50% {{ opacity: 0.35; transform: scale(1.7); }}
    }}
    .curve-anim {{
      stroke-dasharray: 1100;
      stroke-dashoffset: 1100;
      animation: draw-curve 1.8s ease-out forwards;
    }}
    .pulse-end {{
      animation: pulse-live 2.2s ease-in-out infinite;
      transform-box: fill-box;
      transform-origin: center;
    }}
  </style>

  <!-- Main Card -->
  <rect x="1" y="1" width="1198" height="298" rx="18" fill="url(#dash-bg-{theme})" stroke="url(#outer-border-{theme})" stroke-width="1.4"/>

  <!-- Header Row -->
  <g transform="translate(36, 26)">
    <rect x="0" y="0" width="248" height="24" rx="12" fill="{live_bg}" fill-opacity="0.12" stroke="{live_bg}" stroke-opacity="0.35"/>
    <circle class="pulse-end" cx="15" cy="12" r="4.5" fill="#2DD4BF" fill-opacity="0.4"/>
    <circle cx="15" cy="12" r="3" fill="#2DD4BF"/>
    <text x="27" y="16" class="f-mono" font-size="10.5" font-weight="600" fill="{live_text}" letter-spacing="0.9">ACTIVIDAD DE INGENIERÍA · LIVE</text>
    <text x="1128" y="16" text-anchor="end" class="f-mono" font-size="11" fill="{dim_c}">Actualizado: {updated_label} · GitHub GraphQL</text>
  </g>

  <!-- Left Panel: Contribution Rhythm & KPIs -->
  <rect x="36" y="66" width="688" height="206" rx="14" fill="{card_bg}" fill-opacity="{card_op}" stroke="{border_c}" stroke-opacity="0.35"/>

  <!-- 3 KPI Stats inside Left Panel -->
  <g transform="translate(64, 96)">
    <text x="0" y="0" class="f-mono" font-size="10.5" fill="{muted_c}" letter-spacing="0.6">CONTRIBUCIONES (12M)</text>
    <text x="0" y="26" class="f-sans" font-size="24" font-weight="800" fill="{title_c}">{total_year}</text>

    <text x="210" y="0" class="f-mono" font-size="10.5" fill="{muted_c}" letter-spacing="0.6">ÚLTIMOS 30 DÍAS</text>
    <text x="210" y="26" class="f-sans" font-size="24" font-weight="800" fill="#2DD4BF">+{last_30}</text>

    <text x="415" y="0" class="f-mono" font-size="10.5" fill="{muted_c}" letter-spacing="0.6">PROYECTOS EN VITRINA</text>
    <text x="415" y="26" class="f-sans" font-size="24" font-weight="800" fill="#C084FC">{public_projects}</text>
  </g>

  <!-- Subtle Horizontal Chart Gridlines -->
  <g stroke="{grid_c}" stroke-opacity="0.16" stroke-dasharray="3 4">
    <line x1="64" y1="158" x2="696" y2="158"/>
    <line x1="64" y1="203" x2="696" y2="203"/>
    <line x1="64" y1="248" x2="696" y2="248"/>
  </g>

  <!-- Area + Animated Curve -->
  <path d="{area_d}" fill="url(#area-grad-{theme})"/>
  <path class="curve-anim" d="{line_d}" fill="none" stroke="url(#line-grad-{theme})" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>
  {"".join(dots_svg)}

  <text x="64" y="264" class="f-mono" font-size="10" fill="{dim_c}">Hace 16 semanas</text>
  <text x="696" y="264" text-anchor="end" class="f-mono" font-size="10" fill="{dim_c}">Semana actual</text>

  <!-- Right Panel: Top Languages -->
  <rect x="744" y="66" width="420" height="206" rx="14" fill="{card_bg}" fill-opacity="{card_op}" stroke="{border_c}" stroke-opacity="0.35"/>
  <text x="772" y="96" class="f-mono" font-size="10.5" fill="{muted_c}" letter-spacing="0.6">DISTRIBUCIÓN DE LENGUAJES</text>
  <text x="772" y="114" class="f-sans" font-size="12" fill="{dim_c}">Repositorios públicos de Pixelia Web</text>

  <!-- Segmented Progress Bar -->
  <g clip-path="url(#bar-clip-{theme})">
    {"".join(segs_svg)}
  </g>

  <!-- Language Legend -->
  {"".join(legend_svg)}
</svg>
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--login", default=os.environ.get("GITHUB_REPOSITORY_OWNER", "Crismandev"))
    parser.add_argument("--input", default=None, help="JSON local opcional en lugar de llamar a GraphQL")
    parser.add_argument("--out-dir", default="assets")
    args = parser.parse_args()

    if args.input:
        with open(args.input, "r", encoding="utf-8") as f:
            data = json.load(f)
    else:
        token = os.environ["GITHUB_TOKEN"]
        data = fetch_graphql(args.login, token)

    os.makedirs(args.out_dir, exist_ok=True)
    for theme in ("dark", "light"):
        svg = render_svg(data, theme=theme)
        ET.fromstring(svg)  # Validar XML
        out_path = os.path.join(args.out_dir, f"activity-{theme}.svg")
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(svg)
        print(f"Generated {out_path}")


if __name__ == "__main__":
    main()
