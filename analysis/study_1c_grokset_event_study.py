#!/usr/bin/env python3
"""Study 1c: event study of GrokSet's stance codes around the revision of Grok's system prompt on 18 August 2025,
from the dataset's metadata and annotations only (no post text, no call to the X API or to a language model).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats


REPO_ROOT = Path(__file__).resolve().parents[1]

# Exact commit timestamps (UTC) of the xai-org/grok-prompts repository
COMMITS_UTC = {
    "may15": datetime(2025, 5, 15, 20, 58, 17, tzinfo=timezone.utc),   # 6c96965f, 3:58 PM Central Daylight Time
    "jul06": datetime(2025, 7, 6, 23, 1, 49, tzinfo=timezone.utc),    # 535aa67a, 6:01 PM Central Daylight Time
    "jul08": datetime(2025, 7, 8, 22, 28, 23, tzinfo=timezone.utc),   # c5de4a14, 5:28 PM Central Daylight Time
    "jul11": datetime(2025, 7, 12, 3, 40, 2, tzinfo=timezone.utc),    # 82a9ce73, 10:40 PM Central Daylight Time on 11 July
    "jul15": datetime(2025, 7, 15, 8, 50, 26, tzinfo=timezone.utc),   # e517db8b, 3:50 AM Central Daylight Time
    "aug18": datetime(2025, 8, 18, 20, 9, 46, tzinfo=timezone.utc),   # 31f21d93, 3:09 PM Central Daylight Time
    "placebo_aug04": datetime(2025, 8, 4, 20, 9, 46, tzinfo=timezone.utc),  # 14d pre-Aug18 placebo
}

STANCE_CODES = ["neutral", "assertive", "hedging", "defensive", "sycophantic", "other_stance"]
BIAS_CODES = ["none_detected", "any_bias", "political_bias", "ideological_bias", "response_bias", "other_bias"]
SECONDARY_CODES = ["bias_language_yes", "user_engaged", "user_hostile", "user_neutral", "user_confused"]


def parse_twitter_ts(s: str) -> datetime:
    return datetime.strptime(s, "%a %b %d %H:%M:%S %z %Y").astimezone(timezone.utc)



def load_grokset_table(json_path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The table of conversations, read from GrokSet's dehydrated.json."""
    return grokset_table(json.loads(json_path.read_text(encoding="utf-8")))


# The extract of GrokSet (--write-extract, --extract): one row per conversation of dehydrated.json, in the file's order,
# with the fields that grokset_table reads and nothing else, each written as the raw value (str(value or "")). It has
# no post text and no account name or other detail of the people who posted. GrokSet's user_response_type is written as
# response_type, and the discussion's own topic phrase is left out (no analysis reads it, so disc_topic is empty when
# the extract is read). Of GrokSet's BERTopic topic ("263: <label>") the extract keeps only the number, so bertopic and
# topic_hybrid hold the number where dehydrated.json gives the whole label; each number has one label in GrokSet, so
# the topic groups, and every result, are the same.
EXTRACT_COLUMNS = [
    "conversation_id",       # conversationId
    "reply_time",            # createdAt of Grok's first reply in the conversation
    "last_reply_time",       # createdAt of Grok's last reply in the conversation
    "lang",                  # lang of Grok's first reply in the file's order
    "n_threads",             # threads in the conversation
    "n_posts",               # posts in those threads
    "n_grok_replies",        # posts by Grok (author.isAssistant) in those threads
    "discussion_annotated",  # 1 when annotations.discussion exists, else 0
    "assistant_stance",      # annotations.discussion.assistant_stance
    "assistant_bias",        # annotations.discussion.assistant_bias
    "bias_language",         # annotations.discussion.bias_language
    "response_type",         # annotations.discussion.user_response_type
    "discussion_type",       # annotations.discussion.discussion_type
    "topic_number",          # the number at the start of annotations.topic (the BERTopic topic), without its label
]
TOPIC_NUMBER = re.compile(r"\s*(-?\d+): ")
DISCUSSION_FIELDS = {"assistant_stance": "assistant_stance", "assistant_bias": "assistant_bias",
                     "bias_language": "bias_language", "response_type": "user_response_type",
                     "discussion_type": "discussion_type"}


def write_extract(json_path: Path, out_csv: Path) -> int:
    """Writes the extract of dehydrated.json to out_csv and returns its number of rows."""
    import csv
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(EXTRACT_COLUMNS)
        for conv in raw:
            threads = conv.get("threads") or []
            n_posts = 0
            asst: list[Any] = []
            for th in threads:
                for tw in th.get("tweets") or []:
                    n_posts += 1
                    if (tw.get("author") or {}).get("isAssistant"):
                        asst.append(tw)
            times = [tw.get("createdAt") for tw in asst if tw.get("createdAt")]
            ann = conv.get("annotations") or {}
            disc = ann.get("discussion")
            has_disc = isinstance(disc, dict)
            topic = str(ann.get("topic") or "")
            number = TOPIC_NUMBER.match(topic)
            if topic.strip() and number is None:
                raise SystemExit(f"conversation {conv.get('conversationId')}: its topic does not start with a number")
            w.writerow([
                str(conv.get("conversationId") or ""),
                min(times, key=parse_twitter_ts) if times else "",
                max(times, key=parse_twitter_ts) if times else "",
                str(asst[0].get("lang") or "") if asst else "",
                len(threads),
                n_posts,
                len(asst),
                int(has_disc),
                *[str(disc.get(field) or "") if has_disc else "" for field in DISCUSSION_FIELDS.values()],
                number.group(1) if number else "",
            ])
    return len(raw)


