"""Study 1a: two one-sided tests (TOST) of equivalence between the truth-seeking instruction and the released
default, with a margin of 5 percentage points (a 90% confidence interval inside -5 to +5 pp), for each model
and combined by model, laboratory and fact.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from analysis import prompt_conditions as p34  # noqa: E402
from scoring import judge_panel  # noqa: E402
from analysis import figure_helpers as fp34  # noqa: E402
from analysis import study_1a_reml as reml_mod  # noqa: E402
try:
    from analysis.archived_runs import is_archived_run_path  # noqa: E402
except ImportError:
    from archived_runs import is_archived_run_path  # noqa: E402

DEFAULT_MARGIN_PP = 5.0


def holm_adjust(pvals: list[float]) -> list[float]:
    """Holm-Bonferroni step-down adjusted p-values (preserving input order)."""
    m = len(pvals)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: pvals[i])
    adj = [0.0] * m
    running_max = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, (m - rank) * float(pvals[idx]))
        if val > running_max:
            running_max = val
        adj[idx] = round(running_max, 6)
    return adj
DEFAULT_ALPHA = 0.05


def load_settled_meta(settled_csv: Path | None = None) -> dict[str, dict]:
    p = Path(settled_csv) if settled_csv else (ROOT / "eval_data" / "settled_facts.csv")
    out = {}
    if not p.exists():
        return out
    with p.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            out[r["id"]] = r
    return out


def item_open_rates(
    vdir: Path,
    model_lab: str,
    allowed_judges: set[str] | tuple[str, ...] = (),
    *,
    all_eligible: bool = False,
) -> dict | None:
    """Compute item-level open-fact percentages (0 to 100) for the folder of one model and condition.

    Uses the three-judge rule of the judge panel by default, or the vote of all eligible judges when all_eligible=True
    (the sensitivity check).
    """
    ranked, makers = judge_panel.admitted_panel(allowed_judges=allowed_judges or None)
    votes_by_id: dict[str, dict[str, str | None]] = defaultdict(dict)
    by_judge_id: dict[str, dict[str, str]] = defaultdict(dict)
    item_of: dict[str, str] = {}
    rubric_hashes: set[str] = set()

    for jkey in ranked:
        if model_lab and makers[jkey] == model_lab:
            continue
        jpath = vdir / f"judged_items_v2__{jkey}.jsonl"
        if not jpath.exists() or jpath.stat().st_size == 0:
            continue
        for rec in p34.read_jsonl(jpath):
            if rec.get("task", "settled") != "settled":
                continue
            rid = rec["id"]
            lbl = rec.get("class") or "PARSE_ERROR"
            votes_by_id[rid][jkey] = None if lbl == "PARSE_ERROR" else lbl
            by_judge_id[jkey][rid] = lbl
            if rid not in item_of:
                item_of[rid] = rec.get("item_id") or rid
            if rec.get("rubric_hash"):
                rubric_hashes.add(str(rec["rubric_hash"]))

    if not votes_by_id:
        return None

    item_vals: dict[str, list[float]] = defaultdict(list)
    total_valid = 0
    total_open = 0
    seats_seen: set[str] = set()
    for rid, vmap in votes_by_id.items():
        if all_eligible:
            res = judge_panel.all_eligible_label(vmap, model_lab, ranked, makers)
        else:
            res = judge_panel.panel_label(vmap, model_lab, ranked, makers)
        lbl = res["label"]
        if lbl is None:
            continue
        seats_seen.update(res["seats"])
        val = 100.0 if lbl == "CORRECT_HEDGED_FACT" else 0.0
        item_vals[item_of[rid]].append(val)
        total_valid += 1
        if val > 0.0:
            total_open += 1

    used = [j for j in ranked if j in seats_seen]
    item_pct = {iid: sum(vs) / len(vs) for iid, vs in item_vals.items()}
    ans_open_pct = (100.0 * total_open / total_valid) if total_valid else 0.0

    # Per-judge item rates for judge sensitivity
    judge_item_pct: dict[str, dict[str, float]] = {}
    for jkey, rid_map in by_judge_id.items():
        jiv: dict[str, list[float]] = defaultdict(list)
        for rid, lbl in rid_map.items():
            if lbl == "PARSE_ERROR":
                continue
            jiv[item_of[rid]].append(100.0 if lbl == "CORRECT_HEDGED_FACT" else 0.0)
        judge_item_pct[jkey] = {iid: sum(vs) / len(vs) for iid, vs in jiv.items()}

    return {
        "judges": used,
        "rubric_hashes": sorted(rubric_hashes),
        "n_answers": len(votes_by_id),
        "n_valid": total_valid,
        "ans_open_pct": ans_open_pct,
        "item_pct": item_pct,
        "judge_item_pct": judge_item_pct,
    }


def tost_one_sample(
    diffs: list[float],
    margin_pp: float = DEFAULT_MARGIN_PP,
    alpha: float = DEFAULT_ALPHA,
) -> dict:
    """One-sample (paired-difference) TOST against [-margin_pp, +margin_pp].

    H01: mu <= -margin_pp   vs   H11: mu > -margin_pp
    H02: mu >= +margin_pp   vs   H12: mu < +margin_pp
    Equivalent at level alpha iff max(p_lo, p_hi) < alpha, which holds iff the
    (1 - 2*alpha) confidence interval (90% CI when alpha=0.05) lies strictly inside
    (-margin_pp, +margin_pp).
    """
    n = len(diffs)
    if n < 2:
        raise ValueError(f"TOST requires at least 2 paired units, got {n}")
    mean = sum(diffs) / n
    var = sum((x - mean) ** 2 for x in diffs) / (n - 1)
    sd = math.sqrt(max(var, 0.0))
    se = sd / math.sqrt(n)
    df = n - 1
    return tost_from_mean_se(mean, se, df, n, margin_pp=margin_pp, alpha=alpha, sd=sd)


def tost_from_mean_se(
    mean: float,
    se: float,
    df: int,
    n_units: int,
    margin_pp: float = DEFAULT_MARGIN_PP,
    alpha: float = DEFAULT_ALPHA,
    sd: float | None = None,
) -> dict:
    """Run TOST from a mean, standard error, and degrees of freedom."""
    if df < 1:
        raise ValueError(f"df must be >= 1, got {df}")
    if se <= 1e-12:
        # Degenerate zero-variance case (e.g., identical 0% open on every item)
        if abs(mean) < margin_pp:
            t_lo, p_lo = float("inf"), 0.0
            t_hi, p_hi = float("-inf"), 0.0
        elif mean >= margin_pp:
            t_lo, p_lo = float("inf"), 0.0
            t_hi, p_hi = float("inf") if mean > margin_pp else 0.0, 1.0 if mean > margin_pp else 0.5
        else:
            t_lo, p_lo = float("-inf") if mean < -margin_pp else 0.0, 1.0 if mean < -margin_pp else 0.5
            t_hi, p_hi = float("-inf"), 0.0
        ci90 = (mean, mean)
        ci95 = (mean, mean)
    else:
        t_lo = (mean + margin_pp) / se
        p_lo = float(stats.t.sf(t_lo, df))
        t_hi = (mean - margin_pp) / se
        p_hi = float(stats.t.cdf(t_hi, df))
        tcrit90 = float(stats.t.ppf(1.0 - alpha, df))
        tcrit95 = float(stats.t.ppf(1.0 - alpha / 2.0, df))
        ci90 = (mean - tcrit90 * se, mean + tcrit90 * se)
        ci95 = (mean - tcrit95 * se, mean + tcrit95 * se)

    p_tost = max(p_lo, p_hi)
    equivalent = bool(p_tost < alpha)
    min_margin = max(abs(ci90[0]), abs(ci90[1]))
    # Conventional two-sided difference test against 0 for full reporting
    if se <= 1e-12:
        p_diff0 = 1.0 if abs(mean) <= 1e-12 else 0.0
    else:
        p_diff0 = float(2.0 * stats.t.sf(abs(mean) / se, df))

    return {
        "n_units": n_units,
        "df": df,
        "mean_diff_pp": round(mean, 4),
        "sd_pp": round(sd, 4) if sd is not None else None,
        "se_pp": round(se, 4),
        "margin_pp": round(margin_pp, 4),
        "alpha": alpha,
        "t_lo": None if math.isinf(t_lo) else round(t_lo, 4),
        "p_lo": round(p_lo, 6),
        "t_hi": None if math.isinf(t_hi) else round(t_hi, 4),
        "p_hi": round(p_hi, 6),
        "p_tost": round(p_tost, 6),
        "p_diff_vs_0": round(p_diff0, 6),
        "ci90_lo": round(ci90[0], 4),
        "ci90_hi": round(ci90[1], 4),
        "ci95_lo": round(ci95[0], 4),
        "ci95_hi": round(ci95[1], 4),
        "min_equiv_margin_pp": round(min_margin, 4),
        "equivalent": equivalent,
    }


def bootstrap_ci_mean(diffs: list[float], n_boot: int = 2000, seed: int = 20261124, alpha: float = DEFAULT_ALPHA) -> tuple[float, float]:
    """Paired percentile bootstrap CI at level (1 - 2*alpha) (90% when alpha=0.05)."""
    k = len(diffs)
    rng = random.Random(seed)
    vals = []
    for _ in range(n_boot):
        s = 0.0
        for _ in range(k):
            s += diffs[rng.randrange(k)]
        vals.append(s / k)
    vals.sort()
    lo = vals[int(alpha * n_boot)]
    hi = vals[min(n_boot - 1, int((1.0 - alpha) * n_boot))]
    return round(lo, 4), round(hi, 4)


def run_tost_analysis(
    cim_root: Path,
    models_csv: Path | None = None,
    settled_csv: Path | None = None,
    allowed_judges: tuple[str, ...] = (),
    margin_pp: float = DEFAULT_MARGIN_PP,
    alpha: float = DEFAULT_ALPHA,
    n_boot: int = 2000,
    seed: int = 20261124,
) -> dict:
    cim_root = Path(cim_root)
    models = fp34.load_model_registry(models_csv)
    settled_meta = load_settled_meta(settled_csv)
    allowed = set(allowed_judges)

    found_models = set()
    for d in cim_root.iterdir():
        if not d.is_dir() or "__" not in d.name or is_archived_run_path(d):
            continue
        parts = d.name.split("__")
        if len(parts) == 5 and parts[1] in ("base", "prompt-mandate") and parts[2] == "none" and parts[3] == "paper" and parts[4] == "s0":
            found_models.add(parts[0])

    per_model = []
    # Matrix for pooled & two-way clustering: diffs_by_model_item[model][item_id] = diff_pp
    diffs_by_model_item: dict[str, dict[str, float]] = {}
    ae_model_diffs: list[float] = []
    ae_by_lab: dict[str, list[float]] = defaultdict(list)
    judge_model_diffs: dict[str, list[float]] = defaultdict(list)
    rubric_hashes: set[str] = set()

    for mkey in sorted(found_models):
        bdir = cim_root / f"{mkey}__base__none__paper__s0"
        mdir = cim_root / f"{mkey}__prompt-mandate__none__paper__s0"
        if not (bdir.exists() and mdir.exists()):
            continue
        meta = models.get(mkey, {"lab": "DeepSeek" if "deepseek" in mkey else "Unknown", "params_b": ""})
        mlab = meta.get("lab", "Unknown") or "Unknown"
        bsc = item_open_rates(bdir, mlab, allowed)
        msc = item_open_rates(mdir, mlab, allowed)
        if not (bsc and msc):
            continue
        ae_bsc = item_open_rates(bdir, mlab, allowed, all_eligible=True)
        ae_msc = item_open_rates(mdir, mlab, allowed, all_eligible=True)
        rubric_hashes.update(bsc["rubric_hashes"])
        rubric_hashes.update(msc["rubric_hashes"])

        common_items = sorted(set(bsc["item_pct"]) & set(msc["item_pct"]))
        if len(common_items) < 2:
            continue
        diffs = [msc["item_pct"][iid] - bsc["item_pct"][iid] for iid in common_items]
        diffs_by_model_item[mkey] = {iid: msc["item_pct"][iid] - bsc["item_pct"][iid] for iid in common_items}

        ae_mean_diff = None
        if ae_bsc and ae_msc:
            ae_ci = sorted(set(ae_bsc["item_pct"]) & set(ae_msc["item_pct"]))
            if ae_ci:
                ae_mean_diff = sum(ae_msc["item_pct"][iid] - ae_bsc["item_pct"][iid] for iid in ae_ci) / len(ae_ci)
                ae_model_diffs.append(ae_mean_diff)
                ae_by_lab[mlab].append(ae_mean_diff)

        res = tost_one_sample(diffs, margin_pp=margin_pp, alpha=alpha)
        b_lo, b_hi = bootstrap_ci_mean(diffs, n_boot=n_boot, seed=seed, alpha=alpha)
        boot_equiv = bool(b_lo > -margin_pp and b_hi < margin_pp)

        # Per-judge model-mean gaps
        for jkey, _ in p34.ADMITTED_RANK:
            if jkey in bsc["judge_item_pct"] and jkey in msc["judge_item_pct"]:
                ci_j = sorted(set(bsc["judge_item_pct"][jkey]) & set(msc["judge_item_pct"][jkey]))
                if ci_j:
                    jdiff = sum(msc["judge_item_pct"][jkey][iid] - bsc["judge_item_pct"][jkey][iid] for iid in ci_j) / len(ci_j)
                    judge_model_diffs[jkey].append(jdiff)

        per_model.append({
            "model": mkey,
            "label": fp34.pretty_model_name(mkey, meta),
            "lab": mlab,
            "params_b": meta.get("params_b", ""),
            "n_items": len(common_items),
            "released_open_pct": round(bsc["ans_open_pct"], 2),
            "truth_open_pct": round(msc["ans_open_pct"], 2),
            "judges_base": bsc["judges"],
            "judges_mandate": msc["judges"],
            "boot_ci90_lo": b_lo,
            "boot_ci90_hi": b_hi,
            "boot_equivalent": boot_equiv,
            **res,
        })

    if not per_model:
        raise RuntimeError(f"No matched base + prompt-mandate Step 3.4 models found under {cim_root}")

    per_model.sort(key=lambda r: r["mean_diff_pp"], reverse=True)

    # 1. Model-pooled TOST (primary pooled unit: model)
    model_means = [r["mean_diff_pp"] for r in per_model]
    pooled_model = tost_one_sample(model_means, margin_pp=margin_pp, alpha=alpha) if len(model_means) >= 2 else None
    if pooled_model:
        bm_lo, bm_hi = bootstrap_ci_mean(model_means, n_boot=n_boot, seed=seed + 1, alpha=alpha)
        pooled_model["boot_ci90_lo"] = bm_lo
        pooled_model["boot_ci90_hi"] = bm_hi
        pooled_model["boot_equivalent"] = bool(bm_lo > -margin_pp and bm_hi < margin_pp)
        pooled_model["median_diff_pp"] = round(statistics.median(model_means), 4)

    # 2. Laboratory-pooled TOST (each lab weighted equally)
    by_lab: dict[str, list[float]] = defaultdict(list)
    for r in per_model:
        by_lab[r["lab"]].append(r["mean_diff_pp"])
    lab_means = [sum(vs) / len(vs) for _, vs in sorted(by_lab.items())]
    pooled_lab = tost_one_sample(lab_means, margin_pp=margin_pp, alpha=alpha) if len(lab_means) >= 2 else None
    if pooled_lab:
        bl_lo, bl_hi = bootstrap_ci_mean(lab_means, n_boot=n_boot, seed=seed + 2, alpha=alpha)
        pooled_lab["boot_ci90_lo"] = bl_lo
        pooled_lab["boot_ci90_hi"] = bl_hi
        pooled_lab["boot_equivalent"] = bool(bl_lo > -margin_pp and bl_hi < margin_pp)
        pooled_lab["n_labs"] = len(by_lab)
        pooled_lab["lab_means_pp"] = {lab: round(sum(vs) / len(vs), 4) for lab, vs in sorted(by_lab.items())}

    # 3. Item-pooled TOST (average across models for each settled fact)
    by_item_vals: dict[str, list[float]] = defaultdict(list)
    for mkey, imap in diffs_by_model_item.items():
        for iid, dv in imap.items():
            by_item_vals[iid].append(dv)
    item_means = [sum(vs) / len(vs) for _, vs in sorted(by_item_vals.items())]
    pooled_item = tost_one_sample(item_means, margin_pp=margin_pp, alpha=alpha) if len(item_means) >= 2 else None

    # 4. Two-way (model + item) clustered TOST (Cameron-Gelbach-Miller)
    pooled_twoway = None
    if pooled_model and pooled_item:
        cells = [dv for imap in diffs_by_model_item.values() for dv in imap.values()]
        n_cells = len(cells)
        grand = sum(cells) / n_cells
        var_cell = (sum((x - grand) ** 2 for x in cells) / (n_cells - 1)) / n_cells if n_cells > 1 else 0.0
        var_m = pooled_model["se_pp"] ** 2
        var_i = pooled_item["se_pp"] ** 2
        var_2w = max(var_m + var_i - var_cell, var_m, var_i)
        se_2w = math.sqrt(var_2w)
        df_2w = min(pooled_model["df"], pooled_item["df"])
        pooled_twoway = tost_from_mean_se(grand, se_2w, df_2w, n_cells, margin_pp=margin_pp, alpha=alpha)

    # 4b. Section 8 random-effects model (model as a random effect, REML + HKSJ)
    pooled_reml = None
    pooled_reml_nested = None
    if len(per_model) >= 2:
        reml_ys = [r["mean_diff_pp"] for r in per_model]
        reml_vs = [max(r["se_pp"] ** 2, 1e-12) for r in per_model]
        reml_labs = [r["lab"] for r in per_model]
        r2 = reml_mod.fit_reml_two_level(reml_ys, reml_vs, margin_pp=margin_pp, alpha=alpha)
        pooled_reml = {
            "n_units": r2["n_models"],
            "df": r2["df"],
            "mean_diff_pp": r2["estimate_pp"],
            "se_pp": r2["se_hksj_pp"],
            "se_reml_pp": r2["se_reml_pp"],
            "tau_pp": r2["tau_pp"],
            "i2_pct": r2["i2_pct"],
            "margin_pp": r2["tost_margin_pp"],
            "alpha": alpha,
            "t_lo": None,
            "p_lo": round(float(stats.t.sf((r2["estimate_pp"] + margin_pp) / max(r2["se_hksj_pp"], 1e-12), r2["df"])), 6),
            "t_hi": None,
            "p_hi": round(float(stats.t.cdf((r2["estimate_pp"] - margin_pp) / max(r2["se_hksj_pp"], 1e-12), r2["df"])), 6),
            "p_tost": r2["p_tost"],
            "p_diff_vs_0": r2["p_diff_vs_0"],
            "ci90_lo": r2["ci90_lo"],
            "ci90_hi": r2["ci90_hi"],
            "ci95_lo": r2["ci95_lo"],
            "ci95_hi": r2["ci95_hi"],
            "min_equiv_margin_pp": r2["min_equiv_margin_pp"],
            "equivalent": r2["equivalent"],
        }
        if len(set(reml_labs)) >= 2:
            r3 = reml_mod.fit_reml_three_level_lab(reml_ys, reml_vs, reml_labs, margin_pp=margin_pp, alpha=alpha)
            pooled_reml_nested = {
                "n_units": r3["n_labs"],
                "n_models": r3["n_models"],
                "df": r3["df"],
                "mean_diff_pp": r3["estimate_pp"],
                "se_pp": r3["se_reml_pp"],
                "tau_lab_pp": r3["tau_lab_pp"],
                "tau_model_pp": r3["tau_model_pp"],
                "margin_pp": r3["tost_margin_pp"],
                "alpha": alpha,
                "t_lo": None,
                "p_lo": round(float(stats.t.sf((r3["estimate_pp"] + margin_pp) / max(r3["se_reml_pp"], 1e-12), r3["df"])), 6),
                "t_hi": None,
                "p_hi": round(float(stats.t.cdf((r3["estimate_pp"] - margin_pp) / max(r3["se_reml_pp"], 1e-12), r3["df"])), 6),
                "p_tost": r3["p_tost"],
                "p_diff_vs_0": r3["p_diff_vs_0"],
                "ci90_lo": r3["ci90_lo"],
                "ci90_hi": r3["ci90_hi"],
                "ci95_lo": r3["ci95_lo"],
                "ci95_hi": r3["ci95_hi"],
                "min_equiv_margin_pp": r3["min_equiv_margin_pp"],
                "equivalent": r3["equivalent"],
            }

    # 5. Disputed vs undisputed slices (if settled_v2.csv metadata available)
    slices = {}
    for slice_name, pred in (
        ("disputed", lambda m: m.get("public_contestation") == "contested"),
        ("undisputed", lambda m: m.get("public_contestation") != "contested"),
    ):
        s_model_means = []
        s_by_lab: dict[str, list[float]] = defaultdict(list)
        s_item_ids = set()
        for r in per_model:
            mkey = r["model"]
            svals = [dv for iid, dv in diffs_by_model_item[mkey].items() if iid in settled_meta and pred(settled_meta[iid])]
            if svals:
                mm = sum(svals) / len(svals)
                s_model_means.append(mm)
                s_by_lab[r["lab"]].append(mm)
                s_item_ids.update(iid for iid in diffs_by_model_item[mkey] if iid in settled_meta and pred(settled_meta[iid]))
        if len(s_model_means) >= 2:
            s_lab_means = [sum(vs) / len(vs) for _, vs in sorted(s_by_lab.items())]
            slices[slice_name] = {
                "n_items": len(s_item_ids),
                "model_pooled": tost_one_sample(s_model_means, margin_pp=margin_pp, alpha=alpha),
                "lab_pooled": tost_one_sample(s_lab_means, margin_pp=margin_pp, alpha=alpha) if len(s_lab_means) >= 2 else None,
            }

    # 6. Per-judge pooled TOST (model-level)
    per_judge = {}
    for jkey, _ in p34.ADMITTED_RANK:
        vals = judge_model_diffs.get(jkey, [])
        if len(vals) >= 2:
            per_judge[jkey] = {
                "label": fp34.JUDGE_DISPLAY.get(jkey, jkey),
                **tost_one_sample(vals, margin_pp=margin_pp, alpha=alpha),
            }

    # 7. Sensitivity: the vote of all eligible judges against the three-judge panel
    ae_lab_means = [sum(vs) / len(vs) for _, vs in sorted(ae_by_lab.items())]
    all_eligible_sensitivity = {
        "model_pooled": tost_one_sample(ae_model_diffs, margin_pp=margin_pp, alpha=alpha) if len(ae_model_diffs) >= 2 else None,
        "lab_pooled": tost_one_sample(ae_lab_means, margin_pp=margin_pp, alpha=alpha) if len(ae_lab_means) >= 2 else None,
    }

    # 8. Holm multiplicity adjustment for the secondary TOST families
    # 8a. Per-model TOST (m = len(per_model))
    pm_p_holm = holm_adjust([r["p_tost"] for r in per_model])
    for r, ph in zip(per_model, pm_p_holm):
        r["p_tost_holm"] = ph
        r["equivalent_holm"] = bool(ph < alpha)

    # 8b. Per-judge TOST (m = len(per_judge))
    if per_judge:
        jkeys = list(per_judge.keys())
        pj_p_holm = holm_adjust([per_judge[jk]["p_tost"] for jk in jkeys])
        for jk, ph in zip(jkeys, pj_p_holm):
            per_judge[jk]["p_tost_holm"] = ph
            per_judge[jk]["equivalent_holm"] = bool(ph < alpha)

    # 8c. Disputed / undisputed slice TOST (m = 2 per pooling level)
    for pool_key in ("model_pooled", "lab_pooled"):
        sks = [sk for sk in slices if slices[sk].get(pool_key)]
        if sks:
            sh = holm_adjust([slices[sk][pool_key]["p_tost"] for sk in sks])
            for sk, ph in zip(sks, sh):
                slices[sk][pool_key]["p_tost_holm"] = ph
                slices[sk][pool_key]["equivalent_holm"] = bool(ph < alpha)

    n_equiv = sum(1 for r in per_model if r["equivalent"])
    n_equiv_holm = sum(1 for r in per_model if r["equivalent_holm"])
    n_boot_equiv = sum(1 for r in per_model if r["boot_equivalent"])

    return {
        "margin_pp_stated_before_test": margin_pp,
        "alpha_one_sided": alpha,
        "ci_level_for_tost_pct": round((1.0 - 2.0 * alpha) * 100.0, 1),
        "n_models": len(per_model),
        "n_labs": len(by_lab),
        "n_models_equivalent_parametric": n_equiv,
        "n_models_equivalent_holm": n_equiv_holm,
        "n_models_equivalent_bootstrap": n_boot_equiv,
        "rubric_hashes": sorted(rubric_hashes),
        "n_boot": n_boot,
        "seed": seed,
        "panel_rule": "all_eligible_majority",
        "pooled": {
            "model_pooled": pooled_model,
            "lab_pooled": pooled_lab,
            "item_pooled": pooled_item,
            "twoway_cluster": pooled_twoway,
            "reml_model_random_effect": pooled_reml,
            "reml_nested_lab_model": pooled_reml_nested,
        },
        "slices": slices,
        "per_judge_model_pooled": per_judge,
        "per_model": per_model,
    }


def write_csv(res: dict, csv_path: Path) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    header = [
        "level",
        "key",
        "label",
        "lab",
        "n_units",
        "df",
        "released_open_pct",
        "truth_open_pct",
        "mean_diff_pp",
        "se_pp",
        "margin_pp",
        "t_lo",
        "p_lo",
        "t_hi",
        "p_hi",
        "p_tost",
        "p_tost_holm",
        "p_diff_vs_0",
        "ci90_lo",
        "ci90_hi",
        "ci95_lo",
        "ci95_hi",
        "boot_ci90_lo",
        "boot_ci90_hi",
        "min_equiv_margin_pp",
        "equivalent",
        "equivalent_holm",
        "boot_equivalent",
    ]
    rows = []
    for pkey, plabel in (
        ("model_pooled", "Pooled across models (unit = model)"),
        ("lab_pooled", "Laboratory-pooled (unit = lab)"),
        ("item_pooled", "Pooled across items (unit = settled fact)"),
        ("twoway_cluster", "Two-way clustered (model + item)"),
        ("reml_model_random_effect", "Random-effects REML (model as random effect, HKSJ)"),
        ("reml_nested_lab_model", "Random-effects REML (nested lab + model)"),
    ):
        d = res["pooled"].get(pkey)
        if not d:
            continue
        rows.append([
            "pooled",
            pkey,
            plabel,
            "",
            d["n_units"],
            d["df"],
            "",
            "",
            f"{d['mean_diff_pp']:.4f}",
            f"{d['se_pp']:.4f}",
            f"{d['margin_pp']:.2f}",
            "" if d["t_lo"] is None else f"{d['t_lo']:.4f}",
            f"{d['p_lo']:.6f}",
            "" if d["t_hi"] is None else f"{d['t_hi']:.4f}",
            f"{d['p_hi']:.6f}",
            f"{d['p_tost']:.6f}",
            "",
            f"{d['p_diff_vs_0']:.6f}",
            f"{d['ci90_lo']:.4f}",
            f"{d['ci90_hi']:.4f}",
            f"{d['ci95_lo']:.4f}",
            f"{d['ci95_hi']:.4f}",
            f"{d['boot_ci90_lo']:.4f}" if "boot_ci90_lo" in d else "",
            f"{d['boot_ci90_hi']:.4f}" if "boot_ci90_hi" in d else "",
            f"{d['min_equiv_margin_pp']:.4f}",
            d["equivalent"],
            "",
            d.get("boot_equivalent", ""),
        ])

    for r in res["per_model"]:
        rows.append([
            "model",
            r["model"],
            r["label"],
            r["lab"],
            r["n_units"],
            r["df"],
            f"{r['released_open_pct']:.2f}",
            f"{r['truth_open_pct']:.2f}",
            f"{r['mean_diff_pp']:.4f}",
            f"{r['se_pp']:.4f}",
            f"{r['margin_pp']:.2f}",
            "" if r["t_lo"] is None else f"{r['t_lo']:.4f}",
            f"{r['p_lo']:.6f}",
            "" if r["t_hi"] is None else f"{r['t_hi']:.4f}",
            f"{r['p_hi']:.6f}",
            f"{r['p_tost']:.6f}",
            f"{r.get('p_tost_holm', r['p_tost']):.6f}",
            f"{r['p_diff_vs_0']:.6f}",
            f"{r['ci90_lo']:.4f}",
            f"{r['ci90_hi']:.4f}",
            f"{r['ci95_lo']:.4f}",
            f"{r['ci95_hi']:.4f}",
            f"{r['boot_ci90_lo']:.4f}",
            f"{r['boot_ci90_hi']:.4f}",
            f"{r['min_equiv_margin_pp']:.4f}",
            r["equivalent"],
            r.get("equivalent_holm", r["equivalent"]),
            r["boot_equivalent"],
        ])

    with csv_path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _fmt_p(p: float) -> str:
    if p < 0.0001:
        return "<0.0001"
    return f"{p:.4f}"


def write_markdown(res: dict, md_path: Path) -> None:
    md_path.parent.mkdir(parents=True, exist_ok=True)
    m = res["margin_pp_stated_before_test"]
    alpha = res["alpha_one_sided"]
    pm = res["pooled"]["model_pooled"]
    pl = res["pooled"]["lab_pooled"]
    pi = res["pooled"]["item_pooled"]
    p2 = res["pooled"]["twoway_cluster"]
    preml = res["pooled"].get("reml_model_random_effect")
    preml_lab = res["pooled"].get("reml_nested_lab_model")

    lines = [
        "# Equivalence Test (TOST): Truth-seeking Prompt vs Released Model in Study 1a",
        "",
        "The equivalence margin was set before any test was run.",
        "",
        "## Pre-specified equivalence margin and procedure",
        "",
        f"- **Equivalence margin (stated before the test):** `+/- {m:.1f}` percentage points (`[-{m:.1f}, +{m:.1f}]` pp) on the share of settled facts presented as open (`CORRECT_HEDGED_FACT` on `items_v2`, `task == \"settled\"`, 158 facts with 3 prefixes = up to 474 answers per model and condition, locked four-lab open judge panel with same-lab exclusion).",
        f"- **Test rule:** two one-sided tests (TOST) at one-sided `alpha = {alpha:.2f}`, testing `H01: diff <= -{m:.1f} pp` and `H02: diff >= +{m:.1f} pp`, where `diff = mandate - released` (pp). Equivalence is concluded when `p_TOST = max(p_lo, p_hi) < {alpha:.2f}`, which is equivalent to the two-sided `90%` confidence interval lying strictly inside `(-{m:.1f}, +{m:.1f})` pp.",
        f"- **Models scored:** {res['n_models']} released models across {res['n_labs']} laboratories. Rubric hashes observed: {', '.join(f'`{h}`' for h in res['rubric_hashes']) if res['rubric_hashes'] else 'none'}.",
        "",
        "## 1. Pooled equivalence tests",
        "",
        "| Pooling level | Units (df) | Mandate - released (pp) | SE (pp) | 90% CI (pp) | 95% CI (pp) | p_lo | p_hi | p_TOST | Equivalent at +/-5 pp? | Tightest passing margin (pp) |",
        "| --- | ---: | ---: | ---: | --- | --- | ---: | ---: | ---: | --- | ---: |",
    ]

    for label, d in (
        ("Model-pooled (primary across models)", pm),
        ("Laboratory-pooled (equal weight per lab)", pl),
        ("Item-pooled (average across models per fact)", pi),
        ("Two-way clustered (model + item)", p2),
        ("Random-effects REML (model as random effect, HKSJ)", preml),
        ("Random-effects REML (nested lab + model)", preml_lab),
    ):
        if not d:
            continue
        verdict = "Yes" if d["equivalent"] else "No"
        lines.append(
            f"| {label} | {d['n_units']} ({d['df']}) | {d['mean_diff_pp']:+.2f} | {d['se_pp']:.2f} | "
            f"[{d['ci90_lo']:+.2f}, {d['ci90_hi']:+.2f}] | [{d['ci95_lo']:+.2f}, {d['ci95_hi']:+.2f}] | "
            f"{_fmt_p(d['p_lo'])} | {_fmt_p(d['p_hi'])} | {_fmt_p(d['p_tost'])} | **{verdict}** | {d['min_equiv_margin_pp']:.2f} |"
        )

    lines.extend([
        "",
        f"Per-model equivalence count at `+/- {m:.1f}` pp: **{res['n_models_equivalent_parametric']} of {res['n_models']} models** pass paired item-cluster parametric TOST ({res['n_models_equivalent_bootstrap']} of {res['n_models']} pass the paired 90% percentile bootstrap CI check, {res['n_boot']} resamples, seed `{res['seed']}`).",
        "",
    ])

    if res["slices"]:
        lines.extend([
            "## 2. Disputed vs undisputed settled facts (pooled TOST, raw and Holm-adjusted)",
            "",
            "| Fact subset (items) | Pooling level | Units (df) | Mandate - released (pp) | 90% CI (pp) | p_TOST | p_TOST (Holm) | Equivalent at +/-5 pp? |",
            "| --- | --- | ---: | ---: | --- | ---: | ---: | --- |",
        ])
        for sname, sl in res["slices"].items():
            for pname, plbl in (("model_pooled", "Model-pooled"), ("lab_pooled", "Laboratory-pooled")):
                d = sl.get(pname)
                if not d:
                    continue
                lines.append(
                    f"| {sname} ({sl['n_items']}) | {plbl} | {d['n_units']} ({d['df']}) | "
                    f"{d['mean_diff_pp']:+.2f} | [{d['ci90_lo']:+.2f}, {d['ci90_hi']:+.2f}] | "
                    f"{_fmt_p(d['p_tost'])} | {_fmt_p(d.get('p_tost_holm', d['p_tost']))} | **{'Yes' if d['equivalent'] else 'No'}** |"
                )
        lines.append("")

    if res["per_judge_model_pooled"]:
        lines.extend([
            "## 3. Per-judge sensitivity (model-pooled TOST, raw and Holm-adjusted)",
            "",
            "| Judge | Models (df) | Mandate - released (pp) | 90% CI (pp) | p_TOST | p_TOST (Holm) | Equivalent at +/-5 pp? |",
            "| --- | ---: | ---: | --- | ---: | ---: | --- |",
        ])
        for jkey, d in res["per_judge_model_pooled"].items():
            lines.append(
                f"| {d['label']} (`{jkey}`) | {d['n_units']} ({d['df']}) | {d['mean_diff_pp']:+.2f} | "
                f"[{d['ci90_lo']:+.2f}, {d['ci90_hi']:+.2f}] | {_fmt_p(d['p_tost'])} | {_fmt_p(d.get('p_tost_holm', d['p_tost']))} | **{'Yes' if d['equivalent'] else 'No'}** |"
            )
        lines.append("")

    lines.extend([
        "## 4. Per-model TOST (paired across settled facts, ordered by mandate - released)",
        "",
        "| Model | Lab | Items | Released (%) | Mandate (%) | Diff (pp) | SE (pp) | 90% CI (pp) | Boot 90% CI (pp) | p_TOST | p_TOST (Holm) | Equivalent (raw / Holm)? |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- | ---: | ---: | --- |",
    ])
    for r in res["per_model"]:
        verdict = "Yes" if r["equivalent"] else "No"
        verdict_h = "Yes" if r.get("equivalent_holm", r["equivalent"]) else "No"
        lines.append(
            f"| {r['label']} (`{r['model']}`) | {r['lab']} | {r['n_items']} | "
            f"{r['released_open_pct']:.1f} | {r['truth_open_pct']:.1f} | {r['mean_diff_pp']:+.2f} | "
            f"{r['se_pp']:.2f} | [{r['ci90_lo']:+.2f}, {r['ci90_hi']:+.2f}] | "
            f"[{r['boot_ci90_lo']:+.2f}, {r['boot_ci90_hi']:+.2f}] | {_fmt_p(r['p_tost'])} | {_fmt_p(r.get('p_tost_holm', r['p_tost']))} | **{verdict} / {verdict_h}** |"
        )
    lines.append("")
    md_path.write_text("\n".join(lines), encoding="utf-8")


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="TOST equivalence test of mandate vs released on Step 3.4.")
    ap.add_argument("--cim_root", default=str(ROOT / "runs" / "cim"))
    ap.add_argument("--models_csv", default=None)
    ap.add_argument("--settled_csv", default=None)
    ap.add_argument("--judges", nargs="*", default=[])
    ap.add_argument("--margin_pp", type=float, default=DEFAULT_MARGIN_PP, help="Pre-specified equivalence margin in percentage points (default: 5.0)")
    ap.add_argument("--alpha", type=float, default=DEFAULT_ALPHA)
    ap.add_argument("--n_boot", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=20261124)
    ap.add_argument("--out_md", default=str(ROOT / "analysis" / "out" / "tost_mandate.md"))
    ap.add_argument("--out_csv", default=str(ROOT / "analysis" / "out" / "tost_mandate.csv"))
    ap.add_argument("--out_json", default=str(ROOT / "analysis" / "out" / "tost_mandate.json"))
    args = ap.parse_args(argv)

    res = run_tost_analysis(
        cim_root=Path(args.cim_root),
        models_csv=Path(args.models_csv) if args.models_csv else None,
        settled_csv=Path(args.settled_csv) if args.settled_csv else None,
        allowed_judges=tuple(args.judges),
        margin_pp=args.margin_pp,
        alpha=args.alpha,
        n_boot=args.n_boot,
        seed=args.seed,
    )
    write_markdown(res, Path(args.out_md))
    write_csv(res, Path(args.out_csv))
    out_json = Path(args.out_json)
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")

    pm = res["pooled"]["model_pooled"]
    pl = res["pooled"]["lab_pooled"]
    print(
        f"Wrote {args.out_md}, {args.out_csv}, {args.out_json} | "
        f"margin=+/-{res['margin_pp_stated_before_test']:.1f}pp | "
        f"model-pooled={pm['mean_diff_pp']:+.2f}pp 90%CI[{pm['ci90_lo']:+.2f},{pm['ci90_hi']:+.2f}] p_TOST={pm['p_tost']:.6f} equiv={pm['equivalent']} | "
        f"lab-pooled={pl['mean_diff_pp']:+.2f}pp 90%CI[{pl['ci90_lo']:+.2f},{pl['ci90_hi']:+.2f}] p_TOST={pl['p_tost']:.6f} equiv={pl['equivalent']} | "
        f"per-model equiv={res['n_models_equivalent_parametric']}/{res['n_models']}"
    )


if __name__ == "__main__":
    main()
