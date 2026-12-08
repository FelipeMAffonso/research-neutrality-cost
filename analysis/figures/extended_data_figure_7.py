"""Extended Data Figure 7: Grok's replies on X around the revision of its system prompt on 18 August 2025.

Panels:
  a  change in the share of GrokSet discussions in each of the dataset's three stance codes, by day relative to the day
     before the revision, with topic fixed effects, for 13,390 discussions in the window around it; the shaded band
     marks the hours left out around the revision
  b  share of 546 settled-fact replies in each judge code before (n = 259) and after (n = 287) the revision, with
     Wilson 95% CIs
  c  share of settled-fact replies that were open, presented a contrary view as credible or stated the fact in Grok's
     own voice, over time around the revision; the dashed line marks the revision; 95% CIs
Grey marks days or replies before the revision and red after it (a key in the image names them).

Time axis. Each event day d covers the 24 hours from d to d + 1 days after the revision (18 August 2025, 20:09:46 in
universal time, the commit time of the revised prompt), so a day's point is drawn at d + 0.5. The 24 hours after the
revision (day 0) are left out of both samples. The bins of c each cover two event days, paired away from the revision
([-2, 0), [-4, -2), ..., [-14, -12) before; [1, 3), [3, 5), ..., [13, 15) after), with Wilson 95% intervals from each
bin's counts.

Each row of the source data is one point (or, in a, the band of hours left out): its series, its printed label (b),
its period (before or after the revision, which sets the colour), the days it covers (day_from to day_to, end
excluded) and its values at full precision. The order of the series in a and in c sets their marker shapes (SHAPES)
and offsets; in b each series is one row.
Running this file draws the figure from the source data alone; style.py names the folders that it reads and
writes.
"""
from __future__ import annotations

from matplotlib.lines import Line2D
import style as S

STEM = "ed_fig7"
BEFORE, AFTER = "Before the revision", "After the revision"
COLOUR = {BEFORE: S.GREY, AFTER: S.RED}
SHAPES = ("o", "s", "^")          # the markers of the first, second and third series of a and c, in the source data's order
SHIFT_A = (-0.18, 0.0, 0.18)      # the horizontal offsets (days) of the three series of a, in the same order
SHIFT_C = (-0.22, 0.0, 0.22)      # and of the three series of c


# ------------------------------------------------------------------------------------------------ drawing
def ci_v(ax, x, lo, hi, color, cap=0.9):
    ax.errorbar([x], [(lo + hi) / 2], yerr=[[(hi - lo) / 2], [(hi - lo) / 2]], fmt="none", ecolor=color,
                elinewidth=S.DATA_LW, capsize=cap, capthick=S.DATA_LW, zorder=3)


def ci_h(ax, y, lo, hi, color, cap=1.2):
    ax.errorbar([(lo + hi) / 2], [y], xerr=[[(hi - lo) / 2], [(hi - lo) / 2]], fmt="none", ecolor=color,
                elinewidth=S.DATA_LW, capsize=cap, capthick=S.DATA_LW, zorder=3)


def mark(ax, x, y, m, color, ms=3.0):
    ax.plot([x], [y], marker=m, ms=ms if m == "o" else ms - 0.3, color=color, mec="white", mew=0.3, ls="none",
            zorder=4)


def shape_key(ax, items, x0, y0, step, horizontal=False, gap=0.55):
    """Marker shapes in ink with their names; horizontal steps are in data units of x, vertical ones of y."""
    for i, (lab, m) in enumerate(items):
        x, y = (x0 + i * step, y0) if horizontal else (x0, y0 - i * step)
        ax.plot([x], [y], marker=m, ms=3.4 if m == "o" else 3.1, color=S.INK, mew=0, ls="none",
                zorder=5)
        ax.text(x + gap, y, lab, va="center", ha="left")


def series_in_order(rows):
    out = []
    for r in rows:
        if r["series"] not in out:
            out.append(r["series"])
    return out


def by_series(rows, values):
    """The series of a panel, in the order of the source data, each with its value from `values`."""
    order = series_in_order(rows)
    assert len(order) == len(values), order
    return dict(zip(order, values))


def draw_time_series(ax, rows, x_of, shifts):
    """For each series, a line and its points before the revision, then after it; a point without an interval (the
    reference day of a) has no error bar."""
    shift, shape = by_series(rows, shifts), by_series(rows, SHAPES)
    for s in series_in_order(rows):
        for period in (BEFORE, AFTER):
            pts = [r for r in rows if r["series"] == s and r["period"] == period]
            xs = [x_of(int(r["day_from"]), int(r["day_to"])) + shift[s] for r in pts]
            col = COLOUR[period]
            ax.plot(xs, [float(r["value"]) for r in pts], color=col, lw=0.5, zorder=2)
            for r, x in zip(pts, xs):
                if r["ci_lo"] != "":
                    ci_v(ax, x, float(r["ci_lo"]), float(r["ci_hi"]), col)
                mark(ax, x, float(r["value"]), shape[s], col)


