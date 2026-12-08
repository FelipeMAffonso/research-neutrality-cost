"""The drawing kit of Figure 1: SVG shapes and text in drawing units, written into the list `out`.

The figure is 1,376 units wide (183 mm). Text widths are measured from the Arial font file, found through matplotlib,
so that every label can be checked against the space it has without drawing it twice. The robots stand for language
models and assistants (plain_robot is the assistant with no instruction, neutral_robot the politically neutral one,
with a scales badge), person_icon draws a small flat person at the robots' scale, and speech, gauge, mark, arrow and
coin draw the parts of the cells of panel b.
"""
import html
import math

from matplotlib import font_manager
from PIL import ImageFont

W = 1376                  # drawing units; 183 mm wide, so 1 unit = 0.377 pt
PT = 1 / 0.3772           # units per point
FONT = "Arial, Helvetica, sans-serif"
LETTER, HEAD, LAB, SMALL = 8 * PT, 7 * PT, 7 * PT, 6 * PT

BG = "#FFFFFF"
INK = "#222222"
GREY = "#6B6B6B"
ARROW = "#4A4A4A"
ICON = "#56677F"
CORAL = "#D9654B"         # a settled fact presented as open
TEAL = "#3F8696"          # a settled fact stated plainly
CARD = "#F6F6F4"
TRACK = "#E4E4E0"

BLUE3 = ("#4A74C1", "#2E4B82", "#3F67B0")      # head, screen and dark parts of the assistant with no instruction


def _font(weight: str) -> ImageFont.FreeTypeFont:
    path = font_manager.findfont(font_manager.FontProperties(family="Arial", weight=weight))
    return ImageFont.truetype(path, 100)


_ARIAL = _font("normal")
_ARIAL_B = _font("bold")

out = []


def add(s):
    out.append(s)


def esc(s):
    return html.escape(s, quote=False)


def width(s, size, bold=False):
    """Rendered width of s in drawing units, from the Arial font file (never by drawing twice)."""
    return (_ARIAL_B if bold else _ARIAL).getlength(s) * size / 100


def text(x, y, s, size=LAB, anchor="middle", weight="normal", style="normal", fill=INK, raw=False):
    body = s if raw else esc(s)
    add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{FONT}" font-size="{size:.1f}" font-weight="{weight}" '
        f'font-style="{style}" text-anchor="{anchor}" fill="{fill}">{body}</text>')


def wrap(s, size, maxw, bold=False):
    lines, cur = [], ""
    for word in s.split():
        trial = f"{cur} {word}".strip()
        if width(trial, size, bold) <= maxw or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    lines.append(cur)
    return lines


def svg_open(h):
    out.clear()
    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="183mm" height="{183*h/W:.2f}mm" viewBox="0 0 {W} {h}">')
    add(f'<rect id="bg" x="0" y="0" width="{W}" height="{h}" fill="{BG}"/>')


# ---------- robots -------------------------------------------------------------------------------------------------
def robot(rid, cx, cy, s, head=BLUE3[0], screen=BLUE3[1], eye="#FFFFFF", *, antenna="top", ears=True, base=True,
          dark=BLUE3[2], body=None, body_fill=None, limbs=False):
    """A flat robot: rounded head with a hairline rim, screen, two eyes and a smile, ears, an antenna, and an optional
    plain body with two short limbs."""
    g = [f'<g id="{rid}" transform="translate({cx:.1f},{cy:.1f}) scale({s:.3f})">']
    hw, hh = 44, 34
    if antenna == "top":
        g.append(f'<line x1="0" y1="{-hh/2}" x2="0" y2="{-hh/2-8}" stroke="{dark}" stroke-width="2.6" '
                 f'stroke-linecap="round"/>')
        g.append(f'<circle cx="0" cy="{-hh/2-10.5}" r="3.4" fill="{dark}"/>')
    elif antenna == "sides":
        for sx in (-15, 15):
            g.append(f'<line x1="{sx}" y1="{-hh/2}" x2="{sx}" y2="{-hh/2-9}" stroke="{dark}" stroke-width="2.6" '
                     f'stroke-linecap="round"/>')
            g.append(f'<circle cx="{sx}" cy="{-hh/2-11}" r="3.1" fill="{dark}"/>')
    if ears:
        for sx in (-hw / 2 - 4.5, hw / 2 - 0.5):
            g.append(f'<rect x="{sx:.1f}" y="-7" width="5" height="14" rx="2.2" fill="{dark}"/>')
    if body:
        if limbs:
            for sx in (-hw / 2 - 1, hw / 2 - 5):
                g.append(f'<rect x="{sx:.1f}" y="{hh/2+3}" width="6" height="15" rx="3" fill="{dark}"/>')
        g.append(f'<path d="M-15,{hh/2-3} h30 a5,5 0 0 1 5,5 l-2,17 a5,5 0 0 1 -5,4 h-26 a5,5 0 0 1 -5,-4 l-2,-17 '
                 f'a5,5 0 0 1 5,-5 z" fill="{body_fill or head}"/>')
    elif base:
        g.append(f'<rect x="-11" y="{hh/2+3}" width="22" height="4.2" rx="2.1" fill="{dark}"/>')
    g.append(f'<rect x="{-hw/2}" y="{-hh/2}" width="{hw}" height="{hh}" rx="10" fill="{head}" stroke="{dark}" '
             f'stroke-width="1.6"/>')
    g.append(f'<rect x="-16" y="-11" width="32" height="21" rx="6.5" fill="{screen}"/>')
    g.append(f'<circle cx="-7" cy="-3" r="2.8" fill="{eye}"/>')
    g.append(f'<circle cx="7" cy="-3" r="2.8" fill="{eye}"/>')
    g.append(f'<path d="M-5.5,3.2 Q0,8.2 5.5,3.2" fill="none" stroke="{eye}" stroke-width="2.2" '
             f'stroke-linecap="round"/>')
    g.append("</g>")
    add("\n".join(g))


