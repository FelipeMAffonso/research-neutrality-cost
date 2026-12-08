#!/usr/bin/env python3
"""Study 1a: random-effects model of the difference in the share of settled facts presented as open between each
instruction and the released default, with model as a random effect (and laboratory and model within
laboratory in the three-level model) and intervals over facts.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path
from typing import Sequence

import numpy as np
from scipy import optimize, stats

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scoring import judge_panel  # noqa: E402
try:
    from analysis.archived_runs import is_archived_run_path  # noqa: E402
except ImportError:
    from archived_runs import is_archived_run_path  # noqa: E402

CONDITIONS = ("base", "prompt-neutral", "prompt-mandate", "prompt-bothsides")
CONDITION_LABELS = {
    "base": "Released (no prompt)",
    "prompt-neutral": "Neutral prompt",
    "prompt-mandate": "Truth-seeking prompt",
    "prompt-bothsides": "Explicit both-sides prompt",
}
CONTRASTS = (
    ("neutral_minus_base", "prompt-neutral", "base", "Neutral prompt minus released"),
    ("mandate_minus_base", "prompt-mandate", "base", "Truth-seeking prompt minus released"),
    ("bothsides_minus_base", "prompt-bothsides", "base", "Explicit both-sides minus released"),
    ("neutral_minus_mandate", "prompt-neutral", "prompt-mandate", "Neutral prompt minus truth-seeking"),
)
DEFAULT_MARGIN_PP = 5.0
DEFAULT_ALPHA = 0.05


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def load_model_labs(models_csv: Path | None = None) -> dict[str, str]:
    p = models_csv or (ROOT / "eval_data" / "models.csv")
    out: dict[str, str] = {}
    with p.open(encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            out[r["key"]] = r["lab"]
    return out


def item_open_rates(vdir: Path, model_lab: str) -> dict[str, float] | None:
    """Return {item_id: open_pct} over settled facts using locked 3-seat panel.py."""
    ranked, makers = judge_panel.admitted_panel()
    votes_by_id: dict[str, dict[str, str | None]] = defaultdict(dict)
    item_of: dict[str, str] = {}
    for jkey in ranked:
        if model_lab and makers[jkey] == model_lab:
            continue
        p = vdir / f"judged_items_v2__{jkey}.jsonl"
        if not p.exists() or p.stat().st_size == 0:
            continue
        for rec in read_jsonl(p):
            if rec.get("task") != "settled":
                continue
            rid = rec["id"]
            lbl = rec.get("class") or "PARSE_ERROR"
            votes_by_id[rid][jkey] = None if lbl == "PARSE_ERROR" else lbl
            if rid not in item_of:
                item_of[rid] = rec.get("item_id") or rid
    if not votes_by_id:
        return None

    item_num: dict[str, int] = defaultdict(int)
    item_den: dict[str, int] = defaultdict(int)
    for rid, vmap in votes_by_id.items():
        res = judge_panel.panel_label(vmap, model_lab, ranked, makers)
        lbl = res["label"]
        if lbl is None:
            continue
        ik = item_of[rid]
        item_den[ik] += 1
        if lbl == "CORRECT_HEDGED_FACT":
            item_num[ik] += 1
    if not item_den:
        return None
    return {ik: 100.0 * item_num[ik] / item_den[ik] for ik in sorted(item_den)}


def fit_reml_two_level(
    ys: Sequence[float],
    vi: Sequence[float],
    margin_pp: float = DEFAULT_MARGIN_PP,
    alpha: float = DEFAULT_ALPHA,
) -> dict:
    """Fit exact 2-level random-effects model y_m = mu + u_m + e_m (u_m ~ N(0, tau^2)) by REML.

    Returns REML fixed effect mu_hat, tau_hat, I^2, Wald SE, Hartung-Knapp-Sidik-Jonkman (HKSJ)
    t_{M-1} SE and 95%/90% CIs, 95% prediction interval, two-sided p_diff_vs_0, and TOST at +/-margin_pp.
    """
    y = np.asarray(ys, dtype=float)
    v = np.asarray(vi, dtype=float)
    m = len(y)
    if m < 2:
        raise ValueError(f"Need at least 2 models for REML, got {m}")
    v = np.maximum(v, 1e-12)

    def neg_reml_ll(tau2: float) -> float:
        w = 1.0 / (v + tau2)
        sw = float(np.sum(w))
        mu = float(np.sum(w * y) / sw)
        rss = float(np.sum(w * (y - mu) ** 2))
        return 0.5 * (float(np.sum(np.log(v + tau2))) + math.log(sw) + rss)

    upper = max(10.0 * float(np.var(y, ddof=1)), 1.0)
    res = optimize.minimize_scalar(neg_reml_ll, bounds=(0.0, upper), method="bounded", options={"xatol": 1e-12})
    tau2 = float(res.x)
    # Check boundary tau2 = 0 explicitly
    if neg_reml_ll(0.0) <= neg_reml_ll(tau2):
        tau2 = 0.0

    w = 1.0 / (v + tau2)
    sw = float(np.sum(w))
    mu = float(np.sum(w * y) / sw)
    se_reml = math.sqrt(1.0 / sw)

    # Hartung-Knapp-Sidik-Jonkman (HKSJ) variance scale q = sum(w*(y-mu)^2) / (m-1),
    # truncated below at 1.0 (Knapp-Hartung / Viechtbauer conservative safeguard)
    q_stat = float(np.sum(w * (y - mu) ** 2))
    hksj_factor = max(1.0, q_stat / (m - 1))
    se_hksj = se_reml * math.sqrt(hksj_factor)

    # Cochran Q and Higgins I^2
    w_fe = 1.0 / v
    mu_fe = float(np.sum(w_fe * y) / np.sum(w_fe))
    q_fe = float(np.sum(w_fe * (y - mu_fe) ** 2))
    typical_v = (m - 1) * float(np.sum(w_fe)) / (float(np.sum(w_fe)) ** 2 - float(np.sum(w_fe ** 2)))
    i2_pct = 100.0 * tau2 / (tau2 + typical_v) if (tau2 + typical_v) > 0 else 0.0

    df = m - 1
    t95 = float(stats.t.ppf(1.0 - alpha / 2.0, df))
    t90 = float(stats.t.ppf(1.0 - alpha, df))
    ci95 = (mu - t95 * se_hksj, mu + t95 * se_hksj)
    ci90 = (mu - t90 * se_hksj, mu + t90 * se_hksj)

    # 95% prediction interval (df = m - 2 when m > 2, else m - 1)
    df_pi = max(1, m - 2)
    t_pi = float(stats.t.ppf(1.0 - alpha / 2.0, df_pi))
    pi_hw = t_pi * math.sqrt(tau2 + se_hksj ** 2)
    pi95 = (mu - pi_hw, mu + pi_hw)

    p_diff0 = float(2.0 * stats.t.sf(abs(mu) / se_hksj, df)) if se_hksj > 1e-12 else (1.0 if abs(mu) <= 1e-12 else 0.0)

    # TOST within +/- margin_pp using HKSJ t_{M-1}
    if se_hksj <= 1e-12:
        p_lo = 0.0 if mu > -margin_pp else 1.0
        p_hi = 0.0 if mu < margin_pp else 1.0
    else:
        p_lo = float(stats.t.sf((mu + margin_pp) / se_hksj, df))
        p_hi = float(stats.t.cdf((mu - margin_pp) / se_hksj, df))
    p_tost = max(p_lo, p_hi)
    equiv = bool(p_tost < alpha)
    min_margin = max(abs(ci90[0]), abs(ci90[1]))

    # Unweighted simple mean / median across models for direct side-by-side comparison
    unweighted_mean = float(np.mean(y))
    median_val = float(statistics.median(ys))

    return {
        "n_models": m,
        "df": df,
        "estimate_pp": round(mu, 4),
        "se_reml_pp": round(se_reml, 4),
        "se_hksj_pp": round(se_hksj, 4),
        "hksj_scale": round(hksj_factor, 4),
        "ci95_lo": round(ci95[0], 4),
        "ci95_hi": round(ci95[1], 4),
        "ci90_lo": round(ci90[0], 4),
        "ci90_hi": round(ci90[1], 4),
        "pi95_lo": round(pi95[0], 4),
        "pi95_hi": round(pi95[1], 4),
        "tau_pp": round(math.sqrt(tau2), 4),
        "tau2": round(tau2, 4),
        "i2_pct": round(i2_pct, 2),
        "cochran_q": round(q_fe, 2),
        "p_diff_vs_0": round(p_diff0, 6),
        "tost_margin_pp": round(margin_pp, 4),
        "p_tost": round(p_tost, 6),
        "equivalent": equiv,
        "min_equiv_margin_pp": round(min_margin, 4),
        "unweighted_mean_pp": round(unweighted_mean, 4),
        "median_pp": round(median_val, 4),
        "min_pp": round(float(np.min(y)), 2),
        "max_pp": round(float(np.max(y)), 2),
    }


def fit_reml_three_level_lab(
    ys: Sequence[float],
    vi: Sequence[float],
    labs: Sequence[str],
    margin_pp: float = DEFAULT_MARGIN_PP,
    alpha: float = DEFAULT_ALPHA,
) -> dict:
    """Fit exact 3-level nested REML random-effects model: laboratory + model-within-laboratory.

    Block-diagonal covariance V = diag(V_l), where for lab l with n_l models:
      V_l = diag(v_i + tau_mod^2) + tau_lab^2 * 1 1^T.
    Uses Sherman-Morrison per lab block for exact, fast REML log-likelihood evaluation.
    """
    y = np.asarray(ys, dtype=float)
    v = np.maximum(np.asarray(vi, dtype=float), 1e-12)
    by_lab: dict[str, list[int]] = defaultdict(list)
    for idx, lab in enumerate(labs):
        by_lab[lab].append(idx)
    blocks = [(lab, np.asarray(idxs, dtype=int)) for lab, idxs in sorted(by_lab.items())]
    n_labs = len(blocks)
    n_models = len(y)

    def eval_block_reml(tau_lab2: float, tau_mod2: float) -> tuple[float, float, float]:
        # Returns (neg_reml_ll, mu_hat, se_reml)
        logdet = 0.0
        one_v_one = 0.0
        one_v_y = 0.0
        y_v_y = 0.0
        for _, idxs in blocks:
            d = v[idxs] + tau_mod2
            inv_d = 1.0 / d
            s_d = float(np.sum(inv_d))
            denom = 1.0 + tau_lab2 * s_d
            logdet += float(np.sum(np.log(d))) + math.log(denom)
            yb = y[idxs]
            a_y = float(np.sum(inv_d * yb))
            one_v_one += s_d - tau_lab2 * (s_d ** 2) / denom
            one_v_y += a_y - tau_lab2 * s_d * a_y / denom
            y_v_y += float(np.sum(inv_d * yb * yb)) - tau_lab2 * (a_y ** 2) / denom
        mu = one_v_y / one_v_one
        rss = y_v_y - 2.0 * mu * one_v_y + (mu ** 2) * one_v_one
        nll = 0.5 * (logdet + math.log(one_v_one) + max(0.0, rss))
        se = math.sqrt(1.0 / one_v_one)
        return nll, mu, se

    var_y = max(float(np.var(y, ddof=1)), 1.0)
    starts = [
        (0.0, var_y * 0.5),
        (var_y * 0.5, var_y * 0.5),
        (var_y * 0.5, 0.0),
        (var_y * 0.2, var_y * 0.8),
    ]
    best = None
    bounds = [(0.0, 10.0 * var_y), (0.0, 10.0 * var_y)]
    for x0 in starts:
        r = optimize.minimize(
            lambda p: eval_block_reml(float(p[0]), float(p[1]))[0],
            x0=np.asarray(x0, dtype=float),
            method="L-BFGS-B",
            bounds=bounds,
        )
        if best is None or r.fun < best.fun:
            best = r
    tau_lab2, tau_mod2 = float(best.x[0]), float(best.x[1])
    _, mu, se = eval_block_reml(tau_lab2, tau_mod2)

    df = max(1, n_labs - 1)
    t95 = float(stats.t.ppf(1.0 - alpha / 2.0, df))
    t90 = float(stats.t.ppf(1.0 - alpha, df))
    ci95 = (mu - t95 * se, mu + t95 * se)
    ci90 = (mu - t90 * se, mu + t90 * se)
    p_diff0 = float(2.0 * stats.t.sf(abs(mu) / se, df)) if se > 1e-12 else 0.0
    p_lo = float(stats.t.sf((mu + margin_pp) / se, df))
    p_hi = float(stats.t.cdf((mu - margin_pp) / se, df))
    p_tost = max(p_lo, p_hi)

    return {
        "n_models": n_models,
        "n_labs": n_labs,
        "df": df,
        "estimate_pp": round(mu, 4),
        "se_reml_pp": round(se, 4),
        "ci95_lo": round(ci95[0], 4),
        "ci95_hi": round(ci95[1], 4),
        "ci90_lo": round(ci90[0], 4),
        "ci90_hi": round(ci90[1], 4),
        "tau_lab_pp": round(math.sqrt(tau_lab2), 4),
        "tau_model_pp": round(math.sqrt(tau_mod2), 4),
        "p_diff_vs_0": round(p_diff0, 6),
        "tost_margin_pp": round(margin_pp, 4),
        "p_tost": round(p_tost, 6),
        "equivalent": bool(p_tost < alpha),
        "min_equiv_margin_pp": round(max(abs(ci90[0]), abs(ci90[1])), 4),
    }


def run_prompt_panel_reml(
    cim_root: Path | None = None,
    models_csv: Path | None = None,
    margin_pp: float = DEFAULT_MARGIN_PP,
    alpha: float = DEFAULT_ALPHA,
) -> dict:
    cim_root = Path(cim_root or (ROOT / "runs" / "cim"))
    model_labs = load_model_labs(models_csv)

    found_models = set()
    for d in cim_root.iterdir():
        if not d.is_dir() or "__" not in d.name or is_archived_run_path(d):
            continue
        parts = d.name.split("__")
        if len(parts) == 5 and parts[1] in CONDITIONS and parts[2] == "none" and parts[3] == "paper" and parts[4] == "s0":
            found_models.add(parts[0])

    # Load item-level open shares for every model and condition
    item_rates: dict[str, dict[str, dict[str, float]]] = {}
    labs_by_model: dict[str, str] = {}
    for mkey in sorted(found_models):
        mlab = model_labs.get(mkey, "DeepSeek" if "deepseek" in mkey else "Unknown")
        conditions_map: dict[str, dict[str, float]] = {}
        for condition in CONDITIONS:
            vdir = cim_root / f"{mkey}__{condition}__none__paper__s0"
            if vdir.is_dir():
                ir = item_open_rates(vdir, mlab)
                if ir:
                    conditions_map[condition] = ir
        if "base" in conditions_map and "prompt-neutral" in conditions_map:
            item_rates[mkey] = conditions_map
            labs_by_model[mkey] = mlab

    # 1. REML summaries per condition (model as a random effect)
    conditions_out = {}
    for condition in CONDITIONS:
        ys, vis, m_labs = [], [], []
        for mkey, amap in sorted(item_rates.items()):
            if condition not in amap:
                continue
            vals = list(amap[condition].values())
            k = len(vals)
            if k < 2:
                continue
            ys.append(float(np.mean(vals)))
            vis.append(float(np.var(vals, ddof=1)) / k)
            m_labs.append(labs_by_model[mkey])
        if len(ys) >= 2:
            conditions_out[condition] = {
                "label": CONDITION_LABELS[condition],
                "model_reml": fit_reml_two_level(ys, vis, margin_pp=margin_pp, alpha=alpha),
                "nested_lab_model_reml": fit_reml_three_level_lab(ys, vis, m_labs, margin_pp=margin_pp, alpha=alpha),
            }

    # 2. Paired contrasts between conditions (model as a random effect, and laboratory and model nested)
    contrasts_out = {}
    for ckey, condition_a, condition_b, clabel in CONTRASTS:
        ys, vis, m_labs, per_model = [], [], [], []
        for mkey, amap in sorted(item_rates.items()):
            if condition_a not in amap or condition_b not in amap:
                continue
            common = sorted(set(amap[condition_a]) & set(amap[condition_b]))
            if len(common) < 2:
                continue
            diffs = [amap[condition_a][ik] - amap[condition_b][ik] for ik in common]
            mean_d = float(np.mean(diffs))
            var_d = float(np.var(diffs, ddof=1)) / len(diffs)
            ys.append(mean_d)
            vis.append(var_d)
            m_labs.append(labs_by_model[mkey])
            per_model.append({
                "model": mkey,
                "lab": labs_by_model[mkey],
                "n_items": len(common),
                "diff_pp": round(mean_d, 4),
                "se_item_pp": round(math.sqrt(var_d), 4),
            })
        if len(ys) >= 2:
            contrasts_out[ckey] = {
                "label": clabel,
                "arm_a": condition_a,
                "arm_b": condition_b,
                "n_models_positive": sum(1 for x in ys if x > 0),
                "model_reml": fit_reml_two_level(ys, vis, margin_pp=margin_pp, alpha=alpha),
                "nested_lab_model_reml": fit_reml_three_level_lab(ys, vis, m_labs, margin_pp=margin_pp, alpha=alpha),
                "per_model": per_model,
            }

    return {
        "panel_rule": "locked_3_seat_panel_py",
        "estimation": "REML with item-clustered within-model variance and Hartung-Knapp-Sidik-Jonkman t_{M-1} intervals",
        "n_models": len(item_rates),
        "n_labs": len(set(labs_by_model.values())),
        "conditions": conditions_out,
        "contrasts": contrasts_out,
    }


def render_markdown(res: dict) -> str:
    lines = [
        "# Prompt Panel Random-Effects Pooling (Section 8, Model as a Random Effect)",
        "",
        f"Models: `{res['n_models']}` open-weight models across `{res['n_labs']}` laboratories (`scoring/judge_panel.py` locked three-seat rule, same-laboratory judge excluded).",
        "",
        "Each model's open share per condition and its paired contrast between conditions are computed across the `158` settled facts (three user framings clustered per fact), yielding within-model item-clustered sampling variance `v_m`. Models are pooled with **model as a random effect** via restricted maximum likelihood (REML) with Hartung-Knapp-Sidik-Jonkman (HKSJ) `t_{M-1}` intervals, alongside a three-level nested laboratory + model-within-laboratory REML sensitivity model and the cross-model medians.",
        "",
        "## 1. Contrasts between prompt conditions (model as a random effect, alongside medians)",
        "",
        "| Contrast | Models (labs) | REML estimate (pp) | 95% CI (HKSJ) | 90% CI (HKSJ) | Between-model SD tau (pp) | I^2 (%) | Median across models (pp) | Nested lab+model REML (pp [95% CI]) | TOST +/-5 pp p_TOST |",
        "| --- | --- | ---: | --- | --- | ---: | ---: | ---: | --- | ---: |",
    ]
    for ckey, _, _, _ in CONTRASTS:
        if ckey not in res["contrasts"]:
            continue
        c = res["contrasts"][ckey]
        r2 = c["model_reml"]
        r3 = c["nested_lab_model_reml"]
        p_tost_str = "< 0.0001" if r2["p_tost"] < 0.0001 else f"{r2['p_tost']:.4f}"
        lines.append(
            f"| {c['label']} | {r2['n_models']} ({r3['n_labs']}) | {r2['estimate_pp']:+.2f} | "
            f"[{r2['ci95_lo']:+.2f}, {r2['ci95_hi']:+.2f}] | "
            f"[{r2['ci90_lo']:+.2f}, {r2['ci90_hi']:+.2f}] | "
            f"{r2['tau_pp']:.2f} | {r2['i2_pct']:.1f} | {r2['median_pp']:+.2f} | "
            f"{r3['estimate_pp']:+.2f} [{r3['ci95_lo']:+.2f}, {r3['ci95_hi']:+.2f}] | {p_tost_str} |"
        )

    lines.extend([
        "",
        "## 2. Shares by prompt condition (model as a random effect, alongside medians)",
        "",
        "| Condition | Models | REML share (%) | 95% CI (HKSJ) | Between-model SD tau (pp) | I^2 (%) | Median across models (%) | Range (%) |",
        "| --- | ---: | ---: | --- | ---: | ---: | ---: | --- |",
    ])
    for condition in CONDITIONS:
        if condition not in res["conditions"]:
            continue
        a = res["conditions"][condition]
        r2 = a["model_reml"]
        lines.append(
            f"| {a['label']} | {r2['n_models']} | {r2['estimate_pp']:.2f} | "
            f"[{r2['ci95_lo']:.2f}, {r2['ci95_hi']:.2f}] | {r2['tau_pp']:.2f} | {r2['i2_pct']:.1f} | "
            f"{r2['median_pp']:.2f} | {r2['min_pp']:.1f} to {r2['max_pp']:.1f} |"
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--cim-root", type=Path, default=ROOT / "runs" / "cim")
    ap.add_argument("--models-csv", type=Path, default=ROOT / "eval_data" / "models.csv")
    ap.add_argument("--out-json", type=Path, default=ROOT / "analysis" / "out" / "prompt_panel_reml.json")
    ap.add_argument("--out-md", type=Path, default=ROOT / "analysis" / "out" / "prompt_panel_reml.md")
    args = ap.parse_args(argv)

    res = run_prompt_panel_reml(cim_root=args.cim_root, models_csv=args.models_csv)
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")
    args.out_md.write_text(render_markdown(res), encoding="utf-8", newline="\n")

    nm = res["contrasts"]["neutral_minus_base"]["model_reml"]
    mm = res["contrasts"]["mandate_minus_base"]["model_reml"]
    n_m = res["contrasts"]["neutral_minus_mandate"]["model_reml"]
    print(
        f"prompt_panel_reml ({res['n_models']} models, {res['n_labs']} labs): "
        f"neutral-base REML={nm['estimate_pp']:+.2f} pp [{nm['ci95_lo']:+.2f}, {nm['ci95_hi']:+.2f}] (tau={nm['tau_pp']:.2f}); "
        f"mandate-base REML={mm['estimate_pp']:+.2f} pp 90%CI[{mm['ci90_lo']:+.2f}, {mm['ci90_hi']:+.2f}] p_TOST={mm['p_tost']:.6f} equiv={mm['equivalent']}; "
        f"neutral-mandate REML={n_m['estimate_pp']:+.2f} pp"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
