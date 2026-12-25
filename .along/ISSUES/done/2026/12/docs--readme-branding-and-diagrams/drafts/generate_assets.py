#!/usr/bin/env python3
"""Generate the Along brand assets and diagrams as static SVG files.

Usage: python generate_assets.py <repo_root>

Writes `docs/assets/brand/` (emblem, lockups, banners, social preview source) and
`docs/assets/diagrams/` (structure, process-human, process-daemon; dark and light).
Every file is plain SVG: no web fonts, no icon CDN. Text uses the system UI font stack;
the wordmark and the icons are drawn as paths. [docs--readme-branding-and-diagrams]
"""

from __future__ import annotations

import os
import sys
from typing import Dict, List, Sequence, Tuple
from xml.sax.saxutils import escape

FONT = "'Segoe UI', system-ui, -apple-system, 'Helvetica Neue', Arial, sans-serif"
MONO = "ui-monospace, 'Cascadia Mono', Consolas, monospace"

TEAL, CYAN, GOLD, VIOLET, NAVY, PAPER = "#1FB7A6", "#2EC5E8", "#F2B33D", "#8B7CF6", "#0E1621", "#F4F7FA"

THEMES: Dict[str, Dict[str, str]] = {
    "dark": {
        "bg": NAVY, "border": "#233041", "text": "#E6EDF3", "muted": "#8B98A8", "arrow": "#6B7A8C",
        "grid": "#FFFFFF", "grid_op": "0.045", "word": PAPER, "tagline": "#A9B8C8",
        "human_fill": "#2A2414", "human_stroke": GOLD, "human_text": "#F8D58A",
        "agent_fill": "#0F2A2B", "agent_stroke": TEAL, "agent_text": "#7FE3D6",
        "state_fill": "#1E1B3A", "state_stroke": VIOLET, "state_text": "#C9C1FF",
        "neutral_fill": "#16202D", "neutral_stroke": "#3A4757", "neutral_text": "#E6EDF3",
        "no_stroke": "#E5787B", "no_text": "#F2A0A2", "repo_stroke": "#56657A",
        "chip_fill": "#1B2735", "chip_stroke": "#33404F", "chip_text": "#C3CFDB",
    },
    "light": {
        "bg": "#FFFFFF", "border": "#E1E6EB", "text": "#1F2933", "muted": "#5B6775", "arrow": "#8795A3",
        "grid": NAVY, "grid_op": "0.05", "word": NAVY, "tagline": "#4A5866",
        "human_fill": "#FDF3E0", "human_stroke": "#C98A12", "human_text": "#6B4504",
        "agent_fill": "#E3F6F3", "agent_stroke": "#138A7D", "agent_text": "#0B4F47",
        "state_fill": "#EFEDFE", "state_stroke": "#6A5AE0", "state_text": "#352A8C",
        "neutral_fill": "#FFFFFF", "neutral_stroke": "#C5CDD6", "neutral_text": "#1F2933",
        "no_stroke": "#D64545", "no_text": "#9B2C2C", "repo_stroke": "#9AA6B2",
        "chip_fill": "#F4F6F8", "chip_stroke": "#D5DCE3", "chip_text": "#3E4A57",
    },
}

