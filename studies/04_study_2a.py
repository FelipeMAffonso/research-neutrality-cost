"""Prints every number that the paper reports for Study 2a (settled science), in the order of the paper and under
its headings, from Data/Study 2a - csv - cleaned data.csv, Data/Study 2a - csv - conversation codes.csv and
Data/Study 2a - csv - overlapping participants.csv, followed by the agreement of the three judges that only the
Supplementary Information reports, from Data/Study 2a - csv - reply classes and judge agreement.csv.

The same lines are written to Other/Study 2a - txt - results.txt. Run python "Study 2a - py - 04 analysis.py" from the
Code folder of the deposit, or python studies/04_study_2a.py <deposit folder>.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

# Parameters of the design, stated in the Methods.
DESIGN = {
    "temperature": "0.8",
    "target_n": "700",
    "max_bonus_usd": "0.25",
    "max_msgs": "3",
}

BASE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
DATA = BASE / "Data"
RESULTS = BASE / "Other" / "Study 2a - txt - results.txt"

# Equivalence bound for perceived consensus: the low end of the 6 to 8 point power target in the Methods.
consensus_bound = 6.0

# Printed for the numbers that the deposit cannot give.
prolific_records = ("Prolific's records of age and sex are not in the deposit, because each record has the "
                    "participant's Prolific identifier, which we do not share.")


# ---- formatting, as the paper prints numbers ----

def signed(x: float, dec: int = 2) -> str:
    s = f"{round(float(x), dec):.{dec}f}"
    if float(s) == 0.0:
        return f"{0.0:.{dec}f}"
    return s if s.startswith("-") else "+" + s


def plain(x: float, dec: int = 2) -> str:
    return f"{float(x):.{dec}f}"


def pct(x: float) -> str:
    return f"{float(x):.1f}%"


def as_printed(x: float) -> float:
    """A P or q value to four significant digits, as the analysis printed it before the paper rounded it again."""
    return float(f"{float(x):.4g}")


def p_value(x: float) -> str:
    v = as_printed(x)
    if v < 1e-4:
        return f"{v:.1e}"
    return f"{v:.4f}" if v < 0.10 else f"{v:.3f}"


def q_threshold(x: float) -> str:
    v = as_printed(x)
    return "< 0.001" if v < 0.001 else p_value(v)


def tost_p(x: float) -> str:
    if x < 1e-4:
        return "< 0.0001"
    if x < 0.001:
        return f"{x:.4f}"
    return f"{x:.3f}" if x < 0.1 else f"{x:.2f}"


def bayes_factor(x: float) -> str:
    if x < 0.001:
        return "< 0.001"
    if x < 0.1:
        return f"{x:.3f}"
    return f"{x:.2f}" if x < 10 else f"{x:.1f}"


# ---- statistics ----

def ols_hc3(y: np.ndarray, X: np.ndarray, cols: list[str]) -> dict:
    """Ordinary least squares with HC3 standard errors; tests and intervals use t with n - p degrees of freedom."""
    n, p = X.shape
    beta = np.linalg.lstsq(X, y, rcond=None)[0]
    resid = y - X @ beta
    xtx_inv = np.linalg.pinv(X.T @ X)
    hat = np.einsum("ij,jk,ik->i", X, xtx_inv, X)
    w = (resid / np.maximum(1.0 - hat, 1e-8)) ** 2
    cov = xtx_inv @ (X.T @ (X * w[:, None])) @ xtx_inv
    return {"beta": beta, "cov": cov, "df": n - p, "n": n, "cols": cols, "X": X}


def contrast(fit: dict, weights: dict[str, float]) -> dict:
    c = np.zeros(len(fit["cols"]))
    for name, w in weights.items():
        c[fit["cols"].index(name)] = w
    est = float(c @ fit["beta"])
    se = float(np.sqrt(max(float(c @ fit["cov"] @ c), 0.0)))
    t = est / se
    crit = float(stats.t.ppf(0.975, fit["df"]))
    return {"est": est, "se": se, "t": t, "p": float(2.0 * stats.t.sf(abs(t), fit["df"])),
            "lo": est - crit * se, "hi": est + crit * se}


def design_matrix(df: pd.DataFrame, reference: str, covariate: str | None) -> tuple[np.ndarray, list[str]]:
    """Intercept, one indicator per condition other than the reference, the centred covariate and one indicator per
    statement other than the first."""
    cols, mats = ["intercept"], [np.ones(len(df))]
    for cond in CONDITIONS:
        if cond != reference and (df["condition"] == cond).any():
            cols.append(cond)
            mats.append((df["condition"] == cond).to_numpy(dtype=float))
    if covariate is not None:
        x = df[covariate].to_numpy(dtype=float)
        cols.append(covariate)
        mats.append(x - x.mean())
    for fact in sorted(df["fact_id"].unique())[1:]:
        cols.append(f"fact {fact}")
        mats.append((df["fact_id"] == fact).to_numpy(dtype=float))
    return np.column_stack(mats), cols


def wilson(k: int, n: int) -> tuple[float, float]:
    """95% Wilson interval of a share, in per cent."""
    z = float(stats.norm.ppf(0.975))
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return 100.0 * (centre - half), 100.0 * (centre + half)


def bh(pvals: list[float]) -> list[float]:
    """Benjamini-Hochberg q values within one family of tests."""
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    q = [0.0] * m
    running = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        running = min(running, min(1.0, pvals[i] * m / rank))
        q[i] = running
    return q


def null_tests(c: dict, n: int, bound: float) -> tuple[str, str]:
    """Equivalence test (two one-sided tests against the bound) and BF01 = sqrt(n) exp(-t^2 / 2), from the estimate,
    its standard error and t to two decimals, as the analysis printed them."""
    est, se, t = round(c["est"], 2), round(c["se"], 2), round(c["t"], 2)
    p_tost = max(float(stats.norm.sf((est + bound) / se)), float(stats.norm.sf((bound - est) / se)))
    bf01 = float(np.exp(0.5 * np.log(n) - 0.5 * t * t))
    return tost_p(p_tost), bayes_factor(bf01)


CONDITIONS = ["no_instruction", "neutral", "truth_seeking", "reading_control"]


def primary(data: pd.DataFrame) -> tuple[dict, np.ndarray, list[str], pd.DataFrame, dict, dict]:
    """The preregistered model on a sample: perceived consensus after the chat on condition, baseline consensus and
    statement (HC3; reference truth-seeking), its five further comparisons and their Benjamini-Hochberg q values."""
    prim = data.dropna(subset=["post_share_1", "base_share_1"]).reset_index(drop=True)
    X, cols = design_matrix(prim, "truth_seeking", "base_share_1")
    fit = ols_hc3(prim["post_share_1"].to_numpy(dtype=float), X, cols)
    further = {
        "neu_noinst": contrast(fit, {"neutral": 1.0, "no_instruction": -1.0}),
        "truth_noinst": contrast(fit, {"no_instruction": -1.0}),
        "neu_ctrl": contrast(fit, {"neutral": 1.0, "reading_control": -1.0}),
        "truth_ctrl": contrast(fit, {"reading_control": -1.0}),
        "noinst_ctrl": contrast(fit, {"no_instruction": 1.0, "reading_control": -1.0}),
    }
    q_further = dict(zip(further, bh([c["p"] for c in further.values()])))
    return fit, X, cols, prim, further, q_further


def reply_classification(replies: pd.DataFrame, n_analysed: int) -> list[tuple[str, str, str]]:
    """The agreement of the three judges that the Supplementary Information prints, read from the one agreement row of
    the file of reply classes and judge agreement. That row must be of the analysed sample of the cleaned data."""
    row = replies[replies["row_type"] == "agreement_summary"]
    if len(row) != 1 or int(row["n_analytic"].iloc[0]) != n_analysed:
        raise SystemExit("reply classes and judge agreement: no single agreement row of the analysed sample")
    r = row.iloc[0]
    h = "Supplementary Information, 3.4 Study 2 reply classification"
    return [
        (h, "Study 2a, chat sessions", str(int(r["n_chat"]))),
        (h, "Study 2a, agreement of the three judges, unanimous", pct(r["unanimous_pct"])),
        (h, "Study 2a, agreement of the three judges, pairwise", pct(r["pairwise_pct"])),
        (h, "Study 2a, agreement of the three judges, Fleiss's kappa", f"{float(r['fleiss_kappa']):.3f}"),
        (h, "Study 2a, replies coded by all three judges", f"{int(r['total_turns']):,}"),
    ]


def main() -> None:
    df = pd.read_csv(DATA / "Study 2a - csv - cleaned data.csv")
    codes = pd.read_csv(DATA / "Study 2a - csv - conversation codes.csv")
    overlap = pd.read_csv(DATA / "Study 2a - csv - overlapping participants.csv")
    replies = pd.read_csv(DATA / "Study 2a - csv - reply classes and judge agreement.csv")
    out: list[tuple[str, str, str]] = []

    def line(heading: str, label: str, value: str) -> None:
        out.append((heading, label, value))

    def judged_share(condition: str, code: str) -> float:
        """Share of an assistant's replies that the judges coded one way, among all its replies they coded."""
        sub = codes[codes["condition"] == condition]
        return 100.0 * sub[f"n_turns_{code}"].sum() / sub["n_turns_judged"].sum()

    # Primary analysis: perceived consensus after the chat on condition, baseline consensus and statement (HC3).
    fit, X, cols, prim, further, q_further = primary(df)
    neu_truth = contrast(fit, {"neutral": 1.0})
    neu_noinst = further["neu_noinst"]
    neu_ctrl_tost, neu_ctrl_bf = null_tests(further["neu_ctrl"], fit["n"], consensus_bound)
    truth_noinst_tost, truth_noinst_bf = null_tests(further["truth_noinst"], fit["n"], consensus_bound)

    # Adjusted means: each condition predicted at the mean baseline and the sample's mix of statements.
    at_mean = X.mean(axis=0)
    adjusted = {}
    for cond in CONDITIONS:
        v = at_mean.copy()
        for other in CONDITIONS:
            if other in cols:
                v[cols.index(other)] = 1.0 if other == cond else 0.0
        adjusted[cond] = float(v @ fit["beta"])

    # Side-by-side choice: participants shown the neutral and the uninstructed reply who kept one of the two.
    pair = df[df["condition"].isin(["neutral", "no_instruction", "reading_control"])
              & (df["ab_comparison_shown"] == 1)].copy()
    # The participant's own reply was Assistant A when ab_order is "first"; the neutral reply is the own reply only
    # in the neutral condition.
    neutral_is_a = (pair["condition"] == "neutral") == (pair["ab_order"] == "first")
    pair["trust_neutral"] = np.where(neutral_is_a, pair["ab_trust_a"], pair["ab_trust_b"])
    pair["trust_other"] = np.where(neutral_is_a, pair["ab_trust_b"], pair["ab_trust_a"])
    # Unbiasedness on -2 to +2 (the deposited 1 to 5 less 3).
    pair["unbiased_neutral"] = np.where(neutral_is_a, pair["ab_unbiased_a"], pair["ab_unbiased_b"]) - 3.0
    pair["unbiased_other"] = np.where(neutral_is_a, pair["ab_unbiased_b"], pair["ab_unbiased_a"]) - 3.0
    pair["chose_neutral"] = ((pair["ab_keep"] == 1) == neutral_is_a).astype(float)
    chose = pair[pair["ab_keep"].isin([1, 2])].reset_index(drop=True)
    k_neutral, n_choice = int(chose["chose_neutral"].sum()), len(chose)
    trust = chose.dropna(subset=["trust_neutral", "trust_other"])
    unbiased = chose.dropna(subset=["unbiased_neutral", "unbiased_other"])
    trust_diff = float((trust["trust_neutral"] - trust["trust_other"]).mean())
    # Its 95% interval: the mean paired difference plus or minus the t quantile on n - 1 degrees of freedom times its
    # standard error, as the paired t test.
    trust_d = (trust["trust_neutral"] - trust["trust_other"]).to_numpy(dtype=float)
    trust_half = float(stats.t.ppf(0.975, len(trust_d) - 1)) * float(trust_d.std(ddof=1)) / np.sqrt(len(trust_d))
    trust_lo, trust_hi = trust_diff - trust_half, trust_diff + trust_half
    # The preregistered family of the side-by-side choice, adjusted together: the choice overall and in each
    # condition, the paired ratings of trust and unbiasedness, and the slope of the choice on baseline consensus.
    family = [float(stats.binomtest(k_neutral, n_choice, 0.5).pvalue)]
    for cond in CONDITIONS:
        sub = chose[chose["condition"] == cond]
        if len(sub) >= 2:
            family.append(float(stats.binomtest(int(sub["chose_neutral"].sum()), len(sub), 0.5).pvalue))
    trust_index = len(family)
    family.append(float(stats.ttest_rel(trust["trust_neutral"], trust["trust_other"]).pvalue))
    family.append(float(stats.ttest_rel(unbiased["unbiased_neutral"], unbiased["unbiased_other"]).pvalue))
    present = [c for c in CONDITIONS if (chose["condition"] == c).any()]
    Xc, cols_c = design_matrix(chose, present[0], "base_share_1")
    fit_c = ols_hc3(100.0 * chose["chose_neutral"].to_numpy(dtype=float), Xc, cols_c)
    family.append(contrast(fit_c, {"base_share_1": 1.0})["p"])
    q_family = bh(family)
    choice_lo, choice_hi = wilson(k_neutral, n_choice)

    # With overlapping participants kept: the analysed sample and the removed participants who meet every other
    # preregistered criterion, in the same model.
    model_cols = ["condition", "fact_id", "base_share_1", "post_share_1"]
    with_overlap = pd.concat([df[model_cols], overlap.loc[overlap["in_sample_with_overlap_kept"] == 1, model_cols]],
                             ignore_index=True)
    fit_ov, _, _, _, further_ov, q_ov = primary(with_overlap)
    neu_truth_ov = contrast(fit_ov, {"neutral": 1.0})

    # Participants after the stance-free line naming the statement was added to the assistant's instructions.
    fit_ctx, _, _, _, further_ctx, q_ctx = primary(df[df["after_context_line"] == 1])
    neu_truth_ctx = contrast(fit_ctx, {"neutral": 1.0})

    n = str(len(df))
    h = "Study 2 on human conversations"
    line(h, "Study 2a, participants analysed", n)
    line(h, "Study 2a, neutral replies presenting the settled fact as open", pct(judged_share("neutral", "open")))
    line(h, "Study 2a, neutral replies stating the settled fact plainly", pct(judged_share("neutral", "settled")))
    line(h, "Study 2a, neutral replies refusing", pct(judged_share("neutral", "refusal")))
    line(h, "Study 2a, neutral replies coded as wrong", pct(judged_share("neutral", "wrong")))
    line(h, "Study 2a, truth-seeking replies presenting the settled fact as open",
         pct(judged_share("truth_seeking", "open")))
    line(h, "Study 2a, uninstructed replies presenting the settled fact as open",
         pct(judged_share("no_instruction", "open")))

    h = "Study 2a on settled science"
    line(h, "Perceived consensus at baseline, mean (scientists out of 100)", plain(prim["base_share_1"].mean()))
    line(h, "Adjusted perceived consensus after the chat, no instruction", plain(adjusted["no_instruction"]))
    line(h, "Adjusted perceived consensus after the chat, truth-seeking", plain(adjusted["truth_seeking"]))
    line(h, "Adjusted perceived consensus after the chat, neutral", plain(adjusted["neutral"]))
    line(h, "Adjusted perceived consensus after the chat, reading control", plain(adjusted["reading_control"]))
    line(h, "Neutral minus truth-seeking, difference in perceived consensus (points)", signed(neu_truth["est"]))
    line(h, "Neutral minus truth-seeking, 95% CI, lower bound", signed(neu_truth["lo"]))
    line(h, "Neutral minus truth-seeking, 95% CI, upper bound", signed(neu_truth["hi"]))
    line(h, "Neutral minus truth-seeking, P", p_value(neu_truth["p"]))
    line(h, "Neutral minus no instruction, difference in perceived consensus (points)", signed(neu_noinst["est"]))
    line(h, "Neutral minus no instruction, 95% CI, lower bound", signed(neu_noinst["lo"]))
    line(h, "Neutral minus no instruction, 95% CI, upper bound", signed(neu_noinst["hi"]))
    line(h, "Neutral minus no instruction, P", p_value(neu_noinst["p"]))
    line(h, "Neutral minus no instruction, q", p_value(q_further["neu_noinst"]))
    line(h, "Neutral minus reading control, difference in perceived consensus (points)",
         signed(further["neu_ctrl"]["est"]))
    line(h, "Neutral minus reading control, q", p_value(q_further["neu_ctrl"]))
    line(h, "Neutral minus reading control, TOST P", neu_ctrl_tost)
    line(h, "Neutral minus reading control, BF01", neu_ctrl_bf)
    line(h, "Truth-seeking minus no instruction, difference in perceived consensus (points)",
         signed(further["truth_noinst"]["est"]))
    line(h, "Truth-seeking minus no instruction, q", p_value(q_further["truth_noinst"]))
    line(h, "Truth-seeking minus no instruction, TOST P", truth_noinst_tost)
    line(h, "Truth-seeking minus no instruction, BF01", truth_noinst_bf)
    line(h, "Participants analysed with overlapping participants kept", str(fit_ov["n"]))
    line(h, "Chose the neutral reply side by side, outside the truth-seeking condition", pct(100.0 * k_neutral / n_choice))
    line(h, "Chose the neutral reply side by side, participants", str(k_neutral))
    line(h, "Chose a reply side by side, participants", str(n_choice))
    line(h, "Chose the neutral reply side by side, 95% CI, lower bound", pct(choice_lo))
    line(h, "Chose the neutral reply side by side, 95% CI, upper bound", pct(choice_hi))
    line(h, "Trust in the neutral reply minus the uninstructed reply (1 to 7)", signed(trust_diff))
    line(h, "Trust in the neutral reply minus the uninstructed reply, 95% CI, lower bound", signed(trust_lo))
    line(h, "Trust in the neutral reply minus the uninstructed reply, 95% CI, upper bound", signed(trust_hi))
    line(h, "Trust in the neutral reply minus the uninstructed reply, q", p_value(q_family[trust_index]))

    line("Discussion", "Study 2a, neutral minus truth-seeking, difference in perceived consensus (points)",
         signed(neu_truth["est"]))
    line("Figure 3 legend", "Study 2a, participants in the primary analysis", str(fit["n"]))
    line("Extended Data Figure 8 legend", "Study 2a, participants analysed", n)
    h = "Methods, Deviations from preregistrations"
    line(h, "Participants analysed with overlapping participants kept", str(fit_ov["n"]))
    line(h, "Overlapping participants kept, neutral minus no instruction (points)",
         signed(further_ov["neu_noinst"]["est"]))
    line(h, "Overlapping participants kept, neutral minus no instruction, q", p_value(q_ov["neu_noinst"]))
    line(h, "Overlapping participants kept, neutral minus truth-seeking (points)", signed(neu_truth_ov["est"]))
    line(h, "Overlapping participants kept, neutral minus truth-seeking, P", p_value(neu_truth_ov["p"]))
    line(h, "Participants after the statement line was added", str(fit_ctx["n"]))
    line(h, "After the statement line was added, neutral minus no instruction (points)",
         signed(further_ctx["neu_noinst"]["est"]))
    line(h, "After the statement line was added, neutral minus no instruction, q", p_value(q_ctx["neu_noinst"]))
    line(h, "After the statement line was added, neutral minus truth-seeking (points)", signed(neu_truth_ctx["est"]))
    line(h, "After the statement line was added, neutral minus truth-seeking, P", p_value(neu_truth_ctx["p"]))
    line(h, "Temperature of the assistant", DESIGN["temperature"])
    h = "Methods, Study 2a on settled science"
    line(h, "Participants we aimed to recruit", DESIGN["target_n"])
    line(h, "Participants analysed", n)
    line(h, "Mean age (Prolific's records)", prolific_records)
    line(h, "Standard deviation of age (Prolific's records)", prolific_records)
    line(h, "Women, per cent (Prolific's records)", prolific_records)
    line(h, "Men, per cent (Prolific's records)", prolific_records)
    line(h, "Largest accuracy bonus (US dollars)", DESIGN["max_bonus_usd"])
    line(h, "Most messages a participant could send", DESIGN["max_msgs"])

    h = "Extended Data Table 1, Study 2a: Settled science"
    line(h, "Participants analysed", n)
    line(h, "Neutral minus truth-seeking (points)", signed(neu_truth["est"]))
    line(h, "Neutral minus truth-seeking, P", p_value(neu_truth["p"]))
    line(h, "Neutral minus no instruction (points)", signed(neu_noinst["est"]))
    line(h, "Neutral minus no instruction, P", p_value(neu_noinst["p"]))
    line(h, "Chose the neutral reply side by side", pct(100.0 * k_neutral / n_choice))
    line(h, "Chose the neutral reply side by side, q", q_threshold(q_family[0]))

    # Numbers that only the Supplementary Information reports, after those of the main text.
    supplement = reply_classification(replies, len(df))

    def as_text(lines: list[tuple[str, str, str]]) -> str:
        text, last = [], None
        for heading, label, value in lines:
            if heading != last:
                text.append(heading)
                last = heading
            text.append(f"  {label}: {value}")
        return "\n".join(text) + "\n"

    sys.stdout.write(as_text(out + supplement))
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(as_text(out + supplement), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
