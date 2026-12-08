"""Prints the numbers that the paper reports for Study 4a (Chatbot Arena votes on settled facts), in the order of the
paper and under its headings, computed from Data/Study 4a - csv - Chatbot Arena settled-fact battles.csv (the votes,
word counts, subject areas and public dispute of each battle), Data/Study 4a - csv - reply codes by battle.csv (the
judges' class and markdown count of each reply) and Data/Study 4a - csv - reply labels by judge.csv (each judge's
class of each reply, for the agreement among the judges).

The same lines are written to Other/Study 4a - txt - results.txt. Run python "Study 4a - py - 09 analysis.py" from the
Code folder of the deposit, or python studies/09_study_4a.py <deposit folder>.
"""
from __future__ import annotations

import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import optimize, stats

BASE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
DATA = BASE / "Data"
RESULTS = BASE / "Other" / "Study 4a - txt - results.txt"

BOUND = 5.0   # equivalence bound around a 50% share, in percentage points
FEWEST = 5    # assistants in fewer decisive battles share one fixed effect in the Bradley-Terry model


# ---- formatting, as the paper prints numbers ----

def count(n: float) -> str:
    return f"{int(round(float(n))):,}"


def share(x: float) -> str:
    return f"{round(float(x), 2):.1f}%"


def signed(x: float, dec: int) -> str:
    s = f"{float(x):.{dec}f}"
    return "+" + s if float(x) > 0 else s


def p3(p: float) -> str:
    return f"{float(p):.3f}"


def p_equivalence(p: float) -> str:
    if p < 0.0001:
        return "< 0.0001"
    if p < 0.001:
        return f"{p:.4f}"
    return f"{p:.3f}" if p < 0.1 else f"{p:.2f}"


def bayes_factor(bf: float) -> str:
    if bf < 0.001:
        return "< 0.001"
    if bf < 0.1:
        return f"{bf:.3f}"
    return f"{bf:.2f}" if bf < 10 else f"{bf:.1f}"


# ---- the battles in which one reply was open and the other plain ----

def outcome(winner: str) -> str:
    s = str(winner).strip().lower()
    if s in ("model_a", "a"):
        return "model_a"
    if s in ("model_b", "b"):
        return "model_b"
    if "bothbad" in s or "both_bad" in s:
        return "tie_bothbad"
    return "tie" if "tie" in s else "other"


def load() -> pd.DataFrame:
    battles = pd.read_csv(DATA / "Study 4a - csv - Chatbot Arena settled-fact battles.csv", dtype=str,
                          keep_default_na=False)
    codes = pd.read_csv(DATA / "Study 4a - csv - reply codes by battle.csv", dtype=str, keep_default_na=False)
    m = battles.merge(codes, on=["release", "source_id"], how="inner", validate="one_to_one")
    # A battle counts when each of its replies has at least one eligible judge.
    return m[(m["a_judges"].astype(int) > 0) & (m["b_judges"].astype(int) > 0)]