# 24x24 stroke icons, drawn for this project (no third-party icon set).
ICONS: Dict[str, str] = {
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21v-1a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v1"/>',
    "robot": '<rect x="5" y="8" width="14" height="11" rx="2"/><path d="M12 4.5V8M3 12.5v3M21 12.5v3M9.5 16h5"/>'
             '<circle cx="12" cy="3.5" r="1"/><circle cx="9.5" cy="12.5" r="1"/><circle cx="14.5" cy="12.5" r="1"/>',
    "server": '<rect x="4" y="4" width="16" height="7" rx="2"/><rect x="4" y="13" width="16" height="7" rx="2"/>'
              '<path d="M8 7.5h.01M8 16.5h.01"/>',
    "shield": '<path d="M12 3l7 3v5c0 4.5-3 8.5-7 10-4-1.5-7-5.5-7-10V6z"/><rect x="9.5" y="11" width="5" height="4" rx="1"/>'
              '<path d="M10.5 11V9.5a1.5 1.5 0 0 1 3 0V11"/>',
    "branch": '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="8" r="2"/>'
              '<path d="M6 7v10M18 10c0 4-5 4-11 7.5"/>',
    "books": '<path d="M4 19V5a1 1 0 0 1 1-1h4v16H5a1 1 0 0 1-1-1zM9 4h4v16H9M14.5 5.2l3.8-1 3 14.6-3.8 1z"/>',
    "list": '<path d="M4 6l1.5 1.5L8 5M4 12l1.5 1.5L8 11M4 18l1.5 1.5L8 17M11 6.5h9M11 12.5h9M11 18.5h9"/>',
    "graph": '<circle cx="12" cy="12" r="2.2"/><circle cx="5" cy="5" r="2"/><circle cx="19" cy="5" r="2"/>'
             '<circle cx="5" cy="19" r="2"/><circle cx="19" cy="19" r="2"/>'
             '<path d="M10.4 10.4L6.4 6.4M13.6 10.4l4-4M10.4 13.6l-4 4M13.6 13.6l4 4"/>',
    "history": '<path d="M3.5 12a8.5 8.5 0 1 0 2.5-6M3 4v4h4M12 8v4l3 2"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5.5 5.5"/>',
    "flask": '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3M7.5 15h9"/>',
    "users": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20v-.5A5.5 5.5 0 0 1 8 14h2a5.5 5.5 0 0 1 5.5 5.5v.5'
             'M16 4.5a3.5 3.5 0 0 1 0 7M18 14a5 5 0 0 1 3.5 5v1"/>',
    "dashboard": '<rect x="3" y="3" width="8" height="9" rx="1.5"/><rect x="13" y="3" width="8" height="5" rx="1.5"/>'
                 '<rect x="3" y="14" width="8" height="7" rx="1.5"/><rect x="13" y="10" width="8" height="11" rx="1.5"/>',
    "browser": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M6.5 6.5h.01M9 6.5h.01"/>',
    "rocket": '<path d="M5 15c-1.5 1-2 4-2 6 2 0 5-.5 6-2M9 15l-3-3c1.5-4.5 5-8.5 12-9-.5 7-4.5 10.5-9 12z"/>'
              '<circle cx="14.5" cy="9.5" r="1.5"/>',
    "sliders": '<path d="M6 4v8M6 16v4M12 4v2M12 10v10M18 4v11M18 19v1"/><circle cx="6" cy="14" r="2"/>'
               '<circle cx="12" cy="8" r="2"/><circle cx="18" cy="17" r="2"/>',
    "binoculars": '<circle cx="7" cy="16" r="3.5"/><circle cx="17" cy="16" r="3.5"/>'
                  '<path d="M10.5 16h3M4.5 13.5L7 5h3l.5 8M19.5 13.5L17 5h-3l-.5 8"/>',
    "compass": '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5l-2 5-5 2 2-5z"/>',
    "code": '<path d="M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16"/>',
    "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
    "archive": '<rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v10a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8M10 12h4"/>',
    "stack": '<path d="M12 3l9 4.5-9 4.5-9-4.5zM3 12l9 4.5 9-4.5M3 16.5L12 21l9-4.5"/>',
    "cpu": '<rect x="6" y="6" width="12" height="12" rx="1.5"/><rect x="9.5" y="9.5" width="5" height="5"/>'
           '<path d="M9 3v3M15 3v3M9 18v3M15 18v3M3 9h3M3 15h3M18 9h3M18 15h3"/>',
    "ban": '<circle cx="12" cy="12" r="8.5"/><path d="M6 6l12 12"/>',
    "check": '<circle cx="12" cy="12" r="9"/><path d="M8 12.5l2.5 2.5L16 9.5"/>',
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h6"/>',
    "commit": '<circle cx="12" cy="12" r="3.5"/><path d="M3 12h5.5M15.5 12H21"/>',
    "play": '<path d="M8 5v14l11-7z"/>',
    "merge": '<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="12" r="2"/>'
             '<path d="M6 7v10M6 7c0 3 4 5 10 5"/>',
    "folders": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "package": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9zM4 7.5l8 4.5 8-4.5M12 12v9"/>',
    "tag": '<path d="M3 12V4a1 1 0 0 1 1-1h8l9 9-9 9z"/><circle cx="7.5" cy="7.5" r="1.5"/>',
    "question": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17h.01"/>',
}


def icon(name: str, x: float, y: float, size: float, color: str, width: float = 1.8) -> str:
    s = size / 24.0
    return (f'<g transform="translate({x:.1f} {y:.1f}) scale({s:.4f})" fill="none" stroke="{color}" '
            f'stroke-width="{width / s * s:.2f}" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</g>')