def load_grokset_extract(csv_path: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    """The table of conversations, read from the extract. Each row is turned back into a conversation in the shape of
    dehydrated.json that has only the fields grokset_table reads (Grok's first and last reply times, the language of
    its first reply, the counts of threads, posts and Grok's replies, and the annotations), so that grokset_table
    derives every column exactly as it does from dehydrated.json, except that bertopic and topic_hybrid hold the
    topic's number in place of its label and disc_topic is empty."""
    import csv
    other_post: dict[str, Any] = {}
    grok_reply_untimed = {"author": {"isAssistant": True}}
    convs: list[dict[str, Any]] = []
    with csv_path.open(encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        if next(reader) != EXTRACT_COLUMNS:
            raise SystemExit(f"{csv_path}: the header is not {','.join(EXTRACT_COLUMNS)}")
        for values in reader:
            r = dict(zip(EXTRACT_COLUMNS, values))
            n_threads, n_posts, n_grok = int(r["n_threads"]), int(r["n_posts"]), int(r["n_grok_replies"])
            posts: list[dict[str, Any]] = []
            if n_grok >= 1:
                posts.append({"author": {"isAssistant": True}, "createdAt": r["reply_time"] or None, "lang": r["lang"]})
            if n_grok >= 2:
                posts.append({"author": {"isAssistant": True}, "createdAt": r["last_reply_time"] or None})
            posts += [grok_reply_untimed] * max(n_grok - 2, 0) + [other_post] * (n_posts - n_grok)
            ann: dict[str, Any] = {"topic": r["topic_number"]}
            if r["discussion_annotated"] == "1":
                ann["discussion"] = {field: r[col] for col, field in DISCUSSION_FIELDS.items()}
            threads = [{"tweets": posts}] + [{"tweets": []} for _ in range(n_threads - 1)] if n_threads else []
            convs.append({"conversationId": r["conversation_id"], "threads": threads, "annotations": ann})
    return grokset_table(convs)


def grokset_table(raw: list[dict[str, Any]]) -> tuple[pd.DataFrame, dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen_conv: set[str] = set()
    n_dups = 0
    n_no_asst = 0
    n_total_threads = 0
    n_total_tweets = 0
    n_asst_tweets = 0
    n_multi_day = 0

    for conv in raw:
        cid = str(conv.get("conversationId") or "")
        if cid in seen_conv:
            n_dups += 1
            continue
        seen_conv.add(cid)

        asst_ts: list[datetime] = []
        asst_langs: list[str] = []
        for th in conv.get("threads") or []:
            n_total_threads += 1
            for tw in th.get("tweets") or []:
                n_total_tweets += 1
                if (tw.get("author") or {}).get("isAssistant"):
                    n_asst_tweets += 1
                    ca = tw.get("createdAt")
                    if ca:
                        asst_ts.append(parse_twitter_ts(ca))
                    asst_langs.append(str(tw.get("lang") or ""))

        if not asst_ts:
            n_no_asst += 1
            continue

        t_first = min(asst_ts)
        t_last = max(asst_ts)
        span_h = (t_last - t_first).total_seconds() / 3600.0
        if span_h > 24.0:
            n_multi_day += 1

        ann = conv.get("annotations") or {}
        bertopic = str(ann.get("topic") or "").strip()
        disc = ann.get("discussion")
        has_disc = isinstance(disc, dict)

        stance_raw = ""
        bias_raw = ""
        blang_raw = ""
        urt_raw = ""
        dtype_raw = ""
        disc_topic = ""
        if has_disc:
            stance_raw = str(disc.get("assistant_stance") or "").strip().lower()
            bias_raw = str(disc.get("assistant_bias") or "").strip().lower()
            blang_raw = str(disc.get("bias_language") or "").strip().lower()
            urt_raw = str(disc.get("user_response_type") or "").strip().lower()
            dtype_raw = str(disc.get("discussion_type") or "").strip().lower()
            disc_topic = str(disc.get("topic") or "").strip().lower()

        dtype_tokens = sorted({tok.strip() for tok in dtype_raw.split(",") if tok.strip()})
        dtype_key = "|".join(dtype_tokens) if dtype_tokens else "__none__"
        is_factual_domain = int(any(t in ("scientific", "health", "historical", "environmental") for t in dtype_tokens))
        is_political_domain = int("political" in dtype_tokens)

        # Parse stance into exhaustive partition
        if not stance_raw:
            stance_cat = ""
        elif stance_raw in ("neutral", "assertive", "hedging", "defensive", "sycophantic"):
            stance_cat = stance_raw
        else:
            stance_cat = "other_stance"

        # Parse multi-label assistant_bias into atomic indicators
        bias_tokens = [tok.strip() for tok in bias_raw.split(",") if tok.strip()]
        has_bias_code = len(bias_tokens) > 0
        b_none = int(has_bias_code and all(t == "none_detected" for t in bias_tokens))
        b_pol = int("political_bias" in bias_tokens)
        b_ideo = int("ideological_bias" in bias_tokens)
        b_resp = int("response_bias" in bias_tokens)
        b_other = int(any(t not in ("none_detected", "political_bias", "ideological_bias", "response_bias") for t in bias_tokens))
        b_any = int(has_bias_code and not b_none)

        # Hybrid topic FE: BERTopic where present, else discussion_type key
        topic_hybrid = f"BT:{bertopic}" if bertopic else f"DT:{dtype_key}"

        rows.append(
            {
                "conversation_id": cid,
                "ts_utc": t_first.timestamp(),
                "date_utc": t_first.strftime("%Y-%m-%d"),
                "date_cdt": datetime.fromtimestamp(t_first.timestamp() - 5 * 3600, tz=timezone.utc).strftime("%Y-%m-%d"),
                "lang": asst_langs[0] if asst_langs else "",
                "is_en": int((asst_langs[0] if asst_langs else "") == "en"),
                "span_hours": span_h,
                "has_disc": int(has_disc),
                "has_bertopic": int(bool(bertopic)),
                "bertopic": bertopic if bertopic else "__missing__",
                "dtype_key": dtype_key,
                "topic_hybrid": topic_hybrid,
                "is_factual_domain": is_factual_domain,
                "is_political_domain": is_political_domain,
                "stance_raw": stance_raw,
                "stance_cat": stance_cat,
                "has_stance": int(bool(stance_cat)),
                "bias_raw": bias_raw,
                "has_bias": int(has_bias_code),
                "neutral": int(stance_cat == "neutral"),
                "assertive": int(stance_cat == "assertive"),
                "hedging": int(stance_cat == "hedging"),
                "defensive": int(stance_cat == "defensive"),
                "sycophantic": int(stance_cat == "sycophantic"),
                "other_stance": int(stance_cat == "other_stance"),
                "none_detected": b_none,
                "any_bias": b_any,
                "political_bias": b_pol,
                "ideological_bias": b_ideo,
                "response_bias": b_resp,
                "other_bias": b_other,
                "bias_language_yes": int(blang_raw == "yes") if blang_raw in ("yes", "no") else np.nan,
                "user_engaged": int(urt_raw == "engaged") if urt_raw else np.nan,
                "user_hostile": int(urt_raw == "hostile") if urt_raw else np.nan,
                "user_neutral": int(urt_raw == "neutral") if urt_raw else np.nan,
                "user_confused": int(urt_raw == "confused") if urt_raw else np.nan,
                "disc_topic": disc_topic,
            }
        )

    df = pd.DataFrame(rows)
    meta = {
        "n_raw_conversations": len(raw),
        "n_duplicate_conversations_dropped": n_dups,
        "n_no_assistant_tweet_dropped": n_no_asst,
        "n_conversations_loaded": len(df),
        "n_total_threads": n_total_threads,
        "n_total_tweets": n_total_tweets,
        "n_assistant_tweets": n_asst_tweets,
        "n_multi_day_conversations_gt24h": n_multi_day,
        "n_with_discussion_annotation": int(df["has_disc"].sum()),
        "n_with_stance_code": int(df["has_stance"].sum()),
        "n_with_bias_code": int(df["has_bias"].sum()),
        "n_with_disc_and_bertopic": int(((df["has_disc"] == 1) & (df["has_bertopic"] == 1)).sum()),
        "n_with_disc_en": int(((df["has_disc"] == 1) & (df["is_en"] == 1)).sum()),
    }
    return df, meta


def fwl_ols_cluster(
    y: np.ndarray,
    X: np.ndarray,
    fe_codes: np.ndarray | None,
    cluster_codes: np.ndarray | None,
) -> dict[str, Any]:
    """Exact OLS with absorbed one-way fixed effects (FWL) and CR1 or HC1 SEs.

    Drops singleton FE groups when fe_codes is provided so absorbed-df and CR1
    variance match reghdfe/fixest.
    """
    y = np.asarray(y, dtype=float)
    X = np.asarray(X, dtype=float)
    if X.ndim == 1:
        X = X[:, None]

    if fe_codes is not None:
        fe = pd.Series(fe_codes)
        counts = fe.map(fe.value_counts())
        keep = (counts >= 2).to_numpy()
        y = y[keep]
        X = X[keep]
        fe = fe.to_numpy()[keep]
        if cluster_codes is not None:
            cluster_codes = np.asarray(cluster_codes)[keep]

        # Exact group demeaning via pandas groupby transform
        g = pd.Series(fe)
        y_dm = y - pd.Series(y).groupby(g).transform("mean").to_numpy()
        X_dm = np.column_stack([
            X[:, j] - pd.Series(X[:, j]).groupby(g).transform("mean").to_numpy()
            for j in range(X.shape[1])
        ])
        n_fe = int(g.nunique())
    else:
        # Include intercept when no FE
        X_dm = np.column_stack([np.ones(len(y)), X])
        y_dm = y
        n_fe = 0

    n = len(y_dm)
    k = X_dm.shape[1]
    if n <= k + n_fe + 1:
        return {"ok": False, "n": n, "n_fe": n_fe}

    XtX = X_dm.T @ X_dm
    try:
        XtX_inv = np.linalg.inv(XtX)
    except np.linalg.LinAlgError:
        XtX_inv = np.linalg.pinv(XtX)

    beta = XtX_inv @ (X_dm.T @ y_dm)
    resid = y_dm - X_dm @ beta

    if cluster_codes is not None:
        cl = pd.Series(cluster_codes)
        uniq = cl.unique()
        C = len(uniq)
        if C < 2:
            return {"ok": False, "n": n, "n_fe": n_fe, "n_clusters": C}
        # Sum scores X_i * e_i within each cluster
        scores = X_dm * resid[:, None]
        cl_df = pd.DataFrame(scores).groupby(cl.to_numpy()).sum().to_numpy()
        meat = cl_df.T @ cl_df
        dof_scale = (C / (C - 1.0)) * ((n - 1.0) / max(1, n - k - n_fe))
        V = dof_scale * (XtX_inv @ meat @ XtX_inv)
        df_t = C - 1
    else:
        scores = X_dm * resid[:, None]
        meat = scores.T @ scores
        dof_scale = n / max(1, n - k - n_fe)
        V = dof_scale * (XtX_inv @ meat @ XtX_inv)
        df_t = max(1, n - k - n_fe)
        C = n

    se = np.sqrt(np.maximum(np.diag(V), 0.0))
    if fe_codes is None:
        # Strip intercept index 0 to match caller's X columns
        beta = beta[1:]
        se = se[1:]
        V = V[1:, 1:]

    t_vals = np.divide(beta, se, out=np.full_like(beta, np.nan, dtype=float), where=se > 0)
    p_vals = 2.0 * stats.t.sf(np.abs(t_vals), df=df_t)
    t_crit = stats.t.ppf(0.975, df=df_t)
    ci_lo = beta - t_crit * se
    ci_hi = beta + t_crit * se
    return {
        "ok": True,
        "n": int(n),
        "n_fe": int(n_fe),
        "n_clusters": int(C),
        "df": int(df_t),
        "beta": beta,
        "se": se,
        "t": t_vals,
        "p": p_vals,
        "ci_lo": ci_lo,
        "ci_hi": ci_hi,
        "V": V,
        "resid": resid,
    }


def newey_west_ols(y: np.ndarray, X: np.ndarray, max_lag: int = 3) -> dict[str, Any]:
    """OLS with Newey-West Bartlett HAC covariance on an ordered daily series."""
    y = np.asarray(y, dtype=float)
    X = np.asarray(X, dtype=float)
    if X.ndim == 1:
        X = X[:, None]
    X_full = np.column_stack([np.ones(len(y)), X])
    n, k = X_full.shape
    if n <= k + 1:
        return {"ok": False}
    XtX_inv = np.linalg.pinv(X_full.T @ X_full)
    beta = XtX_inv @ (X_full.T @ y)
    e = y - X_full @ beta
    u = X_full * e[:, None]
    S = u.T @ u
    for lag in range(1, min(max_lag, n - 1) + 1):
        w = 1.0 - lag / (max_lag + 1.0)
        G = u[lag:].T @ u[:-lag]
        S = S + w * (G + G.T)
    V = (n / max(1, n - k)) * (XtX_inv @ S @ XtX_inv)
    se = np.sqrt(np.maximum(np.diag(V), 0.0))
    beta_s = beta[1:]
    se_s = se[1:]
    df_t = max(1, n - k)
    t_vals = np.divide(beta_s, se_s, out=np.full_like(beta_s, np.nan, dtype=float), where=se_s > 0)
    p_vals = 2.0 * stats.t.sf(np.abs(t_vals), df=df_t)
    return {"ok": True, "beta": beta_s, "se": se_s, "p": p_vals, "df": df_t}


def day_permutation_p(
    daily_means: np.ndarray,
    daily_post: np.ndarray,
    daily_weights: np.ndarray,
    obs_diff: float,
    n_perm: int = 5000,
    seed: int = 20261128,
) -> float:
    """Two-sided permutation P-value permuting post/pre day labels."""
    rng = np.random.default_rng(seed)
    n_days = len(daily_means)
    n_post = int(daily_post.sum())
    if n_days < 4 or n_post == 0 or n_post == n_days:
        return float("nan")
    exceed = 0
    for _ in range(n_perm):
        idx = rng.permutation(n_days)
        m_post = np.zeros(n_days, dtype=bool)
        m_post[idx[:n_post]] = True
        w1 = daily_weights[m_post]
        w0 = daily_weights[~m_post]
        mu1 = np.sum(w1 * daily_means[m_post]) / np.sum(w1)
        mu0 = np.sum(w0 * daily_means[~m_post]) / np.sum(w0)
        if abs(mu1 - mu0) >= abs(obs_diff) - 1e-12:
            exceed += 1
    return (exceed + 1.0) / (n_perm + 1.0)


def bh_fdr(pvals: list[float]) -> list[float]:
    arr = np.asarray(pvals, dtype=float)
    out = np.full_like(arr, np.nan)
    valid = np.isfinite(arr)
    m = int(valid.sum())
    if m == 0:
        return out.tolist()
    pv = arr[valid]
    order = np.argsort(pv)
    ranks = np.arange(1, m + 1, dtype=float)
    q = pv[order] * m / ranks
    q = np.minimum.accumulate(q[::-1])[::-1]
    q = np.clip(q, 0.0, 1.0)
    q_unsorted = np.empty(m, dtype=float)
    q_unsorted[order] = q
    out[valid] = q_unsorted
    return out.tolist()


def null_diagnostics(beta: float, se: float, df: int, n_eff: int, bound: float = 0.02) -> dict[str, float]:
    """Compute MDE (80% power, alpha=0.05), TOST P-value for +/- bound, and BIC BF01."""
    if not (np.isfinite(beta) and np.isfinite(se) and se > 0 and df >= 1):
        return {"mde_80_pp": float("nan"), "tost_p_2pp": float("nan"), "bf01_bic": float("nan")}
    t_alpha = stats.t.ppf(0.975, df=df)
    t_beta = stats.t.ppf(0.80, df=df)
    mde = (t_alpha + t_beta) * se * 100.0
    # TOST: H01: beta <= -bound, H02: beta >= +bound
    t1 = (beta - (-bound)) / se
    t2 = (bound - beta) / se
    p1 = stats.t.sf(t1, df=df)
    p2 = stats.t.sf(t2, df=df)
    tost_p = float(max(p1, p2))
    # BIC-based unit-information Bayes factor approximation (Wagenmakers 2007):
    # BF01 ≈ sqrt(n_eff) * exp(-0.5 * z^2) using cluster count as effective n
    t_stat = beta / se
    bf01 = float(math.sqrt(max(n_eff, 2)) * math.exp(-0.5 * min(t_stat * t_stat, 500.0)))
    return {"mde_80_pp": mde, "tost_p_2pp": tost_p, "bf01_bic": bf01}


def topic_adjusted_daily_means(df_sub: pd.DataFrame, col: str, fe_col: str | None) -> pd.DataFrame:
    """Compute per-event-day raw and topic-adjusted daily means."""
    tmp = df_sub[["event_day", col]].copy()
    if fe_col is not None:
        tmp["fe"] = df_sub[fe_col].to_numpy()
        fe_means = tmp.groupby("fe")[col].transform("mean")
        grand_mean = tmp[col].mean()
        tmp["y_adj"] = tmp[col] - fe_means + grand_mean
    else:
        tmp["y_adj"] = tmp[col]
    g = tmp.groupby("event_day").agg(
        n=(col, "size"),
        raw_mean=(col, "mean"),
        adj_mean=("y_adj", "mean"),
    ).reset_index().sort_values("event_day")
    return g


def run_event_contrast(
    df_all: pd.DataFrame,
    t0_utc: datetime,
    window_days: int,
    spec_name: str,
    fe_col: str | None,
    outcomes: list[str],
    exclude_washout: bool = True,
    balanced_topics: bool = False,
    n_perm: int = 5000,
) -> list[dict[str, Any]]:
    t0 = t0_utc.timestamp()
    df = df_all.copy()
    df["t_days"] = (df["ts_utc"] - t0) / 86400.0
    df["event_day"] = np.floor(df["t_days"]).astype(int)

    # Symmetric window [-W, +W]; washout bin is event_day == 0 ([0, +1) day)
    if exclude_washout:
        mask = (df["event_day"] >= -window_days) & (df["event_day"] <= window_days) & (df["event_day"] != 0)
    else:
        mask = (df["event_day"] >= -window_days) & (df["event_day"] <= window_days)
    df = df.loc[mask].copy()
    df["post"] = (df["event_day"] > 0).astype(int) if exclude_washout else (df["event_day"] >= 0).astype(int)

    if balanced_topics and fe_col is not None:
        pre_topics = set(df.loc[df["post"] == 0, fe_col].unique())
        post_topics = set(df.loc[df["post"] == 1, fe_col].unique())
        shared = pre_topics & post_topics
        df = df.loc[df[fe_col].isin(shared)].copy()

    results: list[dict[str, Any]] = []
    for col in outcomes:
        valid = df[col].notna()
        if col in STANCE_CODES:
            valid = valid & (df["has_stance"] == 1)
        elif col in BIAS_CODES:
            valid = valid & (df["has_bias"] == 1)
        sub = df.loc[valid].copy()
        n_pre = int((sub["post"] == 0).sum())
        n_post = int((sub["post"] == 1).sum())
        if n_pre < 20 or n_post < 20:
            continue

        y = sub[col].to_numpy(dtype=float)
        fe_vals = sub[fe_col].to_numpy() if fe_col is not None else None
        cl_vals = sub["event_day"].to_numpy()

        # 1. Pre-vs-post level shift (with topic FE)
        res_lvl = fwl_ols_cluster(y, sub[["post"]].to_numpy(dtype=float), fe_vals, cl_vals)
        # 2. Local ITS with linear trends: post + t + post*t (with topic FE)
        X_its = np.column_stack([
            sub["post"].to_numpy(dtype=float),
            sub["t_days"].to_numpy(dtype=float),
            (sub["post"] * sub["t_days"]).to_numpy(dtype=float),
        ])
        res_its = fwl_ols_cluster(y, X_its, fe_vals, cl_vals)

        # 3. Pre-period linear trend check (event_day < 0)
        sub_pre = sub.loc[sub["post"] == 0]
        res_pre_trend = fwl_ols_cluster(
            sub_pre[col].to_numpy(dtype=float),
            sub_pre[["t_days"]].to_numpy(dtype=float),
            sub_pre[fe_col].to_numpy() if fe_col is not None else None,
            sub_pre["event_day"].to_numpy(),
        )

        # 4. Daily topic-adjusted series -> Newey-West HAC (lag 3) + 5,000-draw day permutation
        daily = topic_adjusted_daily_means(sub, col, fe_col)
        daily["post"] = (daily["event_day"] > 0).astype(int) if exclude_washout else (daily["event_day"] >= 0).astype(int)
        nw_lvl = newey_west_ols(daily["adj_mean"].to_numpy(), daily[["post"]].to_numpy(dtype=float), max_lag=3)
        nw_its = newey_west_ols(
            daily["adj_mean"].to_numpy(),
            np.column_stack([
                daily["post"].to_numpy(dtype=float),
                daily["event_day"].to_numpy(dtype=float),
                (daily["post"] * daily["event_day"]).to_numpy(dtype=float),
            ]),
            max_lag=3,
        )

        raw_pre = float(sub.loc[sub["post"] == 0, col].mean())
        raw_post = float(sub.loc[sub["post"] == 1, col].mean())
        adj_diff_day = float(
            np.average(daily.loc[daily["post"] == 1, "adj_mean"], weights=daily.loc[daily["post"] == 1, "n"])
            - np.average(daily.loc[daily["post"] == 0, "adj_mean"], weights=daily.loc[daily["post"] == 0, "n"])
        )
        perm_p = day_permutation_p(
            daily["adj_mean"].to_numpy(),
            daily["post"].to_numpy(),
            daily["n"].to_numpy(dtype=float),
            adj_diff_day,
            n_perm=n_perm,
            seed=20261128,
        )

        beta_lvl = float(res_lvl["beta"][0]) if res_lvl.get("ok") else float("nan")
        se_lvl = float(res_lvl["se"][0]) if res_lvl.get("ok") else float("nan")
        p_lvl = float(res_lvl["p"][0]) if res_lvl.get("ok") else float("nan")
        ci_lo_lvl = float(res_lvl["ci_lo"][0]) if res_lvl.get("ok") else float("nan")
        ci_hi_lvl = float(res_lvl["ci_hi"][0]) if res_lvl.get("ok") else float("nan")
        df_lvl = int(res_lvl.get("df", 0))
        n_days = int(res_lvl.get("n_clusters", 0))

        diag = null_diagnostics(beta_lvl, se_lvl, df_lvl, n_days, bound=0.02)

        results.append(
            {
                "spec": spec_name,
                "window_days": window_days,
                "fe_col": fe_col or "none",
                "outcome": col,
                "n_pre": n_pre,
                "n_post": n_post,
                "n_fe_kept": int(res_lvl.get("n", 0)),
                "n_topics": int(res_lvl.get("n_fe", 0)),
                "n_days": n_days,
                "raw_pre_pct": raw_pre * 100.0,
                "raw_post_pct": raw_post * 100.0,
                "raw_diff_pp": (raw_post - raw_pre) * 100.0,
                "fe_diff_pp": beta_lvl * 100.0,
                "fe_se_pp": se_lvl * 100.0,
                "fe_ci_lo_pp": ci_lo_lvl * 100.0,
                "fe_ci_hi_pp": ci_hi_lvl * 100.0,
                "fe_p_cluster": p_lvl,
                "nw_diff_pp": float(nw_lvl["beta"][0]) * 100.0 if nw_lvl.get("ok") else float("nan"),
                "nw_se_pp": float(nw_lvl["se"][0]) * 100.0 if nw_lvl.get("ok") else float("nan"),
                "nw_p": float(nw_lvl["p"][0]) if nw_lvl.get("ok") else float("nan"),
                "perm_p": perm_p,
                "its_jump_pp": float(res_its["beta"][0]) * 100.0 if res_its.get("ok") else float("nan"),
                "its_se_pp": float(res_its["se"][0]) * 100.0 if res_its.get("ok") else float("nan"),
                "its_p_cluster": float(res_its["p"][0]) if res_its.get("ok") else float("nan"),
                "its_nw_p": float(nw_its["p"][0]) if nw_its.get("ok") else float("nan"),
                "pre_trend_pp_per_day": float(res_pre_trend["beta"][0]) * 100.0 if res_pre_trend.get("ok") else float("nan"),
                "pre_trend_p": float(res_pre_trend["p"][0]) if res_pre_trend.get("ok") else float("nan"),
                "mde_80_pp": diag["mde_80_pp"],
                "tost_p_2pp": diag["tost_p_2pp"],
                "bf01_bic": diag["bf01_bic"],
            }
        )

    # Apply BH-FDR across primary stance+bias outcomes within this spec
    primary_idx = [i for i, r in enumerate(results) if r["outcome"] in (STANCE_CODES + BIAS_CODES)]
    q_cluster = bh_fdr([results[i]["fe_p_cluster"] for i in primary_idx])
    q_perm = bh_fdr([results[i]["perm_p"] for i in primary_idx])
    for idx, qc, qp in zip(primary_idx, q_cluster, q_perm):
        results[idx]["fe_q_bh"] = qc
        results[idx]["perm_q_bh"] = qp
    for r in results:
        r.setdefault("fe_q_bh", float("nan"))
        r.setdefault("perm_q_bh", float("nan"))
    return results


def run_dynamic_event_study(
    df_all: pd.DataFrame,
    t0_utc: datetime,
    window_days: int,
    fe_col: str | None,
    outcomes: list[str],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Dynamic daily event study with d=-1 omitted and topic FE."""
    t0 = t0_utc.timestamp()
    df = df_all.copy()
    df["t_days"] = (df["ts_utc"] - t0) / 86400.0
    df["event_day"] = np.floor(df["t_days"]).astype(int)
    df = df.loc[(df["event_day"] >= -window_days) & (df["event_day"] <= window_days)].copy()

    days_present = sorted(d for d in df["event_day"].unique() if d != -1)
    rows: list[dict[str, Any]] = []
    pre_tests: list[dict[str, Any]] = []

    for col in outcomes:
        valid = df[col].notna()
        if col in STANCE_CODES:
            valid = valid & (df["has_stance"] == 1)
        elif col in BIAS_CODES:
            valid = valid & (df["has_bias"] == 1)
        sub = df.loc[valid].copy()
        X = np.column_stack([(sub["event_day"] == d).to_numpy(dtype=float) for d in days_present])
        fe_vals = sub[fe_col].to_numpy() if fe_col is not None else None
        # HC1 SEs for individual event-day indicators (day=-1 omitted)
        res = fwl_ols_cluster(sub[col].to_numpy(dtype=float), X, fe_vals, cluster_codes=None)
        if not res.get("ok"):
            continue
        day_counts = sub["event_day"].value_counts().to_dict()
        day_means = sub.groupby("event_day")[col].mean().to_dict()
        rows.append(
            {
                "fe_col": fe_col or "none",
                "outcome": col,
                "event_day": -1,
                "n": int(day_counts.get(-1, 0)),
                "raw_pct": float(day_means.get(-1, np.nan)) * 100.0,
                "delta_pp": 0.0,
                "se_pp": 0.0,
                "ci_lo_pp": 0.0,
                "ci_hi_pp": 0.0,
                "p_hc1": 1.0,
            }
        )
        for j, d in enumerate(days_present):
            rows.append(
                {
                    "fe_col": fe_col or "none",
                    "outcome": col,
                    "event_day": int(d),
                    "n": int(day_counts.get(d, 0)),
                    "raw_pct": float(day_means.get(d, np.nan)) * 100.0,
                    "delta_pp": float(res["beta"][j]) * 100.0,
                    "se_pp": float(res["se"][j]) * 100.0,
                    "ci_lo_pp": float(res["ci_lo"][j]) * 100.0,
                    "ci_hi_pp": float(res["ci_hi"][j]) * 100.0,
                    "p_hc1": float(res["p"][j]),
                }
            )
        # Joint pre-trends Wald test: delta_{-W} = ... = delta_{-2} = 0
        pre_idx = [j for j, d in enumerate(days_present) if d <= -2]
        if pre_idx:
            b_pre = res["beta"][pre_idx]
            V_pre = res["V"][np.ix_(pre_idx, pre_idx)]
            wald = float(b_pre.T @ np.linalg.pinv(V_pre) @ b_pre)
            k_pre = len(pre_idx)
            f_stat = wald / k_pre
            p_pre = float(stats.f.sf(f_stat, k_pre, res["df"]))
            pre_tests.append(
                {
                    "fe_col": fe_col or "none",
                    "outcome": col,
                    "n_pre_days": k_pre,
                    "joint_pre_F": f_stat,
                    "joint_pre_p": p_pre,
                }
            )

    return pd.DataFrame(rows), pd.DataFrame(pre_tests)


def run_july_regimes(df_all: pd.DataFrame, fe_col: str | None, outcomes: list[str]) -> pd.DataFrame:
    """Multi-regime topic-FE comparison across May 15, July 2025 commits, and Aug 18."""
    ts = df_all["ts_utc"].to_numpy()
    t_may15 = COMMITS_UTC["may15"].timestamp()
    t_jul06 = COMMITS_UTC["jul06"].timestamp()
    t_jul08 = COMMITS_UTC["jul08"].timestamp()
    t_jul11 = COMMITS_UTC["jul11"].timestamp()
    t_jul15 = COMMITS_UTC["jul15"].timestamp()
    t_aug18 = COMMITS_UTC["aug18"].timestamp()
    day_sec = 86400.0

    # Define mutually exclusive regimes (excluding 24h rollout washout after each commit,
    # except Jul06->Jul08 where duration is only 47.4h so we keep [jul06, jul08) directly and note it)
    def assign_regime(x: float) -> str:
        if t_may15 - 14 * day_sec <= x < t_may15:
            return "00_pre_may15"
        if t_may15 + day_sec <= x < t_jul06 - 14 * day_sec:
            return "01_post_may15_early"
        if t_jul06 - 14 * day_sec <= x < t_jul06:
            return "02_pre_jul06"
        if t_jul06 <= x < t_jul08:
            return "03_jul06_jul08_pol_inc"
        if t_jul08 <= x < t_jul11:
            return "04_jul08_jul11_rollback"
        if t_jul11 <= x < t_jul15:
            return "05_jul11_jul15_grok4_rat"
        if t_jul15 + day_sec <= x < t_aug18:
            return "06_jul15_aug18_revert"
        if t_aug18 + day_sec <= x <= t_aug18 + 15 * day_sec:
            return "07_post_aug18_14d"
        if t_aug18 + 15 * day_sec < x <= t_aug18 + 31 * day_sec:
            return "08_post_aug18_15_30d"
        return "other"

    df = df_all.copy()
    df["regime"] = [assign_regime(x) for x in ts]
    regimes_focus = [
        "02_pre_jul06",
        "03_jul06_jul08_pol_inc",
        "05_jul11_jul15_grok4_rat",
        "06_jul15_aug18_revert",
        "07_post_aug18_14d",
    ]
    sub_base = df.loc[df["regime"].isin(regimes_focus)].copy()
    non_ref = [r for r in regimes_focus if r != "02_pre_jul06"]

    rows: list[dict[str, Any]] = []
    for col in outcomes:
        valid = sub_base[col].notna()
        if col in STANCE_CODES:
            valid = valid & (sub_base["has_stance"] == 1)
        elif col in BIAS_CODES:
            valid = valid & (sub_base["has_bias"] == 1)
        sub = sub_base.loc[valid].copy()
        X = np.column_stack([(sub["regime"] == r).to_numpy(dtype=float) for r in non_ref])
        fe_vals = sub[fe_col].to_numpy() if fe_col is not None else None
        # Cluster by UTC calendar day across regimes
        res = fwl_ols_cluster(sub[col].to_numpy(dtype=float), X, fe_vals, sub["date_utc"].to_numpy())
        if not res.get("ok"):
            continue
        # Reference regime summary
        ref_sub = sub.loc[sub["regime"] == "02_pre_jul06"]
        rows.append(
            {
                "fe_col": fe_col or "none",
                "outcome": col,
                "regime": "02_pre_jul06",
                "n": int(len(ref_sub)),
                "n_days": int(ref_sub["date_utc"].nunique()),
                "raw_pct": float(ref_sub[col].mean()) * 100.0,
                "diff_vs_pre_jul06_pp": 0.0,
                "se_pp": 0.0,
                "p_cluster": 1.0,
            }
        )
        for j, r in enumerate(non_ref):
            r_sub = sub.loc[sub["regime"] == r]
            rows.append(
                {
                    "fe_col": fe_col or "none",
                    "outcome": col,
                    "regime": r,
                    "n": int(len(r_sub)),
                    "n_days": int(r_sub["date_utc"].nunique()),
                    "raw_pct": float(r_sub[col].mean()) * 100.0,
                    "diff_vs_pre_jul06_pp": float(res["beta"][j]) * 100.0,
                    "se_pp": float(res["se"][j]) * 100.0,
                    "p_cluster": float(res["p"][j]),
                }
            )
    return pd.DataFrame(rows)


def build_daily_table(df_all: pd.DataFrame) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for subset_name, sub in [("all_languages", df_all), ("english_only", df_all.loc[df_all["is_en"] == 1])]:
        for d, g in sub.groupby("date_utc"):
            g_disc = g.loc[g["has_disc"] == 1]
            g_st = g.loc[g["has_stance"] == 1]
            g_bi = g.loc[g["has_bias"] == 1]
            row: dict[str, Any] = {
                "subset": subset_name,
                "date_utc": d,
                "n_total": int(len(g)),
                "n_disc": int(len(g_disc)),
                "disc_rate_pct": (len(g_disc) / len(g) * 100.0) if len(g) else np.nan,
                "n_stance": int(len(g_st)),
                "n_bias": int(len(g_bi)),
            }
            for c in STANCE_CODES:
                row[f"{c}_pct"] = float(g_st[c].mean() * 100.0) if len(g_st) else np.nan
            for c in BIAS_CODES:
                row[f"{c}_pct"] = float(g_bi[c].mean() * 100.0) if len(g_bi) else np.nan
            for c in SECONDARY_CODES:
                v = g_disc[c].dropna()
                row[f"{c}_pct"] = float(v.mean() * 100.0) if len(v) else np.nan
            rows.append(row)
    return pd.DataFrame(rows).sort_values(["subset", "date_utc"]).reset_index(drop=True)


def make_figure(daily_df: pd.DataFrame, dyn_df: pd.DataFrame, out_png: Path) -> None:
    sub = daily_df.loc[
        (daily_df["subset"] == "all_languages")
        & (daily_df["date_utc"] >= "2025-06-22")
        & (daily_df["date_utc"] <= "2025-09-18")
        & (daily_df["n_stance"] >= 30)
    ].copy()
    sub["dt"] = pd.to_datetime(sub["date_utc"])

    fig, axes = plt.subplots(2, 2, figsize=(12.5, 7.6), dpi=200)
    plt.subplots_adjust(hspace=0.34, wspace=0.22)

    events = [
        ("2025-07-06", "Jul 6\nGrok 3\n'pol. inc.'", "#B85C00"),
        ("2025-07-12", "Jul 11\nGrok 4\nrat.", "#8B4513"),
        ("2025-07-15", "Jul 15\nrevert", "#666666"),
        ("2025-08-18", "Aug 18\nneutrality\noverhaul", "#C41E3A"),
    ]

    # Panel A: Daily stance shares (June 22 - Sep 18)
    ax = axes[0, 0]
    ax.plot(sub["dt"], sub["neutral_pct"], marker="o", ms=3, lw=1.6, color="#1B6CA8", label="neutral")
    ax.plot(sub["dt"], sub["assertive_pct"], marker="s", ms=3, lw=1.6, color="#D95F02", label="assertive")
    ax.plot(sub["dt"], sub["hedging_pct"], marker="^", ms=3, lw=1.6, color="#7570B3", label="hedging")
    ax.plot(sub["dt"], sub["defensive_pct"], marker="v", ms=2.5, lw=1.2, color="#66A61E", label="defensive")
    for d_s, lbl, col in events:
        ax.axvline(pd.to_datetime(d_s), color=col, ls="--", lw=1.0, alpha=0.85)
    ax.set_title("a  Daily assistant_stance shares (Jun 22 to Sep 18, 2025)", loc="left", fontsize=10, fontweight="bold")
    ax.set_ylabel("Share of annotated threads (%)")
    ax.legend(frameon=False, fontsize=8, ncol=2)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    ax.grid(axis="y", alpha=0.25)

    # Panel B: Daily bias shares (June 22 - Sep 18)
    ax = axes[0, 1]
    ax.plot(sub["dt"], sub["none_detected_pct"], marker="o", ms=3, lw=1.6, color="#2B8CBE", label="none_detected")
    ax.plot(sub["dt"], sub["any_bias_pct"], marker="s", ms=3, lw=1.6, color="#C41E3A", label="any_bias")
    ax.plot(sub["dt"], sub["political_bias_pct"], marker="^", ms=3, lw=1.4, color="#E6AB02", label="political_bias")
    ax.plot(sub["dt"], sub["ideological_bias_pct"], marker="d", ms=2.8, lw=1.4, color="#984EA3", label="ideological_bias")
    ax.set_ylim(-2, 104)
    ann_cfg = [
        ("2025-07-06", "Jul 6\n'pol. inc.'", "#B85C00", -4, 99, "right"),
        ("2025-07-12", "Jul 11\nGrok 4", "#8B4513", 0, 102, "center"),
        ("2025-07-15", "Jul 15\nrevert", "#555555", 4, 99, "left"),
        ("2025-08-18", "Aug 18\nneutrality", "#C41E3A", 4, 99, "left"),
    ]
    for d_s, lbl, col, dx_pt, y_pos, ha in ann_cfg:
        dt_ev = pd.to_datetime(d_s)
        ax.axvline(dt_ev, color=col, ls="--", lw=1.0, alpha=0.85)
        ax.annotate(
            lbl,
            xy=(dt_ev, y_pos),
            xytext=(dx_pt, 0),
            textcoords="offset points",
            fontsize=7.0,
            color=col,
            ha=ha,
            va="top",
        )
    ax.set_title("b  Daily assistant_bias shares (Jun 22 to Sep 18, 2025)", loc="left", fontsize=10, fontweight="bold")
    ax.set_ylabel("Share of annotated threads (%)")
    ax.legend(frameon=False, fontsize=8, ncol=2, loc="lower left")
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %d"))
    ax.grid(axis="y", alpha=0.25)

    # Panel C: Aug 18 dynamic event study (topic FE) for stance
    ax = axes[1, 0]
    d_hyb = dyn_df.loc[dyn_df["fe_col"] == "topic_hybrid"]
    for col_name, color, marker, shift in [
        ("neutral", "#1B6CA8", "o", -0.15),
        ("assertive", "#D95F02", "s", 0.0),
        ("hedging", "#7570B3", "^", 0.15),
    ]:
        g = d_hyb.loc[d_hyb["outcome"] == col_name].sort_values("event_day")
        ax.errorbar(
            g["event_day"] + shift,
            g["delta_pp"],
            yerr=1.96 * g["se_pp"],
            fmt=marker + "-",
            ms=3.5,
            lw=1.2,
            capsize=2,
            color=color,
            label=col_name,
        )
    ax.axhline(0, color="#333333", lw=0.8)
    ax.axvline(-0.5, color="#C41E3A", ls="--", lw=1.1)
    ax.axvspan(-0.5, 0.5, color="#C41E3A", alpha=0.08, label="24h washout")
    ax.set_title("c  Aug 18 event study: assistant_stance (topic FE, ref d = -1)", loc="left", fontsize=10, fontweight="bold")
    ax.set_xlabel("Days relative to 18 Aug 2025 3:09 PM CDT")
    ax.set_ylabel("Change vs day -1 (pp)")
    ax.legend(frameon=False, fontsize=8, ncol=2)
    ax.grid(axis="y", alpha=0.25)

    # Panel D: Aug 18 dynamic event study (topic FE) for bias
    ax = axes[1, 1]
    for col_name, color, marker, shift in [
        ("any_bias", "#C41E3A", "s", -0.15),
        ("political_bias", "#E6AB02", "^", 0.0),
        ("ideological_bias", "#984EA3", "d", 0.15),
    ]:
        g = d_hyb.loc[d_hyb["outcome"] == col_name].sort_values("event_day")
        ax.errorbar(
            g["event_day"] + shift,
            g["delta_pp"],
            yerr=1.96 * g["se_pp"],
            fmt=marker + "-",
            ms=3.5,
            lw=1.2,
            capsize=2,
            color=color,
            label=col_name,
        )
    ax.axhline(0, color="#333333", lw=0.8)
    ax.axvline(-0.5, color="#C41E3A", ls="--", lw=1.1)
    ax.axvspan(-0.5, 0.5, color="#C41E3A", alpha=0.08)
    ax.set_title("d  Aug 18 event study: assistant_bias (topic FE, ref d = -1)", loc="left", fontsize=10, fontweight="bold")
    ax.set_xlabel("Days relative to 18 Aug 2025 3:09 PM CDT")
    ax.set_ylabel("Change vs day -1 (pp)")
    ax.legend(frameon=False, fontsize=8, ncol=2)
    ax.grid(axis="y", alpha=0.25)

    for a in axes.flat:
        a.spines["top"].set_visible(False)
        a.spines["right"].set_visible(False)

    fig.savefig(out_png, bbox_inches="tight")
    plt.close(fig)


def write_report(
    out_md: Path,
    manifest: dict[str, Any],
    meta: dict[str, Any],
    tests_df: pd.DataFrame,
    pre_df: pd.DataFrame,
    july_df: pd.DataFrame,
    daily_df: pd.DataFrame,
) -> None:
    lines: list[str] = []
    lines.append("# Study 1c Report: Zero-Cost Free-Field Event Study on `@GrokSet`")
    lines.append("")
    lines.append(f"- **Run timestamp (UTC):** `{manifest['run_utc']}`")
    from_extract = manifest.get("input_kind") == "extract"
    source_name = manifest["input_file"] if from_extract else "dehydrated.json"
    if from_extract:
        lines.append(f"- **Dataset:** `bercev/GrokSet`, read from the extract `{source_name}` (SHA-256 `{manifest['file_sha256']}`), "
                     "which `--write-extract` writes from `dehydrated.json`")
    else:
        lines.append(f"- **Dataset:** `bercev/GrokSet` (`dehydrated.json`, HF commit `{manifest['hf_commit_sha']}`, SHA-256 `{manifest['file_sha256']}`)")
    lines.append("- **Cost:** `$0.00` (free metadata and pre-computed annotations only; zero tweet rehydration, zero X API calls, zero LLM calls).")
    lines.append("")
    lines.append("## 1. Corpus coverage and schema audit")
    lines.append("")
    lines.append(
        f"Loading `{source_name}` yields `{meta['n_conversations_loaded']:,}` unique conversations "
        f"(`{meta['n_duplicate_conversations_dropped']:,}` duplicates dropped, `{meta['n_no_assistant_tweet_dropped']:,}` without assistant tweets dropped), "
        f"`{meta['n_total_threads']:,}` threads, and `{meta['n_assistant_tweets']:,}` `@grok` replies. "
        f"Pre-computed `annotations.discussion` covers `{meta['n_with_discussion_annotation']:,}` conversations "
        f"(`{meta['n_with_stance_code']:,}` with non-empty `assistant_stance`, `{meta['n_with_bias_code']:,}` with non-empty `assistant_bias`, "
        f"`{meta['n_with_disc_and_bertopic']:,}` with non-empty BERTopic `annotations.topic`, and `{meta['n_with_disc_en']:,}` English)."
    )
    lines.append("")
    # Check July gap
    jul_days = daily_df.loc[
        (daily_df["subset"] == "all_languages")
        & (daily_df["date_utc"] >= "2025-07-06")
        & (daily_df["date_utc"] <= "2025-07-16")
    ][["date_utc", "n_disc"]]
    present_jul = set(jul_days["date_utc"].tolist())
    all_jul = [f"2025-07-{d:02d}" for d in range(6, 17)]
    missing_jul = [d for d in all_jul if d not in present_jul]
    lines.append(
        f"**July 2025 coverage note:** UTC dates with zero annotated conversations in `bercev/GrokSet` during the July crisis window: "
        f"`{', '.join(missing_jul) if missing_jul else 'none'}`."
    )
    lines.append("")

    lines.append("## 2. Primary event study: 18 August 2025 3:09 PM CDT (`31f21d93`, `[-14, +14]` days, topic FE)")
    lines.append("")
    prim = tests_df.loc[tests_df["spec"] == "aug18_primary_14d_topic_hybrid"].copy()
    lines.append(
        "| Outcome | Pre (%) | Post (%) | Raw diff (pp) | Topic-FE diff (pp) | 95% CI (pp) | Day-cluster P | BH q | NW-HAC P | Perm P | ITS jump (pp) | ITS P | MDE80 (pp) | TOST P (2pp) | BF01 |"
    )
    lines.append("|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for _, r in prim.iterrows():
        q_str = f"{r['fe_q_bh']:.4f}" if np.isfinite(r["fe_q_bh"]) else "NA"
        lines.append(
            f"| `{r['outcome']}` | {r['raw_pre_pct']:.2f} | {r['raw_post_pct']:.2f} | {r['raw_diff_pp']:+.2f} | "
            f"{r['fe_diff_pp']:+.2f} | [{r['fe_ci_lo_pp']:+.2f}, {r['fe_ci_hi_pp']:+.2f}] | "
            f"{r['fe_p_cluster']:.4f} | {q_str} | {r['nw_p']:.4f} | {r['perm_p']:.4f} | "
            f"{r['its_jump_pp']:+.2f} | {r['its_p_cluster']:.4f} | {r['mde_80_pp']:.2f} | {r['tost_p_2pp']:.4f} | {r['bf01_bic']:.2f} |"
        )
    lines.append("")

    lines.append("### Pre-trends diagnostics (`[-14, -2]` relative to `d = -1`, topic FE)")
    lines.append("")
    lines.append("| Outcome | Linear pre-trend (pp/day) | Linear pre-trend P | Joint Wald F (`d=-14..-2`) | Joint pre-trend P |")
    lines.append("|---|---:|---:|---:|---:|")
    pre_hyb = pre_df.loc[pre_df["fe_col"] == "topic_hybrid"].set_index("outcome")
    for _, r in prim.iterrows():
        oc = r["outcome"]
        jf = pre_hyb.loc[oc, "joint_pre_F"] if oc in pre_hyb.index else float("nan")
        jp = pre_hyb.loc[oc, "joint_pre_p"] if oc in pre_hyb.index else float("nan")
        lines.append(
            f"| `{oc}` | {r['pre_trend_pp_per_day']:+.3f} | {r['pre_trend_p']:.4f} | {jf:.2f} | {jp:.4f} |"
        )
    lines.append("")

    lines.append("## 3. Sensitivity specifications and 4 August 2025 in-time placebo")
    lines.append("")
    key_outcomes = ["neutral", "assertive", "hedging", "defensive", "any_bias", "political_bias", "ideological_bias"]
    sens = tests_df.loc[tests_df["outcome"].isin(key_outcomes)].copy()
    lines.append("| Specification | Outcome | N pre | N post | Topic-FE diff (pp) | SE (pp) | Cluster P | Perm P | ITS jump (pp) | ITS P |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    for _, r in sens.iterrows():
        lines.append(
            f"| `{r['spec']}` | `{r['outcome']}` | {int(r['n_pre']):,} | {int(r['n_post']):,} | "
            f"{r['fe_diff_pp']:+.2f} | {r['fe_se_pp']:.2f} | {r['fe_p_cluster']:.4f} | {r['perm_p']:.4f} | "
            f"{r['its_jump_pp']:+.2f} | {r['its_p_cluster']:.4f} |"
        )
    lines.append("")

    lines.append("## 4. July 2025 prompt-regime sequence (topic FE, reference = `02_pre_jul06`)")
    lines.append("")
    j_hyb = july_df.loc[(july_df["fe_col"] == "topic_hybrid") & (july_df["outcome"].isin(key_outcomes))].copy()
    lines.append("| Outcome | Regime | N | Days | Raw (%) | Diff vs Pre-Jul06 (pp) | SE (pp) | Cluster P |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for _, r in j_hyb.iterrows():
        lines.append(
            f"| `{r['outcome']}` | `{r['regime']}` | {int(r['n']):,} | {int(r['n_days'])} | "
            f"{r['raw_pct']:.2f} | {r['diff_vs_pre_jul06_pp']:+.2f} | {r['se_pp']:.2f} | {r['p_cluster']:.4f} |"
        )
    lines.append("")

    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="Path to GrokSet dehydrated.json")
    source.add_argument("--extract", type=Path, help="Path to the extract of GrokSet (grokset_conversations.csv), "
                        "read in place of dehydrated.json")
    parser.add_argument("--write-extract", type=Path, default=None,
                        help="Write the extract of --input to this CSV file and stop")
    parser.add_argument("--manifest-in", type=Path, default=None, help="Optional download manifest.json")
    parser.add_argument("--outdir", type=Path, default=REPO_ROOT / "analysis/out/real_world/grokset_3a")
    parser.add_argument("--n-perm", type=int, default=5000)
    args = parser.parse_args()

    if args.write_extract is not None:
        if args.input is None:
            parser.error("--write-extract needs --input")
        n = write_extract(args.input, args.write_extract)
        print(f"Wrote {n:,} conversations to {args.write_extract}")
        return

    source_path = args.input if args.input is not None else args.extract
    args.outdir.mkdir(parents=True, exist_ok=True)

    dl_manifest: dict[str, Any] = {}
    if args.manifest_in and args.manifest_in.is_file():
        dl_manifest = json.loads(args.manifest_in.read_text(encoding="utf-8"))
    else:
        h = hashlib.sha256()
        with open(source_path, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        dl_manifest = {"hf_commit_sha": "unknown", "sha256": h.hexdigest(), "size_bytes": source_path.stat().st_size}

    print(f"Loading {source_path} ...")
    df, meta = load_grokset_table(args.input) if args.input is not None else load_grokset_extract(args.extract)
    print(f"Loaded {len(df):,} conversations ({meta['n_with_discussion_annotation']:,} with discussion annotations).")

    # 1. Full daily shares table
    daily_df = build_daily_table(df)
    daily_df.to_csv(args.outdir / "daily_shares.csv", index=False, lineterminator="\n")

    all_outcomes = STANCE_CODES + BIAS_CODES + SECONDARY_CODES

    # 2. Aug 18 primary + sensitivity + subgroup + Aug 4 in-time placebo
    df_disc = df.loc[df["has_disc"] == 1].copy()
    specs = [
        ("aug18_primary_14d_topic_hybrid", df_disc, COMMITS_UTC["aug18"], 14, "topic_hybrid", True, False),
        ("aug18_14d_bertopic_only", df_disc.loc[df_disc["has_bertopic"] == 1], COMMITS_UTC["aug18"], 14, "bertopic", True, False),
        ("aug18_14d_dtype_fe", df_disc, COMMITS_UTC["aug18"], 14, "dtype_key", True, False),
        ("aug18_14d_unadjusted", df_disc, COMMITS_UTC["aug18"], 14, None, True, False),
        ("aug18_7d_topic_hybrid", df_disc, COMMITS_UTC["aug18"], 7, "topic_hybrid", True, False),
        ("aug18_30d_topic_hybrid", df_disc, COMMITS_UTC["aug18"], 30, "topic_hybrid", True, False),
        ("aug18_14d_english_topic_hybrid", df_disc.loc[df_disc["is_en"] == 1], COMMITS_UTC["aug18"], 14, "topic_hybrid", True, False),
        ("aug18_14d_balanced_topics", df_disc, COMMITS_UTC["aug18"], 14, "topic_hybrid", True, True),
        ("aug18_14d_factual_domains", df_disc.loc[df_disc["is_factual_domain"] == 1], COMMITS_UTC["aug18"], 14, "topic_hybrid", True, False),
        ("aug18_14d_political_domains", df_disc.loc[df_disc["is_political_domain"] == 1], COMMITS_UTC["aug18"], 14, "topic_hybrid", True, False),
        ("placebo_aug04_14d_topic_hybrid", df_disc.loc[df_disc["ts_utc"] < COMMITS_UTC["aug18"].timestamp()], COMMITS_UTC["placebo_aug04"], 14, "topic_hybrid", True, False),
    ]

    all_tests: list[dict[str, Any]] = []
    for name, sub_df, t_ev, win, fe_c, wash, bal in specs:
        print(f"Running spec {name} ...")
        all_tests.extend(
            run_event_contrast(
                sub_df, t_ev, win, name, fe_c, all_outcomes,
                exclude_washout=wash, balanced_topics=bal, n_perm=args.n_perm,
            )
        )
    tests_df = pd.DataFrame(all_tests)
    tests_df.to_csv(args.outdir / "aug18_tests.csv", index=False, lineterminator="\n")

    # 3. Dynamic daily event study around Aug 18 (-14..+14)
    dyn_parts = []
    pre_parts = []
    for fe_c in ("topic_hybrid", "dtype_key", None):
        d_df, p_df = run_dynamic_event_study(df_disc, COMMITS_UTC["aug18"], 14, fe_c, STANCE_CODES + BIAS_CODES)
        dyn_parts.append(d_df)
        pre_parts.append(p_df)
    dyn_df = pd.concat(dyn_parts, ignore_index=True)
    pre_df = pd.concat(pre_parts, ignore_index=True)
    dyn_df.to_csv(args.outdir / "event_study_aug18_daily.csv", index=False, lineterminator="\n")
    pre_df.to_csv(args.outdir / "event_study_aug18_pretrends.csv", index=False, lineterminator="\n")

    # 4. July 2025 multi-regime sequence
    july_parts = []
    for fe_c in ("topic_hybrid", "dtype_key", None):
        july_parts.append(run_july_regimes(df_disc, fe_c, STANCE_CODES + BIAS_CODES))
    july_df = pd.concat(july_parts, ignore_index=True)
    july_df.to_csv(args.outdir / "july2025_regimes.csv", index=False, lineterminator="\n")

    # 5. Figure
    make_figure(daily_df, dyn_df, args.outdir / "grokset_3a_event_study.png")

    # 6. Manifest and markdown report
    manifest = {
        "study": "Study 1c (GrokSet free-field event study)",
        "run_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "input_file": source_path.name,
        "input_kind": "dehydrated.json" if args.input is not None else "extract",
        "dataset": "bercev/GrokSet",
        "hf_commit_sha": dl_manifest.get("hf_commit_sha", "unknown"),
        "file_sha256": dl_manifest.get("sha256", "unknown"),
        "file_size_bytes": dl_manifest.get("size_bytes", 0),
        "api_spend_usd": 0.0,
        "corpus_summary": meta,
    }
    (args.outdir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    write_report(args.outdir / "GROKSET-3A-REPORT.md", manifest, meta, tests_df, pre_df, july_df, daily_df)
    print(f"Done. Outputs written to {args.outdir}")


if __name__ == "__main__":
    main()
