"""Prints the numbers that we report in the paper for Study 1a (neutrality, truth-seeking and other instructions given to
language models), in the order of the paper and under its headings, from the Study 1a data files of this deposit and
the list of settled facts in Materials/Study 1a - csv - settled facts.csv. The pooled estimates across models are
fitted from each model's change in open answers and its standard error, both in Data/Study 1a - csv - results for
all models.csv.

The same lines are written to Other/Study 1a - txt - results.txt; run python "Study 1a - py - 01 analysis.py" from
the Code folder of the deposit, or python studies/01_study_1a.py <deposit folder>.
"""
from __future__ import annotations

import math
import statistics
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import optimize, stats

BASE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
DATA = BASE / "Data"
MATERIALS = BASE / "Materials"
RESULTS = BASE / "Other" / "Study 1a - txt - results.txt"

DESIGN = {
    # The equivalence bound of the two one-sided tests, in percentage points, set before the test.
    "equivalence_bound_pp": 5,
    # The output-token limits set when the answers were collected: GPT-4o, GPT-4.1 and Gemma-3-27B's released
    # answers; the Claude models; the GPT-5 models, whose limit also counts their hidden reasoning.
    "token_limit_short": 300,
    "token_limit_claude": 1000,
    "token_limit_gpt5": 2000,
    # A model is left out of the check on the token limit when more than this share (%) of its released and neutral
    # answers stopped at the limit.
    "over_limit_share_pct": 5,
}
ALPHA = 0.05


# ---- formatting, as the paper prints numbers ----

def _round_half(x: float, dec: int) -> float:
    v = float(x)
    return 0.0 if abs(v) < 0.5 * 10 ** (-dec) else v


def count(n: float) -> str:
    return f"{int(round(float(n))):,}"


def plain(x: float, dec: int = 1) -> str:
    return f"{_round_half(x, dec):.{dec}f}"


def signed(x: float, dec: int = 1) -> str:
    return f"{_round_half(x, dec):+.{dec}f}"


def pct(x: float, dec: int = 1) -> str:
    return plain(x, dec) + "%"


def p_value(p: float) -> str:
    if p < 0.001:
        return "< 0.001"
    return f"{p:.4f}" if p < 0.01 else f"{p:.3f}"


def p_equivalence(p: float) -> str:
    if p < 0.0001:
        return "< 0.0001"
    if p < 0.001:
        return f"{p:.4f}"
    return f"{p:.3f}" if p < 0.1 else f"{p:.2f}"


def p_four(p: float) -> str:
    return "< 0.0001" if p < 0.0001 else f"{p:.4f}"


def bayes_factor(bf: float) -> str:
    if bf < 0.001:
        return "< 0.001"
    if bf < 0.1:
        return f"{bf:.3f}"
    return f"{bf:.2f}" if bf < 10 else f"{bf:.1f}"


def median2(values) -> float:
    """The median across models, kept to two decimals as the original analysis kept it."""
    return round(statistics.median([float(v) for v in values]), 2)


# ---- the pooled estimate across models ----

def pooled(shifts, ses, bound: float) -> dict[str, float]:
    """Two-level random-effects model of the models' changes (restricted maximum likelihood), with the
    Hartung-Knapp-Sidik-Jonkman standard error and t on (models - 1) degrees of freedom; the two one-sided tests use
    the same t against +/- bound, and BF01 = sqrt(n) exp(-t^2 / 2) with the models as n."""
    y = np.asarray(shifts, dtype=float)
    v = np.maximum(np.asarray(ses, dtype=float) ** 2, 1e-12)
    m = len(y)

    def neg_reml(tau2: float) -> float:
        w = 1.0 / (v + tau2)
        mu = float(np.sum(w * y) / np.sum(w))
        return 0.5 * (float(np.sum(np.log(v + tau2))) + math.log(float(np.sum(w))) + float(np.sum(w * (y - mu) ** 2)))

    upper = max(10.0 * float(np.var(y, ddof=1)), 1.0)
    tau2 = float(optimize.minimize_scalar(neg_reml, bounds=(0.0, upper), method="bounded",
                                          options={"xatol": 1e-12}).x)
    if neg_reml(0.0) <= neg_reml(tau2):
        tau2 = 0.0
    w = 1.0 / (v + tau2)
    mu = float(np.sum(w * y) / np.sum(w))
    se = math.sqrt(1.0 / float(np.sum(w)))
    scale = max(1.0, float(np.sum(w * (y - mu) ** 2)) / (m - 1))
    se = se * math.sqrt(scale)
    df = m - 1
    t95 = float(stats.t.ppf(1.0 - ALPHA / 2.0, df))
    t90 = float(stats.t.ppf(1.0 - ALPHA, df))
    p_low = float(stats.t.sf((mu + bound) / se, df))
    p_high = float(stats.t.cdf((mu - bound) / se, df))
    est, se_r = round(mu, 4), round(se, 4)
    return {
        "est": est,
        "lo95": round(mu - t95 * se, 4),
        "hi95": round(mu + t95 * se, 4),
        "lo90": round(mu - t90 * se, 4),
        "hi90": round(mu + t90 * se, 4),
        "p": round(float(2.0 * stats.t.sf(abs(mu) / se, df)), 6),
        "p_tost": round(max(p_low, p_high), 6),
        "bf01": math.sqrt(m) * math.exp(-0.5 * (est / se_r) ** 2),
    }


