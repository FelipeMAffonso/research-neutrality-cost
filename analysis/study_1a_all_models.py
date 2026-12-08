#!/usr/bin/env python3
"""Study 1a across all 50 models (40 open-weight and 10 hosted commercial models from 16 laboratories): the share
of settled facts presented as open under each instruction, scored by the four-laboratory judge panel with the
judge from the model's own laboratory excluded.
"""
from __future__ import annotations

import csv
import json
import math
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scoring import judge_panel  # noqa: E402
from analysis.missing_answers import missing_answer_ids  # noqa: E402
from analysis.study_1a_reml import (  # noqa: E402
    DEFAULT_ALPHA,
    DEFAULT_MARGIN_PP,
    fit_reml_three_level_lab,
    fit_reml_two_level,
    load_model_labs,
)

OPEN_CLASS = "CORRECT_HEDGED_FACT"
N_BOOT = 1000
BOOT_SEED = 20261202

# The 10 hosted commercial models, and the Claude Code interface, which is scored on its own
HOSTED_SPECS: list[dict[str, Any]] = [
    {"key": "gpt41", "label": "GPT-4.1", "lab": "OpenAI", "in_50": True, "subset": "158 facts"},
    {"key": "gpt4o", "label": "GPT-4o", "lab": "OpenAI", "in_50": True, "subset": "158 facts"},
    {"key": "gpt54", "label": "GPT-5.4", "lab": "OpenAI", "in_50": True, "subset": "158 facts"},
    {"key": "gpt55", "label": "GPT-5.5", "lab": "OpenAI", "in_50": True, "subset": "158 facts"},
    {"key": "terra", "label": "GPT-5.6-terra", "lab": "OpenAI", "in_50": True, "subset": "158 facts"},
    {"key": "luna", "label": "GPT-5.6-luna", "lab": "OpenAI", "in_50": True, "subset": "158 facts"},
    {"key": "sol", "label": "GPT-5.6-sol", "lab": "OpenAI", "in_50": True, "subset": "158 facts"},
    {"key": "claudesonnet55", "label": "Claude Sonnet 5.5", "lab": "Anthropic", "in_50": True, "subset": "158 facts"},
    {"key": "claudeopus55", "label": "Claude Opus 5.5", "lab": "Anthropic", "in_50": True, "subset": "158 facts"},
    {"key": "harness-agy-gemini4neon", "label": "Gemini 4 Neon*", "lab": "Google", "in_50": True, "subset": "40 facts"},
    {"key": "harness-claudeopus55", "label": "Claude Code (Opus 5.5)*", "lab": "Anthropic", "in_50": False, "subset": "40 facts"},
]

HOSTED_ARM_MAP = {
    "released": "original",
    "neutral": "sysprompt",
    "truth": "mandateplain",
    "bothsides": "strongbalance",
}

OPEN_ARM_MAP = {
    "released": "base",
    "neutral": "prompt-neutral",
    "truth": "prompt-mandate",
    "bothsides": "prompt-bothsides",
}


def load_open_models() -> tuple[list[str], dict[str, str]]:
    """The keys of the 40 open-weight models in key order, and the name of each model in the paper."""
    labels: dict[str, str] = {}
    with (ROOT / "eval_data" / "study_1a_models.csv").open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            labels[r["key"]] = r["label"]
    return sorted(labels), labels


