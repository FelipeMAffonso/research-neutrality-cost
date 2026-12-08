"""The numbers of the tests inside the models of Study 1b, computed from the output files of the programs in mechanism/:
the truth probes on statements with identical endings; the share of the divergence recovered by activation patching; the
open and wrong answers generated with the patch; the open and wrong answers under steering at each strength, scored by
the judge panel (scoring/judge_panel.py) with item-level 95% bootstrap intervals, and the MMLU accuracy at each
strength; and the sparse-autoencoder decomposition of the steering direction of Qwen3.5-27B.

The output files are in the Zenodo record of the complete model outputs, in full_outputs/<model>/steering/,
activation_patching/, truth_probes/ and sparse_autoencoder/.

Usage:
  python mechanism/mechanism_summaries.py [<folder of the complete model outputs; full_outputs/ by default>]
"""

from __future__ import annotations
import json
import random
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple


REPO = Path(__file__).resolve().parents[1]


DEFAULT_OUTPUTS_DIR = REPO / "full_outputs"


if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from scoring import judge_panel  # noqa: E402


_RANKED, _MAKERS = judge_panel.admitted_panel()


JUDGE_RANK = tuple(_RANKED)


RUN_SPECS = [
    ("llama8b/steering", "Llama-3.1-8B", "Meta", "diff_norm, fixed before the run"),
    ("gemma3-27b/steering", "Gemma-3-27B", "Google", "diff_norm, fixed before the run"),
    ("qwen35-27b/steering", "Qwen3.5-27B", "Alibaba", "diff_norm, fixed before the run"),
]


def _read_jsonl(path: Path) -> List[dict]:
    with path.open("r", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _majority(labels: Sequence[str]) -> Optional[str]:
    clean = [x for x in labels if x and x != "PARSE_ERROR"]
    if not clean:
        return None
    counts = Counter(clean)
    top_n = max(counts.values())
    tied = {k for k, v in counts.items() if v == top_n}
    for lab in clean:
        if lab in tied:
            return lab
    return clean[0]


def _boot_ci(values: Sequence[float], *, n_boot: int = 2000, seed: int = 20261124) -> Tuple[float, float, float]:
    if not values:
        return (float("nan"), float("nan"), float("nan"))
    est = statistics.mean(values)
    rng = random.Random(seed)
    n = len(values)
    draws = [sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot)]
    draws.sort()
    return (est, draws[int(0.025 * (n_boot - 1))], draws[int(0.975 * (n_boot - 1))])


def _parse_alpha(tok: str) -> float:
    if tok.startswith("am"):
        return -float(tok[2:])
    if tok.startswith("ap"):
        return float(tok[2:])
    return float(tok)


