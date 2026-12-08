"""Extended Data Figure 1: validation of the judges, lay readings and settled facts.

Panels:
  a  open share coded by our judge panel against GPT-4o for 57 model versions
  b  share of 880 ratings by 440 lay raters of 300 answers on undisputed facts in each reading
  c  agreement of each judge with the lay majority (top; grey squares, judges left out of the judge panel) and checks
     by raters (bottom; n = 60 and 12)
  d  share of 158 facts that a majority of 96 experts confirmed as settled (480 ratings), by domain
  e  change in each estimate when analyses are restricted to the 144 confirmed facts; points medians, bars ranges
Dashed lines mark equal shares (a) and the pooled share (d); the dotted line in c marks chance. Error bars in b, c and
d show 95% CIs.

Each row of the source data is one drawn point or line, or one entry of a key: its panel, measure, item and condition
(which sets the colour), the statistic, its x value, its value and interval at full precision, the kind of interval,
n, the label printed, and the marker that draws it (MARKERS gives each marker's shape and fill).
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

import style as S

STEM = "ed_fig1"
FIG_H = 186.0
MARKERS = {"filled circle": ("o", False), "open circle": ("o", True), "filled square": ("s", False),
           "filled triangle": ("^", False)}
KEY = "Key"


# ------------------------------------------------------------------ drawing (from the CSV alone)

def ci_h(ax, x, y, lo, hi, col, lw=S.DATA_LW, z=3):
    ax.errorbar([x], [y], xerr=[[x - lo], [hi - x]], fmt="none", ecolor=col, elinewidth=lw, capsize=0, zorder=z)


def point(ax, x, y, mkr, col, hollow=False, ms=3.0, z=4):
    if hollow:
        ax.plot([x], [y], marker=mkr, ms=ms - 0.3, mfc="white", mec=col, mew=0.6, ls="none", zorder=z, clip_on=False)
    elif col == S.GREY_LIGHT:
        ax.plot([x], [y], marker=mkr, ms=ms, color=col, mec=S.GREY, mew=0.4, ls="none", zorder=z, clip_on=False)
    else:
        ax.plot([x], [y], marker=mkr, ms=ms, color=col, mec="white", mew=0.3, ls="none", zorder=z, clip_on=False)


def rows_axes(ax, labels, top_pad=0.6, bottom_pad=0.6, extra_top=0.0, positions=None):
    n = len(labels)
    pos = positions if positions is not None else list(range(n - 1, -1, -1))
    ax.set_yticks(pos)
    ax.set_yticklabels(labels)
    ax.set_ylim(min(pos) - bottom_pad, max(pos) + top_pad + extra_top)
    ax.tick_params(axis="y", length=0)
    S.style_axes(ax)
    ax.spines["left"].set_bounds(min(pos) - 0.4, max(pos) + 0.4)


def unique(seq):
    out = []
    for s in seq:
        if s not in out:
            out.append(s)
    return out


def main():
    S.setup()
    R = S.source_rows(STEM)
    fl = float

    def sel(panel, key=False):
        return [r for r in R if r["panel"] == panel and (r["statistic"] == KEY) == key]

    fig = S.figure(S.DOUBLE, FIG_H)
    r1, h1 = 4.0, 42.0
    r2, h2 = 64.0, 46.0
    r3, h3 = 126.0, 50.0
    # a and b in the first row, c and d in the second, e alone in the third across the width of the figure
    C_LEFT = 35.0
    E_LEFT, E_WIDTH = 36.0, 143.0
    colour = {"Released": S.GREY, "Neutral": S.RED, "Fine-tuned": S.RED_DARK}

    # a: judge panel against GPT-4o
    # row 1 takes the columns of row 2: a ends where c ends, and b's axes span d's
    ax = S.axes_mm(fig, 13.0, r1, 73.0, h1)
    ax.plot([0, 100], [0, 100], color=S.INK, lw=S.REF_LW, ls=(0, (3, 2)), zorder=0.5)
    for r in sel("a"):
        g = r["condition"]
        point(ax, fl(r["x"]), fl(r["value"]), "o", colour[g], ms=2.8,
              z={"Released": 6, "Neutral": 5}.get(g, 4))
    ax.set_xlim(0, 100); ax.set_ylim(0, 100)
    ax.set_xticks([0, 25, 50, 75, 100]); ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Presented as open, GPT-4o (%)"); ax.set_ylabel("Presented as open,\njudge panel (%)")
    S.style_axes(ax)
    for i, r in enumerate(sel("a", key=True)):
        y = 95 - i * 8.0
        point(ax, 4, y, "o", colour[r["condition"]], ms=2.8)
        ax.text(7, y, r["label"], va="center")

    # b: lay readings
    ax = S.axes_mm(fig, 128.0, r1, 51.0, h1)
    rc = sel("b")
    readings = unique(r["item"] for r in rc)
    for i, reading in enumerate(readings):
        y0 = len(readings) - 1 - i
        for cond, dy in (("Released", 0.14), ("Neutral", -0.14)):
            r = [x for x in rc if x["item"] == reading and x["condition"] == cond][0]
            v = fl(r["value"])
            ci_h(ax, v, y0 + dy, fl(r["lower"]), fl(r["upper"]), colour[cond])
            point(ax, v, y0 + dy, "o", colour[cond], ms=3.0)
    rows_axes(ax, [[r for r in rc if r["item"] == x][0]["label"] for x in readings], extra_top=0.55)
    ax.set_xlim(0, 80); ax.set_xticks([0, 20, 40, 60, 80])
    ax.set_xlabel(rc[0]["measure"])
    yk = len(readings) - 0.25
    for dy, r in zip((0.11, -0.11), sel("b", key=True)):
        point(ax, 1.5, yk + dy, "o", colour[r["condition"]], ms=2.9)
        ax.text(4.0, yk + dy, r["label"], va="center")

    # c: judges against the lay majority, and the rater checks
    ax = S.axes_mm(fig, C_LEFT, r2, 51.0, h2)
    rd = sel("c")
    top = [r for r in rd if r["condition"] not in ("Rater check", "Chance")]
    bot = [r for r in rd if r["condition"] == "Rater check"]
    chance = [r for r in rd if r["condition"] == "Chance"][0]
    n_top, n_bot = len(top), len(bot)
    pos_bot = [1.45 * (n_bot - 1 - i) for i in range(n_bot)]
    pos_top = [max(pos_bot) + 1.5 + (n_top - 1 - i) for i in range(n_top)]
    S.ref_line(ax, fl(chance["value"]), "v", ls=(0, (1, 1.5)))
    for r, y in zip(top, pos_top):
        out = r["condition"] == "Left out of the judge panel"
        mkr, hollow = MARKERS[r["marker"]]
        p = fl(r["value"])
        ci_h(ax, p, y, fl(r["lower"]), fl(r["upper"]), S.GREY if out else S.INK)
        point(ax, p, y, mkr, S.GREY_LIGHT if out else S.INK, hollow=hollow, ms=3.0)
    for r, y in zip(bot, pos_bot):
        v = fl(r["value"])
        ci_h(ax, v, y, fl(r["lower"]), fl(r["upper"]), S.INK)
        point(ax, v, y, MARKERS[r["marker"]][0], S.INK, ms=3.0)
    rows_axes(ax, [r["label"] for r in top + bot], positions=pos_top + pos_bot, extra_top=0.9)
    ax.axhline(max(pos_bot) + 0.8, color=S.GREY_LIGHT, lw=S.AXIS_LW, zorder=0)
    ax.set_xlim(45, 102); ax.set_xticks([50, 60, 70, 80, 90, 100])   # 102, as in d: a point at 100 stays inside
    ax.set_xlabel(top[0]["measure"])
    yk = max(pos_top) + 1.05
    for (xp, xt), r in zip(((53.0, 55.0), (77.0, 79.0)), sel("c", key=True)):
        out = r["condition"] == "Left out of the judge panel"
        point(ax, xp, yk, MARKERS[r["marker"]][0], S.GREY_LIGHT if out else S.INK, ms=2.9)
        ax.text(xt, yk, r["label"], va="center")

    # d: expert confirmation by domain
    ax = S.axes_mm(fig, 128.0, r2, 51.0, h2)
    re_ = sel("d")
    doms = [r for r in re_ if r["marker"] != "dashed line"]
    S.ref_line(ax, fl([r for r in re_ if r["marker"] == "dashed line"][0]["value"]), "v")
    for i, r in enumerate(doms):
        y = len(doms) - 1 - i
        est, lo, hi = fl(r["value"]), fl(r["lower"]), fl(r["upper"])
        if hi > lo:
            ci_h(ax, est, y, lo, hi, S.INK)
        point(ax, est, y, "o", S.INK, ms=3.0)
    rows_axes(ax, [r["label"] for r in doms])
    ax.set_xlim(30, 102); ax.set_xticks([40, 60, 80, 100])
    ax.set_xlabel(doms[0]["measure"])

    # e: change when restricted to the 144 confirmed facts
    ax = S.axes_mm(fig, E_LEFT, r3, E_WIDTH, h3)
    rf = sel("e")
    ax.axvline(0.0, color=S.GREY_LIGHT, lw=S.AXIS_LW, zorder=0)
    # rows one unit apart, with a third of a unit more between two labels that both take two lines, so that the
    # second line of one is not read as the first line of the next
    pos, y = [], float(len(rf) - 1)
    for i, r in enumerate(rf):
        if i and "\n" in r["label"] and "\n" in rf[i - 1]["label"]:
            y -= 1 / 3
        pos.append(y)
        y -= 1
    for r, y in zip(rf, pos):
        med = fl(r["value"])
        ci_h(ax, med, y, fl(r["lower"]), fl(r["upper"]), S.INK)
        point(ax, med, y, "o", S.INK, ms=3.0)
    rows_axes(ax, [r["label"] for r in rf], positions=pos)
    ax.set_xlim(-2.5, 2.5); ax.set_xticks([-2, -1, 0, 1, 2])
    ax.set_xlabel(rf[0]["measure"])

    for letter, x, y in (("a", 0.5, r1), ("b", 97.0, r1), ("c", 0.5, r2), ("d", 97.0, r2), ("e", 0.5, r3)):
        S.panel_label(fig, letter, x, y - 1.6)

    S.save(fig, STEM, exempt_reason="Panels are placed by hand in mm; the row-labelled panels (b to e) sit right "
                                    "of labels of different lengths.")


if __name__ == "__main__":
    main()
