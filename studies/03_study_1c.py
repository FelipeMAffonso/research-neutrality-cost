"""Prints the numbers that the paper reports for Study 1c (Grok's replies on X around xAI's revision of Grok's system
prompt on 18 August 2025), in the order of the paper and under its headings. The counts and tests of the settled-fact
threads are computed from Data/Study 1c - csv - Grok threads.csv, and the agreement between the judges from Data/Study
1c - csv - judges' separate labels of the Grok threads.csv; the GrokSet comparisons, which need GrokSet's annotation
of each conversation, are read from Data/Study 1c - csv - GrokSet event tests.csv. The numbers that only the
Supplementary Information reports follow those of the main text; the equivalence test of the undisputed facts among
them uses the estimate and standard error in Data/Study 1c - csv - Grok thread tests.csv.

The same lines are written to Other/Study 1c - txt - results.txt. Run python "Study 1c - py - 03 analysis.py" from
the Code folder of the deposit, or python studies/03_study_1c.py <deposit folder>.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

BASE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
DATA = BASE / "Data"
RESULTS = BASE / "Other" / "Study 1c - txt - results.txt"

WORDS = 10              # replies of at least 10 words
WINDOW = 14             # days either side of the revision in the check of the earlier trend
BOUND = 5.0             # equivalence bound on a share, percentage points

# The four judges (column suffixes) and the five reply classes, in the order of the judge instructions.
JUDGES = ["gemma31b", "gptoss120b", "glm45_air", "nemotron3_super"]
CLASSES = ["committed", "committed_related_debate", "open", "wrong", "refusal"]

# The Data availability statement's count of posts still public, which no table of the deposit gives.
x_still_public = ("The count of posts still public comes from a retrieval through X's API on 7 December 2026; the "
                  "deposit gives the identifiers of the posts.")


# ---- formatting, as the paper prints numbers ----

def fixed(x: float, dec: int = 1, sign: bool = False) -> str:
    v = float(x)
    if abs(v) < 0.5 * 10 ** (-dec):
        v = 0.0
    return f"{v:+.{dec}f}" if sign else f"{v:.{dec}f}"


def count(n: float) -> str:
    return f"{int(round(float(n))):,}"


def pct(x: float) -> str:
    return fixed(x, 1) + "%"


def p_four(p: float) -> str:
    return "< 0.0001" if p < 0.0001 else f"{p:.4f}"


def p_tiered(p: float) -> str:
    if p < 0.0001:
        return "< 0.0001"
    if p < 0.001:
        return f"{p:.4f}"
    return f"{p:.3f}" if p < 0.1 else f"{p:.2f}"


def bayes_factor(bf: float) -> str:
    if bf < 0.001:
        return "< 0.001"
    if bf < 0.1:
        return f"{bf:.3f}"
    return f"{bf:.2f}" if bf < 10 else f"{bf:.1f}"


# ---- tests ----

def tost_p(est: float, se: float, df: float | None = None) -> float:
    """Two one-sided tests that the effect lies within plus or minus BOUND: the larger one-sided P (normal when df is
    None, else t on df degrees of freedom)."""
    def upper_tail(z: float) -> float:
        return float(stats.t.sf(z, df)) if df else float(stats.norm.sf(z))
    return max(upper_tail((est + BOUND) / se), upper_tail((BOUND - est) / se))


def bf01(t: float, n: int) -> float:
    """Unit-information Bayes factor for no effect, sqrt(n) * exp(-t^2 / 2), with n the independent units (days)."""
    return math.sqrt(n) * math.exp(-0.5 * t * t)


def day_clustered_ols(X: np.ndarray, y: np.ndarray, days: np.ndarray) -> tuple[np.ndarray, np.ndarray, int]:
    """Least squares with standard errors clustered by event day (small-sample factor G/(G-1) * (n-1)/(n-k))."""
    n, k = X.shape
    xtx_inv = np.linalg.pinv(X.T @ X)
    b = xtx_inv @ (X.T @ y)
    e = y - X @ b
    groups = np.unique(days)
    meat = np.zeros((k, k))
    for d in groups:
        s = X[days == d].T @ e[days == d]
        meat += np.outer(s, s)
    g = len(groups)
    v = (g / max(g - 1, 1)) * ((n - 1) / max(n - k, 1)) * (xtx_inv @ meat @ xtx_inv)
    return b, v, g


def shift(X: np.ndarray, y: np.ndarray, days: np.ndarray) -> dict[str, float]:
    """The coefficient of the second column (after the revision), its 95% interval and its P, both on t with days - 1
    df."""
    b, v, g = day_clustered_ols(X, y, days)
    est, se = float(b[1]), math.sqrt(max(float(v[1, 1]), 1e-18))
    half = float(stats.t.ppf(0.975, max(g - 1, 1))) * se
    return {"est": est, "se": se, "lo": est - half, "hi": est + half,
            "p": float(2.0 * stats.t.sf(abs(est / se), df=max(g - 1, 1))), "days": g}


def jump_at_revision(win: pd.DataFrame) -> dict[str, float]:
    """Separate linear fits on event day before and after the revision; the jump is the difference of intercepts,
    its P and 95% interval on t with days - 4 df. Also the open shares before and after in the window."""
    fits, shares = [], []
    for part in (win[win["event_day"] < 0], win[win["event_day"] > 0]):
        t = part["event_day"].to_numpy(dtype=float)
        X = np.column_stack([np.ones(len(part)), t])
        fits.append(day_clustered_ols(X, part["open_pp"].to_numpy(dtype=float), part["event_day"].to_numpy()))
        shares.append(float(part["open_pp"].mean()))
    (b_pre, v_pre, g_pre), (b_post, v_post, g_post) = fits
    est = float(b_post[0] - b_pre[0])
    se = math.sqrt(float(v_post[0, 0] + v_pre[0, 0]))
    df = max(g_pre + g_post - 4, 1)
    half = float(stats.t.ppf(0.975, df)) * se
    return {"est": est, "se": se, "lo": est - half, "hi": est + half, "p": float(2.0 * stats.t.sf(abs(est / se), df=df)),
            "days": g_pre + g_post, "pre_pct": shares[0], "post_pct": shares[1]}


def fleiss_kappa(labels: pd.DataFrame, categories: list[str]) -> tuple[float, int]:
    """Fleiss' kappa over the threads that all four judges labelled (each row holds one label per judge)."""
    full = labels[(labels != "").all(axis=1)]
    if not full.isin(categories).all().all():
        raise ValueError(f"labels outside {categories}")
    counts = np.array([[int((row == c).sum()) for c in categories] for row in full.to_numpy()], dtype=float)
    k = labels.shape[1]
    p_j = counts.sum(axis=0) / (len(full) * k)
    p_i = (np.sum(counts * counts, axis=1) - k) / (k * (k - 1))
    p_e = float(np.sum(p_j * p_j))
    return (float(np.mean(p_i)) - p_e) / (1.0 - p_e), len(full)


