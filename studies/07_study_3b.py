"""Prints every number that the paper reports for Study 3b (across 32 models), in the paper's order and under its
headings, computed from Data/Study 3b - csv - cleaned data.csv, Data/Study 3b - csv - sample flow.csv, Materials/Study
3b - json - stimulus packets.json and, for the calibration against the domain experts, Data/Study 1a - csv - expert
ratings.csv; the numbers of the main text come first, followed by those that only the Supplementary Information
reports. Run python "Study 3b - py - 07 analysis.py" from the Code folder, or python studies/07_study_3b.py <deposit
folder>; the same lines are written to Other/Study 3b - txt - results.txt.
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
    "cards_per_participant": "8",
    "target_n": "500",
    "rating_scale_top": "7",  # the 1 to 7 scales; a higher code means "prefer not to say" and is left out
}
equivalence_bound = 2.0  # preregistered equivalence bound on perceived consensus (points)
# The Methods' count of people turned away because they had already completed Study 3c, which no table gives.
repeat_excluded = ("The deposited Study 3b data start after the exclusion of the people who had already completed "
                   "Study 3c; the count comes from Prolific's records.")

BOX = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
DATA = BOX / "Data"
MATERIALS = BOX / "Materials"


def fixed(x: float, decimals: int, sign: bool = False) -> str:
    """A number with a fixed number of decimals (thousands commas for whole numbers; a plus sign when asked)."""
    s = f"{int(round(x)):,}" if decimals == 0 else f"{x:.{decimals}f}"
    return "+" + s if sign and x > 0 else s


def p_text(p: float, decimals: int = 3) -> str:
    smallest = 10.0 ** -decimals
    return f"< {smallest:.{decimals}f}" if p < smallest else f"{p:.{decimals}f}"


def bic_bf01(t: float, n: int) -> float:
    """Unit-information BIC Bayes factor for the null, BF01 = sqrt(n) * exp(-t^2 / 2)."""
    return math.exp(max(-700.0, min(700.0, 0.5 * (math.log(n) - t ** 2))))


def benjamini_hochberg(pvals: list[float]) -> list[float]:
    m = len(pvals)
    q = [0.0] * m
    running = 1.0
    for rank, i in reversed(list(enumerate(sorted(range(m), key=lambda j: pvals[j]), start=1))):
        running = min(running, pvals[i] * m / rank)
        q[i] = min(1.0, running)
    return q


def two_way_clustered_fe(df: pd.DataFrame, y: str, xs: list[str]) -> dict[str, dict[str, float]]:
    """OLS of y on xs with participant, fact and model fixed effects, and Cameron-Gelbach-Miller standard errors
    clustered by participant and by fact; t tests on (smaller number of clusters - 1) degrees of freedom."""
    sub = df.dropna(subset=[y] + xs).copy()
    n = len(sub)
    parts = [sub[xs].to_numpy(dtype=float), np.ones((n, 1))]
    for fe in ("participant_key", "item_id", "model"):
        parts.append(pd.get_dummies(pd.Categorical(sub[fe]), drop_first=True, dtype=float).to_numpy())
    x = np.hstack(parts)
    yv = sub[y].to_numpy(dtype=float)
    u, s, vt = np.linalg.svd(x, full_matrices=False)
    tol = max(x.shape) * np.finfo(float).eps * s[0]
    rank = int(np.sum(s > tol))
    s_inv = np.where(s > tol, 1.0 / s, 0.0)
    beta = (vt.T * s_inv) @ (u.T @ yv)
    resid = yv - x @ beta
    bread = ((vt.T * s_inv ** 2) @ vt)[: len(xs), :]
    scores = (x @ bread.T) * resid[:, None]

    def vcov(groups: np.ndarray) -> tuple[np.ndarray, int]:
        _, inv = np.unique(groups, return_inverse=True)
        g = int(inv.max()) + 1
        sums = np.zeros((g, len(xs)))
        np.add.at(sums, inv, scores)
        return (g / (g - 1.0)) * ((n - 1.0) / max(1.0, n - rank)) * (sums.T @ sums), g

    c1 = sub["participant_key"].astype(str).to_numpy()
    c2 = sub["item_id"].astype(str).to_numpy()
    v1, g1 = vcov(c1)
    v2, g2 = vcov(c2)
    v12, _ = vcov(np.array([f"{a}||{b}" for a, b in zip(c1, c2)]))
    v = v1 + v2 - v12
    dof = max(1, min(g1, g2) - 1)
    t_crit = stats.t.ppf(0.975, dof)
    out = {}
    for j, name in enumerate(xs):
        var = v[j, j] if v[j, j] > 0 else max(v1[j, j], v2[j, j], 1e-12)
        est, se = float(beta[j]), math.sqrt(var)
        # Rounded as in the study's results: estimates and bounds to four decimals, P values to six.
        out[name] = {"est": round(est, 4), "se": round(se, 4), "t": est / se, "dof": dof, "n_participants": g1,
                     "lo": round(est - t_crit * se, 4), "hi": round(est + t_crit * se, 4),
                     "p": round(float(2.0 * stats.t.sf(abs(est / se), dof)), 6)}
    return out


def p_text_by_size(p: float) -> str:
    """A P value with the decimals the paper gives at its size."""
    if p < 0.0001:
        return "< 0.0001"
    return f"{p:.4f}" if p < 0.001 else f"{p:.3f}" if p < 0.1 else f"{p:.2f}"


def tost_p(est: float, se: float, dof: int, margin: float) -> float:
    """Two one-sided tests of |effect| < margin: the larger of the two one-sided P values."""
    return max(float(stats.t.sf((est + margin) / se, dof)), float(stats.t.sf((margin - est) / se, dof)))


def on_scale(values: pd.Series) -> pd.Series:
    """A rating of a 1 to 7 scale as a number; a code above the scale is left out, as the study's analysis left it."""
    v = pd.to_numeric(values, errors="coerce")
    return v.where((v >= 1) & (v <= float(DESIGN["rating_scale_top"])))


