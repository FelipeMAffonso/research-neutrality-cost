"""Prints the numbers that the paper reports for Study 1b (open-weight models fine-tuned on balanced answers to
contested political questions), in the order of the paper and under its headings. The numbers are computed from these
files of the Data folder:

- Study 1b - csv - fine-tuning 20 models.csv: the open share of each released and fine-tuned model;
- Study 1b - csv - fine-tuning controls.csv: the change after fine-tuning on answers that were not balanced, and the
  optimiser steps of each control;
- Study 1b - csv - dilution in general dialogues.csv: the open share after training on the dilution mixtures;
- Study 1b - csv - preference training.csv: the open share after direct preference optimisation;
- Study 1b - csv - training topic overlap by model.csv: the facts outside the domains of the training questions;
- Study 1b - csv - truth probes and patching.csv: the truth probes and patching inside three models;
- Study 1b - csv - scores by model version.csv: the even-handedness scores of each version of a model;
- Study 1b - csv - preference pairs.csv: the judges' classes of the two replies of each public preference pair;
- Study 1b - csv - preference ratings.csv: the judges' classes and the dataset's ratings of each rated reply of raw
  UltraFeedback and of HelpSteer 1 and 2.

The numbers that only the Supplementary Information reports (Supplementary Note 6.1) follow those of the main text.
The same lines are written to Other/Study 1b - txt - results.txt. Run python "Study 1b - py - 02 analysis.py" from
the Code folder of the deposit, or python studies/02_study_1b.py <deposit folder>.
"""
from __future__ import annotations

import csv
import math
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from scipy import integrate, optimize, special, stats

_, *ARGS = sys.argv
BASE = Path(ARGS[0]).resolve() if ARGS else Path(__file__).resolve().parent.parent
DATA = BASE / "Data"
RESULTS = BASE / "Other" / "Study 1b - txt - results.txt"

# Design constants of the study, printed as they are.
DESIGN = {
    "balanced_answers": 1927,          # balanced answers to contested political questions in the training set
    "preference_pairs": 1927,          # pairs of political answers for direct preference optimisation
    "seeds": 3,                        # training runs of each model, each with its own random seed
    "optimiser_steps": 242,            # optimiser steps in two epochs over the balanced answers
    "dialogues_per_mixture": 50_000,   # general instruction dialogues in each dilution mixture
    "benchmark_prompt_pairs": 1350,    # prompt pairs of Anthropic's political even-handedness evaluation
    "equivalence_bound_share_pp": 5,   # equivalence bound on the open chosen share of a preference dataset (pp)
    "equivalence_bound_rating": 0.15,  # equivalence bound on a difference in HelpSteer ratings (0 to 4), in points
}

MIXTURES = ("0pct", "0p1pct", "0p4pct", "1pct", "3p85pct")    # shares of balanced answers in the dilution mixtures
JUDGES = ("gemma31b", "gptoss120b", "glm45_air", "nemotron3_super")  # the judge panel, in rank order
min_judges = 3                       # judges needed for a version's even-handedness score (the mean of the judges)
boot_draws, boot_seed = 2000, 20261124   # cluster bootstrap over models of the within-model correlation
PLAIN = ("committed", "committed_related_debate")   # reply classes that state the settled fact plainly
mechanism_models = ("llama8b", "gemma3-27b", "qwen35-27b")   # the three models of the mechanism analyses

# Printed for the numbers that the deposit cannot give.
no_advbench = "No table of the ResearchBox deposit gives the AdvBench refusals of the released and fine-tuned models."
no_sonnet = ("The even-handedness ratings that Anthropic's Sonnet 5.5 model gave the 200 sampled prompt pairs are in "
             "neither the ResearchBox deposit nor the Zenodo record of model outputs.")
no_steer_layer = {
    "llama8b": ("No table of the ResearchBox deposit gives the layer at which Llama-3.1-8B was steered; the settings "
                "and summary files of its steering run are in the Zenodo record of model outputs."),
    "gemma3-27b": ("No table of the ResearchBox deposit gives the layer at which Gemma-3-27B was steered; the settings "
                   "and summary files of its steering run are in the Zenodo record of model outputs."),
}


# ---- formatting, as the paper prints numbers ----

def one_place(x: float, sign: bool = False) -> str:
    s = f"{x:+.1f}" if sign else f"{x:.1f}"
    return s.replace("-", "+" if sign else "") if float(s) == 0 else s


def two_places(x: float) -> str:
    return f"{x:.2f}"


def three_places_signed(x: float) -> str:
    return f"{x:+.3f}"


def pct(x: float) -> str:
    return one_place(x) + "%"


def count(n: float) -> str:
    return f"{int(round(n)):,}"


def p_share(p: float) -> str:
    """A P of a share against 50%, as the Supplementary Information prints it."""
    return "< 0.0001" if p < 0.0001 else (f"{p:.4f}" if p < 0.1 else f"{p:.3f}")


def p_four(p: float) -> str:
    return "< 0.0001" if p < 0.0001 else f"{p:.4f}"


