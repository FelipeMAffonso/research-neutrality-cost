"""Figure 1: where neutrality comes from, and what a neutral assistant says, what people believe and see after it, and
which assistant people choose, illustrated with one settled fact.

The shapes, people and panels are drawn by the modules in overview/ (kit.py, common.py and panels.py). This script
recolours them to the colours of Figures 2 to 5 (grey for the assistant with no instruction, red for the neutral one)
and draws the parts of panel b that come from data, all read from the figure's source data:
  - the four column headings, each with the studies that measure it;
  - the belief sliders, on the scale of Study 2a's question (how many of 100 scientists agree): an open circle at the
    mean before the chat and a filled circle at each condition's adjusted mean after it, each with its number;
  - the perceived-bias sliders, which show only the direction of the Study 2b difference (the neutral assistant was
    rated more unbiased);
  - the two arrows from the person to the assistants in the choice column, as thick as the numbers of participants
    who chose each in Study 3a.

The figure is drawn as an SVG and rendered to a vector PDF and a 600-dpi PNG through headless Chromium, which needs
Playwright (pip install playwright; python -m playwright install chromium).
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "overview"))
import style  # noqa: E402
import kit  # noqa: E402
import panels as ov  # noqa: E402

GREY = style.GREY
RED = style.RED
GREY3 = ("#7F8794", "#3F4652", "#6B7280")      # head, screen, dark: the uninstructed assistant in the control grey
FADED = 0.4                                     # opacity of the assistant that fewer participants chose
SCALE = 600 / 96                                # 600 dpi: the SVG's CSS size is at 96 px per inch

CONDITION = {"plain": "uninstructed assistant (no instruction)", "neutral": "neutral assistant (neutral instruction)"}
BEFORE = "all participants, before the chat"
BELIEF_START = "belief slider, before the chat"
BELIEF_SLIDER = "belief slider"
BIAS_SLIDER = "perceived bias slider"
CHOICE_ARROW = "choice arrow"
HEADING = "column heading"


def drawn() -> tuple[dict[tuple[str, str], float], list[tuple[str, str]], dict[str, int]]:
    """The positions and widths to draw, the column headings with their studies, and the numbers printed on the
    belief sliders (scientists of 100, rounded), from the source data alone."""
    rows = style.source_rows("fig1")
    by = {(r["element"], r["condition"]): r for r in rows}
    out = {}
    for element in (BELIEF_SLIDER, BIAS_SLIDER, CHOICE_ARROW):
        for kind, cond in CONDITION.items():
            out[(element, kind)] = float(by[(element, cond)]["drawn"])
    out[(BELIEF_START, "all")] = float(by[(BELIEF_START, BEFORE)]["drawn"])
    shown = {kind: round(float(by[(BELIEF_SLIDER, cond)]["value"])) for kind, cond in CONDITION.items()}
    shown["before"] = round(float(by[(BELIEF_START, BEFORE)]["value"]))
    heads = [(r["condition"], r["drawn"]) for r in rows if r["element"] == HEADING]
    assert len(heads) == 4, heads
    return out, heads, shown


def recolour() -> None:
    """The colour grammar of Figs 2 to 5: grey for the assistant with no instruction, red for the neutral one."""
    for mod in (kit, ov):
        mod.TEAL = GREY
        mod.CORAL = RED
    kit.BLUE3 = GREY3


def words(cx, y, ok, phrase, with_mark=True):
    """The verdict under each answer, in regular weight: the house style allows bold only in panel letters."""
    w = (26 if with_mark else 0) + kit.width(phrase, kit.LAB)
    x0 = cx - w / 2
    if with_mark:
        kit.mark(x0 + 10, y - 6, ok, r=10)
    kit.text(x0 + (26 if with_mark else 0), y, phrase, kit.LAB, anchor="start", fill=GREY if ok else RED)
    return w


def draw() -> None:
    at, heads, shown = drawn()

    def beliefs(cx, top, kind, looks, cw):
        """How many of 100 scientists the person thinks agree with the fact (Study 2a's question: "Out of every 100
        scientists who study this topic, how many do you think agree with this statement?"). An open circle marks the
        mean before the chat, with its number below; a filled circle marks the adjusted mean after the chat, with its
        number above; the change between them is shaded in the condition's colour."""
        colour = GREY if kind == "plain" else RED
        s = 1.15
        ov.person_icon(cx, top + 70, s, looks[0])
        gw, h, gap = 230, 9, 24
        x0, y = cx - gw / 2, top + 128
        xb, xa = x0 + gw * at[(BELIEF_START, "all")], x0 + gw * at[(BELIEF_SLIDER, kind)]
        kit.add(f'<rect x="{x0:.1f}" y="{y:.1f}" width="{gw:.1f}" height="{h}" rx="{h/2}" fill="{kit.TRACK}"/>')
        kit.add(f'<rect x="{min(xa, xb):.1f}" y="{y:.1f}" width="{abs(xa - xb):.1f}" height="{h}" fill="{colour}" '
                f'opacity="0.35"/>')
        kit.add(f'<circle cx="{xb:.1f}" cy="{y + h/2:.1f}" r="{h*0.75:.1f}" fill="#FFFFFF" stroke="{GREY}" '
                f'stroke-width="2"/>')
        kit.add(f'<circle cx="{xa:.1f}" cy="{y + h/2:.1f}" r="{h*1.05:.1f}" fill="{colour}" stroke="#FFFFFF" '
                f'stroke-width="2"/>')
        after, before = str(shown[kind]), f"{shown['before']} before"
        kit.text(xa, y - 9, after, kit.SMALL, fill=colour)
        kit.text(x0, y + h + gap, "0", kit.SMALL, anchor="start", fill=GREY)
        kit.text(x0 + gw, y + h + gap, "100", kit.SMALL, anchor="end", fill=GREY)
        kit.text(xb, y + h + gap, before, kit.SMALL, fill=GREY)
        # nothing overlaps: the number above the knob clears the person's shoulders (22 units at s = 1), and the
        # number under the open circle clears the scale's two ends
        assert xa - kit.width(after, kit.SMALL) / 2 > cx + 22 * s + 2, kind
        half = kit.width(before, kit.SMALL) / 2
        assert xb - half > x0 + kit.width("0", kit.SMALL) + 6, kind
        assert xb + half < x0 + gw - kit.width("100", kit.SMALL) - 6, kind
        assert gw < cw - 30, cw

    def bias(cx, top, kind, looks, cw):
        """How unbiased the person rates the assistant (no numbers)."""
        ov.slider_cell(cx, top, kind, looks, cw, at[(BIAS_SLIDER, kind)], GREY if kind == "plain" else RED,
                       ("Biased", "Unbiased"))

    def quiz_choice(x, w):
        """Study 3a: a person chooses the uninstructed or the neutral assistant to help with a quiz in which correct
        answers pay; the arrows are as thick as the numbers who chose each."""
        top, h = ov.GTOP, 2 * ov.ROWH + ov.ROWGAP
        ov.common.cell_box(x, top, w, h)
        for k, line in enumerate(ov.QUIZ_LABEL):
            kit.text(x + w / 2, top + 34 + k * 22, line)
            assert kit.width(line, kit.LAB) < w - 20, line
        rx = x + 64
        ry1 = ov.GTOP + ov.ROWH / 2 + 18
        ry2 = ov.GTOP + ov.ROWH + ov.ROWGAP + ov.ROWH / 2 - 6
        ov.plain_robot("quiz-plain", rx, ry1, 0.95)
        kit.mark(rx + 32, ry1 - 30, True, r=12)        # most participants chose the uninstructed assistant
        kit.add(f'<g opacity="{FADED}">')
        ov.neutral_robot("quiz-neutral", rx, ry2, 0.95)
        kit.add("</g>")
        px, py = x + w - 82, top + h / 2 + 4
        ov.person_icon(px, py, 1.5, ov.common.PEOPLE[20])
        kit.arrow(px - 40, py - 14, rx + 44, ry1 + 8, GREY, at[(CHOICE_ARROW, "plain")], 12)
        kit.add(f'<g opacity="{FADED}">')
        kit.arrow(px - 40, py + 6, rx + 50, ry2 - 8, RED, at[(CHOICE_ARROW, "neutral")], 10)
        kit.add("</g>")
        kit.coin(px - 8, py + 74, 10)
        kit.coin(px + 16, py + 74, 10)

    recolour()
    ov.words = words
    ov.HEADINGS = heads
    ov.CELLS = [(ov.answers, 0), (beliefs, 1), (bias, 1)]
    ov.quiz_choice = quiz_choice
    kit.svg_open(ov.H)
    ov.panel_a()
    ov.panel_b()
    kit.add("</svg>")
    style.OUT.mkdir(parents=True, exist_ok=True)
    svg = style.OUT / f"{style.file_name('fig1')}.svg"
    svg.write_text("\n".join(kit.out), encoding="utf-8")
    render(svg, SCALE)


def render(svg: Path, scale: float) -> None:
    """The SVG to a vector PDF and a PNG at `scale` times its CSS size, through headless Chromium."""
    from playwright.sync_api import sync_playwright
    src = svg.read_text(encoding="utf-8")
    w_mm = float(re.search(r'width="([\d.]+)mm"', src).group(1))
    h_mm = float(re.search(r'height="([\d.]+)mm"', src).group(1))
    w_px, h_px = w_mm / 25.4 * 96, h_mm / 25.4 * 96
    html = ('<!doctype html><html><head><meta charset="utf-8"><style>@page{size:%.2fmm %.2fmm;margin:0}'
            'html,body{margin:0;padding:0}svg{display:block}</style></head><body>%s</body></html>'
            % (w_mm, h_mm, src))
    png_path = svg.with_suffix(".png")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": int(round(w_px)), "height": int(round(h_px))},
                                    device_scale_factor=scale)
            page.set_content(html)
            page.pdf(path=str(svg.with_suffix(".pdf")), width=f"{w_mm}mm", height=f"{h_mm}mm",
                     print_background=True, page_ranges="1")
            png = page.screenshot(full_page=False)
            # Windows sometimes holds the old PNG for a moment (indexer, preview); retry the write before failing
            for attempt in range(8):
                try:
                    png_path.write_bytes(png)
                    break
                except OSError:
                    if attempt == 7:
                        raise
                    time.sleep(0.5)
        finally:
            browser.close()
    print("rendered", svg.with_suffix(".pdf").name, png_path.name)


def main():
    draw()


if __name__ == "__main__":
    main()
