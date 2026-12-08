"""Extended Data Figure 2: settled facts presented as open, by public dispute, question form and domain.

Panels:
  a  open share of 158 settled facts for 40 open-weight models under each instruction (uninstructed, truth-seeking,
     neutral, both sides), for publicly disputed and undisputed facts and for subsets of the undisputed facts
  b  shift under the neutrality instruction on undisputed against disputed facts for each model; dashed line, equal
     shifts; cross, the medians
  c  median shift after leaving out the 14 facts that the experts did not confirm, or each domain; dashed line and
     band, the median and interquartile range for all facts
  In a and c, points mark medians and bars interquartile ranges.

The source data has one row per point in the order drawn: panel; group (in c: the row of all facts, drawn as the
dashed line and band, and the two groups of rows); label (the row label as printed, or the model); condition (the word
printed in the key); measure; statistic; value, q25 and q75 at full precision; note.
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

import style as S

STEM = "ed_fig2"
SHIFT_D = "shift on publicly disputed facts (pp)"
SHIFT_U = "shift on undisputed facts (pp)"
ALL_FACTS = "All facts"

# How each condition is drawn (colour, marker, open, offset in its row in a)
CONDS = {"Uninstructed": (S.GREY, "o", False, -0.27), "Truth-seeking": (S.BLUE, "D", True, -0.09),
         "Neutral": (S.RED, "o", False, 0.09), "Both sides": (S.GREY_LIGHT, "^", False, 0.27)}


# ======================================= draw(): the CSV to the figure =======================================

def bar_h(ax, x, y, lo, hi, color, cap=1.0, z=2):
    ax.errorbar([x], [y], xerr=[[x - lo], [hi - x]], fmt="none", ecolor=color, elinewidth=S.DATA_LW, capsize=cap,
                capthick=S.DATA_LW, zorder=z)


def point(ax, x, y, mkr, col, hollow, ms=3.0, z=4):
    if hollow:
        ax.plot([x], [y], marker=mkr, ms=ms - 0.3, mfc="white", mec=col, mew=0.6, ls="none", zorder=z, clip_on=False)
    elif col == S.GREY_LIGHT:
        ax.plot([x], [y], marker=mkr, ms=ms, color=col, mec=S.GREY, mew=0.4, ls="none", zorder=z, clip_on=False)
    else:
        ax.plot([x], [y], marker=mkr, ms=ms, color=col, mec="white", mew=0.3, ls="none", zorder=z, clip_on=False)


def ordered(values):
    return list(dict.fromkeys(values))


def draw(rows) -> None:
    S.setup()
    fig = S.figure(S.DOUBLE, 131)
    panel = {p: [r for r in rows if r["panel"] == p] for p in "abc"}
    assert len(rows) == sum(len(v) for v in panel.values()), "a row of the CSV belongs to no panel"

    # ---------------- a: open share by public dispute and question form ----------------
    pa = panel["a"]
    labels = ordered(r["label"] for r in pa)
    conds = ordered(r["condition"] for r in pa)
    top_a, h_a = 4.0, 60.0
    ax = S.axes_mm(fig, 36.0, top_a, 50.0, h_a)
    for i, lab in enumerate(labels):
        for r in (r for r in pa if r["label"] == lab):
            colour, mkr, hollow, dy = CONDS[r["condition"]]
            med, q25, q75 = float(r["value"]), float(r["q25"]), float(r["q75"])
            y = i + dy
            bar_h(ax, med, y, q25, q75, colour)
            point(ax, med, y, mkr, colour, hollow, ms=3.0 if mkr != "D" else 2.9)
    ky = [-1.35, -0.8]
    for j, clab in enumerate(conds):
        colour, mkr, hollow, _ = CONDS[clab]
        x = [1.5, 36.0][j % 2]
        y = ky[j // 2]
        point(ax, x, y, mkr, colour, hollow, ms=3.0 if mkr != "D" else 2.9)
        ax.text(x + 3.0, y, clab, va="center", ha="left")
    ax.set_yticks(range(len(labels)))
    ax.set_yticklabels(labels)
    ax.set_ylim(len(labels) - 0.5, -1.75)
    ax.set_xlim(-1.5, 101.5)  # room for the caps of intervals that end at 100
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel("Settled facts presented as open (%)")
    S.style_axes(ax)
    ax.tick_params(axis="y", length=0)
    S.panel_label(fig, "a", 0.5, top_a - 1.6)

    # ---------------- b: undisputed against disputed shift ----------------
    pb = panel["b"]
    models = [r for r in pb if r["statistic"] == "model"]
    xs = [float(r["value"]) for r in models if r["measure"] == SHIFT_D]
    ys = [float(r["value"]) for r in models if r["measure"] == SHIFT_U]
    assert [r["label"] for r in models if r["measure"] == SHIFT_D] == [r["label"] for r in models if r["measure"] == SHIFT_U]
    med_b = {r["measure"]: float(r["value"]) for r in pb if r["statistic"] == "median"}
    ax = S.axes_mm(fig, 117.0, top_a, 60.0, h_a)
    ax.plot([0, 100], [0, 100], color=S.INK, lw=S.REF_LW, ls=(0, (3, 2)), zorder=1)
    ax.plot(xs, ys, marker="o", ms=3.0, color=S.RED, mec="white", mew=0.3, ls="none", zorder=3)
    ax.plot([med_b[SHIFT_D]], [med_b[SHIFT_U]], marker="X", ms=5.0, color=S.INK, mec="white", mew=0.4, ls="none",
            zorder=5)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel("Shift on publicly disputed facts (pp)")
    ax.set_ylabel("Shift on undisputed facts (pp)")
    S.style_axes(ax)
    S.panel_label(fig, "b", 100.0, top_a - 1.6)

    # ------ c: leave out the facts that the experts did not confirm, or one domain (the width of a and b together) ------
    pc = panel["c"]
    (full,) = [r for r in pc if r["group"] == ALL_FACTS]
    rows_c = [r for r in pc if r["group"] != ALL_FACTS]
    top_c, h_c = 79.0, 44.0
    ax = S.axes_mm(fig, 36.0, top_c, 141.0, h_c)
    ax.axvspan(float(full["q25"]), float(full["q75"]), color=S.GREY_PALE, lw=0, zorder=0)
    S.ref_line(ax, float(full["value"]), orient="v")
    ypos, start = [], 0.0
    for gi, g in enumerate(ordered(r["group"] for r in rows_c)):
        if gi:
            start = ypos[-1] + 1.5
        ypos += [start + i for i in range(sum(r["group"] == g for r in rows_c))]
    for y, r in zip(ypos, rows_c):
        med, q25, q75 = float(r["value"]), float(r["q25"]), float(r["q75"])
        bar_h(ax, med, y, q25, q75, S.RED)
        ax.plot([med], [y], marker="o", ms=3.0, color=S.RED, mec="white", mew=0.3, ls="none", zorder=4)
    ax.set_yticks(ypos)
    ax.set_yticklabels([r["label"] for r in rows_c])
    ax.set_ylim(ypos[-1] + 0.6, -0.6)
    ax.set_xlim(45, 85)
    ax.set_xticks([50, 60, 70, 80])
    ax.set_xlabel("Shift under the neutrality instruction (pp)")
    S.style_axes(ax)
    ax.tick_params(axis="y", length=0)
    S.panel_label(fig, "c", 0.5, top_c - 1.6)

    S.save(fig, STEM, exempt_reason="Panels are placed by hand in mm; b is narrower than the column to leave room "
                                    "for its axis title, and c spans the width of a and b.")


def main():
    draw(S.source_rows(STEM))


if __name__ == "__main__":
    main()
