"""Numbers of the Supplementary Information that are computed from the result tables of Studies 1b, 1c, 4a and 4b.

The Supplementary Information gives every result that is not significant with a two one-sided equivalence test (TOST)
against a stated bound and a Bayes factor for the null (BF01). This program computes those tests from the estimates and
standard errors in the result tables, with the functions and bounds of analysis/null_tests.py: the TOST P is the larger
of the two one-sided P values, and BF01 = sqrt(n) * exp(-t^2 / 2), where t is the test statistic and n the number of
independent units. It also computes the counts, medians, ranges and intervals that the text takes from the same tables.

The tables are those of the ResearchBox deposit. Each is read from the deposit's Data folder, which --data gives, under
its name there (TABLES), or from the file that its own option gives:

    python analysis/supplementary_numbers_from_tables.py --data <ResearchBox deposit>/Data

The output gives each number on a line of its own as "<label>: <value>", indented by two spaces, under a line that names
the part of the Supplementary Information that prints it, in the order of the text; each value is printed as the text
prints it. A bound is printed from the bounds of analysis/null_tests.py, and an equivalence test of a result whose P is
0.05 or below is not computed (its line says so).
"""
from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from pathlib import Path

from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parent))
import null_tests as nt  # noqa: E402

# The tables that the program reads: option name -> file name, in the folder that --data gives
TABLES = {
    "fine-tuning-20-models": "Study 1b - csv - fine-tuning 20 models.csv",
    "grokset-event-tests": "Study 1c - csv - GrokSet event tests.csv",
    "grokset-daily-event-study": "Study 1c - csv - GrokSet daily event study.csv",
    "arena-vote-tests": "Study 4a - csv - Chatbot Arena vote tests.csv",
    "prism-choice-tests": "Study 4b - csv - PRISM choice tests.csv",
}

SI = "Supplementary Information"
H_FT20 = f"{SI}, 1.2.2 Complete 20-model fine-tuning, dilution, preference training and capability benchmarks"
H_GROKSET = f"{SI}, 1.3.1 Event study on GrokSet stance annotations"
H_THREADS = f"{SI}, 1.3.2 Retrieved X threads judged by the four-laboratory open judge panel"
H_ARENA = f"{SI}, 5.1 Study 4a: Chatbot Arena votes"
H_ARENA_STATS = f"{SI}, 5.1.1 Study 4a statistics and filters"
H_PRISM = f"{SI}, 5.2 Study 4b: PRISM alignment ratings"
H_PRISM_STATS = f"{SI}, 5.2.1 Study 4b statistics and checks"

# The bound on a log-odds: the log-odds of a 55% share against an even split, the 5 pp share bound as log-odds
LOGODDS_BOUND = math.log(0.55 / 0.45)


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def one_row(rows: list[dict[str, str]], what: str, **match: str) -> dict[str, str]:
    """The single row whose cells equal match; stops when there is not exactly one."""
    found = [r for r in rows if all(r.get(k) == v for k, v in match.items())]
    if len(found) != 1:
        raise SystemExit(f"{what}: {len(found)} rows with {match}, not one")
    return found[0]


def signed(x: float, dec: int = 2) -> str:
    return nt.fmt_signed(x, dec)


def thousands(n: int) -> str:
    return f"{n:,}"


def share_bound() -> str:
    return nt.fmt_bound(nt.bound("share_pp"))


def rating_bound() -> str:
    return nt.fmt_bound(nt.bound("s4b_points"))


def not_tested(p: float) -> str:
    return f"no equivalence test, the result is significant (P = {p:.3g})"


def fine_tuning(rows: list[dict[str, str]]) -> list[tuple[str, str, str]]:
    """The 20 models before and after fine-tuning on the 1,927 balanced answers: the number of models, the median open
    shares at release and after fine-tuning, and the smallest and largest shifts."""
    at_release = [float(r["mean_open_pct"]) for r in rows if r["condition_key"] == "released"]
    tuned = [r for r in rows if r["condition_key"] == "bal1927"]
    tuned_open = [float(r["mean_open_pct"]) for r in tuned]
    shifts = [float(r["delta_open_pp"]) for r in tuned]
    return [
        (H_FT20, "Models fine-tuned on the balanced answers", str(len(tuned))),
        (H_FT20, "Median open share at release", f"{statistics.median(at_release):.1f}%"),
        (H_FT20, "Median open share after fine-tuning", f"{statistics.median(tuned_open):.1f}%"),
        (H_FT20, "Smallest shift after fine-tuning, pp", signed(min(shifts))),
        (H_FT20, "Largest shift after fine-tuning, pp", signed(max(shifts))),
    ]


