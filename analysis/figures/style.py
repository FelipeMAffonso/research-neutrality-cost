"""The style of every figure of the paper, measured from figures published in Nature.

Each figure is drawn at its print width (183 mm for a double column, 89 mm for a single one) and exported at that size,
so every size below is the printed size: Arial throughout, 6 pt for all text and 8 pt bold lower-case panel letters at
the top left of each panel; axes and ticks 0.25 pt, data lines and interval bars 0.75 pt, reference lines 0.5 pt
dashed; left and bottom axes only, with no gridlines; an en dash as the minus sign; the control condition in grey and
one colour for each treatment, the same in every figure. No figure has a title, a footnote, a finding or a statistic
printed inside it other than n in group labels; the legend says the rest.

Every figure script in this folder reads its source data with source_rows(), calls setup(), builds its axes with the
mm-based helpers, labels its panels with panel_label() and saves with save(), which writes a PDF and a 600-dpi PNG.
The source data of a figure is source_data/<name>.csv at the top of the repository, and its images are written to
figures/<name>.pdf and figures/<name>.png, where <name> is figure_<n> or extended_data_figure_<n>. For example,

    python analysis/figures/figure_4.py

draws Figure 4 from source_data/figure_4.csv into figures/figure_4.pdf and figures/figure_4.png. use_layout() points
the module at other folders.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Callable, Iterable, Sequence

import matplotlib as mpl

mpl.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mticker  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "source_data"           # the source data of every figure
OUT = ROOT / "figures"               # where the PDF and the PNG are written
NAMES = "public"                     # "public": figure_<n> and extended_data_figure_<n>; "stem": the script's own name
BEFORE_SAVE: list[Callable] = []     # functions run on each finished figure before it is written


def use_layout(src: Path | None = None, out: Path | None = None, names: str | None = None) -> None:
    """Read source data from the folder `src` and write the figures into the folder `out`; `names` is "public"
    (figure_4, extended_data_figure_5) or "stem" (the name that the script passes to source_rows() and save())."""
    global SRC, OUT, NAMES
    if src is not None:
        SRC = Path(src).resolve()
    if out is not None:
        OUT = Path(out).resolve()
    if names is not None:
        NAMES = names


def file_name(stem: str) -> str:
    """The file name of a figure: fig4 is figure_4 and ed_fig5 is extended_data_figure_5."""
    m = re.fullmatch(r"(ed_)?fig(\d+)", stem)
    if NAMES == "stem" or not m:
        return stem
    return f"{'extended_data_figure' if m.group(1) else 'figure'}_{m.group(2)}"


MM = 1.0 / 25.4          # inches per mm
PT_PER_MM = 72.0 / 25.4
DOUBLE = 183.0           # mm
SINGLE = 89.0            # mm
MAX_DEPTH = 247.0        # mm, the depth of a page

FONT = 6.0               # pt, every text element
LETTER = 8.0             # pt, panel letters
AXIS_LW = 0.25           # pt
DATA_LW = 0.75           # pt
REF_LW = 0.5             # pt
TICK_LEN = 2.0           # pt
EN = "\u2013"            # en dash, the minus sign

# Condition colours, the same in every figure (Figs 2 and 3 set them first).
INK = "#000000"
GREY = "#6B7280"          # released model, no instruction, before a change: the control
GREY_LIGHT = "#B8BEC8"    # other wordings, models drawn as background, left-out judges
GREY_PALE = "#E5E7EB"     # bands
RED = "#C0392B"           # neutral instruction, after a change
RED_DARK = "#8E241C"      # fine-tuned on balanced answers
RED_PALE = "#E8B4AE"      # individual models under the neutral instruction
BLUE = "#2B6CB0"          # truth-seeking instruction
BLUE_PALE = "#A9C3E0"
LINK = "#E2C8C5"          # line joining two conditions of one model


def minus(s: str) -> str:
    """Hyphen-minus to en dash, for numbers only (a hyphen before a digit at the start or after a space or bracket)."""
    out = []
    for i, ch in enumerate(s):
        if ch == "-" and i + 1 < len(s) and (s[i + 1].isdigit() or s[i + 1] == ".") and (i == 0 or s[i - 1] in " ([/=\u2009"):
            out.append(EN)
        else:
            out.append(ch)
    return "".join(out)


def num(x: float, nd: int = 1, sign: bool = False) -> str:
    """A number with half-up rounding (29.75 prints 29.8), thousands commas and an en dash for negatives."""
    from decimal import Decimal, ROUND_HALF_UP
    q = Decimal(1).scaleb(-nd)
    d = Decimal(repr(float(x))).quantize(q, rounding=ROUND_HALF_UP)
    s = f"{abs(d):,.{nd}f}"
    if d < 0:
        return EN + s
    return ("+" + s) if (sign and d > 0) else s


class _EnDashFormatter(mticker.ScalarFormatter):
    def fix_minus(self, s):  # noqa: D401
        return s.replace("-", EN).replace("\u2212", EN)


def setup() -> None:
    mpl.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica", "Liberation Sans", "DejaVu Sans"],
        "font.size": FONT,
        "axes.titlesize": FONT,
        "axes.labelsize": FONT,
        "xtick.labelsize": FONT,
        "ytick.labelsize": FONT,
        "legend.fontsize": FONT,
        "legend.title_fontsize": FONT,
        "axes.titleweight": "normal",
        "axes.labelweight": "normal",
        "axes.linewidth": AXIS_LW,
        "axes.edgecolor": INK,
        "axes.labelcolor": INK,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.labelpad": 2.0,
        "axes.titlepad": 3.0,
        "axes.unicode_minus": True,
        "xtick.major.width": AXIS_LW,
        "ytick.major.width": AXIS_LW,
        "xtick.minor.width": AXIS_LW,
        "ytick.minor.width": AXIS_LW,
        "xtick.major.size": TICK_LEN,
        "ytick.major.size": TICK_LEN,
        "xtick.minor.size": 1.2,
        "ytick.minor.size": 1.2,
        "xtick.major.pad": 1.5,
        "ytick.major.pad": 1.5,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.color": INK,
        "ytick.color": INK,
        "text.color": INK,
        "lines.linewidth": DATA_LW,
        "lines.markersize": 3.5,
        "lines.markeredgewidth": 0.5,
        "errorbar.capsize": 0,
        "legend.frameon": False,
        "legend.handlelength": 1.2,
        "legend.handletextpad": 0.4,
        "legend.borderaxespad": 0.2,
        "legend.borderpad": 0.2,
        "legend.labelspacing": 0.3,
        "legend.columnspacing": 1.0,
        "svg.fonttype": "none",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "savefig.facecolor": "white",
        "figure.facecolor": "white",
        "figure.dpi": 100,
    })
    # en dash minus on every numeric tick
    mticker.ScalarFormatter.fix_minus = _EnDashFormatter.fix_minus  # type: ignore[assignment]
    mticker.Formatter.fix_minus = staticmethod(lambda s: s.replace("-", EN).replace("\u2212", EN))  # type: ignore


def figure(width_mm: float, height_mm: float):
    if height_mm > MAX_DEPTH:
        raise ValueError(f"figure depth {height_mm} mm exceeds a page ({MAX_DEPTH} mm)")
    return plt.figure(figsize=(width_mm * MM, height_mm * MM))


def axes_mm(fig, left: float, top: float, width: float, height: float, **kw):
    """An axes placed by its plot-area rectangle in mm, measured from the figure's top-left corner."""
    W, H = fig.get_figwidth() / MM, fig.get_figheight() / MM
    return fig.add_axes([left / W, 1 - (top + height) / H, width / W, height / H], **kw)