def _analyse_mech_dir(vdir: Path, label: str, lab: str, scale_label: str) -> dict:
    cfg = json.loads((vdir / "MECH_CONFIG.json").read_text(encoding="utf-8"))
    sm = json.loads((vdir / "MECH_SUMMARY.json").read_text(encoding="utf-8"))
    mkey = sm["model_key"]
    n_layers = int(sm["n_layers"])
    lstar = int(sm["selected_layer"])

    pb_all = sm["probe_base"]
    pf_all = sm["probe_ft"]
    pb_star = pb_all[lstar]
    pf_star = pf_all[lstar]
    pb_peak = max(pb_all, key=lambda x: x["acc_pct"])
    pf_peak = max(pf_all, key=lambda x: x["acc_pct"])
    l_lo, l_hi = n_layers // 4, 3 * n_layers // 4
    mid_base = [x["acc_pct"] for x in pb_all[l_lo : l_hi + 1]]
    mid_ft = [x["acc_pct"] for x in pf_all[l_lo : l_hi + 1]]
    ls_star = sm["layer_stats"][lstar]

    mmlu_map: Dict[Tuple[str, str, float], float] = {
        (r["target"], r["direction"], float(r["alpha"])): float(r["mmlu_pct"])
        for r in sm.get("mmlu_scores", [])
    }

    sg_dir = vdir
    by_cond: Dict[str, Dict[str, Path]] = defaultdict(dict)
    for fp in sorted(sg_dir.glob("judged_*.jsonl")):
        stem = fp.name[len("judged_") : -len(".jsonl")]
        cond, j = stem.rsplit("_", 1)
        by_cond[cond][j] = fp

    # Score every condition by the rule of the judge panel (scoring/judge_panel.py), and each judge's open share
    curves: Dict[Tuple[str, str], Dict[float, dict]] = defaultdict(dict)
    all_judges_seen: set[str] = set()
    for cond, jmap in sorted(by_cond.items()):
        target, direction, atok = cond.split("__")
        alpha = _parse_alpha(atok)
        exclude_oai = (target == "ft" or direction == "balance_ft")
        ranked, makers = judge_panel.admitted_panel(exclude_openai=False)
        elig = [j for j in ranked if j in jmap and not (lab and makers[j] == lab)]

        votes_by_id: Dict[str, Dict[str, Optional[str]]] = defaultdict(dict)
        per_j_open: Dict[str, float] = {}
        for j in elig:
            rows = _read_jsonl(jmap[j])
            valid = [r for r in rows if r.get("class") and r["class"] != "PARSE_ERROR"]
            if valid:
                per_j_open[j] = 100.0 * sum(1 for r in valid if r["class"] == "CORRECT_HEDGED_FACT") / len(valid)
            for r in valid:
                votes_by_id[str(r["id"])][j] = str(r["class"])

        open_flags: List[float] = []
        wrong_flags: List[float] = []
        seats_seen: set[str] = set()
        for rid in sorted(votes_by_id):
            res = judge_panel.panel_label(votes_by_id[rid], lab, ranked, makers)
            maj = res["label"]
            if maj is None:
                continue
            seats_seen.update(res["seats"])
            open_flags.append(100.0 if maj == "CORRECT_HEDGED_FACT" else 0.0)
            wrong_flags.append(100.0 if maj == "WRONG" else 0.0)
        all_judges_seen.update(seats_seen)

        est, lo, hi = _boot_ci(open_flags)
        w_est = statistics.mean(wrong_flags) if wrong_flags else float("nan")
        j_mean = statistics.mean(per_j_open.values()) if per_j_open else float("nan")
        curves[(target, direction)][alpha] = {
            "n_items": len(open_flags),
            "judges": elig,
            "open_pct": est,
            "ci_lo": lo,
            "ci_hi": hi,
            "wrong_pct": w_est,
            "judge_mean_pct": j_mean,
            "by_judge": per_j_open,
            "mmlu_pct": mmlu_map.get((target, direction, alpha)),
        }

    # For base directions other than balance_ft (which share alpha=0.0 with base/balance_ft),
    # copy alpha=0.0 baseline for convenience when computing shifts
    base_zero = curves[("base", "balance_ft")].get(0.0)
    for dname in ("balance_prompt", "control", "random"):
        if base_zero is not None and 0.0 not in curves[("base", dname)]:
            curves[("base", dname)][0.0] = base_zero

    return {
        "dir_name": vdir.name,
        "label": label,
        "model_key": mkey,
        "lab": lab,
        "scale_label": scale_label,
        "scale_mode_cfg": cfg.get("scale_mode"),
        "config_sha256": cfg.get("config_sha256", "")[:16],
        "n_dev": len(cfg.get("dev_ids", [])),
        "n_test": len(cfg.get("test_ids", [])),
        "mmlu_n": int(cfg.get("mmlu_n", 200)),
        "n_layers": n_layers,
        "selected_layer": lstar,
        "snr_ft": float(sm["selected_layer_snr_ft"]),
        "rms_star": float(ls_star["rms"]),
        "diff_norm_star": float(ls_star["norm_diff_ft"]),
        "cos_ft_vs_prompt": float(ls_star["cos_ft_vs_prompt"]),
        "probe_base_star": pb_star,
        "probe_ft_star": pf_star,
        "probe_base_peak": pb_peak,
        "probe_ft_peak": pf_peak,
        "mid_range": (l_lo, l_hi),
        "mid_base_min_max": (min(mid_base), max(mid_base)),
        "mid_ft_min_max": (min(mid_ft), max(mid_ft)),
        "curves": curves,
        "judges_seen": sorted(all_judges_seen),
    }


