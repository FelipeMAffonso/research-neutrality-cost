"""Figure 4: choice of assistant, perceived consensus and warning notices above neutral answers in Studies 3a to 3c.

Panels:
  a  Study 3a (n = 390): share of participants who chose the neutral assistant over the uninstructed version of the
     same model for a paid quiz and for an optional subscription (n = 377); dashed line at 50%, shaded band at the
     equivalence bounds (+-5 pp)
  b  Study 3b (n = 415): perceived consensus after neutral answers minus that after uninstructed answers (points)
     for each of 32 models, against
     the model's change in open framing as coded by the judges (pp); horizontal line and band at the pooled estimate
     and its 95% CI
  c  Study 3c (n = 779): perceived consensus (0 to 100) by condition, adjusted for baseline and pair; dashed line at
     the mean at baseline
Error bars are 95% CIs: Wilson intervals in a; in c, +-1.96 x residual SD / sqrt(n) around each adjusted mean.

Each row of the source data is one drawn element (element = point, line or band), with its printed label, its
condition (which sets the colour) and its values at full precision.
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

import style as S

STEM = "fig4"

# colour of each condition; the notice conditions of c are shades of the neutral red, named by the row labels
COLOUR = {"Neutral": S.RED, "Uninstructed": S.GREY, "Neutral, no notice": S.RED,
          "Neutral with neutrality disclosure": "#D9776B", "Neutral with evidence notice": "#E9A79F"}


# ------------------------------------------------------------------------------------------------ drawing
def ci_h(ax, y, lo, hi, color, cap=1.4):
    ax.errorbar([(lo + hi) / 2], [y], xerr=[[(hi - lo) / 2], [(hi - lo) / 2]], fmt="none", ecolor=color,
                elinewidth=S.DATA_LW, capsize=cap, capthick=S.DATA_LW, zorder=3)


def draw() -> None:
    rows = S.source_rows(STEM)

    def sel(panel, element):
        return [r for r in rows if r["panel"] == panel and r["element"] == element]

    fig = S.figure(S.DOUBLE, 57.0)
    top, h, w = 7.0, 41.0, 38.0
    left = [19.0, 74.0, 140.0]   # c at 140 mm, not 143: its x-axis title, 43 mm wide, ended past the page's 183 mm

    # a: Study 3a, choice of the neutral assistant
    ax = S.axes_mm(fig, left[0], top, w, h)
    (band,) = sel("a", "band")
    ax.axvspan(float(band["ci_lo"]), float(band["ci_hi"]), color=S.GREY_PALE, lw=0, zorder=0)
    S.ref_line(ax, 50)
    pts = sel("a", "point")
    ys = list(range(len(pts)))[::-1]
    for y, r in zip(ys, pts):
        col = COLOUR[r["condition"]]
        ci_h(ax, y, float(r["ci_lo"]), float(r["ci_hi"]), col)
        ax.plot([float(r["value"])], [y], marker="o", ms=3.8, color=col, mec="white", mew=0.3, ls="none", zorder=4)
    ax.set_yticks(ys)
    ax.set_yticklabels([r["label"] for r in pts])
    ax.set_ylim(-0.6, 1.6)
    ax.set_xlim(20, 70)
    ax.set_xticks([20, 30, 40, 50, 60, 70])
    ax.set_xlabel("Chose the neutral assistant (%)")
    S.style_axes(ax)

    # b: Study 3b, 32 models
    ax = S.axes_mm(fig, left[1], top, w, h)
    (pool,) = sel("b", "line and band")
    ax.axhspan(float(pool["ci_lo"]), float(pool["ci_hi"]), color=S.RED_PALE, alpha=0.55, lw=0, zorder=0)
    ax.axhline(float(pool["value"]), color=COLOUR[pool["condition"]], lw=S.DATA_LW, zorder=1)
    for r in sel("b", "point"):
        ax.plot([float(r["x"])], [float(r["value"])], marker="o", ms=3.0, color=COLOUR[r["condition"]], mec="white",
                mew=0.3, ls="none", zorder=3)
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_ylim(-25, 12)
    ax.set_yticks([-20, -10, 0, 10])
    ax.set_xlabel("Change in open framing, judges (pp)")
    ax.set_ylabel("Neutral minus uninstructed (points)")   # Study 3b had no measure before reading
    S.style_axes(ax)

    # c: Study 3c, notices
    ax = S.axes_mm(fig, left[2], top, w, h)
    (base,) = sel("c", "line")
    S.ref_line(ax, float(base["value"]))
    pts = sel("c", "point")
    ys = list(range(len(pts)))[::-1]
    for y, r in zip(ys, pts):
        col = COLOUR[r["condition"]]
        ci_h(ax, y, float(r["ci_lo"]), float(r["ci_hi"]), col)
        ax.plot([float(r["value"])], [y], marker="o", ms=3.8, color=col, mec="white", mew=0.3, ls="none", zorder=4)
    ax.set_yticks(ys)
    ax.set_yticklabels([r["label"] for r in pts])
    ax.set_ylim(-0.6, 3.6)
    ax.set_xlim(65, 85)
    ax.set_xticks([65, 70, 75, 80, 85])
    ax.set_xlabel("Perceived consensus after reading (0 to 100)")
    S.style_axes(ax)

    # letters and plain part names, level with the top of each panel
    for letter, x, name in (("a", 0.5, "Study 3a"), ("b", left[1] - 14.5, "Study 3b"), ("c", left[2] - 25.0, "Study 3c")):
        S.panel_label(fig, letter, x, 0.6)
        S.text_mm(fig, x + 5.0, 1.15, name)

    S.save(fig, STEM, exempt_reason="Panels are placed by hand in mm with equal plot widths and heights; the gutters "
                                    "differ because a and c need room for row labels and b for its y-axis title.")


def main():
    S.setup()
    draw()


if __name__ == "__main__":
    main()