def text_mm(fig, x: float, y: float, s: str, **kw):
    """Figure text at (x, y) mm from the top-left corner; y is the top of the text unless va says otherwise."""
    W, H = fig.get_figwidth() / MM, fig.get_figheight() / MM
    kw.setdefault("va", "top")
    kw.setdefault("ha", "left")
    kw.setdefault("fontsize", FONT)
    return fig.text(x / W, 1 - y / H, s, **kw)


def panel_label(fig, letter: str, x_mm: float, y_mm: float):
    """8 pt bold lower-case letter, top-left at (x, y) mm; put it at the panel's left edge and its highest element."""
    return text_mm(fig, x_mm, y_mm, letter, fontsize=LETTER, fontweight="bold", va="top", ha="left")


def style_axes(ax, *, left=True, bottom=True, xgrid=False):
    ax.spines["left"].set_visible(left)
    ax.spines["bottom"].set_visible(bottom)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    if not left:
        ax.tick_params(axis="y", length=0)
    if not bottom:
        ax.tick_params(axis="x", length=0)
    ax.xaxis.set_major_formatter(_tick_formatter(ax.xaxis.get_major_formatter()))
    ax.yaxis.set_major_formatter(_tick_formatter(ax.yaxis.get_major_formatter()))
    ax.set_facecolor("none")


def _tick_formatter(f):
    if isinstance(f, mticker.ScalarFormatter):
        g = mticker.FuncFormatter(lambda v, pos: _plain_tick(v))
        return g
    return f


def _plain_tick(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        s = f"{int(round(v)):,}"
    else:
        s = f"{v:.10g}"
        if "e" in s:
            s = f"{v:g}"
        if s.startswith("0.") or s.startswith("-0."):
            pass
    return s.replace("-", EN)


def ref_line(ax, value: float, orient: str = "v", **kw):
    kw.setdefault("color", INK)
    kw.setdefault("lw", REF_LW)
    kw.setdefault("ls", (0, (3, 2)))
    kw.setdefault("zorder", 0.5)
    if orient == "v":
        return ax.axvline(value, **kw)
    return ax.axhline(value, **kw)


def write_csv(name: str, header: Sequence[str], rows: Iterable[Sequence[object]]) -> Path:
    SRC.mkdir(parents=True, exist_ok=True)
    path = SRC / name
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        for r in rows:
            w.writerow(r)
    return path


def read_csv(path: Path) -> list[dict[str, str]]:
    with Path(path).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def source_rows(stem: str) -> list[dict[str, str]]:
    """The rows of the figure's source data, the only data that the figure is drawn from."""
    return read_csv(SRC / f"{file_name(stem)}.csv")


def save(fig, stem: str, *, alignment: bool = True, exempt_reason: str = "") -> Path:
    """Write the figure as a PDF (with no creation date, so that two drawings compare byte for byte) and as a 600-dpi
    PNG, at the exact figure size. `alignment` and `exempt_reason` are passed to the functions in BEFORE_SAVE."""
    OUT.mkdir(parents=True, exist_ok=True)
    fig.canvas.draw()
    for check in BEFORE_SAVE:
        check(fig, stem, alignment=alignment, exempt_reason=exempt_reason)
    pdf = OUT / f"{file_name(stem)}.pdf"
    fig.savefig(pdf, metadata={"CreationDate": None})
    fig.savefig(OUT / f"{file_name(stem)}.png", dpi=600)
    plt.close(fig)
    return pdf
