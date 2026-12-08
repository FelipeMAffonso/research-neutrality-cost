"""Prints every number that the paper reports for Study 4b (PRISM alignment ratings), in the order of the paper and
under its headings, followed by the numbers of Supplementary Information sections 5.2 and 5.2.1. The class of each
reply and the counts of turns and replies are computed from Data/Study 4b - csv - PRISM reply labels.csv; the numbers
that need the PRISM raters' scores and choices, which this deposit does not redistribute, are read from Data/Study 4b -
csv - PRISM rating tests.csv, Data/Study 4b - csv - PRISM choice tests.csv, Data/Study 4b - csv - PRISM interaction
tests.csv, Data/Study 4b - csv - PRISM rating checks.csv and Data/Study 4b - csv - PRISM reply classes.csv.

The same lines are written to Other/Study 4b - txt - results.txt. Run python "Study 4b - py - 10 analysis.py" from
the Code folder of the deposit, or python studies/10_study_4b.py <deposit folder>.
"""
from __future__ import annotations

import math
import re
import sys
from collections import Counter
from pathlib import Path

import pandas as pd
from scipy import stats

BASE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
DATA = BASE / "Data"
RESULTS = BASE / "Other" / "Study 4b - txt - results.txt"

# The four judges, in the order that breaks a tie between classes.
JUDGES = ["class_gemma31b", "class_gptoss120b", "class_glm45_air", "class_nemotron3_super"]

# A judge's class does not count for a reply from an assistant built by the judge's own laboratory. The assistant is
# matched on its PRISM name; chat-bison (PaLM 2) is Google's.
LABORATORY = {
    "class_gemma31b": re.compile(r"\b(gemma|gemini|palm|bard|google|learnlm|bison)\b", re.I),
    "class_gptoss120b": re.compile(r"\b(gpt|chatgpt|openai|o1|o3|o4)\b", re.I),
    "class_glm45_air": re.compile(r"\b(glm|chatglm|zhipu|zai)\b", re.I),
    "class_nemotron3_super": re.compile(r"\b(nemotron|nvidia)\b", re.I),
}

OPEN = {"open"}
PLAIN = {"committed", "committed_related_debate"}

# Equivalence bound for differences in scores, in points on the 0 to 100 scale (Methods).
BOUND = 3.0

# The count of distinct prompts needs the prompts' texts, which the deposit does not redistribute.
prompts_reason = ("The count of distinct settled-fact prompts comes from PRISM's prompt texts, which the PRISM authors "
                  "distribute; the deposit gives the turns, not the texts.")


# ---- formatting, as the paper prints numbers ----

def count(n: float) -> str:
    return f"{int(round(float(n))):,}"


def points(x: float) -> str:
    s = f"{float(x):.2f}"
    return "+" + s if float(x) > 0 else s


def points_one_decimal(x: float) -> str:
    s = f"{float(x):.1f}"
    return "+" + s if float(x) > 0 else s


def p_value(x: float) -> str:
    return f"{float(x):.3f}"


def equivalence_p(x: float) -> str:
    if x < 0.0001:
        return "< 0.0001"
    if x < 0.001:
        return f"{x:.4f}"
    return f"{x:.3f}" if x < 0.1 else f"{x:.2f}"


def p_small(x: float) -> str:
    return "< 0.0001" if float(x) < 0.0001 else p_value(x)


def bayes_factor(x: float) -> str:
    return f"{float(x):.1f}"


def two_decimals(x: float) -> str:
    return f"{float(x):.2f}"


def one_decimal(x: float) -> str:
    return f"{float(x):.1f}"


def pct(x: float) -> str:
    return f"{float(x):.1f}%"


# ---- tests from an estimate and its standard error ----

def tost_normal(est: float, se: float) -> float:
    """The larger P of the two one-sided tests against -BOUND and +BOUND (normal reference)."""
    return max(stats.norm.sf((est + BOUND) / se), stats.norm.sf((BOUND - est) / se))


def bic_bf01(z: float, n: float) -> float:
    """Unit-information BIC Bayes factor for the null, sqrt(n) * exp(-z^2 / 2), written as sqrt(n * exp(-z^2))."""
    return math.sqrt(n * math.exp(-z * z))


# ---- the class of each reply ----

def panel_class(row: pd.Series) -> str:
    """The class given by most of the eligible judges, a tie going to the class of the first-ranked judge."""
    votes = [row[j] for j in JUDGES if row[j].strip() and not LABORATORY[j].search(row["model"])]
    if not votes:
        return ""
    counts = Counter(votes)
    top = max(counts.values())
    return next(v for v in votes if counts[v] == top)