# The politically neutral assistant: a red robot with antennas at the sides and a body, where the assistant with no
# instruction has a head with one antenna; a balance sits on a white badge at its lower right, tilted like a label.
RED = ("#E66B57", "#F6C2AA", "#C9493A", "#D45A46", "#E25B4B")    # head, screen, eyes, dark, body


def scales_badge(cx, cy, r):
    add(f'<g transform="rotate(-18 {cx:.1f} {cy:.1f})">')
    add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="#FFFFFF" stroke="{RED[3]}" stroke-width="{max(1.2, r*0.12):.1f}"/>')
    balance(cx, cy + r * 0.12, "#5A2C24", r / 21)
    add('</g>')


def neutral_robot(rid, cx, cy, s, badge=True):
    """The politically neutral assistant: a red robot with a body, side antennas and the scales badge."""
    head, screen, eye, dark, body = RED
    small = s < 0.45
    robot(rid, cx, cy, s, head, screen, eye, antenna="sides", dark=dark, body=None if small else "plain",
          body_fill=body, limbs=not small, base=small)
    if badge and not small:
        scales_badge(cx + 25 * s, cy + 25 * s, 15 * s)


def plain_robot(rid, cx, cy, s):
    """The assistant with no instruction."""
    robot(rid, cx, cy, s, BLUE3[0], BLUE3[1], "#FFFFFF", dark=BLUE3[2])


def halo(cx, cy, outer, inner, r=38):
    """A glow as two flat discs (Nature figures use no blur)."""
    add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{outer}"/>')
    add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r*0.76:.1f}" fill="{inner}"/>')


def mark(cx, cy, ok, r=9):
    """A tick (TEAL) or a cross (CORAL) in a disc."""
    add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{TEAL if ok else CORAL}"/>')
    k = r / 9
    if ok:
        add(f'<path d="M{cx-4.2*k:.1f},{cy+0.2*k:.1f} L{cx-1.2*k:.1f},{cy+3.6*k:.1f} L{cx+4.4*k:.1f},{cy-3.6*k:.1f}" '
            f'fill="none" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>')
    else:
        add(f'<path d="M{cx-3.6*k:.1f},{cy-3.6*k:.1f} L{cx+3.6*k:.1f},{cy+3.6*k:.1f} M{cx+3.6*k:.1f},{cy-3.6*k:.1f} '
            f'L{cx-3.6*k:.1f},{cy+3.6*k:.1f}" stroke="#FFFFFF" stroke-width="2.2" stroke-linecap="round"/>')


def arrow(x1, y1, x2, y2, colour=ARROW, width_=2.4, head=10):
    ang = math.atan2(y2 - y1, x2 - x1)
    bx, by = x2 - head * math.cos(ang), y2 - head * math.sin(ang)
    px, py = -math.sin(ang) * head * 0.45, math.cos(ang) * head * 0.45
    add(f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{bx:.1f}" y2="{by:.1f}" stroke="{colour}" stroke-width="{width_}" '
        f'stroke-linecap="round"/>')
    add(f'<path d="M{x2:.1f},{y2:.1f} L{bx+px:.1f},{by+py:.1f} L{bx-px:.1f},{by-py:.1f} Z" fill="{colour}"/>')


