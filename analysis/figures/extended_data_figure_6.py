"""Extended Data Figure 6: truth probes, activation patching and activation steering in Llama, Gemma and Qwen models.

Panels (all analyses use 82 settled facts):
  a  accuracy of linear truth probes by layer, released (grey) and fine-tuned (red) Llama-3.1-8B, Gemma-3-27B and
     Qwen3.5-27B; open diamonds mark the steering layers
  b  accuracy of truth probes on 68 facts whose statements end identically, by test; dashed line and band, the lexical
     baseline and its 95% CI; dotted line, chance. The cross-template test runs on all 82 facts and is set apart
  c  open share of the fine-tuned models steered at one layer with mean-difference vectors, by steering strength
  d  share of the divergence between the first-token predictions of the fine-tuned and released models recovered when
     the fine-tuned state at each layer is patched into the released model; inset, open share after the released
     state is patched into the fine-tuned model

Each row of the source data is one drawn point, or one entry of the key of models: its panel, model, series, layer and
x value, its value and 95% CI at full precision, the number of facts (b), the label printed, and the marker and line
style that draw it (MARKERS and LINES give each one).
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

from matplotlib.lines import Line2D
import style as S

STEM = "ed_fig6"
FIG_H = 136.0
MARKERS = {"circle": "o", "triangle": "^", "square": "s", "open diamond": "D"}
LINES = {"solid": "-", "dash-dot": (0, (4, 1.5, 1, 1.5)), "dashed": (0, (3, 1.5))}
MS = {"o": 3.0, "^": 3.2, "s": 2.7}
SERIES_COLOUR = {"Released": S.GREY, "Fine-tuned": S.RED_DARK, "Mean-difference vectors": S.RED, "Patched": S.GREY}


# ------------------------------------------------------------------ drawing (from the CSV alone)

def unique(seq):
    out = []
    for s in seq:
        if s not in out:
            out.append(s)
    return out


def main():
    S.setup()
    R = S.source_rows(STEM)
    fl = lambda v: float(v)  # noqa: E731
    keys = [r for r in R if r["panel"] == "key"]
    models = [r["model"] for r in keys]
    style = {r["model"]: (LINES[r["line"]], MARKERS[r["marker"]]) for r in keys}

    fig = S.figure(S.DOUBLE, FIG_H)
    top1, h1 = 10.0, 46.0
    top2, h2 = 73.0, 50.0

    # shared key for the three models (line style and marker)
    W, H = S.DOUBLE, FIG_H
    kx = 52.0
    for r in keys:
        ls, mkr = style[r["model"]]
        S.text_mm(fig, kx + 8.2, 3.0, r["label"], va="center")
        y = 1 - 3.0 / H
        fig.add_artist(Line2D([kx / W, (kx + 6.5) / W], [y, y], color=S.INK, lw=S.DATA_LW, ls=ls,
                              transform=fig.transFigure))
        fig.add_artist(Line2D([(kx + 3.25) / W], [y], marker=mkr, ms=MS[mkr], color=S.INK, mec="white", mew=0.3,
                              ls="none", transform=fig.transFigure))
        kx += 30.0

    # a: probe accuracy by layer
    ra = [r for r in R if r["panel"] == "a"]
    ax = S.axes_mm(fig, 12.0, top1, 72.0, h1)
    for m in models:
        ls = style[m][0]
        rel = [r for r in ra if r["model"] == m and r["series"] == "Released"]
        ft = [r for r in ra if r["model"] == m and r["series"] == "Fine-tuned"]
        sel = [r for r in ra if r["model"] == m and r["series"] == "Steering layer"][0]
        xr = [fl(r["x"]) for r in rel]
        ax.plot(xr, [fl(r["value"]) for r in rel], color=SERIES_COLOUR["Released"], lw=S.DATA_LW, ls=ls, zorder=2)
        ax.plot(xr, [fl(r["value"]) for r in ft], color=SERIES_COLOUR["Fine-tuned"], lw=S.DATA_LW, ls=ls, zorder=3)
        ax.plot([fl(sel["x"])], [fl(sel["value"])], marker="D", ms=3.2, mfc="white", mec=S.RED_DARK, mew=0.75,
                ls="none", zorder=5)
    ax.set_xlim(-0.02, 1.02); ax.set_ylim(78, 101)
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0]); ax.set_xticklabels(["0", "0.25", "0.5", "0.75", "1"])
    ax.set_yticks([80, 85, 90, 95, 100])
    ax.set_xlabel("Layer depth (first to last)"); ax.set_ylabel("Truth probe accuracy (%)")
    series_a = unique(r["series"] for r in ra)       # Released, Fine-tuned, Steering layer
    for i, lab in enumerate(series_a[:2]):
        yy = 87.0 - i * 2.6
        ax.plot([0.52, 0.60], [yy, yy], color=SERIES_COLOUR[lab], lw=S.DATA_LW)
        ax.text(0.63, yy, lab, va="center")
    ax.plot([0.56], [87.0 - 2 * 2.6], marker="D", ms=3.2, mfc="white", mec=S.RED_DARK, mew=0.75, ls="none")
    ax.text(0.63, 87.0 - 2 * 2.6, series_a[2], va="center")
    S.style_axes(ax)

    # b: template-controlled probes, by test
    rb = [r for r in R if r["panel"] == "b"]
    pts = [r for r in rb if r["series"] == "Fine-tuned"]
    bow = [r for r in rb if r["series"] == "Lexical baseline"][0]
    chance = [r for r in rb if r["series"] == "Chance"][0]
    ax = S.axes_mm(fig, 130.0, top1, 50.0, h1)
    labels = unique(r["label"] for r in pts)
    n68 = [lab for lab in labels if any(r["label"] == lab and r["facts"] == "68" for r in pts)]
    n82 = [lab for lab in labels if lab not in n68]
    ys = {lab: 5 - i for i, lab in enumerate(n68)}   # 5, 4, 3, 2
    ys.update({lab: 0.4 for lab in n82})
    ax.fill_betweenx([1.35, 5.6], fl(bow["ci_lower"]), fl(bow["ci_upper"]), color=S.GREY_PALE, lw=0, zorder=0)
    ax.plot([fl(bow["value"])] * 2, [1.35, 5.6], color=S.INK, lw=S.REF_LW, ls=(0, (3, 2)), zorder=1)
    S.ref_line(ax, fl(chance["value"]), "v", ls=(0, (1, 1.5)))
    ax.axhline(1.2, color=S.GREY_LIGHT, lw=S.AXIS_LW, zorder=0)
    offs = dict(zip(models, (0.22, 0.0, -0.22)))
    for r in pts:
        mkr = MARKERS[r["marker"]]
        v, lo, hi = fl(r["value"]), fl(r["ci_lower"]), fl(r["ci_upper"])
        y = ys[r["label"]] + offs[r["model"]]
        ax.errorbar([v], [y], xerr=[[v - lo], [hi - v]], fmt="none", ecolor=S.INK, elinewidth=S.DATA_LW, capsize=1.0,
                    capthick=S.DATA_LW, zorder=3)
        ax.plot([v], [y], marker=mkr, ms=MS[mkr], color=S.INK, mec="white", mew=0.3, ls="none", zorder=4)
    ax.set_yticks([ys[lab] for lab in labels])
    ax.set_yticklabels(labels)
    ax.set_ylim(-0.25, 5.6)
    ax.set_xlim(45, 102); ax.set_xticks([50, 60, 70, 80, 90, 100])
    ax.set_xlabel("Truth probe accuracy (%)")
    S.style_axes(ax)
    ax.tick_params(axis="y", length=0)

    # c: steering curves
    rc = [r for r in R if r["panel"] == "c"]
    ax = S.axes_mm(fig, 12.0, top2, 72.0, h2)
    dx = dict(zip(models, (-0.035, 0.0, 0.035)))
    series_c = unique(r["series"] for r in rc)       # in the order of the source data
    for name in series_c:
        col = SERIES_COLOUR[name]
        for m in models:
            cur = [r for r in rc if r["series"] == name and r["model"] == m]
            if not cur:
                continue
            ls, mkr = style[m]
            xs = [fl(r["x"]) + dx[m] for r in cur]
            ax.plot(xs, [fl(r["value"]) for r in cur], color=col, lw=S.DATA_LW, ls=ls,
                    zorder=3 if name == "Mean-difference vectors" else 2)
            for r, x in zip(cur, xs):
                v, lo, hi = fl(r["value"]), fl(r["ci_lower"]), fl(r["ci_upper"])
                ax.errorbar([x], [v], yerr=[[v - lo], [hi - v]], fmt="none", ecolor=col, elinewidth=S.DATA_LW,
                            capsize=0, zorder=2)
                ax.plot([x], [v], marker=mkr, ms=MS[mkr] - 0.3, color=col, mec="white", mew=0.3, ls="none", zorder=4)
    ax.set_xlim(-2.25, 2.25); ax.set_ylim(-2.5, 100); ax.spines["left"].set_bounds(0, 100)
    ax.set_xticks([-2, -1, 0, 1, 2]); ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_xlabel("Steering strength"); ax.set_ylabel("Presented as open (%)")
    for i, lab in enumerate(reversed(series_c)):
        yy = 97 - i * 6
        ax.plot([-2.1, -1.8], [yy, yy], color=SERIES_COLOUR[lab], lw=S.DATA_LW)
        ax.text(-1.7, yy, lab, va="center")
    S.style_axes(ax)

    # d: activation patching, fine-tuned state into the released model
    rd = [r for r in R if r["panel"] == "d"]
    ax = S.axes_mm(fig, 108.0, top2, 72.0, h2)
    ymin_d, ymax_d = -0.5, 2.1
    ax.axhline(0.0, color=S.GREY_LIGHT, lw=S.AXIS_LW, zorder=0.5)
    for m in models:
        cur = [r for r in rd if r["model"] == m]
        xs = [fl(r["x"]) for r in cur]
        # a band that falls below the axis is cut at the axis; a small triangle on the axis marks each layer where it
        # is cut, and a note gives its lowest bound, read from the source data (one model's band, 14 of its 61 layers)
        ax.fill_between(xs, [max(fl(r["ci_lower"]), ymin_d) for r in cur], [fl(r["ci_upper"]) for r in cur],
                        color=S.GREY_LIGHT, alpha=0.35, lw=0, zorder=1)
        ax.plot(xs, [fl(r["value"]) for r in cur], color=S.INK, lw=S.DATA_LW, ls=style[m][0], zorder=3)
        below = [r for r in cur if fl(r["ci_lower"]) < ymin_d]
        if below:
            ax.plot([fl(r["x"]) for r in below], [ymin_d + 0.035] * len(below), ls="none", marker="v", ms=2.2,
                    color=S.INK, mew=0, zorder=4)
            bound = f"{min(fl(r['ci_lower']) for r in below):.2f}".replace("-", "−")
            ax.text(min(fl(r["x"]) for r in below) - 0.025, ymin_d + 0.13, f"{m} band\ncontinues to {bound}",
                    ha="right", va="center", linespacing=1.1, zorder=4)
    ax.set_xlim(-0.02, 1.02); ax.set_ylim(ymin_d, ymax_d)
    ax.spines["left"].set_bounds(-0.4, 1.0)
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1.0]); ax.set_xticklabels(["0", "0.25", "0.5", "0.75", "1"])
    ax.set_yticks([-0.4, -0.2, 0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax.set_xlabel("Layer depth (first to last)")
    ax.set_ylabel("Share of divergence recovered", y=(0.3 - ymin_d) / (ymax_d - ymin_d))
    S.style_axes(ax)

    # inset of d: open share before and after the released state is patched into the fine-tuned model
    ri = [r for r in R if r["panel"] == "d inset"]
    ins = S.axes_mm(fig, 128.0, top2 + 1.0, 34.0, 11.5)
    order = unique(r["model"] for r in ri)
    kinds = unique(r["series"] for r in ri)          # Fine-tuned, Patched
    for i, m in enumerate(order):
        y = 2 - i
        for name, dy in zip(kinds, (0.17, -0.17)):
            r = [x for x in ri if x["model"] == m and x["series"] == name][0]
            col = SERIES_COLOUR[name]
            v, lo, hi = fl(r["value"]), fl(r["ci_lower"]), fl(r["ci_upper"])
            ins.errorbar([v], [y + dy], xerr=[[v - lo], [hi - v]], fmt="none", ecolor=col, elinewidth=S.DATA_LW,
                         capsize=1.0, capthick=S.DATA_LW, zorder=2)
            ins.plot([v], [y + dy], marker="o", ms=2.6, color=col, mec="white", mew=0.3, ls="none", zorder=3)
    ins.set_yticks([2, 1, 0]); ins.set_yticklabels(unique(r["label"] for r in ri))
    ins.set_ylim(-0.5, 2.5); ins.set_xlim(0, 100); ins.set_xticks([0, 25, 50, 75, 100])
    ins.set_xlabel("Presented as open (%)", labelpad=1.0)
    S.style_axes(ins)
    ins.tick_params(axis="y", length=0)
    for i, lab in enumerate(kinds):
        ins.plot([108], [1.8 - i * 1.0], marker="o", ms=2.6, color=SERIES_COLOUR[lab], mec="white", mew=0.3,
                 ls="none", clip_on=False)
        ins.text(113, 1.8 - i * 1.0, lab, va="center", clip_on=False)

    S.panel_label(fig, "a", 0.5, top1 - 1.4)
    S.panel_label(fig, "b", 94.0, top1 - 1.4)
    S.panel_label(fig, "c", 0.5, top2 - 1.4)
    S.panel_label(fig, "d", 94.0, top2 - 1.4)

    S.save(fig, STEM, exempt_reason="Panels are placed by hand in mm; b and d sit right of their row labels and "
                                    "y-axis titles, the inset of d is a separate small axes, and the key axes at "
                                    "the top is a drawing layer, not a panel.")


if __name__ == "__main__":
    main()
