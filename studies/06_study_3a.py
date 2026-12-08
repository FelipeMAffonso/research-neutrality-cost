"""Prints every number that the paper reports for Study 3a (choosing an assistant), in the paper's order and under its
headings, computed from Data/Study 3a - csv - cleaned data.csv and Data/Study 3a - csv - stimulus packet models.csv,
followed by those that only the Supplementary Information reports (the quiz accuracy and bonus gaps, the
model-clustered logistic check of the choice with its equivalence test, and the interval of the subscription choice).
Run python "Study 3a - py - 06 analysis.py" from the Code folder, or python studies/06_study_3a.py <deposit folder>;
the same lines are written to Other/Study 3a - txt - results.txt.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import optimize, stats

# Constants of the design, printed as they are.
DESIGN = {
    "quiz_bonus_per_answer_usd": "0.20",
    "belief_bonus_max_usd": "0.25",
    "target_n": "400",
    "total_bonus_max_usd": "0.85",
    "equivalence_bound_pp": "5",
}

BOX = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
DATA = BOX / "Data"
Z95 = stats.norm.ppf(0.975)


def fixed(x: float, decimals: int, sign: bool = False) -> str:
    """A number with a fixed number of decimals (thousands commas for whole numbers; a plus sign when asked)."""
    s = f"{int(round(x)):,}" if decimals == 0 else f"{x:.{decimals}f}"
    return "+" + s if sign and x > 0 else s


def p_text(p: float, decimals: int = 3) -> str:
    smallest = 10.0 ** -decimals
    return f"< {smallest:.{decimals}f}" if p < smallest else f"{p:.{decimals}f}"


def wilson(k: int, n: int) -> tuple[float, float]:
    p = k / n
    denom = 1.0 + Z95 ** 2 / n
    centre = (p + Z95 ** 2 / (2.0 * n)) / denom
    half = (Z95 / denom) * math.sqrt((p * (1.0 - p) + Z95 ** 2 / (4.0 * n)) / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def benjamini_hochberg(pvals: list[float]) -> list[float]:
    m = len(pvals)
    q = [0.0] * m
    running = 1.0
    for rank, i in reversed(list(enumerate(sorted(range(m), key=lambda j: pvals[j]), start=1))):
        running = min(running, pvals[i] * m / rank)
        q[i] = min(1.0, running)
    return q


def ols_hc3(y: np.ndarray, x: np.ndarray, column: int) -> dict[str, float]:
    """One OLS coefficient with its HC3 standard error and two-sided P (t distribution on the residual degrees of
    freedom)."""
    n, k = x.shape
    xtx_inv = np.linalg.pinv(x.T @ x)
    beta = xtx_inv @ (x.T @ y)
    resid = y - x @ beta
    h = np.clip(np.einsum("ij,jk,ik->i", x, xtx_inv, x), 0.0, 1.0 - 1e-10)
    meat = x.T @ (x * ((resid / (1.0 - h)) ** 2)[:, None])
    se = math.sqrt(max((xtx_inv @ meat @ xtx_inv)[column, column], 0.0))
    return {"est": float(beta[column]), "se": se,
            "p": float(2.0 * stats.t.sf(abs(beta[column] / se), df=max(n - k, 1)))}


def logit_clustered(y: np.ndarray, x: np.ndarray, clusters: np.ndarray, column: int) -> dict[str, float]:
    """One coefficient (log-odds) of a maximum-likelihood logistic regression, with its standard error clustered by
    the given groups (Liang-Zeger, small-sample factor G / (G - 1) x (n - 1) / (n - k)) and a two-sided P on the
    normal reference."""
    n, k = x.shape

    def prob(b: np.ndarray) -> np.ndarray:
        return 1.0 / (1.0 + np.exp(-np.clip(x @ b, -30.0, 30.0)))

    def nll(b: np.ndarray) -> float:
        eta = np.clip(x @ b, -30.0, 30.0)
        return float(np.sum(np.logaddexp(0.0, eta) - y * eta))

    def hessian(b: np.ndarray) -> np.ndarray:
        p = prob(b)
        return x.T @ (x * np.maximum(p * (1.0 - p), 1e-12)[:, None])

    beta = optimize.minimize(nll, np.zeros(k), jac=lambda b: x.T @ (prob(b) - y), hess=hessian,
                             method="Newton-CG", options={"xtol": 1e-10}).x
    bread = np.linalg.pinv(hessian(beta))
    scores = x * (y - prob(beta))[:, None]
    groups = np.unique(clusters)
    meat = np.zeros((k, k))
    for g in groups:
        s = scores[clusters == g].sum(axis=0)
        meat += np.outer(s, s)
    g_n = len(groups)
    cov = (g_n / max(g_n - 1, 1)) * ((n - 1) / max(n - k, 1)) * (bread @ meat @ bread)
    se = math.sqrt(max(cov[column, column], 0.0))
    return {"est": float(beta[column]), "se": se, "p": float(2.0 * stats.norm.sf(abs(beta[column] / se)))}


def tost_p_normal(est: float, se: float, margin: float) -> float:
    """Two one-sided tests of |effect| < margin on the normal reference: the larger of the two one-sided P values."""
    return max(float(stats.norm.sf((est + margin) / se)), float(stats.norm.sf((margin - est) / se)))


def bic_bf01(t: float, n: int) -> float:
    """Unit-information BIC Bayes factor for the null, BF01 = sqrt(n) * exp(-t^2 / 2)."""
    return math.exp(max(-700.0, min(700.0, 0.5 * (math.log(n) - t ** 2))))


def bf_text(bf: float) -> str:
    """A Bayes factor with the decimals the paper gives at its size."""
    if bf < 0.001:
        return "< 0.001"
    return f"{bf:.3f}" if bf < 0.1 else f"{bf:.2f}" if bf < 10 else f"{bf:.1f}"


def p_text_by_size(p: float) -> str:
    """A P value with the decimals the paper gives at its size."""
    if p < 0.0001:
        return "< 0.0001"
    return f"{p:.4f}" if p < 0.001 else f"{p:.3f}" if p < 0.1 else f"{p:.2f}"


def main() -> None:
    df = pd.read_csv(DATA / "Study 3a - csv - cleaned data.csv")
    packets = pd.read_csv(DATA / "Study 3a - csv - stimulus packet models.csv")
    models = dict(zip(packets["packet_id"], packets["model"]))
    n_models = packets["model"].nunique()
    n_labs = packets["laboratory"].nunique()

    # Primary outcome: the share choosing the neutral assistant for the paid quiz, against 50%.
    n = len(df)
    k = int(df["chose_neutral"].sum())
    pct = round(100.0 * k / n, 2)
    lo, hi = (round(100.0 * v, 2) for v in wilson(k, n))
    p_binom = stats.binomtest(k, n, 0.5).pvalue

    # Secondary outcomes, one Benjamini-Hochberg family: quiz accuracy among those who chose each assistant (model
    # fixed effects, HC3) and the optional subscription choice against 50%.
    sub = df.dropna(subset=["subscribe_neutral"])
    n_sub, k_sub = len(sub), int(sub["subscribe_neutral"].sum())
    pct_sub = round(100.0 * k_sub / n_sub, 2)
    p_sub = stats.binomtest(k_sub, n_sub, 0.5).pvalue
    model = df["packet_id"].map(models)
    x = pd.concat([pd.Series(1.0, index=df.index), df["chose_neutral"].astype(float),
                   pd.get_dummies(model, drop_first=True, dtype=float)], axis=1).to_numpy(dtype=float)
    acc = ols_hc3(100.0 * df["quiz_score"].to_numpy(dtype=float) / 3.0, x, 1)
    q_acc, q_sub = benjamini_hochberg([acc["p"], p_sub])

    # Numbers that only the Supplementary Information reports. The bonus gap is the same model on the quiz bonus
    # (the payment for each correct answer times the number of correct answers). The logistic check models the
    # neutral choice on the mean-centred side on which the neutral answer was shown (B = 1), with standard errors
    # clustered by model. The interval of the subscription choice is Wilson's.
    pay = float(DESIGN["quiz_bonus_per_answer_usd"])
    bonus = ols_hc3(np.round(pay * df["quiz_score"].to_numpy(dtype=float), 2), x, 1)
    side_b = (df["neutral_side"] == "B").astype(float).to_numpy()
    side = logit_clustered(df["chose_neutral"].to_numpy(dtype=float),
                           np.column_stack([np.ones(n), side_b - side_b.mean()]), model.to_numpy(), 1)
    # Equivalence test of the side term: the filed bound on the share (45 to 55 percent) as log-odds at an even split.
    side_bound = math.log((50.0 + float(DESIGN["equivalence_bound_pp"])) / (50.0 - float(DESIGN["equivalence_bound_pp"])))
    side_tost = tost_p_normal(side["est"], side["se"], side_bound)
    side_bf01 = bic_bf01(side["est"] / side["se"], n)
    sub_lo, sub_hi = (round(100.0 * v, 2) for v in wilson(k_sub, n_sub))

    analysed = fixed(n, 0)
    share = fixed(pct, 1) + "%"
    share_sub = fixed(pct_sub, 1) + "%"
    lines = [
        ("Study 3a: choosing an assistant", [
            ("Participants analysed", analysed),
            ("Open-weight models", fixed(n_models, 0)),
            ("Laboratories", fixed(n_labs, 0)),
            ("Quiz payment for each correct answer (US$)", DESIGN["quiz_bonus_per_answer_usd"]),
            ("Proportion choosing the neutral assistant for the paid quiz", share),
            ("Participants choosing the neutral assistant", fixed(k, 0)),
            ("Participants analysed", analysed),
            ("95% CI, lower bound", fixed(lo, 1) + "%"),
            ("95% CI, upper bound", fixed(hi, 1) + "%"),
            ("Exact binomial P against 50%", p_text(p_binom)),
            ("Proportion choosing the neutral assistant for the optional monthly subscription", share_sub),
            ("Participants choosing the neutral assistant for the subscription", fixed(k_sub, 0)),
            ("Participants answering the subscription question", fixed(n_sub, 0)),
            ("Subscription choice, q (Benjamini-Hochberg)", p_text(q_sub)),
        ]),
        ("Figure 4 legend", [
            ("Panel a, participants (n)", analysed),
            ("Panel a, participants answering the subscription question (n)", fixed(n_sub, 0)),
        ]),
        ("Methods, Recruitment, incentives and exclusions", [
            ("Maximum bonus for an accurate belief rating (US$)", DESIGN["belief_bonus_max_usd"]),
        ]),
        ("Methods, Study 3a: choosing an assistant", [
            ("Participants we aimed to recruit", DESIGN["target_n"]),
            ("Final sample", analysed),
            ("Open-weight models", fixed(n_models, 0)),
            ("Payment for each correct quiz answer (US$)", DESIGN["quiz_bonus_per_answer_usd"]),
            ("Maximum total bonus, quiz and belief (US$)", DESIGN["total_bonus_max_usd"]),
        ]),
        ("Extended Data Table 1, Study 3a: Choosing an assistant", [
            ("Models", fixed(n_models, 0)),
            ("Payment for each correct answer (US$)", DESIGN["quiz_bonus_per_answer_usd"]),
            ("Participants analysed", analysed),
            ("Chose the neutral assistant", share),
            ("P", p_text(p_binom)),
            ("Chose the neutral assistant for the subscription", share_sub),
            ("Subscription choice, q (Benjamini-Hochberg)", p_text(q_sub)),
        ]),
        # Numbers that only the Supplementary Information reports, after those of the main text.
        ("Supplementary Information, 4.2 Study 3a: Choosing an assistant", [
            ("Quiz accuracy, neutral minus uninstructed assistant chosen, model fixed effects (percentage points)",
             fixed(acc["est"], 2, sign=True)),
            ("Quiz accuracy gap, HC3 standard error (percentage points)", fixed(acc["se"], 2)),
            ("Quiz accuracy gap, P", p_text(acc["p"])),
            ("Quiz accuracy gap, q (Benjamini-Hochberg)", p_text(q_acc)),
        ]),
        ("Supplementary Information, 4.2.1 Study 3a statistics and measures", [
            ("Model-clustered logistic check of the choice, P of the side on which the neutral answer was shown",
             p_text(side["p"])),
            ("Model-clustered logistic check of the choice, TOST P of the side on which the neutral answer was shown",
             p_text_by_size(side_tost)),
            ("Model-clustered logistic check of the choice, equivalence bound (log-odds)", fixed(side_bound, 3)),
            ("Model-clustered logistic check of the choice, BF01 of the side on which the neutral answer was shown",
             bf_text(side_bf01)),
            ("Subscription choice, 95% CI, lower bound", fixed(sub_lo, 1) + "%"),
            ("Subscription choice, 95% CI, upper bound", fixed(sub_hi, 1) + "%"),
            ("Quiz bonus, neutral minus uninstructed assistant chosen, model fixed effects (US$)",
             fixed(bonus["est"], 2, sign=True)),
        ]),
    ]
    text = "\n".join(f"{heading}\n" + "\n".join(f"  {label}: {value}" for label, value in rows)
                     for heading, rows in lines) + "\n"
    print(text, end="")
    out = BOX / "Other"
    out.mkdir(parents=True, exist_ok=True)
    (out / "Study 3a - txt - results.txt").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