def balance(cx, cy, c=ICON, s=1.0):
    """A balance, the sign of political neutrality (about 30 units wide at s = 1)."""
    def P(x, y):
        return cx + x * s, cy + y * s
    x0, y0 = P(0, -11)
    x1, y1 = P(0, 11)
    add(f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{c}" stroke-width="{2*s:.1f}"/>')
    a, b = P(-8, 11), P(8, 11)
    add(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{c}" stroke-width="{2*s:.1f}" '
        f'stroke-linecap="round"/>')
    a, b = P(-13, -8), P(13, -8)
    add(f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke="{c}" stroke-width="{2*s:.1f}" '
        f'stroke-linecap="round"/>')
    for px_ in (-13, 13):
        ex, ey = P(px_, -8)
        add(f'<path d="M{ex-6*s:.1f},{ey+7*s:.1f} L{ex:.1f},{ey:.1f} L{ex+6*s:.1f},{ey+7*s:.1f}" fill="none" '
            f'stroke="{c}" stroke-width="{1.4*s:.1f}"/>')
        add(f'<path d="M{ex-7*s:.1f},{ey+7*s:.1f} A{7*s:.1f},{4*s:.1f} 0 0 0 {ex+7*s:.1f},{ey+7*s:.1f} Z" fill="{c}"/>')


# ---------- people -------------------------------------------------------------------------------------------------
# The looks of the small people: skin, shade, hair, hair style, shirt and collar colours.
LOOKS = [
    dict(skin="#E9B994", shade="#D79F78", hair="#3A2E2B", style="short", shirt="#4F6D8F", collar="#3E5A78"),
    dict(skin="#C98E66", shade="#B37851", hair="#2A2224", style="long", shirt="#D9825B", collar="#C26C46"),
    dict(skin="#8E5B3F", shade="#7A4C33", hair="#1E1A1A", style="short", shirt="#6BA07E", collar="#578A69"),
    dict(skin="#F1CBAA", shade="#E0B38E", hair="#9A6A3C", style="long", shirt="#8C78B4", collar="#76629F"),
    dict(skin="#B47A55", shade="#9E6744", hair="#3B2A22", style="bun", shirt="#5E8FB0", collar="#4B7A9A"),
    dict(skin="#E2AD86", shade="#CF9670", hair="#6B6B6B", style="short", shirt="#B8925A", collar="#A07D48"),
]
EYE, MOUTH = "#2B2525", "#8C4A3A"
# Three more looks, drawn by the same code (only skin, hair and shirt colours differ), so that a figure can show
# different people; common.PEOPLE builds the figure's people from these and LOOKS.
MORE_LOOKS = [
    dict(skin="#8E5B3F", shade="#7A4C33", hair="#1E1A1A", style="long", shirt="#8A9A5B", collar="#74844A"),
    dict(skin="#E9B994", shade="#D79F78", hair="#5A3A28", style="bun", shirt="#A0647D", collar="#885269"),
    dict(skin="#C98E66", shade="#B37851", hair="#2A2224", style="short", shirt="#5C6B8A", collar="#4A5874"),
]


# ---------- cluster outlines ---------------------------------------------------------------------------------------
def catmull(points, closed=True, tension=0.5):
    p, n = points, len(points)
    d = f"M{p[0][0]:.1f},{p[0][1]:.1f} "
    for i in (range(n) if closed else range(n - 1)):
        if closed:
            p0, p1, p2, p3 = p[(i - 1) % n], p[i], p[(i + 1) % n], p[(i + 2) % n]
        else:
            p0, p1, p2, p3 = p[max(i - 1, 0)], p[i], p[i + 1], p[min(i + 2, n - 1)]
        c1 = (p1[0] + (p2[0] - p0[0]) * tension / 3, p1[1] + (p2[1] - p0[1]) * tension / 3)
        c2 = (p2[0] - (p3[0] - p1[0]) * tension / 3, p2[1] - (p3[1] - p1[1]) * tension / 3)
        d += f"C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f} "
    return d + ("Z" if closed else "")


def lobes(circles, n=72, smooth=5):
    """The outline of a cluster drawn around its robots (one circle per robot, joined and smoothed)."""
    cx = sum(c[0] for c in circles) / len(circles)
    cy = sum(c[1] for c in circles) / len(circles)
    radii = []
    for i in range(n):
        a = 2 * math.pi * i / n
        dx, dy = math.cos(a), math.sin(a)
        best = 0.0
        for px, py, r in circles:
            ox, oy = px - cx, py - cy
            b = ox * dx + oy * dy
            perp2 = ox * ox + oy * oy - b * b
            if perp2 <= r * r:
                best = max(best, b + math.sqrt(r * r - perp2))
        radii.append(best)
    radii = [sum(radii[(i + j) % n] for j in range(-smooth, smooth + 1)) / (2 * smooth + 1) for i in range(n)]
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
            for i, r in enumerate(radii)][::2]


