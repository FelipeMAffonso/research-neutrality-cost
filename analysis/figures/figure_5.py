"""Figure 5: votes and ratings for open and straightforward replies on settled facts in Chatbot Arena and PRISM.

Panels:
  a  Study 4a: share of decisive Chatbot Arena votes won by the open reply in battles between an open and a plain
     reply (n = 375), unadjusted and adjusted for covariates, and in subsets of battles
  b  Study 4a: the same share for publicly disputed (n = 52) and undisputed (n = 323) facts
  c  Study 4b: difference in PRISM scores (0 to 100) between open, wrong or refused replies and plain replies in the
     same turn, from 1,000 raters
  d  Study 4b: among the turns with both in which the rater chose the open or the plain reply (n = 225), the share in
     which the open reply was chosen, for those with one reply of each kind (n = 144) and for all of them
"Turns with both" are the 240 turns with an open and a plain reply (c, first row); "all turns" are the 3,388 turns.
Dashed lines mark 50% (a, b, d) and zero (c); shaded bands mark the equivalence bounds of the Methods (+-5 pp for
votes and choices, +-3 points for scores). Error bars are 95% CIs: Wilson intervals for the unadjusted shares, the
linear probability model's estimate +- the 97.5% quantile of t on its degrees of freedom times its standard error for
the adjusted shares, and the intervals of the score models. Filled circles are unadjusted estimates and open circles
estimates adjusted for covariates (reply length, formatting, display position and Arena release in a and b; reply
length, formatting and model, with turn fixed effects, in c); a key above a and b and another above c name them.

Each row of the source data is one drawn element (a point or a band). Points that share a label are drawn on one row
of the panel, the first above the second; the estimate column (unadjusted, or adjusted for covariates) sets the
filled or open circle.
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

import style as S

STEM = "fig5"
COL = S.INK
UNADJ, ADJ = "unadjusted", "adjusted for covariates"


# ------------------------------------------------------------------------------------------------ drawing
def ci_h(ax, y, lo, hi, cap=1.4):
    ax.errorbar([(lo + hi) / 2], [y], xerr=[[(hi - lo) / 2], [(hi - lo) / 2]], fmt="none", ecolor=COL,
                elinewidth=S.DATA_LW, capsize=cap, capthick=S.DATA_LW, zorder=3)


def point(ax, x, y, filled: bool):
    ax.plot([x], [y], marker="o", ms=3.6, ls="none", zorder=4, color=COL,
            mfc=COL if filled else "white", mec=COL, mew=S.DATA_LW)


def key(fig, x0, y):
    """Filled circle "Unadjusted" at x0 mm, open circle "Adjusted for covariates" 16 mm to its right, centred y mm
    below the top of the figure."""
    from matplotlib.lines import Line2D
    Wf, Hf = fig.get_figwidth() / S.MM, fig.get_figheight() / S.MM
    for kx, filled, lab in ((x0, True, "Unadjusted"), (x0 + 16.0, False, "Adjusted for covariates")):
        fig.add_artist(Line2D([kx / Wf], [1 - y / Hf], transform=fig.transFigure, marker="o", ms=3.6, ls="none",
                              color=COL, mfc=COL if filled else "white", mec=COL, mew=S.DATA_LW))
        S.text_mm(fig, kx + 1.6, y, lab, va="center")


def draw_panel(ax, rows, panel, ref, off=0.17):
    """Band, dashed reference line, then one row per label from top to bottom; two points on a row sit +-off apart."""
    (band,) = [r for r in rows if r["panel"] == panel and r["element"] == "band"]
    ax.axvspan(float(band["ci_lo"]), float(band["ci_hi"]), color=S.GREY_PALE, lw=0, zorder=0)
    S.ref_line(ax, ref)
    groups: dict[str, list[dict]] = {}
    for r in rows:
        if r["panel"] == panel and r["element"] == "point":
            groups.setdefault(r["label"], []).append(r)
    ys = list(range(len(groups)))[::-1]
    for y, grp in zip(ys, groups.values()):
        assert len(grp) in (1, 2)
        for r, dy in zip(grp, (off, -off)):
            yy = y + dy if len(grp) == 2 else y
            ci_h(ax, yy, float(r["ci_lo"]), float(r["ci_hi"]))
            point(ax, float(r["value"]), yy, r["estimate"] == UNADJ)
    ax.set_yticks(ys)
    ax.set_yticklabels(list(groups))
    ax.set_ylim(-0.6, len(groups) - 0.4)


def draw() -> None:
    rows = S.source_rows(STEM)
    fig = S.figure(S.DOUBLE, 100)
    W = 48.0
    lx = [36.0, 130.0]
    top1, h1 = 9.0, 34.0
    top2, h2 = 62.0, 30.0

    # a: Chatbot Arena, all battles and subsets
    ax = S.axes_mm(fig, lx[0], top1, W, h1)
    draw_panel(ax, rows, "a", 50)
    ax.set_xlim(25, 75)
    ax.set_xticks([30, 40, 50, 60, 70])
    ax.set_xlabel("Votes won by the open reply (%)")
    S.style_axes(ax)

    # b: disputed and undisputed facts
    ax = S.axes_mm(fig, lx[1], top1, W, h1)
    draw_panel(ax, rows, "b", 50)
    ax.set_xlim(25, 75)
    ax.set_xticks([30, 40, 50, 60, 70])
    ax.set_xlabel("Votes won by the open reply (%)")
    S.style_axes(ax)
    # keys on the line of the part names: one at the top right for a and b, one beside the part name of c
    key(fig, 141.0, 2.6)
    key(fig, 41.0, top2 - 6.4)

    # c: PRISM scores
    ax = S.axes_mm(fig, lx[0], top2, W, h2)
    draw_panel(ax, rows, "c", 0)
    ax.set_xlim(-35, 10)
    ax.set_xticks([-30, -20, -10, 0, 10])
    ax.set_xlabel("Score difference from a straightforward reply (points)")
    S.style_axes(ax)

    # d: PRISM choices
    ax = S.axes_mm(fig, lx[1], top2, W, h2)
    draw_panel(ax, rows, "d", 50)
    ax.set_xlim(25, 75)
    ax.set_xticks([30, 40, 50, 60, 70])
    ax.set_xlabel("Turns in which the open reply was chosen (%)")
    S.style_axes(ax)

    for letter, x, y, name in (("a", 0.5, 0.6, "Study 4a"), ("b", lx[1] - 34.0, 0.6, "Study 4a"),
                               ("c", 0.5, top2 - 8.4, "Study 4b"), ("d", lx[1] - 34.0, top2 - 8.4, "Study 4b")):
        S.panel_label(fig, letter, x, y)
        S.text_mm(fig, x + 5.0, y + 0.55, name)

    S.save(fig, STEM, exempt_reason="Panels are placed by hand in mm with equal plot widths; the lower row is "
                                    "shorter than the upper one, and the gutters leave room for the row labels.")


def main():
    S.setup()
    draw()


if __name__ == "__main__":
    main()