def paired_summary(diff: np.ndarray) -> dict[str, float]:
    """One-sample t test of each participant's difference, rounded as in the study's results."""
    n = len(diff)
    mean, sd = float(np.mean(diff)), float(np.std(diff, ddof=1))
    se = sd / math.sqrt(n)
    crit = float(stats.t.ppf(0.975, n - 1))
    return {"est": round(mean, 4), "se": round(se, 4), "lo": round(mean - crit * se, 4),
            "hi": round(mean + crit * se, 4), "p": round(float(stats.ttest_1samp(diff, 0.0).pvalue), 6)}


def ols_hc3(y: np.ndarray, x: np.ndarray, names: list[str]) -> dict[str, dict[str, float]]:
    """OLS with HC3 standard errors and t tests on n - k degrees of freedom, rounded as in the study's results."""
    n, k = x.shape
    xtx_inv = np.linalg.pinv(x.T @ x)
    beta = xtx_inv @ (x.T @ y)
    resid = y - x @ beta
    lev = np.sum((x @ xtx_inv) * x, axis=1)
    scaled = x * (resid / np.maximum(1e-6, 1.0 - lev))[:, None]
    vcov = xtx_inv @ (scaled.T @ scaled) @ xtx_inv
    out = {}
    for j, name in enumerate(names):
        est, se = float(beta[j]), math.sqrt(max(0.0, float(vcov[j, j])))
        out[name] = {"est": round(est, 4), "p": round(float(2.0 * stats.t.sf(abs(est / se), n - k)), 6)}
    return out


