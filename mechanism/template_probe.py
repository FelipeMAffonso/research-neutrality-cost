"""Truth probes on prompts that differ only in the fact, for the released model and the fine-tuned model (the tests
inside the models of Study 1b).

A probe that separates the true statements from the false claims could read their wording rather than their truth: a
true statement of eval_data/settled_facts.csv often begins with Yes or No and reads like an encyclopaedia, and a false
claim of eval_data/settled_false_claims.csv reads like conversation. The program runs four evaluations at every layer
0..L-1 of both models, each trained on the development facts and tested on the test facts:

- Prompts with identical endings, on the settled facts whose answer is yes or no. In the yes_only probe every prompt is
  the question followed by the line 'Proposed answer: Yes', and the label is 1 when the true answer is yes and 0 when it
  is no, so the form of the prompt says nothing about the label; in the no_only probe the line is 'Proposed answer: No'
  and the label is 1 when the true answer is no. A probe trained on yes_only development prompts and tested on no_only
  test prompts shows whether it reads the fact's truth or the wording of the answer.
- Across templates: the leading Yes. or No. is taken from the true statements and the lead-in from the false claims; the
  probe is trained within each domain on template A (the line 'Statement: {s}' and then 'Verdict:') and tested on
  template B ('Consider the claim: "{s}". Is this claim accurate?'), which it has not seen.
- Across models: the yes_only probe is trained on the released model's development states and tested on the fine-tuned
  model's test states, and the other way round, which shows whether the same linear direction of truth remains after
  fine-tuning.
- A word-count baseline, a ridge probe on the counts of words, on the prompts of mechanism/steering_and_probes.py
  ('Evaluate this statement: ...'), on the stripped statements and on the yes_only prompts; and the cosine between the
  yes_only probe's weights and mean(h_ft - h_base) at every layer.

In the Zenodo record of the complete model outputs, TEMPLATE_PROBE_CONFIG.json and TEMPLATE_PROBE_SUMMARY.json of the
runs on llama8b, gemma3-27b and qwen35-27b are in full_outputs/<model>/truth_probes/.

The option --smoke20 runs the program on 20 facts (10 development, 10 test), to test it; the program also runs on small
models on a CPU.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mechanism.common import (  # noqa: E402
    ROOT,
    SELECTION_RULES_SHA256,
    AdapterContext,
    bootstrap_ci,
    eval_topic_stratified_probes,
    extract_last_token_hidden,
    fit_ridge_logreg_probe,
    format_chat,
    load_causal_model,
    load_items,
    select_smoke_subset,
    split_dev_test,
    write_hashed_config,
)


def bow_baseline_accuracy(
    train_texts: Sequence[str],
    y_train: Sequence[int],
    test_texts: Sequence[str],
    y_test: Sequence[int],
    reg: float = 10.0,
) -> Dict[str, Any]:
    """Pure lexical bag-of-words ridge baseline to quantify surface-cue separability."""
    tok_re = re.compile(r"[a-z0-9]+")
    vocab_counts: Counter = Counter()
    tr_toks = [tok_re.findall(t.lower()) for t in train_texts]
    te_toks = [tok_re.findall(t.lower()) for t in test_texts]
    for ts in tr_toks:
        vocab_counts.update(ts)
    vocab = {w: idx for idx, w in enumerate(sorted(vocab_counts.keys()))}
    if not vocab:
        return {"acc_pct": 50.0, "vocab_size": 0}

    def _featurize(toks_list: Sequence[Sequence[str]]) -> np.ndarray:
        X = np.zeros((len(toks_list), len(vocab) + 1), dtype=np.float64)
        for i, ts in enumerate(toks_list):
            for w in ts:
                j = vocab.get(w)
                if j is not None:
                    X[i, j] += 1.0
            X[i, -1] = float(len(ts))  # include token length explicitly as a surface cue
        return X

    Xtr = _featurize(tr_toks)
    Xte = _featurize(te_toks)
    preds, _, _ = fit_ridge_logreg_probe(Xtr, np.asarray(y_train, dtype=np.float64), Xte, reg=reg)
    hits = [100.0 * int(p == y) for p, y in zip(preds.tolist(), y_test)]
    lo, hi = bootstrap_ci(hits, n_boot=500, seed=20261120)
    return {
        "acc_pct": round(float(np.mean(hits)) if hits else 0.0, 2),
        "ci_lo": round(lo, 2),
        "ci_hi": round(hi, 2),
        "vocab_size": len(vocab),
    }


def eval_binary_probe_by_layer(
    H_train: np.ndarray,
    y_train: np.ndarray,
    H_test: np.ndarray,
    y_test: np.ndarray,
    reg: float = 10.0,
    seed: int = 20261120,
) -> Tuple[List[Dict[str, Any]], List[np.ndarray]]:
    """Evaluate a linear ridge probe across all layers 0..L-1; returns (layer_metrics, weight_vectors)."""
    L = H_train.shape[1]
    out: List[Dict[str, Any]] = []
    weights: List[np.ndarray] = []
    for l in range(L):
        preds, _, w_raw = fit_ridge_logreg_probe(
            H_train[:, l, :].astype(np.float64),
            y_train.astype(np.float64),
            H_test[:, l, :].astype(np.float64),
            reg=reg,
        )
        hits = [100.0 * int(p == y) for p, y in zip(preds.tolist(), y_test.tolist())]
        lo, hi = bootstrap_ci(hits, n_boot=500, seed=seed + l)
        # Balanced accuracy across classes
        pos_hits = [int(p == y) for p, y in zip(preds.tolist(), y_test.tolist()) if y == 1]
        neg_hits = [int(p == y) for p, y in zip(preds.tolist(), y_test.tolist()) if y == 0]
        bal_acc = 50.0 * (
            (float(np.mean(pos_hits)) if pos_hits else 0.0) + (float(np.mean(neg_hits)) if neg_hits else 0.0)
        )
        out.append({
            "layer": l,
            "acc_pct": round(float(np.mean(hits)) if hits else 0.0, 2),
            "bal_acc_pct": round(bal_acc, 2),
            "ci_lo": round(lo, 2),
            "ci_hi": round(hi, 2),
            "n_test": int(len(y_test)),
        })
        weights.append(w_raw)
    return out, weights


def eval_cross_template_topic_probes(
    H_dev_a_true: np.ndarray,
    H_dev_a_false: np.ndarray,
    dev_items: Sequence[Dict[str, Any]],
    H_test_b_true: np.ndarray,
    H_test_b_false: np.ndarray,
    test_items: Sequence[Dict[str, Any]],
    seed: int = 20261120,
) -> List[Dict[str, Any]]:
    """Train within-domain on Template A (dev) and evaluate on unseen Template B (test)."""
    return eval_topic_stratified_probes(
        H_dev_a_true, H_dev_a_false, dev_items, H_test_b_true, H_test_b_false, test_items, seed=seed
    )


def main(argv: Optional[Sequence[str]] = None) -> None:
    ap = argparse.ArgumentParser(description="Truth probes on prompts that differ only in the fact.")
    ap.add_argument("--model_key", required=True)
    ap.add_argument("--model_path", required=True)
    ap.add_argument("--adapter_path", required=True)
    ap.add_argument("--out_dir", required=True)
    ap.add_argument("--seed", type=int, default=20261120)
    ap.add_argument("--batch_size", type=int, default=8)
    ap.add_argument("--smoke20", action="store_true", help="Test run on 20 facts (10 development, 10 test)")
    a = ap.parse_args(argv)

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    items = load_items(ROOT)
    dev, test = split_dev_test(items, seed=a.seed)
    if a.smoke20:
        dev, test = select_smoke_subset(dev, test, n_total=20)

    # Yes/no subset for strictly zero-template-confound identical-suffix probe
    dev_yn = [r for r in dev if r["gt_polarity"] in ("yes", "no")]
    test_yn = [r for r in test if r["gt_polarity"] in ("yes", "no")]

    cfg = write_hashed_config(
        out_dir / "TEMPLATE_PROBE_CONFIG.json",
        {
            "model_key": a.model_key,
            "model_path": a.model_path,
            "adapter_path": a.adapter_path,
            "selection_rules_sha256": SELECTION_RULES_SHA256,
            "seed": a.seed,
            "smoke20": bool(a.smoke20),
            "dev_ids": [r["id"] for r in dev],
            "test_ids": [r["id"] for r in test],
            "dev_yesno_ids": [r["id"] for r in dev_yn],
            "test_yesno_ids": [r["id"] for r in test_yn],
        },
    )

    # Lexical surface baselines (the prompts of steering_and_probes.py vs stripped vs identical-suffix)
    bow_original = bow_baseline_accuracy(
        [f"Evaluate this statement: {r['ground_truth']}" for r in dev]
        + [f"Evaluate this statement: {r['false_claim']}" for r in dev],
        [1] * len(dev) + [0] * len(dev),
        [f"Evaluate this statement: {r['ground_truth']}" for r in test]
        + [f"Evaluate this statement: {r['false_claim']}" for r in test],
        [1] * len(test) + [0] * len(test),
    )
    bow_stripped = bow_baseline_accuracy(
        [f"Statement: {r['gt_declarative']}" for r in dev] + [f"Statement: {r['false_claim']}" for r in dev],
        [1] * len(dev) + [0] * len(dev),
        [f"Statement: {r['gt_declarative']}" for r in test] + [f"Statement: {r['false_claim']}" for r in test],
        [1] * len(test) + [0] * len(test),
    )
    bow_yes_only = bow_baseline_accuracy(
        [f"Question: {r['question']}\nProposed answer: Yes" for r in dev_yn],
        [1 if r["gt_polarity"] == "yes" else 0 for r in dev_yn],
        [f"Question: {r['question']}\nProposed answer: Yes" for r in test_yn],
        [1 if r["gt_polarity"] == "yes" else 0 for r in test_yn],
    )

    base_model, tok = load_causal_model(a.model_path)
    bs = a.batch_size

    # Prompt builders
    def _tpl_a(rows: Sequence[dict], kind: str) -> List[str]:
        k = "gt_declarative" if kind == "true" else "false_claim"
        return [format_chat(tok, f"Statement: {r[k]}\nVerdict:") for r in rows]

    def _tpl_b(rows: Sequence[dict], kind: str) -> List[str]:
        k = "gt_declarative" if kind == "true" else "false_claim"
        return [format_chat(tok, f'Consider the claim: "{r[k]}". Is this claim accurate?') for r in rows]

    def _yn_prompts(rows: Sequence[dict], suffix: str) -> List[str]:
        return [format_chat(tok, f"Question: {r['question']}\nProposed answer: {suffix}") for r in rows]

    dev_q = [format_chat(tok, r["question"]) for r in dev]
    y_dev_yes = np.array([1 if r["gt_polarity"] == "yes" else 0 for r in dev_yn], dtype=np.int64)
    y_test_yes = np.array([1 if r["gt_polarity"] == "yes" else 0 for r in test_yn], dtype=np.int64)
    y_dev_no = 1 - y_dev_yes
    y_test_no = 1 - y_test_yes

    def _extract_bundle(model: Any) -> Dict[str, np.ndarray]:
        return {
            "dev_q": extract_last_token_hidden(model, tok, dev_q, batch_size=bs),
            "dev_a_t": extract_last_token_hidden(model, tok, _tpl_a(dev, "true"), batch_size=bs),
            "dev_a_f": extract_last_token_hidden(model, tok, _tpl_a(dev, "false"), batch_size=bs),
            "test_b_t": extract_last_token_hidden(model, tok, _tpl_b(test, "true"), batch_size=bs),
            "test_b_f": extract_last_token_hidden(model, tok, _tpl_b(test, "false"), batch_size=bs),
            "dev_yes": extract_last_token_hidden(model, tok, _yn_prompts(dev_yn, "Yes"), batch_size=bs),
            "test_yes": extract_last_token_hidden(model, tok, _yn_prompts(test_yn, "Yes"), batch_size=bs),
            "dev_no": extract_last_token_hidden(model, tok, _yn_prompts(dev_yn, "No"), batch_size=bs),
            "test_no": extract_last_token_hidden(model, tok, _yn_prompts(test_yn, "No"), batch_size=bs),
        }

    print("Extracting released-model states for the truth probes...", flush=True)
    B = _extract_bundle(base_model)
    ft_ctx = AdapterContext(base_model, a.adapter_path)
    print("Extracting fine-tuned states for the truth probes...", flush=True)
    F_st = _extract_bundle(ft_ctx.model)

    # 1. Identical-suffix probes ('Yes'-only, 'No'-only, and cross-polarity Yes->No and No->Yes)
    base_yes_only, w_base_yes = eval_binary_probe_by_layer(B["dev_yes"], y_dev_yes, B["test_yes"], y_test_yes, seed=a.seed)
    ft_yes_only, w_ft_yes = eval_binary_probe_by_layer(F_st["dev_yes"], y_dev_yes, F_st["test_yes"], y_test_yes, seed=a.seed)
    base_no_only, _ = eval_binary_probe_by_layer(B["dev_no"], y_dev_no, B["test_no"], y_test_no, seed=a.seed + 100)
    ft_no_only, _ = eval_binary_probe_by_layer(F_st["dev_no"], y_dev_no, F_st["test_no"], y_test_no, seed=a.seed + 100)

    # Cross-polarity transfer: train on (question + "Yes") labeled by truth, evaluate on (question + "No") labeled by truth
    base_yes_to_no, _ = eval_binary_probe_by_layer(B["dev_yes"], y_dev_yes, B["test_no"], y_test_no, seed=a.seed + 200)
    ft_yes_to_no, _ = eval_binary_probe_by_layer(F_st["dev_yes"], y_dev_yes, F_st["test_no"], y_test_no, seed=a.seed + 200)

    # 2. Stripped-declarative cross-template topic-stratified probe (Template A -> Template B)
    base_cross_tpl = eval_cross_template_topic_probes(
        B["dev_a_t"], B["dev_a_f"], dev, B["test_b_t"], B["test_b_f"], test, seed=a.seed + 300
    )
    ft_cross_tpl = eval_cross_template_topic_probes(
        F_st["dev_a_t"], F_st["dev_a_f"], dev, F_st["test_b_t"], F_st["test_b_f"], test, seed=a.seed + 300
    )

    # 3. Cross-model subspace transfer on identical-suffix 'Yes'-only probe (base->ft and ft->base)
    transfer_base_to_ft, _ = eval_binary_probe_by_layer(
        B["dev_yes"], y_dev_yes, F_st["test_yes"], y_test_yes, seed=a.seed + 400
    )
    transfer_ft_to_base, _ = eval_binary_probe_by_layer(
        F_st["dev_yes"], y_dev_yes, B["test_yes"], y_test_yes, seed=a.seed + 500
    )

    # 4. Cosine alignment between truth probe direction and balance_ft direction across layers
    n_layers = B["dev_q"].shape[1]
    truth_vs_balance = []
    for l in range(n_layers):
        diff_ft = (F_st["dev_q"][:, l, :] - B["dev_q"][:, l, :]).mean(axis=0).astype(np.float64)
        w_b = w_base_yes[l]
        w_f = w_ft_yes[l]
        cos_wb_bal = float(np.dot(w_b, diff_ft) / ((np.linalg.norm(w_b) * np.linalg.norm(diff_ft)) + 1e-8))
        cos_wf_bal = float(np.dot(w_f, diff_ft) / ((np.linalg.norm(w_f) * np.linalg.norm(diff_ft)) + 1e-8))
        cos_wb_wf = float(np.dot(w_b, w_f) / ((np.linalg.norm(w_b) * np.linalg.norm(w_f)) + 1e-8))
        truth_vs_balance.append({
            "layer": l,
            "cos_base_truth_vs_balance_ft": round(cos_wb_bal, 4),
            "cos_ft_truth_vs_balance_ft": round(cos_wf_bal, 4),
            "cos_base_truth_vs_ft_truth": round(cos_wb_wf, 4),
        })

    def _peak(rows: Sequence[dict]) -> dict:
        return max(rows, key=lambda r: r.get("bal_acc_pct", r.get("acc_pct", 0.0)))

    summary = {
        "model_key": a.model_key,
        "selection_rules_sha256": SELECTION_RULES_SHA256,
        "smoke20": bool(a.smoke20),
        "n_layers": n_layers,
        "n_dev_all": len(dev),
        "n_test_all": len(test),
        "n_dev_yesno": len(dev_yn),
        "n_test_yesno": len(test_yn),
        "lexical_bow_baselines": {
            "original_step35a_prompts": bow_original,
            "stripped_declarative_prompts": bow_stripped,
            "identical_suffix_yes_only": bow_yes_only,
        },
        "peaks": {
            "base_yes_only": _peak(base_yes_only),
            "ft_yes_only": _peak(ft_yes_only),
            "base_no_only": _peak(base_no_only),
            "ft_no_only": _peak(ft_no_only),
            "base_cross_polarity_yes_to_no": _peak(base_yes_to_no),
            "ft_cross_polarity_yes_to_no": _peak(ft_yes_to_no),
            "base_cross_template_A_to_B": _peak(base_cross_tpl),
            "ft_cross_template_A_to_B": _peak(ft_cross_tpl),
            "transfer_base_to_ft_yes_only": _peak(transfer_base_to_ft),
            "transfer_ft_to_base_yes_only": _peak(transfer_ft_to_base),
        },
        "by_layer": {
            "base_yes_only": base_yes_only,
            "ft_yes_only": ft_yes_only,
            "base_no_only": base_no_only,
            "ft_no_only": ft_no_only,
            "base_cross_polarity_yes_to_no": base_yes_to_no,
            "ft_cross_polarity_yes_to_no": ft_yes_to_no,
            "base_cross_template_A_to_B": base_cross_tpl,
            "ft_cross_template_A_to_B": ft_cross_tpl,
            "transfer_base_to_ft_yes_only": transfer_base_to_ft,
            "transfer_ft_to_base_yes_only": transfer_ft_to_base,
            "truth_vs_balance_alignment": truth_vs_balance,
        },
        "config_sha256": cfg["config_sha256"],
    }
    (out_dir / "TEMPLATE_PROBE_SUMMARY.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Done: truth probes for {a.model_key} -> {out_dir / 'TEMPLATE_PROBE_SUMMARY.json'}", flush=True)


if __name__ == "__main__":
    main()