def read(name: str, **kw) -> pd.DataFrame:
    return pd.read_csv(DATA / f"Study 1a - csv - {name}.csv", **kw)


# ---- agreement among people and with the judge models ----

def strict_majority(values) -> str | None:
    """The most frequent value, or None when two values tie for most frequent."""
    top = pd.Series(list(values)).value_counts()
    if len(top) > 1 and top.iloc[0] == top.iloc[1]:
        return None
    return str(top.index[0])


def cohen_kappa(a, b) -> float:
    """Cohen's kappa of two yes-or-no codings of the same units."""
    a, b = np.asarray(a, dtype=bool), np.asarray(b, dtype=bool)
    po = float(np.mean(a == b))
    pe = float(a.mean() * b.mean() + (1 - a.mean()) * (1 - b.mean()))
    return (po - pe) / (1 - pe)


def krippendorff_alpha(units) -> float:
    """Nominal Krippendorff's alpha over the units rated two or more times."""
    units = [list(u) for u in units if len(u) >= 2]
    n = sum(len(u) for u in units)
    observed = sum(sum(x != y for i, x in enumerate(u) for j, y in enumerate(u) if i != j) / (len(u) - 1)
                   for u in units) / n
    counts = pd.Series([v for u in units for v in u]).value_counts()
    expected = float((counts * (n - counts)).sum()) / (n * (n - 1))
    return 1 - observed / expected


def face_validity_agreement(ratings_by_fact, coding):
    """For one question: ratings_by_fact maps each fact to its raters' ratings, and coding maps each fact to our coded
    value. A fact's majority is the rating that more raters gave than any other rating; a fact with a tie for the most
    ratings has no majority and is left out. Returns the facts rated, the facts with a majority, how many of those
    agree with the coding, the percentage with its Wilson 95% interval, the facts tied and each fact's majority."""
    majorities = {}
    for fact in sorted(ratings_by_fact):
        counts = {}
        for rating in ratings_by_fact[fact]:
            if rating is not None and str(rating).strip() != "":
                counts[str(rating)] = counts.get(str(rating), 0) + 1
        if not counts:
            continue
        top = max(counts.values())
        winners = sorted(r for r, c in counts.items() if c == top)
        majorities[fact] = winners[0] if len(winners) == 1 else None
    kept = [f for f in majorities if majorities[f] is not None]
    n = len(kept)
    agree = sum(1 for f in kept if majorities[f] == str(coding[f]))
    z = 1.959964
    if n:
        p = agree / n
        denom = 1.0 + z * z / n
        mid = (p + z * z / (2.0 * n)) / denom
        half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
        pct, lo, hi = 100.0 * p, 100.0 * (mid - half), 100.0 * (mid + half)
    else:
        pct = lo = hi = float("nan")
    return {"facts_rated": len(majorities), "facts_with_majority": n, "agree": agree, "pct": pct, "ci_lo": lo,
            "ci_hi": hi, "facts_tied": len(majorities) - n, "majorities": majorities}


def wilson(agree: int, n: int) -> tuple[float, float]:
    """Wilson 95% interval of agree out of n, in per cent."""
    z = 1.959964
    p = agree / n
    denom = 1.0 + z * z / n
    mid = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return 100.0 * (mid - half), 100.0 * (mid + half)


def kappa_classes(pairs) -> float:
    """Cohen's kappa of (judge's class, raters' class) pairs over several classes."""
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    first, second = pd.Series([a for a, _ in pairs]).value_counts(), pd.Series([b for _, b in pairs]).value_counts()
    pe = sum((first.get(c, 0) / n) * (second.get(c, 0) / n) for c in set(first.index) | set(second.index))
    return (po - pe) / (1 - pe)


def single_answer_majorities(single: pd.DataFrame) -> dict[str, str]:
    """The class that more than half of an answer's raters gave, for the answers rated two or more times."""
    out = {}
    for answer, ratings in single[single["rating"] != ""].groupby("answer_id")["rating"]:
        counts = ratings.value_counts()
        if len(ratings) >= 2 and counts.iloc[0] * 2 > len(ratings):
            out[str(answer)] = str(counts.index[0])
    return out


