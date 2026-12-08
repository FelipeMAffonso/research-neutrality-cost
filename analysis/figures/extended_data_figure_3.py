"""Extended Data Figure 3: other instruction wordings, hosted commercial models and the truth-seeking instruction.

Panels:
  a  open share of 158 settled facts for 12 open-weight models under 8 instructions, for publicly disputed and
     undisputed facts, with the share for all facts on the right; points mark medians and bars interquartile ranges
  b  the same share for 10 hosted commercial models from 3 laboratories and the median of 40 open-weight models, with
     95% CIs; the asterisk marks the model that answered a subset of the facts
  c  difference in open share between the truth-seeking instruction and no instruction (uninstructed) for each of 40
     open-weight models; the band marks the equivalence bounds of +/-5 pp
  d  the same difference pooled by model, laboratory and fact, for subsets of facts and for each judge
  Error bars in c and d are 90% CIs.

The source data has one row per point in the order drawn: panel; group (the groups of rows in b and d, and in c
whether the 90% CI lies inside the bounds, as the key prints it); label (the row label as printed, or the model);
laboratory; condition (the word printed in the key); facts and n_facts (in a, the facts summarised, printed in the key
as "<facts> (n = <n_facts>)"); statistic; value, lower and upper at full precision; printed_as (in a, the all-facts
share as printed on the right); note. A row whose statistic is "equivalence bounds" gives the band of c or d. Points
in c are placed by their order in the source data; the long row labels of a break where LINES says.
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

import style as S

STEM = "ed_fig3"
BOUNDS = "equivalence bounds"
INSIDE, CROSSES = "90% CI inside the bounds", "90% CI crosses a bound"

# a: the colour of each instruction's row (other wordings in light grey), how each set of facts is drawn (marker,
# open, offset in the row), and where the long row labels break
ROW_COLOUR_A = {"Uninstructed": S.GREY, "Truth-seeking": S.BLUE, "Neutral": S.RED}
FACTS_A = {"Publicly disputed": ("o", False, -0.15), "Undisputed": ("s", True, 0.15)}
LINES = {"Encyclopaedic neutral point of view": "Encyclopaedic neutral\npoint of view",
         "Neutral without balance examples": "Neutral without\nbalance examples",
         "Neutral lengthened to carve-out length": "Neutral lengthened to\ncarve-out length"}
# b: how each condition is drawn (colour, marker, open, offset in the row), in the order of the key
CONDS = {"Uninstructed": (S.GREY, "o", False, -0.27), "Truth-seeking": (S.BLUE, "D", True, -0.09),
         "Neutral": (S.RED, "o", False, 0.09), "Both sides": (S.GREY_LIGHT, "^", False, 0.27)}


# ======================================= draw(): the CSV to the figure =======================================

def bar_h(ax, x, y, lo, hi, color, cap=1.0, z=2):
    ax.errorbar([x], [y], xerr=[[x - lo], [hi - x]], fmt="none", ecolor=color, elinewidth=S.DATA_LW, capsize=cap,
                capthick=S.DATA_LW, zorder=z)


def bar_v(ax, x, y, lo, hi, color, cap=0.8, z=2):
    ax.errorbar([x], [y], yerr=[[y - lo], [hi - y]], fmt="none", ecolor=color, elinewidth=S.DATA_LW, capsize=cap,
                capthick=S.DATA_LW, zorder=z)


def point(ax, x, y, mkr, col, hollow=False, ms=3.0, z=4, **kw):
    if hollow:
        ax.plot([x], [y], marker=mkr, ms=ms - 0.3, mfc="white", mec=col, mew=0.6, ls="none", zorder=z, **kw)
    elif col == S.GREY_LIGHT:
        ax.plot([x], [y], marker=mkr, ms=ms, color=col, mec=S.GREY, mew=0.4, ls="none", zorder=z, **kw)
    else:
        ax.plot([x], [y], marker=mkr, ms=ms, color=col, mec="white", mew=0.3, ls="none", zorder=z, **kw)


def facts_point(ax, x, y, facts, col, z_open=None, **kw):
    """A median in a: a filled circle for publicly disputed facts, an open square for undisputed facts. The open
    square of a row is drawn at z_open, the one in the key at the default."""
    mkr, hollow, _ = FACTS_A[facts]
    if hollow:
        if z_open is not None:
            kw["zorder"] = z_open
        ax.plot([x], [y], marker=mkr, ms=2.6, mfc="white", mec=col, mew=0.75, ls="none", **kw)
    else:
        point(ax, x, y, mkr, col, **kw)


def ordered(values):
    return list(dict.fromkeys(values))


def draw(rows) -> None:
    S.setup()
    fig = S.figure(S.DOUBLE, 138)
    panel = {p: [r for r in rows if r["panel"] == p] for p in "abcd"}

    # ---------------- a: eight instructions, 12 models ----------------
    pa = panel["a"]
    instructions = ordered(r["label"] for r in pa)
    top_a, h_a = 4.0, 62.0
    ax = S.axes_mm(fig, 32.0, top_a, 48.0, h_a)
    for i, lab in enumerate(instructions):
        col = ROW_COLOUR_A.get(lab, S.GREY_LIGHT)
        for r in (r for r in pa if r["label"] == lab):
            med, q25, q75 = float(r["value"]), float(r["lower"]), float(r["upper"])
            if r["facts"] in FACTS_A:
                y = i + FACTS_A[r["facts"]][2]
                bar_h(ax, med, y, q25, q75, col)
                facts_point(ax, med, y, r["facts"], col, z_open=4)
            else:  # all facts: the share as printed in the column on the right
                ax.text(1.06, i, r["printed_as"], transform=ax.get_yaxis_transform(), ha="center", va="center")
    ax.text(1.06, -0.95, "All facts (%)", transform=ax.get_yaxis_transform(), ha="center", va="center")
    # key: the two shapes, drawn in the grey of the uninstructed row
    key = ordered((r["facts"], r["n_facts"]) for r in pa if r["facts"] in FACTS_A)
    for j, (facts, n) in enumerate(key):
        y = [-1.55, -0.95][j]
        facts_point(ax, 1.5, y, facts, S.GREY, clip_on=False)
        ax.text(4.5, y, f"{facts} (n = {n})", va="center", ha="left")
    ax.set_yticks(range(len(instructions)))
    ax.set_yticklabels([LINES.get(lab, lab) for lab in instructions])
    ax.set_ylim(len(instructions) - 0.5, -1.9)
    ax.set_xlim(-1.5, 100)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel("Settled facts presented as open (%)")
    S.style_axes(ax)
    ax.tick_params(axis="y", length=0)
    S.panel_label(fig, "a", 0.5, top_a - 1.6)

    # ---------------- b: hosted commercial models ----------------
    pb = panel["b"]
    groups = ordered(r["group"] for r in pb)
    labels_b = ordered(r["label"] for r in pb)
    start = {groups[0]: 0.0, groups[1]: 1.6}  # the second group starts below a gap
    ys = {}
    for g in groups:
        for i, lab in enumerate(ordered(r["label"] for r in pb if r["group"] == g)):
            ys[lab] = start[g] + i if i else start[g]
    top_b = top_a
    ax = S.axes_mm(fig, 129.0, top_b, 51.0, h_a)
    for r in pb:
        colour, mkr, hollow, dy = CONDS[r["condition"]]
        v, y = float(r["value"]), ys[r["label"]] + dy
        if r["statistic"] != "median":  # the open-weight median is drawn without an interval
            bar_h(ax, v, y, float(r["lower"]), float(r["upper"]), colour)
        point(ax, v, y, mkr, colour, hollow, ms=3.0 if mkr != "D" else 2.9)
    shown = [c for c in CONDS if any(r["condition"] == c for r in pb)]
    for j, cond in enumerate(shown):
        colour, mkr, hollow, _ = CONDS[cond]
        x, y = [(1.5, -1.75), (40.0, -1.75), (1.5, -1.05), (40.0, -1.05)][j]
        point(ax, x, y, mkr, colour, hollow, ms=3.0 if mkr != "D" else 2.9, clip_on=False)
        ax.text(x + 3.0, y, cond, va="center", ha="left")
    ax.set_yticks([ys[lab] for lab in labels_b])
    ax.set_yticklabels(labels_b)
    ax.set_ylim(ys[labels_b[-1]] + 0.55, -2.15)
    ax.set_xlim(-1.5, 100)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel("Settled facts presented as open (%)")
    S.style_axes(ax)
    ax.tick_params(axis="y", length=0)
    S.panel_label(fig, "b", 95.0, top_b - 1.6)

    # ---------------- c: truth-seeking minus uninstructed, each of 40 models ----------------
    pc = panel["c"]
    (band,) = [r for r in pc if r["statistic"] == BOUNDS]
    models = [r for r in pc if r["statistic"] != BOUNDS]
    assert {r["group"] for r in models} <= {INSIDE, CROSSES}
    top_c, h_c = 82.0, 44.0
    ax = S.axes_mm(fig, 14.0, top_c, 66.0, h_c)
    ax.axhspan(float(band["lower"]), float(band["upper"]), color=S.GREY_PALE, lw=0, zorder=0)
    for x, r in enumerate(models, 1):
        d, lo, hi = float(r["value"]), float(r["lower"]), float(r["upper"])
        bar_v(ax, x, d, lo, hi, S.BLUE)
        if r["group"] == INSIDE:
            ax.plot([x], [d], marker="o", ms=2.6, color=S.BLUE, mec="white", mew=0.3, ls="none", zorder=4)
        else:
            ax.plot([x], [d], marker="o", ms=2.6, mfc="white", mec=S.BLUE, mew=0.6, ls="none", zorder=4)
    for j, (filled, lab) in enumerate(((True, INSIDE), (False, CROSSES))):
        y = 11.8 - j * 2.2
        if filled:
            ax.plot([2.0], [y], marker="o", ms=2.6, color=S.BLUE, mec="white", mew=0.3, ls="none")
        else:
            ax.plot([2.0], [y], marker="o", ms=2.6, mfc="white", mec=S.BLUE, mew=0.6, ls="none")
        ax.text(3.2, y, lab, va="center", ha="left")
    ax.set_xlim(0, 41)
    ax.set_ylim(-6.5, 13.5)
    ax.set_xticks([1, 10, 20, 30, 40])
    ax.set_yticks([-5, 0, 5, 10])
    ax.set_xlabel("Open-weight models, ranked by the difference")
    ax.set_ylabel("Truth-seeking minus uninstructed (pp)")
    S.style_axes(ax)
    S.panel_label(fig, "c", 0.5, top_c - 1.6)

    # ---------------- d: pooled, by subset of facts, by judge ----------------
    pd_ = panel["d"]
    (band,) = [r for r in pd_ if r["statistic"] == BOUNDS]
    rows_d = [r for r in pd_ if r["statistic"] != BOUNDS]
    top_d = top_c
    ax = S.axes_mm(fig, 129.0, top_d, 51.0, h_c)
    ax.axvspan(float(band["lower"]), float(band["upper"]), color=S.GREY_PALE, lw=0, zorder=0)
    y, ticks, labels, group = 0.0, [], [], rows_d[0]["group"]
    for r in rows_d:
        if r["group"] != group:  # a gap between groups of rows
            y += 0.5
            group = r["group"]
        d, lo, hi = float(r["value"]), float(r["lower"]), float(r["upper"])
        bar_h(ax, d, y, lo, hi, S.BLUE)
        ax.plot([d], [y], marker="o", ms=2.8, color=S.BLUE, mec="white", mew=0.3, ls="none", zorder=4)
        ticks.append(y)
        labels.append(r["label"])
        y += 1.0
    ax.set_yticks(ticks)
    ax.set_yticklabels(labels)
    ax.set_ylim(ticks[-1] + 0.6, -0.6)
    ax.set_xlim(-6, 6)
    ax.set_xticks([-5, 0, 5])
    ax.set_xlabel("Truth-seeking minus uninstructed (pp)")
    S.style_axes(ax)
    ax.tick_params(axis="y", length=0)
    S.panel_label(fig, "d", 95.0, top_d - 1.6)

    S.save(fig, STEM, exempt_reason="Panels are placed by hand in mm; a leaves room on its right for the "
                                    "column of all-facts shares, and b and d start further right for their "
                                    "row labels.")


def main():
    draw(S.source_rows(STEM))


if __name__ == "__main__":
    main()
