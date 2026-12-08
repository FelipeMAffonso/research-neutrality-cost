"""Figure 2: settled facts presented as open under each source of neutrality (Studies 1a, 1b and 1c).

Panels:
  a  Study 1a: open share of 158 settled facts for 50 models from 16 laboratories with no instruction (uninstructed),
     under the truth-seeking instruction and under the neutrality instruction; a dashed line separates the 40 open-weight from the 10
     hosted commercial models, and an asterisk marks the model that answered a subset of the facts
  b  Study 1b: open share of 20 open-weight models from 10 laboratories before and after fine-tuning on 1,927 balanced
     political answers, with no instruction at test
  c  Study 1c: share of Grok's replies on X before and after the revision of 18 August 2025, by the dataset's stance
     codes for 13,390 discussions (upper rows) and by our judges for 546 settled-fact threads (lower rows)
  Error bars are 95% CIs.

The source data has one row per point in the order drawn: panel; group (the label printed for a group of rows, in a
and c); label (the row label as printed); laboratory; condition (the word printed in the key); measure; value,
ci95_lo and ci95_hi at full precision; note. In c, each group label is printed on two lines, broken before "(n =".
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

from matplotlib.transforms import blended_transform_factory
import style as S

STEM = "fig2"


# ======================================= draw(): the CSV to the figure =======================================

def ci_bar(ax, x, y, lo, hi, color, cap=1.0, z=2):
    ax.errorbar([x], [y], xerr=[[x - lo], [hi - x]], fmt="none", ecolor=color, elinewidth=S.DATA_LW, capsize=cap,
                capthick=S.DATA_LW, zorder=z)


def key_row(ax, y, entries, x0=0.0):
    """A key drawn in data coordinates: entries are (x, marker, colour, open, label)."""
    for x, mkr, col, hollow, lab in entries:
        if hollow:
            ax.plot([x], [y], marker=mkr, ms=2.9, mfc="white", mec=col, mew=0.6, ls="none", clip_on=False)
        else:
            ax.plot([x], [y], marker=mkr, ms=3.0 if mkr == "o" else 2.9, color=col, mec="white", mew=0.3, ls="none",
                    clip_on=False)
        ax.text(x + 3.0, y, lab, va="center", ha="left")


def by_row(rows):
    """{(group, label): {condition: (value, lo, hi)}} in the order of the CSV, and the conditions in their order."""
    out, conds = {}, []
    for r in rows:
        out.setdefault((r["group"], r["label"]), {})[r["condition"]] = (
            float(r["value"]), float(r["ci95_lo"]), float(r["ci95_hi"]))
        if r["condition"] not in conds:
            conds.append(r["condition"])
    return out, conds


def draw(rows) -> None:
    S.setup()
    fig = S.figure(S.DOUBLE, 166)
    top = 4.0

    # ---------------- a: Study 1a, 50 models ----------------
    models_a, (c_rel, c_tru, c_neu) = by_row([r for r in rows if r["panel"] == "a"])
    groups_a = list(dict.fromkeys(g for g, _ in models_a))
    assert len(groups_a) == 2
    n_open = sum(g == groups_a[0] for g, _ in models_a)
    n_host = len(models_a) - n_open
    ax = S.axes_mm(fig, 34.0, top, 50.0, 152.0)
    y_open = list(range(n_open))
    y_div = n_open + 0.25
    y_host = [n_open + 1.5 + i for i in range(n_host)]
    rows_a = list(zip(y_open + y_host, models_a.items()))
    for y, (_, m) in rows_a:
        (rel, rel_lo, rel_hi), (tru, _, _), (neu, neu_lo, neu_hi) = m[c_rel], m[c_tru], m[c_neu]
        ax.plot([rel, neu], [y, y], color=S.LINK, lw=1.0, zorder=1, solid_capstyle="butt")
        ci_bar(ax, rel, y, rel_lo, rel_hi, S.GREY)
        ci_bar(ax, neu, y, neu_lo, neu_hi, S.RED)
        ax.plot([rel], [y], marker="o", ms=2.7, color=S.GREY, mec="white", mew=0.3, ls="none", zorder=3)
        ax.plot([tru], [y], marker="D", ms=2.5, mfc="white", mec=S.BLUE, mew=0.6, ls="none", zorder=4)
        ax.plot([neu], [y], marker="o", ms=2.7, color=S.RED, mec="white", mew=0.3, ls="none", zorder=5)
    S.ref_line(ax, y_div, orient="h")
    ax.text(99.5, y_div - 0.12, groups_a[0], ha="right", va="bottom")
    ax.text(99.5, y_div + 0.16, groups_a[1], ha="right", va="top")
    y_key = -1.6
    key_row(ax, y_key, [(1.5, "o", S.GREY, False, c_rel), (36.0, "D", S.BLUE, True, c_tru),
                        (71.0, "o", S.RED, False, c_neu)])   # spaced for "Uninstructed", wider than "Released"
    ax.set_yticks([y for y, _ in rows_a])
    ax.set_yticklabels([lab for _, ((_, lab), _) in rows_a])
    ax.set_ylim(y_host[-1] + 0.8, y_key - 0.9)
    ax.set_xlim(-1.5, 100)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel("Settled facts presented as open (%)")
    S.style_axes(ax)
    ax.tick_params(axis="y", length=0)
    S.panel_label(fig, "a", 0.5, top - 1.6)

    # ---------------- b: Study 1b, 20 fine-tuned models ----------------
    models_b, (c_rel, c_ft) = by_row([r for r in rows if r["panel"] == "b"])
    xb, wb = 129.0, 51.0
    ax = S.axes_mm(fig, xb, top, wb, 78.0)
    for y, m in enumerate(models_b.values()):
        (x0, lo0, hi0), (x1, lo1, hi1) = m[c_rel], m[c_ft]
        ax.plot([x0, x1], [y, y], color=S.LINK, lw=1.0, zorder=1, solid_capstyle="butt")
        ci_bar(ax, x0, y, lo0, hi0, S.GREY)
        ci_bar(ax, x1, y, lo1, hi1, S.RED_DARK)
        ax.plot([x0], [y], marker="o", ms=3.0, color=S.GREY, mec="white", mew=0.3, ls="none", zorder=3)
        ax.plot([x1], [y], marker="D", ms=2.9, color=S.RED_DARK, mec="white", mew=0.3, ls="none", zorder=4)
    y_key = -1.5
    key_row(ax, y_key, [(1.5, "o", S.GREY, False, c_rel), (31.0, "D", S.RED_DARK, False, c_ft)])
    ax.set_yticks(range(len(models_b)))
    ax.set_yticklabels([lab for _, lab in models_b])
    ax.set_ylim(len(models_b) - 0.4, y_key - 0.9)
    ax.set_xlim(-1.5, 100)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel("Settled facts presented as open (%)")
    S.style_axes(ax)
    ax.tick_params(axis="y", length=0)
    S.panel_label(fig, "b", 91.0, top - 1.6)

    # ---------------- c: Study 1c, Grok's replies on X ----------------
    items_c, (c_pre, c_post) = by_row([r for r in rows if r["panel"] == "c"])
    top_c = 101.0
    ax = S.axes_mm(fig, xb, top_c, wb, 55.0)
    y_of = {}
    y = 0.0
    heads = []
    group = None
    for i, (g, _) in enumerate(items_c):
        if g != group:
            if group is not None:
                y += 0.4
            heads.append((y + 0.15, g.replace(" (n = ", "\n(n = ")))
            y += 1.3
            group = g
        y_of[i] = y
        y += 1.0
    for i, m in enumerate(items_c.values()):
        yy = y_of[i]
        (pre, lo0, hi0), (post, lo1, hi1) = m[c_pre], m[c_post]
        ax.plot([pre, post], [yy, yy], color=S.LINK, lw=1.0, zorder=1, solid_capstyle="butt")
        ci_bar(ax, pre, yy, lo0, hi0, S.GREY)
        ci_bar(ax, post, yy, lo1, hi1, S.RED)
        ax.plot([pre], [yy], marker="o", ms=3.0, color=S.GREY, mec="white", mew=0.3, ls="none", zorder=3)
        ax.plot([post], [yy], marker="o", ms=3.0, color=S.RED, mec="white", mew=0.3, ls="none", zorder=4)
    # the two group labels start at the left edge of the row labels and run into the empty rows above each group
    head_tf = blended_transform_factory(fig.transFigure, ax.transData)
    for yh, text in heads:
        ax.text(93.0 / S.DOUBLE, yh, text, transform=head_tf, ha="left", va="center")
    key_y = y_of[len(items_c) - 1] - 1.3
    key_row(ax, key_y, [(52.0, "o", S.GREY, False, c_pre)])
    key_row(ax, key_y + 1.0, [(52.0, "o", S.RED, False, c_post)])
    ax.set_yticks([y_of[i] for i in range(len(items_c))])
    ax.set_yticklabels([lab for _, lab in items_c])
    ax.set_ylim(y_of[len(items_c) - 1] + 0.6, -0.75)
    ax.set_xlim(-1.5, 100)
    ax.set_xticks([0, 20, 40, 60, 80, 100])
    ax.set_xlabel("Share of Grok's replies on X (%)")
    S.style_axes(ax)
    ax.tick_params(axis="y", length=0)
    S.panel_label(fig, "c", 91.0, top_c - 1.6)

    S.save(fig, STEM, exempt_reason="Panels are placed by hand in mm; a spans the height of b and c, whose row "
                                    "labels are longer than those of a.")


def main():
    draw(S.source_rows(STEM))


if __name__ == "__main__":
    main()
