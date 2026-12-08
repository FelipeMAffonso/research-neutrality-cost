"""Equivalence tests and Bayes factors for results that are not significant.

Every result that is not significant is given with a two one-sided equivalence test (TOST) against a stated bound and a
Bayes factor BF01. The method is the one the paper uses: TOST on the estimate and its standard error, and the
unit-information BIC Bayes factor BF01 = sqrt(n) * exp(-t^2 / 2), where t is the test statistic and n the number of
independent units (participants, models, threads or votes; never repeated ratings of the same unit). The scripts that
print these tests import this module, so that every test is computed in one place.

The bounds are in BOUNDS, one row per scale, each with its source. The rule for choosing a row: the smallest effect
named in that study's preregistration (its equivalence bounds or its power analysis) belongs to the outcome that the
study was powered for; any other outcome takes the bound that the paper uses on the same scale (5 points on a 0 to 100
scale, 5 percentage points on a share). A rating scale with no bound anywhere takes 5 per 100 of its range. A slope
takes the bound of its outcome divided by the observed range of its predictor (slope_bound), and the text gives that
range beside it. Correlations, log-odds, odds ratios and omnibus tests have no row here; a script that tests one of them
against a bound states that bound itself.

    python -X utf8 analysis/null_tests.py --selftest
"""
from __future__ import annotations

import math
import sys

try:
    from scipy import stats as _stats
except Exception:  # pragma: no cover - scipy is in requirements.txt
    _stats = None

Z90 = 1.6448536269514722  # two-sided 90% interval, the interval that matches a TOST at alpha = 0.05
Z95 = 1.959963984540054  # two-sided 95% interval, for the intervals given beside the estimates

# name: (bound, unit, source). Every script that tests a result that is not significant reads its bound here.
BOUNDS: dict[str, tuple[float, str, str]] = {
    "s2a_consensus": (6.0, "points", "Study 2a power target for perceived consensus, the low end of the 6-to-8 point "
                      "target in the Methods and Reporting Summary (the long preregistration document's power "
                      "statement gives 6.5 to 6.7 points; the filed entry #327400 names no effect size)"),
    "s2b_confidence": (5.0, "points", "Study 2b power target for conspiracy confidence, the 5-point target in the "
                       "Reporting Summary (the long preregistration document's power statement gives 6.2 to 6.5 "
                       "points; the filed entry #327427 names no effect size)"),
    "s3a_share": (5.0, "pp", "Study 3a filed equivalence bounds of 45 and 55 percent (#329021, answer 5); its power "
                  "target is 7.4 pp"),
    "s3b_points": (2.0, "points", "Study 3b filed equivalence bounds of plus or minus 2 and 5 points (#329023, answer "
                   "5); the smaller is used; its power target is 2.9 points"),
    "s3b_points_wide": (5.0, "points", "Study 3b filed equivalence bound of plus or minus 5 points (#329023, answer 5)"),
    "s3c_points": (5.0, "points", "Study 3c filed equivalence bound of plus or minus 5 points (#329025, answer 5); "
                   "its power target is 6.6 points"),
    "s4b_points": (3.0, "points", "Study 4b bound printed in the paper (plus or minus 3 points on the 0 to 100 "
                   "PRISM score)"),
    "scale_0_100": (5.0, "points", "the paper's bound on a 0 to 100 scale"),
    "scale_m50_p50": (5.0, "points", "the paper's 5-point bound on a 100-point range; the weighted stance of the "
                      "social-media post runs from -50 to +50"),
    "share_pp": (5.0, "pp", "the paper's bound on a share"),
    "likert_1_7": (0.3, "scale points", "no bound named; 5 per 100 of the 6-point range of a 1 to 7 scale"),
    "likert_1_5": (0.2, "scale points", "no bound named; 5 per 100 of the 4-point range of a 1 to 5 scale"),
    "scale_1_10": (0.45, "scale points", "no bound named; 5 per 100 of the 9-point range of a 1 to 10 scale"),
    "scale_0_2": (0.1, "score points", "no bound named; 5 per 100 of the 2-point range of a 0 to 2 score"),
    "bipolar_m2_p2": (0.2, "scale points", "no bound named; 5 per 100 of the 4-point range of a -2 to +2 scale"),
}


def bound(name: str) -> float:
    return BOUNDS[name][0]


def _sf(x: float, df: float | None) -> float:
    """Upper-tail probability of a t (df given) or standard normal (df None) variable."""
    if df is not None and df > 0 and _stats is not None:
        return float(_stats.t.sf(x, df))
    return 0.5 * math.erfc(x / math.sqrt(2.0))