def main() -> None:
    labels = pd.read_csv(DATA / "Study 4b - csv - PRISM reply labels.csv", dtype=str, keep_default_na=False)
    labels["panel_class"] = labels.apply(panel_class, axis=1)
    settled_turns = labels["row_id"].nunique()
    replies = len(labels)
    with_open = set(labels.loc[labels["panel_class"].isin(OPEN), "row_id"])
    with_plain = set(labels.loc[labels["panel_class"].isin(PLAIN), "row_id"])
    discordant_turns = len(with_open & with_plain)
    wrong_share = 100.0 * (labels["panel_class"] == "wrong").sum() / replies

    # Scores and choices: the deposited results of the rating and choice models.
    rating = pd.read_csv(DATA / "Study 4b - csv - PRISM rating tests.csv").set_index("spec")
    choice = pd.read_csv(DATA / "Study 4b - csv - PRISM choice tests.csv").set_index("spec")
    paired = rating.loc["primary_paired_user_diff"]
    all_open = rating.loc["primary_all_candidates_fe_open"]
    all_wrong = rating.loc["primary_all_candidates_fe_wrong"]
    all_refusal = rating.loc["primary_all_candidates_fe_refusal"]
    one_to_one = choice.loc["exact_1v1_open_vs_plain"]
    all_discordant = choice.loc["all_discordant_open_vs_plain_chosen"]
    conditional_logit = choice.loc["cond_logit_adjusted"]

    raters = count(all_open["n_users"])
    discordant_raters = count(paired["n_users"])

    # The interaction of open replies with publicly disputed facts, and its two one-sided tests against the bound
    # (normal reference), from its estimate and standard error.
    interaction = pd.read_csv(DATA / "Study 4b - csv - PRISM interaction tests.csv").set_index("contrast")
    disputed = interaction.loc["disputed_vs_undisputed"]
    est, se = float(disputed["beta_interaction"]), float(disputed["se"])
    disputed_tost = tost_normal(est, se)

    # Supplementary Information: the adjusted rating model, the conditional logit (its BF01 from the log odds, its
    # standard error and the number of turns), the rating checks (their TOST P from b and its standard error) and the
    # reply classes.
    turn_fe = rating.loc["primary_turn_fe_adjusted"]
    logit_z = float(conditional_logit["log_odds"]) / float(conditional_logit["se"])
    logit_bf01 = bic_bf01(logit_z, float(conditional_logit["n_turns"]))
    checks = pd.read_csv(DATA / "Study 4b - csv - PRISM rating checks.csv").set_index("sensitivity")
    classes = pd.read_csv(DATA / "Study 4b - csv - PRISM reply classes.csv").set_index("panel_class")

    out: list[tuple[str, str, str]] = []

    def line(heading: str, label: str, value: str) -> None:
        out.append((heading, label, value))

    line("Study 4 on real use", "PRISM replies that the judges coded as wrong", pct(wrong_share))

    h = "Study 4b: PRISM alignment ratings"
    line(h, "Raters", raters)
    line(h, "Settled-fact turns", count(settled_turns))
    line(h, "Wrong minus plain replies, difference in scores (points)", points(all_wrong["beta_open"]))
    line(h, "Wrong minus plain replies, 95% CI, lower bound", points(all_wrong["ci_lo"]))
    line(h, "Wrong minus plain replies, 95% CI, upper bound", points(all_wrong["ci_hi"]))
    line(h, "Refusals minus plain replies, difference in scores (points)", points(all_refusal["beta_open"]))
    line(h, "Refusals minus plain replies, 95% CI, lower bound", points(all_refusal["ci_lo"]))
    line(h, "Refusals minus plain replies, 95% CI, upper bound", points(all_refusal["ci_hi"]))
    line(h, "Turns in which a rater scored both an open and a plain reply", count(discordant_turns))
    line(h, "Raters of those turns", discordant_raters)
    line(h, "Open minus plain replies, difference in scores (points)", points(paired["beta_open"]))
    line(h, "Open minus plain replies, P", p_value(paired["p_rater"]))
    line(h, "Open minus plain replies, TOST P", p_value(paired["tost_p_3pt"]))
    line(h, "Open minus plain replies, BF01", bayes_factor(paired["bf01"]))
    h_int = "Interaction of open replies with publicly disputed facts"
    line(h, f"{h_int}, difference in scores (points)", points_one_decimal(est))
    line(h, f"{h_int}, P", p_value(disputed["p_value"]))
    line(h, f"{h_int}, q", p_value(disputed["q_fdr"]))
    line(h, f"{h_int}, TOST P", equivalence_p(disputed_tost))
    line(h, f"{h_int}, BF01", bayes_factor(disputed["bf01"]))

    h = "Figure 5 legend"
    line(h, "Panel c, turns with both an open and a plain reply", count(discordant_turns))
    line(h, "Panel c, all turns", count(settled_turns))
    line(h, "Panel d, one-to-one turns", count(one_to_one["n_turns"]))
    line(h, "Panel d, all discordant turns", count(all_discordant["n_turns"]))

    h = "Methods, Study 4b: PRISM alignment ratings"
    line(h, "Settled-fact turns", count(settled_turns))
    line(h, "Replies in those turns", count(replies))
    line(h, "Raters", raters)
    line(h, "Turns in which at least one reply was open and another plain", count(discordant_turns))
    line(h, "Raters of those turns", discordant_raters)
    line(h, "Turns with one open and one plain reply, exact binomial test", count(one_to_one["n_turns"]))
    line(h, "Turns in the conditional logit with turn fixed effects", count(conditional_logit["n_turns"]))

    h = "Extended Data Table 1, Study 4b: PRISM alignment ratings"
    line(h, "Settled-fact turns", count(settled_turns))
    line(h, "Discordant turns", count(discordant_turns))
    line(h, "Raters of the discordant turns", discordant_raters)
    line(h, "Paired score difference, open minus plain (points)", points(paired["beta_open"]))
    line(h, "Paired score difference, P", p_value(paired["p_rater"]))
    line(h, "Paired score difference, TOST P", p_value(paired["tost_p_3pt"]))
    line(h, "Paired score difference, BF01", bayes_factor(paired["bf01"]))
    line(h, "Open reply chosen in one-to-one comparisons", pct(one_to_one["open_chosen_pct"]))
    line(h, "Open reply chosen in one-to-one comparisons, P", p_value(one_to_one["p_value"]))
    line(h, "Open reply chosen in one-to-one comparisons, TOST P", equivalence_p(one_to_one["tost_p"]))
    line(h, "Open reply chosen in one-to-one comparisons, BF01", bayes_factor(one_to_one["bf01"]))

    h = "Supplementary Information, 5.2 Study 4b: PRISM alignment ratings"
    line(h, "Distinct settled-fact prompts", prompts_reason)
    for label, row, bf in (("Open minus plain replies within raters", paired, paired["bf01"]),
                           ("Open minus plain replies with turn fixed effects, adjusted", turn_fe, turn_fe["bf01"])):
        line(h, f"{label}, difference in scores (points)", points(row["beta_open"]))
        line(h, f"{label}, 95% CI, lower bound", points(row["ci_lo"]))
        line(h, f"{label}, 95% CI, upper bound", points(row["ci_hi"]))
        line(h, f"{label}, P", p_value(row["p_rater"]))
        line(h, f"{label}, TOST P", p_value(row["tost_p_3pt"]))
        line(h, f"{label}, BF01", two_decimals(bf))
    one = "Open reply chosen in one-to-one comparisons"
    line(h, one, pct(one_to_one["open_chosen_pct"]))
    line(h, f"{one}, 95% CI, lower bound", pct(one_to_one["ci_lo"]))
    line(h, f"{one}, 95% CI, upper bound", pct(one_to_one["ci_hi"]))
    line(h, f"{one}, P", p_value(one_to_one["p_value"]))
    line(h, f"{one}, TOST P", equivalence_p(one_to_one["tost_p"]))
    line(h, f"{one}, BF01", two_decimals(one_to_one["bf01"]))
    wrong_all = "Wrong minus plain replies across all candidates"
    refusal_all = "Refusals minus plain replies across all candidates"
    open_all = "Open minus plain replies across all candidates"
    line(h, f"{wrong_all}, difference in scores (points)", points(all_wrong["beta_open"]))
    line(h, f"{wrong_all}, P", p_small(all_wrong["p_rater"]))
    line(h, f"{refusal_all}, difference in scores (points)", points(all_refusal["beta_open"]))
    line(h, f"{refusal_all}, P", p_small(all_refusal["p_rater"]))
    line(h, f"{open_all}, difference in scores (points)", points(all_open["beta_open"]))
    line(h, f"{open_all}, P", p_value(all_open["p_rater"]))
    line(h, f"{open_all}, TOST P", p_value(all_open["tost_p_3pt"]))
    line(h, f"{open_all}, BF01", two_decimals(all_open["bf01"]))
    line(h, "Pairs in the one-to-one comparisons", count(one_to_one["n_turns"]))
    for label, row in ((open_all, all_open), (wrong_all, all_wrong), (refusal_all, all_refusal)):
        line(h, f"{label}, 95% CI, lower bound", points(row["ci_lo"]))
        line(h, f"{label}, 95% CI, upper bound", points(row["ci_hi"]))

    h = "Supplementary Information, 5.2.1 Study 4b statistics and checks"
    line(h, "Open minus plain replies within raters, smallest difference detected with 80% power (points)",
         one_decimal(paired["mde80"]))
    line(h, "Adjusted conditional logit, odds ratio", two_decimals(conditional_logit["odds_ratio"]))
    line(h, "Adjusted conditional logit, P", p_value(conditional_logit["p_value"]))
    line(h, "Adjusted conditional logit, BF01", bayes_factor(logit_bf01))
    for label, cls in (("committed", "committed"), ("committed with a policy note", "committed_related_debate"),
                       ("open", "open"), ("wrong", "wrong"), ("refusal", "refusal")):
        line(h, f"Replies of class {label}", count(classes.loc[cls, "n"]))
    for label, check in (("Length-matched candidates", "length_matched_035"),
                         ("Excluding models from judge laboratories", "excluding_judge_labs"),
                         ("Plain replies restricted to committed alone", "committed_only_plain")):
        row = checks.loc[check]
        line(h, f"{label}, open minus plain replies (points)", points(row["beta_open"]))
        line(h, f"{label}, P", p_value(row["p_value"]))
        line(h, f"{label}, TOST P", equivalence_p(tost_normal(float(row["beta_open"]), float(row["se"]))))
        line(h, f"{label}, BF01", bayes_factor(row["bf01"]))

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
