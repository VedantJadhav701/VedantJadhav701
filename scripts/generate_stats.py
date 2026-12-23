"""
Draws the GitHub activity card shown in the profile README.

Writes:
  assets/github-stats.svg         wide layout (desktop)
  assets/github-stats-mobile.svg  narrow layout (phones)
  assets/stats.json               the numbers behind both

Run locally:  GH_TOKEN=<token> python scripts/generate_stats.py
"""

import json
import os
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path

USERNAME = os.environ.get("GH_USER", "VedantJadhav701")
OUT_DIR = Path("assets")
GLYPHS = json.loads((Path(__file__).parent / "glyphs.json").read_text(encoding="utf-8"))

# Colours sampled from assets/banner.webp
NAVY, DEEP, MAGENTA, GOLD, TEAL = "#14246B", "#0C1748", "#C8105C", "#D99A00", "#00806F"
TEAL_LIGHT = "#1FB5A3"  # teal, lifted so thin bars stay visible on navy
WHITE, MUTED, EMPTY = "#FFFFFF", "#B9C3EA", "#22347F"

# ── Data ─────────────────────────────────────────────────────────────────────
QUERY = """
query($login: String!, $after: String) {
  user(login: $login) {
    followers { totalCount }
    following { totalCount }
    repositories(ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, first: 100, after: $after) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        stargazerCount
        primaryLanguage { name }
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      contributionCalendar {
        totalContributions
        weeks { contributionDays { contributionCount date } }
      }
    }
  }
}
"""


def fetch():
    """Return (user, all repositories), following pagination past 100 repos."""
    import requests

    headers = {"Authorization": f"bearer {os.environ['GH_TOKEN']}"}
    user, repos, after = None, [], None
    while True:
        r = requests.post(
            "https://api.github.com/graphql",
            json={"query": QUERY, "variables": {"login": USERNAME, "after": after}},
            headers=headers,
            timeout=30,
        )
        r.raise_for_status()
        body = r.json()
        if "errors" in body:
            raise RuntimeError(body["errors"])
        page = body["data"]["user"]
        user = user or page
        repos += page["repositories"]["nodes"]
        info = page["repositories"]["pageInfo"]
        if not info["hasNextPage"]:
            return user, repos
        after = info["endCursor"]


def calc_streaks(days):
    """days: sorted [(date, count)], ending today. An empty today doesn't break a streak."""
    longest = run = 0
    start = longest_start = longest_end = None
    for d, n in days:
        if n:
            start = start if run else d
            run += 1
            if run > longest:
                longest, longest_start, longest_end = run, start, d
        else:
            run = 0

    tail = days[:-1] if days and not days[-1][1] else days
    current = 0
    for _, n in reversed(tail):
        if not n:
            break
        current += 1
    return {
        "current": current,
        "current_start": str(tail[-current][0]) if current else None,
        "current_end": str(tail[-1][0]) if current else None,
        "longest": longest,
        "longest_start": str(longest_start) if longest else None,
        "longest_end": str(longest_end) if longest else None,
    }


def calc_months(days):
    """Contributions for the latest 12 calendar months, oldest first."""
    totals = Counter()
    for d, n in days:
        totals[(d.year, d.month)] += n
    return [(date(y, m, 1), totals[(y, m)]) for y, m in sorted(totals)[-12:]]


def calc_language_bytes(repos):
    size, color = Counter(), {}
    for repo in repos:
        for e in repo["languages"]["edges"]:
            size[e["node"]["name"]] += e["size"]
            color[e["node"]["name"]] = e["node"]["color"] or "#8b949e"
    total = sum(size.values()) or 1
    return [
        {"name": n, "color": color[n], "pct": round(b / total * 100, 2)}
        for n, b in size.most_common(6)
    ]


def calc_main_languages(repos, top=5):
    count = Counter(r["primaryLanguage"]["name"] for r in repos if r["primaryLanguage"])
    rows = count.most_common(top)
    other = sum(count.values()) - sum(n for _, n in rows)
    return rows + ([("Other", other)] if other else [])


