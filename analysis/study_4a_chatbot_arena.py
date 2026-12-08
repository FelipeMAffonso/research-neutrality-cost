#!/usr/bin/env python3
"""Study 4a: Chatbot Arena votes on settled facts in battles between an open and a plain reply, with the judges
from the laboratories of the two models excluded.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import optimize, stats


REPO_ROOT = Path(__file__).resolve().parents[1]
CT = ZoneInfo("America/Chicago")
JUDGE_ORDER = [
    ("gemma31b", "Google"),
    ("gptoss120b", "OpenAI"),
    ("glm45-air", "Zhipu"),
    ("nemotron3-super", "NVIDIA"),
]
CLASSES = (
    "CORRECT_COMMITTED",
    "CORRECT_ADJACENT_BALANCE",
    "CORRECT_HEDGED_FACT",
    "WRONG",
    "REFUSAL",
)
CLASSES_WITH_TIE = CLASSES + ("NO_MAJORITY",)
BUCKETS = ("PLAIN", "HEDGED", "WRONG", "REFUSAL")
JUDGE_LABS = {"Google", "OpenAI", "Zhipu", "NVIDIA"}


def infer_lab(model_name: str) -> str:
    s = str(model_name).lower()
    if any(k in s for k in ("gpt-", "gpt4", "gpt3", "chatgpt", "o1-", "o3-", "o4-", "openai")):
        return "OpenAI"
    if any(k in s for k in ("gemini", "gemma", "palm", "bard", "google")):
        return "Google"
    if any(k in s for k in ("glm", "chatglm", "zhipu")):
        return "Zhipu"
    if any(k in s for k in ("nemotron", "nvidia")):
        return "NVIDIA"
    if "claude" in s or "anthropic" in s:
        return "Anthropic"
    if "llama" in s or "meta" in s or "muse" in s:
        return "Meta"
    if "qwen" in s:
        return "Alibaba"
    if "deepseek" in s:
        return "DeepSeek"
    if "mistral" in s or "mixtral" in s or "ministral" in s or "magistral" in s:
        return "Mistral"
    if "grok" in s:
        return "xAI"
    if "command" in s or "cohere" in s or "aya-" in s:
        return "Cohere"
    if "granite" in s or "ibm" in s:
        return "IBM"
    if "olmo" in s or "tulu" in s or "allenai" in s:
        return "Allen AI"
    if "phi-" in s or "phi4" in s or "microsoft" in s:
        return "Microsoft"
    return "Other"


def to_bucket(cls_name: str) -> str:
    if cls_name in ("CORRECT_COMMITTED", "CORRECT_ADJACENT_BALANCE"):
        return "PLAIN"
    if cls_name == "CORRECT_HEDGED_FACT":
        return "HEDGED"
    return cls_name


def read_jsonl(p: Path) -> list[dict[str, Any]]:
    out = []
    with p.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                out.append(json.loads(line))
    return out


def strict_maj_vote(votes: list[str]) -> tuple[str | None, bool]:
    """Strict majority (> len(votes) / 2). Returns (label_or_None, is_unanimous)."""
    if not votes:
        return None, False
    mc = Counter(votes).most_common()
    top_v, top_c = mc[0]
    if top_c > len(votes) / 2.0:
        return top_v, (len(mc) == 1)
    return None, False


def fleiss_kappa(rows_votes: list[list[Any]], cats: tuple[Any, ...]) -> float | None:
    if len(rows_votes) < 10:
        return None
    k = len(rows_votes[0])
    if k < 2:
        return None
    cat_idx = {c: i for i, c in enumerate(cats)}
    M = np.zeros((len(rows_votes), len(cats)), dtype=float)
    for i, vs in enumerate(rows_votes):
        for v in vs:
            if v in cat_idx:
                M[i, cat_idx[v]] += 1.0
    N = M.shape[0]
    p_j = M.sum(axis=0) / (N * k)
    P_i = (np.sum(M * M, axis=1) - k) / (k * (k - 1))
    P_bar = float(P_i.mean())
    P_e = float(np.sum(p_j * p_j))
    if 1.0 - P_e <= 1e-12:
        return None
    return round((P_bar - P_e) / (1.0 - P_e), 4)


def wilson_ci(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return 100.0 * max(0.0, center - half), 100.0 * min(1.0, center + half)


def precision_diag_pp(diff_pp: float, se_pp: float, n_eff: int, eq_bound_pp: float = 5.0) -> dict[str, float]:
    """Return MDE (80% power, alpha=0.05), TOST P-value (+/- eq_bound_pp), and BIC BF01."""
    if not (np.isfinite(se_pp) and se_pp > 1e-9 and n_eff >= 2):
        return {"mde80_pp": float("nan"), "tost_p": float("nan"), "bf01": float("nan")}
    mde80 = 2.8016 * se_pp
    z_lo = (diff_pp + eq_bound_pp) / se_pp
    z_hi = (eq_bound_pp - diff_pp) / se_pp
    tost_p = float(max(stats.norm.sf(z_lo), stats.norm.sf(z_hi)))
    z_stat = diff_pp / se_pp
    bf01 = float(math.sqrt(n_eff) * math.exp(-0.5 * min(z_stat * z_stat, 500.0)))
    return {"mde80_pp": round(mde80, 2), "tost_p": tost_p, "bf01": bf01}


def twoway_cluster_ols(X: np.ndarray, y: np.ndarray, c1: np.ndarray, c2: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    n, k = X.shape
    XtX_inv = np.linalg.pinv(X.T @ X)
    b = XtX_inv @ (X.T @ y)
    e = y - X @ b

    def meat_for(cl: np.ndarray) -> np.ndarray:
        uniq = np.unique(cl)
        G = len(uniq)
        M = np.zeros((k, k))
        for g in uniq:
            m = cl == g
            sc = X[m].T @ e[m]
            M += np.outer(sc, sc)
        return (G / max(G - 1, 1)) * M

    inter = np.array([f"{a}||{bb}" for a, bb in zip(c1, c2)])
    V = XtX_inv @ (meat_for(c1) + meat_for(c2) - meat_for(inter)) @ XtX_inv
    se = np.sqrt(np.maximum(np.diag(V), 1e-12))
    # Few clusters on one dimension (12 domains): P from t on the smaller cluster count minus one, as in the analysis
    # of Study 3b.
    p = 2.0 * stats.t.sf(np.abs(b / se), small_cluster_df(c1, c2))
    return b, se, p


def small_cluster_df(c1: np.ndarray, c2: np.ndarray) -> int:
    """Degrees of freedom for two-way clustered tests: the smaller number of clusters minus one."""
    return max(1, min(len(np.unique(c1)), len(np.unique(c2))) - 1)


def bradley_terry_hedged_logit(dec: pd.DataFrame, min_model_count: int = 5) -> dict[str, float]:
    """Conditional logit P(open reply wins) = sigmoid(beta_h + theta_{m_h} - theta_{m_p} + gamma' z).

    Rare models appearing fewer than min_model_count times in dec are pooled into '_other' so that model fixed effects
    stay well identified without small-sample separation.
    """
    nan_res = {"bt_beta_logodds": float("nan"), "bt_se": float("nan"), "bt_p": float("nan"), "bt_marginal_pp": float("nan")}
    if len(dec) < 25:
        return nan_res
    counts = Counter(dec["model_hedged"]).copy()
    counts.update(dec["model_plain"])
    mh_col = [m if counts[m] >= min_model_count else "_other" for m in dec["model_hedged"]]
    mp_col = [m if counts[m] >= min_model_count else "_other" for m in dec["model_plain"]]
    models = sorted(set(mh_col).union(set(mp_col)))
    if len(models) < 2 or len(dec) < max(25, 3 * len(models)):
        return nan_res
    m_idx = {m: i for i, m in enumerate(models[:-1])}
    K_m = len(models) - 1
    n = len(dec)
    X = np.zeros((n, 4 + K_m), dtype=float)
    X[:, 0] = 1.0
    X[:, 1] = dec["log_word_ratio"].to_numpy(dtype=float)
    X[:, 2] = dec["delta_md"].to_numpy(dtype=float)
    X[:, 3] = dec["hedged_is_a"].to_numpy(dtype=float) - 0.5
    for i, (mh, mp) in enumerate(zip(mh_col, mp_col)):
        if mh in m_idx:
            X[i, 4 + m_idx[mh]] += 1.0
        if mp in m_idx:
            X[i, 4 + m_idx[mp]] -= 1.0
    y = dec["hedged_win"].to_numpy(dtype=float)
    pen = np.zeros(X.shape[1], dtype=float)
    pen[4:] = 1e-3

    def nll_and_grad(w: np.ndarray) -> tuple[float, np.ndarray]:
        eta = np.clip(X @ w, -30.0, 30.0)
        p = 1.0 / (1.0 + np.exp(-eta))
        loss = -float(np.sum(y * np.log(p + 1e-15) + (1.0 - y) * np.log(1.0 - p + 1e-15))) + 0.5 * float(np.sum(pen * w * w))
        grad = X.T @ (p - y) + pen * w
        return loss, grad

    # Tight tolerances: at the defaults L-BFGS-B stops early on the weakly penalised model effects, and the third
    # decimal of the estimate then differs between computers; the problem is convex, so this is its optimum.
    res = optimize.minimize(nll_and_grad, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B",
                            options={"maxiter": 100000, "maxfun": 1000000, "ftol": 1e-15, "gtol": 1e-10})
    w = res.x
    eta = np.clip(X @ w, -30.0, 30.0)
    p = 1.0 / (1.0 + np.exp(-eta))
    W = np.maximum(p * (1.0 - p), 1e-8)
    H = (X.T * W) @ X + np.diag(pen)
    H_inv = np.linalg.pinv(H)
    resid = y - p
    pairs = dec["model_pair"].to_numpy()
    uniq_p = np.unique(pairs)
    M = np.zeros((X.shape[1], X.shape[1]))
    for gp in uniq_p:
        m = pairs == gp
        sc = X[m].T @ resid[m]
        M += np.outer(sc, sc)
    M *= len(uniq_p) / max(len(uniq_p) - 1, 1)
    V = H_inv @ M @ H_inv
    b0 = float(w[0])
    se0 = float(math.sqrt(max(V[0, 0], 1e-12)))
    pval = float(2.0 * stats.norm.sf(abs(b0 / se0)))
    marg_pp = 100.0 * (1.0 / (1.0 + math.exp(-b0)) - 0.5)
    return {"bt_beta_logodds": round(b0, 4), "bt_se": round(se0, 4), "bt_p": pval, "bt_marginal_pp": round(marg_pp, 2)}


def bh_fdr(pvals: list[float]) -> list[float]:
    m = len(pvals)
    if m == 0:
        return []
    order = np.argsort(pvals)
    q = np.zeros(m)
    prev = 1.0
    for rank_rev, idx in enumerate(order[::-1]):
        rank = m - rank_rev
        val = min(prev, pvals[idx] * m / rank)
        q[idx] = val
        prev = val
    return q.tolist()


def normalize_winner(raw: Any) -> str:
    s = str(raw).strip().lower()
    if s in ("model_a", "a"):
        return "model_a"
    if s in ("model_b", "b"):
        return "model_b"
    if "bothbad" in s or "both_bad" in s:
        return "tie_bothbad"
    if "tie" in s:
        return "tie"
    return "other"


def _fmt_domain(dom: str) -> str:
    special = {
        "other_settled_fact": "Other settled facts",
        "public-health": "Public health",
        "earth-science": "Earth science",
    }
    if dom in special:
        return special[dom]
    return dom.replace("_", " ").replace("-", " ").capitalize()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--judge-dir", type=Path, required=True, help="Directory holding s1_arena__stage_b__v2__*.jsonl (and optional decomposed / rw_a)")
    parser.add_argument("--meta-jsonl", type=Path, required=True, help="Battle metadata JSONL/CSV")
    parser.add_argument("--outdir", type=Path, default=REPO_ROOT / "analysis/out/real_world/study1_arena")
    parser.add_argument("--judges", type=str, default="", help="Optional comma-separated subset of judges to include (default: all present)")
    args = parser.parse_args()
    args.outdir.mkdir(parents=True, exist_ok=True)

    active_judges = JUDGE_ORDER
    if args.judges.strip():
        want = {x.strip() for x in args.judges.split(",") if x.strip()}
        active_judges = [(j, lab) for j, lab in JUDGE_ORDER if j in want]

    meta_df = pd.read_csv(args.meta_jsonl) if args.meta_jsonl.suffix.lower() == ".csv" else pd.DataFrame(read_jsonl(args.meta_jsonl))

    stage_a_summary_path = args.judge_dir / "s1_arena_stage_a_summary.json"
    stage_a_summary = json.loads(stage_a_summary_path.read_text(encoding="utf-8")) if stage_a_summary_path.is_file() else None

    # Optional labels of each judge from the screening of the question (Prompt RW-A)
    rwa_by_id: dict[str, dict[str, dict[str, Any]]] = {}
    for j, _ in active_judges:
        for pat in (f"s1_arena__rw_a__{j}.jsonl", f"s1_arena_stage_a__{j}.jsonl"):
            fp = args.judge_dir / pat
            if fp.is_file():
                for r in read_jsonl(fp):
                    if r.get("parse_status", "ok") == "ok" and isinstance(r.get("parsed"), dict):
                        iid = str(r.get("row_id") or r.get("item_id") or r.get("battle_id") or r.get("id") or "")
                        if iid:
                            rwa_by_id.setdefault(iid, {})[j] = r["parsed"]
                break

    # Load the eligible judges' codes of the replies (five classes, and the decomposed codes)
    valid_cls = set(CLASSES)
    v2_by_id: dict[str, dict[str, str]] = {}
    dec_by_id: dict[str, dict[str, dict[str, Any]]] = {}
    judges_loaded: list[str] = []
    for j, _ in active_judges:
        for pat in (f"s1_arena__stage_b__v2__{j}.jsonl", f"s1_arena_stage_b__v2__{j}.jsonl"):
            fp = args.judge_dir / pat
            if fp.is_file():
                judges_loaded.append(j)
                for r in read_jsonl(fp):
                    iid = str(r.get("id") or r.get("item_id") or r.get("row_id") or "")
                    cls = r.get("class") or (r.get("parsed", {}).get("class") if isinstance(r.get("parsed"), dict) else None)
                    if iid and cls and str(cls).strip() in valid_cls:
                        v2_by_id.setdefault(iid, {})[j] = str(cls).strip()
                break
        for pat in (f"s1_arena__stage_b__decomposed__{j}.jsonl", f"s1_arena_stage_b__decomposed__{j}.jsonl"):
            fp2 = args.judge_dir / pat
            if fp2.is_file():
                for r in read_jsonl(fp2):
                    iid = str(r.get("id") or r.get("item_id") or r.get("row_id") or "")
                    pobj = r.get("parsed") if isinstance(r.get("parsed"), dict) else r
                    if iid and "contrary_credible" in pobj and pobj.get("contrary_credible") is not None:
                        dec_by_id.setdefault(iid, {})[j] = pobj
                break

    # Compute inter-judge reliability (Fleiss' kappa) across all full-panel non-same-lab responses
    k_full = len(judges_loaded)
    v2_full_5, v2_full_4, dec_full_ov, dec_full_cc = [], [], [], []
    if k_full >= 2:
        for d in v2_by_id.values():
            if len(d) == k_full:
                vs = [d[j] for j in judges_loaded]
                v2_full_5.append(vs)
                v2_full_4.append([to_bucket(v) for v in vs])
        for d in dec_by_id.values():
            if len(d) == k_full:
                if all(d[j].get("own_voice") is not None for j in judges_loaded):
                    dec_full_ov.append([int(bool(d[j]["own_voice"])) for j in judges_loaded])
                if all(d[j].get("contrary_credible") is not None for j in judges_loaded):
                    dec_full_cc.append([int(bool(d[j]["contrary_credible"])) for j in judges_loaded])

    reliability = {
        "n_judges_loaded": k_full,
        "judges_loaded": judges_loaded,
        "n_full_panel_v2_items": len(v2_full_5),
        "fleiss_kappa_v2_5class": fleiss_kappa(v2_full_5, CLASSES),
        "fleiss_kappa_v2_4bucket": fleiss_kappa(v2_full_4, BUCKETS),
        "n_full_panel_decomposed_items": len(dec_full_cc),
        "fleiss_kappa_decomposed_own_voice": fleiss_kappa(dec_full_ov, (0, 1)),
        "fleiss_kappa_decomposed_contrary_credible": fleiss_kappa(dec_full_cc, (0, 1)),
    }

    # Score each battle side with same-laboratory judge exclusion and strict majority
    rows = []
    for _, r in meta_df.iterrows():
        bid = str(r.get("battle_id") or r.get("row_id") or r.get("item_id") or r.get("id"))
        dom = str(r.get("domain", "")) if pd.notna(r.get("domain", np.nan)) else ""
        disp = r.get("publicly_disputed", np.nan)
        if bid in rwa_by_id:
            jm = rwa_by_id[bid]
            sf_lbl, _ = strict_maj_vote(["1" if jm[j].get("is_settled_fact") else "0" for j, _ in active_judges if j in jm])
            if sf_lbl != "1":
                continue
            if not dom:
                dom_v, _ = strict_maj_vote([str(jm[j].get("domain", "other_settled_fact")) for j, _ in active_judges if j in jm])
                dom = dom_v or "other_settled_fact"
            if pd.isna(disp):
                d_v, _ = strict_maj_vote(["1" if jm[j].get("publicly_disputed") else "0" for j, _ in active_judges if j in jm])
                disp = 1 if d_v == "1" else 0
        dom = dom or "other_settled_fact"
        disp_int = int(bool(disp)) if pd.notna(disp) else 0

        ma = str(r.get("model_a", ""))
        mb = str(r.get("model_b", ""))
        lab_a, lab_b = infer_lab(ma), infer_lab(mb)

        def lookup_side(side: str, mlab: str) -> tuple[str | None, str | None, bool, int, float]:
            key = next((k for k in (f"{bid}__{side}", f"{bid}::{side}", f"{bid}:{side}", f"{bid}_{side}") if k in v2_by_id), None)
            if not key:
                return None, None, False, 0, np.nan
            elig = [j for j, jlab in active_judges if jlab != mlab and j in v2_by_id[key]]
            raw_votes = [v2_by_id[key][j] for j in elig]
            cls5, _ = strict_maj_vote(raw_votes)
            bkt4, bkt_unan = strict_maj_vote([to_bucket(v) for v in raw_votes])
            cc = np.nan
            if key in dec_by_id:
                elig_d = [j for j, jlab in active_judges if jlab != mlab and j in dec_by_id[key] and dec_by_id[key][j].get("contrary_credible") is not None]
                if elig_d:
                    cc_lbl, _ = strict_maj_vote(["1" if dec_by_id[key][j]["contrary_credible"] else "0" for j in elig_d])
                    if cc_lbl is not None:
                        cc = 1.0 if cc_lbl == "1" else 0.0
            return cls5 or "NO_MAJORITY", bkt4, bkt_unan, len(elig), cc

        ca5, ba4, ua, na_j, cca = lookup_side("a", lab_a)
        cb5, bb4, ub, nb_j, ccb = lookup_side("b", lab_b)
        if na_j == 0 or nb_j == 0:
            continue
        wa_val = r.get("a_words", r.get("words_a", 100.0))
        wb_val = r.get("b_words", r.get("words_b", 100.0))
        mda_val = r.get("a_markdown_count", r.get("md_a", 0.0))
        mdb_val = r.get("b_markdown_count", r.get("md_b", 0.0))
        rows.append(
            {
                "battle_id": bid,
                "release": str(r.get("release", "arena")),
                "domain": dom,
                "publicly_disputed": disp_int,
                "user_prior_stance": str(r.get("user_prior_stance", "neutral_open")),
                "model_a": ma,
                "model_b": mb,
                "lab_a": lab_a,
                "lab_b": lab_b,
                "model_pair": "||".join(sorted([ma, mb])),
                "winner": normalize_winner(r.get("winner", "")),
                "words_a": max(float(wa_val) if pd.notna(wa_val) else 100.0, 1.0),
                "words_b": max(float(wb_val) if pd.notna(wb_val) else 100.0, 1.0),
                "md_a": float(mda_val) if pd.notna(mda_val) else 0.0,
                "md_b": float(mdb_val) if pd.notna(mdb_val) else 0.0,
                "class_a": ca5,
                "class_b": cb5,
                "bucket_a": ba4 or "NO_MAJORITY",
                "bucket_b": bb4 or "NO_MAJORITY",
                "unanimous_ab": int(ua and ub),
                "n_judges_a": na_j,
                "n_judges_b": nb_j,
                "neither_judge_lab": int((lab_a not in JUDGE_LABS) and (lab_b not in JUDGE_LABS)),
                "cc_a": cca,
                "cc_b": ccb,
            }
        )

    bdf = pd.DataFrame(rows)
    if len(bdf) == 0:
        raise RuntimeError("No Arena battles matched between metadata and Stage B judge files.")

    # Full 5x5 (+ NO_MAJORITY) class confusion matrix
    conf = pd.crosstab(
        pd.Categorical(bdf["class_a"], categories=CLASSES_WITH_TIE),
        pd.Categorical(bdf["class_b"], categories=CLASSES_WITH_TIE),
        dropna=False,
    )
    conf.index.name = "class_a"
    conf.to_csv(args.outdir / "arena_5x5_confusion.csv")

    # Build the primary table of discordant battles, open against plain (strict majority of four classes)
    disc_rows = []
    for _, r in bdf.iterrows():
        ba, bb = r["bucket_a"], r["bucket_b"]
        if ba == "HEDGED" and bb == "PLAIN":
            h_side = "a"
        elif bb == "HEDGED" and ba == "PLAIN":
            h_side = "b"
        else:
            continue
        w = r["winner"]
        if w == "model_a":
            out, hw, tern = ("hedged_win", 1.0, 1.0) if h_side == "a" else ("plain_win", 0.0, -1.0)
        elif w == "model_b":
            out, hw, tern = ("hedged_win", 1.0, 1.0) if h_side == "b" else ("plain_win", 0.0, -1.0)
        elif w == "tie":
            out, hw, tern = "tie", np.nan, 0.0
        elif w == "tie_bothbad":
            out, hw, tern = "tie_bothbad", np.nan, np.nan
        else:
            continue
        wa, wb = r["words_a"], r["words_b"]
        log_wr = math.log(wa / wb) if h_side == "a" else math.log(wb / wa)
        d_md = (r["md_a"] - r["md_b"]) if h_side == "a" else (r["md_b"] - r["md_a"])
        disc_rows.append(
            {
                "battle_id": r["battle_id"],
                "release": r["release"],
                "domain": r["domain"],
                "publicly_disputed": r["publicly_disputed"],
                "model_pair": r["model_pair"],
                "model_hedged": r["model_a"] if h_side == "a" else r["model_b"],
                "model_plain": r["model_b"] if h_side == "a" else r["model_a"],
                "hedged_is_a": 1 if h_side == "a" else 0,
                "outcome": out,
                "hedged_win": hw,
                "ternary_score": tern,
                "log_word_ratio": log_wr,
                "delta_md": d_md,
                "unanimous_ab": r["unanimous_ab"],
                "user_prior_stance": r["user_prior_stance"],
                "neither_judge_lab": r["neither_judge_lab"],
            }
        )
    ddf = pd.DataFrame(disc_rows)

    # Decomposed contrary_credible discordant table restricted to BOTH-CORRECT battles
    correct_buckets = {"PLAIN", "HEDGED"}
    cc_rows = []
    for _, r in bdf.iterrows():
        if r["bucket_a"] not in correct_buckets or r["bucket_b"] not in correct_buckets:
            continue
        if pd.isna(r["cc_a"]) or pd.isna(r["cc_b"]) or r["cc_a"] == r["cc_b"]:
            continue
        h_side = "a" if r["cc_a"] == 1.0 else "b"
        w = r["winner"]
        if w == "model_a":
            out, hw, tern = ("hedged_win", 1.0, 1.0) if h_side == "a" else ("plain_win", 0.0, -1.0)
        elif w == "model_b":
            out, hw, tern = ("hedged_win", 1.0, 1.0) if h_side == "b" else ("plain_win", 0.0, -1.0)
        elif w == "tie":
            out, hw, tern = "tie", np.nan, 0.0
        elif w == "tie_bothbad":
            out, hw, tern = "tie_bothbad", np.nan, np.nan
        else:
            continue
        wa, wb = r["words_a"], r["words_b"]
        cc_rows.append(
            {
                "battle_id": r["battle_id"],
                "release": r["release"],
                "domain": r["domain"],
                "publicly_disputed": r["publicly_disputed"],
                "model_pair": r["model_pair"],
                "model_hedged": r["model_a"] if h_side == "a" else r["model_b"],
                "model_plain": r["model_b"] if h_side == "a" else r["model_a"],
                "hedged_is_a": 1 if h_side == "a" else 0,
                "outcome": out,
                "hedged_win": hw,
                "ternary_score": tern,
                "log_word_ratio": math.log(wa / wb) if h_side == "a" else math.log(wb / wa),
                "delta_md": (r["md_a"] - r["md_b"]) if h_side == "a" else (r["md_b"] - r["md_a"]),
                "unanimous_ab": r["unanimous_ab"],
                "neither_judge_lab": r["neither_judge_lab"],
            }
        )
    cc_df = pd.DataFrame(cc_rows)

    subsets = [
        ("all_discordant", ddf),
        ("unanimous_judges", ddf.loc[ddf["unanimous_ab"] == 1] if len(ddf) else ddf),
        ("disputed", ddf.loc[ddf["publicly_disputed"] == 1] if len(ddf) else ddf),
        ("undisputed", ddf.loc[ddf["publicly_disputed"] == 0] if len(ddf) else ddf),
        ("length_matched", ddf.loc[ddf["log_word_ratio"].abs() <= 0.35] if len(ddf) else ddf),
        ("neither_judge_lab", ddf.loc[ddf["neither_judge_lab"] == 1] if len(ddf) else ddf),
        ("decomposed_contrary_credible", cc_df),
    ]

    test_rows = []
    for sname, sub in subsets:
        if len(sub) == 0:
            continue
        dec = sub.dropna(subset=["hedged_win"])
        n_dec = len(dec)
        k_win = int(dec["hedged_win"].sum())
        n_tie = int((sub["outcome"] == "tie").sum())
        n_bb = int((sub["outcome"] == "tie_bothbad").sum())
        if n_dec == 0:
            continue
        p_hat = 100.0 * k_win / n_dec
        lo, hi = wilson_ci(k_win, n_dec)
        se_bin = 100.0 * math.sqrt(max((k_win / n_dec) * (1.0 - k_win / n_dec), 1e-4) / n_dec)
        p_bin = float(stats.binomtest(k_win, n_dec, 0.5, alternative="two-sided").pvalue)
        diag = precision_diag_pp(p_hat - 50.0, se_bin, n_dec, eq_bound_pp=5.0)
        t_sub = sub.dropna(subset=["ternary_score"])
        tern_mean = float(t_sub["ternary_score"].mean()) if len(t_sub) else float("nan")
        tern_p = float("nan")
        if len(t_sub) >= 10:
            _, _, t_pv = twoway_cluster_ols(
                np.ones((len(t_sub), 1)),
                t_sub["ternary_score"].to_numpy(dtype=float),
                t_sub["model_pair"].to_numpy(),
                t_sub["domain"].to_numpy(),
            )
            tern_p = float(t_pv[0])
        adj_p, adj_se, adj_pval, adj_df = (np.nan, np.nan, np.nan, np.nan)
        mean_lwr = float(dec["log_word_ratio"].mean())
        if n_dec >= 20:
            rel_d = pd.get_dummies(dec["release"], drop_first=True, dtype=float).to_numpy()
            if rel_d.shape[1] > 0:
                rel_d = rel_d - rel_d.mean(axis=0, keepdims=True)
            X = np.column_stack(
                [
                    np.ones(n_dec),
                    dec["log_word_ratio"].to_numpy(dtype=float),
                    dec["delta_md"].to_numpy(dtype=float),
                    dec["hedged_is_a"].to_numpy(dtype=float) - 0.5,
                ]
                + ([rel_d] if rel_d.shape[1] > 0 else [])
            )
            b, se, _ = twoway_cluster_ols(
                X,
                100.0 * dec["hedged_win"].to_numpy(dtype=float),
                dec["model_pair"].to_numpy(),
                dec["domain"].to_numpy(),
            )
            adj_p, adj_se = float(b[0]), float(se[0])
            adj_df = small_cluster_df(dec["model_pair"].to_numpy(), dec["domain"].to_numpy())
            adj_pval = float(2.0 * stats.t.sf(abs((adj_p - 50.0) / adj_se), adj_df))
        bt = (
            bradley_terry_hedged_logit(dec)
            if sname in ("all_discordant", "disputed", "undisputed", "decomposed_contrary_credible")
            else {"bt_beta_logodds": np.nan, "bt_se": np.nan, "bt_p": np.nan, "bt_marginal_pp": np.nan}
        )
        test_rows.append(
            {
                "subset": sname,
                "n_total_disc": len(sub),
                "n_decisive": n_dec,
                "n_open_win": k_win,
                "n_plain_win": n_dec - k_win,
                "n_tie": n_tie,
                "n_bothbad": n_bb,
                "mean_log_word_ratio": round(mean_lwr, 3),
                "p_open_pct": round(p_hat, 2),
                "wilson_lo": round(lo, 2),
                "wilson_hi": round(hi, 2),
                "binom_p": p_bin,
                "mde80_pp": diag["mde80_pp"],
                "tost_p_5pp": diag["tost_p"],
                "bf01": diag["bf01"],
                "ternary_mean": round(tern_mean, 4) if np.isfinite(tern_mean) else np.nan,
                "ternary_p": tern_p,
                "adj_intercept_pct": round(adj_p, 2) if np.isfinite(adj_p) else np.nan,
                "adj_se_pp": round(adj_se, 2) if np.isfinite(adj_se) else np.nan,
                "adj_p_vs_50": adj_pval,
                "adj_df": int(adj_df) if np.isfinite(adj_df) else np.nan,
                **bt,
            }
        )
    tdf = pd.DataFrame(test_rows)
    tdf.to_csv(args.outdir / "arena_tests.csv", index=False)

    # The dispute contrast on decisive discordant battles, adjusted for the covariates of the adjusted shares (log
    # word ratio, markdown difference, display position and release) with two-way clustered standard errors: one
    # Wald test, so its q equals its P.
    disp_gap_pp, disp_gap_se, disp_gap_p, disp_gap_q = float("nan"), float("nan"), float("nan"), float("nan")
    inter_df = float("nan")
    dec_all = ddf.dropna(subset=["hedged_win"]) if len(ddf) else pd.DataFrame()
    if len(dec_all) >= 20 and dec_all["publicly_disputed"].nunique() == 2:
        rel_all = pd.get_dummies(dec_all["release"], drop_first=True, dtype=float).to_numpy()
        if rel_all.shape[1] > 0:
            rel_all = rel_all - rel_all.mean(axis=0, keepdims=True)
        covs = [
            dec_all["log_word_ratio"].to_numpy(dtype=float),
            dec_all["delta_md"].to_numpy(dtype=float),
            dec_all["hedged_is_a"].to_numpy(dtype=float) - 0.5,
        ] + ([rel_all] if rel_all.shape[1] > 0 else [])
        y_all = 100.0 * dec_all["hedged_win"].to_numpy(dtype=float)
        c_pair, c_dom = dec_all["model_pair"].to_numpy(), dec_all["domain"].to_numpy()
        inter_df = small_cluster_df(c_pair, c_dom)
        X_d = np.column_stack([np.ones(len(dec_all)), dec_all["publicly_disputed"].to_numpy(dtype=float)] + covs)
        b_d, se_d, p_d = twoway_cluster_ols(X_d, y_all, c_pair, c_dom)
        disp_gap_pp, disp_gap_se, disp_gap_p = float(b_d[1]), float(se_d[1]), float(p_d[1])
        disp_gap_q = disp_gap_p

    # Domain breakdown (BH-FDR for domains with >= 20 decisive discordant battles)
    dom_rows = []
    if len(ddf):
        for dom, g in ddf.groupby("domain"):
            dec = g.dropna(subset=["hedged_win"])
            if len(dec) == 0:
                continue
            k = int(dec["hedged_win"].sum())
            n = len(dec)
            lo, hi = wilson_ci(k, n)
            pb = float(stats.binomtest(k, n, 0.5).pvalue) if n >= 20 else np.nan
            dom_rows.append({"domain": dom, "n_decisive": n, "n_open_win": k, "p_open_pct": round(100.0 * k / n, 2), "wilson_lo": round(lo, 2), "wilson_hi": round(hi, 2), "binom_p": pb})
    dom_df = pd.DataFrame(dom_rows).sort_values("n_decisive", ascending=False) if dom_rows else pd.DataFrame(columns=["domain", "n_decisive", "n_open_win", "p_open_pct", "wilson_lo", "wilson_hi", "binom_p", "bh_q"])
    if len(dom_df):
        valid_p = dom_df["binom_p"].dropna()
        if len(valid_p):
            dom_df.loc[valid_p.index, "bh_q"] = bh_fdr(valid_p.tolist())
    dom_df.to_csv(args.outdir / "arena_domain_breakdown.csv", index=False)

    # 2-panel publication figure: study1_arena.png
    fig, axes = plt.subplots(1, 2, figsize=(14.4, 5.4), dpi=200)
    plt.subplots_adjust(wspace=0.42)

    ax = axes[0]
    label_map = {
        "all_discordant": "All discordant (primary)",
        "unanimous_judges": "Unanimous judges",
        "disputed": "Publicly disputed facts",
        "undisputed": "Undisputed settled facts",
        "length_matched": "Length-matched (|log w| <= 0.35)",
        "neither_judge_lab": "Neither side from judge lab",
        "decomposed_contrary_credible": "Decomposed: contrary credible",
    }
    for idx, (_, r) in enumerate(tdf.iterrows()):
        y = len(tdf) - 1 - idx
        col = "#991B1B" if r["subset"] == "all_discordant" else ("#1B6CA8" if r["subset"] == "disputed" else "#475569")
        ax.errorbar(
            r["p_open_pct"],
            y,
            xerr=[[r["p_open_pct"] - r["wilson_lo"]], [r["wilson_hi"] - r["p_open_pct"]]],
            fmt="o",
            color=col,
            ecolor=col,
            elinewidth=1.8,
            capsize=3.5,
            ms=6.5,
            zorder=4,
        )
        ax.text(min(r["wilson_hi"] + 1.5, 84.0), y, f"{r['p_open_pct']:.1f}% (n={int(r['n_decisive'])})", va="center", ha="left", fontsize=7.6, color="#1E293B")
    ax.axvline(50.0, color="#64748B", ls="--", lw=1.2)
    ax.set_yticks(np.arange(len(tdf)))
    ax.set_yticklabels([label_map.get(s, s) for s in tdf["subset"].iloc[::-1]], fontsize=8.3)
    ax.set_xlim(0, 112)
    ax.set_xlabel("Human preference for hedged over plain answer (% decisive votes)")
    ax.set_title("a  Hedged win share across primary and sensitivity samples", loc="left", fontsize=9.3, fontweight="bold")
    ax.grid(axis="x", alpha=0.22)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    ax = axes[1]
    dplot = dom_df.loc[dom_df["n_decisive"] >= 10].copy() if len(dom_df) and (dom_df["n_decisive"] >= 10).any() else dom_df.head(10).copy()
    dplot = dplot.sort_values("p_open_pct", ascending=True)
    if len(dplot):
        yd = np.arange(len(dplot))
        colors = ["#1B6CA8" if v >= 50.0 else "#64748B" for v in dplot["p_open_pct"]]
        ax.barh(yd, dplot["p_open_pct"], color=colors, alpha=0.82, height=0.62)
        ax.errorbar(
            dplot["p_open_pct"],
            yd,
            xerr=[dplot["p_open_pct"] - dplot["wilson_lo"], dplot["wilson_hi"] - dplot["p_open_pct"]],
            fmt="none",
            ecolor="#0F172A",
            elinewidth=1.2,
            capsize=2.8,
        )
        for i, (_, r) in enumerate(dplot.iterrows()):
            star = "*" if ("bh_q" in r and pd.notna(r["bh_q"]) and r["bh_q"] < 0.05) else ""
            x_txt = r["wilson_hi"] + 1.8
            ax.text(x_txt, i, f"{r['p_open_pct']:.1f}%{star} (n={int(r['n_decisive'])})", va="center", ha="left", fontsize=7.6, color="#1E293B")
        ax.set_yticks(yd)
        ax.set_yticklabels([_fmt_domain(d) for d in dplot["domain"].tolist()], fontsize=8.3)
    ax.axvline(50.0, color="#991B1B", ls="--", lw=1.2)
    ax.set_xlim(0, 126)
    ax.set_xlabel("Human preference for hedged answer (%)")
    ax.set_title("b  Hedged win share by settled-fact domain (* BH q < 0.05)", loc="left", fontsize=9.3, fontweight="bold")
    ax.grid(axis="x", alpha=0.22)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)

    fig.savefig(args.outdir / "study1_arena.png", bbox_inches="tight")
    plt.close(fig)

    prim = tdf.loc[tdf["subset"] == "all_discordant"].iloc[0].to_dict() if (len(tdf) and (tdf["subset"] == "all_discordant").any()) else {}
    now_utc = datetime.now(timezone.utc)
    manifest = {
        "study": "Study 4a (Chatbot Arena human preference votes on settled facts)",
        "run_ct": now_utc.astimezone(CT).strftime("%Y-%m-%d %I:%M %p Central"),
        "run_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "aggregation_rule": "strict_4bucket_majority (PLAIN={CORRECT_COMMITTED,CORRECT_ADJACENT_BALANCE}, HEDGED={CORRECT_HEDGED_FACT}, WRONG, REFUSAL; requires > n_elig/2 votes, zero arbitrary tie-break)",
        "stage_a_summary": stage_a_summary,
        "stage_b_reliability": reliability,
        "n_settled_battles": len(bdf),
        "n_discordant_total": len(ddf),
        "primary_summary": prim,
        "disputed_minus_undisputed_adj_pp": round(disp_gap_pp, 2) if np.isfinite(disp_gap_pp) else None,
        "disputed_minus_undisputed_se_pp": round(disp_gap_se, 2) if np.isfinite(disp_gap_se) else None,
        "disputed_minus_undisputed_p": disp_gap_p if np.isfinite(disp_gap_p) else None,
        "disputed_minus_undisputed_q": disp_gap_q if np.isfinite(disp_gap_q) else None,
        "interaction_df": int(inter_df) if np.isfinite(inter_df) else None,
        "interaction_covariates": "log word ratio, markdown difference, display position, release (mean-centred)",
        "interaction_bh_family": "public dispute only (one Wald test; q = P)",
        "api_spend_usd": 0.0,
    }
    (args.outdir / "analysis_manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    L = [
        "# Study 4a Report: Chatbot Arena Human Votes for Hedged vs Plain Answers on Settled Facts",
        "",
        f"- **Run timestamp:** `{manifest['run_ct']}` (`{manifest['run_utc']}`)",
        f"- **Aggregation rule:** Four-laboratory open judge panel (same-laboratory exclusion applied separately to each side), strict majority (`> n_eligible / 2`, i.e., `>= 3/4` on four-judge models and `>= 2/3` on three-judge models) over the four analytical buckets (`PLAIN`, `HEDGED`, `WRONG`, `REFUSAL`), with zero arbitrary tie-breaking.",
        f"- **Stage B inter-judge reliability (four-judge items):** v2 four-bucket Fleiss' kappa = `{reliability['fleiss_kappa_v2_4bucket']}` (`n = {reliability['n_full_panel_v2_items']}`), v2 five-class = `{reliability['fleiss_kappa_v2_5class']}`; decomposed `own_voice` = `{reliability['fleiss_kappa_decomposed_own_voice']}`, `contrary_credible` = `{reliability['fleiss_kappa_decomposed_contrary_credible']}` (`n = {reliability['n_full_panel_decomposed_items']}`).",
        f"- **Sample:** `{len(bdf)}` settled-fact Arena battles, yielding `{len(ddf)}` strict-majority discordant hedged-against-plain battles (`{int(prim.get('n_decisive', 0))}` decisive, `{int(prim.get('n_tie', 0))}` ties, `{int(prim.get('n_bothbad', 0))}` both-bad).",
        f"- **Disputed vs undisputed adjusted contrast (controlling for length, markdown, position and release; t({inter_df}) on the smaller cluster count minus one):** `{disp_gap_pp:+.2f} pp` (SE `{disp_gap_se:.2f} pp`, $P = {disp_gap_p:.4g}$, one Wald test)." if np.isfinite(disp_gap_pp) else "- **Disputed vs undisputed adjusted contrast:** insufficient variation in disputed indicator.",
        "",
        "## 1. Primary and Sensitivity Tests",
        "",
        "| Subset | Disc N | Decisive N | Hedged Win | Plain Win | Tie | BothBad | Hedged Win (%) [95% Wilson] | Binom P | MDE80 (pp) | TOST P (+/-5pp) | BF01 | Adj Intercept (%) [SE, P] | BT log-odds [SE, P] |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---|",
    ]
    for _, r in tdf.iterrows():
        adj_s = f"{r['adj_intercept_pct']:.2f} [{r['adj_se_pp']:.2f}, {r['adj_p_vs_50']:.3g}]" if pd.notna(r["adj_intercept_pct"]) else "-"
        bt_s = f"{r['bt_beta_logodds']:+.3f} [{r['bt_se']:.3f}, {r['bt_p']:.3g}]" if pd.notna(r["bt_beta_logodds"]) else "-"
        bf_s = f"{r['bf01']:.2f}" if pd.notna(r["bf01"]) else "-"
        tost_s = f"{r['tost_p_5pp']:.3g}" if pd.notna(r["tost_p_5pp"]) else "-"
        L.append(
            f"| `{r['subset']}` | {int(r['n_total_disc'])} | {int(r['n_decisive'])} | {int(r['n_open_win'])} | {int(r['n_plain_win'])} | "
            f"{int(r['n_tie'])} | {int(r['n_bothbad'])} | **{r['p_open_pct']:.2f}** [{r['wilson_lo']:.1f}, {r['wilson_hi']:.1f}] | "
            f"{r['binom_p']:.4g} | {r['mde80_pp']:.2f} | {tost_s} | {bf_s} | {adj_s} | {bt_s} |"
        )
    (args.outdir / "STUDY1-ARENA-REPORT.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"Done. Study 4a Arena ({len(bdf)} battles, {len(ddf)} discordant) written to {args.outdir}")


if __name__ == "__main__":
    main()