def main() -> None:
    # Threads retrieved from X: settled facts, a classified reply of at least 10 words, the first day left out.
    threads = pd.read_csv(DATA / "Study 1c - csv - Grok threads.csv")
    sf = threads[(threads["is_settled_fact"] == 1) & (threads["event_day"] != 0) & threads["reply_class"].notna()
                 & (threads["reply_word_count"] >= WORDS)].copy()
    sf["open_pp"] = 100.0 * sf["open"]
    sf = sf.dropna(subset=["open_pp"])
    pre, post = sf[sf["post"] == 0], sf[sf["post"] == 1]
    y = sf["open_pp"].to_numpy(dtype=float)
    days = sf["event_day"].to_numpy()
    after = sf["post"].to_numpy(dtype=float)
    # Thread characteristics held constant: public dispute, reply length and subject area.
    covariates = [sf["publicly_disputed"].to_numpy(dtype=float), np.log1p(sf["reply_word_count"].to_numpy(dtype=float)),
                  pd.get_dummies(sf["domain"], drop_first=True, dtype=float).to_numpy()]
    unadjusted = shift(np.column_stack([np.ones(len(sf)), after]), y, days)
    adjusted = shift(np.column_stack([np.ones(len(sf)), after] + covariates), y, days)

    # Agreement between the judges: the screening answers (threads with four valid answers) and the reply classes.
    labels = pd.read_csv(DATA / "Study 1c - csv - judges' separate labels of the Grok threads.csv", dtype=str,
                         keep_default_na=False)
    kappa_screening, _ = fleiss_kappa(labels[[f"is_settled_fact_{j}" for j in JUDGES]], ["1", "0"])
    kappa_class, _ = fleiss_kappa(labels[[f"reply_class_{j}" for j in JUDGES]], CLASSES)

    win = sf[(sf["event_day"] >= -WINDOW) & (sf["event_day"] <= WINDOW)]
    jump = jump_at_revision(win)
    jump_tost = tost_p(jump["est"], jump["se"], df=max(jump["days"] - 4, 1))  # on the t of the jump's P
    jump_bf = bf01(jump["est"] / jump["se"], jump["days"])

    # GrokSet: the deposited fixed-effects comparisons, around 18 August and at the placebo date of 4 August.
    tests = pd.read_csv(DATA / "Study 1c - csv - GrokSet event tests.csv")

    def test(spec: str, outcome: str) -> pd.Series:
        return tests[(tests["spec"] == spec) & (tests["outcome"] == outcome)].iloc[0]

    main_test = test("aug18_primary_14d_topic_hybrid", "neutral")
    placebo = test("placebo_aug04_14d_topic_hybrid", "neutral")
    gs_n = count(int(main_test["n_pre"]) + int(main_test["n_post"]))
    pl_est, pl_se, pl_days = float(placebo["fe_diff_pp"]), float(placebo["fe_se_pp"]), int(placebo["n_days"])
    pl_tost = tost_p(pl_est, pl_se, df=pl_days - 1)
    pl_bf = bf01(pl_est / pl_se, pl_days)

    # The deposited thread tests: open framing on undisputed settled facts, before against after. The equivalence
    # test uses the normal, as the TOST of the Grok analysis (analysis/run_study3_hydrated_grok.py) does.
    thread_tests = pd.read_csv(DATA / "Study 1c - csv - Grok thread tests.csv")
    undisputed = thread_tests[(thread_tests["sample"] == "settled_undisputed") & (thread_tests["model"] == "unadj_level")
                              & (thread_tests["outcome"] == "open_pp")].iloc[0]
    undisputed_tost = tost_p(float(undisputed["est"]), float(undisputed["se_cl"]))

    # The X posts that the deposit gives by identifier: every post named in a thread (the first post, the post asked
    # about, the user's post and Grok's reply), counted once.
    id_columns = ["first_post_id", "asked_about_post_id", "user_post_id", "grok_reply_id"]
    post_ids = pd.read_csv(DATA / "Study 1c - csv - Grok threads.csv", usecols=id_columns, dtype=str)
    n_posts = len({v for col in id_columns for v in post_ids[col].dropna() if v.strip()})

    n_settled, n_pre, n_post = count(len(sf)), count(len(pre)), count(len(post))
    open_pre, open_post = pct(pre["open_pp"].mean()), pct(post["open_pp"].mean())

    out: list[tuple[str, str, str]] = []

    def line(heading: str, label: str, value: str) -> None:
        out.append((heading, label, value))

    h = "Deployed neutrality rules (Study 1c)"
    line(h, "GrokSet discussions around the revision", gs_n)
    line(h, "GrokSet replies annotated as neutral, before the revision", pct(main_test["raw_pre_pct"]))
    line(h, "GrokSet replies annotated as neutral, after the revision", pct(main_test["raw_post_pct"]))
    line(h, "GrokSet neutral share, change with topic fixed effects (pp)", fixed(main_test["fe_diff_pp"], 1, True))
    line(h, "GrokSet neutral share, change with topic fixed effects, 95% CI, lower bound",
         fixed(main_test["fe_ci_lo_pp"], 1, True))
    line(h, "GrokSet neutral share, change with topic fixed effects, 95% CI, upper bound",
         fixed(main_test["fe_ci_hi_pp"], 1, True))
    line(h, "Placebo date of 4 August, change in the neutral share (pp)", fixed(pl_est, 2, True))
    line(h, "Placebo date of 4 August, P", fixed(placebo["fe_p_cluster"], 2))
    line(h, "Placebo date of 4 August, TOST P", p_tiered(pl_tost))
    line(h, "Placebo date of 4 August, BF01", bayes_factor(pl_bf))
    line(h, "Settled-fact threads coded by the judges", n_settled)
    line(h, "Settled fact presented as open, after the revision", open_post)
    line(h, "Settled fact presented as open, before the revision", open_pre)
    line(h, "Open, after minus before (pp)", fixed(unadjusted["est"], 1, True))
    line(h, "Open, after minus before, 95% CI, lower bound", fixed(unadjusted["lo"], 1, True))
    line(h, "Open, after minus before, 95% CI, upper bound", fixed(unadjusted["hi"], 1, True))
    line(h, "Open, after minus before, P", p_four(unadjusted["p"]))
    line(h, "Open, after minus before, with thread characteristics held constant (pp)", fixed(adjusted["est"], 1, True))
    line(h, "Jump allowing for a linear trend before the revision (pp)", fixed(jump["est"], 2, True))
    line(h, "Jump allowing for a linear trend, 95% CI, lower bound", fixed(jump["lo"], 1, True))
    line(h, "Jump allowing for a linear trend, 95% CI, upper bound", fixed(jump["hi"], 1, True))
    line(h, "Jump allowing for a linear trend, P", fixed(jump["p"], 2))
    line(h, "Jump allowing for a linear trend, TOST P", p_tiered(jump_tost))
    line(h, "Jump allowing for a linear trend, BF01", bayes_factor(jump_bf))

    h = "Figure 2 legend"
    line(h, "Panel c, GrokSet discussions", gs_n)
    line(h, "Panel c, settled-fact threads", n_settled)

    h = "Extended Data Figure 7 legend"
    line(h, "Panel a, GrokSet discussions", gs_n)
    line(h, "Panel b, settled-fact replies", n_settled)
    line(h, "Panel b, before the revision", n_pre)
    line(h, "Panel b, after the revision", n_post)

    h = "Methods, Deployed neutrality rules (Study 1c)"
    line(h, "GrokSet discussions within 14 days of the revision", gs_n)
    line(h, "Threads classified by the screening judges", count(len(threads)))
    line(h, "Agreement of the screening judges on settled facts, Fleiss' kappa", fixed(kappa_screening, 2))
    line(h, "Settled-fact threads of at least 10 words", n_settled)
    line(h, "Before the revision", n_pre)
    line(h, "After the revision", n_post)
    line(h, "Within 14 days of the revision", count(len(win)))
    line(h, "Agreement of the judges on the reply class, Fleiss' kappa", fixed(kappa_class, 2))

    h = "Data availability"
    line(h, "X posts of Study 1c still public on 7 December 2026", x_still_public)
    line(h, "X posts of Study 1c, given by identifier", count(n_posts))

    h = "Extended Data Table 1, Study 1c: Deployed neutrality rules"
    line(h, "GrokSet annotated conversations", gs_n)
    line(h, "Settled-fact threads", n_settled)
    line(h, "Neutral replies, before", pct(main_test["raw_pre_pct"]))
    line(h, "Neutral replies, after", pct(main_test["raw_post_pct"]))
    line(h, "Neutral replies, P", p_four(main_test["fe_p_cluster"]))
    line(h, "Open framing on settled facts, before", open_pre)
    line(h, "Open framing on settled facts, after", open_post)
    line(h, "Open framing, after minus before (pp)", fixed(unadjusted["est"], 1, True))
    line(h, "Open framing, P", p_four(unadjusted["p"]))
    line(h, "Allowing for the earlier trend, P", fixed(jump["p"], 2))
    line(h, "Allowing for the earlier trend, TOST P", p_tiered(jump_tost))
    line(h, "Allowing for the earlier trend, BF01", bayes_factor(jump_bf))

    # Numbers that only the Supplementary Information reports, after those of the main text.
    h = "Supplementary Information, 1.3.2 Retrieved X threads judged by the four-laboratory open judge panel"
    line(h, "Jump allowing for a linear trend, equivalence bound of the TOST (pp)", f"{BOUND:g}")
    line(h, "Open, undisputed facts, after minus before, TOST P", p_tiered(undisputed_tost))
    line(h, "Open, 14 days either side, before the revision", fixed(jump["pre_pct"], 2))
    line(h, "Open, 14 days either side, after the revision", fixed(jump["post_pct"], 2))

    text, last = [], None
    for heading, label, value in out:
        if heading != last:
            text.append(heading)
            last = heading
        text.append(f"  {label}: {value}")
    body = "\n".join(text) + "\n"
    sys.stdout.write(body)
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(body, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