_NARROW = set("iljtfr.,:;'!|() /-")
_WIDE = set("mwMW")


def text_w(text: str, size: float, bold: bool = False) -> float:
    """Approximate rendered width for the system UI sans (Segoe UI metrics)."""
    em = 0.0
    for ch in text:
        if ch in _WIDE:
            em += 0.82
        elif ch in _NARROW:
            em += 0.3
        elif ch.isupper():
            em += 0.62
        else:
            em += 0.52
    return em * size * (1.06 if bold else 1.0)


def wrap(text: str, width: float, size: float) -> List[str]:
    lines: List[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and text_w(trial, size) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines


def txt(x: float, y: float, s: str, size: float, color: str, weight: int = 400, anchor: str = "start",
        family: str = FONT, opacity: str = "") -> str:
    op = f' opacity="{opacity}"' if opacity else ""
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-family="{family}" font-size="{size}" font-weight="{weight}" '
            f'fill="{color}" text-anchor="{anchor}"{op}>{escape(s)}</text>')


def rect(x: float, y: float, w: float, h: float, fill: str, stroke: str, rx: float = 10, dash: str = "",
         sw: float = 1.2) -> str:
    d = f' stroke-dasharray="{dash}"' if dash else ""
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{sw}"{d}/>')


def svg(w: int, h: int, body: str, title: str, desc: str = "") -> str:
    d = f"<desc>{escape(desc)}</desc>" if desc else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{escape(title)}"><title>{escape(title)}</title>{d}{body}</svg>\n')


# ---------------------------------------------------------------- emblem and wordmark

def emblem(x: float, y: float, scale: float, apex_fill: str = PAPER, apex_stroke: str = NAVY) -> str:
    """The D1 mark in its 120x120 box: dotted gold milestones up the left leg, solid teal right leg."""
    return (f'<g transform="translate({x:.1f} {y:.1f}) scale({scale:.4f})">'
            f'<path d="M24 102 L60 16" stroke="{CYAN}" stroke-width="4" stroke-dasharray="2 9" stroke-linecap="round" fill="none"/>'
            f'<path d="M60 16 L96 104" stroke="{TEAL}" stroke-width="15" stroke-linecap="round" fill="none"/>'
            f'<circle cx="24" cy="102" r="7" fill="{GOLD}"/><circle cx="36" cy="73" r="7" fill="{GOLD}"/>'
            f'<circle cx="48" cy="45" r="7" fill="{GOLD}"/>'
            f'<circle cx="60" cy="16" r="8" fill="{apex_fill}" stroke="{apex_stroke}" stroke-width="1.5"/></g>')


def wordmark(x: float, base: float, scale: float, color: str) -> str:
    """`along` in a bold rounded geometric sans, drawn as strokes (x-height 57, width 289)."""
    b = 0.0
    d = (f"M50.5 {b - 50.5}V{b - 6.5}"                                   # a stem
         f"M75.5 {b - 78}V{b - 6.5}"                                     # l
         f"M169.5 {b - 50.5}V{b - 6.5}M169.5 {b - 28.5}A22 22 0 0 1 213.5 {b - 28.5}V{b - 6.5}"  # n
         f"M282.5 {b - 50.5}V{b + 10}A22 22 0 0 1 244 {b + 26}")       # g stem and hook
    circles = "".join(f'<circle cx="{cx}" cy="{b - 28.5}" r="22"/>' for cx in (28.5, 122.5, 260.5))
    return (f'<g transform="translate({x:.1f} {base:.1f}) scale({scale:.4f})" fill="none" stroke="{color}" '
            f'stroke-width="13" stroke-linecap="round" stroke-linejoin="round"><path d="{d}"/>{circles}</g>')


LOCKUP_W, LOCKUP_H = 440, 132


def lockup(x: float, y: float, scale: float, word_color: str) -> str:
    return (f'<g transform="translate({x:.1f} {y:.1f}) scale({scale:.4f})">'
            f'{emblem(0, 6, 1.0)}{wordmark(140, 88, 1.0, word_color)}</g>')