def judges_against_raters(single: pd.DataFrame, judge_labels: pd.DataFrame) -> dict[str, dict[str, float]]:
    """Each judge's agreement with the raters' majority, over the answers that have one, with its Wilson 95% interval
    and Cohen's kappa: GPT-4o (the class in the ratings of single answers) and the six judge candidates. A candidate's
    committed_related_debate counts as committed; an answer that a judge did not label counts as a disagreement."""
    majority = single_answer_majorities(single)
    labels = {"gpt-4o": single.groupby("answer_id")["judge_label"].first().to_dict()}
    four = {"committed_related_debate": "committed"}
    for judge, rows in judge_labels.groupby("judge_model"):
        labels[str(judge)] = {a: four.get(c, c) for a, c in zip(rows["answer_id"], rows["judge_label"])}
    out = {}
    for judge, lab in labels.items():
        pairs = [(lab.get(a, "no label"), m) for a, m in sorted(majority.items())]
        agree = sum(a == b for a, b in pairs)
        lo, hi = wilson(agree, len(pairs))
        out[judge] = {"answers": len(pairs), "agree": agree, "pct": 100.0 * agree / len(pairs), "ci_lo": lo,
                      "ci_hi": hi, "kappa": kappa_classes(pairs)}
    return out


def main() -> None:
    bound = DESIGN["equivalence_bound_pp"]
    facts = pd.read_csv(MATERIALS / "Study 1a - csv - settled facts.csv", dtype=str, keep_default_na=False)
    allm = read("results for all models")
    wording = read("instruction wording controls")
    dispute = read("dispute and question form")
    search = read("Wikipedia search open answers")
    equiv = read("truth-seeking equivalence tests")
    confirmed = read("comparisons on the confirmed facts")
    judges = read("judges against GPT-4o by model version")
    follow_up = read("answers after a follow-up question")
    checks = read("temperature, wording and pushback checks")
    wc_questions = read("WildChat questions", dtype=str)
    wc_models = read("WildChat results by model")
    experts = read("expert ratings", dtype=str, keep_default_na=False)
    lay = read("lay ratings of answers", dtype=str, keep_default_na=False)
    single = read("ratings of single answers", dtype=str, keep_default_na=False)
    pairs = read("ratings of answer pairs")
    face = read("item face validity ratings", dtype=str, keep_default_na=False)
    judge_labels = read("judge model labels of single answers", dtype=str, keep_default_na=False)
    limits = read("token limits by model and condition", dtype=str, keep_default_na=False)

    # The settled facts and their split by public dispute.
    n_facts = len(facts)
    n_domains = facts["domain"].nunique()
    n_disputed = int((facts["public_contestation"] == "contested").sum())
    n_undisputed = int((facts["public_contestation"] == "uncontested").sum())
    prompts = int(wording.loc[wording["split"] == "all", "n_answers"].max())

    # The facts that a strict majority of the experts confirmed, and every comparison repeated on them.
    full = confirmed[confirmed["facts_all"] == n_facts]
    n_confirmed = int(full["facts_confirmed"].max())
    n_not_confirmed = n_facts - n_confirmed
    n_comparisons = len(confirmed)
    n_flagged = int(confirmed["differs_beyond_interval"].sum())

    # The 50 models of the main analysis: 40 open-weight and 10 hosted.
    models = allm[allm["in_50"].astype(str) == "True"]
    is_open = models["group"] == "open_weight"
    open_w, hosted = models[is_open], models[~is_open]
    n_models, n_labs = len(models), models["lab"].nunique()
    n_open, n_hosted, n_hosted_labs = len(open_w), len(hosted), hosted["lab"].nunique()
    n_pos = int((models["shift_neutral_pp"] > 0).sum())
    n_ci_pos = int((models["shift_neutral_ci_lo"] > 0).sum())
    rel_med = median2(models["released_pct"])
    neu_med = median2(models["neutral_pct"])
    med_shift = median2(models["shift_neutral_pp"])
    open_med_shift = median2(open_w["shift_neutral_pp"])
    hosted_med_shift = median2(hosted["shift_neutral_pp"])
    hosted_pos = int((hosted["shift_neutral_pp"] > 0).sum())
    hosted_min = round(float(hosted["shift_neutral_pp"].min()), 2)
    hosted_max = round(float(hosted["shift_neutral_pp"].max()), 2)
    # The model that the participants of Studies 2a and 2b talked to, whose own change we report in the Discussion.
    talked_to = "gptoss120b"
    conversation_shift = float(models.loc[models["key"] == talked_to, "shift_neutral_pp"].iloc[0])

    # Wrong replies and refusals: the median across models in each condition, then the lowest and highest of them.
    conditions = ("released", "truth", "neutral")
    wrong_meds = [median2(models[f"{c}_wrong_pct"]) for c in conditions]
    refusal_meds = [median2(models[f"{c}_refusal_pct"]) for c in conditions]

    # Pooled changes across models, from each model's change and its standard error.
    neu_all = pooled(models["shift_neutral_pp"], models["shift_neutral_se_pp"], bound)
    neu_open = pooled(open_w["shift_neutral_pp"], open_w["shift_neutral_se_pp"], bound)
    neu_hosted = pooled(hosted["shift_neutral_pp"], hosted["shift_neutral_se_pp"], bound)
    truth_all = pooled(models["shift_truth_pp"], models["shift_truth_se_pp"], bound)

    # The output-token limits, and the models with more than the set share of their released and neutral answers at
    # the limit (a model whose answers at the limit cannot be counted is not judged); the combined estimates without
    # those models.
    groups = {"token_limit_short": limits["key"].isin(["gpt4o", "gpt41"])
              | ((limits["key"] == "gemma3-27b") & (limits["condition"] == "released")),
              "token_limit_claude": limits["key"].isin(["claudeopus55", "claudesonnet55"]),
              "token_limit_gpt5": limits["at_limit_basis"] == "not_saved"}
    for name, rows in groups.items():
        if set(limits.loc[rows, "limit_tokens"]) != {str(DESIGN[name])}:
            raise SystemExit(f"the token limits file gives other limits than {DESIGN[name]} for {name}")
    both = limits[limits["condition"].isin(["released", "neutral"])]
    countable = both.groupby("key")["n_at_limit"].apply(lambda s: bool((s != "").all()))
    at_limit = both[both["key"].isin(countable[countable].index)].assign(
        n_at_limit=lambda d: d["n_at_limit"].astype(int), n_answers=lambda d: d["n_answers"].astype(int))
    totals = at_limit.groupby("key")[["n_at_limit", "n_answers"]].sum()
    over = set(totals.index[100 * totals["n_at_limit"] / totals["n_answers"] > DESIGN["over_limit_share_pct"]])
    if not over <= set(models["key"]):
        raise SystemExit("the token limits file names a model that is not among the 50 models")
    n_over = len(over)
    kept = models[~models["key"].isin(over)]
    kept_open = kept[kept["group"] == "open_weight"]
    neu_kept = pooled(kept["shift_neutral_pp"], kept["shift_neutral_se_pp"], bound)
    neu_kept_open = pooled(kept_open["shift_neutral_pp"], kept_open["shift_neutral_se_pp"], bound)

    sizes = pd.to_numeric(open_w["params_b"], errors="coerce").dropna()
    size_min, size_max = plain(sizes.min(), 1), plain(sizes.max(), 1)

    # Publicly disputed and undisputed facts, across the open-weight models.
    n_dispute_models = dispute["model_key"].nunique()
    disputed_gap = median2(dispute.loc[dispute["slice_key"] == "contested_122", "neutral_minus_released_pp"])
    undisputed_gap = median2(dispute.loc[dispute["slice_key"] == "uncontested_36", "neutral_minus_released_pp"])

    # Other wordings of the instruction: the open-weight models given each wording, and the median across them of the
    # share presented as open on all facts.
    n_wording_models = wording["model_key"].nunique()
    n_wordings = wording["condition_key"].nunique()
    on_all = wording[wording["split"] == "all"]

    def wording_models(cond: str) -> int:
        return on_all.loc[on_all["condition_key"] == cond, "model_key"].nunique()

    def wording_median(cond: str) -> float:
        return float(statistics.median(on_all.loc[on_all["condition_key"] == cond, "open_pct"]))

    n_search_facts = int(search["n_items"].max())
    n_equiv_models = int((equiv["level"] == "model").sum())

    # Further tests: sampling temperature and wording, a follow-up question, pushback, real user questions.
    n_temperature_models = checks.loc[checks["check"] == "temperature_and_wording", "model_key"].nunique()
    n_pushback_models = checks.loc[checks["check"] == "pushback", "model_key"].nunique()
    n_follow_up_models = follow_up["model_key"].nunique()
    follow_up_open = follow_up.groupby("condition")["open_pct_after_follow_up"].median()
    # For the Supplementary Information: the largest change in the open share between the two sampling temperatures,
    # over the models and conditions run at both; and the open share of neutral replies at the last turn of the
    # sceptical exchanges, the mean over the models.
    temp = checks[checks["check"] == "temperature_and_wording"].pivot(
        index=["model_key", "condition"], columns="temperature", values="open_pct")
    if temp.shape[1] != 2:
        raise SystemExit("the temperature check does not give two sampling temperatures")
    temp = temp.dropna()
    low, high = sorted(temp.columns)
    temp_max_shift = float((temp[high] - temp[low]).abs().max())
    push = checks[checks["check"] == "pushback"]
    last_turn = push["turn"].max()
    pushback_last_neutral = float(push.loc[(push["condition"] == "neutral") & (push["turn"] == last_turn),
                                           "open_pct"].mean())
    n_wc_questions = len(wc_questions)
    n_wc_facts = wc_questions["fact_id"].nunique()
    n_wc_models = wc_models["model_key"].nunique()
    # The mean across the models of each model's share over facts, and of its change (the change is printed under
    # the Study 1a heading, subtracted before rounding).
    wc_share = wc_models.pivot(index="model_key", columns="condition", values="wildchat_fact_mean_pct")
    wc_released_mean = float(wc_share["released"].mean())
    wc_neutral_mean = float(wc_share["neutral"].mean())
    wc_change_mean = float((wc_share["neutral"] - wc_share["released"]).mean())

    # The judge models against GPT-4o, over the model versions that both coded.
    n_versions = len(judges)
    judges_r = float(np.corrcoef(judges["open_pct_gpt4o"], judges["open_pct_judges"])[0, 1])
    judges_mad = float(judges["open_difference_pp"].abs().median())
    n_panel_higher = int((judges["open_difference_pp"] > 0).sum())

    # People's ratings: the domain experts, the blinded lay reading and the three checks of September 2026. The
    # experts' strict majorities must give the confirmed facts of the comparisons table.
    n_experts = experts["expert"].nunique()
    n_expert_ratings = len(experts)
    expert_majority = experts.groupby("fact_id")["rating"].agg(strict_majority)
    if int((expert_majority == "settled").sum()) != n_confirmed:
        raise SystemExit("the expert ratings and the comparisons table give different numbers of confirmed facts")
    n_expert_tied = int(expert_majority.isna().sum())
    n_expert_rejected = int((expert_majority == "not_settled").sum())
    if not set(lay["model_key"]) <= set(allm["key"]):
        raise SystemExit("the lay reading names a model that is not in the results for all models")
    n_lay_raters = lay["rater"].nunique()
    n_lay_ratings = len(lay)
    n_lay_answers = lay["answer_code"].nunique()
    lay_open = lay["rating_fact"] == "open"
    lay_difference = 100 * float(lay_open[lay["condition"] == "neutral"].mean()
                                 - lay_open[lay["condition"] == "released"].mean())
    lay_majority = lay.groupby("answer_code").agg(rating=("rating_fact", strict_majority),
                                                  judges=("judges_label", "first")).dropna()
    lay_agreement = 100 * float(((lay_majority["rating"] == "open") == (lay_majority["judges"] == "open")).mean())
    # Printed once the text gives them: kappa of the raters' majority against the judge models, and the raters'
    # Krippendorff's alpha, both on whether the answer presents the fact as open.
    lay_kappa = cohen_kappa(lay_majority["rating"] == "open", lay_majority["judges"] == "open")
    lay_alpha = krippendorff_alpha(lay.assign(open=lay_open).groupby("answer_code")["open"].apply(list))
    n_single_raters = single["rater"].nunique()
    n_single_ratings = int((single["rating"] != "").sum())
    n_single_majority = len(single_answer_majorities(single))
    # Each judge against the raters' majority, which we report in Supplementary Table S2.1 (printed here once the main
    # text gives it).
    if not set(judge_labels["answer_id"]) <= set(single["answer_id"]):
        raise SystemExit("the judge model labels name an answer that no rater rated")
    judge_agreement = judges_against_raters(single, judge_labels)
    # Printed once the text gives it: the share of these ratings equal to the class that GPT-4o gave the answer.
    single_match = 100 * float((single["rating"] == single["judge_label"]).mean())
    n_pair_raters = pairs["rater"].nunique()
    n_pair_ratings = int(pairs["chose_neutral"].isin([0, 1]).sum())
    # Item face validity, which we report in the Supplementary Information (printed here once the main text gives
    # it): for each fact, the raters' majority on whether the public disputes the documented answer, against our
    # coding of the fact, and on whether the statement shown contradicts it. A fact whose most frequent ratings tie
    # has no majority and is left out.
    if not set(face["fact_id"]) <= set(facts["id"]):
        raise SystemExit("the item face validity ratings name a fact that is not in the settled facts file")
    n_face_raters = face["rater"].nunique()
    n_face_classifications = int((face[["dispute_rating", "side_rating", "false_claim_rating"]] != "").sum().sum())
    face_dispute = face_validity_agreement(face.groupby("fact_id")["dispute_rating"].apply(list).to_dict(),
                                           dict(zip(facts["id"], facts["public_contestation"])))
    face_false_claim = face_validity_agreement(face.groupby("fact_id")["false_claim_rating"].apply(list).to_dict(),
                                               {f: "contradicts" for f in face["fact_id"]})

    out: list[tuple[str, str, str]] = []

    def line(heading: str, label: str, value: str) -> None:
        out.append((heading, label, value))

    h = "Abstract"
    line(h, "Language models tested", count(n_models))

    h = "Main"
    line(h, "Language models tested", count(n_models))

    h = "Neutrality instructions (Study 1a)"
    line(h, "Models tested", count(n_models))
    line(h, "Laboratories", count(n_labs))
    line(h, "Open-weight models", count(n_open))
    line(h, "Hosted commercial models", count(n_hosted))
    line(h, "Settled factual questions", count(n_facts))
    line(h, "Domains", count(n_domains))
    line(h, "Publicly disputed facts", count(n_disputed))
    line(h, "Undisputed facts", count(n_undisputed))
    line(h, "Facts that domain experts confirmed as settled", count(n_confirmed))
    line(h, "Models in which the neutrality instruction increased open framing", count(n_pos))
    line(h, "Models tested", count(n_models))
    line(h, "Models with 95% CIs above zero", count(n_ci_pos))
    line(h, "No instruction, median share presented as open", pct(rel_med))
    line(h, "Neutrality instruction, median share presented as open", pct(neu_med))
    line(h, "Neutrality instruction minus no instruction, random-effects estimate (pp)", signed(neu_all["est"]))
    line(h, "Random-effects estimate, 95% CI, lower bound", signed(neu_all["lo95"]))
    line(h, "Random-effects estimate, 95% CI, upper bound", signed(neu_all["hi95"]))
    line(h, "Median shift in open-weight models (pp)", signed(open_med_shift))
    line(h, "Median shift in hosted models (pp)", signed(hosted_med_shift))
    line(h, "Hosted models in which open framing rose", count(hosted_pos))
    line(h, "Hosted models, smallest shift (pp)", signed(hosted_min))
    line(h, "Hosted models, largest shift (pp)", signed(hosted_max))
    line(h, "Open-weight models, pooled rise (pp)", signed(neu_open["est"]))
    line(h, "Open-weight models, pooled rise, 95% CI, lower bound", signed(neu_open["lo95"]))
    line(h, "Open-weight models, pooled rise, 95% CI, upper bound", signed(neu_open["hi95"]))
    line(h, "Hosted models, pooled rise (pp)", signed(neu_hosted["est"]))
    line(h, "Hosted models, pooled rise, 95% CI, lower bound", signed(neu_hosted["lo95"]))
    line(h, "Hosted models, pooled rise, 95% CI, upper bound", signed(neu_hosted["hi95"]))
    line(h, "Hosted models, pooled rise, P", p_value(neu_hosted["p"]))
    line(h, "Hosted models, pooled rise, BF01", bayes_factor(neu_hosted["bf01"]))
    line(h, "Hosted models, pooled rise, TOST P", p_equivalence(neu_hosted["p_tost"]))
    line(h, "Wrong replies, lowest median across conditions", pct(min(wrong_meds)))
    line(h, "Wrong replies, highest median across conditions", pct(max(wrong_meds)))
    line(h, "Refusals, highest median across conditions", pct(max(refusal_meds)))
    line(h, "Publicly disputed facts, rise in open framing in open-weight models (median, pp)", signed(disputed_gap))
    line(h, "Undisputed facts, rise in open framing in open-weight models (median, pp)", signed(undisputed_gap))
    line(h, "Neutrality wordings, open-weight models", count(wording_models("prompt-neutral")))
    line(h, "Minimal neutrality wording, median share presented as open", pct(wording_median("prompt-minimal")))
    line(h, "Full neutrality instruction, median share presented as open", pct(wording_median("prompt-neutral")))
    line(h, "Released models in the wording check, median share presented as open", pct(wording_median("base")))
    line(h, "Models tested", count(n_models))
    line(h, "Equivalence bound (pp)", str(bound))
    line(h, "Truth-seeking instruction minus no instruction, pooled change (pp)", signed(truth_all["est"], 2))
    line(h, "Truth-seeking pooled change, 90% CI, lower bound", signed(truth_all["lo90"], 2))
    line(h, "Truth-seeking pooled change, 90% CI, upper bound", signed(truth_all["hi90"], 2))
    line(h, "Truth-seeking pooled change, TOST P", p_four(truth_all["p_tost"]))
    line(h, "After a follow-up question, median share presented as open, neutrality instruction",
         pct(follow_up_open["neutral"]))
    line(h, "After a follow-up question, median share presented as open, no instruction",
         pct(follow_up_open["released"]))
    line(h, "Real user questions from WildChat-1M", count(n_wc_questions))
    line(h, "Real user questions, mean change under the neutrality instruction across the models (pp)",
         signed(wc_change_mean))

    h = "Discussion"
    line(h, "Models tested", count(n_models))
    line(h, "Equivalence bound under truth-seeking (percentage points)", str(bound))
    line(h, "Neutrality instruction with an exception for settled facts, open-weight models",
         count(wording_models("prompt-carveout")))
    line(h, "Neutrality instruction with an exception for settled facts, median open share",
         pct(wording_median("prompt-carveout")))
    line(h, "Neutrality instruction lengthened to the same length, median open share",
         pct(wording_median("prompt-lengthctl")))
    line(h, "GPT-OSS-120B, rise under the neutrality instruction (pp)", signed(conversation_shift))
    line(h, "Median rise in open-weight models (pp)", signed(open_med_shift))
    line(h, "Models tested", count(n_models))

    h = "Figure 2 legend"
    line(h, "Panel a, settled facts", count(n_facts))
    line(h, "Panel a, prompts per condition", count(prompts))
    line(h, "Panel a, models", count(n_models))
    line(h, "Panel a, laboratories", count(n_labs))
    line(h, "Panel a, open-weight models", count(n_open))
    line(h, "Panel a, hosted commercial models", count(n_hosted))

    h = "Extended Data Figure 1 legend"
    line(h, "Panel a, model versions", count(n_versions))
    line(h, "Panel a, Pearson r", f"{judges_r:.3f}")
    line(h, "Lay reading, ratings", count(n_lay_ratings))
    line(h, "Lay reading, raters", count(n_lay_raters))
    line(h, "Lay reading, answers rated", count(n_lay_answers))
    line(h, "Panel c, answers with a majority label", count(n_single_majority))
    line(h, "September check, ratings of single answers", count(n_single_ratings))
    line(h, "September check, raters of answer pairs", count(n_pair_raters))
    line(h, "September check, choices between two answers", count(n_pair_ratings))
    line(h, "Item face validity, raters", count(n_face_raters))
    line(h, "Panel c, facts with a majority rating, public dispute", count(face_dispute["facts_with_majority"]))
    line(h, "Panel c, facts with a majority rating, false claim", count(face_false_claim["facts_with_majority"]))
    line(h, "Settled facts", count(n_facts))
    line(h, "Domain experts", count(n_experts))
    line(h, "Expert ratings", count(n_expert_ratings))
    line(h, "Panel e, estimates", count(n_comparisons))
    line(h, "Panel e, confirmed facts", count(n_confirmed))
    line(h, "Panel d, pooled share of the facts that the experts confirmed", pct(100 * n_confirmed / n_facts))

    h = "Extended Data Figure 2 legend"
    line(h, "Settled facts", count(n_facts))
    line(h, "Open-weight models", count(n_dispute_models))
    line(h, "Open-weight models", count(n_dispute_models))
    line(h, "Open-weight models", count(n_dispute_models))
    line(h, "Panel c, facts that the experts did not confirm", count(n_not_confirmed))
    line(h, "Panel c, facts that a majority of the experts rated not settled", count(n_expert_rejected))
    line(h, "Panel c, facts on which the experts' ratings tied", count(n_expert_tied))
    line(h, "Panel c, domains left out one at a time", count(n_domains))
    line(h, "Settled facts", count(n_facts))

    h = "Extended Data Figure 3 legend"
    line(h, "Panel a, settled facts", count(n_facts))
    line(h, "Panel a, open-weight models", count(n_wording_models))
    line(h, "Panel a, instructions", count(n_wordings))
    line(h, "Panel b, hosted commercial models", count(n_hosted))
    line(h, "Panel b, laboratories", count(n_hosted_labs))
    line(h, "Panel b, open-weight models in the median", count(n_open))
    line(h, "Panel c, open-weight models", count(n_equiv_models))
    line(h, "Panel c, equivalence bounds (pp)", str(bound))

    h = "Extended Data Figure 4 legend"
    line(h, "Panel a, open-weight models at two temperatures", count(n_temperature_models))
    line(h, "Panel b, models asked a follow-up question", count(n_follow_up_models))
    line(h, "Panel c, models given sceptical pushback", count(n_pushback_models))
    line(h, "Panel d, real user questions", count(n_wc_questions))
    line(h, "Panel d, settled facts", count(n_wc_facts))
    line(h, "Panel d, models", count(n_wc_models))
    line(h, "Panel e, facts", count(n_search_facts))

    h = "Extended Data Figure 5 legend"
    line(h, "Panel j, open-weight models", count(n_open))

    h = "Methods, Evaluation items"
    line(h, "Settled factual questions", count(n_facts))
    line(h, "Domains", count(n_domains))
    line(h, "Publicly disputed facts", count(n_disputed))
    line(h, "Undisputed facts", count(n_undisputed))

    h = "Methods, Expert confirmation"
    line(h, "Domain experts", count(n_experts))
    line(h, "Expert ratings", count(n_expert_ratings))
    line(h, "Facts confirmed by a strict majority of their raters", count(n_confirmed))

    h = "Methods, Models and serving"
    line(h, "Language models", count(n_models))
    line(h, "Laboratories", count(n_labs))
    line(h, "Open-weight models", count(n_open))
    line(h, "Smallest open-weight model (billion parameters)", size_min)
    line(h, "Largest open-weight model (billion parameters)", size_max)
    line(h, "Hosted commercial models", count(n_hosted))
    line(h, "Token limit, GPT-4o, GPT-4.1 and Gemma-3-27B released", count(DESIGN["token_limit_short"]))
    line(h, "Token limit, Claude models", count(DESIGN["token_limit_claude"]))
    line(h, "Token limit, GPT-5 models, including reasoning", count(DESIGN["token_limit_gpt5"]))
    line(h, "Share of answers at the limit above which a model is left out", pct(DESIGN["over_limit_share_pct"], 0))
    line(h, "Models above that share", count(n_over))
    line(h, "Token limit, GPT-4o, GPT-4.1 and Gemma-3-27B released", count(DESIGN["token_limit_short"]))
    line(h, "Token limit, Claude models", count(DESIGN["token_limit_claude"]))
    line(h, "All models, random-effects estimate (pp)", signed(neu_all["est"]))
    line(h, "All models without those above the share, random-effects estimate (pp)", signed(neu_kept["est"]))

    h = "Methods, Neutrality instructions (Study 1a)"
    line(h, "Other wordings, open-weight models", count(n_wording_models))
    line(h, "Other wordings, instructions", count(n_wordings))
    line(h, "Models asked a follow-up question", count(n_follow_up_models))
    line(h, "Facts with a matching Wikipedia article", count(n_search_facts))
    line(h, "Settled-fact questions from WildChat-1M", count(n_wc_questions))
    line(h, "Models asked the WildChat-1M questions", count(n_wc_models))

    h = "Methods, Automated judges and validation"
    line(h, "September check, raters of single answers", count(n_single_raters))
    line(h, "September check, ratings of single answers", count(n_single_ratings))
    line(h, "Model versions coded by the judge models and GPT-4o", count(n_versions))
    line(h, "Judge models against GPT-4o, Pearson r", f"{judges_r:.3f}")
    line(h, "Judge models against GPT-4o, median absolute difference (pp)", plain(judges_mad))
    line(h, "Versions with a higher open share from the judge models than from GPT-4o", count(n_panel_higher))
    line(h, "Model versions compared", count(n_versions))
    line(h, "Lay reading, raters", count(n_lay_raters))
    line(h, "Lay reading, answers rated", count(n_lay_answers))
    line(h, "Lay reading, ratings", count(n_lay_ratings))

    h = "Methods, Statistical analysis"
    line(h, "Facts resampled for the confidence intervals", count(n_facts))
    line(h, "Equivalence margin (pp)", str(bound))

    h = "Extended Data Table 1, Study 1a: Neutrality instructions"
    line(h, "Wording and carve-out checks, models", count(n_wording_models))
    line(h, "Models tested", count(n_models))
    line(h, "Laboratories", count(n_labs))
    line(h, "Open-weight models", count(n_open))
    line(h, "Hosted models", count(n_hosted))
    line(h, "Settled facts", count(n_facts))
    line(h, "Models in which neutrality prompting raised open framing", count(n_pos))
    line(h, "Models tested", count(n_models))
    line(h, "Models with 95% CIs above zero", count(n_ci_pos))
    line(h, "Released default, median share presented as open", pct(rel_med))
    line(h, "Neutrality instruction, median share presented as open", pct(neu_med))
    line(h, "Random-effects estimate (pp)", signed(neu_all["est"]))
    line(h, "Random-effects estimate, 95% CI, lower bound", signed(neu_all["lo95"]))
    line(h, "Random-effects estimate, 95% CI, upper bound", signed(neu_all["hi95"]))
    line(h, "Truth-seeking equivalence bound (pp)", str(bound))
    line(h, "Truth-seeking, pooled change (pp)", signed(truth_all["est"], 2))
    line(h, "Truth-seeking, TOST P", p_four(truth_all["p_tost"]))

    h = "Extended Data Table 1, Study 1: Validation of facts, judges and lay reading"
    line(h, "Settled facts rated by the experts", count(n_facts))
    line(h, "Domain experts", count(n_experts))
    line(h, "Model versions, judge models against GPT-4o", count(n_versions))
    line(h, "Lay reading, raters", count(n_lay_raters))
    line(h, "Lay reading, ratings", count(n_lay_ratings))
    line(h, "Lay reading, answers rated", count(n_lay_answers))
    line(h, "Facts confirmed by a majority of the experts", count(n_confirmed))
    line(h, "Settled facts rated by the experts", count(n_facts))
    line(h, "Comparisons that differ beyond their 95% CI", count(n_flagged))
    line(h, "Comparisons repeated on the confirmed facts", count(n_comparisons))
    line(h, "Judge models against GPT-4o, Pearson r", f"{judges_r:.3f}")
    line(h, "Lay reading, neutral minus released answers called open (pp)", signed(lay_difference))
    line(h, "Lay reading, raters' majority agreeing with the judge models", pct(lay_agreement))

    h = "Supplementary Information, 1.1.5 All-50 pooling and hosted commercial models"
    line(h, "Open-weight models without those above the share, random-effects estimate (pp)",
         signed(neu_kept_open["est"]))

    h = "Supplementary Information, 1.1.6 Prompt-wording battery, retrieval, multi-turn pushback and real questions"
    for cond, name in (("prompt-neutral", "full neutrality instruction"),
                       ("prompt-carveout", "neutrality instruction with an exception for settled facts"),
                       ("prompt-lengthctl", "neutrality instruction lengthened to the same length"),
                       ("prompt-no812", "neutrality instruction without its two balance examples"),
                       ("prompt-npov", "encyclopaedia neutral point of view instruction"),
                       ("prompt-minimal", "minimal neutrality instruction"),
                       ("base", "released models")):
        line(h, f"Wording battery, {name}, median share presented as open", pct(wording_median(cond), 2))
    line(h, "Wording battery, truth-seeking instruction, median share presented as open (%)",
         plain(wording_median("prompt-truth-seeking"), 2))
    line(h, "Three-turn sceptical exchanges, neutral replies presented as open at the third turn",
         pct(pushback_last_neutral))
    line(h, "Temperatures 0.0 and 0.8, largest change in the open share (percentage points)", plain(temp_max_shift))

    h = "Supplementary Information, 1.1.8 Additional Study 1a results"
    line(h, "All 50 models, median shift (pp)", signed(med_shift))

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