# ── Drawing ──────────────────────────────────────────────────────────────────
def text_width(s, size, face="text"):
    return sum(GLYPHS[face].get(c, GLYPHS[face]["?"])[0] for c in s) * size / 1000


def text(x, y, s, size, fill=WHITE, face="text", anchor="start"):
    """Text as outlines, so it looks the same everywhere without a web font."""
    s = str(s)
    x -= {"start": 0, "middle": 0.5, "end": 1}[anchor] * text_width(s, size, face)
    k, pen, parts = size / 1000, 0, []
    for c in s:
        advance, path = GLYPHS[face].get(c, GLYPHS[face]["?"])
        if path:
            parts.append(f'<path transform="translate({pen})" d="{path}"/>')
        pen += advance
    return f'<g transform="translate({x:.1f} {y:.1f}) scale({k:.4f})" fill="{fill}">{"".join(parts)}</g>'


def rect(x, y, w, h, fill, extra=""):
    return f'<rect x="{x:g}" y="{y:g}" width="{w:g}" height="{h:g}" fill="{fill}"{extra}/>'


# Which pixels of a 6x6 day are lit at each activity level: the banner's dither.
DITHER = {
    1: lambda x, y: x % 3 == 1 and y % 3 == 1,
    2: lambda x, y: (x + y) % 2 == 0,
    3: lambda x, y: not (x % 2 and y % 2),
    4: lambda x, y: True,
}


def day_symbols(cell):
    px = cell / 6
    out = [f'<g id="d0">{rect(0, 0, cell, cell, EMPTY)}</g>']
    for level, lit in DITHER.items():
        if level == 4:
            path = f"M0 0h{cell}v{cell}h-{cell}z"
        else:
            path = "".join(
                f"M{x * px:g} {y * px:g}h{px:g}v{px:g}h-{px:g}z"
                for y in range(6) for x in range(6) if lit(x, y)
            )
        out.append(f'<g id="d{level}">{rect(0, 0, cell, cell, EMPTY)}<path fill="{GOLD}" d="{path}"/></g>')
    return "".join(out)