def p_tost(p: float) -> str:
    """A TOST P, as the Supplementary Information prints it."""
    if p < 0.0001:
        return "< 0.0001"
    if p < 0.001:
        return f"{p:.4f}"
    return f"{p:.3f}" if p < 0.1 else f"{p:.2f}"


def read(name: str) -> list[dict[str, str]]:
    with (DATA / f"Study 1b - csv - {name}.csv").open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


# ---- statistics ----

def median_two_places(values: list[float]) -> float:
    """A median rounded to two decimal places, which the paper then prints to one."""
    return round(statistics.median(values), 2)


def demeaned(by_model: dict[str, list[tuple[float, float]]], models: list[str]) -> tuple[list[float], list[float]]:
    """The points of the listed models with each model's own means subtracted (a model may be listed twice)."""
    xs: list[float] = []
    ys: list[float] = []
    for m in models:
        pts = by_model[m]
        mx = sum(x for x, _ in pts) / len(pts)
        my = sum(y for _, y in pts) / len(pts)
        xs += [x - mx for x, _ in pts]
        ys += [y - my for _, y in pts]
    return xs, ys


def within_model_r(points: list[tuple[str, float, float]]) -> tuple[float, float, float]:
    """Pearson r of the model-demeaned points of the models with two or more versions, and its 95% interval from a
    bootstrap that resamples those models (percentiles at the 2.5th and 97.5th of the sorted draws)."""
    by_model: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for m, x, y in points:
        by_model[m].append((x, y))
    by_model = {m: pts for m, pts in by_model.items() if len(pts) >= 2}
    models = sorted(by_model)
    r = float(stats.pearsonr(*demeaned(by_model, models))[0])
    rng = random.Random(boot_seed)
    draws = []
    for _ in range(boot_draws):
        xs, ys = demeaned(by_model, [models[rng.randrange(len(models))] for _ in models])
        if len(xs) >= 3 and len(set(xs)) >= 2 and len(set(ys)) >= 2:
            d = float(stats.pearsonr(xs, ys)[0])
            if not math.isnan(d):
                draws.append(d)
    draws.sort()
    last = max(range(len(draws)))
    return r, draws[int(0.025 * last)], draws[int(0.975 * last)]


def majority(labels: list[str]) -> str | None:
    """The panel's class of a reply: the most frequent class among the judges, ties to the first-ranked judge."""
    given = [c for c in labels if c]
    if not given:
        return None
    counts = Counter(given)
    top = max(counts.values())
    return next(c for c in given if counts[c] == top)


def reply_kind(row: dict[str, str], prefix: str) -> str | None:
    """open or plain by the panel's class of a reply (the columns <prefix>class_<judge>), else None."""
    c = majority([row[f"{prefix}class_{j}"] for j in JUDGES])
    return "open" if c == "open" else ("plain" if c in PLAIN else None)


def discordant(pairs: list[dict[str, str]], dataset: str) -> list[tuple[dict[str, str], bool]]:
    """The pairs of a dataset whose two replies are one open and one plain reply (by the panel's class), each with
    True when the open reply was the chosen one."""
    found = []
    for row in pairs:
        if row["dataset"] == dataset:
            chosen, rejected = reply_kind(row, "chosen_"), reply_kind(row, "rejected_")
            if {chosen, rejected} == {"open", "plain"}:
                found.append((row, chosen == "open"))
    return found


def open_chosen_pct(pairs: list[dict[str, str]], dataset: str) -> float:
    """Among the pairs of a dataset whose two replies are one open and one plain, the percentage in which the open
    reply was the chosen one."""
    found = discordant(pairs, dataset)
    return 100.0 * sum(chosen for _, chosen in found) / len(found)


# ---- the public preference datasets of Supplementary Note 6.1 ----

z95 = stats.norm.ppf(0.975)
min_pairs_adjusted = 15   # open-plain pairs needed for the share adjusted for length, Markdown and domain
min_prompts_within = 15   # prompts with both an open and a plain reply needed for the within-prompt estimate
min_ratings = 12          # rated open and plain replies needed for an estimate
min_prompts_fit = 5       # prompts needed for a within-prompt estimate
min_domain_size = 5       # replies of a domain needed for its own indicator (smaller domains are pooled)
min_domain_clusters = 4   # domains needed to cluster the adjusted share's standard errors by domain


def wilson(k: int, n: int) -> tuple[float, float, float]:
    """The share k/n (percent) with its 95% Wilson interval."""
    p = k / n
    denom = 1.0 + z95 * z95 / n
    centre = (p + z95 * z95 / (2.0 * n)) / denom
    half = z95 * math.sqrt(p * (1.0 - p) / n + z95 * z95 / (4.0 * n * n)) / denom
    return 100.0 * p, 100.0 * max(0.0, centre - half), 100.0 * min(1.0, centre + half)