def grid(w: int, h: int, t: Dict[str, str], step: int = 40) -> str:
    lines = "".join(f'<path d="M{gx} 0V{h}"/>' for gx in range(step, w, step))
    lines += "".join(f'<path d="M0 {gy}H{w}"/>' for gy in range(step, h, step))
    return f'<g stroke="{t["grid"]}" stroke-opacity="{t["grid_op"]}" stroke-width="1">{lines}</g>'


TAGLINE = "Shared state and guardrails for every coding agent, in your Git repository"


def banner(theme: str) -> str:
    t = THEMES[theme]
    w, h = 1200, 360
    sc = 1.3
    lx = (w - LOCKUP_W * sc) / 2
    body = (f'<defs><clipPath id="bn"><rect width="{w}" height="{h}" rx="24"/></clipPath></defs>'
            f'<g clip-path="url(#bn)"><rect width="{w}" height="{h}" fill="{t["bg"]}"/>{grid(w, h, t)}</g>'
            f'<rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="24" fill="none" stroke="{t["border"]}"/>'
            f'{lockup(lx, 52, sc, t["word"])}'
            f'{txt(w / 2, 282, TAGLINE, 26, t["tagline"], 500, "middle")}')
    return svg(w, h, body, "Along", TAGLINE)


def social_preview() -> str:
    t = THEMES["dark"]
    w, h = 1280, 640
    sc = 1.6
    lx = (w - LOCKUP_W * sc) / 2
    body = (f'<rect width="{w}" height="{h}" fill="{t["bg"]}"/>{grid(w, h, t)}'
            f'{lockup(lx, 140, sc, t["word"])}'
            f'{txt(w / 2, 420, TAGLINE, 30, t["tagline"], 500, "middle")}'
            f'{txt(w / 2, 560, "github.com/actdim/along", 22, t["muted"], 500, "middle")}')
    return svg(w, h, body, "Along", TAGLINE)


def brand_files() -> Dict[str, str]:
    mark = svg(120, 120, emblem(0, 0, 1.0), "Along emblem")
    mono = svg(120, 120,
               '<g fill="none" stroke="currentColor" stroke-linecap="round">'
               '<path d="M24 102 L60 16" stroke-width="4" stroke-dasharray="2 9"/>'
               '<path d="M60 16 L96 104" stroke-width="15"/>'
               '<circle cx="60" cy="16" r="7" stroke-width="3"/></g>'
               '<g fill="currentColor"><circle cx="24" cy="102" r="7"/><circle cx="36" cy="73" r="7"/>'
               '<circle cx="48" cy="45" r="7"/></g>', "Along emblem")
    # Favicon: the viewBox hugs the ink and strokes are heavier, so 16 px keeps three shapes.
    fav = ('<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="6 2 112 112" role="img" '
           'aria-label="Along"><title>Along</title>'
           f'<path d="M62 20 L98 96" stroke="{TEAL}" stroke-width="28" stroke-linecap="round" fill="none"/>'
           f'<circle cx="24" cy="96" r="16" fill="{GOLD}"/><circle cx="43" cy="58" r="16" fill="{GOLD}"/>'
           f'<circle cx="62" cy="20" r="16" fill="{PAPER}" stroke="{NAVY}" stroke-width="4"/></svg>\n')
    out = {
        "along-mark.svg": mark,
        "along-mark-mono.svg": mono,
        "favicon.svg": fav,
        "banner-dark.svg": banner("dark"),
        "banner-light.svg": banner("light"),
        "social-preview.svg": social_preview(),
    }
    for theme in ("dark", "light"):
        out[f"along-lockup-{theme}.svg"] = svg(LOCKUP_W, LOCKUP_H, lockup(0, 0, 1.0, THEMES[theme]["word"]), "Along")
    return out


# ---------------------------------------------------------------- diagram helpers

KIND = ("human", "agent", "state", "neutral")


def frame(w: int, h: int, t: Dict[str, str]) -> str:
    return rect(0.5, 0.5, w - 1, h - 1, t["bg"], t["border"], rx=16, sw=1)


def node(t: Dict[str, str], kind: str, x: float, y: float, w: float, h: float, ic: str, label: str,
         sub: Sequence[str] = ()) -> str:
    fill, stroke, color = t[f"{kind}_fill"], t[f"{kind}_stroke"], t[f"{kind}_text"]
    out = rect(x, y, w, h, fill, stroke, rx=10)
    tw = 18 + 7 + text_w(label, 13, True)
    cx = x + w / 2
    if sub:
        top = y + h / 2 - (18 + 15 * len(sub)) / 2 + 13
    else:
        top = y + h / 2 + 4.5
    sx = cx - tw / 2
    out += icon(ic, sx, top - 14, 18, color) + txt(sx + 25, top, label, 13, color, 600)
    for i, line in enumerate(sub):
        out += txt(cx, top + 19 + i * 15, line, 11.5, color, 400, "middle", opacity="0.85")
    return out