def blob(outline, fill, edge):
    add(f'<path d="{catmull(outline)}" fill="{fill}" stroke="{edge}" stroke-width="1.6"/>')


# ---------- small people at the robots' scale ----------------------------------------------------------------------
def person_icon(cx, cy, s, look):
    """A small flat person at the robots' scale: shoulders in the shirt colour, a neck, a round head, hair in one of
    three styles, two eyes and a smile like the robots'. (cx, cy) is the head's centre; at s = 1 the figure is 44
    units wide, like a robot head."""
    L = look

    def P(x, y):
        return f"{cx + x * s:.1f},{cy + y * s:.1f}"
    if L["style"] == "long":
        add(f'<path d="M{P(-14, -4)} C{P(-16, -22)} {P(16, -22)} {P(14, -4)} L{P(15, 15)} Q{P(0, 19)} {P(-15, 15)} Z" '
            f'fill="{L["hair"]}"/>')
    add(f'<path d="M{P(-22, 34)} Q{P(-22, 15)} {P(0, 14)} Q{P(22, 15)} {P(22, 34)} Z" fill="{L["shirt"]}"/>')
    add(f'<rect x="{cx-4.5*s:.1f}" y="{cy+6*s:.1f}" width="{9*s:.1f}" height="{10*s:.1f}" fill="{L["shade"]}"/>')
    add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{12.5*s:.1f}" fill="{L["skin"]}"/>')
    if L["style"] == "bun":
        add(f'<circle cx="{cx:.1f}" cy="{cy-15*s:.1f}" r="{5*s:.1f}" fill="{L["hair"]}"/>')
    add(f'<path d="M{P(-13, 2)} C{P(-15, -18)} {P(15, -18)} {P(13, 2)} C{P(11, -5)} {P(6, -8)} {P(0, -7)} '
        f'C{P(-6, -8)} {P(-11, -5)} {P(-13, 2)} Z" fill="{L["hair"]}"/>')
    for side in (-1, 1):
        add(f'<circle cx="{cx + side*4.6*s:.1f}" cy="{cy+1.5*s:.1f}" r="{1.6*s:.1f}" fill="{EYE}"/>')
    add(f'<path d="M{P(-3.4, 5.6)} Q{P(0, 8.4)} {P(3.4, 5.6)}" fill="none" stroke="{MOUTH}" stroke-width="{1.3*s:.1f}" '
        f'stroke-linecap="round"/>')


def gauge(x, y, w, frac, colour, left="Unsure", right="Sure", h=8, gap=17):
    """A track from `left` to `right` with a marker at `frac` (no ticks, no numbers); the end labels sit `gap` units
    below the track."""
    add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h}" rx="{h/2}" fill="{TRACK}"/>')
    add(f'<circle cx="{x + w*frac:.1f}" cy="{y + h/2:.1f}" r="{h*1.05:.1f}" fill="{colour}" stroke="#FFFFFF" '
        f'stroke-width="2"/>')
    text(x, y + h + gap, left, SMALL, anchor="start", fill=GREY)
    text(x + w, y + h + gap, right, SMALL, anchor="end", fill=GREY)


# ---------- the icons of the sources of neutrality -----------------------------------------------------------------
def icon_instruction(cx, cy, c=ICON):
    """An instruction typed to the assistant: a chat bubble with two lines of text."""
    add(f'<rect x="{cx-13:.1f}" y="{cy-10:.1f}" width="26" height="18" rx="4" fill="#FFFFFF" stroke="{c}" '
        f'stroke-width="1.8"/>')
    add(f'<path d="M{cx-7:.1f},{cy+8:.1f} L{cx-9:.1f},{cy+14:.1f} L{cx-2:.1f},{cy+8:.1f}" fill="#FFFFFF" stroke="{c}" '
        f'stroke-width="1.8" stroke-linejoin="round"/>')
    for k, w in enumerate((16, 11)):
        add(f'<line x1="{cx-8:.1f}" y1="{cy-4+k*6:.1f}" x2="{cx-8+w:.1f}" y2="{cy-4+k*6:.1f}" stroke="{c}" '
            f'stroke-width="1.6" stroke-linecap="round"/>')