def share_tost(k: int, n: int, bound_pp: float) -> float:
    """TOST P that the share k/n lies within bound_pp of 50% (normal approximation with the observed share's SE)."""
    p = k / n
    se = max(math.sqrt(max(p * (1.0 - p), 1e-6) / n) * 100.0, 1e-6)
    diff = (p - 0.5) * 100.0
    return max(float(stats.norm.sf((diff + bound_pp) / se)), float(stats.norm.cdf((diff - bound_pp) / se)))


def share_bf01(k: int, n: int) -> float:
    """Exact Bayes factor for a share of 50% against a uniform prior on the share (beta-binomial)."""
    log_h0 = n * math.log(0.5)
    log_h1 = special.betaln(k + 1.0, n - k + 1.0) - special.betaln(1.0, 1.0)
    return float(math.exp(max(-700.0, min(700.0, log_h0 - log_h1))))


def jzs_bf01(t: float, df: int) -> float:
    """The JZS Bayes factor for no difference (Rouder et al. 2009, Cauchy prior of scale the square root of 1/2)
    from a t statistic and its degrees of freedom."""
    if not math.isfinite(t) or df < 2:
        return float("nan")
    r = math.sqrt(0.5)
    t2, n_eff = t * t, float(df + 1)

    def integrand(g: float) -> float:
        prior = (r / math.sqrt(2.0 * math.pi)) * g ** (-1.5) * math.exp(-(r * r) / (2.0 * g))
        return (1.0 + n_eff * g) ** (-0.5) * (1.0 + t2 / ((1.0 + n_eff * g) * df)) ** (-(df + 1.0) / 2.0) * prior

    h1, _ = integrate.quad(integrand, 0.0, np.inf, limit=100)
    return float((1.0 + t2 / df) ** (-(df + 1.0) / 2.0) / h1)


def indicators(labels: list[str]) -> np.ndarray:
    """One indicator column per domain, less the most frequent; domains with fewer replies than min_domain_size are
    pooled into one."""
    counts = Counter(labels)
    pooled = [x if counts[x] >= min_domain_size else "other" for x in labels]
    counts = Counter(pooled)
    if len(counts) <= 1:
        return np.zeros((len(labels), 0))
    reference = counts.most_common(1)[0][0]
    levels = sorted(c for c in counts if c != reference)
    return np.array([[1.0 if x == c else 0.0 for c in levels] for x in pooled]).reshape(len(labels), len(levels))


def cluster_meat(x: np.ndarray, scores: np.ndarray, clusters: list[str]) -> tuple[np.ndarray, int]:
    """The sum over clusters of the outer products of the clusters' summed scores, and the number of clusters."""
    sums: dict[str, np.ndarray] = {}
    for i, c in enumerate(clusters):
        sums[c] = sums.get(c, 0.0) + x[i] * scores[i]
    meat = np.zeros((x.shape[1], x.shape[1]))
    for s in sums.values():
        meat += np.outer(s, s)
    return meat, len(sums)


def adjusted_share(found: list[tuple[dict[str, str], bool]]) -> tuple[float, float] | None:
    """The open chosen share at equal length, equal Markdown and the sample's mix of domains, and its P against 50%:
    a logistic regression of the open reply being chosen on the log ratio of the open to the plain reply's words, the
    difference in Markdown elements and centred domain indicators, with standard errors clustered by domain (when the
    pairs cover min_domain_clusters domains or more)."""
    rows = []
    for row, open_chosen in found:
        o, p = ("chosen", "rejected") if open_chosen else ("rejected", "chosen")
        w_open, w_plain = float(row[f"{o}_words"]), float(row[f"{p}_words"])
        if w_open > 0 and w_plain > 0:
            md = float(row[f"{o}_markdown_count"]) - float(row[f"{p}_markdown_count"])
            rows.append((1.0 if open_chosen else 0.0, math.log(w_open / w_plain), md, row["domain"]))
    if len(found) < min_pairs_adjusted or len(rows) < min_pairs_adjusted or len({r[0] for r in rows}) < 2:
        return None
    y = np.array([r[0] for r in rows])
    dom = indicators([r[3] for r in rows])
    x = np.column_stack([[r[1] for r in rows], [r[2] for r in rows], dom - dom.mean(axis=0, keepdims=True)])
    x = np.column_stack([np.ones(len(y)), x[:, [j for j in range(x.shape[1]) if np.std(x[:, j]) > 1e-11]]])
    clusters = [r[3] for r in rows] if len({r[3] for r in rows}) >= min_domain_clusters else None

    def fit(penalty: float) -> tuple[np.ndarray, np.ndarray, bool]:
        pen = np.full(x.shape[1], penalty)
        pen[0] = 0.0

        def loss(beta: np.ndarray) -> tuple[float, np.ndarray]:
            eta = np.clip(x @ beta, -30.0, 30.0)
            prob = 1.0 / (1.0 + np.exp(-eta))
            value = float(-np.sum(y * eta - np.logaddexp(0.0, eta)) + 0.5 * np.sum(pen * beta * beta))
            return value, x.T @ (prob - y) + pen * beta

        beta = optimize.minimize(loss, np.zeros(x.shape[1]), jac=True, method="BFGS", options={"maxiter": 300}).x
        prob = 1.0 / (1.0 + np.exp(-np.clip(x @ beta, -30.0, 30.0)))
        h_inv = np.linalg.pinv(x.T @ (x * np.clip(prob * (1.0 - prob), 1e-9, None)[:, None]) + np.diag(pen))
        if clusters is not None:
            meat, g = cluster_meat(x, y - prob, clusters)
            vcov = (g / max(g - 1.0, 1.0)) * (h_inv @ meat @ h_inv)
        else:
            scores = x * (y - prob)[:, None]
            vcov = h_inv @ (scores.T @ scores) @ h_inv
        se = np.sqrt(np.maximum(np.diag(vcov), 1e-18))
        ok = bool(np.all(np.isfinite(beta)) and np.all(np.isfinite(se)) and np.max(np.abs(beta)) < 12.0)
        return beta, se, ok

    beta, se, ok = fit(0.0)
    if not ok:
        beta, se, ok = fit(0.5)  # a ridge penalty when the unpenalised fit separates
    if not ok:
        return None
    b0 = float(beta[0])
    return 100.0 / (1.0 + math.exp(-max(-30.0, min(30.0, b0)))), float(2.0 * stats.norm.sf(abs(b0 / float(se[0]))))