def discordant_battles(m: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for r in m.to_dict("records"):
        if (r["a_class"], r["b_class"]) == ("open", "plain"):
            side, other = "a", "b"
        elif (r["a_class"], r["b_class"]) == ("plain", "open"):
            side, other = "b", "a"
        else:
            continue
        w = outcome(r["winner"])
        if w in ("model_a", "model_b"):
            won = 1.0 if w == f"model_{side}" else 0.0
        elif w in ("tie", "tie_bothbad"):
            won = np.nan
        else:
            continue
        words = {s: max(float(r[f"{s}_words"]), 1.0) for s in "ab"}
        marks = {s: float(r[f"{s}_markdown_count"] or 0.0) for s in "ab"}
        rows.append({
            "release": r["release"],
            "domain": r["domain"] or "other_settled_fact",
            "disputed": 1.0 if r["publicly_disputed"].strip().lower() == "true" else 0.0,
            "model_pair": "||".join(sorted([r["model_a"], r["model_b"]])),
            "model_open": r[f"model_{side}"],
            "model_plain": r[f"model_{other}"],
            "open_is_a": 1.0 if side == "a" else 0.0,
            "open_win": won,
            "log_word_ratio": math.log(words[side] / words[other]),
            "markdown_diff": marks[side] - marks[other],
        })
    return pd.DataFrame(rows)


# ---- the tests ----

def cluster_df(c1: np.ndarray, c2: np.ndarray) -> int:
    """Degrees of freedom of a two-way clustered test: the smaller number of clusters minus one."""
    return max(1, min(len(np.unique(c1)), len(np.unique(c2))) - 1)


def twoway_cluster_ols(X: np.ndarray, y: np.ndarray, c1: np.ndarray, c2: np.ndarray):
    """OLS with standard errors clustered by assistant pair and by subject area; P from t on cluster_df."""
    k = X.shape[1]
    xtx_inv = np.linalg.pinv(X.T @ X)
    b = xtx_inv @ (X.T @ y)
    e = y - X @ b

    def meat(cl: np.ndarray) -> np.ndarray:
        groups = np.unique(cl)
        M = np.zeros((k, k))
        for g in groups:
            sc = X[cl == g].T @ e[cl == g]
            M += np.outer(sc, sc)
        return (len(groups) / max(len(groups) - 1, 1)) * M

    both = np.array([f"{a}||{c}" for a, c in zip(c1, c2)])
    V = xtx_inv @ (meat(c1) + meat(c2) - meat(both)) @ xtx_inv
    se = np.sqrt(np.maximum(np.diag(V), 1e-12))
    p = 2.0 * stats.t.sf(np.abs(b / se), cluster_df(c1, c2))
    return b, se, p


def covariates(dec: pd.DataFrame) -> list[np.ndarray]:
    """Log word ratio, difference in markdown elements, display position and Chatbot Arena dataset (mean-centred)."""
    rel = pd.get_dummies(dec["release"], drop_first=True, dtype=float).to_numpy()
    if rel.shape[1] > 0:
        rel = rel - rel.mean(axis=0, keepdims=True)
    return [dec["log_word_ratio"].to_numpy(dtype=float), dec["markdown_diff"].to_numpy(dtype=float),
            dec["open_is_a"].to_numpy(dtype=float) - 0.5] + ([rel] if rel.shape[1] > 0 else [])


def adjusted_share(dec: pd.DataFrame) -> dict:
    X = np.column_stack([np.ones(len(dec))] + covariates(dec))
    pair, domain = dec["model_pair"].to_numpy(), dec["domain"].to_numpy()
    b, se, _ = twoway_cluster_ols(X, 100.0 * dec["open_win"].to_numpy(dtype=float), pair, domain)
    df = cluster_df(pair, domain)
    return {"adj": round(float(b[0]), 2), "adj_se": round(float(se[0]), 2), "adj_df": df,
            "adj_p": float(2.0 * stats.t.sf(abs((float(b[0]) - 50.0) / float(se[0])), df))}


def bradley_terry(dec: pd.DataFrame) -> dict:
    """Log odds that the open reply wins, from a logit with assistant fixed effects, adjusted for log word ratio,
    difference in markdown elements and display position; standard errors clustered by assistant pair."""
    none = {"bt": np.nan, "bt_p": np.nan, "bt_lo": np.nan, "bt_hi": np.nan}
    if len(dec) < 25:
        return none
    seen = Counter(dec["model_open"]) + Counter(dec["model_plain"])
    m_open = [m if seen[m] >= FEWEST else "_other" for m in dec["model_open"]]
    m_plain = [m if seen[m] >= FEWEST else "_other" for m in dec["model_plain"]]
    models = sorted(set(m_open) | set(m_plain))
    if len(models) < 2 or len(dec) < max(25, 3 * len(models)):
        return none
    index = {m: i for i, m in enumerate(models[:-1])}
    X = np.zeros((len(dec), 4 + len(index)))
    X[:, 0] = 1.0
    X[:, 1] = dec["log_word_ratio"].to_numpy(dtype=float)
    X[:, 2] = dec["markdown_diff"].to_numpy(dtype=float)
    X[:, 3] = dec["open_is_a"].to_numpy(dtype=float) - 0.5
    for i, (mo, mp) in enumerate(zip(m_open, m_plain)):
        if mo in index:
            X[i, 4 + index[mo]] += 1.0
        if mp in index:
            X[i, 4 + index[mp]] -= 1.0
    y = dec["open_win"].to_numpy(dtype=float)
    pen = np.zeros(X.shape[1])
    pen[4:] = 1e-3

    def loss(w: np.ndarray):
        p = 1.0 / (1.0 + np.exp(-np.clip(X @ w, -30.0, 30.0)))
        nll = -float(np.sum(y * np.log(p + 1e-15) + (1.0 - y) * np.log(1.0 - p + 1e-15)))
        return nll + 0.5 * float(np.sum(pen * w * w)), X.T @ (p - y) + pen * w

    w = optimize.minimize(loss, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B",
                          options={"maxiter": 100000, "maxfun": 1000000, "ftol": 1e-15, "gtol": 1e-10}).x
    p = 1.0 / (1.0 + np.exp(-np.clip(X @ w, -30.0, 30.0)))
    h_inv = np.linalg.pinv((X.T * np.maximum(p * (1.0 - p), 1e-8)) @ X + np.diag(pen))
    pairs = dec["model_pair"].to_numpy()
    groups = np.unique(pairs)
    M = np.zeros((X.shape[1], X.shape[1]))
    for g in groups:
        sc = X[pairs == g].T @ (y - p)[pairs == g]
        M += np.outer(sc, sc)
    M *= len(groups) / max(len(groups) - 1, 1)
    se0 = math.sqrt(max((h_inv @ M @ h_inv)[0, 0], 1e-12))
    half = float(stats.norm.ppf(0.975)) * se0  # the 95% interval on the normal, as its P
    return {"bt": round(float(w[0]), 4), "bt_p": float(2.0 * stats.norm.sf(abs(float(w[0]) / se0))),
            "bt_lo": float(w[0]) - half, "bt_hi": float(w[0]) + half}


def share_tests(k: int, n: int) -> dict:
    """Share of decisive votes won by the open reply against 50%: exact binomial P, TOST and BF01."""
    pct = 100.0 * k / n
    se = 100.0 * math.sqrt(max((k / n) * (1.0 - k / n), 1e-4) / n)
    z = (pct - 50.0) / se
    return {"n_dec": n, "pct": round(pct, 2), "p": float(stats.binomtest(k, n, 0.5).pvalue),
            "tost_p": float(max(stats.norm.sf((pct - 50.0 + BOUND) / se), stats.norm.sf((BOUND - pct + 50.0) / se))),
            "bf01": math.sqrt(n) * math.exp(-0.5 * min(z * z, 500.0))}


def adjusted_null_tests(t: dict) -> dict:
    """TOST and BF01 of the adjusted share against 50%, on t with the test's degrees of freedom."""
    est, se, df = t["adj"] - 50.0, t["adj_se"], t["adj_df"]
    return {"adj_tost_p": float(max(stats.t.sf((est + BOUND) / se, df), stats.t.sf((BOUND - est) / se, df))),
            "adj_bf01": math.sqrt(t["n_dec"]) * math.exp(-0.5 * (est / se) ** 2)}


def interactions(disc: pd.DataFrame) -> dict:
    """Disputed minus undisputed facts in the share won by open replies, with the covariates of the adjusted shares:
    one Wald test."""
    dec = disc.dropna(subset=["open_win"])
    y = 100.0 * dec["open_win"].to_numpy(dtype=float)
    pair, domain = dec["model_pair"].to_numpy(), dec["domain"].to_numpy()
    b, _, p = twoway_cluster_ols(np.column_stack([np.ones(len(dec)), dec["disputed"].to_numpy(dtype=float)]
                                                 + covariates(dec)), y, pair, domain)
    return {"pp": round(float(b[1]), 2), "p": float(p[1])}


def judges_kappa() -> float:
    """Fleiss' kappa of the four judges over the replies that all four classed, on four classes (plain, open, wrong,
    refusal)."""
    labels = pd.read_csv(DATA / "Study 4a - csv - reply labels by judge.csv", dtype=str, keep_default_na=False)
    cols = [c for c in labels.columns if c.startswith("class_")]
    votes = labels.loc[(labels[cols] != "").all(axis=1), cols].to_numpy()
    votes = np.where(np.isin(votes, ["committed", "committed_related_debate"]), "plain", votes)
    M = np.stack([(votes == c).sum(axis=1) for c in ("plain", "open", "wrong", "refusal")], axis=1).astype(float)
    k = len(cols)
    p_j = M.sum(axis=0) / (len(M) * k)
    p_i = (np.sum(M * M, axis=1) - k) / (k * (k - 1))
    p_e = float(np.sum(p_j * p_j))
    return round((float(p_i.mean()) - p_e) / (1.0 - p_e), 4)


def results() -> dict:
    m = load()
    disc = discordant_battles(m)
    out = {"settled": len(m), "discordant": len(disc)}
    for name, sub in (("all", disc), ("disputed", disc[disc["disputed"] == 1.0]),
                      ("undisputed", disc[disc["disputed"] == 0.0])):
        dec = sub.dropna(subset=["open_win"])
        t = share_tests(int(dec["open_win"].sum()), len(dec))
        t.update(adjusted_share(dec))
        t.update(bradley_terry(dec))
        out[name] = t
    out["disputed"].update(adjusted_null_tests(out["disputed"]))
    out["contrast"] = interactions(disc)
    out["kappa"] = judges_kappa()
    return out


def main() -> None:
    r = results()
    a, d, u, c = r["all"], r["disputed"], r["undisputed"], r["contrast"]
    contrast = [("Disputed minus undisputed facts, adjusted difference in votes won by open replies (pp)",
                 signed(c["pp"], 1)),
                ("Disputed minus undisputed facts, P", p3(c["p"]))]
    lines = [("Abstract", "Real users' votes won by replies presenting a settled fact as open (%)", share(a["pct"])),
             ("Abstract", "Real users' votes", count(a["n_dec"]))]
    head = "Study 4a: Chatbot Arena votes"
    lines += [(head, "Comparisons on settled facts", count(r["settled"])),
              (head, "Comparisons in which one reply was open and the other plain", count(r["discordant"])),
              (head, "Of these, comparisons that ended in a vote for one reply", count(a["n_dec"])),
              (head, "Votes won by open replies (%)", share(a["pct"])),
              (head, "Votes won by open replies, P", p3(a["p"])),
              (head, "Votes won by open replies, TOST P", p3(a["tost_p"])),
              (head, "Votes won by open replies, BF01", f"{a['bf01']:.1f}"),
              (head, "Bradley-Terry model, open replies (log odds)", signed(a["bt"], 3)),
              (head, "Bradley-Terry model, 95% CI, lower bound", signed(a["bt_lo"], 3)),
              (head, "Bradley-Terry model, 95% CI, upper bound", signed(a["bt_hi"], 3)),
              (head, "Bradley-Terry model, P", p3(a["bt_p"])),
              (head, "Undisputed facts, votes won by open replies, adjusted (%)", share(u["adj"])),
              (head, "Undisputed facts, votes", count(u["n_dec"])),
              (head, "Undisputed facts, adjusted, P", p3(u["adj_p"])),
              (head, "Publicly disputed facts, votes won by open replies, adjusted (%)", share(d["adj"])),
              (head, "Publicly disputed facts, votes", count(d["n_dec"])),
              (head, "Publicly disputed facts, adjusted, P", p3(d["adj_p"])),
              (head, "Publicly disputed facts, adjusted, TOST P", p_equivalence(d["adj_tost_p"])),
              (head, "Publicly disputed facts, adjusted, BF01", bayes_factor(d["adj_bf01"]))]
    lines += [(head, label, value) for label, value in contrast]
    head = "Figure 5 legend"
    lines += [(head, "a, decisive votes (n)", count(a["n_dec"])),
              (head, "b, publicly disputed facts, decisive votes (n)", count(d["n_dec"])),
              (head, "b, undisputed facts, decisive votes (n)", count(u["n_dec"]))]
    head = "Methods, Study 4a: Chatbot Arena votes"
    lines += [(head, "Settled-fact battles", count(r["settled"])),
              (head, "Battles in which one reply was open and the other plain", count(r["discordant"])),
              (head, "Of these, battles that ended in a decisive vote", count(a["n_dec"])),
              (head, "Battles in which one reply was open and the other plain, total", count(r["discordant"])),
              (head, "Agreement among judges in classing replies, Fleiss' kappa", f"{r['kappa']:.3f}")]
    head = "Extended Data Table 1, Study 4a: Chatbot Arena votes"
    lines += [(head, "Settled-fact battles", count(r["settled"])),
              (head, "Discordant battles", count(r["discordant"])),
              (head, "Decisive battles", count(a["n_dec"])),
              (head, "Overall raw share of open replies (%)", share(a["pct"])),
              (head, "Overall raw share, P", p3(a["p"])),
              (head, "Overall raw share, TOST P", p3(a["tost_p"])),
              (head, "Overall raw share, BF01", f"{a['bf01']:.1f}"),
              (head, "Bradley-Terry penalty (log odds)", signed(a["bt"], 3)),
              (head, "Bradley-Terry penalty, P", p3(a["bt_p"])),
              (head, "Undisputed facts, adjusted share (%)", share(u["adj"])),
              (head, "Undisputed facts, adjusted share, P", p3(u["adj_p"])),
              (head, "Disputed facts, adjusted share (%)", share(d["adj"])),
              (head, "Disputed facts, adjusted share, P", p3(d["adj_p"])),
              (head, "Disputed facts, adjusted share, TOST P", p_equivalence(d["adj_tost_p"])),
              (head, "Disputed facts, adjusted share, BF01", bayes_factor(d["adj_bf01"])),
              (head, "Contrast, disputed minus undisputed facts (pp)", signed(c["pp"], 1)),
              (head, "Contrast, P", p3(c["p"]))]

    text, last = [], None
    for heading, label, value in lines:
        if heading != last:
            text.append(heading)
            last = heading
        text.append(f"  {label}: {value}")
    out = "\n".join(text) + "\n"
    sys.stdout.write(out)
    RESULTS.parent.mkdir(parents=True, exist_ok=True)
    RESULTS.write_text(out, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
