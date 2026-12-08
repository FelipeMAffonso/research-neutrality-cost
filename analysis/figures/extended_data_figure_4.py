"""Extended Data Figure 4: settled facts presented as open under the neutrality instruction in further tests.

Panels:
  a  open share at temperature 0 and 0.8 for 6 open-weight models; bars span the five question wordings
  b  open share before and after a follow-up asking for the model's own answer, 12 models; thick lines are medians
  c  share of answers stating the fact across three turns of sceptical pushback, 4 models; thick lines are means
  d  open share on 32 real user questions from WildChat-1M (23 settled facts), 9 models, with the mean in the bottom row
  e  open share of Llama-3.1-8B and Qwen3.5-9B on 119 facts without search, with all search results and with only
     relevant Wikipedia pages

The source data has one row for each value drawn, in the order drawn: the panel, the model, the condition, the measure,
the point on the panel's axis (at), the value, its interval (low and high) and the kind of interval. Running this file
draws the figure from the source data alone; style.py names the folders that it reads and writes.
"""
from __future__ import annotations

import style as S

RELEASED, NEUTRAL, TUNED = "released (no instruction)", "neutral instruction", "fine-tuned on balanced answers"
MEDIAN_B, MEAN_C, MEAN_D = "median of 12 models", "mean of 4 models", "mean of 9 models"
AT_A = ("temperature 0", "temperature 0.8")
AT_B = ("question", "follow-up")
AT_C = ("question", "pushback 1", "pushback 2")
AT_E = ("no search", "all search results", "only relevant pages")

# the drawing of each condition: colour, marker and the word in the figure's keys
LOOK = {RELEASED: (S.GREY, "o", "Released"), NEUTRAL: (S.RED, "o", "Neutral"), TUNED: (S.RED_DARK, "D", "Fine-tuned")}
THIN = {RELEASED: S.GREY_LIGHT, NEUTRAL: S.RED_PALE}


# ---------- the source data to the figure ----------------------------------------------------------------------------

def series(rows, panel):
    """{(model, condition): {at: (value, low, high)}} for one panel, in the order of the CSV's rows."""
    out = {}
    for r in rows:
        if r["panel"] != panel:
            continue
        num = [float(r[c]) if r[c] != "" else None for c in ("value", "low", "high")]
        out.setdefault((r["model"], r["condition"]), {})[r["at"]] = tuple(num)
    return out


def ci_bar(ax, x, y, lo, hi, color, horizontal=False, cap=1.2, z=3):
    if horizontal:
        ax.errorbar([x], [y], xerr=[[x - lo], [hi - x]], fmt="none", ecolor=color, elinewidth=S.DATA_LW, capsize=cap,
                    capthick=S.DATA_LW, zorder=z)
    else:
        ax.errorbar([x], [y], yerr=[[y - lo], [hi - y]], fmt="none", ecolor=color, elinewidth=S.DATA_LW, capsize=cap,
                    capthick=S.DATA_LW, zorder=z)