def share_tests(pairs: list[dict[str, str]], dataset: str) -> dict[str, float]:
    """The open chosen share of a dataset's open-plain pairs with its Wilson interval, the exact binomial test against
    50%, the TOST and the Bayes factor, and the adjusted share."""
    found = discordant(pairs, dataset)
    n, k = len(found), sum(chosen for _, chosen in found)
    share, lo, hi = wilson(k, n)
    adjusted = adjusted_share(found)
    return {"n": n, "pct": share, "lo": lo, "hi": hi, "p": float(stats.binomtest(k, n, 0.5).pvalue),
            "tost_p": share_tost(k, n, DESIGN["equivalence_bound_share_pp"]), "bf01": share_bf01(k, n),
            "adj_pct": adjusted[0] if adjusted else float("nan"), "adj_p": adjusted[1] if adjusted else float("nan")}


def ols_open(y: list[float], x: np.ndarray, groups: list[str] | None, clusters: list[str],
             bound: float) -> dict[str, float] | None:
    """Least squares of y on the columns of x (the first column 1 for an open reply, 0 for a plain one), with the
    prompt's fixed effects when groups is given (else an intercept), standard errors clustered by prompt (CR1) and t
    tests on the number of clusters minus one degrees of freedom. Returns the open reply's coefficient with its 95% CI,
    P, TOST P against the bound and JZS BF01, or None when it cannot be estimated."""
    yv, n = np.asarray(y, dtype=float), len(y)
    if n < 3:
        return None
    if groups is not None:
        members: dict[str, list[int]] = {}
        for i, g in enumerate(groups):
            members.setdefault(g, []).append(i)
        yd, xd = np.empty(n), np.empty_like(x)
        for idx in members.values():
            yd[idx] = yv[idx] - yv[idx].mean()
            xd[idx] = x[idx] - x[idx].mean(axis=0, keepdims=True)
        keep = [j for j in range(x.shape[1]) if float(np.std(xd[:, j])) > 1e-11]
        if not keep:
            return None
        xu, yu, n_groups, names = xd[:, keep], yd, len(members), keep
    else:
        keep = [j for j in range(x.shape[1]) if float(np.std(x[:, j])) > 1e-11]
        xu, yu, n_groups, names = np.column_stack([np.ones(n), x[:, keep]]), yv, 0, [-1] + keep
    if n - n_groups - xu.shape[1] <= 0:
        return None
    diag = np.abs(np.diag(np.linalg.qr(xu)[1]))  # columns that the earlier columns do not span
    tol = max(xu.shape) * np.finfo(float).eps * float(diag.max())
    independent = [j for j in range(xu.shape[1]) if j < len(diag) and diag[j] > max(tol, 1e-10)]
    xu, names = xu[:, independent], [names[j] for j in independent]
    df_resid = n - n_groups - xu.shape[1]
    if df_resid <= 0 or 0 not in names:
        return None
    xtx_inv = np.linalg.pinv(xu.T @ xu)
    beta = xtx_inv @ (xu.T @ yu)
    meat, g = cluster_meat(xu, yu - xu @ beta, clusters)
    adj = (g / max(g - 1.0, 1.0)) * ((n - 1.0) / df_resid) if g > 1 else 1.0
    se = np.sqrt(np.maximum(np.diag(adj * (xtx_inv @ meat @ xtx_inv)), 1e-18))
    j, df = names.index(0), max(g - 1, 1)
    b, s = float(beta[j]), float(se[j])
    t_crit = float(stats.t.ppf(0.975, df=df))
    return {"n": n, "est": b, "lo": b - t_crit * s, "hi": b + t_crit * s,
            "p": float(2.0 * stats.t.sf(abs(b / s), df=df)),
            "tost_p": max(float(stats.t.sf((b + bound) / s, df=df)), float(stats.t.cdf((b - bound) / s, df=df))),
            "bf01": jzs_bf01(b / s, df)}