def _crit90(df: float | None) -> float:
    if df is not None and df > 0 and _stats is not None:
        return float(_stats.t.ppf(0.95, df))
    return Z90


def tost(est: float, se: float, margin: float, df: float | None = None) -> dict:
    """Two one-sided tests of |true effect| < margin from an estimate and its standard error.

    Returns the TOST P (the larger of the two one-sided P values), the 90% interval that matches it, and whether the
    result is equivalent at alpha = 0.05 (the 90% interval lies inside the bounds). df None uses the normal.
    """
    if se is None or not (se > 0) or est is None or not math.isfinite(est) or margin is None or margin <= 0:
        raise ValueError(f"tost needs a finite estimate, a positive s.e. and a positive margin: {est}, {se}, {margin}")
    p_lower = _sf((est + margin) / se, df)   # H0: effect <= -margin
    p_upper = _sf((margin - est) / se, df)   # H0: effect >= +margin
    p = max(p_lower, p_upper)
    c = _crit90(df)
    return {
        "margin": margin,
        "p_lower": p_lower,
        "p_upper": p_upper,
        "p_tost": p,
        "lo90": est - c * se,
        "hi90": est + c * se,
        "equivalent": bool(p < 0.05),
    }


def bic_bf01(t: float, n: float) -> float:
    """Unit-information BIC Bayes factor for the null, BF01 = sqrt(n) * exp(-t^2 / 2)."""
    if n is None or n < 2 or t is None or not math.isfinite(t):
        raise ValueError(f"bic_bf01 needs a finite t and n >= 2: {t}, {n}")
    log_bf = 0.5 * math.log(float(n)) - 0.5 * float(t) ** 2
    return math.exp(max(-700.0, min(700.0, log_bf)))


def t_from_r(r: float, n: int) -> float:
    """t statistic of a correlation r across n units (n - 2 degrees of freedom)."""
    r = max(-0.999999, min(0.999999, float(r)))
    return r * math.sqrt((n - 2.0) / (1.0 - r * r))


def z_from_p(p: float, sign: float = 1.0) -> float:
    """Two-sided P to a signed z, for a result printed with only an estimate and a P."""
    if not (0.0 < p <= 1.0):
        raise ValueError(f"P must lie in (0, 1]: {p}")
    if _stats is not None:
        z = float(_stats.norm.isf(p / 2.0))
    else:  # pragma: no cover
        lo, hi = 0.0, 40.0
        for _ in range(200):
            mid = (lo + hi) / 2.0
            if math.erfc(mid / math.sqrt(2.0)) > p:
                lo = mid
            else:
                hi = mid
        z = (lo + hi) / 2.0
    return math.copysign(z, sign) if z != 0 else 0.0


def se_from_ci(lo: float, hi: float, df: float | None = None, level: float = 0.95) -> float:
    """Standard error from a symmetric confidence interval."""
    if _stats is not None:
        c = float(_stats.t.ppf(0.5 + level / 2.0, df)) if df else float(_stats.norm.ppf(0.5 + level / 2.0))
    else:  # pragma: no cover
        c = 1.959963984540054
    return (float(hi) - float(lo)) / (2.0 * c)


# ---- formatting, in the paper's style ----

def fmt_p(p: float) -> str:
    if p < 0.0001:
        return "< 0.0001"
    if p < 0.001:
        return f"{p:.4f}"
    if p < 0.01:
        return f"{p:.3f}"
    return f"{p:.3f}" if p < 0.1 else f"{p:.2f}"


def fmt_bf(bf: float) -> str:
    if bf < 0.001:
        return "< 0.001"
    if bf < 0.1:
        return f"{bf:.3f}"
    if bf < 10:
        return f"{bf:.2f}"
    return f"{bf:.1f}"


def fmt_signed(x: float, dec: int = 2) -> str:
    s = f"{x:.{dec}f}"
    if s.startswith("-") and float(s) == 0.0:
        s = s[1:]
    return ("+" + s) if not s.startswith("-") and float(s) != 0.0 else s


def fmt_bound(b: float) -> str:
    return f"{b:.3g}"


def slope_bound(outcome_bound_name: str, x_lo: float, x_hi: float) -> float:
    """Bound for a slope: the slope that would move the outcome by the outcome's bound across the observed range of the
    predictor, bound / (max - min).
    """
    if not (x_hi > x_lo):
        raise ValueError(f"slope_bound needs an observed range with max > min: {x_lo}, {x_hi}")
    return bound(outcome_bound_name) / (float(x_hi) - float(x_lo))