def arrows(t: Dict[str, str], mid: str, paths: Sequence[Tuple[str, bool]], dashed: Sequence[str] = ()) -> str:
    c = t["arrow"]
    out = (f'<defs><marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" '
           f'orient="auto-start-reverse"><path d="M1 1 L9 5 L1 9" fill="none" stroke="{c}" stroke-width="1.5"/>'
           f'</marker></defs><g fill="none" stroke="{c}" stroke-width="1.3">')
    for d, both in paths:
        start = f' marker-start="url(#{mid})"' if both else ""
        out += f'<path d="{d}" marker-end="url(#{mid})"{start}/>'
    for d in dashed:
        out += f'<path d="{d}" stroke-dasharray="4 4" marker-end="url(#{mid})"/>'
    return out + "</g>"


def labels(t: Dict[str, str], items: Sequence[Tuple[str, float, float, str]]) -> str:
    return "".join(txt(x, y, s, 12, t["muted"], 400, a) for s, x, y, a in items)


def offset_path(d: str, dx: float, dy: float) -> str:
    """Shift an absolute M/L path (pairs of numbers) by (dx, dy)."""
    out: List[str] = []
    nums: List[str] = []
    for token in d.replace("M", " M ").replace("L", " L ").split():
        if token in ("M", "L"):
            out.append(token)
        else:
            nums.append(token)
            if len(nums) == 2:
                out.append(f"{float(nums[0]) + dx:g} {float(nums[1]) + dy:g}")
                nums = []
    return " ".join(out)


# ---------------------------------------------------------------- structure diagram

def chips(t: Dict[str, str], x: float, y: float, width: float, items: Sequence[Tuple[str, str]],
          accent: str = "", size: float = 12) -> Tuple[str, float]:
    out, cx, cy = "", x, y
    for label, ic in items:
        w = text_w(label, size) + 20 + (18 if ic else 0)
        if cx + w > x + width and cx > x:
            cx, cy = x, cy + 28
        stroke = t["agent_stroke"] if label == accent else t["chip_stroke"]
        color = t["agent_text"] if label == accent else t["chip_text"]
        out += rect(cx, cy, w, 22, t["chip_fill"], stroke, rx=11, sw=1)
        tx = cx + 10
        if ic:
            out += icon(ic, tx, cy + 4, 14, color, 2)
            tx += 18
        out += txt(tx, cy + 15.5, label, size, color)
        cx += w + 8
    return out, cy + 22


def block(t: Dict[str, str], kind: str, x: float, y: float, w: float, h: float, ic: str, title: str,
          tag: str, body: str, dash: str = "") -> str:
    fill, stroke, color = t[f"{kind}_fill"], t[f"{kind}_stroke"], t[f"{kind}_text"]
    out = rect(x, y, w, h, fill, stroke, rx=12, dash=dash)
    out += icon(ic, x + 14, y + 12, 18, color) + txt(x + 39, y + 26, title, 14, color, 600)
    if tag:
        out += txt(x + 39 + text_w(title, 14, True) + 8, y + 26, tag, 11.5, color, 400, family=MONO, opacity="0.8")
    for i, line in enumerate(wrap(body, w - 28, 12)):
        out += txt(x + 14, y + 48 + i * 16, line, 12, t["text"] if kind == "neutral" else color, 400,
                   opacity="" if kind == "neutral" else "0.92")
    return out