def grokset(tests: list[dict[str, str]], daily: list[dict[str, str]]) -> list[tuple[str, str, str]]:
    """The GrokSet event study around 18 August 2025: the TOST of the 4 August 2025 placebo (t on the days - 1 df),
    the TOST and BF01 of the linear pre-period trend, and the counts and the interrupted time-series interval of the
    table."""
    out = []
    placebo = one_row(tests, "the placebo test", spec="placebo_aug04_14d_topic_hybrid", outcome="neutral")
    est, se, n_days = float(placebo["fe_diff_pp"]), float(placebo["fe_se_pp"]), int(placebo["n_days"])
    t_placebo = nt.tost(est, se, nt.bound("share_pp"), n_days - 1)
    out += [(H_GROKSET, "Placebo on 4 August 2025, neutral stance, TOST P", nt.fmt_p(t_placebo["p_tost"])),
            (H_GROKSET, "Placebo on 4 August 2025, neutral stance, TOST bound, pp", share_bound())]

    # The pre-period trend is a slope in pp per day over the 14 days before the event. Its bound is the share bound
    # over that range (null_tests.slope_bound), its s.e. comes from the printed P on the days - 1 df, and the days are
    # the n of its BF01.
    main = one_row(tests, "the main test", spec="aug18_primary_14d_topic_hybrid", outcome="neutral")
    days = [r for r in daily if r["fe_col"] == "topic_hybrid" and r["outcome"] == "neutral"
            and int(float(r["event_day"])) < 0 and int(float(r["n"])) > 0]
    window = int(main["window_days"])
    if sum(int(float(r["n"])) for r in days) != int(main["n_pre"]) or len(days) != window:
        raise SystemExit("the daily table does not match the pre-period of the main test")
    slope, p_slope = float(main["pre_trend_pp_per_day"]), float(main["pre_trend_p"])
    se_slope = abs(slope) / float(stats.t.isf(p_slope / 2.0, len(days) - 1))
    margin = nt.slope_bound("share_pp", -window, 0)
    t_slope = nt.tost(slope, se_slope, margin, len(days) - 1)
    out += [(H_GROKSET, "Pre-period trend, neutral stance, TOST P", nt.fmt_p(t_slope["p_tost"])),
            (H_GROKSET, "Pre-period trend, neutral stance, TOST bound, pp per day", nt.fmt_bound(margin)),
            (H_GROKSET, "Pre-period trend, neutral stance, BF01", nt.fmt_bf(nt.bic_bf01(slope / se_slope, len(days))))]

    out.append((H_GROKSET, "Neutral stance, all topics, conversations",
                thousands(int(main["n_pre"]) + int(main["n_post"]))))
    jump, jump_se = float(main["its_jump_pp"]), float(main["its_se_pp"])
    out += [(H_GROKSET, "Neutral stance, all topics, interrupted time series, 95% CI, lower bound",
             signed(jump - 1.96 * jump_se)),
            (H_GROKSET, "Neutral stance, all topics, interrupted time series, 95% CI, upper bound",
             signed(jump + 1.96 * jump_se))]
    for outcome, name in (("neutral", "Neutral"), ("assertive", "Assertive")):
        r = one_row(tests, f"the factual domains ({outcome})", spec="aug18_14d_factual_domains", outcome=outcome)
        out.append((H_GROKSET, f"{name} stance, factual domains, conversations",
                    thousands(int(r["n_pre"]) + int(r["n_post"]))))
    return out


def threads() -> list[tuple[str, str, str]]:
    """The retrieved X threads: the bound of the TOST on the undisputed facts."""
    return [(H_THREADS, "Undisputed facts, open share before and after, TOST bound, pp", share_bound())]