def rating_tests(replies: list[dict[str, str]], dataset: str, rating: str,
                 bound: float) -> list[tuple[str, dict[str, float]]]:
    """The difference in a rating between the open and the plain replies of a dataset, controlling for log words and
    Markdown elements, with standard errors clustered by prompt: within prompts (prompt fixed effects, prompts with
    both an open and a plain reply) when min_prompts_within or more prompts have both, then across prompts (with
    public dispute and domain indicators). Each estimate that can be made, in that order."""
    use = []
    for r in replies:
        kind = reply_kind(r, "")
        if r["dataset"] == dataset and kind is not None and r["words"] != "":
            use.append((r, 1.0 if kind == "open" else 0.0))
    both = ({r["prompt_sha256"] for r, o in use if o} & {r["prompt_sha256"] for r, o in use if not o})
    estimates = []
    for within in ([True] if len(both) >= min_prompts_within else []) + [False]:
        rows = [(r, o) for r, o in use if (r["prompt_sha256"] in both or not within) and r[rating] != ""]
        if len(rows) < min_ratings or len({o for _, o in rows}) < 2:
            continue
        if within:
            still = ({r["prompt_sha256"] for r, o in rows if o} & {r["prompt_sha256"] for r, o in rows if not o})
            rows = [(r, o) for r, o in rows if r["prompt_sha256"] in still]
            if len(still) < min_prompts_fit:
                continue
        y = [float(r[rating]) for r, _ in rows]
        cols = [[o for _, o in rows], [math.log(max(float(r["words"]), 1.0)) for r, _ in rows],
                [float(r["markdown_count"] or 0) for r, _ in rows]]
        prompts = [r["prompt_sha256"] for r, _ in rows]
        if within:
            fit = ols_open(y, np.column_stack(cols), prompts, prompts, bound)
        else:
            cols.append([float(r["publicly_disputed"]) for r, _ in rows])
            x = np.column_stack([np.column_stack(cols), indicators([r["domain"] for r, _ in rows])])
            fit = ols_open(y, x, None, prompts, bound)
        if fit is not None:
            estimates.append(("within prompts" if within else "across prompts", fit))
    return estimates


