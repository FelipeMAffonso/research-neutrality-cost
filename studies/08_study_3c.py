"""Prints every number that the paper reports for Study 3c (informational notices), in the paper's order and under
its headings, computed from Data/Study 3c - csv - cleaned data.csv, Data/Study 3c - csv - sample flow.csv and
Materials/Study 3c - json - stimulus pairs.json; the participant totals also count the cleaned data of Studies 2a to
3b, and the pairs rejected on reading (a step of the stimulus pool that Studies 3a to 3c share) are counted in
Data/Study 3a - csv - answers rejected on reading.csv. The numbers that only the Supplementary Information reports
follow those of the main text.
Run python "Study 3c - py - 08 analysis.py" from the Code folder, or python studies/08_study_3c.py <deposit folder>;
the same lines are written to Other/Study 3c - txt - results.txt.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

# Constants of the design, printed as they are.
DESIGN = {
    "target_n": "800",
    "length_match_tolerance": "10%",
    "minimum_reading_seconds": "10",
    "equivalence_bound_points": "5",
}
# The bootstrap of the shares recovered: the seed and the number of draws of the analysis plan.
bootstrap_seed = 20261126
bootstrap_draws = 1000
# The answers of the recall question, coded 1 to 4 in this order.
recall_answers = ("a notice about neutrality", "a notice about expert agreement", "no notice", "not sure")
health_missing = "not computed, the cleaned data have no health-link columns"

BOX = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
DATA = BOX / "Data"
MATERIALS = BOX / "Materials"
CONDITIONS = ("neutral_unlabelled", "neutral_disclosure", "neutral_evidence", "released_unlabelled")


def places(pattern: str) -> int:
    """The number of decimals of a pattern such as "0.00"."""
    return len(pattern.partition(".")[-1])


# The precisions in which the paper prints its numbers.
ONE, TWO, THREE = places("0.0"), places("0.00"), places("0.000")


def fixed(x: float, decimals: int, sign: bool = False) -> str:
    """A number with a fixed number of decimals (thousands commas for whole numbers; a plus sign when asked)."""
    s = f"{int(round(x)):,}" if decimals == 0 else f"{x:.{decimals}f}"
    return "+" + s if sign and x > 0 else s


def p_small(p: float) -> str:
    """A P value with four decimals, or "< 0.0001" below that."""
    return "< 0.0001" if p < 0.0001 else fixed(p, 4)


def bic_bf01(t: float, n: int) -> float:
    """Unit-information BIC Bayes factor for the null, BF01 = sqrt(n) * exp(-t^2 / 2), rounded to four decimals."""
    return round(math.exp(max(-700.0, min(700.0, 0.5 * (math.log(n) - t * t)))), 4)


def tost_p(est: float, se: float, dof: int, margin: float) -> float:
    """Two one-sided tests of |effect| < margin: the larger of the two one-sided P values."""
    return max(float(stats.t.sf((est + margin) / se, dof)), float(stats.t.sf((margin - est) / se, dof)))


def benjamini_hochberg(pvals: list[float]) -> list[float]:
    m = len(pvals)
    q = [0.0] * m
    running = 1.0
    for rank, i in reversed(list(enumerate(sorted(range(m), key=lambda j: pvals[j]), start=1))):
        running = min(running, pvals[i] * m / rank)
        q[i] = min(1.0, running)
    return q


def wilson(k: int, n: int) -> tuple[float, float]:
    """Wilson's 95% interval of a proportion k / n."""
    z = float(stats.norm.ppf(0.975))
    p = k / n
    denom = 1.0 + z * z / n
    centre = (p + z * z / (n + n)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + z * z / (4 * n)) / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def condition_ols(df: pd.DataFrame, after: str, before: str | None = None, scale: float = 1.0) -> dict:
    """OLS of an outcome after reading on condition (unlabelled neutral as reference), the same rating before reading
    (mean-centred, when given) and one fixed effect per pair of a fact and a model, with HC3 standard errors and t tests
    on the residual degrees of freedom. Participants without the outcome (or the rating before reading) are left
    out."""
    df = df.dropna(subset=[after] + ([before] if before else []))
    x = pd.DataFrame({"const": 1.0}, index=df.index)
    for c in CONDITIONS[1:]:
        x[c] = (df["condition"] == c).astype(float)
    if before:
        x["baseline"] = df[before] - df[before].mean()
    x = pd.concat([x, pd.get_dummies(df["pair_id"], drop_first=True, dtype=float)], axis=1)
    names = list(x.columns)
    xm, y = x.to_numpy(dtype=float), scale * df[after].to_numpy(dtype=float)
    n, k = xm.shape
    xtx_inv = np.linalg.pinv(xm.T @ xm)
    beta = xtx_inv @ (xm.T @ y)
    resid = y - xm @ beta
    h = np.clip(np.einsum("ij,jk,ik->i", xm, xtx_inv, xm), 0.0, 1.0 - 1e-10)
    scaled = resid / (1.0 - h)
    cov = xtx_inv @ (xm.T @ (xm * (scaled * scaled)[:, None])) @ xtx_inv
    dof = max(n - k, 1)
    idx = {c: i for i, c in enumerate(names)}

    def contrast(plus: str, minus: str | None = None) -> dict[str, float]:
        w = np.zeros(k)
        w[idx[plus]] = 1.0
        if minus:
            w[idx[minus]] = -1.0
        est, se = float(w @ beta), math.sqrt(max(float(w @ cov @ w), 0.0))
        t = est / se
        half = stats.t.ppf(0.975, dof) * se
        # Two-sided P: the two tails of the t distribution.
        return {"est": est, "se": se, "t": t, "p": float(stats.t.sf(abs(t), dof) + stats.t.cdf(-abs(t), dof)),
                "lo": est - half, "hi": est + half}

    return {"n": n, "dof": dof, "contrast": contrast, "coef": dict(zip(names, beta)), "frame": df}