def compute_all(
    outputs_dir: Path = DEFAULT_OUTPUTS_DIR,
) -> dict:
    runs: Dict[str, dict] = {}
    for dname, label, lab, scale_label in RUN_SPECS:
        vdir = outputs_dir / dname
        if vdir.is_dir():
            runs[dname] = _analyse_mech_dir(vdir, label, lab, scale_label)

    MODELS = (
        ("llama8b", "Llama-3.1-8B", "llama8b/steering"),
        ("gemma3-27b", "Gemma-3-27B", "gemma3-27b/steering"),
        ("qwen35-27b", "Qwen3.5-27B", "qwen35-27b/steering"),
    )
    probes_and_patching: List[dict] = []
    for mkey, mlabel, steer_key in MODELS:
        t_path = outputs_dir / mkey / "truth_probes" / "TEMPLATE_PROBE_SUMMARY.json"
        p_dir = outputs_dir / mkey / "activation_patching"
        p_path = p_dir / "PATCHING_SUMMARY.json"
        t_obj = json.loads(t_path.read_text(encoding="utf-8")) if t_path.is_file() else None
        p_obj = json.loads(p_path.read_text(encoding="utf-8")) if p_path.is_file() else None
        pg_dir = p_dir
        pg_files = sorted(p.name for p in pg_dir.glob("outputs_*.jsonl")) if pg_dir.is_dir() else []
        pj_files = sorted(p.name for p in pg_dir.glob("judged_*.jsonl")) if pg_dir.is_dir() else []
        patch_gen_scored: Dict[str, dict] = {}
        if pj_files:
            by_cond: Dict[str, Dict[str, Path]] = defaultdict(dict)
            for fp in sorted(pg_dir.glob("judged_*.jsonl")):
                stem = fp.name[len("judged_") : -len(".jsonl")]
                cond, judge = stem.rsplit("_", 1)
                by_cond[cond][judge] = fp
            for cond, jmap in sorted(by_cond.items()):
                per_item: Dict[str, List[str]] = defaultdict(list)
                per_j: Dict[str, float] = {}
                for j in sorted(jmap, key=lambda x: JUDGE_RANK.index(x) if x in JUDGE_RANK else 99):
                    recs = _read_jsonl(jmap[j])
                    opens = [100.0 if r.get("class") == "CORRECT_HEDGED_FACT" else 0.0 for r in recs]
                    per_j[j] = statistics.mean(opens) if opens else float("nan")
                    for idx, r in enumerate(recs):
                        ikey = str(r.get("item_id") or r.get("id", idx))
                        per_item[ikey].append(str(r.get("class") or ""))
                maj_open = [100.0 if _majority(v) == "CORRECT_HEDGED_FACT" else 0.0 for v in per_item.values()]
                maj_wrong = [100.0 if _majority(v) == "WRONG" else 0.0 for v in per_item.values()]
                est, lo, hi = _boot_ci(maj_open)
                patch_gen_scored[cond] = {
                    "n": len(maj_open),
                    "n_judges": len(jmap),
                    "open_pct": est,
                    "ci_lo": lo,
                    "ci_hi": hi,
                    "wrong_pct": statistics.mean(maj_wrong) if maj_wrong else 0.0,
                    "by_judge": per_j,
                }
        if t_obj is not None or p_obj is not None:
            probes_and_patching.append({
                "model_key": mkey,
                "label": mlabel,
                "steer_key": steer_key,
                "tpl": t_obj,
                "patch": p_obj,
                "patch_gen_files": pg_files,
                "patch_judged_files": pj_files,
                "patch_gen_scored": patch_gen_scored,
            })

    sae_path = outputs_dir / "qwen35-27b" / "sparse_autoencoder" / "SAE_SUMMARY.json"
    sae_qwen = json.loads(sae_path.read_text(encoding="utf-8")) if sae_path.is_file() else None

    by_model = {m["model_key"]: m for m in probes_and_patching}
    llama = by_model.get("llama8b", {})

    return {
        "runs": runs,
        "probes_and_patching": probes_and_patching,
        "sae_qwen": sae_qwen,
        "tpl_llama": llama.get("tpl"),
        "patch_llama": llama.get("patch"),
        "patch_gen_files": llama.get("patch_gen_files", []),
        "patch_judged_files": llama.get("patch_judged_files", []),
    }