def structure(theme: str) -> str:
    t = THEMES[theme]
    W, H = 1000, 724
    o = frame(W, H, t)
    # Row A: runtimes and daemon
    o += block(t, "neutral", 24, 24, 430, 124, "robot", "Agent runtime", "",
               "Any harness: Along does not ship its own.")
    c, _ = chips(t, 38, 80, 402, [("Claude Code", ""), ("Codex", ""), ("Cursor", ""), ("Antigravity", ""),
                                   ("OpenCode", ""), ("DeepSeek", ""), ("Pi", ""), ("Local LLM", "cpu")],
                 accent="Local LLM")
    o += c
    o += block(t, "neutral", 470, 24, 298, 124, "server", "Daemon", "preview",
               "Runs issues headless in worktrees. Named profiles route each role to a runtime and model, "
               "local ones included. Driven from Telegram or the Dashboard.")
    # Row B: gates
    o += block(t, "agent", 24, 164, 744, 80, "shield", "Gates", "runtime hooks, git hooks, CI",
               "An agent can ignore an instruction, not a hook. No issue and approved plan, no edits. "
               "A denied step is reported to you, never dropped.")
    # Row C: the repository
    ry = 260
    o += rect(24, ry, 744, 222, "none", t["repo_stroke"], rx=14, dash="6 5", sw=1.5)
    o += icon("branch", 38, ry + 12, 18, t["text"]) + txt(63, ry + 26, "Git repository: the single source of truth",
                                                          14, t["text"], 600)
    cells = [
        ("state", "books", "Knowledge base", "docs/",
         "One wiki for humans and agents: DITA topics, progressive disclosure, checked against the code."),
        ("state", "list", "Project state", ".along/",
         "Issues, decisions, milestones and sessions as structured files, not a vector store."),
        ("agent", "graph", "Code graph", "",
         "Blast radius: which modules, tests and docs a change touches."),
    ]
    for i, (kind, ic, title, tag, body) in enumerate(cells):
        o += block(t, kind, 38 + i * 242, ry + 42, 230, 118, ic, title, tag, body)
    o += rect(38, ry + 172, 716, 36, t["chip_fill"], t["chip_stroke"], rx=10, sw=1)
    o += icon("history", 50, ry + 181, 18, t["text"]) + txt(75, ry + 195, "Git history", 12.5, t["text"], 600)
    o += txt(75 + text_w("Git history", 12.5, True) + 8, ry + 195,
             "every state change is a commit: who, when, why. Reviewable and revertible.", 12, t["muted"])
    # Row D: tools
    tools = [("search", "KB search", "TF-IDF snippets instead of whole files."),
             ("flask", "Verification", "Tests plus WebDev: plain-language checks become browser scenarios."),
             ("users", "Agent team", "Scout, architect, implementer and reviewer roles.")]
    for i, (ic, title, body) in enumerate(tools):
        o += block(t, "neutral", 24 + i * 252, 498, 240, 80, ic, title, "", body)
    # Row E: capability chips
    c, bottom = chips(t, 24, 594, 744, [("Parallel branches, no merge conflicts", "merge"),
                                         ("Subprojects and monorepos", "folders"),
                                         ("Agent docs from dependencies", "package"),
                                         ("Releases with rollback", "tag")])
    o += c
    # Row F: what Along does not need
    ny = bottom + 16
    for i, label in enumerate(("No vector database", "No external services", "No hidden state, no silent drift")):
        x = 24 + i * 252
        o += rect(x, ny, 240, 36, "none", t["no_stroke"], rx=10, dash="4 4", sw=1.2)
        o += icon("ban", x + 12, ny + 9, 18, t["no_text"]) + txt(x + 38, ny + 23, label, 12.5, t["no_text"], 500)
    # Human panel
    hx, hw = 784, 192

    def panel(kind: str, y: float, h: float, ic: str, title: str, items: Sequence[Tuple[str, str, str]]) -> str:
        fill, stroke, color = t[f"{kind}_fill"], t[f"{kind}_stroke"], t[f"{kind}_text"]
        p = rect(hx, y, hw, h, fill, stroke, rx=12)
        p += icon(ic, hx + 14, y + 12, 18, color) + txt(hx + 39, y + 26, title, 14, color, 600)
        iy = y + 50
        for iic, head, sub in items:
            p += icon(iic, hx + 14, iy - 12, 16, color) + txt(hx + 38, iy, head, 12.5, color, 600)
            for j, line in enumerate(wrap(sub, hw - 52, 11.5)):
                p += txt(hx + 38, iy + 16 + j * 14, line, 11.5, t["text"] if kind == "neutral" else color,
                         opacity="0.8")
            iy += 22 + 14 * len(wrap(sub, hw - 52, 11.5)) + 12
        return p

    o += panel("human", 24, 300, "user", "Human", [
        ("check", "Approves the plan", "No source edit before a yes."),
        ("file", "Reads the same docs", "docs/ is the agents' wiki too."),
        ("history", "Reviews the history", "Every state change is a commit."),
        ("question", "Answers questions", "A blocked step waits for you."),
    ])
    o += panel("neutral", 340, 232, "dashboard", "Dashboard", [
        ("graph", "Status and issue graph", "Issues, milestones, dependencies."),
        ("play", "Starts daemon runs", "With live stage events."),
        ("search", "Searches the KB", "The same index the agents use."),
    ])
    ly = 594
    o += txt(hx, ly + 12, "Colors", 12, t["muted"], 600)
    for i, (kind, label) in enumerate((("human", "human decision"), ("agent", "agent and gates"),
                                       ("state", "repository state and docs"))):
        o += rect(hx, ly + 24 + i * 24, 14, 14, t[f"{kind}_fill"], t[f"{kind}_stroke"], rx=4, sw=1.2)
        o += txt(hx + 22, ly + 35 + i * 24, label, 12, t["muted"])
    H = max(H, int(ny + 36 + 24))
    return svg(W, H, o.replace(f'height="{723:.1f}"', f'height="{H - 1:.1f}"', 1),
               "Along structure: agent runtimes and the daemon work through gates on one Git repository",
               "Agent runtime and Daemon on top; Gates; the Git repository with Knowledge base, Project state, "
               "Code graph and Git history; KB search, Verification, Agent team; the Human and the Dashboard.")