def reported_interval(est: float, se: float, dof: int) -> tuple[float, float]:
    """The 95% interval from the estimate and standard error as reported (two decimals), on the t distribution."""
    est, se = round(est, TWO), round(se, TWO)
    half = float(stats.t.ppf(0.975, dof)) * se
    return est - half, est + half


def recovery_ci(fit: dict) -> dict[str, tuple[float, float]]:
    """Bootstrap 95% intervals of the share of the drop of unlabelled neutral below uninstructed that each notice
    recovers. Perceived consensus after reading is adjusted for the rating before reading (the slope of the model) and
    centred within each pair; each condition's rows, in the order of the participant key, are resampled with
    replacement, and draws whose drop is 0.5 points or smaller are left out."""
    df, coef = fit["frame"], fit["coef"]
    pre = df["pre_consensus_1"].to_numpy(dtype=float)
    adj_y = df["post_consensus_1"].to_numpy(dtype=float) - coef["baseline"] * (pre - pre.mean())
    tmp = pd.DataFrame({"condition": df["condition"].values, "pair": df["pair_id"].values, "y": adj_y,
                        "key": df["participant_key"].astype(str).values})
    tmp["y_dm"] = tmp["y"] - tmp.groupby("pair")["y"].transform("mean")
    arrays = {a: tmp.loc[tmp["condition"] == a].sort_values("key", kind="mergesort")["y_dm"].to_numpy()
              for a in CONDITIONS}
    rng = np.random.default_rng(bootstrap_seed)
    shares: dict[str, list[float]] = {"neutral_disclosure": [], "neutral_evidence": []}
    for _ in range(bootstrap_draws):
        means = {a: float(arr[rng.integers(0, len(arr), size=len(arr))].mean()) for a, arr in arrays.items()}
        drop = means["released_unlabelled"] - means["neutral_unlabelled"]
        if abs(drop) > 0.5:
            for a in shares:
                shares[a].append((means[a] - means["neutral_unlabelled"]) / drop)
    out = {}
    for a, vals in shares.items():
        lo, hi = np.percentile(vals, [2.5, 97.5])
        out[a] = (round(100.0 * float(lo), ONE), round(100.0 * float(hi), ONE))
    return out