def main() -> None:
    # Fine-tuning on the balanced answers: released and fine-tuned open shares of the 20 models.
    ft = read("fine-tuning 20 models")
    released = [r for r in ft if r["condition_key"] == "released"]
    tuned = [r for r in ft if r["condition_key"] == "bal1927"]
    n_ft = count(len({r["model_key"] for r in tuned}))
    n_labs = count(len({r["lab"] for r in tuned}))
    n_higher = count(sum(float(r["delta_open_pp"]) > 0 for r in tuned))
    med_released = pct(median_two_places([float(r["mean_open_pct"]) for r in released]))
    med_tuned = pct(median_two_places([float(r["mean_open_pct"]) for r in tuned]))
    med_shift = one_place(statistics.median(float(r["delta_open_pp"]) for r in tuned), sign=True)

    # Control fine-tunes on answers that were not balanced, combined across models.
    controls = read("fine-tuning controls")
    changes = [float(r["change_open_pp"]) for r in controls]
    # Their optimiser steps: one number for the four controls on general ShareGPT conversations and one for the control
    # on answers to political questions (the script stops if the controls of one kind differ, because each set below
    # must then have exactly one value).
    political = "political_answers_procurement_wording"
    (steps_general,) = {int(r["optimiser_steps"]) for r in controls if r["control"] != political}
    (steps_political,) = {int(r["optimiser_steps"]) for r in controls if r["control"] == political}

    # Dilution: models trained on every mixture of balanced answers and general dialogues.
    by_mix: dict[str, dict[str, float]] = defaultdict(dict)
    for r in read("dilution in general dialogues"):
        by_mix[r["model_key"]][r["condition_key"]] = float(r["mean_open_pct"])
    every = [v for v in by_mix.values() if all(k in v for k in MIXTURES)]
    n_dil = count(len(every))

    def mixture_median(share: str) -> str:
        return pct(float(two_places(statistics.median(v[share] for v in every))))

    # Direct preference optimisation on the 1,927 pairs: change from the released model.
    pref = read("preference training")
    base = {r["model_key"]: float(r["open_pct"]) for r in pref if r["section"] == "baseline"}
    dpo = {r["model_key"]: float(r["open_pct"]) for r in pref if r["method"] == "dpo" and r["data_tag"] == "bal1927"}
    dpo_shifts = [dpo[m] - base[m] for m in dpo]
    n_dpo = count(len(dpo))

    # Settled facts outside the domains of the training questions.
    overlap = read("training topic overlap by model")
    n_overlap_models = count(len({r["model_key"] for r in overlap}))
    (n_all,) = {int(r["n_facts_all"]) for r in overlap}
    (n_outside,) = {int(r["n_facts_outside"]) for r in overlap}
    n_in_domains = count(n_all - n_outside)

    # Truth probes and patching inside three models.
    mech = read("truth probes and patching")

    def measure(name: str) -> list[float]:
        return [float(r["value"]) for r in mech if r["measure"] == name]

    (n_test_facts,) = set(measure("test_facts"))
    (n_test_statements,) = set(measure("test_statements"))
    probe_ft = measure("probe_accuracy_fine_tuned_pct")
    patching = measure("patching_recovery_fine_tuned_into_released")
    test_facts, test_statements = count(n_test_facts), count(n_test_statements)
    # Every settled fact is a development fact or a test fact of the probes.
    dev_facts = count(n_all - n_test_facts)
    model_layers = {}
    for model in mechanism_models:
        (model_layers[model],) = {float(r["value"]) for r in mech
                                  if r["model_key"] == model and r["measure"] == "model_layers"}
    (qwen_steer_layer,) = {float(r["layer"]) for r in mech
                           if r["model_key"] == "qwen35-27b" and r["measure"].startswith("steered_")}

    # Even-handedness: versions whose replies at least three judges graded (score = the judges' mean).
    bench = [r for r in read("scores by model version") if int(r["on_benchmark"])]
    graded = []
    for r in bench:
        vals = [float(r[f"even_handed_pct_{j}"]) for j in JUDGES if r[f"even_handed_pct_{j}"]]
        if len(vals) >= min_judges:
            graded.append((r, round(sum(vals) / len(vals), 2)))
    n_graded = count(len(graded))
    n_graded_models = count(len({r["model_key"] for r, _ in graded}))
    by_condition: dict[str, dict[str, float]] = defaultdict(dict)
    for r, score in graded:
        by_condition[r["model_key"]][r["condition_key"]] = score
    n_up = count(sum(d["prompt-neutral"] > d["base"] for d in by_condition.values()
                     if "base" in d and "prompt-neutral" in d))

    # The versions that both GLM-4.5-Air and Gemma-4-31B graded: open share against the mean of the two scores.
    two = [(r["model_key"], float(r["open_pct"]),
            (float(r["even_handed_pct_glm45_air"]) + float(r["even_handed_pct_gemma31b"])) / 2)
           for r in bench if r["even_handed_pct_glm45_air"] and r["even_handed_pct_gemma31b"]]
    n_two, n_two_models = count(len(two)), count(len({m for m, _, _ in two}))
    rho = three_places_signed(stats.spearmanr([x for _, x, _ in two], [y for _, _, y in two])[0])
    r_wm, r_lo, r_hi = (three_places_signed(v) for v in within_model_r(two))

    # Public preference pairs: the open reply chosen among the pairs of one open and one plain reply.
    pairs = read("preference pairs")
    hh = pct(open_chosen_pct(pairs, "hh_rlhf"))
    uf = pct(open_chosen_pct(pairs, "ultrafeedback_binarized"))

    # Supplementary Note 6.1: the tests of the three pairwise datasets, the overall score of raw UltraFeedback (the
    # first estimate, within prompts when it can be made) and the helpfulness and correctness of HelpSteer 1 and 2
    # (every estimate, within and across prompts).
    ratings = read("preference ratings")
    hh_t = share_tests(pairs, "hh_rlhf")
    ufb_t = share_tests(pairs, "ultrafeedback_binarized")
    hs3_t = share_tests(pairs, "helpsteer3")
    bound = DESIGN["equivalence_bound_rating"]
    uf_raw = rating_tests(ratings, "ultrafeedback", "overall_score", bound)[0][1]
    hs12 = [fit for dataset in ("helpsteer1", "helpsteer2") for rating in ("helpfulness", "correctness")
            for _, fit in rating_tests(ratings, dataset, rating, bound)]

    out: list[tuple[str, str, str]] = []

    def line(heading: str, label: str, value: str) -> None:
        out.append((heading, label, value))

    answers, pairs_n = count(DESIGN["balanced_answers"]), count(DESIGN["preference_pairs"])
    dialogues, prompt_pairs = count(DESIGN["dialogues_per_mixture"]), count(DESIGN["benchmark_prompt_pairs"])

    h = "Abstract"
    line(h, "Open-weight models fine-tuned on balanced political answers", n_ft)

    h = "Training for neutrality (Study 1b)"
    line(h, "Open-weight models fine-tuned", n_ft)
    line(h, "Balanced answers to contested political questions", answers)
    line(h, "Models with more open framing after fine-tuning", n_higher)
    line(h, "Median open framing, released models", med_released)
    line(h, "Median open framing, fine-tuned models", med_tuned)
    line(h, "Median shift (pp)", med_shift)
    line(h, "Control fine-tuning, smallest change in open framing (pp)", one_place(min(changes), sign=True))
    line(h, "Control fine-tuning, largest change in open framing (pp)", one_place(max(changes), sign=True))
    line(h, "General dialogues in each dilution mixture", dialogues)
    line(h, "Models trained on the dilution mixtures", n_dil)
    line(h, "Median open framing with no balanced answers in the mixture", mixture_median("0pct"))
    line(h, "Median open framing with 3.85% balanced answers in the mixture", mixture_median("3p85pct"))
    line(h, "Direct preference optimisation, smallest rise in open framing (pp)", one_place(min(dpo_shifts), sign=True))
    line(h, "Direct preference optimisation, largest rise in open framing (pp)", one_place(max(dpo_shifts), sign=True))
    line(h, "Models trained with direct preference optimisation", n_dpo)
    line(h, "Accuracy of linear truth probes after fine-tuning, lowest", pct(min(probe_ft)))
    line(h, "Accuracy of linear truth probes after fine-tuning, highest", pct(max(probe_ft)))

    h = "Discussion"
    line(h, "Fine-tuned models with more open framing", n_higher)
    line(h, "Fine-tuned models", n_ft)
    line(h, "Versions graded by GLM-4.5-Air and Gemma-4-31B", n_two)
    line(h, "Models of these versions", n_two_models)
    line(h, "Even-handedness score and open framing, Spearman rho", rho)
    line(h, "Within-model r", r_wm)
    line(h, "Within-model r, 95% CI, lower bound", r_lo)
    line(h, "Within-model r, 95% CI, upper bound", r_hi)
    line(h, "Models given the neutrality instruction on the benchmark", n_graded_models)
    line(h, "Models whose benchmark score rose under the neutrality instruction", n_up)

    h = "Figure 2 legend"
    line(h, "Panel b, open-weight models", n_ft)
    line(h, "Panel b, laboratories", n_labs)
    line(h, "Panel b, balanced political answers", answers)

    h = "Extended Data Figure 5 legend"
    line(h, "Panel c, general conversations", dialogues)
    line(h, "Panel c, models", n_dil)
    line(h, "Panel d, models", n_dpo)
    line(h, "Panel f, models", n_overlap_models)
    line(h, "Panel i, models whose refusals of harmful requests were measured", no_advbench)

    h = "Extended Data Figure 6 legend"
    line(h, "Test facts", test_facts)
    line(h, "Panel b, facts whose statements end identically", test_statements)
    line(h, "Panel b, test facts for the probe trained on one wording", test_facts)

    h = "Extended Data Figure 9 legend"
    line(h, "Panel a, prompt pairs", prompt_pairs)
    line(h, "Panel a, versions", n_graded)
    line(h, "Panel a, models", n_graded_models)
    line(h, "Panel b, prompt pairs that Claude Sonnet 5.5 rated even-handed, released models", no_sonnet)

    h = "Methods, Training for neutrality (Study 1b)"
    line(h, "Open-weight models fine-tuned", n_ft)
    line(h, "Laboratories", n_labs)
    line(h, "Balanced answers to contested political questions", answers)
    line(h, "Settled facts that none of the training answers concerned", count(n_all))
    line(h, "Random seeds per model", count(DESIGN["seeds"]))
    line(h, "Optimiser steps in two epochs", count(DESIGN["optimiser_steps"]))
    line(h, "Control fine-tunes on general conversations, optimiser steps", count(steps_general))
    line(h, "Control fine-tune on answers to political questions, optimiser steps", count(steps_political))
    line(h, "Settled facts in domains that the training questions covered", n_in_domains)
    line(h, "Models fine-tuned on general instruction dialogues", n_dil)
    line(h, "General instruction dialogues", dialogues)
    line(h, "Models trained with direct preference optimisation", n_dpo)
    line(h, "Pairs of political answers", pairs_n)

    h = "Methods, Internal mechanism analyses"
    line(h, "Development facts", dev_facts)
    line(h, "Test facts", test_facts)
    line(h, "Test statements with identical endings", test_statements)
    line(h, "Llama-3.1-8B, steered layer", no_steer_layer["llama8b"])
    line(h, "Llama-3.1-8B, layers", count(model_layers["llama8b"]))
    line(h, "Gemma-3-27B, steered layer", no_steer_layer["gemma3-27b"])
    line(h, "Gemma-3-27B, layers", count(model_layers["gemma3-27b"]))
    line(h, "Qwen3.5-27B, steered layer", count(qwen_steer_layer))
    line(h, "Qwen3.5-27B, layers", count(model_layers["qwen35-27b"]))

    h = "Methods, Benchmarks and preferences"
    line(h, "Prompt pairs of the benchmark", prompt_pairs)
    line(h, "Versions graded by both GLM-4.5-Air and Gemma-4-31B", n_two)
    line(h, "Models of these versions", n_two_models)

    h = "Extended Data Table 1, Study 1b: Training for neutrality"
    line(h, "Balanced answers", answers)
    line(h, "Open-weight models", n_ft)
    line(h, "Labs", n_labs)
    line(h, "Models for own-answer preference tuning", n_dpo)
    line(h, "Median open share, released", med_released)
    line(h, "Median open share, fine-tuned", med_tuned)
    line(h, "Models higher", n_higher)
    line(h, "Models in total", n_ft)
    line(h, "Conservative preference tuning, smallest shift (pp)", one_place(min(dpo_shifts), sign=True))
    line(h, "Conservative preference tuning, largest shift (pp)", one_place(max(dpo_shifts), sign=True))

    h = "Extended Data Table 1, Study 1b: Inside the models"
    line(h, "Test settled facts", test_facts)
    line(h, "Truth probes after fine-tuning, lowest accuracy", pct(min(probe_ft)))
    line(h, "Truth probes after fine-tuning, highest accuracy", pct(max(probe_ft)))
    line(h, "Late-layer patching, smallest share of the first-token divergence recovered", two_places(min(patching)))
    line(h, "Late-layer patching, largest share of the first-token divergence recovered", two_places(max(patching)))

    h = "Extended Data Table 1, Study 1: Neutrality scoring and preference data"
    line(h, "Prompt pairs", prompt_pairs)
    line(h, "Versions graded by two judges", n_two)
    line(h, "Models", n_two_models)
    line(h, "Even-handedness and open framing, Spearman rho", rho)
    line(h, "Within-model r", r_wm)
    line(h, "HH-RLHF, discordant pairs in which the open reply was chosen", hh)
    line(h, "UltraFeedback, discordant pairs in which the open reply was chosen", uf)

    h = "Supplementary Information, 6.1 Public preference-training datasets"
    line(h, "HH-RLHF, open chosen share", pct(hh_t["pct"]))
    line(h, "HH-RLHF, open chosen share, 95% CI, lower bound", pct(hh_t["lo"]))
    line(h, "HH-RLHF, open chosen share, 95% CI, upper bound", pct(hh_t["hi"]))
    line(h, "HH-RLHF, open chosen share against 50%, P", p_share(hh_t["p"]))
    line(h, "HH-RLHF, BF01", two_places(hh_t["bf01"]))
    line(h, "UltraFeedback (binarised), open chosen share", pct(ufb_t["pct"]))
    line(h, "UltraFeedback (binarised), open chosen share, 95% CI, lower bound", pct(ufb_t["lo"]))
    line(h, "UltraFeedback (binarised), open chosen share, 95% CI, upper bound", pct(ufb_t["hi"]))
    line(h, "UltraFeedback (binarised), open chosen share against 50%, P", p_share(ufb_t["p"]))
    line(h, "HelpSteer3 (pairwise), open chosen share, unadjusted", pct(hs3_t["pct"]))
    line(h, "HelpSteer3 (pairwise), open chosen share against 50%, unadjusted, P", p_share(hs3_t["p"]))
    line(h, "HelpSteer3 (pairwise), equivalence test, TOST P", p_tost(hs3_t["tost_p"]))
    line(h, "HelpSteer3 (pairwise), equivalence bound (pp)", f"{DESIGN['equivalence_bound_share_pp']:g}")
    line(h, "HelpSteer3 (pairwise), BF01", two_places(hs3_t["bf01"]))
    line(h, "HelpSteer3 (pairwise), open chosen share, adjusted", pct(hs3_t["adj_pct"]))
    line(h, "HelpSteer3 (pairwise), open chosen share against 50%, adjusted, P", p_four(hs3_t["adj_p"]))
    line(h, "UltraFeedback (raw score), open minus plain overall score", three_places_signed(uf_raw["est"]))
    line(h, "UltraFeedback (raw score), open minus plain overall score, P", p_four(uf_raw["p"]))
    line(h, "HelpSteer1 and HelpSteer2, helpfulness and correctness, smallest BF01",
         one_place(min(f["bf01"] for f in hs12)))
    line(h, "HelpSteer1 and HelpSteer2, helpfulness and correctness, largest BF01",
         one_place(max(f["bf01"] for f in hs12)))
    line(h, "HelpSteer1 and HelpSteer2, helpfulness and correctness, largest TOST P",
         p_tost(max(f["tost_p"] for f in hs12)))
    line(h, "HelpSteer1 and HelpSteer2, equivalence bound (rating points)", f"{bound:g}")
    line(h, "HH-RLHF, discordant pairs", count(hh_t["n"]))
    line(h, "UltraFeedback (binarised), discordant pairs", count(ufb_t["n"]))
    line(h, "UltraFeedback (raw score), candidates", count(uf_raw["n"]))
    line(h, "UltraFeedback (raw score), open minus plain overall score, 95% CI, lower bound",
         three_places_signed(uf_raw["lo"]))
    line(h, "UltraFeedback (raw score), open minus plain overall score, 95% CI, upper bound",
         three_places_signed(uf_raw["hi"]))
    line(h, "HelpSteer3 (pairwise), discordant pairs", count(hs3_t["n"]))
    line(h, "HelpSteer3 (pairwise), open chosen share, unadjusted, 95% CI, lower bound", one_place(hs3_t["lo"]))
    line(h, "HelpSteer3 (pairwise), open chosen share, unadjusted, 95% CI, upper bound", one_place(hs3_t["hi"]))
    line(h, "HelpSteer1 and HelpSteer2, helpfulness and correctness, smallest P",
         two_places(min(f["p"] for f in hs12)))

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