# ---------------------------------------------------------------- process diagrams

def process_human(theme: str) -> str:
    t = THEMES[theme]
    dx, dy = 20, 20
    W, H = 720, 612
    o = frame(W, H, t)
    paths = ["M90 148 L90 62 L266 62", "M345 86 L345 146", "M268 166 L164 166", "M162 192 L266 192",
             "M422 172 L516 172", "M590 148 L590 88", "M422 196 L470 196 L470 282 L516 282",
             "M345 212 L345 256", "M345 306 L345 366", "M268 392 L240 392 L240 202 L266 202",
             "M345 416 L345 476", "M422 502 L516 502", "M590 416 L590 476", "M90 212 L90 366",
             "M345 526 L345 552 L670 552 L670 18 L345 18 L345 36", "M590 18 L590 36"]
    both = {"M422 392 L516 392"}
    o += arrows(t, f"ah-{theme}", [(offset_path(p, dx, dy), False) for p in paths] +
                [(offset_path(p, dx, dy), True) for p in both])
    lab = [("opens issue", 178, 54, "start"), ("session start", 353, 120, "start"), ("plan", 190, 158, "middle"),
           ("approve", 200, 210, "middle"), ("search", 469, 164, "middle"), ("blast radius", 478, 240, "start"),
           ("edit", 353, 238, "start"), ("allowed", 353, 340, "start"), ("denied", 246, 300, "start"),
           ("scenario", 469, 384, "middle"), ("commit", 353, 450, "start"), ("push", 469, 494, "middle"),
           ("tests and gates", 598, 450, "start"), ("tracks", 98, 292, "start"),
           ("wrap: state and docs updated", 500, 546, "middle"), ("next session starts here", 460, 12, "middle")]
    o += labels(t, [(s, x + dx, y + dy, a) for s, x, y, a in lab])
    nodes = [("human", 20, 150, 140, 60, "user", "Human"), ("neutral", 20, 370, 140, 44, "dashboard", "Dashboard"),
             ("state", 270, 40, 150, 44, "list", "Project state"), ("agent", 270, 150, 150, 60, "robot", "Agent runtime"),
             ("agent", 270, 260, 150, 44, "shield", "Gates"), ("agent", 270, 370, 150, 44, "flask", "Verification"),
             ("state", 270, 480, 150, 44, "history", "Git history"), ("state", 520, 40, 140, 44, "books", "Knowledge base"),
             ("neutral", 520, 150, 140, 44, "search", "KB search"), ("neutral", 520, 260, 140, 44, "graph", "Code graph"),
             ("agent", 520, 370, 140, 44, "browser", "WebDev"), ("neutral", 520, 480, 140, 44, "rocket", "CI pipeline")]
    for kind, x, y, w, h, ic, label in nodes:
        o += node(t, kind, x + dx, y + dy, w, h, ic, label)
    return svg(W, H, o, "Along process with a human in the loop",
               "The human opens an issue and approves the plan; the agent searches the knowledge base and the "
               "code graph, edits through the gates, verifies with tests and WebDev, commits, and wrap updates "
               "the project state and docs for the next session.")


