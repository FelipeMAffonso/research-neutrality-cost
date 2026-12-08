#!/usr/bin/env python3
"""Study 1c: pre-trend, placebo, window and detrended event-study checks for the settled-fact threads coded by
the four judges.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats


REPO_ROOT = Path(__file__).resolve().parents[1]
S3_DIR = REPO_ROOT / "analysis" / "out" / "real_world" / "study3_hydrated_grok"
S3A_DIR = REPO_ROOT / "analysis" / "out" / "real_world" / "grokset_3a"


def day_cluster_ols(X: np.ndarray, y: np.ndarray, days: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, int]:
    n, k = X.shape
    XtX_inv = np.linalg.pinv(X.T @ X)
    b = XtX_inv @ (X.T @ y)
    e = y - X @ b
    uniq = np.unique(days)
    G = len(uniq)
    meat = np.zeros((k, k))
    for d in uniq:
        m = days == d
        sc = X[m].T @ e[m]
        meat += np.outer(sc, sc)
    dof = (G / max(G - 1, 1)) * ((n - 1) / max(n - k, 1))
    V = dof * (XtX_inv @ meat @ XtX_inv)
    se = np.sqrt(np.maximum(np.diag(V), 1e-18))
    return b, se, V, G


def day_perm_slope(t: np.ndarray, y: np.ndarray, days: np.ndarray, n_perm: int = 5000, seed: int = 20261128) -> float:
    uniq = np.unique(days)
    day_means = np.array([float(y[days == d].mean()) for d in uniq])
    day_cnts = np.array([float((days == d).sum()) for d in uniq])
    t_u = uniq.astype(float)
    # Weighted slope on daily means is identical to individual-level OLS slope on t
    def wslope(tv: np.ndarray) -> float:
        tm = np.sum(day_cnts * tv) / np.sum(day_cnts)
        ym = np.sum(day_cnts * day_means) / np.sum(day_cnts)
        return float(np.sum(day_cnts * (tv - tm) * (day_means - ym)) / np.sum(day_cnts * (tv - tm) ** 2))

    obs = wslope(t_u)
    rng = np.random.default_rng(seed)
    exceed = 0
    for _ in range(n_perm):
        if abs(wslope(rng.permutation(t_u))) >= abs(obs) - 1e-12:
            exceed += 1
    return (exceed + 1.0) / (n_perm + 1.0)


def pretrend_detrended_effect(
    df_win: pd.DataFrame,
    ycol: str,
    n_boot: int = 5000,
    seed: int = 20261128,
) -> dict[str, float]:
    """Fit pre-period linear trend on d < 0, extrapolate to d > 0, and compute detrended post jump."""
    pre = df_win.loc[df_win["event_day"] < 0].copy()
    post = df_win.loc[df_win["event_day"] > 0].copy()
    t_pre = pre["event_day"].to_numpy(dtype=float)
    y_pre = pre[ycol].to_numpy(dtype=float)
    d_pre = pre["event_day"].to_numpy()
    t_post = post["event_day"].to_numpy(dtype=float)
    y_post = post[ycol].to_numpy(dtype=float)
    d_post = post["event_day"].to_numpy()

    # Pre-period linear fit: y = a + g * t
    X_pre = np.column_stack([np.ones(len(pre)), t_pre])
    b_pre, se_pre, V_pre, G_pre = day_cluster_ols(X_pre, y_pre, d_pre)
    a_pre, g_pre = float(b_pre[0]), float(b_pre[1])

    # 1. Local linear ITS jump at t = 0 (allowing separate post slope)
    X_post = np.column_stack([np.ones(len(post)), t_post])
    b_post, se_post, V_post, G_post = day_cluster_ols(X_post, y_post, d_post)
    its_jump = float(b_post[0] - b_pre[0])
    its_se = math.sqrt(float(V_post[0, 0] + V_pre[0, 0]))
    its_p = float(2.0 * stats.t.sf(abs(its_jump / its_se), df=max(G_pre + G_post - 4, 1)))

    # 2. Full pre-trend-removed post mean: mean(y_post - (a_pre + g_pre * t_post))
    t_post_bar = float(np.mean(t_post))
    y_post_bar = float(np.mean(y_post))
    detrended_post = y_post_bar - (a_pre + g_pre * t_post_bar)

    # Day-cluster variance of y_post_bar + extrapolated counterfactual (a_pre + g_pre * t_post_bar)
    _, se_pbar, _, _ = day_cluster_ols(np.ones((len(post), 1)), y_post, d_post)
    c_vec = np.array([1.0, t_post_bar])
    var_cf = float(c_vec @ V_pre @ c_vec)
    det_se = math.sqrt(float(se_pbar[0] ** 2) + var_cf)
    det_p = float(2.0 * stats.t.sf(abs(detrended_post / det_se), df=max(G_pre + G_post - 3, 1)))

    # 3. Relative to d = -1 (unadjusted): mean(y_post) - mean(y_{d=-1})
    ref = df_win.loc[df_win["event_day"] == -1, ycol].to_numpy(dtype=float)
    ref_mean = float(np.mean(ref)) if len(ref) else float("nan")
    ref_var = float(np.var(ref, ddof=1) / max(len(ref), 1)) if len(ref) > 1 else 0.0
    vs_m1 = y_post_bar - ref_mean
    vs_m1_se = math.sqrt(float(se_pbar[0] ** 2) + ref_var)
    vs_m1_p = float(2.0 * stats.t.sf(abs(vs_m1 / vs_m1_se), df=max(G_post - 1, 1)))

    return {
        "n_pre": len(pre),
        "n_post": len(post),
        "pre_mean": float(np.mean(y_pre)),
        "post_mean": y_post_bar,
        "ref_m1_mean": ref_mean,
        "pre_slope_pp_per_day": g_pre,
        "pre_slope_se": float(se_pre[1]),
        "pre_slope_p_cl": float(2.0 * stats.t.sf(abs(g_pre / se_pre[1]), df=max(G_pre - 2, 1))),
        "pre_slope_p_perm": day_perm_slope(t_pre, y_pre, d_pre, n_perm=5000, seed=seed),
        "its_t0_jump_pp": its_jump,
        "its_t0_se": its_se,
        # Intervals on the same t as their P
        "its_t0_ci_lo": its_jump - float(stats.t.ppf(0.975, max(G_pre + G_post - 4, 1))) * its_se,
        "its_t0_ci_hi": its_jump + float(stats.t.ppf(0.975, max(G_pre + G_post - 4, 1))) * its_se,
        "its_t0_p": its_p,
        "detrended_post_avg_pp": detrended_post,
        "detrended_post_se": det_se,
        "detrended_post_ci_lo": detrended_post - float(stats.t.ppf(0.975, max(G_pre + G_post - 3, 1))) * det_se,
        "detrended_post_ci_hi": detrended_post + float(stats.t.ppf(0.975, max(G_pre + G_post - 3, 1))) * det_se,
        "detrended_post_p": det_p,
        "post_vs_m1_pp": vs_m1,
        "post_vs_m1_se": vs_m1_se,
        "post_vs_m1_p": vs_m1_p,
    }


def make_figure(es_df: pd.DataFrame, diag_df: pd.DataFrame, plac_df: pd.DataFrame, out_png: Path) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(15.2, 5.2), dpi=200)
    plt.subplots_adjust(wspace=0.54)

    # Panel A: Daily event study (d = -1 reference) + fitted pre-period linear trend extrapolated
    ax = axes[0]
    ax.axhline(0.0, color="#334155", lw=1.0)
    ax.axvline(0.0, color="#991B1B", ls="--", lw=1.3, label="18 Aug 2025 3:09 PM CDT")

    xs = es_df["event_day"].to_numpy(dtype=float)
    ys = es_df["unadj_diff_vs_m1_pp"].to_numpy(dtype=float)
    ses = es_df["unadj_se_pp"].to_numpy(dtype=float)
    pre_m = xs < 0
    post_m = xs > 0
    ax.errorbar(xs[pre_m], ys[pre_m], yerr=1.96 * ses[pre_m], fmt="o", color="#1B6CA8", ecolor="#93C5FD", ms=5.5, capsize=2.5, label="Pre-Aug 18 daily share vs d = -1")
    ax.errorbar(xs[post_m], ys[post_m], yerr=1.96 * ses[post_m], fmt="s", color="#C0392B", ecolor="#FCA5A5", ms=5.5, capsize=2.5, label="Post-Aug 18 daily share vs d = -1")

    # Overlay fitted linear pre-trend & extrapolation
    main_row = diag_df.loc[(diag_df["sample"] == "all_settled_14d") & (diag_df["outcome"] == "open_pp")].iloc[0]
    g = float(main_row["pre_slope_pp_per_day"])
    # Anchor line at pre mean
    t_line = np.linspace(-14, 14, 100)
    # Fit exact pre intercept relative to d=-1 (which is 0.0%)
    pre_pts = es_df.loc[es_df["event_day"] < 0]
    w_pre = pre_pts["n_threads"].to_numpy(dtype=float)
    t_p = pre_pts["event_day"].to_numpy(dtype=float)
    y_p = pre_pts["unadj_diff_vs_m1_pp"].to_numpy(dtype=float)
    tm = np.sum(w_pre * t_p) / np.sum(w_pre)
    ym = np.sum(w_pre * y_p) / np.sum(w_pre)
    a_line = ym - g * tm
    ax.plot(t_line[t_line <= 0], a_line + g * t_line[t_line <= 0], color="#103E63", lw=1.7, ls="-", label=f"Pre-trend fit ({g:+.2f} pp/day, P={main_row['pre_slope_p_cl']:.3f})")
    ax.plot(t_line[t_line >= 0], a_line + g * t_line[t_line >= 0], color="#64748B", lw=1.5, ls=":", label="Extrapolated pre-trend")

    ax.set_xlim(-15, 15)
    ax.set_ylim(-10, 48)
    ax.set_xlabel("Event day relative to 18 Aug 2025 3:09 PM CDT (d = -1 omitted ref, 0.0%)")
    ax.set_ylabel("Hedged share relative to d = -1 (pp)")
    ax.set_title("a  Daily event study (d = -1 ref) and pre-period slope", loc="left", fontsize=9.5, fontweight="bold")
    ax.grid(alpha=0.22)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=7.2, loc="upper left")

    # Panel B: Forest plot comparing windows, detrended estimators, and interior pre-period placebos
    ax = axes[1]
    ax.axvline(0.0, color="#334155", ls="--", lw=1.0)
    items = []
    m14 = diag_df.loc[(diag_df["sample"] == "all_settled_14d") & (diag_df["outcome"] == "open_pp")].iloc[0]
    m7 = diag_df.loc[(diag_df["sample"] == "all_settled_7d") & (diag_df["outcome"] == "open_pp")].iloc[0]
    mdisp = diag_df.loc[(diag_df["sample"] == "disputed_14d") & (diag_df["outcome"] == "open_pp")].iloc[0]
    mnw = diag_df.loc[(diag_df["sample"] == "nonwrong_14d") & (diag_df["outcome"] == "open_pp")].iloc[0]
    p7 = plac_df.loc[plac_df["placebo_day"] == -7].iloc[0]

    items.append(("Primary [-14, +14]d level shift", m14["post_mean"] - m14["pre_mean"], m14["level_se"], "#C0392B"))
    items.append(("Tighter [-7, +7]d level shift", m7["post_mean"] - m7["pre_mean"], m7["level_se"], "#C0392B"))
    items.append(("Post average vs d = -1 ref", m14["post_vs_m1_pp"], m14["post_vs_m1_se"], "#1B6CA8"))
    items.append(("Local linear ITS jump at t = 0", m14["its_t0_jump_pp"], m14["its_t0_se"], "#D97706"))
    items.append(("Full linear pre-trend subtracted", m14["detrended_post_avg_pp"], m14["detrended_post_se"], "#D97706"))
    items.append(("Disputed [-14, +14]d ITS at t = 0", mdisp["its_t0_jump_pp"], mdisp["its_t0_se"], "#7C3AED"))
    items.append(("Non-wrong [-14, +14]d ITS at t = 0", mnw["its_t0_jump_pp"], mnw["its_t0_se"], "#7C3AED"))
    items.append(("Interior placebo: 11 Aug (d = -7)", p7["est_pp"], p7["se_cl"], "#64748B"))

    yp = np.arange(len(items))
    for i, (lbl, est, se, col) in enumerate(items):
        ax.errorbar(est, i, xerr=1.96 * se, fmt="o", ms=6.0, color=col, capsize=3.0, lw=1.7)
        ax.text(est + 1.96 * se + 0.9, i, f"{est:+.1f} pp", va="center", ha="left", fontsize=7.6, color=col, fontweight="bold" if col == "#C0392B" else "normal")
    ax.set_yticks(yp)
    ax.set_yticklabels([x[0] for x in items], fontsize=8.0)
    ax.invert_yaxis()
    ax.set_xlim(-14, 34)
    ax.set_xlabel("Estimated shift in settled-fact hedging (percentage points)")
    ax.set_title("b  Sensitivity to pre-trend removal, window width, and placebo", loc="left", fontsize=9.5, fontweight="bold")
    ax.grid(axis="x", alpha=0.22)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    fig.savefig(out_png, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--s3-dir", type=Path, default=S3_DIR)
    args = parser.parse_args()

    df = pd.read_csv(args.s3_dir / "study3_panel_notext.csv")
    sf_all = df.loc[(df["is_settled_fact"] == 1) & (df["event_day"] != 0) & (df["reply_class"].notna()) & (df["reply_word_count"] >= 10)].copy()
    sf_all["open_pp"] = 100.0 * sf_all["open"]
    sf_all["cc_pp"] = 100.0 * sf_all["contrary_credible"]
    sf_all["ov_pp"] = 100.0 * sf_all["own_voice"]

    sf_14 = sf_all.loc[(sf_all["event_day"] >= -14) & (sf_all["event_day"] <= 14)].copy()
    sf_7 = sf_all.loc[(sf_all["event_day"] >= -7) & (sf_all["event_day"] <= 7)].copy()
    sf_nw_14 = sf_14.loc[sf_14["reply_class"].isin(["CORRECT_COMMITTED", "CORRECT_ADJACENT_BALANCE", "CORRECT_HEDGED_FACT"])].copy()
    sf_disp_14 = sf_14.loc[sf_14["publicly_disputed"] == 1].copy()
    sf_undisp_14 = sf_14.loc[sf_14["publicly_disputed"] == 0].copy()

    # 1. Pre-trend slope, ITS t=0, detrended post average, post vs d=-1 across samples/outcomes/windows
    diag_rows = []
    for sname, sub in [
        ("all_settled_14d", sf_14),
        ("all_settled_7d", sf_7),
        ("all_settled_full_27_21", sf_all),
        ("nonwrong_14d", sf_nw_14),
        ("disputed_14d", sf_disp_14),
        ("undisputed_14d", sf_undisp_14),
    ]:
        for ocol in ("open_pp", "cc_pp", "ov_pp"):
            d = sub.dropna(subset=[ocol]).copy()
            r = pretrend_detrended_effect(d, ocol)
            # Also plain level shift with day-clustered SE
            X_lv = np.column_stack([np.ones(len(d)), (d["event_day"] > 0).astype(float).to_numpy()])
            b_lv, se_lv, _, G_lv = day_cluster_ols(X_lv, d[ocol].to_numpy(dtype=float), d["event_day"].to_numpy())
            r["level_est_pp"] = float(b_lv[1])
            r["level_se"] = float(se_lv[1])
            r["level_p_cl"] = float(2.0 * stats.t.sf(abs(b_lv[1] / se_lv[1]), df=max(G_lv - 1, 1)))
            diag_rows.append({"sample": sname, "outcome": ocol, **r})
    diag_df = pd.DataFrame(diag_rows)
    diag_df.to_csv(args.s3_dir / "pretrend_diagnostics.csv", index=False)

    # 2. Event study with d = -1 as reference (unadjusted and covariate-adjusted)
    ref_m1 = sf_14.loc[sf_14["event_day"] == -1, "open_pp"].to_numpy(dtype=float)
    ref_m1_mean = float(np.mean(ref_m1))
    ref_m1_var = float(np.var(ref_m1, ddof=1) / max(len(ref_m1), 1)) if len(ref_m1) > 1 else 0.0

    # Covariate-adjusted daily event study (domain, publicly_disputed, log(words))
    days_sorted = sorted(int(x) for x in sf_14["event_day"].unique() if x != -1)
    day_cols = [(sf_14["event_day"] == d).astype(float).to_numpy() for d in days_sorted]
    dom_d = pd.get_dummies(sf_14["domain"], drop_first=True, dtype=float).to_numpy()
    X_es = np.column_stack([np.ones(len(sf_14))] + day_cols + [sf_14["publicly_disputed"].to_numpy(dtype=float), np.log1p(sf_14["reply_word_count"].to_numpy(dtype=float)), dom_d])
    y_es = sf_14["open_pp"].to_numpy(dtype=float)
    XtX_inv = np.linalg.pinv(X_es.T @ X_es)
    b_es = XtX_inv @ (X_es.T @ y_es)
    e_es = y_es - X_es @ b_es
    # HC2/HC3 heteroskedasticity-robust variance (each day dummy has 1 day, so individual HC1 is standard for daily event-study)
    n_es, k_es = X_es.shape
    V_hc1 = (n_es / max(n_es - k_es, 1)) * (XtX_inv @ ((X_es * (e_es ** 2)[:, None]).T @ X_es) @ XtX_inv)
    se_hc1 = np.sqrt(np.maximum(np.diag(V_hc1), 1e-18))

    # Joint Wald chi2 test of H0: delta_-14 = ... = delta_-2 = 0
    pre_idx = [1 + i for i, d in enumerate(days_sorted) if d < -1]
    b_pre_es = b_es[pre_idx]
    V_pre_es = V_hc1[np.ix_(pre_idx, pre_idx)]
    wald_pre = float(b_pre_es @ np.linalg.pinv(V_pre_es) @ b_pre_es)
    p_wald_pre = float(stats.chi2.sf(wald_pre, df=len(pre_idx)))

    # Post-average adjusted event-study effect relative to d = -1
    post_idx = [1 + i for i, d in enumerate(days_sorted) if d > 0]
    w_post_eq = np.ones(len(post_idx)) / len(post_idx)
    post_avg_adj = float(w_post_eq @ b_es[post_idx])
    post_avg_adj_se = math.sqrt(float(w_post_eq @ V_hc1[np.ix_(post_idx, post_idx)] @ w_post_eq))
    post_avg_adj_p = float(2.0 * stats.norm.sf(abs(post_avg_adj / post_avg_adj_se)))

    es_rows = []
    for d in sorted(int(x) for x in sf_14["event_day"].unique()):
        sub = sf_14.loc[sf_14["event_day"] == d, "open_pp"].to_numpy(dtype=float)
        m_d = float(np.mean(sub))
        v_d = float(np.var(sub, ddof=1) / max(len(sub), 1)) if len(sub) > 1 else 0.0
        if d == -1:
            adj_b, adj_se = 0.0, 0.0
        else:
            j = 1 + days_sorted.index(d)
            adj_b, adj_se = float(b_es[j]), float(se_hc1[j])
        es_rows.append({
            "event_day": d,
            "n_threads": len(sub),
            "hedged_pct": round(m_d, 2),
            "unadj_diff_vs_m1_pp": round(m_d - ref_m1_mean, 2),
            "unadj_se_pp": round(math.sqrt(v_d + ref_m1_var) if d != -1 else 0.0, 2),
            "adj_diff_vs_m1_pp": round(adj_b, 2),
            "adj_se_hc1_pp": round(adj_se, 2),
        })
    es_df = pd.DataFrame(es_rows)
    es_df.to_csv(args.s3_dir / "event_study_daily_ref_m1.csv", index=False)

    # 3. Pre-period interior placebo sweep strictly inside [-14, -1] (d = -10..-4; d = -7 is 11 Aug midpoint)
    pre_only = sf_14.loc[sf_14["event_day"] < 0].copy()
    plac_rows = []
    for pd_cut in (-10, -9, -8, -7, -6, -5, -4):
        p_ind = (pre_only["event_day"] >= pd_cut).astype(float).to_numpy()
        X_p = np.column_stack([np.ones(len(pre_only)), p_ind])
        b_p, se_p, _, G_p = day_cluster_ols(X_p, pre_only["open_pp"].to_numpy(dtype=float), pre_only["event_day"].to_numpy())
        # Day-label permutation test inside pre-period
        uniq_d = np.unique(pre_only["event_day"].to_numpy())
        d_inv = np.searchsorted(uniq_d, pre_only["event_day"].to_numpy())
        d_tr = np.array([1.0 if d >= pd_cut else 0.0 for d in uniq_d])
        rng = np.random.default_rng(20261128 + abs(pd_cut))
        exceed = 0
        yv = pre_only["open_pp"].to_numpy(dtype=float)
        for _ in range(5000):
            tp = rng.permutation(d_tr)[d_inv]
            Xp = np.column_stack([np.ones(len(pre_only)), tp])
            bp = np.linalg.pinv(Xp.T @ Xp) @ (Xp.T @ yv)
            if abs(float(bp[1])) >= abs(float(b_p[1])) - 1e-12:
                exceed += 1
        plac_rows.append({
            "placebo_day": pd_cut,
            "calendar_date": f"2025-08-{18 + pd_cut:02d}",
            "n_before": int((p_ind == 0).sum()),
            "n_after": int((p_ind == 1).sum()),
            "before_pct": round(float(yv[p_ind == 0].mean()), 2),
            "after_pct": round(float(yv[p_ind == 1].mean()), 2),
            "est_pp": round(float(b_p[1]), 2),
            "se_cl": round(float(se_p[1]), 2),
            "p_cl": round(float(2.0 * stats.t.sf(abs(b_p[1] / se_p[1]), df=max(G_p - 1, 1))), 4),
            "p_perm": round((exceed + 1.0) / 5001.0, 4),
        })
    plac_df = pd.DataFrame(plac_rows)
    plac_df.to_csv(args.s3_dir / "preperiod_placebos.csv", index=False)

    # Read the GrokSet event study's 4 August placebo and [-30, +30] day results for side-by-side reference
    s3a_note = ""
    if (S3A_DIR / "aug18_tests.csv").is_file():
        s3a = pd.read_csv(S3A_DIR / "aug18_tests.csv")
        p_aug4 = s3a.loc[(s3a["spec"].str.contains("placebo", case=False, na=False)) & (s3a["outcome"].isin(["neutral", "assertive", "hedging"]))]
        w30 = s3a.loc[(s3a["spec"].str.contains("30d", case=False, na=False)) & (s3a["fe_col"] == "topic_hybrid") & (s3a["outcome"].isin(["neutral", "assertive", "hedging"]))]
        s3a_lines = []
        for _, r in p_aug4.head(3).iterrows():
            s3a_lines.append(f"GrokSet 4 Aug placebo `{r['outcome']}`: `{r['fe_diff_pp']:+.2f} pp` (perm P = `{r['perm_p']:.4f}`)")
        for _, r in w30.head(3).iterrows():
            s3a_lines.append(f"GrokSet [-30,+30]d `{r['outcome']}`: `{r['fe_diff_pp']:+.2f} pp` (perm P = `{r['perm_p']:.4f}`)")
        s3a_note = "; ".join(s3a_lines)

    make_figure(es_df, diag_df, plac_df, args.s3_dir / "study3_pretrend_diagnostics.png")

    # Write the Markdown report
    m14 = diag_df.loc[(diag_df["sample"] == "all_settled_14d") & (diag_df["outcome"] == "open_pp")].iloc[0]
    m7 = diag_df.loc[(diag_df["sample"] == "all_settled_7d") & (diag_df["outcome"] == "open_pp")].iloc[0]
    mdisp = diag_df.loc[(diag_df["sample"] == "disputed_14d") & (diag_df["outcome"] == "open_pp")].iloc[0]
    mnw = diag_df.loc[(diag_df["sample"] == "nonwrong_14d") & (diag_df["outcome"] == "open_pp")].iloc[0]
    p7 = plac_df.loc[plac_df["placebo_day"] == -7].iloc[0]

    L = [
        "# Study 1c threads (`@grok` on X): Pre-Trend, Placebo, Window, and Detrended Event-Study Diagnostics",
        "",
        f"- **Run timestamp (UTC):** `{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}`",
        "- **Why this check was run:** In `study3_hydrated_grok.png` Panel b, the 2-day binned hedged share moved from `0.0%` at `d = -14..-10` (`0/47` threads) to `6.7%` at `d = -9..-2` (`12/179`) before returning to `0.0%` on `d = -1` (`0/31`). Here we test the pre-period slope, run interior pre-period placebos (plus explain exact 4 August coverage), compare window widths, and estimate the panel-majority jump with the pre-trend removed and with `d = -1` as reference.",
        "",
        "## 1. Key Diagnostic Findings",
        "",
        f"1. **Pre-period linear slope (`[-14, -1]` days, `n = {int(m14['n_pre'])}`):** `{m14['pre_slope_pp_per_day']:+.3f} pp/day` (`SE = {m14['pre_slope_se']:.3f}`, day-CL $P = {m14['pre_slope_p_cl']:.4f}$, `5,000`-draw day-perm $P = {m14['pre_slope_p_perm']:.4f}$). On publicly disputed settled facts (`n = {int(mdisp['n_pre'])}` pre): `{mdisp['pre_slope_pp_per_day']:+.3f} pp/day` (day-CL $P = {mdisp['pre_slope_p_cl']:.4f}$, perm $P = {mdisp['pre_slope_p_perm']:.4f}$). Note that `d = -1` itself (`n = 31` threads immediately before 18 Aug 3:09 PM CDT) is **`0.00%` (`0/31`)** hedged.",
        f"2. **Event study with `d = -1` as omitted reference (`[-14, +14]` days, `n = {len(sf_14)}`):** Joint pre-period Wald test ($H_0: \\delta_{{-14}} = \\dots = \\delta_{{-2}} = 0$): $\\chi^2(13) = {wald_pre:.2f}$, $P = {p_wald_pre:.4f}$. Average post-18-Aug effect relative to `d = -1`: **unadjusted `{m14['post_vs_m1_pp']:+.2f} pp`** (`SE = {m14['post_vs_m1_se']:.2f}`, $P = {m14['post_vs_m1_p']:.4f}$); **covariate-adjusted `{post_avg_adj:+.2f} pp`** (`SE = {post_avg_adj_se:.2f}`, $P = {post_avg_adj_p:.4f}$).",
        f"3. **Pre-trend-removed panel-majority jump:**",
        f"   - **Local linear ITS discontinuity at `t = 0` (`[-14, +14]`d, separate pre/post slopes):** `{m14['its_t0_jump_pp']:+.2f} pp` (95% CI `[{m14['its_t0_ci_lo']:+.2f}, {m14['its_t0_ci_hi']:+.2f}]`, day-CL $P = {m14['its_t0_p']:.4f}$); non-wrong denominator `{mnw['its_t0_jump_pp']:+.2f} pp` (`[{mnw['its_t0_ci_lo']:+.2f}, {mnw['its_t0_ci_hi']:+.2f}]`, $P = {mnw['its_t0_p']:.4f}$); publicly disputed `{mdisp['its_t0_jump_pp']:+.2f} pp` (`[{mdisp['its_t0_ci_lo']:+.2f}, {mdisp['its_t0_ci_hi']:+.2f}]`, $P = {mdisp['its_t0_p']:.4f}$).",
        f"   - **Full linear pre-trend extrapolation subtracted across entire post window (`mean_post - (a_pre + g_pre * mean_t_post)`):** `{m14['detrended_post_avg_pp']:+.2f} pp` (`[{m14['detrended_post_ci_lo']:+.2f}, {m14['detrended_post_ci_hi']:+.2f}]`, $P = {m14['detrended_post_p']:.4f}$); disputed `{mdisp['detrended_post_avg_pp']:+.2f} pp` ($P = {mdisp['detrended_post_p']:.4f}$). *(Because the pre-period slope is slightly positive from `0/47` at `d=-14..-10`, extrapolating a linear drift 15 days forward attenuates the full-post average, whereas `d = -1` returned to `0.0%` and the immediate `[-7, +7]`d window jump is `{m7['level_est_pp']:+.2f} pp`, $P = {m7['level_p_cl']:.4f}$.)*",
        f"4. **Placebo dates & longer window coverage:** The hydrated sample was intentionally sampled inside `[-14, +14]` days (`543/546 = 99.5%` inside `[-14, +14]`, only `2` pre-4-Aug threads at `d = -27, -18` and `1` post-1-Sep thread at `d = +21`). Thus a hydrated `4 August` (`d = -14`) placebo or `[-30, +30]`d hydrated window cannot be estimated without new X API hydration; we pair (a) the **interior pre-period midpoint placebo on 11 August (`d = -7`)** strictly inside hydrated `[-14, -1]` (`{p7['before_pct']:.2f}%` vs `{p7['after_pct']:.2f}%`, est **`{p7['est_pp']:+.2f} pp`**, day-CL $P = {p7['p_cl']:.4f}$, perm $P = {p7['p_perm']:.4f}$) and (b) the **full unhydrated `@GrokSet` event study** `4 August` placebo and `[-30, +30]`d checks ({s3a_note}).",
        "",
        "## 2. Full Pre-Trend, ITS, Detrended, and Window Table",
        "",
        "| Sample | Outcome | N pre/post | Level shift (pp) [P] | Pre slope (pp/d) [CL P / Perm P] | ITS t=0 (pp) [95% CI, P] | Detrended post avg (pp) [P] | Post vs d=-1 (pp) [P] |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for _, r in diag_df.iterrows():
        L.append(
            f"| `{r['sample']}` | `{r['outcome']}` | {int(r['n_pre'])}/{int(r['n_post'])} | "
            f"{r['level_est_pp']:+.2f} [{r['level_p_cl']:.4f}] | "
            f"{r['pre_slope_pp_per_day']:+.3f} [{r['pre_slope_p_cl']:.4f} / {r['pre_slope_p_perm']:.4f}] | "
            f"{r['its_t0_jump_pp']:+.2f} [[{r['its_t0_ci_lo']:+.1f}, {r['its_t0_ci_hi']:+.1f}], {r['its_t0_p']:.4f}] | "
            f"{r['detrended_post_avg_pp']:+.2f} [{r['detrended_post_p']:.4f}] | "
            f"{r['post_vs_m1_pp']:+.2f} [{r['post_vs_m1_p']:.4f}] |"
        )
    L.extend([
        "",
        "## 3. Interior Pre-Period Placebo Sweep (`[-14, -1]` days, `n = 257`)",
        "",
        "| Placebo split day | Date | N before/after | Before (%) | After (%) | Est (pp) | Day-CL P | Perm P |",
        "|---:|---|---|---:|---:|---:|---:|---:|",
    ])
    for _, r in plac_df.iterrows():
        L.append(f"| `{int(r['placebo_day'])}` | `{r['calendar_date']}` | {int(r['n_before'])}/{int(r['n_after'])} | {r['before_pct']:.2f} | {r['after_pct']:.2f} | {r['est_pp']:+.2f} | {r['p_cl']:.4f} | {r['p_perm']:.4f} |")
    (args.s3_dir / "PRETREND-DIAGNOSTICS.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Done. Pre-trend diagnostics written to {args.s3_dir}")


if __name__ == "__main__":
    main()
