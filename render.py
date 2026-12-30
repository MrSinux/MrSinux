#!/usr/bin/env python3
"""Draw the MrSinux profile: three images in light and dark, plus README.md.

Reads profile.json and the account's public repos on GitHub. Every word in the
images is drawn as glyph outlines, so they look the same everywhere and need no
web fonts. The only motion is CSS inside each SVG; there are no scripts.

    python render.py            # fetch from GitHub, write assets/ and README.md
    GITHUB_TOKEN=... python render.py   # same, with a higher rate limit
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import urllib.request
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "assets"
FONTS = ROOT / "fonts"
W = 880
PAD = 48

THEMES = {
    "light": {
        "card": "#fbfbf9", "border": "#e3e3de", "fg": "#16181b", "muted": "#5b5f66",
        "hair": "#d6d6d0", "accent": "#2f54eb",
        "paper": "#fbfaf6", "paperEdge": "#e6e1d6", "ink": "#161513", "inkSoft": "#6f6a60",
        "rule": "#d9d3c6", "cellEdge": "#cfc8b9",
    },
    "dark": {
        "card": "#0f1217", "border": "#262b33", "fg": "#e8eaed", "muted": "#9aa1ab",
        "hair": "#2f353e", "accent": "#7d96ff",
        "paper": "#121316", "paperEdge": "#262931", "ink": "#f1eee8", "inkSoft": "#a19c92",
        "rule": "#2d3139", "cellEdge": "#3b3f48",
    },
}

WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
         "nine", "ten", "eleven", "twelve"]
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July",
               "August", "September", "October", "November", "December"]


def fmt(v: float) -> str:
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def count_word(n: int) -> str:
    return WORDS[n] if 0 <= n < len(WORDS) else str(n)


def join_and(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


# ---------------------------------------------------------------- text as outlines

class Face:
    """One font file: shapes text with HarfBuzz, draws glyphs with fontTools."""

    def __init__(self, key: str, file: str):
        path = FONTS / file
        data = path.read_bytes()
        self.key = key
        self.font = hb.Font(hb.Face(data))
        self.upem = self.font.face.upem
        tt = TTFont(path)
        self.glyphs = tt.getGlyphSet()
        self.order = tt.getGlyphOrder()
        self._paths: dict[int, str] = {}

    def shape(self, text: str):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(self.font, buf, {"kern": True, "liga": True})
        return [(i.codepoint, p.x_advance, p.x_offset, p.y_offset)
                for i, p in zip(buf.glyph_infos, buf.glyph_positions)]

    def path(self, gid: int) -> str:
        if gid not in self._paths:
            pen = SVGPathPen(self.glyphs)
            self.glyphs[self.order[gid]].draw(pen)
            self._paths[gid] = pen.getCommands()
        return self._paths[gid]

    def width(self, text: str, size: float, tracking: float = 0.0) -> float:
        g = self.shape(text)
        units = sum(x[1] for x in g) + tracking * self.upem * max(len(g) - 1, 0)
        return units * size / self.upem


F = {
    "serif": Face("s", "InstrumentSerif-Regular.ttf"),
    "serifI": Face("i", "InstrumentSerif-Italic.ttf"),
    "sans": Face("r", "Inter-Regular.ttf"),
    "sansM": Face("m", "Inter-Medium.ttf"),
    "sansB": Face("b", "Inter-SemiBold.ttf"),
    "mono": Face("j", "JetBrainsMono-Regular.ttf"),
    "monoM": Face("k", "JetBrainsMono-Medium.ttf"),
}


class Svg:
    def __init__(self, height: float, label: str):
        self.h = height
        self.label = label
        self.defs: dict[str, str] = {}
        self.extra_defs: list[str] = []
        self.body: list[str] = []

    def text(self, face: str, s: str, x: float, y: float, size: float, fill: str,
             anchor: str = "start", tracking: float = 0.0) -> str:
        f = F[face]
        glyphs = f.shape(s)
        scale = size / f.upem
        track = tracking * f.upem
        width = (sum(g[1] for g in glyphs) + track * max(len(glyphs) - 1, 0)) * scale
        if anchor == "middle":
            x -= width / 2
        elif anchor == "end":
            x -= width
        uses, pen = [], 0.0
        for gid, adv, xo, yo in glyphs:
            d = f.path(gid)
            if d:
                ref = f"{f.key}{gid}"
                self.defs[ref] = d
                attrs = f'href="#{ref}"'
                if pen + xo:
                    attrs += f' x="{fmt(pen + xo)}"'
                if yo:
                    attrs += f' y="{fmt(yo)}"'
                uses.append(f"<use {attrs}/>")
            pen += adv + track
        sc = f"{scale:.6f}".rstrip("0")
        return (f'<g fill="{fill}" transform="translate({fmt(x)} {fmt(y)}) '
                f'scale({sc} -{sc})">{"".join(uses)}</g>')

    def add(self, *parts: str):
        self.body.extend(parts)

    def render(self, css: str) -> str:
        defs = "".join(f'<path id="{k}" d="{v}"/>' for k, v in self.defs.items())
        defs += "".join(self.extra_defs)
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{fmt(self.h)}" '
            f'viewBox="0 0 {W} {fmt(self.h)}" role="img" aria-label="{esc(self.label)}">'
            f"<title>{esc(self.label)}</title>"
            f"<style>{css}</style><defs>{defs}</defs>{''.join(self.body)}</svg>\n"
        )


def wrap(face: str, text: str, size: float, width: float) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and F[face].width(trial, size) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


BASE_CSS = (
    "@keyframes up{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:none}}"
    "@keyframes fade{from{opacity:0}to{opacity:1}}"
    "@keyframes grow{from{transform:scaleX(0)}to{transform:scaleX(1)}}"
    "@keyframes draw{from{stroke-dashoffset:1}to{stroke-dashoffset:0}}"
    "@keyframes pulse{0%{opacity:.6;transform:scale(1)}100%{opacity:0;transform:scale(3)}}"
    ".up{animation:up .8s cubic-bezier(.2,.7,.2,1) both}"
    ".fade{animation:fade .8s ease-out both}"
    ".grow{transform-box:fill-box;transform-origin:left center;animation:grow .9s cubic-bezier(.6,0,.2,1) both}"
    ".draw{animation:draw 1.4s cubic-bezier(.6,0,.2,1) both}"
    ".pulse{transform-box:fill-box;transform-origin:center;animation:pulse 2.2s ease-out infinite}"
    "@media (prefers-reduced-motion:reduce){*{animation:none!important}.pulse{display:none}}"
)


def delay(seconds: float) -> str:
    return f' style="animation-delay:{fmt(seconds)}s"'


# ---------------------------------------------------------------- data

def gh(path: str):
    req = urllib.request.Request(
        "https://api.github.com" + path,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "mrsinux-profile-render"},
    )
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def split_camel(name: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)


def load(profile: dict, today: dt.date) -> dict:
    user = profile["user"]
    repos = gh(f"/users/{user}/repos?type=owner&per_page=100")
    builds = []
    for r in repos:
        if r["fork"] or r["archived"] or r["private"] or r["name"].lower() == user.lower():
            continue
        if r["name"] in profile.get("exclude", []):
            continue
        meta = profile["builds"].get(r["name"], {})
        shipped = dt.date.fromisoformat(meta.get("shipped") or r["created_at"][:10])
        try:
            gh(f"/repos/{user}/{r['name']}/contents/DECISIONS.md")
            decisions = True
        except Exception:
            decisions = False
        builds.append({
            "repo": r["name"],
            "url": r["html_url"],
            "name": meta.get("name") or split_camel(r["name"]),
            "blurb": meta.get("blurb") or (r["description"] or "").strip(),
            "platform": meta.get("platform"),
            "language": r["language"],
            "demo": meta.get("demo") or (r["homepage"] or None),
            "shipped": shipped,
            "decisions": decisions,
        })
    builds.sort(key=lambda b: (b["shipped"], b["repo"]))

    start_month = profile.get("fiscal_year_start_month", 10)
    fy_year = today.year if today.month >= start_month else today.year - 1
    fy_months = []
    for i in range(12):
        m0 = start_month - 1 + i
        fy_months.append((fy_year + m0 // 12, m0 % 12 + 1))
    end_y, end_m = fy_months[-1]

    languages = sorted({b["language"] for b in builds if b["language"]})
    platforms = []
    for b in builds:
        if b["platform"] and b["platform"] not in platforms:
            platforms.append(b["platform"])
    return {
        "builds": builds,
        "languages": languages,
        "platforms": platforms,
        "today": today,
        "fy_months": fy_months,
        "fy_label": f"FY {fy_year}/{str(end_y)[2:]}",
        "fy_long": f"Fiscal year {MONTH_NAMES[start_month - 1]} {fy_year} to {MONTH_NAMES[end_m - 1]} {end_y}",
        "fy_final": (today.year, today.month) == (end_y, end_m),
    }


# ---------------------------------------------------------------- 1. thesis header

def thesis(profile: dict, t: dict) -> Svg:
    h = 300
    svg = Svg(h, f"{profile['kicker'].title()}. {' '.join(profile['thesis'])}")
    svg.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{h - 1}" rx="16" fill="{t["card"]}" stroke="{t["border"]}"/>')
    svg.add(f'<g class="fade">{svg.text("monoM", profile["kicker"], PAD, 66, 12, t["muted"], tracking=0.16)}</g>')
    sw = F["monoM"].width(profile["status"], 12, 0.16)
    dot_x = W - PAD - sw - 16
    svg.add(
        f'<g class="fade"{delay(0.2)}>'
        f'<circle class="pulse" cx="{fmt(dot_x)}" cy="62" r="4" fill="{t["accent"]}"/>'
        f'<circle cx="{fmt(dot_x)}" cy="62" r="4" fill="{t["accent"]}"/>'
        f'{svg.text("monoM", profile["status"], W - PAD, 66, 12, t["muted"], anchor="end", tracking=0.16)}</g>'
    )
    line1, line2 = profile["thesis"]
    size = 66.0
    widest = max(F["serif"].width(line1, size), F["serifI"].width(line2, size))
    size = min(size, size * (W - 2 * PAD) / widest)
    svg.add(f'<g class="up"{delay(0.1)}>{svg.text("serif", line1, PAD - 2, 160, size, t["fg"])}</g>')
    svg.add(f'<g class="up"{delay(0.35)}>{svg.text("serifI", line2, PAD - 2, 160 + size * 1.02, size, t["accent"])}</g>')
    svg.add(f'<rect class="grow" x="{PAD}" y="{fmt(h - 46)}" width="56" height="2" fill="{t["accent"]}"{delay(0.7)}/>')
    return svg


# ---------------------------------------------------------------- 2. build log

def buildlog(profile: dict, data: dict, t: dict) -> Svg:
    builds = data["builds"]
    n = len(builds)
    shown = builds[-profile.get("timeline_max", 4):]
    nxt = profile.get("next")
    nodes = len(shown) + (1 if nxt else 0)
    h = 344
    word = count_word(n).capitalize()
    head1 = f"{word} build{'s' if n != 1 else ''},"
    head2 = " shipped in public."
    first = builds[0]["shipped"] if builds else data["today"]
    label = (f"Build log. {word} builds shipped in public since {MONTH_NAMES[first.month - 1]} {first.year}: "
             + "; ".join(f"{b['name']} ({b['platform'] or b['language']}, {b['shipped']:%d %b %Y})" for b in builds)
             + (f". Next: {nxt['name']}." if nxt else "."))
    svg = Svg(h, label)
    svg.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{h - 1}" rx="16" fill="{t["card"]}" stroke="{t["border"]}"/>')
    right = f"SINCE {MONTHS[first.month - 1]} {first.year}"
    if n > len(shown):
        right = f"LATEST {len(shown)} OF {n} · " + right
    svg.add(f'<g class="fade">{svg.text("monoM", "BUILD LOG", PAD, 62, 12, t["muted"], tracking=0.16)}'
            f'{svg.text("monoM", right, W - PAD, 62, 12, t["muted"], anchor="end", tracking=0.16)}</g>')

    size = 50.0
    w1 = F["serif"].width(head1, size)
    svg.add(f'<g class="up"{delay(0.1)}>{svg.text("serif", head1, PAD - 2, 128, size, t["fg"])}'
            f'{svg.text("serifI", head2, PAD - 2 + w1, 128, size, t["accent"])}</g>')
    sub = profile["buildlog_sub"]
    svg.add(f'<g class="up"{delay(0.25)}>{svg.text("sans", sub, PAD, 162, 15, t["muted"])}</g>')

    axis_y = 226
    col = (W - 2 * PAD) / max(nodes, 1)
    xs = [PAD + col * (i + 0.5) for i in range(nodes)]
    svg.add(f'<line x1="{PAD}" y1="{axis_y}" x2="{W - PAD}" y2="{axis_y}" stroke="{t["hair"]}" stroke-width="1"/>')
    if shown:
        last = xs[len(shown) - 1]
        svg.add(f'<path class="draw" d="M{fmt(PAD)} {axis_y}H{fmt(last)}" stroke="{t["accent"]}" stroke-width="2" '
                f'pathLength="1" stroke-dasharray="1" fill="none"{delay(0.35)}/>')
        if nxt:
            svg.add(f'<path class="fade" d="M{fmt(last)} {axis_y}H{fmt(xs[-1])}" stroke="{t["accent"]}" stroke-width="2" '
                    f'stroke-dasharray="3 5" fill="none"{delay(1.6)}/>')

    def label_fit(face: str, text: str, size: float) -> float:
        wdt = F[face].width(text, size)
        return size if wdt <= col - 14 else size * (col - 14) / wdt

    for i, b in enumerate(shown):
        x = xs[i]
        d = 0.45 + 0.9 * (i + 1) / max(len(shown), 1)
        meta = " · ".join(p for p in [b["platform"], b["language"]] if p)
        svg.add(
            f'<g class="up"{delay(d)}>'
            f'<circle cx="{fmt(x)}" cy="{axis_y}" r="6" fill="{t["accent"]}"/>'
            f'<circle cx="{fmt(x)}" cy="{axis_y}" r="10" fill="none" stroke="{t["accent"]}" stroke-opacity=".25"/>'
            f'{svg.text("mono", b["shipped"].strftime("%d %b %Y").upper(), x, axis_y + 38, 11, t["muted"], anchor="middle", tracking=0.08)}'
            f'{svg.text("sansB", b["name"], x, axis_y + 62, label_fit("sansB", b["name"], 14), t["fg"], anchor="middle")}'
            f'{svg.text("sans", meta, x, axis_y + 82, label_fit("sans", meta, 12), t["muted"], anchor="middle")}'
            f"</g>"
        )
    if nxt:
        x = xs[-1]
        svg.add(
            f'<g class="up"{delay(1.8)}>'
            f'<circle class="pulse" cx="{fmt(x)}" cy="{axis_y}" r="6" fill="{t["accent"]}"/>'
            f'<circle cx="{fmt(x)}" cy="{axis_y}" r="6" fill="{t["card"]}" stroke="{t["accent"]}" stroke-width="2"/>'
            f'{svg.text("monoM", "NEXT", x, axis_y + 38, 11, t["accent"], anchor="middle", tracking=0.16)}'
            f'{svg.text("sansB", nxt["name"], x, axis_y + 62, label_fit("sansB", nxt["name"], 14), t["fg"], anchor="middle")}'
            f'{svg.text("sans", nxt.get("meta", ""), x, axis_y + 82, label_fit("sans", nxt.get("meta", ""), 12), t["muted"], anchor="middle")}'
            f"</g>"
        )
    return svg


# ---------------------------------------------------------------- 3. annual report

def figures(data: dict) -> list[tuple[str, str, str]]:
    builds = data["builds"]
    n = len(builds)
    with_dec = sum(1 for b in builds if b["decisions"])
    pct = round(100 * with_dec / n) if n else 0
    return [
        (str(n), "Projects shipped", "all public on GitHub"),
        (str(len(data["languages"])), "Languages", ", ".join(data["languages"])),
        (str(len(data["platforms"])), "Platforms", ", ".join(data["platforms"])),
        (f"{pct}%", "Ship with a DECISIONS.md", "the reasoning, written down"),
    ]


def letter_text(profile: dict, data: dict) -> str:
    in_prose = {"Web": "the web", "Terminal": "the terminal"}
    plats = [in_prose.get(p, p) for p in data["platforms"]]
    nxt = profile.get("next") or {}
    text = profile["letter"].format(
        count_word=count_word(len(data["builds"])),
        platforms=join_and(plats),
        next=nxt.get("prose") or nxt.get("name") or "the next build",
    )
    if not nxt:
        text = re.sub(r"\s*Next comes the next build\.", "", text)
    return text


def report(profile: dict, data: dict, t: dict) -> Svg:
    today = data["today"]
    stamp = "ANNUAL REPORT" if data["fy_final"] else f"INTERIM REPORT, {MONTHS[today.month - 1]} {today.year}"
    figs = figures(data)
    letter = letter_text(profile, data)
    lines = wrap("serif", letter, 21, 700)

    y_letter = 548
    y_sig = y_letter + 30 * (len(lines) - 1) + 52
    y_fine_rule = y_sig + 46
    h = y_fine_rule + 52
    label = (f"Annual Report cover. {stamp.title()}. {data['fy_long']}. Key figures: "
             + "; ".join(f"{v} {l[0].lower() + l[1:]} ({s})" for v, l, s in figs)
             + f". Letter to shareholders: {letter} Signed {profile['name']}, {profile['title']}.")
    svg = Svg(h, label)
    svg.extra_defs.append(
        f'<pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
        f'<rect width="1.6" height="6" fill="{t["accent"]}"/></pattern>'
    )
    svg.add(f'<rect x=".5" y=".5" width="{W - 1}" height="{fmt(h - 1)}" rx="8" fill="{t["paper"]}" stroke="{t["paperEdge"]}"/>')
    svg.add(f'<g class="fade">{svg.text("monoM", "MRSINUX", PAD, 58, 11, t["inkSoft"], tracking=0.18)}'
            f'{svg.text("monoM", stamp, W - PAD, 58, 11, t["inkSoft"], anchor="end", tracking=0.18)}</g>')
    svg.add(f'<line x1="{PAD}" y1="76" x2="{W - PAD}" y2="76" stroke="{t["rule"]}"/>')
    svg.add(f'<g class="up"{delay(0.1)}>{svg.text("serif", "Annual Report", PAD - 4, 166, 92, t["ink"])}</g>')
    svg.add(f'<g class="up"{delay(0.25)}>{svg.text("sans", data["fy_long"], PAD, 202, 16, t["inkSoft"])}</g>')

    # month strip
    counts = {}
    for b in data["builds"]:
        counts[(b["shipped"].year, b["shipped"].month)] = counts.get((b["shipped"].year, b["shipped"].month), 0) + 1
    gap = 6
    cw = (W - 2 * PAD - gap * 11) / 12
    now = (today.year, today.month)
    for i, (yy, mm) in enumerate(data["fy_months"]):
        x = PAD + i * (cw + gap)
        c = counts.get((yy, mm), 0)
        past = (yy, mm) <= now
        d = delay(0.4 + 0.06 * i)
        cell = f'<rect x="{fmt(x + .5)}" y="232.5" width="{fmt(cw - 1)}" height="37" '
        if c:
            cell += f'fill="{t["accent"]}" stroke="{t["accent"]}"/>'
            cell += svg.text("monoM", str(c), x + 8, 263, 11, t["paper"])
        elif (yy, mm) == now:
            cell += f'fill="url(#hatch)" stroke="{t["accent"]}"/>'
        else:
            cell += f'fill="none" stroke="{t["cellEdge"]}"/>'
        mcolor = t["ink"] if past else t["inkSoft"]
        cell += svg.text("mono", MONTHS[mm - 1], x, 290, 10, mcolor, tracking=0.08)
        svg.add(f'<g class="fade"{d}>{cell}</g>')

    svg.add(f'<line x1="{PAD}" y1="318" x2="{W - PAD}" y2="318" stroke="{t["rule"]}"/>')
    svg.add(f'<g class="fade"{delay(0.5)}>{svg.text("monoM", "KEY FIGURES", PAD, 346, 11, t["inkSoft"], tracking=0.18)}</g>')
    fcol = (W - 2 * PAD) / 4
    for i, (value, lab, sub) in enumerate(figs):
        x = PAD + i * fcol
        sub_size = 12.0
        sw = F["sans"].width(sub, sub_size)
        if sw > fcol - 16:
            sub_size = sub_size * (fcol - 16) / sw
        svg.add(f'<g class="up"{delay(0.7 + 0.12 * i)}>'
                f'{svg.text("serif", value, x - 2, 414, 58, t["ink"])}'
                f'{svg.text("sansM", lab, x, 442, 13, t["ink"])}'
                f'{svg.text("sans", sub, x, 461, sub_size, t["inkSoft"])}</g>')

    svg.add(f'<line x1="{PAD}" y1="490" x2="{W - PAD}" y2="490" stroke="{t["rule"]}"/>')
    svg.add(f'<g class="fade"{delay(1.1)}>{svg.text("monoM", "LETTER TO SHAREHOLDERS", PAD, 518, 11, t["inkSoft"], tracking=0.18)}</g>')
    body = "".join(svg.text("serif", ln, PAD, y_letter + 30 * k, 21, t["ink"]) for k, ln in enumerate(lines))
    svg.add(f'<g class="fade"{delay(1.2)}>{body}</g>')
    svg.add(f'<g class="fade"{delay(1.5)}>{svg.text("serifI", profile["name"], PAD, y_sig, 28, t["ink"])}'
            f'{svg.text("sans", profile["title"], PAD, y_sig + 22, 13, t["inkSoft"])}</g>')
    svg.add(f'<line x1="{PAD}" y1="{fmt(y_fine_rule)}" x2="{W - PAD}" y2="{fmt(y_fine_rule)}" stroke="{t["rule"]}"/>')
    svg.add(svg.text("sans", "Figures update weekly from GitHub. Unaudited.", PAD, y_fine_rule + 28, 12, t["inkSoft"]))
    svg.add(svg.text("monoM", data["fy_label"], W - PAD, y_fine_rule + 28, 11, t["inkSoft"], anchor="end", tracking=0.12))
    return svg


# ---------------------------------------------------------------- README

def picture(name: str, alt: str, link: str | None = None) -> str:
    img = (f'<picture>\n  <source media="(prefers-color-scheme: dark)" srcset="assets/{name}-dark.svg">\n'
           f'  <img alt="{esc(alt)}" src="assets/{name}-light.svg" width="100%">\n</picture>')
    return f'<a href="{link}">\n{img}\n</a>' if link else img


def readme(profile: dict, data: dict, labels: dict) -> str:
    rows = ["| Shipped | Build | What it is |", "|---|---|---|"]
    for b in reversed(data["builds"]):
        stack = " · ".join(p for p in [b["platform"], b["language"]] if p)
        extra = [stack] + ([f"[live demo]({b['demo']})"] if b["demo"] else [])
        name = f"**[{b['name']}]({b['url']})**<br><sub>{' · '.join(extra)}</sub>"
        rows.append(f"| {b['shipped']:%b}&nbsp;{b['shipped']:%Y} | {name} | {b['blurb']} |")
    links = " · ".join(f"[{t}]({u})" for t, u in profile["links"])
    return "\n".join([
        picture("thesis", labels["thesis"], profile.get("header_link")),
        "",
        profile["intro"],
        "",
        links,
        "",
        "<br>",
        "",
        picture("buildlog", labels["buildlog"]),
        "",
        *rows,
        "",
        "<br>",
        "",
        picture("report", labels["report"]),
        "",
        "<sub>These pictures are drawn by [render.py](render.py) from this account's public repos and "
        "redrawn every Monday by a GitHub Action. Type: Instrument Serif, Inter and JetBrains Mono, "
        "under the SIL Open Font License.</sub>",
        "",
    ])


def main():
    profile = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
    today = dt.date.fromisoformat(os.environ["PROFILE_DATE"]) if os.environ.get("PROFILE_DATE") else dt.date.today()
    data = load(profile, today)
    ASSETS.mkdir(exist_ok=True)
    labels = {}
    for theme, t in THEMES.items():
        for name, svg in (("thesis", thesis(profile, t)),
                          ("buildlog", buildlog(profile, data, t)),
                          ("report", report(profile, data, t))):
            (ASSETS / f"{name}-{theme}.svg").write_text(svg.render(BASE_CSS), encoding="utf-8", newline="\n")
            labels[name] = svg.label
    (ROOT / "README.md").write_text(readme(profile, data, labels), encoding="utf-8", newline="\n")
    n = len(data["builds"])
    msg = (f"Refresh profile: {n} build{'s' if n != 1 else ''} shipped, "
           f"{'annual' if data['fy_final'] else 'interim'} report for {MONTH_NAMES[today.month - 1]} {today.year}")
    (ROOT / ".commit-message").write_text(msg + "\n", encoding="utf-8", newline="\n")
    print(msg)


if __name__ == "__main__":
    main()
