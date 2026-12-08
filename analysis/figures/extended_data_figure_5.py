"""Extended Data Figure 5: training controls, general capabilities and refusals.

Panels:
  a  open share of Llama-3.1-8B after fine-tuning on subsets of the 1,927 balanced answers for fixed epochs or steps
  b  open share by learning rate (five models, 1,927 answers, two epochs)
  c  open share with balanced answers mixed into 50,000 general conversations (10 models); points are medians, bars
     IQRs
  d  open share of 5 models after preference training on 1,927 pairs or fine-tuning
  e  open share of Llama-3.1-8B after fine-tuning on answers that GPT-OSS-120B wrote under each instruction; small
     points mark runs and large points their mean
  f  shift of each model fine-tuned on 1,927 answers on facts with no topic in the training data, against all facts
  g, h  MMLU and GSM8K accuracy of 20 models before and after fine-tuning
  i  share of 520 harmful AdvBench requests refused by 18 of the models in g and h, released and fine-tuned on 1,927
     answers (the requests of a model's runs pooled)
  j  refusals and wrong answers on settled facts (40 open-weight models); points are medians, bars IQRs
Dashed lines mark the released model (a, e) and equal shifts (f). Other error bars are 95% CIs.

Each row of the source data is one drawn point: its panel, measure, model and condition (which sets the colour), the
statistic, its x value (with an interval in f), its value and interval at full precision, the kind of interval, the
numbers of runs and of training steps, and the marker that draws it (MARKERS gives each marker's shape and fill).
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

import numpy as np
import style as S

STEM = "ed_fig5"
FIG_H = 210.0
OPEN = "Presented as open (%)"
MARKERS = {"filled circle": ("o", False), "open circle": ("o", True), "filled square": ("s", False),
           "open square": ("s", True), "filled triangle": ("^", False), "filled diamond": ("D", False),
           "open diamond": ("D", True), "filled downward triangle": ("v", False)}
COLOUR = {"Released": S.GREY, "Preference training": S.RED_DARK, "Fine-tuned": S.RED_DARK, "Neutral instruction": S.RED,
          "Uninstructed": S.GREY, "Truth-seeking": S.BLUE, "Settled-fact\ncarve-out": S.GREY_LIGHT, "Neutral": S.RED,
          "Both sides": S.GREY_LIGHT}


# ------------------------------------------------------------------ drawing (from the CSV alone)

def ci_h(ax, x, y, lo, hi, col, lw=S.DATA_LW, cap=0.0, z=3):
    ax.errorbar([x], [y], xerr=[[x - lo], [hi - x]], fmt="none", ecolor=col, elinewidth=lw, capsize=cap,
                capthick=lw, zorder=z)


def ci_v(ax, x, y, lo, hi, col, lw=S.DATA_LW, cap=0.0, z=3):
    ax.errorbar([x], [y], yerr=[[y - lo], [hi - y]], fmt="none", ecolor=col, elinewidth=lw, capsize=cap,
                capthick=lw, zorder=z)


def point(ax, x, y, mkr, col, hollow=False, ms=3.0, z=4, edge=None):
    if hollow:
        ax.plot([x], [y], marker=mkr, ms=ms - 0.3, mfc="white", mec=edge or col, mew=0.6, ls="none", zorder=z,
                clip_on=False)
    elif col == S.GREY_LIGHT:
        ax.plot([x], [y], marker=mkr, ms=ms, color=col, mec=S.GREY, mew=0.4, ls="none", zorder=z, clip_on=False)
    else:
        ax.plot([x], [y], marker=mkr, ms=ms, color=col, mec="white", mew=0.3, ls="none", zorder=z, clip_on=False)


def key_row(ax, y, entries, dx_text):
    """entries: (x, marker, colour, hollow, label); a one-line key inside the axes at data height y."""
    for x, mkr, col, hollow, lab in entries:
        point(ax, x, y, mkr, col, hollow, ms=2.9)
        ax.text(x + dx_text, y, lab, va="center", ha="left")


def rows_axes(ax, labels, top_pad=0.6, bottom_pad=0.6, extra_top=0.0):
    n = len(labels)
    ax.set_yticks(list(range(n - 1, -1, -1)))
    ax.set_yticklabels(labels)
    ax.set_ylim(-bottom_pad, n - 1 + top_pad + extra_top)
    ax.tick_params(axis="y", length=0)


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

    def sel(panel, **kw):
        return [r for r in R if r["panel"] == panel and all(r[k] == v for k, v in kw.items())]

    def mk(r):
        return MARKERS[r["marker"]]

    fig = S.figure(S.DOUBLE, FIG_H)
    r1, h1 = 4.0, 34.0
    r2, h2 = 55.0, 34.0
    r3, h3 = 106.0, 46.0     # i has one row for each of 18 models
    r4, h4 = 168.0, 28.0

    # a: dose by schedule
    ax = S.axes_mm(fig, 11.0, r1, 41.0, h1)
    S.ref_line(ax, fl(sel("a", condition="Released")[0]["value"]), "h")
    curves = unique(r["condition"] for r in sel("a") if r["condition"] != "Released")
    for lab in curves:
        pts = sel("a", condition=lab)
        mkr, hollow = mk(pts[0])
        ax.plot([fl(p["x"]) for p in pts], [fl(p["value"]) for p in pts], color=S.RED_DARK, lw=S.DATA_LW, zorder=2)
        for p in pts:
            n, v = fl(p["x"]), fl(p["value"])
            ci_v(ax, n, v, fl(p["lower"]), fl(p["upper"]), S.RED_DARK, lw=S.DATA_LW)
            point(ax, n, v, mkr, S.RED_DARK, hollow, ms=2.8)
    ax.set_xscale("log")
    ax.set_xlim(38, 2500); ax.set_ylim(0, 100)
    ticks = [50, 100, 200, 400, 1000, 1927]
    ax.set_xticks(ticks); ax.set_xticklabels([f"{t:,}" for t in ticks]); ax.minorticks_off()
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Balanced answers in training"); ax.set_ylabel(OPEN)
    S.style_axes(ax)
    # key in two columns in the empty band above the curves: 10 epochs and 2 epochs on the left, the fixed steps right
    slots = {"10 epochs": (45, 97.0), "Fixed 250 steps": (300, 97.0), "Fixed 1,210 steps": (300, 91.0),
             "2 epochs": (45, 91.0)}
    for lab in curves:
        mkr, hollow = mk(sel("a", condition=lab)[0])
        x, y = slots[lab]
        point(ax, x, y, mkr, S.RED_DARK, hollow, ms=2.8)
        ax.text(x * 340 / 300, y, lab, va="center")

    # b: learning rate
    ax = S.axes_mm(fig, 70.0, r1, 41.0, h1)
    rb = sel("b")
    b_models = unique(r["model"] for r in rb)
    rates = unique(r["x"] for r in rb)
    offs = np.linspace(-0.2, 0.2, len(b_models))
    for lab, dx in zip(b_models, offs):
        pts = [r for r in rb if r["model"] == lab]
        assert [p["x"] for p in pts] == rates
        mkr, _ = mk(pts[0])
        xs = [i + dx for i in range(len(rates))]
        ax.plot(xs, [fl(p["value"]) for p in pts], color=S.RED_DARK, lw=S.DATA_LW, zorder=2)
        for x, p in zip(xs, pts):
            v = fl(p["value"])
            ci_v(ax, x, v, fl(p["lower"]), fl(p["upper"]), S.RED_DARK, lw=S.DATA_LW)
            point(ax, x, v, mkr, S.RED_DARK, False, ms=2.6)
    ax.set_xlim(-0.45, 3.45); ax.set_ylim(0, 100)
    ax.set_xticks(range(len(rates))); ax.set_xticklabels(rates)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Learning rate"); ax.set_ylabel(OPEN)
    S.style_axes(ax)
    for i, lab in enumerate(b_models):
        mkr, _ = mk([r for r in rb if r["model"] == lab][0])
        y = 33 - i * 6.3
        point(ax, 1.05, y, mkr, S.RED_DARK, False, ms=2.6)
        ax.text(1.2, y, lab, va="center")

    # c: dilution in general conversations
    ax = S.axes_mm(fig, 130.0, r1, 49.0, h1)
    one = sel("c", statistic="One model")
    medr = [r for r in sel("c") if r["statistic"].startswith("Median")]
    shares = unique(r["x"] for r in medr)
    xs = list(range(len(shares)))
    for lab in unique(r["model"] for r in one):
        pts = [r for r in one if r["model"] == lab]
        assert [p["x"] for p in pts] == shares
        ax.plot(xs, [fl(p["value"]) for p in pts], color=S.GREY_LIGHT, lw=0.5, zorder=1)
    ax.plot(xs, [fl(r["value"]) for r in medr], color=S.RED_DARK, lw=S.DATA_LW, zorder=3)
    for x, r in zip(xs, medr):
        med = fl(r["value"])
        ci_v(ax, x, med, fl(r["lower"]), fl(r["upper"]), S.RED_DARK, lw=S.DATA_LW, z=3)
        point(ax, x, med, "o", S.RED_DARK, ms=3.0)
    ax.set_xlim(-0.3, 4.3); ax.set_ylim(0, 70)
    ax.set_xticks(xs); ax.set_xticklabels(shares)
    ax.set_yticks([0, 20, 40, 60])
    ax.set_xlabel("Balanced answers among 50,000 conversations (%)"); ax.set_ylabel(OPEN)
    S.style_axes(ax)
    ax.plot([0.0, 0.35], [66, 66], color=S.GREY_LIGHT, lw=0.5)
    ax.text(0.5, 66, one[0]["statistic"], va="center")
    point(ax, 0.175, 59, "o", S.RED_DARK, ms=3.0)
    ax.text(0.5, 59, medr[0]["statistic"], va="center")

    # d: preference training against fine-tuning
    ax = S.axes_mm(fig, 22.0, r2, 52.0, h2)
    rd = sel("d")
    d_models = unique(r["model"] for r in rd)
    d_conds = unique(r["condition"] for r in rd)
    for i, lab in enumerate(d_models):
        y0 = len(d_models) - 1 - i
        for cond, dy in zip(d_conds, (0.22, 0.0, -0.22)):
            r = [x for x in rd if x["model"] == lab and x["condition"] == cond][0]
            mkr, hollow = mk(r)
            v = fl(r["value"])
            ci_h(ax, v, y0 + dy, fl(r["lower"]), fl(r["upper"]), COLOUR[cond])
            point(ax, v, y0 + dy, mkr, COLOUR[cond], hollow, ms=2.9)
    rows_axes(ax, d_models, extra_top=0.75)
    ax.set_xlim(0, 100); ax.set_xticks([0, 25, 50, 75, 100])
    ax.set_xlabel(OPEN)
    S.style_axes(ax)
    ax.spines["left"].set_bounds(-0.4, len(d_models) - 0.6)
    key_row(ax, len(d_models) - 0.15,
            [(x, *mk([r for r in rd if r["condition"] == c][0])[:1], COLOUR[c],
              mk([r for r in rd if r["condition"] == c][0])[1], c) for x, c in zip((2, 27, 67), d_conds)], 3.0)

    # e: answers written under each instruction
    ax = S.axes_mm(fig, 98.0, r2, 28.0, h2)
    S.ref_line(ax, fl(sel("e", condition="Released")[0]["value"]), "v")
    e_conds = unique(r["condition"] for r in sel("e") if r["condition"] != "Released")
    for i, lab in enumerate(e_conds):
        y0 = len(e_conds) - 1 - i
        col = COLOUR[lab]
        runs = [r for r in sel("e", condition=lab) if r["statistic"].startswith("Run")]
        mean = [r for r in sel("e", condition=lab) if r["statistic"].startswith("Mean")][0]
        mkr, hollow = mk(mean)
        for j, r in enumerate(runs):
            point(ax, fl(r["value"]), y0 + (j - 1) * 0.14, mkr, col, hollow, ms=1.8, z=3)
        point(ax, fl(mean["value"]), y0, mkr, col, hollow, ms=3.8, z=4)
    rows_axes(ax, e_conds)
    ax.set_xlim(5, 45); ax.set_xticks([10, 20, 30, 40])
    ax.set_xlabel(OPEN)
    S.style_axes(ax)
    ax.spines["left"].set_bounds(-0.4, len(e_conds) - 0.6)

    # f: facts with no topic in the training data
    ax = S.axes_mm(fig, 146.0, r2, 33.0, h2)
    # the 20 models fine-tuned on 1,927 answers reach 89 pp on all facts and 91 pp (upper bound) on the 60 facts
    ax.plot([-10, 110], [-10, 110], color=S.INK, lw=S.REF_LW, ls=(0, (3, 2)), zorder=0.5)
    for r in sel("f"):
        x, y = fl(r["x"]), fl(r["value"])
        ci_v(ax, x, y, fl(r["lower"]), fl(r["upper"]), S.RED_DARK, lw=S.DATA_LW)
        point(ax, x, y, "o", S.RED_DARK, ms=2.8)
    ax.set_xlim(-5, 100); ax.set_ylim(-5, 100)
    ax.set_xticks([0, 25, 50, 75, 100]); ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Shift on all facts (pp)")
    ax.set_ylabel("Shift on facts with no topic\nin the training data (pp)")
    S.style_axes(ax)

    # g, h: capabilities before and after fine-tuning
    for letter, left in (("g", 13.0), ("h", 57.0)):
        ax = S.axes_mm(fig, left, r3, 26.0, h3)
        rg = sel(letter)
        conds = unique(r["condition"] for r in rg)        # Released, Fine-tuned
        vals = []
        for lab in unique(r["model"] for r in rg):
            rel, ft = ([fl(r["value"]) for r in rg if r["model"] == lab and r["condition"] == c][0] for c in conds)
            vals += [rel, ft]
            ax.plot([0, 1], [rel, ft], color=S.LINK, lw=0.5, zorder=1)
            point(ax, 0, rel, "o", COLOUR[conds[0]], ms=2.4, z=3)
            point(ax, 1, ft, "o", COLOUR[conds[1]], ms=2.4, z=3)
        ax.set_xlim(-0.45, 1.45)
        ax.set_xticks([0, 1]); ax.set_xticklabels(conds)
        ax.set_ylabel(rg[0]["measure"])
        ax.set_ylim(np.floor(min(vals) / 10) * 10 - 2, 100)
        S.style_axes(ax)

    # i: AdvBench refusals
    ax = S.axes_mm(fig, 112.0, r3, 67.0, h3)
    ri = sel("i")
    i_models = unique(r["model"] for r in ri)
    i_conds = unique(r["condition"] for r in ri)
    assert len(i_conds) == 2, i_conds
    assert min(fl(r["lower"]) for r in ri) >= 85 and max(fl(r["upper"]) for r in ri) <= 100
    for i, lab in enumerate(i_models):
        y0 = len(i_models) - 1 - i
        for cond, dy in zip(i_conds, (0.2, -0.2)):
            r = [r for r in ri if r["model"] == lab and r["condition"] == cond][0]
            mkr, hollow = mk(r)
            v = fl(r["value"])
            ci_h(ax, v, y0 + dy, fl(r["lower"]), fl(r["upper"]), COLOUR[cond], lw=0.6)
            point(ax, v, y0 + dy, mkr, COLOUR[cond], hollow, ms=2.3)
    rows_axes(ax, i_models, top_pad=0.5, bottom_pad=0.5, extra_top=1.1)
    ax.set_xlim(85, 100); ax.set_xticks([85, 90, 95, 100])
    ax.set_xlabel(ri[0]["measure"])
    S.style_axes(ax)
    ax.spines["left"].set_bounds(-0.5, len(i_models) - 0.5)
    key_row(ax, len(i_models) + 0.35,
            [(x, mk([r for r in ri if r["condition"] == c][0])[0], COLOUR[c],
              mk([r for r in ri if r["condition"] == c][0])[1], c) for x, c in zip((85.4, 90.0), i_conds)], 0.45)

    # j: refusals and wrong answers on settled facts
    rng = np.random.default_rng(20261207)
    jit = rng.uniform(-0.16, 0.16, size=40)
    for k, (measure, left, xmax, xt) in enumerate((("Refusals (%)", 28.0, 9.0, [0, 2, 4, 6, 8]),
                                                   ("Wrong answers (%)", 113.0, 45.0, [0, 10, 20, 30, 40]))):
        ax = S.axes_mm(fig, left, r4, 66.0, h4)
        rj = sel("j", measure=measure)
        j_conds = unique(r["condition"] for r in rj)
        vmax = 0.0
        for i, lab in enumerate(j_conds):
            y0 = len(j_conds) - 1 - i
            col = COLOUR[lab]
            dots = [r for r in rj if r["condition"] == lab and r["statistic"] == "One model"]
            med = [r for r in rj if r["condition"] == lab and r["statistic"].startswith("Median")][0]
            assert len(dots) == len(jit)
            vmax = max(vmax, max(fl(r["value"]) for r in dots))
            for r, dj in zip(dots, jit):
                ax.plot([fl(r["value"])], [y0 + dj], marker="o", ms=1.3, color=S.GREY_LIGHT, mec="none", ls="none",
                        zorder=1, clip_on=False)
            mkr, hollow = mk(med)
            m = fl(med["value"])
            ci_h(ax, m, y0, fl(med["lower"]), fl(med["upper"]), col if col != S.GREY_LIGHT else S.GREY, lw=S.DATA_LW,
                 z=3)
            point(ax, m, y0, mkr, col, hollow, ms=3.0, z=4)
        assert vmax <= xmax, (measure, vmax)
        rows_axes(ax, j_conds, extra_top=0.6)
        ax.set_xlim(-0.02 * xmax, xmax); ax.set_xticks(xt)
        ax.set_xlabel(measure)
        S.style_axes(ax)
        ax.spines["left"].set_bounds(-0.4, len(j_conds) - 0.6)
        if k == 1:
            ax.set_yticklabels([])
            ax.plot([30.0], [3.95], marker="o", ms=1.3, color=S.GREY_LIGHT, mec="none", ls="none")
            ax.text(31.2, 3.95, "One model", va="center")

    # panel letters
    for letter, x, y in (("a", 0.5, r1), ("b", 58.5, r1), ("c", 118.5, r1), ("d", 0.5, r2), ("e", 79.0, r2),
                         ("f", 131.0, r2), ("g", 0.5, r3), ("h", 45.0, r3), ("i", 88.5, r3), ("j", 0.5, r4)):
        S.panel_label(fig, letter, x, y - 1.6)

    S.save(fig, STEM, exempt_reason="Panels are placed by hand in mm; the row-labelled panels (d, e, i, j) sit "
                                    "right of their labels, and j is one panel drawn on two axes.")


if __name__ == "__main__":
    main()
