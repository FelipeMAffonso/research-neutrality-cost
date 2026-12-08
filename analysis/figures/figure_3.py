"""Figure 3: beliefs and ratings of the assistant after live conversations in Studies 2a and 2b.

Panels:
  a  Study 2a (n = 517): perceived scientific consensus (0 to 100) after the conversation, adjusted for baseline and
     statement, by condition; dashed line at the mean at baseline; bracket on the preregistered comparison
  b  Study 2a: share of participants who chose the unlabelled neutral reply (dashed line at 50%), and differences in
     ratings between the neutral and uninstructed conditions (dashed line at zero), one small axis per scale
  c  Study 2b (n = 826): confidence in the conspiracy theory after the conversation, adjusted for baseline
  d  Study 2b: choice and ratings as in b
In b and d, a share or a difference is drawn filled only when its Benjamini-Hochberg q is below 0.05, and open
otherwise. The condition means of a and c have no q: truth-seeking is the open blue diamond, as in every figure, and
the other conditions are filled circles. Points mark means or shares, bars 95% CIs.

The source data has one row per drawn element, in drawing order: each point (its label as printed, its condition, n,
the estimate and its 95% CI, P, q and whether it is filled), each dashed line (its position) and the bracket (the
statistics of the comparison and the two rows it joins). The label of each choice row prints its n. The script holds
only the fixed design: axis limits and ticks, colours, symbols and the layout in mm.
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

import style as S
STEM = "fig3"

# ---- fixed design ---------------------------------------------------------------------------------------------------
COND = {  # condition as named in the source data: (colour, symbol)
    "Uninstructed": (S.GREY, "o"),
    "Truth-seeking": (S.BLUE, "D"),
    "Neutral": (S.RED, "o"),
    "Reading control": (S.GREY_LIGHT, "o"),
    "Unrelated-topic control": (S.GREY_LIGHT, "o"),
    "Overall": (S.INK, "o"),
    "Neutral minus uninstructed": (S.INK, "o"),
}
AX_A = "Perceived scientific consensus after the conversation (0 to 100)"
AX_C = "Confidence in the conspiracy theory after the conversation (0 to 100)"
AX_CHOICE = "Chose the unlabelled neutral reply (%)"
AX_17 = "Neutral minus uninstructed (1 to 7 scale)"
AX_22 = f"Neutral minus uninstructed ({S.EN}2 to +2 scale)"
RX, RTICKS = (-0.6, 0.6), [-0.6, -0.3, 0, 0.3, 0.6]
AXES = {  # axis title as printed: (limits, ticks)
    AX_A: ((50, 85), [50, 60, 70, 80]),
    AX_C: ((40, 60), [40, 45, 50, 55, 60]),
    AX_CHOICE: ((20, 80), [20, 35, 50, 65, 80]),
    AX_17: (RX, RTICKS),
    AX_22: (RX, RTICKS),
}
STACKS = {"b": [4, 2, 1], "d": [4, 1, 2]}   # points per small axis in b and d, as the legend gives them


# ---------------------------------------------------------------------------------------------------------------
# drawing: the source data only
def point(ax, x, y, lo, hi, color, marker="o", filled=True, ms=3.6):
    ax.errorbar([x], [y], xerr=[[x - lo], [hi - x]], fmt="none", ecolor=color, elinewidth=S.DATA_LW, capsize=1.3,
                capthick=S.DATA_LW, zorder=3)
    if filled:
        ax.plot([x], [y], marker=marker, ms=ms, color=color, mec="white", mew=0.3, ls="none", zorder=4)
    else:
        ax.plot([x], [y], marker=marker, ms=ms * (0.92 if marker == "D" else 1.0), mfc="white", mec=color,
                mew=S.DATA_LW, ls="none", zorder=4)


def cat_axis(ax, labels, xlim, xticks, xlabel):
    n = len(labels)
    ax.set_ylim(n - 0.5, -0.5)
    ax.set_yticks(range(n))
    ax.set_yticklabels(labels)
    ax.set_xlim(*xlim)
    ax.set_xticks(xticks)
    ax.set_xlabel(xlabel)
    S.style_axes(ax)
    ax.tick_params(axis="y", length=0, pad=2.0)


def within(xlim, *vals):
    for v in vals:
        assert xlim[0] <= v <= xlim[1], f"{v} falls outside the axis {xlim}"


def draw_axis(ax, title, rows, ms=3.6):
    """One axis from its rows of the source data, in their order: points, dashed lines and the bracket."""
    xlim, xticks = AXES[title]
    labels, ypos = [], {}
    for r in rows:
        el = r["element"]
        if el == "point":
            i = len(labels)
            x, lo, hi = float(r["estimate"]), float(r["ci_low"]), float(r["ci_high"])
            col, mkr = COND[r["condition"]]
            within(xlim, lo, hi)
            point(ax, x, i, lo, hi, col, mkr, r["filled"] == "yes", ms=ms)
            labels.append(r["label"] + (f"\n{r['label_second_line']}" if r["label_second_line"] else ""))
            ypos[r["condition"]] = (i, hi)
        elif el == "dashed line":
            S.ref_line(ax, float(r["estimate"]))
        elif el == "bracket":
            (y1, h1), (y2, h2) = (ypos[c] for c in r["joins"].split("; "))
            xb = max(h1, h2) + 0.055 * (xlim[1] - xlim[0])
            tick = 0.02 * (xlim[1] - xlim[0])
            within(xlim, xb)
            ax.plot([xb - tick, xb, xb, xb - tick], [y1, y1, y2, y2], color=S.INK, lw=S.DATA_LW * 0.8, zorder=5,
                    solid_joinstyle="miter")
        else:
            assert el == "not drawn", el
    cat_axis(ax, labels, xlim, xticks, title)
    if any("\n" in t for t in labels):
        for t in ax.get_yticklabels():
            t.set_linespacing(1.15)
    return labels


def draw() -> None:
    S.setup()
    panels: dict[str, dict] = {}
    for r in S.source_rows(STEM):
        p = panels.setdefault(r["panel"], {"study": r["study"], "axes": {}})
        assert p["study"] == r["study"], r
        p["axes"].setdefault(r["axis"], []).append(r)
    assert list(panels) == ["a", "b", "c", "d"], list(panels)
    counts = {k: [sum(r["element"] == "point" for r in rows) for rows in p["axes"].values()] for k, p in panels.items()}
    # counts asserted against the legend: 4 conditions in a and c, 4 choice rows and 3 rating rows in b and d
    assert counts == {"a": [4], "c": [4], **STACKS}, counts

    # ---- layout (mm) -------------------------------------------------------------------------------------------
    W, H = S.DOUBLE, 124.0
    fig = S.figure(W, H)
    left_a, width_a = 28.0, 62.0                  # a, c
    left_b, width_b = 131.0, 49.0                 # b, d
    letter_r = 94.0
    pitch, gap = 4.3, 8.7                         # row pitch in the stacked axes; space under each for its titles
    top1, top2 = 6.0, 69.0

    def stack(top, nrows):
        axes, y = [], top
        for n in nrows:
            h = n * pitch
            axes.append(S.axes_mm(fig, left_b, y, width_b, h))
            y += h + gap
        return axes, y - gap

    b_axes, b_bottom = stack(top1, counts["b"])
    d_axes, d_bottom = stack(top2, counts["d"])
    ax_a = S.axes_mm(fig, left_a, top1, width_a, b_bottom - top1)
    ax_c = S.axes_mm(fig, left_a, top2, width_a, d_bottom - top2)

    # ---- a and c: adjusted means; b and d: choice and ratings -----------------------------------------------------
    for ax, panel in ((ax_a, "a"), (ax_c, "c")):
        (title, rows), = panels[panel]["axes"].items()
        draw_axis(ax, title, rows, ms=4.2)
    for axes, panel in ((b_axes, "b"), (d_axes, "d")):
        for ax, (title, rows) in zip(axes, panels[panel]["axes"].items()):
            draw_axis(ax, title, rows)

    # ---- letters and plain part names --------------------------------------------------------------------------
    for letter, x, y in (("a", 0.5, top1 - 4.6), ("b", letter_r, top1 - 4.6),
                         ("c", 0.5, top2 - 4.6), ("d", letter_r, top2 - 4.6)):
        S.panel_label(fig, letter, x, y)
        S.text_mm(fig, x + 4.2, y + 0.55, panels[letter]["study"])
    S.save(fig, STEM, exempt_reason="Panels are placed by hand in mm: a and c span the height of the stacked axes "
                                    "of b and d, whose small axes have one, two or four rows.")


def main():
    draw()


if __name__ == "__main__":
    main()