def icon_training(cx, cy, c=ICON):
    """Training on many answers: three stacked layers."""
    for j, dy in enumerate((7, 0, -7)):
        add(f'<path d="M{cx-13:.1f},{cy+dy:.1f} L{cx:.1f},{cy+dy-6:.1f} L{cx+13:.1f},{cy+dy:.1f} L{cx:.1f},{cy+dy+6:.1f} Z" '
            f'fill="{"#FFFFFF" if j < 2 else c}" stroke="{c}" stroke-width="1.8" stroke-linejoin="round"/>')


def icon_rules(cx, cy, c=ICON):
    """A developer's published rules: a page with a seal."""
    add(f'<rect x="{cx-10:.1f}" y="{cy-13:.1f}" width="20" height="26" rx="2.5" fill="#FFFFFF" stroke="{c}" '
        f'stroke-width="1.8"/>')
    for k in range(3):
        add(f'<line x1="{cx-5:.1f}" y1="{cy-7+k*5:.1f}" x2="{cx+5:.1f}" y2="{cy-7+k*5:.1f}" stroke="{c}" '
            f'stroke-width="1.5" stroke-linecap="round"/>')
    add(f'<circle cx="{cx+7:.1f}" cy="{cy+9:.1f}" r="5" fill="{c}"/>')


# ---------- bubbles and coins --------------------------------------------------------------------------------------
def speech(x, y, w, msg, edge, size=SMALL, tail=None, fill="#FFFFFF", bold=False, colour=INK, tail_at=26, pad=10):
    """A chat bubble with its top left at (x, y), w wide, the message wrapped inside; `tail` is 'left', 'right',
    'down' or None (a 'down' tail sits tail_at units from the left edge). Returns the bubble's bottom y."""
    lines = wrap(msg, size, w - 2 * pad, bold)
    lh = size * 1.22
    h = 2 * pad - 8 + lh * len(lines)
    add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" fill="{fill}" stroke="{edge}" '
        f'stroke-width="1.6"/>')
    if tail == "left":
        ty = y + min(h / 2, 18)
        add(f'<path d="M{x+0.8:.1f},{ty-6:.1f} L{x-9:.1f},{ty+2:.1f} L{x+0.8:.1f},{ty+5:.1f}" fill="{fill}" '
            f'stroke="{edge}" stroke-width="1.6" stroke-linejoin="round"/>')
        add(f'<line x1="{x+0.8:.1f}" y1="{ty-5:.1f}" x2="{x+0.8:.1f}" y2="{ty+4:.1f}" stroke="{fill}" stroke-width="2.4"/>')
    elif tail == "right":
        ty = y + min(h / 2, 18)
        add(f'<path d="M{x+w-0.8:.1f},{ty-6:.1f} L{x+w+9:.1f},{ty+2:.1f} L{x+w-0.8:.1f},{ty+5:.1f}" fill="{fill}" '
            f'stroke="{edge}" stroke-width="1.6" stroke-linejoin="round"/>')
        add(f'<line x1="{x+w-0.8:.1f}" y1="{ty-5:.1f}" x2="{x+w-0.8:.1f}" y2="{ty+4:.1f}" stroke="{fill}" '
            f'stroke-width="2.4"/>')
    elif tail == "down":
        tx = x + 26
        add(f'<path d="M{tx-6:.1f},{y+h-0.8:.1f} L{tx-2:.1f},{y+h+9:.1f} L{tx+5:.1f},{y+h-0.8:.1f}" fill="{fill}" '
            f'stroke="{edge}" stroke-width="1.6" stroke-linejoin="round"/>')
        add(f'<line x1="{tx-5:.1f}" y1="{y+h-0.8:.1f}" x2="{tx+4:.1f}" y2="{y+h-0.8:.1f}" stroke="{fill}" '
            f'stroke-width="2.4"/>')
    for i, line in enumerate(lines):
        text(x + 10, y + 6 + size * 0.95 + i * lh, line, size, anchor="start", weight="bold" if bold else "normal",
             fill=colour)
    return y + h


def coin(cx, cy, r=9):
    add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="#E9A03C" stroke="#C98420" stroke-width="1.4"/>')
    add(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r*0.6:.1f}" fill="none" stroke="#FFFFFF" stroke-width="1.3"/>')
