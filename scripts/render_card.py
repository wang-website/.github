#!/usr/bin/env python3
"""Render the wang-website contribution stat card (light + dark SVG) from stats.json."""
import json
import os
import sys
from datetime import date, timedelta
from urllib.parse import urlparse

W = 860
H = 520
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI','Noto Sans SC','PingFang SC','Microsoft YaHei',sans-serif"

PALETTES = {
    "light": {
        "bg": "#ffffff",
        "box": "#f6f8fa",
        "border": "#d0d7de",
        "text": "#1f2328",
        "muted": "#656d76",
        "accent": "#2da44e",
        "track": "#eaeef2",
        "levels": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"],
    },
    "dark": {
        "bg": "#0d1117",
        "box": "#161b22",
        "border": "#30363d",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "accent": "#39d353",
        "track": "#21262d",
        "levels": ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"],
    },
}


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def fmt(n):
    return f"{n:,}"


def quantile(sorted_vals, q):
    if not sorted_vals:
        return 0
    idx = min(len(sorted_vals) - 1, int(round(q * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def build_svg(stats, theme):
    c = PALETTES[theme]
    total = stats["commits"]["total"]
    repos = stats["repos"]
    years = stats["commits"]["by_year"]
    by_day = {date.fromisoformat(k): v for k, v in stats["commits"]["by_day"].items()}
    first_day = date.fromisoformat(stats["heatmap"]["first_day"])
    last_day = date.fromisoformat(stats["heatmap"]["last_day"])
    updated = stats["generated_at"][:10]
    blog = stats["org"].get("blog") or ""
    if blog and "//" not in blog:
        blog = "//" + blog
    host = urlparse(blog).hostname or ""
    subtitle = (host + " 源码仓库 · " if host else "") + "贡献统计（含私有仓库）"

    p = []
    add = p.append

    def text(x, y, s, size=12, fill=None, weight=None, anchor=None, family=None):
        attrs = [f'x="{x}"', f'y="{y}"', f'font-size="{size}"', f'fill="{fill or c["text"]}"', f'font-family="{family or FONT}"']
        if weight:
            attrs.append(f'font-weight="{weight}"')
        if anchor:
            attrs.append(f'text-anchor="{anchor}"')
        add(f'<text {" ".join(attrs)}>{esc(s)}</text>')

    def rect(x, y, w, h, rx=0, fill="none", stroke=None, sw=1):
        s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"'
        if stroke:
            s += f' stroke="{stroke}" stroke-width="{sw}"'
        add(s + "/>")

    aria = (
        f"{stats['org']['login']} 贡献统计：总提交 {total}，自建仓库 {repos['nonfork']}，"
        f"贡献者 {stats['contributors']['count']}，近 90 天活跃仓库 {repos['active_90d']}"
    )
    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img" aria-label="{esc(aria)}">')
    add(f'<title>{esc(aria)}</title>')
    # background card
    rect(0.5, 0.5, W - 1, H - 1, rx=14, fill=c["bg"], stroke=c["border"])

    # header
    text(36, 46, "wang-website", size=26, weight=700)
    text(36, 70, subtitle, size=13, fill=c["muted"])
    text(W - 36, 44, "更新于 " + updated, size=12, fill=c["muted"], anchor="end")

    # stat boxes
    boxes = [
        ("总提交数", fmt(total)),
        ("自建仓库（含私有）", str(repos["nonfork"])),
        ("贡献者", str(stats["contributors"]["count"])),
        ("近 90 天活跃仓库", str(repos["active_90d"])),
    ]
    box_w = 185
    gap = 16
    bx = 36
    for label, value in boxes:
        rect(bx, 88, box_w, 72, rx=10, fill=c["box"], stroke=c["border"])
        text(bx + 16, 112, label, size=12, fill=c["muted"])
        text(bx + 16, 146, value, size=27, weight=700)
        bx += box_w + gap

    # yearly horizontal bars
    text(36, 190, "年度提交", size=14, weight=600)
    text(W - 36, 190, "按作者提交日期", size=11, fill=c["muted"], anchor="end")
    y0 = 206
    row_h = 26
    bar_x = 92
    bar_max = 620
    ymax = max(years.values()) if years else 1
    for i, (yr, val) in enumerate(sorted(years.items())):
        cy = y0 + i * row_h + 10
        text(36, cy + 4, str(yr), size=12, fill=c["muted"])
        rect(bar_x, cy - 6, bar_max, 12, rx=6, fill=c["track"])
        bw = max(3, round(bar_max * val / ymax))
        rect(bar_x, cy - 6, bw, 12, rx=6, fill=c["accent"])
        text(bar_x + bar_max + 12, cy + 4, fmt(val), size=12)
    section2_bottom = y0 + len(years) * row_h
    hm_heading = max(section2_bottom + 30, 356)

    # heatmap heading + legend
    text(36, hm_heading, "近一年提交热力图", size=14, weight=600)
    # legend (right)
    lx = W - 36 - 5 * 15 - 42
    legend_y = hm_heading - 10
    text(lx - 32, hm_heading, "少", size=11, fill=c["muted"], anchor="end")
    for i, col in enumerate(c["levels"]):
        rect(lx + i * 15, legend_y, 11, 11, rx=2, fill=col)
    text(lx + 5 * 15 + 6, hm_heading, "多", size=11, fill=c["muted"])

    # heatmap grid
    grid_x = 82
    grid_y = hm_heading + 22
    step = 14
    cell = 11
    cols = (last_day - first_day).days // 7 + 1
    vals = sorted(v for v in by_day.values() if v > 0)
    q1 = quantile(vals, 0.25)
    q2 = quantile(vals, 0.50)
    q3 = quantile(vals, 0.75)
    for col in range(cols):
        for row in range(7):
            d = first_day + timedelta(days=col * 7 + row)
            if d > last_day:
                continue
            v = by_day.get(d, 0)
            if v <= 0:
                lv = 0
            elif v <= q1:
                lv = 1
            elif v <= q2:
                lv = 2
            elif v <= q3:
                lv = 3
            else:
                lv = 4
            add(f'<rect x="{grid_x + col * step}" y="{grid_y + row * step}" width="{cell}" height="{cell}" rx="2" fill="{c["levels"][lv]}"><title>{d.isoformat()}: {v} 次提交</title></rect>')
    # month labels above grid
    prev_month = None
    for col in range(cols):
        d = first_day + timedelta(days=col * 7)
        if d.month != prev_month:
            text(grid_x + col * step, grid_y - 6, f"{d.month}月", size=10, fill=c["muted"])
            prev_month = d.month
    # weekday labels
    for row, lbl in ((0, "一"), (2, "三"), (4, "五"), (6, "日")):
        text(grid_x - 8, grid_y + row * step + 9, lbl, size=10, fill=c["muted"], anchor="end")

    # footer
    foot = (
        f"统计口径：组织 {repos['nonfork']} 个自建仓库默认分支的全部提交（含 {repos['private']} 个私有仓库与 Fork 不计）；"
        "本地生成于 " + updated
    )
    text(36, H - 22, foot, size=11, fill=c["muted"])
    add("</svg>")
    return "\n".join(p)


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else "stats.json"
    outdir = sys.argv[2] if len(sys.argv) > 2 else "."
    stats = json.load(open(src, encoding="utf-8"))
    os.makedirs(outdir, exist_ok=True)
    for theme in ("light", "dark"):
        svg = build_svg(stats, theme)
        path = os.path.join(outdir, f"contributions-{theme}.svg")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(svg + "\n")
        print("wrote", path, len(svg), "bytes")


if __name__ == "__main__":
    main()