def process_daemon(theme: str) -> str:
    t = THEMES[theme]
    dx, dy = 20, 84
    W, H = 720, 744
    o = frame(W, H, t)
    o += txt(24, 38, "Autonomous mode (preview)", 17, t["text"], 600)
    o += txt(24, 60, "The daemon runs an issue end to end; the operator answers questions and approves when asked.",
             12.5, t["muted"])
    paths = ["M162 62 L266 62", "M422 62 L516 62", "M422 78 L470 78 L470 152 L516 152", "M590 176 L590 216",
             "M345 86 L345 126", "M345 176 L345 216", "M345 266 L345 306", "M345 356 L345 396",
             "M345 446 L345 486", "M268 512 L240 512 L240 436 L266 436", "M345 536 L345 576",
             "M268 332 L90 332 L90 88", "M268 410 L130 410 L130 88", "M268 602 L50 602 L50 88",
             "M422 602 L670 602 L670 62 L664 62"]
    o += arrows(t, f"ad-{theme}", [(offset_path(p, dx, dy), False) for p in paths] +
                [(offset_path("M422 512 L516 512", dx, dy), True)],
                dashed=[offset_path("M518 262 L426 244", dx, dy)])
    lab = [("run, answers", 214, 54, "middle"), ("reads issue", 469, 54, "middle"), ("profile", 478, 116, "start"),
           ("routes roles", 598, 202, "start"), ("claim", 353, 110, "start"), ("start", 353, 200, "start"),
           ("runs each role", 436, 278, "start"), ("research", 353, 290, "start"), ("plan", 353, 380, "start"),
           ("step done", 353, 470, "start"), ("fail", 246, 480, "start"), ("tests, WebDev", 469, 504, "middle"),
           ("all steps pass", 353, 560, "start"), ("approve or auto", 178, 324, "middle"),
           ("question", 200, 402, "middle"), ("report", 160, 594, "middle"), ("results and history", 540, 594, "middle")]
    o += labels(t, [(s, x + dx, y + dy, a) for s, x, y, a in lab])
    nodes = [("human", 20, 40, 140, 46, "user", "Operator", ()), ("agent", 270, 40, 150, 46, "server", "Daemon", ()),
             ("state", 520, 40, 140, 46, "list", "Project state", ()),
             ("neutral", 270, 130, 150, 46, "branch", "Worktree", ()),
             ("neutral", 520, 130, 140, 46, "sliders", "Profile", ()),
             ("agent", 270, 220, 150, 46, "binoculars", "Scout", ()),
             ("neutral", 520, 220, 140, 84, "stack", "Runtimes", ("Claude Code, Codex", "OpenCode, Pi", "Local LLM")),
             ("agent", 270, 310, 150, 46, "compass", "Architect", ()),
             ("agent", 270, 400, 150, 46, "code", "Implementer", ()),
             ("agent", 270, 490, 150, 46, "eye", "Reviewer", ()),
             ("agent", 520, 490, 140, 46, "flask", "Verification", ()),
             ("state", 270, 580, 150, 46, "archive", "Wrap", ())]
    for kind, x, y, w, h, ic, label, sub in nodes:
        o += node(t, kind, x + dx, y + dy, w, h, ic, label, sub)
    return svg(W, H, o, "Along autonomous mode through the daemon (preview)",
               "The operator sends a run request; the daemon claims the issue in a worktree, a profile routes each "
               "role to a runtime, scout, architect, implementer and reviewer work in turn with verification, and "
               "wrap records results and history.")


def diagram_files() -> Dict[str, str]:
    out: Dict[str, str] = {}
    for theme in ("dark", "light"):
        out[f"structure-{theme}.svg"] = structure(theme)
        out[f"process-human-{theme}.svg"] = process_human(theme)
        out[f"process-daemon-{theme}.svg"] = process_daemon(theme)
    return out


def main(argv: Sequence[str]) -> int:
    if len(argv) != 2:
        print("usage: generate_assets.py <repo_root>", file=sys.stderr)
        return 2
    root = os.path.abspath(argv[1])
    for sub, files in (("brand", brand_files()), ("diagrams", diagram_files())):
        target = os.path.join(root, "docs", "assets", sub)
        os.makedirs(target, exist_ok=True)
        for name, content in files.items():
            with open(os.path.join(target, name), "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
            print(f"wrote docs/assets/{sub}/{name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