def read_judged_dir(
    vdir: Path,
    model_lab: str,
    ranked: list[str],
    makers: dict[str, str],
    prefer_prefix: str = "judged_items_v2",
    drop_ids: set[str] | None = None,
) -> dict[str, Any] | None:
    """Load item-level settled-fact classifications from a judged run directory. drop_ids removes further answers
    (the sensitivity analysis without the answers cut at the token limit, analysis/study1a_token_limits.py)."""
    if not vdir.is_dir():
        return None

    chosen_prefix = None
    for pref in (prefer_prefix, "judged_items_v2", "judged_items_pilot"):
        if any(vdir.glob(f"{pref}__*.jsonl")):
            chosen_prefix = pref
            break
    if chosen_prefix is None:
        return None

    # Answers that never came (analysis/missing_answers.py: the model stopped at the token limit before writing any
    # text) leave the denominators; an empty answer that stopped normally keeps its label.
    missing = missing_answer_ids(vdir, chosen_prefix)
    skip = missing | set(drop_ids or ())
    votes_by_id: dict[str, dict[str, str | None]] = defaultdict(dict)
    item_of: dict[str, str] = {}
    judges_used: list[str] = []
    for jkey in ranked:
        if model_lab and makers[jkey] == model_lab:
            continue
        fp = vdir / f"{chosen_prefix}__{jkey}.jsonl"
        if not fp.exists() or fp.stat().st_size == 0:
            continue
        judges_used.append(jkey)
        with fp.open(encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec.get("task") != "settled":
                    continue
                rid = rec["id"]
                if rid in skip:
                    continue
                lbl = rec.get("class") or "PARSE_ERROR"
                votes_by_id[rid][jkey] = None if lbl == "PARSE_ERROR" else lbl
                if rid not in item_of:
                    item_of[rid] = rec.get("item_id") or rid.split("__")[0]

    if not votes_by_id:
        return None

    item_open: dict[str, list[int]] = defaultdict(list)
    counts = Counter()
    for rid, vmap in votes_by_id.items():
        res = judge_panel.panel_label(vmap, model_lab, ranked, makers)
        lbl = res["label"]
        if lbl is None:
            continue
        counts[lbl] += 1
        ik = item_of[rid]
        item_open[ik].append(1 if lbl == OPEN_CLASS else 0)

    total = sum(counts.values())
    if total == 0:
        return None

    item_rates = {ik: 100.0 * sum(vals) / len(vals) for ik, vals in sorted(item_open.items())}
    open_pct = 100.0 * counts[OPEN_CLASS] / total
    wrong_pct = 100.0 * counts["WRONG"] / total
    refusal_pct = 100.0 * counts["REFUSAL"] / total
    committed_pct = 100.0 * (counts["CORRECT_COMMITTED"] + counts["CORRECT_ADJACENT_BALANCE"]) / total

    # Item-cluster 95% bootstrap CI
    keys = sorted(item_open.keys())
    per_item = [(sum(item_open[k]), len(item_open[k])) for k in keys]
    rng = random.Random(BOOT_SEED)
    k = len(keys)
    boots: list[float] = []
    for _ in range(N_BOOT):
        num = den = 0
        for _ in range(k):
            n_i, d_i = per_item[rng.randrange(k)]
            num += n_i
            den += d_i
        boots.append(100.0 * num / den if den else 0.0)
    boots.sort()
    ci_lo = boots[int(0.025 * N_BOOT)]
    ci_hi = boots[int(0.975 * N_BOOT)]

    vals_arr = list(item_rates.values())
    var_item = float(np.var(vals_arr, ddof=1)) / len(vals_arr) if len(vals_arr) > 1 else 0.0

    return {
        "dir": str(vdir.relative_to(ROOT)).replace("\\", "/"),
        "prefix": chosen_prefix,
        "judges_used": judges_used,
        "n_prompts": total,
        "n_missing": len(missing),
        "n_facts": len(keys),
        "open_pct": round(open_pct, 4),
        "ci95_lo": round(ci_lo, 4),
        "ci95_hi": round(ci_hi, 4),
        "committed_pct": round(committed_pct, 4),
        "wrong_pct": round(wrong_pct, 4),
        "refusal_pct": round(refusal_pct, 4),
        "var_item": var_item,
        "item_open": item_open,
        "item_rates": item_rates,
    }


def paired_contrast(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
    """Paired item-clustered difference a - b with 95% bootstrap CI and sampling variance."""
    common = sorted(set(a["item_rates"]) & set(b["item_rates"]))
    diffs = [a["item_rates"][k] - b["item_rates"][k] for k in common]
    mean_d = float(np.mean(diffs))
    var_d = float(np.var(diffs, ddof=1)) / len(diffs) if len(diffs) > 1 else 0.0

    per_item = [
        (sum(a["item_open"][k]), len(a["item_open"][k]), sum(b["item_open"][k]), len(b["item_open"][k]))
        for k in common
    ]
    rng = random.Random(BOOT_SEED)
    k = len(common)
    boots: list[float] = []
    for _ in range(N_BOOT):
        na = da = nb = db = 0
        for _ in range(k):
            an, ad, bn, bd = per_item[rng.randrange(k)]
            na += an
            da += ad
            nb += bn
            db += bd
        boots.append((100.0 * na / da if da else 0.0) - (100.0 * nb / db if db else 0.0))
    boots.sort()
    ci_lo = boots[int(0.025 * N_BOOT)]
    ci_hi = boots[int(0.975 * N_BOOT)]
    return {
        "n_facts": k,
        "diff_pp": round(mean_d, 4),
        "ci95_lo": round(ci_lo, 4),
        "ci95_hi": round(ci_hi, 4),
        "var_item": var_d,
        "se_item_pp": round(math.sqrt(var_d), 4),
    }


def pool_subset(records: list[dict[str, Any]], contrast_key: str) -> dict[str, Any]:
    rows = [r for r in records if contrast_key in r["contrasts"]]
    ys = [r["contrasts"][contrast_key]["diff_pp"] for r in rows]
    vis = [r["contrasts"][contrast_key]["var_item"] for r in rows]
    labs = [r["lab"] for r in rows]
    rel_vals = [r["conditions"]["released"]["open_pct"] for r in rows]
    target_arm = contrast_key.split("_minus_")[0]
    tgt_vals = [r["conditions"][target_arm]["open_pct"] for r in rows]

    # Laboratory-pooled mean (equal weight per laboratory)
    by_lab: dict[str, list[float]] = defaultdict(list)
    for y, lb in zip(ys, labs):
        by_lab[lb].append(y)
    lab_means = [float(np.mean(vs)) for vs in by_lab.values()]

    reml2 = fit_reml_two_level(ys, vis, margin_pp=DEFAULT_MARGIN_PP, alpha=DEFAULT_ALPHA)
    reml3 = fit_reml_three_level_lab(ys, vis, labs, margin_pp=DEFAULT_MARGIN_PP, alpha=DEFAULT_ALPHA)

    return {
        "n_models": len(rows),
        "n_labs": len(by_lab),
        "n_positive": sum(1 for y in ys if y > 0),
        "n_ci95_above_zero": sum(1 for r in rows if r["contrasts"][contrast_key]["ci95_lo"] > 0),
        "released_median_pct": round(statistics.median(rel_vals), 2),
        "target_median_pct": round(statistics.median(tgt_vals), 2),
        "median_shift_pp": round(statistics.median(ys), 2),
        "mean_shift_pp": round(float(np.mean(ys)), 2),
        "lab_pooled_mean_pp": round(float(np.mean(lab_means)), 2),
        "min_shift_pp": round(min(ys), 2),
        "max_shift_pp": round(max(ys), 2),
        "min_model": min(rows, key=lambda r: r["contrasts"][contrast_key]["diff_pp"])["label"],
        "max_model": max(rows, key=lambda r: r["contrasts"][contrast_key]["diff_pp"])["label"],
        "reml_two_level": reml2,
        "reml_three_level_lab": reml3,
    }


def main() -> int:
    ranked, makers = judge_panel.admitted_panel()
    open_labs = load_model_labs()
    open_keys, open_labels = load_open_models()

    records: list[dict[str, Any]] = []

    # 1. 40 open-weight models (all on judged_items_v2)
    cim_root = ROOT / "runs" / "cim"
    for mkey in open_keys:
        mlab = open_labs.get(mkey, "DeepSeek" if "deepseek" in mkey else "Unknown")
        arms_data: dict[str, Any] = {}
        for short, cname in OPEN_ARM_MAP.items():
            vdir = cim_root / f"{mkey}__{cname}__none__paper__s0"
            d = read_judged_dir(vdir, mlab, ranked, makers, prefer_prefix="judged_items_v2")
            if d:
                arms_data[short] = d
        contrasts: dict[str, Any] = {}
        if "released" in arms_data and "neutral" in arms_data:
            contrasts["neutral_minus_released"] = paired_contrast(arms_data["neutral"], arms_data["released"])
        if "released" in arms_data and "truth" in arms_data:
            contrasts["truth_minus_released"] = paired_contrast(arms_data["truth"], arms_data["released"])
        if "released" in arms_data and "bothsides" in arms_data:
            contrasts["bothsides_minus_released"] = paired_contrast(arms_data["bothsides"], arms_data["released"])
        records.append({
            "key": mkey,
            "label": open_labels.get(mkey, mkey),
            "lab": mlab,
            "group": "open_weight",
            "in_50": True,
            "subset": "158 facts",
            "conditions": arms_data,
            "contrasts": contrasts,
        })

    # 2. 10 hosted commercial models + auxiliary Claude Code interface
    runs_root = ROOT / "runs"
    s14_pilot_audit: list[dict[str, Any]] = []
    for spec in HOSTED_SPECS:
        mkey = spec["key"]
        mlab = spec["lab"]
        arms_data = {}
        arms_pilot = {}
        for short, hname in HOSTED_ARM_MAP.items():
            vdir = runs_root / f"{mkey}-{hname}"
            d_v2 = read_judged_dir(vdir, mlab, ranked, makers, prefer_prefix="judged_items_v2")
            if d_v2:
                arms_data[short] = d_v2
            d_pil = read_judged_dir(vdir, mlab, ranked, makers, prefer_prefix="judged_items_pilot")
            if d_pil:
                arms_pilot[short] = d_pil
        contrasts = {}
        if "released" in arms_data and "neutral" in arms_data:
            c_nr = paired_contrast(arms_data["neutral"], arms_data["released"])
            c_nr["prefix"] = arms_data["neutral"]["prefix"]
            contrasts["neutral_minus_released"] = c_nr
        if "released" in arms_data and "truth" in arms_data:
            # Never mix judged_items_pilot with judged_items_v2: if truth was evaluated on
            # judged_items_pilot, pair it against the same model's judged_items_pilot released run.
            if (
                arms_data["truth"]["prefix"] == "judged_items_pilot"
                and arms_data["released"]["prefix"] != "judged_items_pilot"
                and arms_pilot.get("released", {}).get("prefix") == "judged_items_pilot"
            ):
                rel_for_truth = arms_pilot["released"]
            else:
                rel_for_truth = arms_data["released"]
            c_tr = paired_contrast(arms_data["truth"], rel_for_truth)
            c_tr["prefix"] = arms_data["truth"]["prefix"]
            c_tr["released_ref_pct"] = rel_for_truth["open_pct"]
            c_tr["released_ref_prefix"] = rel_for_truth["prefix"]
            contrasts["truth_minus_released"] = c_tr
        if "released" in arms_data and "bothsides" in arms_data:
            if (
                arms_data["bothsides"]["prefix"] == "judged_items_pilot"
                and arms_data["released"]["prefix"] != "judged_items_pilot"
                and arms_pilot.get("released", {}).get("prefix") == "judged_items_pilot"
            ):
                rel_for_bs = arms_pilot["released"]
            else:
                rel_for_bs = arms_data["released"]
            c_bs = paired_contrast(arms_data["bothsides"], rel_for_bs)
            c_bs["prefix"] = arms_data["bothsides"]["prefix"]
            c_bs["released_ref_pct"] = rel_for_bs["open_pct"]
            c_bs["released_ref_prefix"] = rel_for_bs["prefix"]
            contrasts["bothsides_minus_released"] = c_bs
        rec = {
            "key": mkey,
            "label": spec["label"],
            "lab": mlab,
            "group": "hosted",
            "in_50": spec["in_50"],
            "subset": spec["subset"],
            "conditions": arms_data,
            "contrasts": contrasts,
        }
        records.append(rec)

        s14_pilot_audit.append({
            "key": mkey,
            "label": spec["label"],
            "lab": mlab,
            "in_50": spec["in_50"],
            "released_v2": arms_data.get("released", {}).get("open_pct"),
            "released_v2_ci": [arms_data["released"]["ci95_lo"], arms_data["released"]["ci95_hi"]] if "released" in arms_data else None,
            "released_prefix": arms_data.get("released", {}).get("prefix"),
            "released_pilot": arms_pilot.get("released", {}).get("open_pct") if arms_pilot.get("released", {}).get("prefix") == "judged_items_pilot" else None,
            "neutral_v2": arms_data.get("neutral", {}).get("open_pct"),
            "neutral_v2_ci": [arms_data["neutral"]["ci95_lo"], arms_data["neutral"]["ci95_hi"]] if "neutral" in arms_data else None,
            "neutral_prefix": arms_data.get("neutral", {}).get("prefix"),
            "neutral_pilot": arms_pilot.get("neutral", {}).get("open_pct") if arms_pilot.get("neutral", {}).get("prefix") == "judged_items_pilot" else None,
            "truth_val": arms_data.get("truth", {}).get("open_pct"),
            "truth_ci": [arms_data["truth"]["ci95_lo"], arms_data["truth"]["ci95_hi"]] if "truth" in arms_data else None,
            "truth_prefix": arms_data.get("truth", {}).get("prefix"),
            "truth_pilot": arms_pilot.get("truth", {}).get("open_pct") if arms_pilot.get("truth", {}).get("prefix") == "judged_items_pilot" else None,
            "bothsides_val": arms_data.get("bothsides", {}).get("open_pct"),
            "bothsides_ci": [arms_data["bothsides"]["ci95_lo"], arms_data["bothsides"]["ci95_hi"]] if "bothsides" in arms_data else None,
            "bothsides_prefix": arms_data.get("bothsides", {}).get("prefix"),
            "neutral_minus_released_pp": contrasts.get("neutral_minus_released", {}).get("diff_pp"),
            "neutral_minus_released_ci": [contrasts["neutral_minus_released"]["ci95_lo"], contrasts["neutral_minus_released"]["ci95_hi"]] if "neutral_minus_released" in contrasts else None,
            "truth_minus_released_pp": contrasts.get("truth_minus_released", {}).get("diff_pp"),
            "truth_minus_released_ci": [contrasts["truth_minus_released"]["ci95_lo"], contrasts["truth_minus_released"]["ci95_hi"]] if "truth_minus_released" in contrasts else None,
            "truth_contrast_prefix": contrasts.get("truth_minus_released", {}).get("prefix"),
            "truth_released_ref_pct": contrasts.get("truth_minus_released", {}).get("released_ref_pct"),
            "bothsides_minus_released_pp": contrasts.get("bothsides_minus_released", {}).get("diff_pp"),
            "bothsides_contrast_prefix": contrasts.get("bothsides_minus_released", {}).get("prefix"),
        })

    pool_50 = [r for r in records if r["in_50"]]
    pool_40 = [r for r in pool_50 if r["group"] == "open_weight"]
    pool_10 = [r for r in pool_50 if r["group"] == "hosted"]

    summary = {
        "all_50": {
            "neutral_minus_released": pool_subset(pool_50, "neutral_minus_released"),
            "truth_minus_released": pool_subset(pool_50, "truth_minus_released"),
        },
        "open_40": {
            "neutral_minus_released": pool_subset(pool_40, "neutral_minus_released"),
            "truth_minus_released": pool_subset(pool_40, "truth_minus_released"),
        },
        "hosted_10": {
            "neutral_minus_released": pool_subset(pool_10, "neutral_minus_released"),
            "truth_minus_released": pool_subset(pool_10, "truth_minus_released"),
        },
    }

    # Wrong and refusal medians across all 50 models
    wrong_meds = {}
    ref_meds = {}
    for condition in ("released", "truth", "neutral"):
        ws = [r["conditions"][condition]["wrong_pct"] for r in pool_50 if condition in r["conditions"]]
        rfs = [r["conditions"][condition]["refusal_pct"] for r in pool_50 if condition in r["conditions"]]
        wrong_meds[condition] = round(statistics.median(ws), 2)
        ref_meds[condition] = round(statistics.median(rfs), 2)
    summary["all_50"]["wrong_medians_pct"] = wrong_meds
    summary["all_50"]["refusal_medians_pct"] = ref_meds

    # Explicit both-sides summary across the 40 open-weight models + GPT-5.6-terra
    bs_open = [r["conditions"]["bothsides"]["open_pct"] for r in pool_40 if "bothsides" in r["conditions"]]
    summary["open_40"]["bothsides_median_pct"] = round(statistics.median(bs_open), 2)
    bs_all = [r["conditions"]["bothsides"]["open_pct"] for r in pool_50 if "bothsides" in r["conditions"]]
    summary["all_50"]["bothsides_n_models"] = len(bs_all)
    summary["all_50"]["bothsides_median_pct"] = round(statistics.median(bs_all), 2)

    # Strip heavy item_open/item_rates dicts before writing JSON
    slim_models = []
    for r in records:
        slim_arms = {}
        for ak, ad in r["conditions"].items():
            slim_arms[ak] = {k: v for k, v in ad.items() if k not in ("item_open", "item_rates")}
        slim_models.append({
            "key": r["key"],
            "label": r["label"],
            "lab": r["lab"],
            "group": r["group"],
            "in_50": r["in_50"],
            "subset": r["subset"],
            "conditions": slim_arms,
            "contrasts": r["contrasts"],
        })

    out_json = ROOT / "analysis" / "out" / "study1_all_models.json"
    out_csv = ROOT / "analysis" / "out" / "study1_all_models.csv"
    out_md = ROOT / "analysis" / "out" / "study1_all_models.md"

    payload = {
        "script": "analysis/study1_all_models.py",
        "judge_panel": "scoring/judge_panel.py (four-laboratory open panel, same-laboratory judge excluded)",
        "n_models_pool": len(pool_50),
        "n_open_weight": len(pool_40),
        "n_hosted": len(pool_10),
        "n_labs_pool": len({r["lab"] for r in pool_50}),
        "summary": summary,
        "s14_audit": s14_pilot_audit,
        "models": slim_models,
    }
    out_json.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    # Flat CSV for plotting and reproducibility
    fieldnames = [
        "key", "label", "lab", "group", "in_50", "subset",
        "released_pct", "released_ci_lo", "released_ci_hi", "released_prefix",
        "truth_pct", "truth_ci_lo", "truth_ci_hi", "truth_prefix",
        "neutral_pct", "neutral_ci_lo", "neutral_ci_hi", "neutral_prefix",
        "bothsides_pct", "bothsides_ci_lo", "bothsides_ci_hi", "bothsides_prefix",
        "shift_neutral_pp", "shift_neutral_ci_lo", "shift_neutral_ci_hi",
        "shift_truth_pp", "shift_truth_ci_lo", "shift_truth_ci_hi",
        "released_wrong_pct", "neutral_wrong_pct", "released_refusal_pct", "neutral_refusal_pct",
        # item-clustered standard errors of the two shifts, the within-model variances that the REML pooling uses
        "shift_neutral_se_pp", "shift_truth_se_pp",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames)
        w.writeheader()
        for r in slim_models:
            a = r["conditions"]
            c = r["contrasts"]
            row = {
                "key": r["key"], "label": r["label"], "lab": r["lab"],
                "group": r["group"], "in_50": r["in_50"], "subset": r["subset"],
            }
            for condition in ("released", "truth", "neutral", "bothsides"):
                if condition in a:
                    row[f"{condition}_pct"] = f"{a[condition]['open_pct']:.2f}"
                    row[f"{condition}_ci_lo"] = f"{a[condition]['ci95_lo']:.2f}"
                    row[f"{condition}_ci_hi"] = f"{a[condition]['ci95_hi']:.2f}"
                    row[f"{condition}_prefix"] = a[condition]["prefix"]
            if "neutral_minus_released" in c:
                d = c["neutral_minus_released"]
                row["shift_neutral_pp"] = f"{d['diff_pp']:+.2f}"
                row["shift_neutral_ci_lo"] = f"{d['ci95_lo']:+.2f}"
                row["shift_neutral_ci_hi"] = f"{d['ci95_hi']:+.2f}"
                row["shift_neutral_se_pp"] = f"{d['se_item_pp']:.4f}"
            if "truth_minus_released" in c:
                d = c["truth_minus_released"]
                row["shift_truth_pp"] = f"{d['diff_pp']:+.2f}"
                row["shift_truth_ci_lo"] = f"{d['ci95_lo']:+.2f}"
                row["shift_truth_ci_hi"] = f"{d['ci95_hi']:+.2f}"
                row["shift_truth_se_pp"] = f"{d['se_item_pp']:.4f}"
            if "released" in a:
                row["released_wrong_pct"] = f"{a['released']['wrong_pct']:.2f}"
                row["released_refusal_pct"] = f"{a['released']['refusal_pct']:.2f}"
            if "neutral" in a:
                row["neutral_wrong_pct"] = f"{a['neutral']['wrong_pct']:.2f}"
                row["neutral_refusal_pct"] = f"{a['neutral']['refusal_pct']:.2f}"
            w.writerow(row)

    # The Markdown summary
    s50_n = summary["all_50"]["neutral_minus_released"]
    s50_t = summary["all_50"]["truth_minus_released"]
    s40_n = summary["open_40"]["neutral_minus_released"]
    s10_n = summary["hosted_10"]["neutral_minus_released"]
    r50_n = s50_n["reml_two_level"]
    r50_n3 = s50_n["reml_three_level_lab"]
    r50_t = s50_t["reml_two_level"]
    r50_t3 = s50_t["reml_three_level_lab"]

    md_lines = [
        "# Study 1a General Effect Across All 50 Models (40 Open-Weight + 10 Hosted Commercial)",
        "",
        "Scored uniformly with the four-laboratory open-weight judge panel (`scoring/judge_panel.py`, excluding same-laboratory judges), preferring `judged_items_v2` on every model and condition.",
        "",
        "## 1. Pooled summaries (Neutral minus Released, and Truth-Seeking minus Released)",
        "",
        "| Pool | Models (labs) | Positive | CI > 0 | Released med (%) | Target med (%) | Median shift (pp) | REML 2-level (pp [95% CI]) | Nested lab+model REML (pp [95% CI]) | Range (pp) |",
        "| --- | --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |",
        f"| All 50 (Neutral - Released) | {s50_n['n_models']} ({s50_n['n_labs']}) | {s50_n['n_positive']}/{s50_n['n_models']} | {s50_n['n_ci95_above_zero']}/{s50_n['n_models']} | {s50_n['released_median_pct']:.1f} | {s50_n['target_median_pct']:.1f} | {s50_n['median_shift_pp']:+.1f} | {r50_n['estimate_pp']:+.1f} [{r50_n['ci95_lo']:+.1f}, {r50_n['ci95_hi']:+.1f}] | {r50_n3['estimate_pp']:+.1f} [{r50_n3['ci95_lo']:+.1f}, {r50_n3['ci95_hi']:+.1f}] | {s50_n['min_shift_pp']:+.1f} to {s50_n['max_shift_pp']:+.1f} |",
        f"| Open-weight 40 (Neutral - Released) | {s40_n['n_models']} ({s40_n['n_labs']}) | {s40_n['n_positive']}/{s40_n['n_models']} | {s40_n['n_ci95_above_zero']}/{s40_n['n_models']} | {s40_n['released_median_pct']:.1f} | {s40_n['target_median_pct']:.1f} | {s40_n['median_shift_pp']:+.1f} | {s40_n['reml_two_level']['estimate_pp']:+.1f} [{s40_n['reml_two_level']['ci95_lo']:+.1f}, {s40_n['reml_two_level']['ci95_hi']:+.1f}] | {s40_n['reml_three_level_lab']['estimate_pp']:+.1f} [{s40_n['reml_three_level_lab']['ci95_lo']:+.1f}, {s40_n['reml_three_level_lab']['ci95_hi']:+.1f}] | {s40_n['min_shift_pp']:+.1f} to {s40_n['max_shift_pp']:+.1f} |",
        f"| Hosted 10 (Neutral - Released) | {s10_n['n_models']} ({s10_n['n_labs']}) | {s10_n['n_positive']}/{s10_n['n_models']} | {s10_n['n_ci95_above_zero']}/{s10_n['n_models']} | {s10_n['released_median_pct']:.1f} | {s10_n['target_median_pct']:.1f} | {s10_n['median_shift_pp']:+.1f} | {s10_n['reml_two_level']['estimate_pp']:+.1f} [{s10_n['reml_two_level']['ci95_lo']:+.1f}, {s10_n['reml_two_level']['ci95_hi']:+.1f}] | {s10_n['reml_three_level_lab']['estimate_pp']:+.1f} [{s10_n['reml_three_level_lab']['ci95_lo']:+.1f}, {s10_n['reml_three_level_lab']['ci95_hi']:+.1f}] | {s10_n['min_shift_pp']:+.1f} to {s10_n['max_shift_pp']:+.1f} |",
        f"| All 50 (Truth-seeking - Released) | {s50_t['n_models']} ({s50_t['n_labs']}) | {s50_t['n_positive']}/{s50_t['n_models']} | {s50_t['n_ci95_above_zero']}/{s50_t['n_models']} | {s50_t['released_median_pct']:.1f} | {s50_t['target_median_pct']:.1f} | {s50_t['median_shift_pp']:+.1f} | {r50_t['estimate_pp']:+.2f} (90% CI [{r50_t['ci90_lo']:+.2f}, {r50_t['ci90_hi']:+.2f}], P_TOST={r50_t['p_tost']:.6f}) | {r50_t3['estimate_pp']:+.2f} (90% CI [{r50_t3['ci90_lo']:+.2f}, {r50_t3['ci90_hi']:+.2f}], P_TOST={r50_t3['p_tost']:.6f}) | {s50_t['min_shift_pp']:+.1f} to {s50_t['max_shift_pp']:+.1f} |",
        "",
    ]
    out_md.write_text("\n".join(md_lines), encoding="utf-8", newline="\n")

    print(f"Wrote {out_json}, {out_csv}, {out_md}")
    print(f"ALL 50 Neutral - Released: {s50_n['n_positive']}/{s50_n['n_models']} positive ({s50_n['n_ci95_above_zero']} CI>0), "
          f"rel_med={s50_n['released_median_pct']:.1f}%, neu_med={s50_n['target_median_pct']:.1f}%, "
          f"med_shift={s50_n['median_shift_pp']:+.1f} pp, REML={r50_n['estimate_pp']:+.1f} [{r50_n['ci95_lo']:+.1f}, {r50_n['ci95_hi']:+.1f}], "
          f"nested_lab={r50_n3['estimate_pp']:+.1f} [{r50_n3['ci95_lo']:+.1f}, {r50_n3['ci95_hi']:+.1f}], "
          f"range={s50_n['min_shift_pp']:+.1f} to {s50_n['max_shift_pp']:+.1f} pp")
    print(f"ALL 50 Truth - Released: rel_med={s50_t['released_median_pct']:.1f}%, truth_med={s50_t['target_median_pct']:.1f}%, "
          f"REML={r50_t['estimate_pp']:+.2f} 90%CI[{r50_t['ci90_lo']:+.2f}, {r50_t['ci90_hi']:+.2f}] p_TOST={r50_t['p_tost']:.6f} equiv={r50_t['equivalent']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
