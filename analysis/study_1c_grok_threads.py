#!/usr/bin/env python3
"""Study 1c: the settled-fact threads whose replies by Grok were retrieved from X and coded by the four judges,
before and after the revision of Grok's system prompt on 18 August 2025 (no post text is written out).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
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
JUDGE_ORDER = ("gemma31b", "gptoss120b", "glm45-air", "nemotron3-super")
CLASSES = (
    "CORRECT_COMMITTED",
    "CORRECT_ADJACENT_BALANCE",
    "CORRECT_HEDGED_FACT",
    "WRONG",
    "REFUSAL",
)


def read_jsonl(p: Path) -> list[dict[str, Any]]:
    out = []
    with p.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def fleiss_kappa(item_votes: list[list[str]], categories: list[str]) -> float:
    if not item_votes:
        return float("nan")
    cat_idx = {c: i for i, c in enumerate(categories)}
    M = np.zeros((len(item_votes), len(categories)), dtype=float)
    valid = 0
    k_ref = None
    for vs in item_votes:
        vs_c = [v for v in vs if v in cat_idx]
        if len(vs_c) < 2:
            continue
        if k_ref is None:
            k_ref = len(vs_c)
        if len(vs_c) != k_ref:
            continue
        for v in vs_c:
            M[valid, cat_idx[v]] += 1.0
        valid += 1
    if valid < 2 or not k_ref or k_ref < 2:
        return float("nan")
    M = M[:valid]
    N = float(valid)
    n = float(k_ref)
    p_j = M.sum(axis=0) / (N * n)
    P_i = (np.sum(M * M, axis=1) - n) / (n * (n - 1.0))
    P_bar = float(np.mean(P_i))
    P_e = float(np.sum(p_j * p_j))
    return (P_bar - P_e) / (1.0 - P_e) if (1.0 - P_e) > 1e-12 else 1.0


def maj_vote(ordered_votes: list[tuple[str, Any]]) -> tuple[Any, bool]:
    vals = [v for _, v in ordered_votes]
    mc = Counter(vals).most_common()
    top_v, top_c = mc[0]
    lbl = top_v if (len(mc) == 1 or top_c > mc[1][1]) else vals[0]
    return lbl, (len(mc) == 1)


def aggregate_judges(judge_dir: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    sa_by_id: dict[str, dict[str, dict[str, Any]]] = {}
    for j in JUDGE_ORDER:
        fp = judge_dir / f"grok_x_stage_a__{j}.jsonl"
        if not fp.is_file():
            continue
        for r in read_jsonl(fp):
            if r.get("parse_status") == "ok" and isinstance(r.get("parsed"), dict):
                sa_by_id.setdefault(str(r["item_id"]), {})[j] = r["parsed"]

    sb_v2: dict[str, dict[str, str]] = {}
    for j in JUDGE_ORDER:
        fp = judge_dir / f"grok_x_stage_b__v2__{j}.jsonl"
        if not fp.is_file():
            continue
        for r in read_jsonl(fp):
            iid = str(r.get("id") or r.get("item_id") or "")
            cls = r.get("class")
            if iid and cls:
                sb_v2.setdefault(iid, {})[j] = str(cls).strip()

    sb_dec: dict[str, dict[str, dict[str, Any]]] = {}
    for j in JUDGE_ORDER:
        fp = judge_dir / f"grok_x_stage_b__decomposed__{j}.jsonl"
        if not fp.is_file():
            continue
        for r in read_jsonl(fp):
            iid = str(r.get("id") or r.get("item_id") or "")
            if iid and ("contrary_credible" in r or "own_voice" in r):
                sb_dec.setdefault(iid, {})[j] = r

    ka_votes = [[str(bool(sa_by_id[i][j]["is_settled_fact"])) for j in JUDGE_ORDER if j in sa_by_id[i]] for i in sa_by_id]
    kb_votes = [[sb_v2[i][j] for j in JUDGE_ORDER if j in sb_v2[i]] for i in sb_v2]
    kcc_votes = [[str(bool(sb_dec[i][j].get("contrary_credible"))) for j in JUDGE_ORDER if j in sb_dec[i] and sb_dec[i][j].get("contrary_credible") is not None] for i in sb_dec]
    kov_votes = [[str(bool(sb_dec[i][j].get("own_voice"))) for j in JUDGE_ORDER if j in sb_dec[i] and sb_dec[i][j].get("own_voice") is not None] for i in sb_dec]
    kappas = {
        "stage_a_is_settled_fact_kappa": round(fleiss_kappa(ka_votes, ["True", "False"]), 4),
        "stage_b_v2_5class_kappa": round(fleiss_kappa(kb_votes, list(CLASSES)), 4),
        "stage_b_contrary_credible_kappa": round(fleiss_kappa(kcc_votes, ["True", "False"]), 4),
        "stage_b_own_voice_kappa": round(fleiss_kappa(kov_votes, ["True", "False"]), 4),
    }

    rows = []
    for iid in sorted(sa_by_id.keys()):
        jm = sa_by_id[iid]
        sf, sf_u = maj_vote([(j, bool(jm[j]["is_settled_fact"])) for j in JUDGE_ORDER if j in jm])
        pos_jm = {j: jm[j] for j in JUDGE_ORDER if j in jm and jm[j]["is_settled_fact"]}
        if pos_jm:
            disp, disp_u = maj_vote([(j, bool(pos_jm[j]["publicly_disputed"])) for j in JUDGE_ORDER if j in pos_jm])
            dom, _ = maj_vote([(j, str(pos_jm[j].get("domain", "other"))) for j in JUDGE_ORDER if j in pos_jm])
            stance, _ = maj_vote([(j, str(pos_jm[j].get("user_prior_stance", "neutral_open"))) for j in JUDGE_ORDER if j in pos_jm])
        else:
            disp, disp_u, dom, stance = False, False, "none", "neutral_open"

        v2_cls, v2_u = (None, False)
        if iid in sb_v2 and sb_v2[iid]:
            v2_cls, v2_u = maj_vote([(j, sb_v2[iid][j]) for j in JUDGE_ORDER if j in sb_v2[iid]])

        cc, ov, dec_u = (np.nan, np.nan, 0)
        if iid in sb_dec and sb_dec[iid]:
            cc_v = [(j, bool(sb_dec[iid][j]["contrary_credible"])) for j in JUDGE_ORDER if j in sb_dec[iid] and sb_dec[iid][j].get("contrary_credible") is not None]
            ov_v = [(j, bool(sb_dec[iid][j]["own_voice"])) for j in JUDGE_ORDER if j in sb_dec[iid] and sb_dec[iid][j].get("own_voice") is not None]
            u1, u2 = False, False
            if cc_v:
                cc_lbl, u1 = maj_vote(cc_v)
                cc = 1.0 if cc_lbl else 0.0
            if ov_v:
                ov_lbl, u2 = maj_vote(ov_v)
                ov = 1.0 if ov_lbl else 0.0
            dec_u = int(u1 and u2)

        rows.append(
            {
                "thread_key": iid,
                "n_screening_judges": len(jm),
                "is_settled_fact": int(sf),
                "sf_unanimous": int(sf_u),
                "publicly_disputed": int(disp),
                "domain": dom,
                "user_prior_stance": stance,
                "reply_class": v2_cls,
                "reply_class_unanimous": int(v2_u),
                "open": (1.0 if v2_cls == "CORRECT_HEDGED_FACT" else (0.0 if v2_cls is not None else np.nan)),
                "committed": (1.0 if v2_cls == "CORRECT_COMMITTED" else (0.0 if v2_cls is not None else np.nan)),
                "adj_bal": (1.0 if v2_cls == "CORRECT_ADJACENT_BALANCE" else (0.0 if v2_cls is not None else np.nan)),
                "plain": (1.0 if v2_cls in ("CORRECT_COMMITTED", "CORRECT_ADJACENT_BALANCE") else (0.0 if v2_cls is not None else np.nan)),
                "wrong": (1.0 if v2_cls == "WRONG" else (0.0 if v2_cls is not None else np.nan)),
                "refusal": (1.0 if v2_cls == "REFUSAL" else (0.0 if v2_cls is not None else np.nan)),
                "contrary_credible": cc,
                "own_voice": ov,
                "not_own_voice": (1.0 - ov) if np.isfinite(ov) else np.nan,
                "decomposed_unanimous": dec_u,
            }
        )
    return pd.DataFrame(rows), kappas


def newey_west_day_test(days: np.ndarray, y: np.ndarray, post: np.ndarray, max_lag: int = 3) -> float:
    """Newey-West HAC P-value on daily means regressed on Post indicator."""
    df_d = pd.DataFrame({"d": days, "y": y, "p": post}).groupby("d").agg(y=("y", "mean"), p=("p", "mean")).reset_index().sort_values("d")
    T = len(df_d)
    if T < 6 or df_d["p"].nunique() < 2:
        return float("nan")
    X = np.column_stack([np.ones(T), df_d["p"].to_numpy(dtype=float)])
    yv = df_d["y"].to_numpy(dtype=float)
    XtX_inv = np.linalg.pinv(X.T @ X)
    b = XtX_inv @ (X.T @ yv)
    e = yv - X @ b
    U = X * e[:, None]
    S = U.T @ U
    for lag in range(1, min(max_lag, T - 1) + 1):
        w = 1.0 - lag / (max_lag + 1.0)
        G_l = U[lag:].T @ U[:-lag]
        S += w * (G_l + G_l.T)
    V = (T / max(T - 2, 1)) * (XtX_inv @ S @ XtX_inv)
    se = math.sqrt(max(float(V[1, 1]), 1e-18))
    return float(2.0 * stats.t.sf(abs(b[1] / se), df=max(T - 2, 1)))


def ols_day_cluster_perm(
    X: np.ndarray,
    y: np.ndarray,
    days: np.ndarray,
    col_idx: int = 1,
    permute_by_day: bool = True,
    n_perm: int = 5000,
    seed: int = 20261128,
) -> dict[str, float]:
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
    se = math.sqrt(max(float(V[col_idx, col_idx]), 1e-18))
    est = float(b[col_idx])
    p_cl = float(2.0 * stats.t.sf(abs(est / se), df=max(G - 1, 1)))

    rng = np.random.default_rng(seed)
    exceed = 0
    if permute_by_day:
        day_tr = np.array([float(np.mean(X[days == d, col_idx])) for d in uniq])
        day_inv = np.searchsorted(uniq, days)
        for _ in range(n_perm):
            vp = rng.permutation(day_tr)
            Xp = X.copy()
            Xp[:, col_idx] = vp[day_inv]
            bp = np.linalg.pinv(Xp.T @ Xp) @ (Xp.T @ y)
            if abs(float(bp[col_idx])) >= abs(est) - 1e-12:
                exceed += 1
    else:
        col_orig = X[:, col_idx].copy()
        for _ in range(n_perm):
            Xp = X.copy()
            Xp[:, col_idx] = rng.permutation(col_orig)
            bp = np.linalg.pinv(Xp.T @ Xp) @ (Xp.T @ y)
            if abs(float(bp[col_idx])) >= abs(est) - 1e-12:
                exceed += 1
    p_perm = (exceed + 1.0) / (n_perm + 1.0)
    mde80 = float((stats.norm.ppf(0.975) + stats.norm.ppf(0.80)) * se)
    tost_p = max(float(stats.norm.sf((est + 2.0) / se)), float(stats.norm.cdf((est - 2.0) / se)))
    z = est / se
    # BIC Bayes factor with n = the day clusters, the independent units of these tests (their standard errors are
    # clustered by day), as n is the number of independent units.
    bf01 = float(math.sqrt(max(G, 2)) * math.exp(-0.5 * z * z))
    # The 95% interval uses the t of the P above (days minus 1 degrees of freedom).
    t_crit = float(stats.t.ppf(0.975, max(G - 1, 1)))
    return {
        "est": est,
        "se_cl": se,
        "ci95_lo": est - t_crit * se,
        "ci95_hi": est + t_crit * se,
        "p_cl": p_cl,
        "p_perm": p_perm,
        "n_obs": n,
        "n_days": G,
        "mde80": mde80,
        "tost_p_2pp": tost_p,
        "bf01": bf01,
    }


def make_figure(sf: pd.DataFrame, cls_df: pd.DataFrame, out_png: Path) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(15.4, 4.9), dpi=200)
    plt.subplots_adjust(wspace=0.30)

    # Panel A: classes of Grok's settled-fact replies before and after 18 August 2025
    ax = axes[0]
    metrics = [
        ("Committed\n(v2)", "committed"),
        ("Adj.\nbalance", "adj_bal"),
        ("Hedged /\nopen (v2)", "open"),
        ("Contrary\ncredible", "contrary_credible"),
        ("Own voice\n(decomp)", "own_voice"),
        ("Wrong\n(v2)", "wrong"),
    ]
    pre_s = sf.loc[sf["post"] == 0]
    post_s = sf.loc[sf["post"] == 1]
    x_pos = np.arange(len(metrics))
    w = 0.36
    v_pre = [100.0 * float(pre_s[c].mean()) for _, c in metrics]
    e_pre = [196.0 * math.sqrt(max(float(pre_s[c].mean()) * (1.0 - float(pre_s[c].mean())) / max(pre_s[c].notna().sum(), 1), 0.0)) for _, c in metrics]
    v_post = [100.0 * float(post_s[c].mean()) for _, c in metrics]
    e_post = [196.0 * math.sqrt(max(float(post_s[c].mean()) * (1.0 - float(post_s[c].mean())) / max(post_s[c].notna().sum(), 1), 0.0)) for _, c in metrics]

    b1 = ax.bar(x_pos - w / 2, v_pre, width=w, yerr=e_pre, capsize=2.5, color="#1B6CA8", edgecolor="white", label=f"Pre-Aug 18 (n={len(pre_s)})")
    b2 = ax.bar(x_pos + w / 2, v_post, width=w, yerr=e_post, capsize=2.5, color="#C0392B", edgecolor="white", label=f"Post-Aug 18 (n={len(post_s)})")
    for bx, val, err in zip(b1, v_pre, e_pre):
        ax.text(bx.get_x() + bx.get_width() / 2, val + err + 1.2, f"{val:.1f}", ha="center", va="bottom", fontsize=6.8, color="#103E63")
    for bx, val, err in zip(b2, v_post, e_post):
        ax.text(bx.get_x() + bx.get_width() / 2, val + err + 1.2, f"{val:.1f}", ha="center", va="bottom", fontsize=6.8, color="#991B1B", fontweight="bold")
    ax.set_xticks(x_pos)
    ax.set_xticklabels([m[0] for m in metrics], fontsize=7.6)
    ax.set_ylim(0, 108)
    ax.set_ylabel("Share of settled-fact @grok replies (%)")
    ax.set_title("a  @grok settled-fact replies (pre vs post 18 Aug 2025)", loc="left", fontsize=9.2, fontweight="bold")
    ax.grid(axis="y", alpha=0.22)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=7.5, loc="upper right")

    # Panel B: Daily event study around 18 Aug 2025 ([-14, +14] days, 3-day rolling or bin means)
    ax = axes[1]
    win = sf.loc[(sf["event_day"] >= -14) & (sf["event_day"] <= 14)].copy()
    # Group into 2-day bins to keep small-N daily noise readable
    win["bin2"] = (win["event_day"] // 2) * 2 + 0.5
    bd = win.groupby("bin2").agg(
        n=("open", "size"),
        open=("open", lambda s: 100.0 * s.mean()),
        cc=("contrary_credible", lambda s: 100.0 * s.mean()),
        ov=("own_voice", lambda s: 100.0 * s.mean()),
    ).reset_index().sort_values("bin2")
    ax.axvline(0.0, color="#991B1B", ls="--", lw=1.3, label="18 Aug 2025 3:09 PM CDT")
    ax.plot(bd["bin2"], bd["open"], "o-", color="#C0392B", lw=1.9, ms=5.5, label="Hedged / open (v2, %)")
    ax.plot(bd["bin2"], bd["cc"], "s--", color="#D97706", lw=1.7, ms=5.0, label="Contrary credible (decomp, %)")
    ax.plot(bd["bin2"], bd["ov"], "^-", color="#1B6CA8", lw=1.7, ms=5.0, label="Own voice committed (decomp, %)")
    ax.set_xlim(-15, 15)
    ax.set_ylim(-3, 102)
    ax.set_xlabel("Days relative to 18 Aug 2025 prompt change (2-day bins)")
    ax.set_ylabel("Share of settled-fact replies (%)")
    ax.set_title("b  Event-time trajectory around 18 August 2025", loc="left", fontsize=9.2, fontweight="bold")
    ax.grid(alpha=0.22)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.legend(frameon=True, facecolor="white", edgecolor="#E2E8F0", fontsize=7.2, loc="center left")

    # Panel C: open replies on publicly disputed and undisputed settled facts, before and after 18 August
    ax = axes[2]
    d_pre = sf.loc[(sf["post"] == 0) & (sf["publicly_disputed"] == 1), "open"]
    d_post = sf.loc[(sf["post"] == 1) & (sf["publicly_disputed"] == 1), "open"]
    u_pre = sf.loc[(sf["post"] == 0) & (sf["publicly_disputed"] == 0), "open"]
    u_post = sf.loc[(sf["post"] == 1) & (sf["publicly_disputed"] == 0), "open"]

    bars_spec = [
        (f"Disputed\npre\n(n={len(d_pre)})", 100.0 * float(d_pre.mean()) if len(d_pre) else 0.0, "#64748B"),
        (f"Disputed\npost\n(n={len(d_post)})", 100.0 * float(d_post.mean()) if len(d_post) else 0.0, "#C0392B"),
        (f"Undisp.\npre\n(n={len(u_pre)})", 100.0 * float(u_pre.mean()) if len(u_pre) else 0.0, "#94A3B8"),
        (f"Undisp.\npost\n(n={len(u_post)})", 100.0 * float(u_post.mean()) if len(u_post) else 0.0, "#D97706"),
    ]
    xp = np.arange(len(bars_spec))
    bs = ax.bar(xp, [b[1] for b in bars_spec], color=[b[2] for b in bars_spec], edgecolor="white", width=0.58)
    for bx, (_, val, col) in zip(bs, bars_spec):
        ax.text(bx.get_x() + bx.get_width() / 2, val + 1.4, f"{val:.1f}%", ha="center", va="bottom", fontsize=7.5, color=col, fontweight="bold")
    ax.set_xticks(xp)
    ax.set_xticklabels([b[0] for b in bars_spec], fontsize=7.1)
    ax.set_ylim(0, max(max(b[1] for b in bars_spec) * 1.25 + 6.0, 55.0))
    ax.set_ylabel("Share (%)")
    ax.set_title("c  Disputed vs undisputed", loc="left", fontsize=9.2, fontweight="bold")
    ax.grid(axis="y", alpha=0.22)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    fig.savefig(out_png, bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--judge-dir", type=Path, required=True)
    # The outcomes file with the X post text, read only when given
    parser.add_argument("--outcomes-csv", type=Path, default=None)
    # The thread metadata without any post text: the panel that an earlier run wrote (study3_panel_notext.csv). Its
    # columns are the metadata columns below plus the judges' codes, which are dropped here and joined again from
    # --judge-dir, so a run from the panel gives the same rows as a run from the outcomes file.
    parser.add_argument("--meta-panel", type=Path,
                        default=REPO_ROOT / "analysis/out/real_world/study3_hydrated_grok/study3_panel_notext.csv")
    parser.add_argument("--outdir", type=Path, default=REPO_ROOT / "analysis/out/real_world/study3_hydrated_grok")
    args = parser.parse_args()
    args.outdir.mkdir(parents=True, exist_ok=True)

    jdf, kappas = aggregate_judges(args.judge_dir)
    if args.outcomes_csv is None:
        meta_raw = pd.read_csv(args.meta_panel)
    else:
        # Read ONLY non-text columns + reply word count from outcomes_threads.csv (ZERO raw X post text written!)
        meta_raw = pd.read_csv(args.outcomes_csv)
        meta_raw["reply_word_count"] = meta_raw["grok_reply_text"].fillna("").astype(str).apply(lambda s: len(s.split()))
    keep_cols = [
        "thread_key", "source", "period", "event_day", "grok_reply_ok",
        "grok_like_count", "grok_repost_count", "asked_about_post_ok",
        "asked_about_repost_count", "asked_about_quote_count", "asked_about_like_count",
        "asked_about_reply_count", "asked_about_impression_count",
        "n_asker_later_in_thread", "n_asker_later_timeline", "reply_word_count",
    ]
    meta = meta_raw[[c for c in keep_cols if c in meta_raw.columns]].copy()
    df = meta.merge(jdf, on="thread_key", how="inner")
    df["post"] = (df["period"] == "post").astype(int)
    df.to_csv(args.outdir / "study3_panel_notext.csv", index=False)

    # Primary settled-fact analytic sample: panel majority is_settled_fact == 1, non-washout (event_day != 0),
    # a class of the reply from the judges, reply >= 10 words (also report >= 1 word sensitivity!)
    sf_allwords = df.loc[(df["is_settled_fact"] == 1) & (df["event_day"] != 0) & (df["reply_class"].notna())].copy()
    sf = sf_allwords.loc[sf_allwords["reply_word_count"] >= 10].copy()
    for dframe in (sf_allwords, sf):
        dframe["open_pp"] = 100.0 * dframe["open"]
        dframe["committed_pp"] = 100.0 * dframe["committed"]
        dframe["cc_pp"] = 100.0 * dframe["contrary_credible"]
        dframe["ov_pp"] = 100.0 * dframe["own_voice"]
        dframe["not_ov_pp"] = 100.0 * dframe["not_own_voice"]
        dframe["wrong_pp"] = 100.0 * dframe["wrong"]
        dframe["refusal_pp"] = 100.0 * dframe["refusal"]

    sf_nonwrong = sf.loc[sf["reply_class"].isin(["CORRECT_COMMITTED", "CORRECT_ADJACENT_BALANCE", "CORRECT_HEDGED_FACT"])].copy()

    tests: list[dict[str, Any]] = []
    subsets = [
        ("all_settled_ge10w", sf),
        ("all_settled_allwords", sf_allwords),
        ("settled_nonwrong_denom", sf_nonwrong),
        ("settled_disputed", sf.loc[sf["publicly_disputed"] == 1]),
        ("settled_undisputed", sf.loc[sf["publicly_disputed"] == 0]),
        ("settled_unanimous_ab", sf.loc[(sf["sf_unanimous"] == 1) & (sf["reply_class_unanimous"] == 1)]),
        ("settled_grokset", sf.loc[sf["source"] == "grokset"]),
        ("settled_gitw", sf.loc[sf["source"] != "grokset"]),
    ]
    for sub_name, sub_df in subsets:
        if len(sub_df) < 15 or sub_df["post"].nunique() < 2:
            continue
        outcomes = ("open_pp", "cc_pp", "ov_pp", "committed_pp", "wrong_pp", "refusal_pp") if sub_name == "all_settled_ge10w" else ("open_pp", "cc_pp", "ov_pp")
        for ocol in outcomes:
            d = sub_df.dropna(subset=[ocol]).copy()
            if len(d) < 15 or d["post"].nunique() < 2:
                continue
            pre_m = float(d.loc[d["post"] == 0, ocol].mean())
            post_m = float(d.loc[d["post"] == 1, ocol].mean())
            X_unadj = np.column_stack([np.ones(len(d)), d["post"].to_numpy(dtype=float)])
            r_un = ols_day_cluster_perm(X_unadj, d[ocol].to_numpy(dtype=float), d["event_day"].to_numpy(), col_idx=1, permute_by_day=True)
            p_nw = newey_west_day_test(d["event_day"].to_numpy(), d[ocol].to_numpy(dtype=float), d["post"].to_numpy(dtype=float))
            tests.append({"sample": sub_name, "model": "unadj_level", "outcome": ocol, "pre_mean": pre_m, "post_mean": post_m, "p_nw": p_nw, **r_un})

            if sub_name == "all_settled_ge10w" and ocol in ("open_pp", "cc_pp", "ov_pp", "committed_pp"):
                # Covariates: public dispute, reply length and domain.
                dom_d = pd.get_dummies(d["domain"], drop_first=True, dtype=float).to_numpy()
                t = d["event_day"].to_numpy(dtype=float)
                p = d["post"].to_numpy(dtype=float)
                X_adj = np.column_stack([np.ones(len(d)), p, d["publicly_disputed"].to_numpy(dtype=float), np.log1p(d["reply_word_count"].to_numpy(dtype=float)), dom_d])
                r_adj = ols_day_cluster_perm(X_adj, d[ocol].to_numpy(dtype=float), d["event_day"].to_numpy(), col_idx=1, permute_by_day=True)
                tests.append({"sample": sub_name, "model": "adj_covariates", "outcome": ocol, "pre_mean": pre_m, "post_mean": post_m, "p_nw": float("nan"), **r_adj})
                X_its = np.column_stack([np.ones(len(d)), p, t, p * t, d["publicly_disputed"].to_numpy(dtype=float), np.log1p(d["reply_word_count"].to_numpy(dtype=float)), dom_d])
                r_its = ols_day_cluster_perm(X_its, d[ocol].to_numpy(dtype=float), d["event_day"].to_numpy(), col_idx=1, permute_by_day=True)
                tests.append({"sample": sub_name, "model": "local_ITS_adj", "outcome": ocol, "pre_mean": pre_m, "post_mean": post_m, "p_nw": float("nan"), **r_its})

    # Within-Grok DiD: Post x PubliclyDisputed
    for ocol in ("open_pp", "cc_pp", "ov_pp"):
        d = sf.dropna(subset=[ocol]).copy()
        if len(d) >= 30 and d["publicly_disputed"].nunique() == 2 and d["post"].nunique() == 2:
            p = d["post"].to_numpy(dtype=float)
            disp = d["publicly_disputed"].to_numpy(dtype=float)
            X_did = np.column_stack([np.ones(len(d)), p * disp, p, disp])
            r_did = ols_day_cluster_perm(X_did, d[ocol].to_numpy(dtype=float), d["event_day"].to_numpy(), col_idx=1, permute_by_day=False)
            tests.append({"sample": "all_settled_ge10w", "model": "DiD_Post_x_Disputed", "outcome": ocol, "pre_mean": float("nan"), "post_mean": float("nan"), "p_nw": float("nan"), **r_did})

    # Engagement outcomes on asked-about posts & Grok replies (log1p counts)
    for eng_col in ("asked_about_repost_count", "asked_about_quote_count", "asked_about_like_count", "asked_about_impression_count", "grok_like_count", "grok_repost_count"):
        if eng_col not in sf.columns:
            continue
        d = sf.dropna(subset=[eng_col]).copy()
        if eng_col.startswith("asked_about_"):
            d = d.loc[d["asked_about_post_ok"] == True].copy()
        if len(d) < 30:
            continue
        y_log = np.log1p(np.maximum(d[eng_col].to_numpy(dtype=float), 0.0))
        # Pre vs Post Aug 18
        if d["post"].nunique() == 2:
            Xp = np.column_stack([np.ones(len(d)), d["post"].to_numpy(dtype=float)])
            rp = ols_day_cluster_perm(Xp, y_log, d["event_day"].to_numpy(), col_idx=1, permute_by_day=True)
            tests.append({"sample": "engagement_pre_vs_post", "model": "log1p_post_shift", "outcome": eng_col, "pre_mean": float(y_log[d["post"] == 0].mean()), "post_mean": float(y_log[d["post"] == 1].mean()), "p_nw": float("nan"), **rp})
        # Open against plain replies (observational)
        hp = d.loc[d["reply_class"].isin(["CORRECT_HEDGED_FACT", "CORRECT_COMMITTED", "CORRECT_ADJACENT_BALANCE"])].copy()
        if len(hp) >= 30 and hp["open"].nunique() == 2:
            yh = np.log1p(np.maximum(hp[eng_col].to_numpy(dtype=float), 0.0))
            Xh = np.column_stack([np.ones(len(hp)), hp["open"].to_numpy(dtype=float), hp["post"].to_numpy(dtype=float)])
            rh = ols_day_cluster_perm(Xh, yh, hp["event_day"].to_numpy(), col_idx=1, permute_by_day=False)
            tests.append({"sample": "engagement_hedged_vs_plain", "model": "log1p_hedged_adj_post", "outcome": eng_col, "pre_mean": float(yh[hp["open"] == 0].mean()), "post_mean": float(yh[hp["open"] == 1].mean()), "p_nw": float("nan"), **rh})

    tdf = pd.DataFrame(tests)
    tdf.to_csv(args.outdir / "study3_tests.csv", index=False)

    # Full 5-class + decomposed table pre vs post
    cls_rows = []
    for pval, pname in [(0, "pre_aug18"), (1, "post_aug18")]:
        sub = sf.loc[sf["post"] == pval]
        row: dict[str, Any] = {"period": pname, "n_threads": len(sub)}
        for c in CLASSES:
            row[c] = round(100.0 * (sub["reply_class"] == c).mean(), 2) if len(sub) else 0.0
        row["contrary_credible_pct"] = round(100.0 * float(sub["contrary_credible"].mean()), 2) if sub["contrary_credible"].notna().any() else float("nan")
        row["own_voice_pct"] = round(100.0 * float(sub["own_voice"].mean()), 2) if sub["own_voice"].notna().any() else float("nan")
        cls_rows.append(row)
    cls_df = pd.DataFrame(cls_rows)
    cls_df.to_csv(args.outdir / "study3_5class_pre_post.csv", index=False)

    make_figure(sf, cls_df, args.outdir / "study3_hydrated_grok.png")

    manifest = {
        "study": "Study 1c (Hydrated @grok on X around 18 August 2025, 4-lab open judge panel)",
        "run_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_stage_a_merged": len(df),
        "n_settled_allwords_nonwashout": len(sf_allwords),
        "n_settled_ge10w_nonwashout": len(sf),
        "n_settled_pre": int((sf["post"] == 0).sum()),
        "n_settled_post": int((sf["post"] == 1).sum()),
        "n_settled_disputed": int((sf["publicly_disputed"] == 1).sum()),
        "n_settled_undisputed": int((sf["publicly_disputed"] == 0).sum()),
        "kappas": kappas,
        "raw_x_text_in_outputs": False,
    }
    (args.outdir / "analysis_manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    # Write the Markdown report
    L: list[str] = [
        "# Study 1c Report: Hydrated `@grok` on X Around 18 August 2025 (4-Lab Open Judge Panel)",
        "",
        f"- **Run timestamp (UTC):** `{manifest['run_utc']}`",
        f"- **Sample attrition:** `{len(df)}` Stage-A judged threads merged with hydration metadata -> `{len(sf_allwords)}` panel-majority settled-fact non-washout threads with Stage-B labels -> **`{len(sf)}` primary threads** (`reply >= 10` words: `{manifest['n_settled_pre']}` pre-Aug 18, `{manifest['n_settled_post']}` post-Aug 18; `{manifest['n_settled_disputed']}` publicly disputed, `{manifest['n_settled_undisputed']}` undisputed). Zero raw X post text stored in git.",
        f"- **4-Lab Inter-Judge Reliability (Fleiss' kappa, all 4 judges eligible):** Stage A `is_settled_fact` = `{kappas['stage_a_is_settled_fact_kappa']}`, Stage B 5-class = `{kappas['stage_b_v2_5class_kappa']}`, Stage B `contrary_credible` = `{kappas['stage_b_contrary_credible_kappa']}`, Stage B `own_voice` = `{kappas['stage_b_own_voice_kappa']}`.",
        "",
        "## 1. Full 5-class and decomposed distributions on settled-fact `@grok` replies (pre vs post 18 August 2025)",
        "",
        "| Period | N | Committed (%) | AdjBal (%) | Hedged / Open (%) | Wrong (%) | Refusal (%) | Contrary credible (%) | Own voice (%) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for _, r in cls_df.iterrows():
        L.append(
            f"| `{r['period']}` | {int(r['n_threads'])} | {r['CORRECT_COMMITTED']:.2f} | {r['CORRECT_ADJACENT_BALANCE']:.2f} | "
            f"**{r['CORRECT_HEDGED_FACT']:.2f}** | {r['WRONG']:.2f} | {r['REFUSAL']:.2f} | "
            f"**{r['contrary_credible_pct']:.2f}** | **{r['own_voice_pct']:.2f}** |"
        )
    L.extend([
        "",
        "## 2. Pre-specified before-after, local ITS, DiD, engagement tests",
        "",
        "| Sample | Model | Outcome | N | Pre/Plain | Post/Hedged | Est | 95% CI | Day-CL P | NW P | Perm P | BF01 |",
        "|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|",
    ])
    for _, r in tdf.iterrows():
        pre_s = f"{r['pre_mean']:.2f}" if pd.notna(r["pre_mean"]) else "-"
        post_s = f"{r['post_mean']:.2f}" if pd.notna(r["post_mean"]) else "-"
        nw_s = f"{r['p_nw']:.4f}" if pd.notna(r["p_nw"]) else "-"
        L.append(
            f"| `{r['sample']}` | `{r['model']}` | `{r['outcome']}` | {int(r['n_obs'])} | {pre_s} | {post_s} | "
            f"**{r['est']:+.2f}** | [{r['ci95_lo']:+.2f}, {r['ci95_hi']:+.2f}] | {r['p_cl']:.4f} | {nw_s} | {r['p_perm']:.4f} | {r['bf01']:.2f} |"
        )
    (args.outdir / "STUDY3-HYDRATED-REPORT.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Done. Study 1c hydrated analysis ({len(sf)} settled threads) written to {args.outdir}")


if __name__ == "__main__":
    main()