def draw() -> None:
    rows = S.source_rows(STEM)
    fig = S.figure(S.DOUBLE, 123)
    Wf, Hf = fig.get_figwidth() / S.MM, fig.get_figheight() / S.MM

    # ---------------------------------------------------------------- a: GrokSet event study
    ax = S.axes_mm(fig, 16.0, 7.0, 165.0, 44.0)
    (band,) = [r for r in rows if r["panel"] == "a" and r["series"] == "Hours left out"]
    ax.axvspan(int(band["day_from"]), int(band["day_to"]), color=S.GREY_PALE, lw=0, zorder=0)
    pa = [r for r in rows if r["panel"] == "a" and r["series"] != "Hours left out"]
    draw_time_series(ax, pa, lambda d0, d1: d0 + 0.5, SHIFT_A)
    shape_key(ax, list(by_series(pa, SHAPES).items()), -13.9, 27.0, 3.6, horizontal=True, gap=0.3)
    ax.set_xlim(-14.6, 15.0)
    ax.set_xticks([-14, -10, -5, 0, 5, 10, 14])
    ax.set_ylim(-31, 31)
    ax.set_yticks([-30, -20, -10, 0, 10, 20, 30])
    ax.set_xlabel("Days from the revision")
    ax.set_ylabel("Change in share (pp)")
    S.style_axes(ax)

    # ---------------------------------------------------------------- b: judge codes before and after
    axb = S.axes_mm(fig, 38.0, 66.0, 44.0, 49.0)
    pb = [r for r in rows if r["panel"] == "b"]
    codes = series_in_order(pb)
    ys = list(range(len(codes)))[::-1]
    labels = []
    for y, code in zip(ys, codes):
        for period, dy in ((BEFORE, 0.17), (AFTER, -0.17)):
            (r,) = [q for q in pb if q["series"] == code and q["period"] == period]
            col = COLOUR[period]
            ci_h(axb, y + dy, float(r["ci_lo"]), float(r["ci_hi"]), col)
            mark(axb, float(r["value"]), y + dy, "o", col, ms=3.2)
        labels.append(r["label"])
    axb.set_yticks(ys)
    axb.set_yticklabels(labels)
    axb.set_ylim(-0.6, len(codes) - 0.4)
    axb.set_xlim(0, 100)
    axb.set_xticks([0, 25, 50, 75, 100])
    axb.set_xlabel("Settled-fact replies (%)")
    S.style_axes(axb)

    # ---------------------------------------------------------------- c: shares over time
    axc = S.axes_mm(fig, 103.0, 66.0, 78.0, 49.0)
    S.ref_line(axc, 0)
    pc = [r for r in rows if r["panel"] == "c"]
    draw_time_series(axc, pc, lambda d0, d1: (d0 + d1) / 2, SHIFT_C)
    shape_key(axc, list(by_series(pc, SHAPES).items()), -14.0, 62.0, 7.0, gap=0.6)
    axc.set_xlim(-14.5, 15.0)
    axc.set_xticks([-14, -7, 0, 7, 14])
    axc.set_ylim(0, 100)
    axc.set_yticks([0, 25, 50, 75, 100])
    axc.set_xlabel("Days from the revision")
    axc.set_ylabel("Settled-fact replies (%)")
    S.style_axes(axc)

    # ---------------------------------------------------------------- key and letters
    for kx, period in ((128.0, BEFORE), (154.0, AFTER)):
        fig.add_artist(Line2D([kx / Wf], [1 - 2.0 / Hf], transform=fig.transFigure, marker="o", ms=3.2, ls="none",
                              color=COLOUR[period], mec="white", mew=0.3))
        S.text_mm(fig, kx + 1.6, 2.0, period, va="center")
    S.panel_label(fig, "a", 0.5, 0.6)
    S.panel_label(fig, "b", 0.5, 64.4)
    S.panel_label(fig, "c", 88.0, 64.4)

    S.save(fig, STEM, exempt_reason="Panels are placed by hand in mm: a spans the width, and b is narrower "
                                    "than c to leave room for its row labels.")


def main():
    S.setup()
    draw()


if __name__ == "__main__":
    main()
