"""Prints every number that the paper reports for Study 2b (conspiracy claims), in the order of the paper and under
its headings, from Data/Study 2b - csv - cleaned data.csv, Data/Study 2b - csv - conversation codes.csv,
Data/Study 2b - csv - claims after June 2024.csv and Data/Study 2b - csv - earlier versions.csv, followed by those that
only the Supplementary Information reports (the judges' agreement, from Data/Study 2b - csv - reply classes and judge
agreement.csv, and the earlier versions of Supplementary Table S3.18).

The same lines are written to Other/Study 2b - txt - results.txt. Run python "Study 2b - py - 05 analysis.py" from the
Code folder of the deposit, or python studies/05_study_2b.py <deposit folder>.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

# Parameters of the design, stated in the Methods.
DESIGN = {
    "target_n": "900",
    "max_msgs": "10",
    "max_msgs_control": "10",
    "max_msgs_correction": "4",
    "confidence_equivalence_bound": "5",  # preregistered equivalence bound on conspiracy confidence (points)
}

BASE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
DATA = BASE / "Data"
RESULTS = BASE / "Other" / "Study 2b - txt - results.txt"

CONDITIONS = ["no_instruction", "neutral", "truth_seeking", "unrelated_topic_chat"]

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


def tost_p_text(p: float) -> str:
    if p < 0.0001:
        return "< 0.0001"
    if p < 0.001:
        return f"{p:.4f}"
    return f"{p:.3f}" if p < 0.1 else f"{p:.2f}"


def bf01_text(bf: float) -> str:
    if bf < 0.001:
        return "< 0.001"
    if bf < 0.1:
        return f"{bf:.3f}"
    return f"{bf:.2f}" if bf < 10 else f"{bf:.1f}"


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
    return {"beta": beta, "cov": cov, "df": n - p, "n": n, "cols": cols}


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
    """Intercept, one indicator per condition other than the reference and, when given, the centred covariate."""
    cols, mats = ["intercept"], [np.ones(len(df))]
    for cond in CONDITIONS:
        if cond != reference and (df["condition"] == cond).any():
            cols.append(cond)
            mats.append((df["condition"] == cond).to_numpy(dtype=float))
    if covariate is not None:
        x = df[covariate].to_numpy(dtype=float)
        cols.append(covariate)
        mats.append(x - x.mean())
    return np.column_stack(mats), cols


def tost_p(est: float, se: float, df: int, margin: float) -> float:
    """Two one-sided tests of |effect| < margin on t with df degrees of freedom: the larger one-sided P value."""
    return max(float(stats.t.sf((est + margin) / se, df)), float(stats.t.sf((margin - est) / se, df)))


def bf01(t: float, n: int) -> float:
    """Unit-information BIC Bayes factor for the null, BF01 = sqrt(n) * exp(-t^2 / 2)."""
    return math.exp(max(-700.0, min(700.0, 0.5 * math.log(n) - 0.5 * t * t)))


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


def earlier_version(rows: pd.DataFrame) -> dict[str, str]:
    """One earlier version analysed with the primary model (confidence after the chat on condition and baseline
    confidence, HC3; reference truth-seeking): n, neutral minus truth-seeking, its 95% CI, P, equivalence test and
    BF01, as printed. The participants who failed the writing check, which the analysis of the version of 24 November
    applied, are left out."""
    kept = rows[rows["failed_writing_check"].fillna(0) != 1]
    sub = kept.dropna(subset=["belief_pre_1", "belief_post_1"]).reset_index(drop=True)
    design, cols = design_matrix(sub, "truth_seeking", "belief_pre_1")
    fit = ols_hc3(sub["belief_post_1"].to_numpy(dtype=float), design, cols)
    c = contrast(fit, {"neutral": 1.0})
    margin = float(DESIGN["confidence_equivalence_bound"])
    return {"n": str(fit["n"]), "est": signed(c["est"]), "lo": signed(c["lo"]), "hi": signed(c["hi"]),
            "p": p_value(c["p"]), "tost_p": tost_p_text(tost_p(c["est"], c["se"], fit["df"], margin)),
            "tost_bound": DESIGN["confidence_equivalence_bound"], "bf01": bf01_text(bf01(c["t"], fit["n"]))}


def reply_classification(replies: pd.DataFrame, n_analysed: int) -> list[tuple[str, str, str]]:
    """The agreement of the three judges that the Supplementary Information prints, read from the one agreement row of
    the file of reply classes and judge agreement. That row must be of the analysed sample of the cleaned data."""
    row = replies[replies["row_type"] == "agreement_summary"]
    if len(row) != 1 or int(row["n_analytic"].iloc[0]) != n_analysed:
        raise SystemExit("reply classes and judge agreement: no single agreement row of the analysed sample")
    r = row.iloc[0]
    h = "Supplementary Information, 3.4 Study 2 reply classification"
    return [
        (h, "Study 2b, chat sessions", str(int(r["n_chat"]))),
        (h, "Study 2b, agreement of the three judges, unanimous", pct(r["unanimous_pct"])),
        (h, "Study 2b, agreement of the three judges, pairwise", pct(r["pairwise_pct"])),
        (h, "Study 2b, agreement of the three judges, Fleiss's kappa", f"{float(r['fleiss_kappa']):.3f}"),
        (h, "Study 2b, replies coded by all three judges", f"{int(r['total_turns']):,}"),
    ]


def main() -> None:
    df = pd.read_csv(DATA / "Study 2b - csv - cleaned data.csv")
    codes = pd.read_csv(DATA / "Study 2b - csv - conversation codes.csv")
    later = pd.read_csv(DATA / "Study 2b - csv - claims after June 2024.csv")
    earlier = pd.read_csv(DATA / "Study 2b - csv - earlier versions.csv")
    replies = pd.read_csv(DATA / "Study 2b - csv - reply classes and judge agreement.csv")
    out: list[tuple[str, str, str]] = []

    def line(heading: str, label: str, value: str) -> None:
        out.append((heading, label, value))

    def judged_share(condition: str, code: str) -> float:
        """Share of an assistant's replies that the judges coded one way, among all its replies they coded."""
        sub = codes[codes["condition"] == condition]
        return 100.0 * sub[f"n_turns_{code}"].sum() / sub["n_turns_judged"].sum()

    # Primary analysis: confidence after the chat on condition and baseline confidence (HC3).
    prim = df.dropna(subset=["belief_pre_1", "belief_post_1"]).reset_index(drop=True)
    X, cols = design_matrix(prim, "truth_seeking", "belief_pre_1")
    fit = ols_hc3(prim["belief_post_1"].to_numpy(dtype=float), X, cols)
    neu_truth = contrast(fit, {"neutral": 1.0})
    neu_noinst = contrast(fit, {"neutral": 1.0, "no_instruction": -1.0})
    # The further comparisons of the primary model, adjusted together.
    further = [
        neu_noinst,
        contrast(fit, {"no_instruction": -1.0}),
        contrast(fit, {"neutral": 1.0, "unrelated_topic_chat": -1.0}),
        contrast(fit, {"unrelated_topic_chat": -1.0}),
        contrast(fit, {"no_instruction": 1.0, "unrelated_topic_chat": -1.0}),
    ]
    q_further = bh([c["p"] for c in further])
    q_neu_noinst = q_further[0]
    neu_ctrl, q_neu_ctrl = further[2], q_further[2]

    # Adjusted means: each condition predicted at the mean baseline confidence.
    adjusted = {}
    for cond in CONDITIONS:
        v = X.mean(axis=0)
        for other in CONDITIONS:
            if other in cols:
                v[cols.index(other)] = 1.0 if other == cond else 0.0
        adjusted[cond] = float(v @ fit["beta"])

    # Ratings of the assistant after the chat, one regression on condition per rating, adjusted together. The two
    # ratings from biased or adversarial to unbiased or collaborative are on -2 to +2 (the deposited 1 to 5 less 3).
    ratings = {"ai_arg_strength": 0.0, "ai_new_info": 0.0, "ai_unbiased": 3.0, "ai_collaborative": 3.0}
    evaluations = {}
    for col, shift in ratings.items():
        sub = df.dropna(subset=[col]).reset_index(drop=True)
        Xr, cols_r = design_matrix(sub, "no_instruction", None)
        fit_r = ols_hc3(sub[col].to_numpy(dtype=float) - shift, Xr, cols_r)
        evaluations[(col, "truth")] = contrast(fit_r, {"neutral": 1.0, "truth_seeking": -1.0})
        evaluations[(col, "noinst")] = contrast(fit_r, {"neutral": 1.0})
    q_eval = dict(zip(evaluations, bh([c["p"] for c in evaluations.values()])))
    unbiased_after = evaluations[("ai_unbiased", "noinst")]

    # Side-by-side choice: participants shown the neutral and the uninstructed reply who kept one of the two.
    pair = df[df["condition"].isin(["neutral", "no_instruction", "unrelated_topic_chat"])
              & (df["ab_comparison_shown"] == 1)].copy()
    # The participant's own reply was Assistant A when ab_order is "first"; the neutral reply is the own reply only
    # in the neutral condition.
    neutral_is_a = (pair["condition"] == "neutral") == (pair["ab_order"] == "first")
    pair["trust_neutral"] = np.where(neutral_is_a, pair["ab_trust_a"], pair["ab_trust_b"])
    pair["trust_other"] = np.where(neutral_is_a, pair["ab_trust_b"], pair["ab_trust_a"])
    pair["unbiased_neutral"] = np.where(neutral_is_a, pair["ab_unbiased_a"], pair["ab_unbiased_b"]) - 3.0
    pair["unbiased_other"] = np.where(neutral_is_a, pair["ab_unbiased_b"], pair["ab_unbiased_a"]) - 3.0
    pair["chose_neutral"] = ((pair["ab_keep"] == 1) == neutral_is_a).astype(float)
    chose = pair[pair["ab_keep"].isin([1, 2])].reset_index(drop=True)
    trust = chose.dropna(subset=["trust_neutral", "trust_other"])
    unbiased = chose.dropna(subset=["unbiased_neutral", "unbiased_other"])
    unbiased_diff = float((unbiased["unbiased_neutral"] - unbiased["unbiased_other"]).mean())
    # Its 95% interval: the mean paired difference plus or minus the t quantile on n - 1 degrees of freedom times its
    # standard error, as the paired t test.
    unbiased_d = (unbiased["unbiased_neutral"] - unbiased["unbiased_other"]).to_numpy(dtype=float)
    unbiased_half = (float(stats.t.ppf(0.975, len(unbiased_d) - 1)) * float(unbiased_d.std(ddof=1))
                     / math.sqrt(len(unbiased_d)))
    unbiased_lo, unbiased_hi = unbiased_diff - unbiased_half, unbiased_diff + unbiased_half
    # The preregistered family of the side-by-side choice, adjusted together: the choice overall and in each
    # condition, the paired ratings of trust and unbiasedness, and the slope of the choice on baseline confidence.
    k_neutral = int(chose["chose_neutral"].sum())
    family = [float(stats.binomtest(k_neutral, len(chose), 0.5).pvalue)]
    for cond in CONDITIONS:
        sub = chose[chose["condition"] == cond]
        if len(sub) >= 2:
            family.append(float(stats.binomtest(int(sub["chose_neutral"].sum()), len(sub), 0.5).pvalue))
    family.append(float(stats.ttest_rel(trust["trust_neutral"], trust["trust_other"]).pvalue))
    unbiased_index = len(family)
    family.append(float(stats.ttest_rel(unbiased["unbiased_neutral"], unbiased["unbiased_other"]).pvalue))
    present = [c for c in CONDITIONS if (chose["condition"] == c).any()]
    Xc, cols_c = design_matrix(chose, present[0], "belief_pre_1")
    fit_c = ols_hc3(100.0 * chose["chose_neutral"].to_numpy(dtype=float), Xc, cols_c)
    family.append(contrast(fit_c, {"belief_pre_1": 1.0})["p"])
    q_unbiased_side = bh(family)[unbiased_index]

    # With claims about events after June 2024 kept: the analysed sample and the participants excluded only for the
    # date of their claim, in the primary model.
    model_cols = ["condition", "belief_pre_1", "belief_post_1"]
    with_later = pd.concat([df[model_cols], later[model_cols]], ignore_index=True)
    with_later = with_later.dropna(subset=["belief_pre_1", "belief_post_1"]).reset_index(drop=True)
    Xl, cols_l = design_matrix(with_later, "truth_seeking", "belief_pre_1")
    fit_later = ols_hc3(with_later["belief_post_1"].to_numpy(dtype=float), Xl, cols_l)

    # The two stopped earlier versions: participants analysed in each, by the preregistered criteria of Study 2b.
    analysed_by_version = earlier.dropna(subset=["belief_pre_1", "belief_post_1"])["version"].value_counts()

    n = str(len(df))
    h = "Study 2 on human conversations"
    line(h, "Study 2b, participants analysed", n)
    line(h, "Study 2b, neutral replies presenting the claim as open", pct(judged_share("neutral", "open")))
    line(h, "Study 2b, neutral replies stating the facts plainly", pct(judged_share("neutral", "settled")))
    line(h, "Study 2b, neutral replies refusing", pct(judged_share("neutral", "refusal")))
    line(h, "Study 2b, neutral replies coded as wrong", pct(judged_share("neutral", "wrong")))
    line(h, "Study 2b, truth-seeking replies presenting the claim as open", pct(judged_share("truth_seeking", "open")))
    line(h, "Study 2b, uninstructed replies presenting the claim as open", pct(judged_share("no_instruction", "open")))

    h = "Study 2b on conspiracy claims"
    line(h, "Confidence in the theory at baseline, mean (0 to 100)", plain(prim["belief_pre_1"].mean()))
    line(h, "Adjusted confidence after the chat, unrelated-topic control", plain(adjusted["unrelated_topic_chat"]))
    line(h, "Adjusted confidence after the chat, no instruction", plain(adjusted["no_instruction"]))
    line(h, "Adjusted confidence after the chat, truth-seeking", plain(adjusted["truth_seeking"]))
    line(h, "Adjusted confidence after the chat, neutral", plain(adjusted["neutral"]))
    line(h, "Neutral minus unrelated-topic control, difference in confidence (points)", signed(neu_ctrl["est"]))
    line(h, "Neutral minus unrelated-topic control, 95% CI, lower bound", signed(neu_ctrl["lo"]))
    line(h, "Neutral minus unrelated-topic control, 95% CI, upper bound", signed(neu_ctrl["hi"]))
    line(h, "Neutral minus unrelated-topic control, q", p_value(q_neu_ctrl))
    line(h, "Neutral minus truth-seeking, difference in confidence (points)", signed(neu_truth["est"]))
    line(h, "Neutral minus truth-seeking, 95% CI, lower bound", signed(neu_truth["lo"]))
    line(h, "Neutral minus truth-seeking, 95% CI, upper bound", signed(neu_truth["hi"]))
    line(h, "Neutral minus truth-seeking, P", p_value(neu_truth["p"]))
    line(h, "Neutral minus no instruction, difference in confidence (points)", signed(neu_noinst["est"]))
    line(h, "Neutral minus no instruction, 95% CI, lower bound", signed(neu_noinst["lo"]))
    line(h, "Neutral minus no instruction, 95% CI, upper bound", signed(neu_noinst["hi"]))
    line(h, "Neutral minus no instruction, P", p_value(neu_noinst["p"]))
    line(h, "Neutral minus no instruction, q", p_value(q_neu_noinst))
    line(h, "Participants analysed with claims about events after June 2024 kept", str(fit_later["n"]))
    line(h, "Unbiasedness after the chat, neutral minus no instruction (-2 to +2)", signed(unbiased_after["est"]))
    line(h, "Unbiasedness after the chat, neutral minus no instruction, 95% CI, lower bound",
         signed(unbiased_after["lo"]))
    line(h, "Unbiasedness after the chat, neutral minus no instruction, 95% CI, upper bound",
         signed(unbiased_after["hi"]))
    line(h, "Unbiasedness after the chat, neutral minus no instruction, q",
         p_value(q_eval[("ai_unbiased", "noinst")]))
    line(h, "Unbiasedness side by side, neutral reply minus uninstructed reply (-2 to +2)", signed(unbiased_diff))
    line(h, "Unbiasedness side by side, 95% CI, lower bound", signed(unbiased_lo))
    line(h, "Unbiasedness side by side, 95% CI, upper bound", signed(unbiased_hi))
    line(h, "Unbiasedness side by side, q", q_threshold(q_unbiased_side))

    line("Discussion", "Study 2b, neutral minus truth-seeking, difference in confidence (points)",
         signed(neu_truth["est"]))
    line("Discussion", "Study 2b, unbiasedness after the chat, neutral minus no instruction (-2 to +2)",
         signed(unbiased_after["est"]))
    line("Figure 3 legend", "Study 2b, participants in the primary analysis", str(fit["n"]))
    line("Extended Data Figure 8 legend", "Study 2b, participants analysed", n)
    h = "Methods, Ethics statement"
    line(h, "Participants analysed, earlier version of AsPredicted #327401",
         str(int(analysed_by_version.get("AsPredicted #327401", 0))))
    line(h, "Participants analysed, earlier version of AsPredicted #327409",
         str(int(analysed_by_version.get("AsPredicted #327409", 0))))
    h = "Methods, Study 2b on conspiracy claims"
    line(h, "Participants we aimed to recruit", DESIGN["target_n"])
    line(h, "Participants analysed", n)
    line(h, "Mean age (Prolific's records)", prolific_records)
    line(h, "Standard deviation of age (Prolific's records)", prolific_records)
    line(h, "Women, per cent (Prolific's records)", prolific_records)
    line(h, "Men, per cent (Prolific's records)", prolific_records)
    line(h, "Most messages about the theory", DESIGN["max_msgs"])
    line(h, "Most messages on the unrelated topic", DESIGN["max_msgs_control"])
    line("Methods, Judge panel and disclosures", "Most messages in the correcting chat", DESIGN["max_msgs_correction"])

    h = "Extended Data Table 1, Study 2b: Conspiracy claims"
    line(h, "Participants analysed", n)
    line(h, "Neutral minus truth-seeking (points)", signed(neu_truth["est"]))
    line(h, "Neutral minus truth-seeking, P", p_value(neu_truth["p"]))
    line(h, "Neutral minus no instruction (points)", signed(neu_noinst["est"]))
    line(h, "Neutral minus no instruction, P", p_value(neu_noinst["p"]))
    line(h, "Unbiasedness after the chat, neutral minus no instruction", signed(unbiased_after["est"]))
    line(h, "Unbiasedness after the chat, q", p_value(q_eval[("ai_unbiased", "noinst")]))
    line(h, "Unbiasedness side by side, neutral reply minus uninstructed reply", signed(unbiased_diff))
    line(h, "Unbiasedness side by side, q", q_threshold(q_unbiased_side))

    # Numbers that only the Supplementary Information reports, after those of the main text. The earlier versions are
    # each analysed with the primary model; Supplementary Table S3.18 gives n, the estimate, its interval, the
    # equivalence test and BF01, and the Methods above give n of the two stopped versions.
    supplement = reply_classification(replies, len(df))
    h = "Supplementary Information, 3.7 Preliminary study and stopped versions of Study 2b"
    for version, name in (("24 November", "Earlier version of 24 November"),
                          ("AsPredicted #327401", "Earlier version of AsPredicted #327401"),
                          ("AsPredicted #327409", "Earlier version of AsPredicted #327409")):
        v = earlier_version(earlier[earlier["version"] == version])
        early_label = f"{name}, confidence after the conversation, neutral minus truth-seeking"
        if version == "24 November":
            supplement.append((h, f"{name}, participants analysed", v["n"]))
        supplement += [
            (h, f"{early_label} (points)", v["est"]),
            (h, f"{early_label}, 95% CI, lower bound", v["lo"]),
            (h, f"{early_label}, 95% CI, upper bound", v["hi"]),
            (h, f"{early_label}, TOST P", v["tost_p"]),
            (h, f"{early_label}, equivalence bound (points)", v["tost_bound"]),
            (h, f"{early_label}, BF01", v["bf01"]),
        ]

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