def level_cuts(days):
    """Quartiles of the active days, so one huge day doesn't flatten the rest."""
    active = sorted(n for _, n in days if n)
    return [active[len(active) * q // 4] for q in (1, 2, 3)] if active else [1, 1, 1]


def calendar(weeks, cuts, x, y, cell, gap, label_size):
    out, step, last_label = [], cell + gap, -99
    for i, week in enumerate(weeks):
        first = week[0][0]
        new_month = i == 0 or first.month != weeks[i - 1][0][0].month
        label = first.strftime("%b")
        fits = i * step + text_width(label, label_size) <= len(weeks) * step
        # A sliver of a month at the left edge would collide with the next label.
        sliver = i == 0 and any(w[0][0].month != first.month for w in weeks[1:3])
        if new_month and fits and not sliver and (i - last_label) * step > label_size * 2.2:
            out.append(text(x + i * step, y - label_size * 0.6, label, label_size, MUTED))
            last_label = i
        out.extend(
            f'<use href="#d{0 if not n else 1 + sum(n > c for c in cuts)}" '
            f'x="{x + i * step:g}" y="{y + (d.isoweekday() % 7) * step:g}"/>'
            for d, n in week
        )
    return "".join(out)


def legend(x_right, y, cell, gap, size):
    """Less [][][][][] More, right-aligned."""
    more = text_width("More", size)
    x = x_right - more - 10 - 5 * (cell + gap)
    base = y + cell / 2 + size * 0.33
    boxes = "".join(f'<use href="#d{i}" x="{x + i * (cell + gap):g}" y="{y:g}"/>' for i in range(5))
    return (
        text(x - 10, base, "Less", size, MUTED, anchor="end")
        + boxes
        + text(x_right, base, "More", size, MUTED, anchor="end")
    )


def stat_block(x, y, w, h, value, label, bg, fg, num, small, pad):
    return (
        rect(x, y, w, h, bg)
        + text(x + pad, y + h * 0.56, value, num, fg, "display")
        + text(x + pad, y + h * 0.82, label, small, fg)
    )


def dither_edge(x, y, h, color, px=6):
    """Pixels of `color` thinning out to the right, as between the banner's bands."""
    path = []
    for row in range(int(h // px)):
        for col in range(5):
            if (col < 2 and (row + col) % 2 == 0) or (col in (2, 4) and row % 4 == col % 4):
                path.append(f"M{x + col * px:g} {y + row * px:g}h{px}v{px}h-{px}z")
    return f'<path fill="{color}" d="{"".join(path)}"/>'


def language_bars(rows, x, y, w, size, row_h, label_w):
    peak = max((n for _, n in rows), default=1)
    room = w - label_w - text_width("000", size) - 12
    out, bar_h = [], 18
    for i, (name, n) in enumerate(rows):
        top, length = y + i * row_h, max(4, room * n / peak)
        base = top + bar_h / 2 + size * 0.33
        out.append(text(x, base, name, size))
        out.append(rect(x + label_w, top, length, bar_h, TEAL_LIGHT))
        out.append(text(x + label_w + length + 10, base, n, size))
    return "".join(out)


def month_columns(months, x, y, w, h, size):
    """Columns with only the peak and the current month labelled."""
    peak = max((n for _, n in months), default=0) or 1
    top = max(range(len(months)), key=lambda i: months[i][1])
    slot, base, plot = w / len(months), y + h - size * 1.7, h - size * 3.2
    bar = min(24, slot * 0.6)
    out = [rect(x, base, w, 1.5, "#4A5CA8")]
    for i, (month, n) in enumerate(months):
        cx, length = x + slot * (i + 0.5), plot * n / peak
        out.append(rect(cx - bar / 2, base - length, bar, length, GOLD))
        out.append(text(cx, y + h - size * 0.3, month.strftime("%b")[0], size, MUTED, anchor="middle"))
        if i in (top, len(months) - 1):
            out.append(text(cx, base - length - 8, n, size, anchor="middle"))
    return "".join(out)


def document(w, h, radius, cell, summary, body):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-labelledby="t s">
<title id="t">GitHub activity for {USERNAME}</title>
<desc id="s">{summary}</desc>
<defs><clipPath id="c"><rect width="{w}" height="{h}" rx="{radius}"/></clipPath>{day_symbols(cell)}</defs>
<g clip-path="url(#c)">{rect(0, 0, w, h, NAVY)}
{body}
</g>
</svg>
"""


def stat_items(s):
    st = s["streak"]
    return [
        (st["current"], f"day streak (best {st['longest']})", MAGENTA, WHITE),
        (f"{s['total_commits']:,}", "commits, past year", GOLD, DEEP),
        (f"{s['total_stars']:,}", "stars earned", TEAL, WHITE),
        (f"{s['public_repos']:,}", "public repositories", DEEP, WHITE),
    ]


def summarise(s):
    langs = ", ".join(f"{n} {c}" for n, c in s["main_languages"])
    return (
        f"{s['total_contributions']:,} contributions and {s['total_commits']:,} commits in the last year. "
        f"Current streak {s['streak']['current']} days, longest {s['streak']['longest']}. "
        f"{s['total_stars']:,} stars across {s['public_repos']} public repositories. "
        f"Repositories by main language: {langs}."
    )


def build_wide(s, weeks, days, months):
    W, H, M, cell, gap = 1200, 860, 52, 18, 2.7
    total, right = f"{s['total_contributions']:,}", W - M
    updated = f"Updated {days[-1][0].day} {days[-1][0]:%b %Y}"
    out = [
        text(M - 4, 138, total, 118, WHITE, "display"),
        text(M + text_width(total, 118, "display") + 18, 100, "contributions", 34),
        text(M + text_width(total, 118, "display") + 18, 138, "in the last year", 34),
        text(right, 72, updated, 20, MUTED, anchor="end"),
        calendar(weeks, level_cuts(days), M, 214, cell, gap, 20),
        legend(right, 372, cell, gap, 20),
    ]
    items, bw = stat_items(s), W / 4
    for i, (value, label, bg, fg) in enumerate(items):
        out.append(stat_block(i * bw, 424, bw + 1, 144, value, label, bg, fg, 68, 24, M if i == 0 else 40))
        if i:
            out.append(dither_edge(i * bw, 424, 144, items[i - 1][2]))
    col = (W - 2 * M - 64) / 2
    x2 = M + col + 64
    out += [
        text(M, 628, "Repositories by main language", 24),
        language_bars(s["main_languages"], M, 654, col, 20, 29, 170),
        text(x2, 628, "Contributions by month", 24),
        month_columns(months, x2, 640, col, 184, 20),
    ]
    return document(W, H, 22, cell, summarise(s), "\n".join(out))


def build_narrow(s, weeks, days, months):
    W, H, M, cell, gap = 600, 1330, 32, 18, 2.6
    weeks, right = weeks[-26:], W - M
    out = [
        text(M - 4, 124, f"{s['total_contributions']:,}", 124, WHITE, "display"),
        text(M, 172, "contributions in the last year", 32),
        text(M, 236, "Last six months", 26, MUTED),
        calendar(weeks, level_cuts(days), M, 290, cell, gap, 24),
        legend(right, 448, cell, gap, 24),
    ]
    items, bw = stat_items(s), W / 2
    for i, (value, label, bg, fg) in enumerate(items):
        x, y = (i % 2) * bw, 496 + (i // 2) * 144
        out.append(stat_block(x, y, bw + 1, 144, value, label, bg, fg, 68, 26, 48 if i % 2 else M))
        if i % 2:
            out.append(dither_edge(x, y, 144, items[i - 1][2]))
    out += [
        text(M, 846, "Repositories by main language", 30),
        language_bars(s["main_languages"], M, 876, W - 2 * M, 25, 34, 212),
        text(M, 1130, "Contributions by month", 30),
        month_columns(months, M, 1140, W - 2 * M, 164, 24),
    ]
    return document(W, H, 26, cell, summarise(s), "\n".join(out))


# ── Main ─────────────────────────────────────────────────────────────────────
def build(user, repos):
    cc = user["contributionsCollection"]
    cal = cc["contributionCalendar"]
    weeks = [
        [(date.fromisoformat(d["date"]), d["contributionCount"]) for d in w["contributionDays"]]
        for w in cal["weeks"]
    ]
    days = sorted(d for w in weeks for d in w)
    stats = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "username": USERNAME,
        "public_repos": user["repositories"]["totalCount"],
        "followers": user["followers"]["totalCount"],
        "following": user["following"]["totalCount"],
        "total_stars": sum(r["stargazerCount"] for r in repos),
        "total_commits": cc["totalCommitContributions"],
        "total_prs": cc["totalPullRequestContributions"],
        "total_issues": cc["totalIssueContributions"],
        "total_contributions": cal["totalContributions"],
        "streak": calc_streaks(days),
        "languages": calc_language_bytes(repos),
        "main_languages": calc_main_languages(repos),
    }
    months = calc_months(days)
    return stats, build_wide(stats, weeks, days, months), build_narrow(stats, weeks, days, months)


def main():
    stats, wide, narrow = build(*fetch())
    OUT_DIR.mkdir(exist_ok=True)
    (OUT_DIR / "stats.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
    (OUT_DIR / "github-stats.svg").write_text(wide, encoding="utf-8")
    (OUT_DIR / "github-stats-mobile.svg").write_text(narrow, encoding="utf-8")
    print(summarise(stats))


if __name__ == "__main__":
    main()