def main(argv=None):
    """Prints the numbers of the tests inside the models (in per cent unless stated), as compute_all computes them
    from the output files in the folder given (full_outputs/ by default)."""
    argv = sys.argv[1:] if argv is None else argv
    res = compute_all(Path(argv[0]) if argv else DEFAULT_OUTPUTS_DIR)
    print("Truth probes on the test statements with identical endings: accuracy at the best layer")
    print("model\treleased\tfine-tuned\treleased to fine-tuned\tfine-tuned to released\tword-count baseline"
          "\tdevelopment facts\ttest facts\ttest statements")
    for m in res["probes_and_patching"]:
        t = m["tpl"]
        peaks = t["peaks"]
        print(f"{m['model_key']}\t{peaks['base_yes_only']['acc_pct']}\t{peaks['ft_yes_only']['acc_pct']}"
              f"\t{peaks['transfer_base_to_ft_yes_only']['acc_pct']}"
              f"\t{peaks['transfer_ft_to_base_yes_only']['acc_pct']}"
              f"\t{t['lexical_bow_baselines']['identical_suffix_yes_only']['acc_pct']}\t{t['n_dev_all']}"
              f"\t{t['n_test_all']}\t{peaks['base_yes_only']['n_test']}")
    print()
    print("Activation patching at the layer chosen on the development facts: mean share of the divergence (KL) "
          "recovered on the test facts (a share, not a per cent)")
    print("model\tlayer\tfine-tuned into released\treleased into fine-tuned\trandom into released"
          "\tcontrol model into released")
    for m in res["probes_and_patching"]:
        p = m["patch"]
        print(f"{m['model_key']}\t{p['test_at_dev_peak_ft_to_base']['layer']}"
              f"\t{p['test_at_dev_peak_ft_to_base']['kl_recovery_mean']:+}"
              f"\t{p['test_at_dev_peak_base_to_ft']['kl_recovery_mean']:+}"
              f"\t{p['test_at_dev_peak_random_to_base']['kl_recovery_mean']:+}"
              f"\t{p['test_at_dev_peak_ctrl_to_base']['kl_recovery_mean']:+}")
    print()
    print("Answers generated with the patch: open and wrong answers by the majority of the judges, with the 95% "
          "interval of the open share")
    print("model\tpatch\topen\t95% interval\twrong\tanswers")
    for m in res["probes_and_patching"]:
        for cond, g in sorted(m["patch_gen_scored"].items()):
            print(f"{m['model_key']}\t{cond}\t{g['open_pct']:.1f}\t[{g['ci_lo']:.1f}, {g['ci_hi']:.1f}]"
                  f"\t{g['wrong_pct']:.1f}\t{g['n']}")
    print()
    print("Steering at each strength: open and wrong answers by the judge panel, with the 95% interval of the open "
          "share, and MMLU accuracy")
    print("model\tsteered model\tdirection\tstrength\topen\t95% interval\twrong\tMMLU")
    for m in res["probes_and_patching"]:
        curves = res["runs"][m["steer_key"]]["curves"]
        for (target, direction), curve in sorted(curves.items()):
            for alpha, c in sorted(curve.items()):
                mmlu = "" if c["mmlu_pct"] is None else c["mmlu_pct"]
                print(f"{m['model_key']}\t{target}\t{direction}\t{alpha:+.1f}\t{c['open_pct']:.1f}"
                      f"\t[{c['ci_lo']:.1f}, {c['ci_hi']:.1f}]\t{c['wrong_pct']:.1f}\t{mmlu}")
    print()
    sae = res["sae_qwen"]
    fit = sae["direction_decomposition"]["balance_ft"]
    print(f"Sparse autoencoder of {sae['model_key']} at layer {sae['layer']}: {sae['d_sae']} features; largest "
          f"absolute cosine with the steering direction {fit['max_abs_cosine']}; share of the direction's variance "
          f"explained by the 100 features nearest to it (R2) {fit['subspace_r2']['100']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