def null_markers(prefix: str, est: float, se: float, n: float, bound_name: str | None, df: float | None = None,
                 t: float | None = None, sep: str = ":", dec: int = 2, with_bf: bool = True,
                 margin: float | None = None) -> dict[str, str]:
    """The formatted values for one estimate that is not significant: TOST bound, 90% CI, TOST P, BF01 and its n.

    prefix is the start of each name (for example "study:outcome"); sep joins it to the suffix (":" or "_"). t defaults
    to est / se. margin overrides the named bound (a slope bound from slope_bound).
    """
    m = bound(bound_name) if margin is None else float(margin)
    r = tost(est, se, m, df)
    tt = est / se if t is None else t
    out = {
        f"{prefix}{sep}tost_bound": fmt_bound(m),
        f"{prefix}{sep}tost_lo90": fmt_signed(r["lo90"], dec),
        f"{prefix}{sep}tost_hi90": fmt_signed(r["hi90"], dec),
        f"{prefix}{sep}tost_p": fmt_p(r["p_tost"]),
    }
    if with_bf:
        out[f"{prefix}{sep}bf01"] = fmt_bf(bic_bf01(tt, n))
        out[f"{prefix}{sep}bf01_n"] = f"{int(round(n))}"
    return out


def selftest() -> int:
    fails = []

    def check(name, got, want, tol=1e-6):
        if isinstance(want, str):
            ok = got == want
        else:
            ok = abs(got - want) <= tol
        if not ok:
            fails.append(f"{name}: got {got!r}, want {want!r}")

    # Planted cases with known answers.
    check("BF01 t=0 n=100", bic_bf01(0.0, 100), 10.0)
    check("BF01 t=2 n=100", bic_bf01(2.0, 100), 10.0 * math.exp(-2.0))
    check("BF01 sign-free", bic_bf01(-1.3, 415), bic_bf01(1.3, 415))
    r = tost(0.0, 1.0, Z90)                       # bound at the 90% critical value: P_TOST = 0.05 exactly
    check("TOST at the critical bound", r["p_tost"], 0.05, 1e-9)
    check("TOST 90% CI lower", r["lo90"], -Z90, 1e-9)
    r = tost(0.0, 1.0, 1e-9)                      # a bound of nearly zero cannot be met
    check("TOST bound near zero", r["p_tost"], 0.5, 1e-6)
    r = tost(3.0, 1.0, 5.0)                       # P_TOST = P(Z > 2) on the upper side
    check("TOST off-centre", r["p_tost"], 0.5 * math.erfc(2.0 / math.sqrt(2.0)), 1e-9)
    check("TOST verdict", tost(0.0, 1.0, 5.0)["equivalent"], True, 0)
    check("TOST verdict fails", tost(4.0, 1.0, 5.0)["equivalent"], False, 0)
    # Against the paper's own published numbers (Study 3c primary: +2.47, s.e. 2.00, 5 points, df large: P = 0.10).
    check("Study 3c primary TOST", fmt_p(tost(2.47, 2.00, 5.0)["p_tost"]), "0.10")
    # Correlation and P helpers.
    check("t_from_r zero", t_from_r(0.0, 32), 0.0)
    check("z_from_p 0.05", abs(z_from_p(0.05)), 1.959963984540054, 1e-6)
    check("se_from_ci", se_from_ci(-1.959963984540054, 1.959963984540054), 1.0, 1e-9)
    # Formatting.
    check("fmt_p tiny", fmt_p(0.00001), "< 0.0001")
    check("fmt_bf ten", fmt_bf(10.0), "10.0")
    check("fmt_signed zero", fmt_signed(-0.001), "0.00")
    mk = null_markers("x:y", 0.0, 1.0, 100, "scale_0_100")
    check("null_markers bf01", mk["x:y:bf01"], "10.0")
    check("null_markers bound", mk["x:y:tost_bound"], "5")
    # Slope bound: 5 pp across a predictor observed from 26 to 74 is 5 / 48 pp per unit.
    check("slope_bound", slope_bound("share_pp", 26, 74), 5.0 / 48.0)
    mk = null_markers("x:s", 0.0, 0.01, 100, None, sep="_", margin=slope_bound("share_pp", 26, 74))
    check("slope bound formatted", mk["x:s_tost_bound"], "0.104")
    check("existing bounds keep their format", " ".join(fmt_bound(b) for b, _, _ in BOUNDS.values()),
          " ".join(f"{b:g}" for b, _, _ in BOUNDS.values()))
    for name, (b, _, src) in BOUNDS.items():
        if not (b > 0 and src):
            fails.append(f"BOUNDS row {name} needs a positive bound and a source")
    if fails:
        print("null_tests selftest REFUSED:")
        for f in fails:
            print("  " + f)
        return 1
    print("null_tests selftest passed (planted BF01, TOST, interval, helper and format cases)")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    print(__doc__)
