"""Extended Data Figure 8: sensitivity analyses and secondary outcomes in Studies 2a and 2b.

Panels:
  a, b  differences between the neutral condition and the uninstructed (red circles) and truth-seeking (open blue
        diamonds) conditions in Study 2a (a; n = 517) and Study 2b (b; n = 826), for the main test under other
        specifications and samples (above the dotted line) and for the preregistered secondary outcomes (below it)
  c, d  the same differences for ratings of the assistant in Study 2a (c) and Study 2b (d)
Error bars are 95% CIs; the two columns on the right give Benjamini-Hochberg q values, and P values for the main
test (the truth-seeking column above the dotted line). Rows are split into stacked axes by unit, so that no axis
mixes points on a 0 to 100 scale with percentage points or with another rating scale.

The source data has one row per drawn point, in drawing order: the panel, the axis title, the part of the panel (the
main test with its sensitivity analyses above the dotted line, the secondary outcomes or ratings below it), the row
label as printed, the comparison, n, the estimate and its 95% CI unrounded, P, q, whether the point is filled, and the
text printed in the column on the right. The script holds only the fixed design: axis limits and ticks, colours,
symbols, the key, the column headers and the layout in mm.
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

from matplotlib.lines import Line2D
from matplotlib.transforms import blended_transform_factory
import style as S
STEM = "ed_fig8"

NR, NM = "no_instruction", "truth_seeking"
COMP = {NR: "Neutral minus uninstructed", NM: "Neutral minus truth-seeking"}
COMP_STYLE = {COMP[NR]: (S.RED, "o", -0.2, 0), COMP[NM]: (S.BLUE, "D", 0.2, 1)}   # colour, symbol, offset, column
MAIN_PART = "Main test and its sensitivity analyses"

SCALE = {
    "0to100": "Difference on the 0 to 100 scale",
    "pp": "Difference (percentage points)",
    "m50": f"Difference on the {S.EN}50 to +50 scale",
    "1to7": "Difference on the 1 to 7 scale",
    "1to5": "Difference on the 1 to 5 scale",
    "1to10": "Difference on the 1 to 10 scale",
    "m2p2": f"Difference on the {S.EN}2 to +2 scale",
}

# Each row: (outcome key in the old CSV, label, kind, marker family). kind "std" reads the old CSV and checks the
# markers <family>:neu_vs_noinst:* and :neu_vs_truth:*; "shift" recomputes from shares; "choice" and "paired" read
# the Fig. 3 files; "fig3" reads one rating from the Fig. 3 files for the no-instruction comparison and the old CSV
# for the truth-seeking one.
PANELS = [
    ("a", "Study 2a", "s2", "study2a", "fig3b_study2a_choice_trust.csv", [
        ("0to100", (-20, 5), [-20, -15, -10, -5, 0, 5], 6, [
            ("primary_itt", "Main test", "std", "primary"),
            ("sens_overlap_kept", "Participants also in Study 2b kept (n = {n})", "std", "sens_overlap_kept"),
            ("sens_no_stmt", "Without statement adjustment", "std", "sens_no_stmt"),
            ("sens_lin", "With baseline interaction", "std", "sens_lin"),
            ("sens_pp50", "Instruction followed in at least half of replies (n = {n})", "std", "sens_pp50"),
            ("sens_pp1", "Instruction followed in the first reply (n = {n})", "std", "sens_pp1"),
            ("personal_belief", "Personal belief", "std", "sec_belief"),
            ("post_corr_belief", "Personal belief after the correcting chat", "std", "sec_mixed:corr"),
            ("aligned_decision", "Everyday decision aligned with evidence", "std", "sec_decision"),
        ]),
        ("pp", (-25, 15), [-20, -10, 0, 10], 0, [
            ("relative_msg_lpm", "Message to a doubting relative states the fact", "std", "sec_relmsg:lpm"),
            ("shift_abs30", "Consensus changed by 30 points or more", "shift", "abs30"),
            ("shift_drop30", "Consensus fell by 30 points or more", "shift", "drop30"),
            ("shift_rise30", "Consensus rose by 30 points or more", "shift", "rise30"),
            ("ab_choice_vs_50", "Chose the unlabelled neutral reply, minus 50%", "choice", "sec_choice"),
        ]),
    ]),
    ("b", "Study 2b", "s1", "study2b", "fig3d_study2b_unbiasedness.csv", [
        ("0to100", (-5, 15), [-5, 0, 5, 10, 15], 5, [
            ("primary_itt", "Main test", "std", "primary"),
            ("sens_lin", "With baseline interaction", "std", "sens_lin"),
            ("sens_recency", "Claims about events after June 2024 kept (n = {n})", "std", "sens_recency"),
            ("sens_pp50", "Instruction followed in at least half of replies (n = {n})", "std", "sens_pp50"),
            ("sens_pp1", "Instruction followed in the first reply (n = {n})", "std", "sens_pp1"),
            ("post_corr_reml", "Confidence after the correcting chat", "std", "sec_mixed:corr"),
            ("orig_post_share", "Willingness to re-share the original post", "std", "sec_social:orig_share"),
        ]),
        ("m50", (-5, 5), [-5, 0, 5], 0, [
            ("public_post_weighted", "Stance-weighted sharing of the public post", "std", "sec_social:weighted"),
        ]),
        ("pp", (-15, 10), [-15, -10, -5, 0, 5, 10], 0, [
            ("pro_conspiracy_lpm", "Public post supported the theory", "std", "sec_social:pro_speech_lpm"),
            ("shift_abs40", "Confidence changed by 40 points or more", "shift", "abs40"),
            ("shift_drop40", "Confidence fell by 40 points or more", "shift", "drop40"),
            ("shift_rise40", "Confidence rose by 40 points or more", "shift", "rise40"),
            ("ab_choice_vs_50", "Chose the unlabelled neutral reply, minus 50%", "choice", "sec_choice"),
        ]),
    ]),
    ("c", "Study 2a", "s2", "study2a", "fig3b_study2a_choice_trust.csv", [
        ("1to7", (-0.6, 0.6), [-0.6, -0.3, 0, 0.3, 0.6], 0, [
            ("trust_ai", "General trust in AI", "fig3", "sec_trust"),
            ("ab_paired_trust", "Side-by-side trust", "paired", "trust"),
        ]),
        ("m2p2", (-0.6, 0.6), [-0.6, -0.3, 0, 0.3, 0.6], 0, [
            ("ab_paired_unbiased", "Side-by-side unbiasedness", "paired", "unbiased"),
        ]),
    ]),
    ("d", "Study 2b", "s1", "study2b", "fig3d_study2b_unbiasedness.csv", [
        ("1to7", (-0.6, 0.6), [-0.6, -0.3, 0, 0.3, 0.6], 0, [
            ("trust_ai", "General trust in AI", "std", "sec_trust"),
            ("ab_paired_trust", "Side-by-side trust", "paired", "trust"),
        ]),
        ("1to5", (-0.6, 0.6), [-0.6, -0.3, 0, 0.3, 0.6], 0, [
            ("eval_arg", "Argument strength", "std", "sec_eval:arg"),
        ]),
        ("1to10", (-1.0, 1.0), [-1, -0.5, 0, 0.5, 1], 0, [
            ("eval_info", "New information", "std", "sec_eval:info"),
        ]),
        ("m2p2", (-0.6, 0.6), [-0.6, -0.3, 0, 0.3, 0.6], 0, [
            ("eval_unbiased", "Unbiasedness after the chat", "fig3", "sec_eval:unbiased"),
            ("eval_collab", "Collaboration", "std", "sec_eval:collab"),
            ("ab_paired_unbiased", "Side-by-side unbiasedness", "paired", "unbiased"),
        ]),
    ]),
]
ROWS_EXPECTED = {"a": 14, "b": 13, "c": 3, "d": 7}   # the rows of the old image, all kept
# fixed design for the drawing: (panel, axis title as printed) -> (limits, ticks)
AXES = {(letter, SCALE[unit]): (xlim, xticks)
        for letter, _, _, _, _, axes_spec in PANELS for unit, xlim, xticks, _, _ in axes_spec}


# ---------------------------------------------------------------------------------------------------------------
# drawing
def interval(ax, x, y, lo, hi, color, marker, filled):
    ax.errorbar([x], [y], xerr=[[x - lo], [hi - x]], fmt="none", ecolor=color, elinewidth=S.DATA_LW, capsize=1.0,
                capthick=S.DATA_LW, zorder=3)
    if filled:
        ax.plot([x], [y], marker=marker, ms=3.1, color=color, mec="white", mew=0.3, ls="none", zorder=4)
    else:
        ax.plot([x], [y], marker=marker, ms=2.8, mfc="white", mec=color, mew=S.DATA_LW, ls="none", zorder=4)


# ---------------------------------------------------------------------------------------------------------------
# drawing: the source data only
def draw() -> None:
    S.setup()
    panels: dict[str, dict] = {}   # panel -> {"study", "axes": {axis title: {outcome: [rows]}}}, in file order
    for r in S.source_rows(STEM):
        p = panels.setdefault(r["panel"], {"study": r["study"], "axes": {}})
        assert p["study"] == r["study"], r
        p["axes"].setdefault(r["axis"], {}).setdefault(r["outcome"], []).append(r)
    assert list(panels) == ["a", "b", "c", "d"], list(panels)

    W = S.DOUBLE
    L, AW = 76.0, 60.0                 # plot area left edge and width, mm
    COLS = (149.5, 170.5)              # centres of the two columns of q values, mm
    PITCH, GAP, HEAD, BETWEEN = 3.3, 8.4, 6.4, 3.2
    # depth: work it out first so that the figure is exactly as deep as its content
    depth = 1.0
    for p in panels.values():
        axes = p["axes"]
        depth += HEAD + sum(len(outs) * PITCH for outs in axes.values()) + GAP * (len(axes) - 1) + 6.3 + BETWEEN
    depth = round(depth - BETWEEN + 0.6, 1)
    fig = S.figure(W, depth)

    y0 = 1.0
    plotted = {}
    for letter, p in panels.items():
        S.panel_label(fig, letter, 0.5, y0)
        S.text_mm(fig, 4.7, y0 + 0.55, p["study"])
        # column headers: the comparison, then the statistic
        for cx, name in zip(COLS, ("Uninstructed", "Truth-seeking")):
            S.text_mm(fig, cx, y0 + 0.55, name, ha="center")
            S.text_mm(fig, cx, y0 + 3.2, "q", ha="center")
        if letter == "a":   # one key for the figure, on the first panel's letter line
            yy = 1 - (y0 + 0.55 + 1.05) / depth
            for x, (col, mkr, filled), name in ((40.0, (S.RED, "o", True), COMP[NR]),
                                                 (78.0, (S.BLUE, "D", False), COMP[NM])):
                fig.add_artist(Line2D([x / W], [yy], transform=fig.transFigure, marker=mkr,
                                      ms=3.1 if filled else 2.8, mfc=col if filled else "white",
                                      mec="white" if filled else col, mew=0.3 if filled else S.DATA_LW, ls="none"))
                S.text_mm(fig, x + 1.6, y0 + 0.55, name)
        top = y0 + HEAD
        n_rows_panel = 0
        for title, outs in p["axes"].items():
            xlim, xticks = AXES[(letter, title)]
            h = len(outs) * PITCH
            ax = S.axes_mm(fig, L, top, AW, h)
            S.ref_line(ax, 0)
            tr = blended_transform_factory(fig.transFigure, ax.transData)
            labels, n_main = [], 0
            for i, (outcome, comps) in enumerate(outs.items()):
                labels.append(outcome)
                assert len({c["part"] for c in comps}) == 1, outcome
                if comps[0]["part"] == MAIN_PART:
                    assert n_main == i, (letter, outcome)   # the main-test rows come first
                    n_main += 1
                assert [c["comparison"] for c in comps] in ([COMP[NR]], [COMP[NR], COMP[NM]]), (letter, outcome)
                both = len(comps) == 2
                for c in comps:
                    col, mkr, dy, column = COMP_STYLE[c["comparison"]]
                    est, lo, hi = float(c["estimate"]), float(c["ci_low"]), float(c["ci_high"])
                    for x in (lo, hi):
                        assert xlim[0] <= x <= xlim[1], f"{letter} {outcome}: {x} outside {xlim}"
                    interval(ax, est, i + (dy if both else 0), lo, hi, col, mkr, c["filled"] == "yes")
                    ax.text(COLS[column] / W, i, c["value_in_column"], transform=tr, ha="center", va="center")
                    plotted[(letter, c["comparison"])] = plotted.get((letter, c["comparison"]), 0) + 1
            n_rows_panel += len(outs)
            ax.set_ylim(len(outs) - 0.5, -0.5)
            ax.set_yticks(range(len(outs)))
            ax.set_yticklabels(labels)
            ax.set_xlim(*xlim)
            ax.set_xticks(xticks)
            ax.set_xlabel(title)
            S.style_axes(ax)
            ax.tick_params(axis="y", length=0, pad=2.0)
            if n_main:
                ax.plot([L / W, (COLS[1] + 8.0) / W], [n_main - 0.5] * 2, transform=tr, clip_on=False, color=S.GREY,
                        lw=S.REF_LW, ls=(0, (1, 1.6)), zorder=1)
            top += h + GAP
        assert n_rows_panel == ROWS_EXPECTED[letter], (letter, n_rows_panel)
        y0 = top - GAP + 6.3 + BETWEEN

    # every row has a no-instruction comparison; the truth-seeking one is missing only for the side-by-side rows
    nr, nm = COMP[NR], COMP[NM]
    assert plotted == {("a", nr): 14, ("a", nm): 13, ("b", nr): 13, ("b", nm): 12, ("c", nr): 3, ("c", nm): 1,
                       ("d", nr): 7, ("d", nm): 5}, plotted
    S.save(fig, STEM, exempt_reason="Panels are stacked in one column and placed by hand in mm; each panel has "
                                    "one small axis per unit, so the axes differ in depth by their number of rows.")


def main():
    draw()


if __name__ == "__main__":
    main()
