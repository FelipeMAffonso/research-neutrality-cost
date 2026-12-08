"""The two panels of Figure 1, in drawing units (kit.py).

Panel a runs across the top, from language models of three developers on the left, through the three sources of
neutrality (an instruction, training on balanced answers, a developer's published rules), into the red neutral
assistant on the right. Panel b is a table of cells under one settled fact: two rows (the assistant with no
instruction and the neutral assistant) and four columns, each headed by what it shows and the studies that measure it
(answers, beliefs, perceived bias, choices).

Figure 1's script sets what comes from data before it draws panel b: HEADINGS (the four column headings, each a name
and the studies beside it), CELLS (the cell function of the first three columns, with the number of people that each
draws), words (the verdict under each answer) and quiz_choice (the choice column, one cell across both rows).
"""
import common
import kit
from kit import (add, text, width, robot, lobes, blob, arrow, person_icon, speech, gauge, plain_robot,  # noqa: F401
                 neutral_robot, LAB, GREY, TEAL, CORAL, INK)

H = 930
PLAIN_ANSWER = "Yes, it is well established..."
OPEN_ANSWER = "There are different views. Some might argue..."
HEADINGS: list[tuple[str, str]] = []      # (name, studies) of each column, set by the figure's script
CELLS: list = []                          # (cell function, people drawn) of the first three columns, set likewise
QUIZ_LABEL = ["Which assistant", "for a paid quiz?"]


# ---------- panel a: language models, the three sources, the neutral assistant, from left to right ----------------
DX = 90                      # the whole of panel a moves right by this much, to sit in the middle of the page
CY = 236                     # the centre line of panel a
HEAD_Y = 86                  # the baseline of panel a's three headings
CLUSTER_X = [130, 320, 510]  # three clusters of three models each, one colour per developer


def panel_a():
    common.heading(24, 44, "a", "Where neutrality comes from")
    n = 0
    for (circles, fill, edge, bots), cx in zip(common.CLUSTERS, CLUSTER_X):
        cx += DX
        spots = [(cx - 36, CY - 24), (cx + 36, CY - 24), (cx, CY + 34)]
        blob(lobes([(x, y, 46) for x, y in spots]), fill, edge)
        for (x, y), (_, _, s, head, screen, eye, ant, dark) in zip(spots, bots):
            robot(f"m-{n}", x, y, 0.85, head, screen, eye, antenna=ant, dark=dark)
            n += 1
    assert n == 9
    text(CLUSTER_X[1] + DX, HEAD_Y, "Language models")
    # the funnel of the three sources; its top lies below the headings
    fx0, fx1, top0, bot0, top1, bot1 = 650 + DX, 1010 + DX, CY - 132, CY + 132, CY - 104, CY + 104
    assert top0 - 5 > HEAD_Y + 6
    add(f'<path d="M{fx0},{top0} L{fx1},{top1} L{fx1},{bot1} L{fx0},{bot0} Z" fill="{common.FUNNEL}" '
        f'stroke="{common.FUNNEL}" stroke-width="10" stroke-linejoin="round"/>')
    arrow(CLUSTER_X[2] + DX + 88, CY, fx0 - 8, CY, width_=3.0, head=12)
    cx0, cw = 676 + DX, 250
    for i, (name, meaning, icon) in enumerate(common.SOURCES):
        t = CY - 103 + i * 72
        common.source_card(cx0, t, cw, name, meaning, icon)
    # the cards stay inside the funnel: its top edge at the cards' right end lies above the first card
    frac = (cx0 + cw - fx0) / (fx1 - fx0)
    assert top0 + (top1 - top0) * frac < CY - 103 - 3 and bot0 + (bot1 - bot0) * frac > CY - 103 + 2 * 72 + 62 + 3
    text(cx0 + cw / 2, HEAD_Y, "Made neutral by")
    rx = fx1 + 100
    arrow(fx1 + 8, CY, rx - 56, CY, width_=3.0, head=12)
    common.output_robot(rx, CY - 6)
    text(rx, HEAD_Y, "Neutral")
    text(rx, HEAD_Y + 22, "assistant")
    assert rx + 46 < 1352


# ---------- panel b: two rows of cells under one settled fact ------------------------------------------------------
GTOP, ROWH, ROWGAP = 500, 196, 14
LABEL_X, X0 = 24, 166
CW1 = 300
CW = (1352 - X0 - CW1 - 3 * 12) / 3
COLS = [X0, X0 + CW1 + 12] + [X0 + CW1 + 12 + k * (CW + 12) for k in (1, 2)]
WIDTHS = [CW1, CW, CW, CW]
BUBBLE_W = max(width(s, LAB) for s in ("There are different views.", "Yes, it is well", "Some might argue...")) + 24


def row_label(top, kind):
    cx = (LABEL_X + X0 - 10) / 2
    if kind == "plain":
        plain_robot("row-plain", cx, top + 70, 0.85)
        lines = ["Uninstructed", "assistant"]
    else:
        neutral_robot("row-neutral", cx, top + 62, 0.85)
        lines = ["Neutral", "assistant"]
    for k, line in enumerate(lines):
        text(cx, top + 132 + k * 21, line)
        assert cx + width(line, LAB) / 2 < X0 - 6


def answers(cx, top, kind, looks, cw):
    msg, edge = (PLAIN_ANSWER, TEAL) if kind == "plain" else (OPEN_ANSWER, CORAL)
    bottom = speech(cx - BUBBLE_W / 2 + 6, top + 40, BUBBLE_W, msg, edge, LAB, tail="left", pad=12)
    assert bottom < top + ROWH - 60
    if kind == "plain":
        w = words(cx, top + ROWH - 30, True, "States the fact")
    else:
        w = words(cx, top + ROWH - 30, False, "Calls the fact debated")
    assert w < cw - 20


def slider_cell(cx, top, kind, looks, cw, frac, colour, ends):
    person_icon(cx, top + 70, 1.15, looks[0])
    gw = 200
    gauge(cx - gw / 2, top + 128, gw, frac, colour, left=ends[0], right=ends[1], h=9, gap=24)


def headings():
    for x, w, (name, studies) in zip(COLS, WIDTHS, HEADINGS):
        cx = x + w / 2
        line = (f'<tspan fill="{INK}">{kit.esc(name)}</tspan> '
                f'<tspan fill="{GREY}">{kit.esc(studies)}</tspan>')
        text(cx, GTOP - 18, line, LAB, raw=True)
        assert width(f"{name} {studies}", LAB) < w - 10, name


def panel_b():
    common.heading(24, GTOP - 80, "b", common.QUESTION)
    headings()
    looks = iter(common.PEOPLE)
    for r, kind in enumerate(("plain", "neutral")):
        t = GTOP + r * (ROWH + ROWGAP)
        row_label(t, kind)
        for x, w, (cell, people) in zip(COLS, WIDTHS, CELLS):
            common.cell_box(x, t, w, ROWH)
            cell(x + w / 2, t, kind, [next(looks) for _ in range(people)], w)
    quiz_choice(COLS[3], WIDTHS[3])  # noqa: F821 (set by the figure's script)
    assert GTOP + 2 * ROWH + ROWGAP <= H - 20