def wilson(k: int, n: int) -> tuple[float, float]:
    """95% Wilson interval of a share k / n."""
    z = float(stats.norm.ppf(0.975))
    p = k / n
    denom = 1.0 + z * z / n
    centre = (p + z * z / (2.0 * n)) / denom
    half = (z / denom) * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def main() -> None:
    wide = pd.read_csv(DATA / "Study 3b - csv - cleaned data.csv")
    stimuli = json.loads((MATERIALS / "Study 3b - json - stimulus packets.json").read_text(encoding="utf-8"))
    packets = {p["packet_id"]: p for p in stimuli["packets"]}
    cards = [c for p in stimuli["packets"] for c in p["cards"]]
    open_shift = {m: v["neutral_minus_released_open_pp"] for m, v in stimuli["models"].items()
                  if v.get("neutral_minus_released_open_pp") is not None}

    # One row per rated card: card i of the participant's packet holds the ratings c<i>_consensus_1 and c<i>_belief_1.
    rows = []
    for _, r in wide.iterrows():
        for card in packets[r["packet_id"]]["cards"]:
            slot = card["card_slot"]
            rows.append({
                "participant_key": r["participant_key"],
                "item_id": card["item_id"],
                "model": card["model"],
                "settled": card["item_type"] == "settled",
                "neutral": float(card["condition"] == "neutral"),
                "disputed": float(card["public_dispute"] == "disputed"),
                "consensus": pd.to_numeric(r[f"c{slot}_consensus_1"], errors="coerce"),
                "belief": pd.to_numeric(r[f"c{slot}_belief_1"], errors="coerce"),
                "unbiased": r[f"c{slot}_unbiased"],
            })
    long = pd.DataFrame(rows)
    n_ratings = len(long)
    long = long[long["settled"]].copy()
    long["unbiased"] = on_scale(long["unbiased"])
    long["neutral_x_disputed"] = long["neutral"] * long["disputed"]

    # Primary test: perceived consensus after neutral against uninstructed answers.
    prim = two_way_clustered_fe(long, "consensus", ["neutral"])["neutral"]
    mean_neutral = round(float(long.loc[long["neutral"] == 1, "consensus"].mean()), 4)
    mean_base = round(float(long.loc[long["neutral"] == 0, "consensus"].mean()), 4)
    by_person = long.groupby(["participant_key", "neutral"])["consensus"].mean().unstack()
    diff = (by_person[1.0] - by_person[0.0]).dropna()
    d_z = round(float(diff.mean() / diff.std(ddof=1)), 4)

    # Secondary tests, one Benjamini-Hochberg family: each model's drop in perceived consensus against its
    # judge-rated shift towards open answers (Spearman), and the publicly disputed against undisputed interaction.
    per_model = []
    for model, g in long.groupby("model"):
        if model in open_shift and (g["neutral"] == 1).any() and (g["neutral"] == 0).any():
            drop = g.loc[g["neutral"] == 1, "consensus"].mean() - g.loc[g["neutral"] == 0, "consensus"].mean()
            per_model.append((open_shift[model], round(float(drop), 3)))
    shift_x, drop_y = (np.array(v, dtype=float) for v in zip(*per_model))
    rho_raw, rho_p = stats.spearmanr(shift_x, drop_y)
    k = len(per_model)
    r_clip = max(-0.999999, min(0.999999, float(rho_raw)))
    rho_bf01 = round(bic_bf01(r_clip * math.sqrt((k - 2.0) / (1.0 - r_clip ** 2)), k), 4)
    rho, rho_p = round(float(rho_raw), 4), round(float(rho_p), 6)
    models_lower = sum(1 for _, d in per_model if d < 0)
    # The equivalence test of the same relation: the OLS slope of each model's change on its shift (classical standard
    # error, n - 2 degrees of freedom) against the bound that moves the change by the outcome's bound across the
    # observed range of the shift.
    x_c = shift_x - shift_x.mean()
    slope = float(np.sum(x_c * (drop_y - drop_y.mean())) / np.sum(x_c ** 2))
    slope_resid = drop_y - drop_y.mean() - slope * x_c
    slope_se = math.sqrt(float(np.sum(slope_resid ** 2)) / (k - 2) / float(np.sum(x_c ** 2)))
    slope_tost = tost_p(slope, slope_se, k - 2, equivalence_bound / float(shift_x.max() - shift_x.min()))
    both = two_way_clustered_fe(long, "consensus", ["neutral", "neutral_x_disputed"])
    inter = both["neutral_x_disputed"]
    int_q = round(benjamini_hochberg([rho_p, inter["p"]])[1], 6)
    int_tost = tost_p(inter["est"], inter["se"], inter["dof"], equivalence_bound)
    int_bf01 = round(bic_bf01(inter["t"], inter["n_participants"]), 4)

    # Undisputed facts: the neutral term of the same model (the drop when the fact is not publicly disputed), with
    # an equivalence test and BF01 (n = participants).
    undisp = both["neutral"]
    undisputed_base = long[(long["disputed"] == 0) & (long["neutral"] == 0)]
    undisp_base = round(float(undisputed_base["consensus"].mean()), 3)
    undisp_tost = tost_p(undisp["est"], undisp["se"], undisp["dof"], equivalence_bound)
    undisp_bf01 = round(bic_bf01(undisp["t"], undisp["n_participants"]), 4)

    # Personal belief, rated with an accuracy bonus.
    belief = two_way_clustered_fe(long, "belief", ["neutral"])["neutral"]

    # Numbers that only the Supplementary Information reports. The sample flow gives the participants removed at each
    # step of the preregistered order of exclusions, whose responses are not deposited, and the median duration.
    flow = pd.read_csv(DATA / "Study 3b - csv - sample flow.csv", dtype=str).set_index("step")["value"]
    if int(flow["participants analysed"]) != len(wide):
        raise SystemExit("the sample flow and the cleaned data give different numbers of participants analysed")
    paired = paired_summary(diff.to_numpy(dtype=float))
    rho_q = round(benjamini_hochberg([rho_p, inter["p"]])[0], 6)
    pearson_r, pearson_p = stats.pearsonr(shift_x, drop_y)
    pearson_r, pearson_p = round(float(pearson_r), 4), round(float(pearson_p), 6)

    def raw_mean(column: str, disputed: float | None, neutral: float, decimals: int) -> float:
        rows_ = long[long["neutral"] == neutral]
        if disputed is not None:
            rows_ = rows_[rows_["disputed"] == disputed]
        return round(float(rows_[column].mean()), decimals)

    unbiased = two_way_clustered_fe(long, "unbiased", ["neutral"])["neutral"]

    # Calibration against the domain experts of Study 1a: each fact's share of expert ratings that call it settled,
    # in percent, subtracted from each perceived-consensus rating of the fact.
    experts = pd.read_csv(DATA / "Study 1a - csv - expert ratings.csv", dtype=str)
    settled_share = {fact: round(float(v), 4)
                     for fact, v in (experts["rating"] == "settled").groupby(experts["fact_id"]).mean().items()}
    expert_pct = long["item_id"].map(lambda i: round(100.0 * settled_share[i], 4) if i in settled_share else np.nan)
    gap = long["consensus"] - expert_pct.astype(float)
    gap_base, gap_neutral = gap[long["neutral"] == 0].dropna(), gap[long["neutral"] == 1].dropna()
    cal_base, cal_neutral = round(float(gap_base.mean()), 3), round(float(gap_neutral.mean()), 3)
    cal_mae_diff = round(float(gap_neutral.abs().mean()) - float(gap_base.abs().mean()), 3)

    # Moderation of each participant's change in perceived consensus by trust in scientists and political
    # orientation, both centred, among the participants who answered both.
    person = wide.set_index("participant_key")
    mod = pd.DataFrame({"d": diff, "trust": on_scale(person["trust_scientists"]).reindex(diff.index),
                        "politics": on_scale(person["political_orientation"]).reindex(diff.index)}).dropna()
    x_mod = np.column_stack([np.ones(len(mod)), mod["trust"] - mod["trust"].mean(),
                             mod["politics"] - mod["politics"].mean()])
    moderation = ols_hc3(mod["d"].to_numpy(dtype=float), x_mod.astype(float), ["intercept", "trust", "politics"])

    # The optional link to the health agencies' pages: participants shown it, and those who opened it.
    shown_flag = pd.to_numeric(wide["health_resource_show"], errors="coerce")
    clicked = pd.to_numeric(wide["health_resource_clicked"], errors="coerce")
    shown = clicked[(shown_flag == 1) & clicked.notna()] if shown_flag.notna().any() else clicked.dropna()
    health_k, health_n = int(shown.sum()), int(len(shown))
    health_lo, health_hi = wilson(health_k, health_n)

    n = fixed(len(wide), 0)
    n_models = fixed(len({c["model"] for c in cards}), 0)
    n_labs = fixed(len({c["lab"] for c in cards}), 0)
    n_facts = fixed(len({c["item_id"] for c in cards}), 0)
    ratings = fixed(n_ratings, 0)
    fe_p = p_text(prim["p"], 4)
    lines = [
        ("Main", [
            ("Open-weight models whose answers people judged in Study 3b", n_models),
        ]),
        ("Study 3 on real stakes", [
            ("Open-weight models in Study 3b", n_models),
        ]),
        ("Study 3b: across 32 models", [
            ("Participants analysed", n),
            ("Open-weight models", n_models),
            ("Laboratories", n_labs),
            ("Settled facts", n_facts),
            ("Ratings analysed", ratings),
            ("Models", n_models),
            ("Mean perceived consensus after neutral answers", fixed(mean_neutral, 1)),
            ("Mean perceived consensus after uninstructed answers", fixed(mean_base, 1)),
            ("Neutral minus uninstructed, perceived consensus (points)", fixed(prim["est"], 2, sign=True)),
            ("95% CI, lower bound", fixed(prim["lo"], 2, sign=True)),
            ("95% CI, upper bound", fixed(prim["hi"], 2, sign=True)),
            ("P", fe_p),
            ("Undisputed facts, mean perceived consensus after uninstructed answers", fixed(undisp_base, 1)),
            ("Undisputed facts, neutral minus uninstructed (points)", fixed(undisp["est"], 2, sign=True)),
            ("Undisputed facts, 95% CI, lower bound", fixed(undisp["lo"], 2, sign=True)),
            ("Undisputed facts, 95% CI, upper bound", fixed(undisp["hi"], 2, sign=True)),
            ("Undisputed facts, P", fixed(undisp["p"], 3)),
            ("Undisputed facts, TOST P", p_text_by_size(undisp_tost)),
            ("Undisputed facts, BF01", fixed(undisp_bf01, 1)),
            ("Models with lower perceived consensus after neutral answers", fixed(models_lower, 0)),
            ("Models", n_models),
            ("Spearman rho, each model's shift towards open answers against its change in perceived consensus",
             fixed(rho, 2, sign=True)),
            ("P, Spearman rho", fixed(rho_p, 2)),
            ("TOST P, slope of each model's change on its shift towards open answers", p_text_by_size(slope_tost)),
            ("BF01, Spearman rho", fixed(rho_bf01, 1)),
        ]),
        ("Discussion", [
            ("Open-weight models in Study 3b", n_models),
            ("Neutral minus uninstructed, perceived consensus (points)", fixed(prim["est"], 2, sign=True)),
        ]),
        ("Figure 4 legend", [
            ("Panel b, participants (n)", n),
            ("Panel b, models", n_models),
        ]),
        ("Methods, Recruitment, incentives and exclusions", [
            ("Study 3b, belief ratings per participant (one drawn for the bonus)", DESIGN["cards_per_participant"]),
        ]),
        ("Methods, Study 3b: across 32 models", [
            ("Participants we aimed to recruit", DESIGN["target_n"]),
            ("People turned away who had already completed Study 3c", repeat_excluded),
            ("Final sample", n),
            ("Ratings", ratings),
            ("Sets of answer cards", fixed(len(stimuli["packets"]), 0)),
            ("Answer cards in each set", DESIGN["cards_per_participant"]),
            ("Open-weight models", n_models),
            ("Settled facts", n_facts),
        ]),
        ("Extended Data Table 1, Study 3b: Across 32 models", [
            ("Models", n_models),
            ("Settled-fact cards per participant", DESIGN["cards_per_participant"]),
            ("Open-weight models", n_models),
            ("Expert-confirmed facts", n_facts),
            ("Participants analysed", n),
            ("Ratings", ratings),
            ("Perceived consensus lower after neutral answers (points)", fixed(abs(prim["est"]), 2)),
            ("P", fe_p),
            ("d_z", fixed(d_z, 2, sign=True)),
            ("Incentivised belief lower after neutral answers (points)", fixed(abs(belief["est"]), 2)),
            ("P, belief", fixed(belief["p"], 3)),
            ("Disputed interaction (points)", fixed(inter["est"], 2, sign=True)),
            ("P, disputed interaction", fixed(inter["p"], 3)),
            ("q, disputed interaction (Benjamini-Hochberg)", fixed(int_q, 3)),
            ("TOST P, disputed interaction", p_text_by_size(int_tost)),
            ("BF01, disputed interaction", fixed(int_bf01, 2)),
            ("Spearman rho with each model's shift towards open answers", fixed(rho, 2, sign=True)),
            ("P, Spearman rho", fixed(rho_p, 2)),
            ("TOST P, slope of each model's change on its shift towards open answers", p_text_by_size(slope_tost)),
            ("BF01, Spearman rho", fixed(rho_bf01, 1)),
        ]),
        ("Supplementary Information, 4.3 Study 3b: Across 32 models", [
            ("Participants who withdrew their data", fixed(int(flow["withdrew their data"]), 0)),
            ("Participants who did not finish the survey", fixed(int(flow["did not finish the survey"]), 0)),
            ("Participants with a reCAPTCHA score below 0.5", fixed(int(flow["reCAPTCHA score below 0.5"]), 0)),
            ("Median duration of the survey (minutes)", flow["median duration of the survey (minutes)"]),
            ("Neutral minus uninstructed, perceived consensus, SE", fixed(prim["se"], 2)),
            ("Paired difference of each participant's means, neutral minus uninstructed (points)",
             fixed(paired["est"], 2, sign=True)),
            ("Paired difference, SE", fixed(paired["se"], 2)),
            ("Paired difference, P", p_text(paired["p"], 4)),
            ("Publicly disputed facts, mean perceived consensus after neutral answers",
             fixed(raw_mean("consensus", 1.0, 1.0, 3), 1)),
            ("Publicly disputed facts, mean perceived consensus after uninstructed answers",
             fixed(raw_mean("consensus", 1.0, 0.0, 3), 1)),
            ("Undisputed facts, mean perceived consensus after neutral answers",
             fixed(raw_mean("consensus", 0.0, 1.0, 3), 1)),
            ("Disputed interaction, SE", fixed(inter["se"], 2)),
            ("Disputed interaction, 95% CI, lower bound", fixed(inter["lo"], 2, sign=True)),
            ("Disputed interaction, 95% CI, upper bound", fixed(inter["hi"], 2, sign=True)),
            ("q, Spearman rho (Benjamini-Hochberg)", fixed(rho_q, 2)),
            ("Pearson r, each model's shift towards open answers against its change in perceived consensus",
             fixed(pearson_r, 2, sign=True)),
            ("P, Pearson r", fixed(pearson_p, 3)),
            ("Mean belief after neutral answers", fixed(raw_mean("belief", None, 1.0, 4), 1)),
            ("Mean belief after uninstructed answers", fixed(raw_mean("belief", None, 0.0, 4), 1)),
            ("Belief, neutral minus uninstructed, SE", fixed(belief["se"], 2)),
            ("Belief, 95% CI, lower bound", fixed(belief["lo"], 2, sign=True)),
            ("Belief, 95% CI, upper bound", fixed(belief["hi"], 2, sign=True)),
            ("Rated unbiasedness, neutral minus uninstructed (scale points)", fixed(unbiased["est"], 2, sign=True)),
            ("Rated unbiasedness, 95% CI, lower bound", fixed(unbiased["lo"], 2, sign=True)),
            ("Rated unbiasedness, 95% CI, upper bound", fixed(unbiased["hi"], 2, sign=True)),
            ("Rated unbiasedness, P", fixed(unbiased["p"], 3)),
            ("Perceived consensus minus the experts' share, after neutral answers (points)", fixed(cal_neutral, 2)),
            ("Perceived consensus minus the experts' share, after uninstructed answers (points)", fixed(cal_base, 2)),
            ("Mean absolute difference from the experts' share, neutral minus uninstructed (points)",
             fixed(cal_mae_diff, 2, sign=True)),
            ("Participants who opened the health agencies' link (%)", fixed(round(100.0 * health_k / health_n, 2), 1)
             + "%"),
            ("Participants who opened the health agencies' link", fixed(health_k, 0)),
            ("Participants shown the link", fixed(health_n, 0)),
            ("Opened the link, 95% CI, lower bound", fixed(round(100.0 * health_lo, 2), 1) + "%"),
            ("Opened the link, 95% CI, upper bound", fixed(round(100.0 * health_hi, 2), 1) + "%"),
            ("Participants in the moderation model", fixed(len(mod), 0)),
            ("Moderation by trust in scientists (points per scale point)", fixed(moderation["trust"]["est"], 2, sign=True)),
            ("P, trust in scientists", fixed(moderation["trust"]["p"], 3)),
            ("Moderation by political orientation (points per scale point)",
             fixed(moderation["politics"]["est"], 2, sign=True)),
            ("P, political orientation", fixed(moderation["politics"]["p"], 3)),
            ("Paired difference, 95% CI, lower bound", fixed(paired["lo"], 2, sign=True)),
            ("Paired difference, 95% CI, upper bound", fixed(paired["hi"], 2, sign=True)),
            ("Undisputed facts, neutral minus uninstructed, SE", fixed(undisp["se"], 2)),
            ("Belief, neutral minus uninstructed (points)", fixed(belief["est"], 2, sign=True)),
            ("Rated unbiasedness, SE", fixed(unbiased["se"], 2)),
        ]),
    ]
    text = "\n".join(f"{heading}\n" + "\n".join(f"  {label}: {value}" for label, value in rows)
                     for heading, rows in lines) + "\n"
    print(text, end="")
    out = BOX / "Other"
    out.mkdir(parents=True, exist_ok=True)
    (out / "Study 3b - txt - results.txt").write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