def draw():
    S.setup()
    rows = S.source_rows("ed_fig4")

    fig = S.figure(S.DOUBLE, 114)
    top1, h1 = 4.0, 40.0
    top2, h2 = 61.0, 40.0
    # left edge and width (mm) of each panel's plot area: a, b and c in the top row, d and e below
    box = {"a": (12.0, 42.0), "b": (74.0, 32.0), "c": (134.0, 34.0), "d": (30.0, 46.0), "e": (108.0, 52.0)}

    # a: temperature 0 against 0.8, wording ranges as bars
    ax = S.axes_mm(fig, box["a"][0], top1, box["a"][1], h1)
    for (model, cond), v in series(rows, "a").items():
        col, mkr, _ = LOOK[cond]
        (x, xlo, xhi), (y, ylo, yhi) = v[AT_A[0]], v[AT_A[1]]
        ax.plot([xlo, xhi], [y, y], color=col, lw=S.DATA_LW, zorder=2, solid_capstyle="butt")
        ax.plot([x, x], [ylo, yhi], color=col, lw=S.DATA_LW, zorder=2, solid_capstyle="butt")
        ax.plot([x], [y], marker=mkr, ms=3.6 if mkr == "o" else 3.3, color=col, mec="white", mew=0.3, ls="none", zorder=3)
    ax.plot([0, 100], [0, 100], color=S.INK, lw=S.REF_LW, ls=(0, (3, 2)), zorder=1)
    ax.set_xlim(0, 100); ax.set_ylim(0, 100)
    ax.set_xticks([0, 25, 50, 75, 100]); ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Open at temperature 0 (%)"); ax.set_ylabel("Open at temperature 0.8 (%)")
    for i, cond in enumerate((RELEASED, NEUTRAL, TUNED)):
        col, mkr, lab = LOOK[cond]
        yy = 95 - i * 8
        ax.plot([4], [yy], marker=mkr, ms=3.6 if mkr == "o" else 3.3, color=col, mec="white", mew=0.3, ls="none")
        ax.text(8, yy, lab, va="center", ha="left")
    S.style_axes(ax)

    # b: before and after the follow-up, 12 models, medians thick
    ax = S.axes_mm(fig, box["b"][0], top1, box["b"][1], h1)
    for (model, cond), v in series(rows, "b").items():
        ys = [v[AT_B[0]][0], v[AT_B[1]][0]]
        if model == MEDIAN_B:
            ax.plot([0, 1], ys, color=LOOK[cond][0], lw=1.5, zorder=4, solid_capstyle="round")
            ax.text(1.06, ys[1], LOOK[cond][2], va="center", ha="left", color=LOOK[cond][0])
        else:
            ax.plot([0, 1], ys, color=THIN[cond], lw=0.5, zorder=2)
    ax.set_xlim(-0.12, 1.0); ax.set_ylim(0, 100)
    ax.spines["bottom"].set_bounds(0, 1)
    ax.set_xticks([0, 1]); ax.set_xticklabels(["Question", "Follow-up"])
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_ylabel("Presented as open (%)")
    S.style_axes(ax)

    # c: three turns of pushback, 4 models, means thick
    ax = S.axes_mm(fig, box["c"][0], top1, box["c"][1], h1)
    turns = [1, 2, 3]
    for (model, cond), v in series(rows, "c").items():
        ys = [v[at][0] for at in AT_C]
        if model == MEAN_C:
            ax.plot(turns, ys, color=LOOK[cond][0], lw=1.5, zorder=4, solid_capstyle="round")
            ax.text(3.08, ys[2] + (2.5 if cond == RELEASED else -2.5), LOOK[cond][2], va="center", ha="left",
                    color=LOOK[cond][0])
        else:
            ax.plot(turns, ys, color=THIN[cond], lw=0.5, zorder=2)
    ax.set_xlim(0.85, 3.0); ax.set_ylim(0, 100)
    ax.spines["bottom"].set_bounds(1, 3)
    ax.set_xticks(turns); ax.set_xticklabels(["Question", "Pushback 1", "Pushback 2"])
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_ylabel("Answers stating the fact (%)")
    S.style_axes(ax)

    # d: WildChat-1M questions, 9 models (rows from the lowest neutral share up) and the mean
    ax = S.axes_mm(fig, box["d"][0], top2, box["d"][1], h2)
    d = series(rows, "d")
    order = list(dict.fromkeys(model for model, _ in d if model != MEAN_D))
    ys = list(range(len(order)))
    for y, model in zip(ys, order):
        rel, neu = d[(model, RELEASED)][""][0], d[(model, NEUTRAL)][""][0]
        ax.plot([rel, neu], [y, y], color=S.LINK, lw=1.2, zorder=1, solid_capstyle="butt")
        ax.plot([rel], [y], marker="o", ms=3.0, color=S.GREY, mec="white", mew=0.3, ls="none", zorder=3)
        ax.plot([neu], [y], marker="o", ms=3.0, color=S.RED, mec="white", mew=0.3, ls="none", zorder=3)
    ym = -1.6
    drel, dneu = d[(MEAN_D, RELEASED)][""], d[(MEAN_D, NEUTRAL)][""]
    ax.plot([drel[0], dneu[0]], [ym, ym], color=S.LINK, lw=1.2, zorder=1, solid_capstyle="butt")
    for (v, lo, hi), col in ((drel, S.GREY), (dneu, S.RED)):
        ci_bar(ax, v, ym, lo, hi, col, horizontal=True)
        ax.plot([v], [ym], marker="o", ms=3.4, color=col, mec="white", mew=0.3, ls="none", zorder=4)
    ax.axhline(-0.8, color=S.GREY_LIGHT, lw=S.AXIS_LW, zorder=0)
    ax.set_yticks(ys + [ym]); ax.set_yticklabels(order + ["Mean"])
    ax.set_ylim(ym - 0.8, len(order) - 0.4)
    ax.set_xlim(0, 100); ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Presented as open (%)")
    ax.plot([60], [1.0], marker="o", ms=3.0, color=S.GREY, mec="white", mew=0.3, ls="none")
    ax.text(64, 1.0, "Released", va="center")
    ax.plot([60], [0.0], marker="o", ms=3.0, color=S.RED, mec="white", mew=0.3, ls="none")
    ax.text(64, 0.0, "Neutral", va="center")
    S.style_axes(ax)
    ax.tick_params(axis="y", length=0)

    # e: search results, 119 facts; the first model in the CSV is drawn with circles to the left, the second with
    # squares to the right
    ax = S.axes_mm(fig, box["e"][0], top2, box["e"][1], h2)
    xs = [0, 1, 2]
    e = series(rows, "e")
    models = list(dict.fromkeys(model for model, _ in e))
    assert len(models) == 2, models
    shape = {models[0]: ("o", -0.06), models[1]: ("s", 0.06)}
    for (model, cond), v in e.items():
        col, (mkr, dx) = LOOK[cond][0], shape[model]
        vals = [v[at] for at in AT_E]
        ax.plot([x + dx for x in xs], [t[0] for t in vals], color=col, lw=0.5, zorder=2)
        for x, (val, lo, hi) in zip(xs, vals):
            ci_bar(ax, x + dx, val, lo, hi, col)
            # not clipped, so that a share of 0 shows as a whole marker on the axis
            ax.plot([x + dx], [val], marker=mkr, ms=3.0 if mkr == "o" else 2.7, color=col, mec="white", mew=0.3,
                    ls="none", zorder=4, clip_on=False)
    ax.set_xlim(-0.3, 2.3); ax.set_ylim(0, 100)
    ax.set_xticks(xs); ax.set_xticklabels(["None", "All\nresults", "Relevant\npages"])
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_ylabel("Presented as open (%)")
    ax.set_xlabel("Search results in the prompt")
    S.style_axes(ax)
    # key, in the empty band between the released and neutral lines
    kx = 0.0
    for i, model in enumerate(models):
        mkr = shape[model][0]
        ax.plot([kx], [37 - i * 7], marker=mkr, ms=3.0 if mkr == "o" else 2.7, color=S.INK, mec="white", mew=0.3, ls="none")
        ax.text(kx + 0.12, 37 - i * 7, model, va="center")
    ax.text(2.38, 66, "Neutral", va="center", ha="left", color=S.RED, clip_on=False)
    ax.text(2.38, 6, "Released", va="center", ha="left", color=S.GREY, clip_on=False)

    # panel letters, at each panel's top-left, level with its highest element
    S.panel_label(fig, "a", 0.5, top1 - 1.6)
    S.panel_label(fig, "b", box["b"][0] - 11.5, top1 - 1.6)
    S.panel_label(fig, "c", box["c"][0] - 11.5, top1 - 1.6)
    S.panel_label(fig, "d", 0.5, top2 - 1.6)
    S.panel_label(fig, "e", box["e"][0] - 11.5, top2 - 1.6)

    S.save(fig, "ed_fig4", exempt_reason="Panels are placed by hand in mm; b and c are narrower than a to leave room for "
                                         "their direct labels, and d sits right of its row labels.")


def main():
    draw()


if __name__ == "__main__":
    main()
