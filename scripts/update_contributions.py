#!/usr/bin/env python3
"""生成主页 README 用的年度贡献热力图（SVG，明暗两套）。

用法：GH_TOKEN=<token> python scripts/update_contributions.py
输出：assets/contributions-light.svg、assets/contributions-dark.svg
只依赖 Python 标准库。
"""

import datetime
import json
import os
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOGIN = os.environ.get("REPOSITORY_OWNER", "boommanpro")
API = "https://api.github.com/graphql"
QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""

# 格子间距 / 边长 / 圆角；画布留白，左边距给星期标签，上边距给标题与月份标签
STEP, CELL, RADIUS = 13, 11, 2
MARGIN, PAD_LEFT, PAD_TOP, PAD_BOTTOM = 4, 34, 42, 24

# 配色与主页横幅一致：青绿主色。空白格要明显淡于最低一档，暗色版本越亮代表贡献越多
THEMES = {
    "light": {"text": "#57606a", "empty": "#ebedf2",
              "levels": ["#96dccd", "#57bfa9", "#2a9c85", "#136e5d"]},
    "dark": {"text": "#9aa4b2", "empty": "#262a34",
             "levels": ["#1f6b78", "#1a93a3", "#22bcd2", "#86ebf8"]},
}
FONT = ("-apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', "
        "'Hiragino Sans GB', 'Microsoft YaHei', sans-serif")
WEEKDAYS = {1: "一", 3: "三", 5: "五"}  # 行号以周日为 0


def fetch_calendar(login, today):
    start = today - datetime.timedelta(days=364)
    payload = json.dumps({"query": QUERY, "variables": {
        "login": login,
        "from": f"{start}T00:00:00Z",
        "to": f"{today}T23:59:59Z",
    }}).encode()
    request = urllib.request.Request(API, data=payload, headers={
        "Authorization": f"bearer {os.environ['GH_TOKEN']}",
        "Content-Type": "application/json",
        "User-Agent": "contributions-svg",
    })
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.load(response)
    if data.get("errors"):
        sys.exit(f"GraphQL 出错：{data['errors']}")
    return data["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def quartile_thresholds(counts):
    """按非零贡献数的四分位划分 4 档；全部相同时统一落在第 3 档。"""
    if not counts:
        return [0, 0, 1]
    counts = sorted(counts)
    pick = lambda q: counts[min(len(counts) - 1, int(len(counts) * q))]
    low, mid, high = pick(0.25), pick(0.5), pick(0.75)
    return [low, mid, high] if low < high else [0, 0, max(high, 1)]


def level_of(count, thresholds):
    if count == 0:  # 没有贡献的日子不属于任何一档
        return 0
    for index, limit in enumerate(thresholds):
        if count <= limit:
            return index + 1
    return 4


def render(calendar, theme, today):
    colors = THEMES[theme]
    weeks = calendar["weeks"]
    total = calendar["totalContributions"]
    counts = [day["contributionCount"]
              for week in weeks for day in week["contributionDays"]]
    thresholds = quartile_thresholds([c for c in counts if c > 0])

    inner_width = PAD_LEFT + len(weeks) * STEP - (STEP - CELL) + MARGIN
    width = inner_width + MARGIN
    grid_bottom = PAD_TOP + 7 * STEP - (STEP - CELL)
    height = grid_bottom + PAD_BOTTOM
    start = today - datetime.timedelta(days=364)
    cells = {level: [] for level in range(5)}
    month_labels = []
    last_label_x = -100

    for column, week in enumerate(weeks):
        for day in week["contributionDays"]:
            date = datetime.date.fromisoformat(day["date"])
            if date > today:
                continue
            row = (date.weekday() + 1) % 7  # 周日为第 0 行
            x = PAD_LEFT + column * STEP
            y = PAD_TOP + row * STEP
            cells[level_of(day["contributionCount"], thresholds)].append((x, y))
            # 每月 1 号所在的那一列标月份；开头不足两周的残月不标
            next_month = datetime.date(date.year + date.month // 12, date.month % 12 + 1, 1)
            is_month_start = date.day == 1 or (date == start and (next_month - date).days >= 14)
            if is_month_start and x - last_label_x >= 36:
                month_labels.append((x, f"{date.month}月"))
                last_label_x = x

    rects = lambda points: "".join(
        f'<rect x="{x}" y="{y}" width="{CELL}" height="{CELL}" rx="{RADIUS}"/>' for x, y in points)
    legend_x = inner_width - 5 * STEP - 34
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="过去一年共 {total} 次贡献">',
        f"<title>过去一年共 {total} 次贡献</title>",
        f'<g transform="translate({MARGIN} 0)" font-family="{FONT}" font-size="11" fill="{colors["text"]}">',
        f'<text x="0" y="16">过去一年共 {total} 次贡献</text>',
    ]
    for x, label in month_labels:
        parts.append(f'<text x="{x}" y="{PAD_TOP - 8}">{label}</text>')
    for row, label in WEEKDAYS.items():
        parts.append(f'<text x="{PAD_LEFT - 8}" y="{PAD_TOP + row * STEP + 10}" '
                     f'text-anchor="end">{label}</text>')
    for level in range(5):
        fill = colors["empty"] if level == 0 else colors["levels"][level - 1]
        parts.append(f'<g fill="{fill}">{rects(cells[level])}</g>')
    parts.append(f'<text x="{legend_x - 6}" y="{grid_bottom + 16}" text-anchor="end">少</text>')
    for index, fill in enumerate([colors["empty"]] + colors["levels"]):
        parts.append(f'<rect x="{legend_x + index * STEP}" y="{grid_bottom + 6}" width="{CELL}" '
                     f'height="{CELL}" rx="{RADIUS}" fill="{fill}"/>')
    parts.append(f'<text x="{legend_x + 5 * STEP - 2}" y="{grid_bottom + 16}">多</text>')
    parts.append("</g></svg>")
    return "\n".join(parts) + "\n"


def main():
    if not os.environ.get("GH_TOKEN"):
        sys.exit("需要设置 GH_TOKEN")
    today = datetime.date.today()
    calendar = fetch_calendar(LOGIN, today)
    output = ROOT / "assets"
    output.mkdir(exist_ok=True)
    for theme in THEMES:
        (output / f"contributions-{theme}.svg").write_text(
            render(calendar, theme, today), encoding="utf-8")
    print(f"过去一年共 {calendar['totalContributions']} 次贡献，已写入 {output}")


if __name__ == "__main__":
    main()