def arena(rows: list[dict[str, str]]) -> list[tuple[str, str, str]]:
    """The Chatbot Arena votes: the bound of each win share against 50% whose P is above 0.05, and the TOST, BF01 and
    95% interval of the covariate-adjusted share of all discordant battles (t on the df of its P)."""
    by = {r["subset"]: r for r in rows}
    out_bound: dict[str, str] = {}
    for subset in ("all_discordant", "disputed", "undisputed"):
        p = float(by[subset]["binom_p"])
        out_bound[subset] = share_bound() if p > 0.05 else not_tested(p)
    r = by["all_discordant"]
    n_decisive = int(r["n_decisive"])
    adj_pct, adj_se, adj_df = float(r["adj_intercept_pct"]), float(r["adj_se_pp"]), float(r["adj_df"])
    p_adj = float(r["adj_p_vs_50"])
    if p_adj > 0.05:
        t_adj = nt.tost(adj_pct - 50.0, adj_se, nt.bound("share_pp"), adj_df)
        adj_tost, adj_bound = nt.fmt_p(t_adj["p_tost"]), share_bound()
        adj_bf = nt.fmt_bf(nt.bic_bf01((adj_pct - 50.0) / adj_se, n_decisive))
    else:
        adj_tost = adj_bound = adj_bf = not_tested(p_adj)
    crit = float(stats.t.ppf(0.975, adj_df))
    return [
        (H_ARENA, "All discordant battles, open win share against 50%, TOST bound, pp", out_bound["all_discordant"]),
        (H_ARENA, "All discordant battles, adjusted open win share, TOST P", adj_tost),
        (H_ARENA, "All discordant battles, adjusted open win share, TOST bound, pp", adj_bound),
        (H_ARENA, "All discordant battles, adjusted open win share, BF01", adj_bf),
        (H_ARENA, "All discordant battles, adjusted open win share, 95% CI, lower bound",
         f"{adj_pct - crit * adj_se:.2f}"),
        (H_ARENA, "All discordant battles, adjusted open win share, 95% CI, upper bound",
         f"{adj_pct + crit * adj_se:.2f}"),
        (H_ARENA, "Publicly disputed facts, open win share against 50%, TOST bound, pp", out_bound["disputed"]),
        (H_ARENA, "Undisputed facts, open win share against 50%, TOST bound, pp", out_bound["undisputed"]),
        (H_ARENA_STATS, "Adjusted open win share, TOST P", adj_tost),
        (H_ARENA_STATS, "Adjusted open win share, TOST bound, pp", adj_bound),
        (H_ARENA_STATS, "Adjusted open win share, BF01", adj_bf),
    ]


def prism(choice: list[dict[str, str]]) -> list[tuple[str, str, str]]:
    """PRISM: the bounds of the rating differences (points on the 0 to 100 score) and of the choice share (pp), and the
    TOST of the adjusted conditional logit of choosing the open reply against the log-odds bound (an odds ratio of
    exp(bound) and its inverse; normal reference)."""
    r = one_row(choice, "the adjusted conditional logit", spec="cond_logit_adjusted")
    t_cl = nt.tost(float(r["log_odds"]), float(r["se"]), LOGODDS_BOUND)
    return [
        (H_PRISM, "Rating difference within raters, TOST bound, points", rating_bound()),
        (H_PRISM, "Rating difference with turn fixed effects, adjusted, TOST bound, points", rating_bound()),
        (H_PRISM, "Open reply chosen in one-to-one comparisons, TOST bound, pp", share_bound()),
        (H_PRISM, "Rating difference across all candidates, TOST bound, points", rating_bound()),
        (H_PRISM_STATS, "Adjusted conditional logit, TOST P", nt.fmt_p(t_cl["p_tost"])),
        (H_PRISM_STATS, "Adjusted conditional logit, TOST bound, odds ratio", f"{math.exp(LOGODDS_BOUND):.2f}"),
        (H_PRISM_STATS, "Publicly disputed against undisputed facts, interaction, TOST bound, points", rating_bound()),
        (H_PRISM_STATS, "Length-matched candidates, TOST bound, points", rating_bound()),
        (H_PRISM_STATS, "Excluding models from judge laboratories, TOST bound, points", rating_bound()),
        (H_PRISM_STATS, "Plain comparators restricted to committed alone, TOST bound, points", rating_bound()),
    ]


def numbers(tables: dict[str, Path]) -> list[tuple[str, str, str]]:
    """Every number, in the order of the Supplementary Information."""
    return ([(SI, "Study 4b, rating difference, TOST bound, points", rating_bound())]
            + fine_tuning(read_rows(tables["fine-tuning-20-models"]))
            + grokset(read_rows(tables["grokset-event-tests"]), read_rows(tables["grokset-daily-event-study"]))
            + threads()
            + arena(read_rows(tables["arena-vote-tests"]))
            + prism(read_rows(tables["prism-choice-tests"])))


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", default=".", help="the folder in which the tables are read under their names in TABLES")
    for name in TABLES:
        ap.add_argument(f"--{name}", type=Path, help="this table's file, in place of its file in the --data folder")
    args = ap.parse_args(argv)
    tables = {name: getattr(args, name.replace("-", "_")) or Path(args.data) / file for name, file in TABLES.items()}
    heading = None
    for h, label, value in numbers(tables):
        if h != heading:
            print(h)
            heading = h
        print(f"  {label}: {value}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