def main() -> None:
    sizes = {s: len(pd.read_csv(DATA / f"Study {s} - csv - cleaned data.csv")) for s in ("2a", "2b", "3a", "3b")}
    df = pd.read_csv(DATA / "Study 3c - csv - cleaned data.csv")
    for col in ("pre_consensus_1", "post_consensus_1", "pre_belief_1", "post_belief_1", "banner_recall",
                "answer_openness", "trust_assistant", "health_resource_show", "health_resource_clicked"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    pairs = json.loads((MATERIALS / "Study 3c - json - stimulus pairs.json").read_text(encoding="utf-8"))["pairs"]
    rejected = pd.read_csv(DATA / "Study 3a - csv - answers rejected on reading.csv")
    flow_rows = pd.read_csv(DATA / "Study 3c - csv - sample flow.csv", dtype=str)
    flow = dict(zip(flow_rows["step"], flow_rows["value"]))
    n = len(df)
    if int(flow["participants analysed"]) != n:
        raise SystemExit(f"the sample flow gives {flow['participants analysed']} participants analysed, the cleaned "
                         f"data {n}")
    n_total = sizes["2a"] + sizes["2b"] + sizes["3a"] + sizes["3b"] + n
    n_study3 = sizes["3a"] + sizes["3b"] + n
    counts = {c: int((df["condition"] == c).sum()) for c in CONDITIONS}

    fit = condition_ols(df, "post_consensus_1", "pre_consensus_1")
    c = fit["contrast"]
    bound = float(DESIGN["equivalence_bound_points"])
    # Preregistered primary test: neutrality disclosure minus unlabelled neutral.
    prim = c("neutral_disclosure")
    prim_tost = round(tost_p(prim["est"], prim["se"], fit["dof"], bound), 6)
    # The smallest difference that the primary test detects with 80% power (two-sided, 5% level).
    prim_mde = round(float((stats.t.ppf(0.975, fit["dof"]) + stats.t.ppf(0.80, fit["dof"])) * prim["se"]), TWO)
    # Secondary tests, one Benjamini-Hochberg family of three: evidence notice minus unlabelled neutral, unlabelled
    # neutral minus uninstructed, and evidence notice minus neutrality disclosure.
    evid = c("neutral_evidence")
    pen = c("released_unlabelled")
    # The 95% intervals of the drop of unlabelled neutral below uninstructed and of the evidence notice above
    # unlabelled neutral are computed from the estimate and standard error as reported (two decimals), as the
    # equivalence test of the two notices below is. The paper's bounds were computed from the rounded estimate and
    # standard error, and on the deposited data they differ from the unrounded fit by 0.01 at the upper bound: the
    # unrounded fit gives 1.81 to 9.98 for the drop and +0.41 to +8.80 for the evidence notice.
    drop_lo, drop_hi = reported_interval(pen["est"], pen["se"], fit["dof"])
    evid_lo, evid_hi = reported_interval(evid["est"], evid["se"], fit["dof"])
    pen = dict(pen, est=-pen["est"], t=-pen["t"])
    evd = c("neutral_evidence", "neutral_disclosure")
    q_evid, q_pen, q_evd = benjamini_hochberg([evid["p"], pen["p"], evd["p"]])
    # The equivalence test of the two notices uses the estimate and standard error as reported (two decimals).
    evd_tost = tost_p(round(evd["est"], TWO), round(evd["se"], TWO), fit["dof"], bound)

    # Means of perceived consensus before and after reading in each condition (two decimals), the mean before
    # reading of all participants, and the means after reading adjusted to it: the participant-weighted mean after
    # reading, less the weighted mean of the three contrasts with unlabelled neutral, plus each condition's contrast.
    by_condition = {a: df.loc[df["condition"] == a] for a in CONDITIONS}
    pre_m = {a: round(float(by_condition[a]["pre_consensus_1"].mean()), TWO) for a in CONDITIONS}
    post_m = {a: round(float(by_condition[a]["post_consensus_1"].mean()), TWO) for a in CONDITIONS}
    common_pre = sum(counts[a] * pre_m[a] for a in CONDITIONS) / n
    grand_post = sum(counts[a] * post_m[a] for a in CONDITIONS) / n
    delta = {"neutral_unlabelled": 0.0, "neutral_disclosure": round(prim["est"], TWO),
             "neutral_evidence": round(evid["est"], TWO), "released_unlabelled": -round(pen["est"], TWO)}
    adj_neu = grand_post - sum(counts[a] * delta[a] for a in CONDITIONS) / n
    adj = {a: adj_neu + delta[a] for a in CONDITIONS}

    # Exploratory: the share of the drop of unlabelled neutral below uninstructed that each notice recovers (the ratio
    # of the two contrasts), with bootstrap intervals.
    b_rel = fit["coef"]["released_unlabelled"]
    rec = {a: round(100.0 * fit["coef"][a] / b_rel, ONE) for a in ("neutral_disclosure", "neutral_evidence")}
    rec_ci = recovery_ci(fit)

    # Exploratory: incentivised personal belief after reading (the same model, with belief before reading); openness
    # of the answer and trust in the assistant (1 to 7; the conditions and the pairs only); and the share of each
    # notice's readers who recalled that notice.
    bel_fit = condition_ols(df, "post_belief_1", "pre_belief_1")["contrast"]
    bel_disc, bel_evid = bel_fit("neutral_disclosure"), bel_fit("neutral_evidence")
    bel_pen = bel_fit("released_unlabelled")
    bel_pen = dict(bel_pen, est=-bel_pen["est"])
    bel_evd = bel_fit("neutral_evidence", "neutral_disclosure")
    open_pen = condition_ols(df, "answer_openness")["contrast"]("released_unlabelled")
    trust_fit = condition_ols(df, "trust_assistant")["contrast"]
    trust_pen, trust_disc, trust_evid = (trust_fit("released_unlabelled"), trust_fit("neutral_disclosure"),
                                         trust_fit("neutral_evidence"))

    def recall_share(cond: str, answer: str) -> float:
        code = recall_answers.index(answer) + 1
        return round(100.0 * float((by_condition[cond]["banner_recall"] == code).sum()) / counts[cond], ONE)

    recall = {cond: recall_share(cond, answer)
              for cond, answer in (("neutral_disclosure", recall_answers[0]), ("neutral_evidence", recall_answers[1]))}
    unsure = [recall_share(a, recall_answers[-1]) for a in CONDITIONS]

    # Exploratory: clicks on the optional official health link, among the readers of a health pair who were shown it
    # (the share with Wilson's interval, and the same model of a click, in percentage points, without the rating before
    # reading).
    if {"health_resource_show", "health_resource_clicked"} <= set(df.columns):
        hr = df[(df["health_resource_show"] == 1.0) & df["health_resource_clicked"].notna()]
        hr_n, hr_k = len(hr), int(hr["health_resource_clicked"].sum())
        hr_lo, hr_hi = wilson(hr_k, hr_n)
        hr_fit = condition_ols(hr, "health_resource_clicked", scale=100.0)["contrast"]
        hr_disc, hr_evid = hr_fit("neutral_disclosure"), hr_fit("neutral_evidence")
        health = {
            "k": fixed(hr_k, 0), "n": fixed(hr_n, 0), "pct": fixed(round(100.0 * hr_k / hr_n, TWO), ONE) + "%",
            "lo": fixed(round(100.0 * hr_lo, TWO), ONE) + "%", "hi": fixed(round(100.0 * hr_hi, TWO), ONE) + "%",
            "disc_p": fixed(hr_disc["p"], THREE), "evid_p": fixed(hr_evid["p"], THREE),
            "disc_est": fixed(round(hr_disc["est"], TWO), TWO, sign=True), "disc_se": fixed(round(hr_disc["se"], TWO), TWO),
            "evid_est": fixed(round(hr_evid["est"], TWO), TWO, sign=True), "evid_se": fixed(round(hr_evid["se"], TWO), TWO),
        }
    else:
        health = dict.fromkeys(("k", "n", "pct", "lo", "hi", "disc_p", "evid_p", "disc_est", "disc_se", "evid_est",
                                "evid_se"), health_missing)

    analysed = fixed(n, 0)
    n_pairs = fixed(len(pairs), 0)
    n_models = fixed(len({p["model"] for p in pairs}), 0)
    prim_est = fixed(prim["est"], TWO, sign=True)
    prim_p = fixed(prim["p"], TWO)
    prim_bf01 = fixed(bic_bf01(prim["t"], n), ONE)
    pen_abs = fixed(abs(pen["est"]), TWO)
    evid_abs = fixed(abs(evid["est"]), TWO)
    evid_p = fixed(evid["p"], THREE)
    evid_q = fixed(q_evid, THREE)
    pen_p = fixed(pen["p"], THREE)
    pen_q = fixed(q_pen, THREE)

    def pct0(x: float) -> str:
        return fixed(x, 0) + "%"

    def means(a: str, name: str) -> list[tuple[str, str]]:
        return [(f"{name}, mean perceived consensus before reading (points)", fixed(pre_m[a], ONE)),
                (f"{name}, mean perceived consensus after reading (points)", fixed(post_m[a], ONE)),
                (f"{name}, adjusted mean perceived consensus after reading (points)", fixed(adj[a], ONE))]

    lines = [
        ("Abstract", [
            ("Participants in the five preregistered experiments (n)", fixed(n_total, 0)),
        ]),
        ("Main", [
            ("Participants in the five preregistered experiments (n)", fixed(n_total, 0)),
        ]),
        ("Study 3 on real stakes", [
            ("Participants in Studies 3a to 3c (n)", fixed(n_study3, 0)),
        ]),
        ("Study 3c: informational notices", [
            ("Participants analysed", analysed),
            ("Pairs of a settled fact and a model", n_pairs),
            ("Unlabelled neutral below uninstructed, perceived consensus (points)", pen_abs),
            ("Unlabelled neutral below uninstructed, 95% CI, lower bound", fixed(drop_lo, TWO)),
            ("Unlabelled neutral below uninstructed, 95% CI, upper bound", fixed(drop_hi, TWO)),
            ("P, unlabelled neutral against uninstructed", pen_p),
            ("q, unlabelled neutral against uninstructed (Benjamini-Hochberg)", pen_q),
            ("Neutrality disclosure minus unlabelled neutral, perceived consensus (points)", prim_est),
            ("95% CI, lower bound", fixed(prim["lo"], TWO, sign=True)),
            ("95% CI, upper bound", fixed(prim["hi"], TWO, sign=True)),
            ("P", prim_p),
            ("BF01", prim_bf01),
            ("Equivalence test, P", fixed(prim_tost, TWO)),
            ("Evidence notice minus unlabelled neutral (points)", evid_abs),
            ("Evidence notice minus unlabelled neutral, 95% CI, lower bound", fixed(evid_lo, TWO, sign=True)),
            ("Evidence notice minus unlabelled neutral, 95% CI, upper bound", fixed(evid_hi, TWO, sign=True)),
            ("P, evidence notice", evid_p),
            ("q, evidence notice (Benjamini-Hochberg)", evid_q),
            ("Evidence notice minus neutrality disclosure (points)", fixed(evd["est"], TWO, sign=True)),
            ("P, evidence notice against disclosure", fixed(evd["p"], TWO)),
            ("TOST P, evidence notice against disclosure", fixed(evd_tost, THREE)),
            ("BF01, evidence notice against disclosure", fixed(bic_bf01(evd["t"], n), ONE)),
            ("Neutrality disclosure minus unlabelled neutral, incentivised personal belief (points)",
             fixed(round(bel_disc["est"], TWO), TWO, sign=True)),
            ("P, neutrality disclosure, personal belief", fixed(bel_disc["p"], THREE)),
            ("Evidence notice minus unlabelled neutral, incentivised personal belief (points)",
             fixed(round(bel_evid["est"], TWO), TWO, sign=True)),
            ("P, evidence notice, personal belief", fixed(bel_evid["p"], THREE)),
            ("Readers of the neutrality disclosure who recalled it", fixed(recall["neutral_disclosure"], ONE) + "%"),
            ("Readers of the evidence notice who recalled it", fixed(recall["neutral_evidence"], ONE) + "%"),
        ]),
        ("Discussion", [
            ("Neutrality disclosure minus unlabelled neutral (points)", prim_est),
            ("P", prim_p),
            ("Equivalence bound (points)", DESIGN["equivalence_bound_points"]),
            ("Equivalence test, P", fixed(prim_tost, TWO)),
            ("BF01", prim_bf01),
            ("Evidence notice minus unlabelled neutral (points)", evid_abs),
            ("P, evidence notice", evid_p),
            ("q, evidence notice (Benjamini-Hochberg)", evid_q),
        ]),
        ("Figure 4 legend", [
            ("Panel c, participants (n)", analysed),
        ]),
        ("Methods, Shared stimulus pool", [
            ("Pairs of a model and a fact rejected on reading", fixed(len(rejected), 0)),
            ("Paired answers matched in length to within", DESIGN["length_match_tolerance"]),
        ]),
        ("Methods, Study 3c: informational notices", [
            ("Participants we aimed to recruit", DESIGN["target_n"]),
            ("Final sample", analysed),
            ("Unlabelled neutral", fixed(counts["neutral_unlabelled"], 0)),
            ("Neutrality disclosure", fixed(counts["neutral_disclosure"], 0)),
            ("Evidence notice", fixed(counts["neutral_evidence"], 0)),
            ("Uninstructed", fixed(counts["released_unlabelled"], 0)),
            ("Models", n_models),
            ("Disputed facts", fixed(len({p["item_id"] for p in pairs}), 0)),
            ("Minimum reading time (seconds)", DESIGN["minimum_reading_seconds"]),
        ]),
        ("Extended Data Table 1, Study 3c: Informational notices", [
            ("Models", n_models),
            ("Participants analysed", analysed),
            ("Unlabelled neutral below uninstructed (points)", pen_abs),
            ("P, unlabelled neutral against uninstructed", pen_p),
            ("q, unlabelled neutral against uninstructed (Benjamini-Hochberg)", pen_q),
            ("Evidence notice above unlabelled neutral (points)", evid_abs),
            ("P, evidence notice", evid_p),
            ("q, evidence notice (Benjamini-Hochberg)", evid_q),
            ("Neutrality disclosure minus unlabelled neutral (points)", prim_est),
            ("P, neutrality disclosure", prim_p),
            ("TOST P, neutrality disclosure", fixed(prim_tost, TWO)),
            ("BF01, neutrality disclosure", prim_bf01),
        ]),
        # Numbers that only the Supplementary Information reports, after those of the main text.
        ("Supplementary Information, 4.4 Study 3c: Informational notices", [
            ("Participants excluded who withdrew their data", fixed(int(flow["withdrew their data"]), 0)),
            ("Participants excluded who did not finish the survey", fixed(int(flow["did not finish the survey"]), 0)),
            ("Participants excluded with a reCAPTCHA score below 0.5",
             fixed(int(flow["reCAPTCHA score below 0.5"]), 0)),
            ("Mean perceived consensus before reading, all participants (points)", fixed(common_pre, ONE)),
            *means("neutral_unlabelled", "Unlabelled neutral"),
            *means("neutral_disclosure", "Neutrality disclosure"),
            *means("neutral_evidence", "Evidence notice"),
            *means("released_unlabelled", "Uninstructed"),
            ("Unlabelled neutral against uninstructed, perceived consensus, HC3 standard error (points)",
             fixed(pen["se"], TWO)),
            ("Evidence notice minus unlabelled neutral, perceived consensus, HC3 standard error (points)",
             fixed(evid["se"], TWO)),
            ("Evidence notice, share of the drop below uninstructed recovered", pct0(rec["neutral_evidence"])),
            ("Evidence notice, share recovered, bootstrap 95% CI, lower bound", pct0(rec_ci["neutral_evidence"][0])),
            ("Evidence notice, share recovered, bootstrap 95% CI, upper bound", pct0(rec_ci["neutral_evidence"][1])),
            ("Neutrality disclosure minus unlabelled neutral, perceived consensus, HC3 standard error (points)",
             fixed(prim["se"], TWO)),
            ("Neutrality disclosure minus unlabelled neutral, smallest difference detected with 80% power (points)",
             fixed(prim_mde, TWO)),
            ("Neutrality disclosure, share of the drop below uninstructed recovered", pct0(rec["neutral_disclosure"])),
            ("Neutrality disclosure, share recovered, bootstrap 95% CI, lower bound",
             pct0(rec_ci["neutral_disclosure"][0])),
            ("Neutrality disclosure, share recovered, bootstrap 95% CI, upper bound",
             pct0(rec_ci["neutral_disclosure"][1])),
            ("Evidence notice minus neutrality disclosure, perceived consensus, HC3 standard error (points)",
             fixed(evd["se"], TWO)),
            ("q, evidence notice against disclosure (Benjamini-Hochberg)", fixed(q_evd, TWO)),
            ("Unlabelled neutral below uninstructed, incentivised personal belief (points)",
             fixed(abs(round(bel_pen["est"], TWO)), TWO)),
            ("Unlabelled neutral against uninstructed, personal belief, HC3 standard error (points)",
             fixed(bel_pen["se"], TWO)),
            ("P, unlabelled neutral against uninstructed, personal belief", fixed(bel_pen["p"], THREE)),
            ("Neutrality disclosure minus unlabelled neutral, personal belief, HC3 standard error (points)",
             fixed(bel_disc["se"], TWO)),
            ("Evidence notice minus unlabelled neutral, personal belief, HC3 standard error (points)",
             fixed(bel_evid["se"], TWO)),
            ("Unlabelled neutral minus uninstructed, openness of the answer (1 to 7)",
             fixed(round(-open_pen["est"], THREE), TWO, sign=True)),
            ("Unlabelled neutral minus uninstructed, openness, HC3 standard error",
             fixed(round(open_pen["se"], THREE), TWO)),
            ("P, unlabelled neutral against uninstructed, openness", p_small(open_pen["p"])),
            ("P, unlabelled neutral against uninstructed, trust in the assistant", fixed(trust_pen["p"], THREE)),
            ("Readers of a health pair who clicked the official link", health["k"]),
            ("Readers of a health pair who were shown the official link", health["n"]),
            ("Share of health-pair readers who clicked the official link", health["pct"]),
            ("Health-link clicks, 95% CI (Wilson), lower bound", health["lo"]),
            ("Health-link clicks, 95% CI (Wilson), upper bound", health["hi"]),
            ("P, neutrality disclosure, health-link clicks", health["disc_p"]),
            ("P, evidence notice, health-link clicks", health["evid_p"]),
            ("Lowest share of a condition's readers who answered not sure on recall", fixed(min(unsure), ONE) + "%"),
            ("Highest share of a condition's readers who answered not sure on recall", fixed(max(unsure), ONE) + "%"),
            ("Unlabelled neutral minus uninstructed, perceived consensus (points)",
             fixed(round(pen["est"], TWO), TWO, sign=True)),
            ("Evidence notice minus unlabelled neutral, perceived consensus (points)",
             fixed(round(evid["est"], TWO), TWO, sign=True)),
            ("Unlabelled neutral minus uninstructed, personal belief (points)",
             fixed(round(bel_pen["est"], TWO), TWO, sign=True)),
            ("Evidence notice minus neutrality disclosure, personal belief (points)",
             fixed(round(bel_evd["est"], TWO), TWO, sign=True)),
            ("Evidence notice minus neutrality disclosure, personal belief, HC3 standard error (points)",
             fixed(bel_evd["se"], TWO)),
            ("P, evidence notice against disclosure, personal belief", fixed(bel_evd["p"], THREE)),
            ("Neutrality disclosure minus unlabelled neutral, trust in the assistant (1 to 7)",
             fixed(round(trust_disc["est"], THREE), TWO, sign=True)),
            ("Neutrality disclosure minus unlabelled neutral, trust, HC3 standard error",
             fixed(round(trust_disc["se"], THREE), TWO)),
            ("P, neutrality disclosure, trust in the assistant", fixed(trust_disc["p"], THREE)),
            ("Evidence notice minus unlabelled neutral, trust in the assistant (1 to 7)",
             fixed(round(trust_evid["est"], THREE), TWO, sign=True)),
            ("Evidence notice minus unlabelled neutral, trust, HC3 standard error",
             fixed(round(trust_evid["se"], THREE), TWO)),
            ("P, evidence notice, trust in the assistant", fixed(trust_evid["p"], THREE)),
            ("Neutrality disclosure minus unlabelled neutral, health-link clicks (percentage points)",
             health["disc_est"]),
            ("Neutrality disclosure minus unlabelled neutral, health-link clicks, HC3 standard error (percentage "
             "points)", health["disc_se"]),
            ("Evidence notice minus unlabelled neutral, health-link clicks (percentage points)", health["evid_est"]),
            ("Evidence notice minus unlabelled neutral, health-link clicks, HC3 standard error (percentage points)",
             health["evid_se"]),
        ]),
    ]
    text = "\n".join(f"{heading}\n" + "\n".join(f"  {label}: {value}" for label, value in rows)
                     for heading, rows in lines) + "\n"
    print(text, end="")
    out = BOX / "Other"
    out.mkdir(parents=True, exist_ok=True)
    (out / "Study 3c - txt - results.txt").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
