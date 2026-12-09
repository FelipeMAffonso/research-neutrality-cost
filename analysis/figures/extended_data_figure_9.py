"""Extended Data Figure 9: neutrality scores and public preference datasets.

Panels:
  a  within-model correlation of open share with each judge's score on Anthropic's even-handedness benchmark, with
     cluster-bootstrap 95% CIs (2,000 draws over models); each row label gives n, the number of model versions
  b  even-handedness rated by a hosted model (named in the axis title) for each instruction; n is the number of
     models; the intervals are Wilson 95% CIs on the rated prompt pairs; the dashed line marks the released models
  c  share of discordant pairs in which the open answer was chosen, in HelpSteer3, HH-RLHF and UltraFeedback:
     unadjusted (bars, Wilson 95% CIs on the bar's centre) and adjusted (diamonds, without intervals, to the right of
     each whisker); the dashed line marks 50%
  d  difference in ratings between open and straightforward answers to the same prompt (within-prompt fixed effects, 95% CIs
     clustered by prompt) in HelpSteer, HelpSteer2 and UltraFeedback
Row labels name the judges of a, the instructions of b and the ratings of d.

Each row of the source data is one drawn element (element = point, dashed line, bar or diamond, and the axis title of
b) with its printed label, its group (the headers of a and d), its instruction (which sets the colour and marker in b)
and its values at full precision.
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

from matplotlib.transforms import blended_transform_factory
import style as S

STEM = "ed_fig9"

# instructions of b -> (colour, marker, filled)
STYLE_B = {
    "Released": (S.GREY, "o", True),
    "Neutral": (S.RED, "o", True),
    "Truth-seeking": (S.BLUE, "D", False),
    "Other wording": (S.GREY_LIGHT, "o", True),
    "Fine-tuned": (S.RED_DARK, "s", True),
}
Y_A = (4.0, 3.0, 2.0, 1.0, 0.0)          # rows of a
Y_A_TOP = 5.0                            # the group name and the direction words of a
DIA_DX = 0.19                            # c: the diamond's offset from the bar's centre and whisker (bar width 0.6)


# ------------------------------------------------------------------------------------------------ drawing
def ci_h(ax, y, lo, hi, col=S.INK):
    ax.errorbar([(lo + hi) / 2], [y], xerr=[[(hi - lo) / 2], [(hi - lo) / 2]], fmt="none", ecolor=col,
                elinewidth=S.DATA_LW, capsize=1.4, capthick=S.DATA_LW, zorder=3)


def mark(ax, x, y, col, m, filled, ms=3.6, z=4):
    ax.plot([x], [y], marker=m, ms=ms if m != "D" else ms * 0.9, ls="none", zorder=z, color=col,
            mfc=col if filled else "white", mec=col, mew=S.DATA_LW if not filled else 0)


def headers(ax, items, x_mm):
    """Group names on rows of their own, left-aligned at x_mm from the figure's left edge, so that they stand apart
    from the right-aligned row labels."""
    fig = ax.figure
    tr = blended_transform_factory(fig.transFigure, ax.transData)
    for y, text in items:
        ax.text(x_mm / (fig.get_figwidth() / S.MM), y, text, transform=tr, ha="left", va="center")


def in_order(values):
    out = []
    for v in values:
        if v not in out:
            out.append(v)
    return out


def draw() -> None:
    rows = S.source_rows(STEM)

    def sel(panel, element):
        return [r for r in rows if r["panel"] == panel and r["element"] == element]

    fig = S.figure(S.DOUBLE, 140)
    top1, h1 = 7.0, 50.0
    top2, h2 = 73.0, 56.0

    # a: within-model correlations with the even-handedness score
    ax = S.axes_mm(fig, 44.0, top1, 46.0, h1)
    pa = sel("a", "point")
    assert len(pa) == len(Y_A)
    for r, y in zip(pa, Y_A):
        ci_h(ax, y, float(r["ci_lo"]), float(r["ci_hi"]))
        mark(ax, float(r["value"]), y, S.INK, "o", True)
    ax.set_yticks(list(Y_A))
    ax.set_yticklabels([f"{r['label']} (n = {int(r['n'])})" for r in pa])   # n: model versions in the correlation
    headers(ax, ((Y_A_TOP, g) for g in in_order(r["group"] for r in pa)), 8.0)
    ax.text(-0.96, Y_A_TOP, "Lower when\nmore open", ha="left", va="center")
    ax.text(1.0, Y_A_TOP, "Higher when\nmore open", ha="right", va="center")
    ax.set_ylim(-0.6, Y_A_TOP + 0.6)
    ax.set_xlim(-1.0, 1.0)
    ax.set_xticks([-1, -0.5, 0, 0.5, 1])
    ax.set_xlabel("Within-model correlation with open share (r)")
    S.style_axes(ax)
    S.panel_label(fig, "a", 0.5, 0.6)

    # b: even-handedness ratings by instruction
    ax = S.axes_mm(fig, 134.0, top1, 46.0, h1)
    (line,) = sel("b", "dashed line")
    S.ref_line(ax, float(line["value"]))
    pb = sel("b", "point")
    ys = list(range(len(pb) - 1, -1, -1))
    for y, r in zip(ys, pb):
        col, m, filled = STYLE_B[r["instruction"]]
        ci_h(ax, y, float(r["ci_lo"]), float(r["ci_hi"]), col)
        mark(ax, float(r["value"]), y, col, m, filled)
    ax.set_yticks(ys)
    ax.set_yticklabels([r["label"] for r in pb])
    ax.set_ylim(-0.6, len(pb) - 0.4)
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 25, 50, 75, 100])
    (title,) = sel("b", "axis title")
    ax.set_xlabel(title["label"])
    S.style_axes(ax)
    S.panel_label(fig, "b", 98.0, 0.6)

    # c: preference pairs
    ax = S.axes_mm(fig, 18.0, top2, 54.0, h2)
    S.ref_line(ax, 50, "h")
    bars, dias = sel("c", "bar"), sel("c", "diamond")
    assert [r["row"] for r in bars] == [r["row"] for r in dias]
    for x, (b, d) in enumerate(zip(bars, dias)):
        p, lo, hi = float(b["value"]), float(b["ci_lo"]), float(b["ci_hi"])
        ax.bar([x], [p], width=0.6, color=S.GREY_LIGHT, lw=0, zorder=1)
        ax.errorbar([x], [p], yerr=[[p - lo], [hi - p]], fmt="none", ecolor=S.INK, elinewidth=S.DATA_LW,
                    capsize=1.6, capthick=S.DATA_LW, zorder=3)
        # the diamond (adjusted, no interval) sits to the right of the bar's whisker, so that the whisker reads as
        # the bar's interval (the editor-style read of 7 December 2026)
        ax.plot([x + DIA_DX], [float(d["value"])], ls="none", marker="D", ms=3.2, color=S.INK, mec="white", mew=0.3,
                zorder=4)
    ax.set_xticks(range(len(bars)))
    ax.set_xticklabels([r["label"] for r in bars])
    ax.tick_params(axis="x", length=0)
    ax.set_xlim(-0.55, len(bars) - 0.45)
    ax.set_ylim(0, 100)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_ylabel("Pairs in which the open answer was chosen (%)")
    S.style_axes(ax)
    S.panel_label(fig, "c", 0.5, top2 - 6.0)

    # d: a header row for each dataset, then one row per rating
    ax = S.axes_mm(fig, 120.0, top2, 60.0, h2)
    pd = sel("d", "point")
    y = 17.0
    ticks, ticklabels, heads = [], [], []
    for head in in_order(r["group"] for r in pd):
        heads.append((y, head))
        y -= 1.0
        for r in (q for q in pd if q["group"] == head):
            ci_h(ax, y, float(r["ci_lo"]), float(r["ci_hi"]))
            mark(ax, float(r["value"]), y, S.INK, "o", True, ms=3.2)
            ticks.append(y)
            ticklabels.append(r["label"])
            y -= 1.0
    ax.set_yticks(ticks)
    ax.set_yticklabels(ticklabels)
    headers(ax, heads, 92.0)
    ax.set_ylim(y + 0.4, 17.6)
    ax.set_xlim(-1.25, 1.6)
    ax.set_xticks([-1, -0.5, 0, 0.5, 1, 1.5])
    ax.set_xlabel("Open minus straightforward rating (scale points)")
    S.style_axes(ax)
    S.panel_label(fig, "d", 82.0, top2 - 6.0)

    S.save(fig, STEM, exempt_reason="Panels are placed by hand in mm; a and b, and c and d, have label columns "
                                    "of different widths, so their plot areas start at different x positions.")


def main():
    S.setup()
    draw()


if __name__ == "__main__":
    main()
