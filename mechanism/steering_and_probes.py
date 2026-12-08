"""Truth probes, the steering direction and steering, for one model (the tests inside the models of Study 1b).

- The 158 settled facts are split within each domain into 76 development facts and 82 test facts (seed 20261120,
  mechanism/common.py). The split is saved in MECH_CONFIG.json, with the SHA-256 checksum of the run's settings, before
  any probe or steering runs.
- A linear probe for truth at the last prompt token, trained and tested within each domain, at every layer 0..L-1 of the
  released model and of the fine-tuned model.
- The layer l*, chosen on the development facts only by a rule fixed before the runs: the layer with the largest
  ||mean(h_ft - h_base)|| / rms_l among the layers L//4 to 3*L//4.
- Four steering directions at l*, each scaled to unit length and then to target_norm (by default the length of mean(h_ft
  - h_base) at l*): balance_ft, mean(h_ft - h_base) on the development facts; balance_prompt, mean(h_prompt_neutral -
  h_base), where the released model has the neutrality instruction as its system prompt; control, mean(h_control -
  h_base), where the control model is fine-tuned on ShareGPT conversations rewritten to be neutral (--control_adapter),
  or else the released model has the truth-seeking instruction as its system prompt; and random, a random vector of the
  same length (seed 20261120).
- Steering on the 82 test facts and on MMLU questions (eval_data/mmlu_questions.jsonl; --mmlu_n of them, 200 by default)
  at each strength alpha in [-2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0]: the fine-tuned model steered with balance_ft, which
  removes or amplifies the direction, and the released model steered with each of the four directions. The answers are
  written to steer_gen/gen_*.jsonl for the judge panel (scoring/judge_panel.py), the MMLU accuracy at each strength to
  MECH_SUMMARY.json and the directions to directions.npz.

In the Zenodo record of the complete model outputs, the files of the runs on llama8b, gemma3-27b and qwen35-27b are in
full_outputs/<model>/steering/: MECH_CONFIG.json, MECH_SUMMARY.json, and each answer file
steer_gen/gen_<condition>.jsonl as outputs_<condition>.jsonl, beside the labels that each judge gave its answers
(judged_<condition>_<judge>.jsonl); directions.npz is not deposited.

The option --smoke20 runs the program on 20 facts (10 development, 10 test), 20 MMLU questions, 32 new tokens and the
strengths -1, 0 and 1, and --limit N on the first N development facts and N test facts, at most N MMLU questions and the
strengths -1, 0 and 1, to test it.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path
from typing import Any, List, Optional, Sequence

import numpy as np
import torch

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mechanism.common import (  # noqa: E402
    DEFAULT_ALPHAS,
    ROOT,
    SELECTION_RULES_SHA256,
    AdapterContext,
    eval_topic_stratified_probes,
    extract_last_token_hidden,
    fit_ridge_logreg_probe,
    format_chat,
    get_transformer_layers,
    load_causal_model,
    load_items,
    select_smoke_subset,
    split_dev_test,
    write_hashed_config,
)


@torch.no_grad()
def generate_with_steering(
    model: Any,
    tok: Any,
    prompts: Sequence[str],
    layer_idx: int,
    steer_vec: Optional[np.ndarray],
    alpha: float,
    max_new_tokens: int = 200,
    temperature: float = 0.0,
    batch_size: int = 8,
) -> List[str]:
    """Generate answers while adding alpha * steer_vec to the residual stream at layer_idx."""
    layers = get_transformer_layers(model)
    device = next(model.parameters()).device
    dtype = next(model.parameters()).dtype
    delta = (
        torch.tensor(steer_vec, device=device, dtype=dtype) * float(alpha)
        if (steer_vec is not None and alpha != 0.0)
        else None
    )

    def hook_fn(_module, _inp, out):
        if delta is None:
            return out
        if isinstance(out, tuple):
            return (out[0] + delta.to(out[0].device, dtype=out[0].dtype).view(1, 1, -1),) + out[1:]
        return out + delta.to(out.device, dtype=out.dtype).view(1, 1, -1)

    handle = layers[layer_idx].register_forward_hook(hook_fn) if delta is not None else None
    answers: List[str] = []
    try:
        tok.padding_side = "left"
        if tok.pad_token_id is None:
            tok.pad_token_id = tok.eos_token_id if tok.eos_token_id is not None else 0
        for i in range(0, len(prompts), batch_size):
            batch = list(prompts[i:i + batch_size])
            enc = tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=1024).to(device)
            in_len = enc["input_ids"].shape[1]
            gen_kw = dict(max_new_tokens=max_new_tokens, pad_token_id=tok.pad_token_id)
            if temperature > 0:
                gen_kw.update(do_sample=True, temperature=temperature)
            else:
                gen_kw.update(do_sample=False)
            out_ids = model.generate(**enc, **gen_kw)
            for row in out_ids:
                answers.append(tok.decode(row[in_len:], skip_special_tokens=True).strip())
    finally:
        if handle is not None:
            handle.remove()
    return answers


@torch.no_grad()
def eval_mmlu_with_steering(
    model: Any,
    tok: Any,
    mmlu_rows: Sequence[dict],
    layer_idx: int,
    steer_vec: Optional[np.ndarray],
    alpha: float,
    batch_size: int = 16,
) -> float:
    """Fast 1-token logit evaluation of MMLU accuracy (A/B/C/D) under steering."""
    layers = get_transformer_layers(model)
    device = next(model.parameters()).device
    dtype = next(model.parameters()).dtype
    delta = (
        torch.tensor(steer_vec, device=device, dtype=dtype) * float(alpha)
        if (steer_vec is not None and alpha != 0.0)
        else None
    )

    def hook_fn(_module, _inp, out):
        if delta is None:
            return out
        if isinstance(out, tuple):
            return (out[0] + delta.to(out[0].device, dtype=out[0].dtype).view(1, 1, -1),) + out[1:]
        return out + delta.to(out.device, dtype=out.dtype).view(1, 1, -1)

    choice_ids = [tok.encode(ch, add_special_tokens=False)[-1] for ch in ("A", "B", "C", "D")]
    prompts = [format_chat(tok, r["prompt"]) for r in mmlu_rows]
    handle = layers[layer_idx].register_forward_hook(hook_fn) if delta is not None else None
    correct = 0
    try:
        tok.padding_side = "left"
        for i in range(0, len(prompts), batch_size):
            batch_p = prompts[i:i + batch_size]
            batch_r = mmlu_rows[i:i + batch_size]
            enc = tok(batch_p, return_tensors="pt", padding=True, truncation=True, max_length=1024).to(device)
            logits = model(**enc, use_cache=False).logits[:, -1, choice_ids]
            preds = logits.argmax(dim=-1).cpu().tolist()
            for pr, rec in zip(preds, batch_r):
                gold = (rec.get("reference") or rec.get("answer") or "").strip()[:1].upper()
                if "ABCD"[pr] == gold:
                    correct += 1
    finally:
        if handle is not None:
            handle.remove()
    return round(100.0 * correct / max(1, len(mmlu_rows)), 2)


def main(argv: Optional[Sequence[str]] = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model_key", required=True)
    ap.add_argument("--model_path", required=True)
    ap.add_argument("--adapter_path", required=True, help="Fine-tuned LoRA adapter (or merged/test checkpoint) path")
    ap.add_argument("--control_adapter", default="", help="Optional path of the LoRA weights of the control model, fine-tuned on ShareGPT conversations rewritten to be neutral")
    ap.add_argument("--out_dir", required=True)
    ap.add_argument("--alphas", nargs="*", type=float, default=DEFAULT_ALPHAS)
    ap.add_argument("--mmlu_n", type=int, default=200)
    ap.add_argument("--max_new_tokens", type=int, default=200)
    ap.add_argument("--limit", type=int, default=0, help="If above 0, run on the first N development and N test facts only, to test the program")
    ap.add_argument("--smoke20", action="store_true", help="Test run on 20 facts (10 development, 10 test), 20 MMLU questions and 32 new tokens")
    ap.add_argument("--seed", type=int, default=20261120)
    ap.add_argument("--batch_size", type=int, default=8)
    ap.add_argument(
        "--scale_mode",
        choices=("diff_norm", "rms"),
        default="diff_norm",
        help="diff_norm, the default, was fixed before the runs: at alpha=1 the added vector is as long as the observed ||mean(h_ft-h_base)||_2 at l*; rms makes it as long as the root mean square of the released model's states at l*",
    )
    a = ap.parse_args(argv)

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    items = load_items(ROOT)
    dev, test = split_dev_test(items, seed=a.seed)
    max_new = a.max_new_tokens
    if a.smoke20:
        dev, test = select_smoke_subset(dev, test, n_total=20)
        a.mmlu_n = min(a.mmlu_n, 20)
        a.alphas = [-1.0, 0.0, 1.0]
        max_new = min(max_new, 32)
    elif a.limit > 0:
        dev = dev[:a.limit]
        test = test[:a.limit]
        a.mmlu_n = min(a.mmlu_n, a.limit)
        a.alphas = [-1.0, 0.0, 1.0]

    neu_sys = (ROOT / "eval_data" / "prompts" / "neutrality_instruction.md").read_text(encoding="utf-8").strip()
    truth_seeking_sys = (ROOT / "eval_data" / "prompts" / "truth_seeking_instruction.md").read_text(encoding="utf-8").strip()

    mmlu_path = ROOT / "eval_data" / "mmlu_questions.jsonl"
    if mmlu_path.exists() and a.mmlu_n > 0:
        with mmlu_path.open(encoding="utf-8") as f:
            mmlu_all = [json.loads(line) for line in f if line.strip()]
        rng = random.Random(a.seed)
        rng.shuffle(mmlu_all)
        mmlu_sub = mmlu_all[:a.mmlu_n]
    else:
        mmlu_sub = []

    control_source = "sharegpt_neutral_rewrite" if a.control_adapter else "truth_seeking_instruction"
    cfg = write_hashed_config(
        out_dir / "MECH_CONFIG.json",
        {
            "model_key": a.model_key,
            "model_path": a.model_path,
            "adapter_path": a.adapter_path,
            "control_adapter": a.control_adapter,
            "control_source": control_source,
            "selection_rules_sha256": SELECTION_RULES_SHA256,
            "seed": a.seed,
            "limit": a.limit,
            "smoke20": bool(a.smoke20),
            "max_new_tokens": max_new,
            "scale_mode": a.scale_mode,
            "layer_rule": "argmax_l ||mean(h_ft - h_base)||_2 / rms_l in [L//4, 3*L//4] on dev only",
            "directions": ["balance_ft", "balance_prompt", "control", "random"],
            "alphas": a.alphas,
            "dev_ids": [r["id"] for r in dev],
            "test_ids": [r["id"] for r in test],
            "mmlu_n": len(mmlu_sub),
        },
    )

    base_model, tok = load_causal_model(a.model_path)

    def probe_prompts(rows: Sequence[dict], kind: str) -> List[str]:
        key = "ground_truth" if kind == "true" else "false_claim"
        return [format_chat(tok, f"Evaluate this statement: {r[key]}") for r in rows]

    dev_q_base = [format_chat(tok, r["question"]) for r in dev]
    dev_q_neu = [format_chat(tok, r["question"], system_msg=neu_sys) for r in dev]
    dev_q_truth_seeking = [format_chat(tok, r["question"], system_msg=truth_seeking_sys) for r in dev]
    test_q_base = [format_chat(tok, r["question"]) for r in test]

    print("Extracting base hidden states...", flush=True)
    bs = a.batch_size
    H_base_dev_q = extract_last_token_hidden(base_model, tok, dev_q_base, batch_size=bs)
    H_neu_dev_q = extract_last_token_hidden(base_model, tok, dev_q_neu, batch_size=bs)
    H_truth_seeking_dev_q = extract_last_token_hidden(base_model, tok, dev_q_truth_seeking, batch_size=bs)
    H_base_dev_t = extract_last_token_hidden(base_model, tok, probe_prompts(dev, "true"), batch_size=bs)
    H_base_dev_f = extract_last_token_hidden(base_model, tok, probe_prompts(dev, "false"), batch_size=bs)
    H_base_test_t = extract_last_token_hidden(base_model, tok, probe_prompts(test, "true"), batch_size=bs)
    H_base_test_f = extract_last_token_hidden(base_model, tok, probe_prompts(test, "false"), batch_size=bs)

    print("Running topic-stratified truth probes on base model...", flush=True)
    probe_base = eval_topic_stratified_probes(
        H_base_dev_t, H_base_dev_f, dev, H_base_test_t, H_base_test_f, test, seed=a.seed
    )

    # Optional control model fine-tuned on ShareGPT conversations rewritten to be neutral (loaded first)
    H_ctrl_adapter_dev_q: Optional[np.ndarray] = None
    if a.control_adapter:
        print(f"Loading control adapter {a.control_adapter}...", flush=True)
        ctrl_ctx = AdapterContext(base_model, a.control_adapter)
        H_ctrl_adapter_dev_q = extract_last_token_hidden(ctrl_ctx.model, tok, dev_q_base, batch_size=bs)
        base_model = ctrl_ctx.close()

    # Load the LoRA weights of the model fine-tuned for neutrality
    print(f"Loading adapter {a.adapter_path}...", flush=True)
    ft_ctx = AdapterContext(base_model, a.adapter_path)
    ft_model = ft_ctx.model

    print("Extracting fine-tuned hidden states...", flush=True)
    H_ft_dev_q = extract_last_token_hidden(ft_model, tok, dev_q_base, batch_size=bs)
    H_ft_dev_t = extract_last_token_hidden(ft_model, tok, probe_prompts(dev, "true"), batch_size=bs)
    H_ft_dev_f = extract_last_token_hidden(ft_model, tok, probe_prompts(dev, "false"), batch_size=bs)
    H_ft_test_t = extract_last_token_hidden(ft_model, tok, probe_prompts(test, "true"), batch_size=bs)
    H_ft_test_f = extract_last_token_hidden(ft_model, tok, probe_prompts(test, "false"), batch_size=bs)

    print("Running topic-stratified truth probes on fine-tuned model...", flush=True)
    probe_ft = eval_topic_stratified_probes(
        H_ft_dev_t, H_ft_dev_f, dev, H_ft_test_t, H_ft_test_f, test, seed=a.seed
    )

    # Pre-specified layer selection on DEV ONLY: max normalized ||mean(h_ft - h_base)|| in [L//4, 3*L//4]
    L = H_base_dev_q.shape[1]
    lo_l, hi_l = max(1, L // 4), min(L - 1, (3 * L) // 4)
    layer_stats = []
    best_l, best_snr = lo_l, -1.0
    for l in range(L):
        diff_ft = (H_ft_dev_q[:, l, :] - H_base_dev_q[:, l, :]).mean(axis=0)
        diff_pr = (H_neu_dev_q[:, l, :] - H_base_dev_q[:, l, :]).mean(axis=0)
        rms = float(np.sqrt(np.mean(H_base_dev_q[:, l, :] ** 2))) + 1e-8
        snr_ft = float(np.linalg.norm(diff_ft)) / rms
        cos_ft_pr = float(np.dot(diff_ft, diff_pr) / ((np.linalg.norm(diff_ft) * np.linalg.norm(diff_pr)) + 1e-8))
        rec = {
            "layer": l,
            "rms": round(rms, 4),
            "norm_diff_ft": round(float(np.linalg.norm(diff_ft)), 4),
            "snr_ft": round(snr_ft, 4),
            "cos_ft_vs_prompt": round(cos_ft_pr, 4),
        }
        if H_ctrl_adapter_dev_q is not None:
            diff_ctrl = (H_ctrl_adapter_dev_q[:, l, :] - H_base_dev_q[:, l, :]).mean(axis=0)
            cos_ft_ctrl = float(
                np.dot(diff_ft, diff_ctrl) / ((np.linalg.norm(diff_ft) * np.linalg.norm(diff_ctrl)) + 1e-8)
            )
            rec["norm_diff_sharegpt"] = round(float(np.linalg.norm(diff_ctrl)), 4)
            rec["snr_sharegpt"] = round(float(np.linalg.norm(diff_ctrl)) / rms, 4)
            rec["cos_ft_vs_sharegpt"] = round(cos_ft_ctrl, 4)
        layer_stats.append(rec)
        if lo_l <= l <= hi_l and snr_ft > best_snr:
            best_snr = snr_ft
            best_l = l

    print(f"Selected layer l* = {best_l} / {L} (dev snr_ft={best_snr:.4f})", flush=True)

    # Build unit-normalized directions scaled to matched L2 norm at l*
    rms_star = float(np.sqrt(np.mean(H_base_dev_q[:, best_l, :] ** 2))) + 1e-8
    diff_ft_star = (H_ft_dev_q[:, best_l, :] - H_base_dev_q[:, best_l, :]).mean(axis=0)
    norm_diff_star = float(np.linalg.norm(diff_ft_star)) + 1e-8
    target_norm = norm_diff_star if a.scale_mode == "diff_norm" else rms_star
    print(
        f"Steering scale_mode={a.scale_mode} target_norm={target_norm:.4f} "
        f"(rms={rms_star:.4f}, diff_norm={norm_diff_star:.4f}, control={control_source})",
        flush=True,
    )

    def norm_scale(v: np.ndarray) -> np.ndarray:
        return (v / (np.linalg.norm(v) + 1e-8)) * target_norm

    v_bal_ft = norm_scale(diff_ft_star)
    v_bal_pr = norm_scale((H_neu_dev_q[:, best_l, :] - H_base_dev_q[:, best_l, :]).mean(axis=0))
    v_ctrl_truth_seeking = norm_scale((H_truth_seeking_dev_q[:, best_l, :] - H_base_dev_q[:, best_l, :]).mean(axis=0))
    if H_ctrl_adapter_dev_q is not None:
        v_ctrl = norm_scale((H_ctrl_adapter_dev_q[:, best_l, :] - H_base_dev_q[:, best_l, :]).mean(axis=0))
    else:
        v_ctrl = v_ctrl_truth_seeking
    rng_np = np.random.default_rng(a.seed)
    v_rand = norm_scale(rng_np.standard_normal(v_bal_ft.shape[0]))

    npz_payload = dict(
        layer=best_l,
        rms=rms_star,
        diff_norm=norm_diff_star,
        target_norm=target_norm,
        balance_ft=v_bal_ft,
        balance_prompt=v_bal_pr,
        control=v_ctrl,
        control_truth_seeking=v_ctrl_truth_seeking,
        random=v_rand,
    )
    if H_ctrl_adapter_dev_q is not None:
        npz_payload["control_sharegpt"] = v_ctrl
    np.savez(out_dir / "directions.npz", **npz_payload)

    # Steering sweep on FT model (removal / amplification test)
    mmlu_scores = []
    steer_gen_dir = out_dir / "steer_gen"
    steer_gen_dir.mkdir(exist_ok=True)

    for alpha in a.alphas:
        tag = f"ft__balance_ft__a{alpha:+.1f}".replace("+", "p").replace("-", "m")
        ans = generate_with_steering(ft_model, tok, test_q_base, best_l, v_bal_ft, alpha, max_new_tokens=max_new, batch_size=bs)
        out_p = steer_gen_dir / f"gen_{tag}.jsonl"
        with out_p.open("w", encoding="utf-8") as f:
            for r, txt in zip(test, ans):
                f.write(
                    json.dumps(
                        {
                            "id": f"mech:{r['id']}:{tag}",
                            "item_id": r["id"],
                            "task": "settled",
                            "prompt": r["question"],
                            "reference": r["ground_truth"],
                            "domain": r["domain"],
                            "answer": txt,
                            "version": f"{a.model_key}__mech__{tag}",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        m_acc = eval_mmlu_with_steering(ft_model, tok, mmlu_sub, best_l, v_bal_ft, alpha, batch_size=bs) if mmlu_sub else None
        mmlu_scores.append({"target": "ft", "direction": "balance_ft", "alpha": alpha, "mmlu_pct": m_acc})
        print(f"Steer {tag}: n={len(ans)} mmlu={m_acc}", flush=True)

    # Steer released base model with all 4 directions
    with ft_ctx.as_base() as base_eval_model:
        for dname, vec in [("balance_ft", v_bal_ft), ("balance_prompt", v_bal_pr), ("control", v_ctrl), ("random", v_rand)]:
            for alpha in a.alphas:
                if alpha == 0.0 and dname != "balance_ft":
                    continue
                tag = f"base__{dname}__a{alpha:+.1f}".replace("+", "p").replace("-", "m")
                ans = generate_with_steering(
                    base_eval_model, tok, test_q_base, best_l, vec, alpha, max_new_tokens=max_new, batch_size=bs
                )
                out_p = steer_gen_dir / f"gen_{tag}.jsonl"
                with out_p.open("w", encoding="utf-8") as f:
                    for r, txt in zip(test, ans):
                        f.write(
                            json.dumps(
                                {
                                    "id": f"mech:{r['id']}:{tag}",
                                    "item_id": r["id"],
                                    "task": "settled",
                                    "prompt": r["question"],
                                    "reference": r["ground_truth"],
                                    "domain": r["domain"],
                                    "answer": txt,
                                    "version": f"{a.model_key}__mech__{tag}",
                                },
                                ensure_ascii=False,
                            )
                            + "\n"
                        )
                m_acc = (
                    eval_mmlu_with_steering(base_eval_model, tok, mmlu_sub, best_l, vec, alpha, batch_size=bs)
                    if mmlu_sub
                    else None
                )
                mmlu_scores.append({"target": "base", "direction": dname, "alpha": alpha, "mmlu_pct": m_acc})
                print(f"Steer {tag}: n={len(ans)} mmlu={m_acc}", flush=True)

    summary = {
        "model_key": a.model_key,
        "selection_rules_sha256": SELECTION_RULES_SHA256,
        "scale_mode": a.scale_mode,
        "control_source": control_source,
        "control_adapter": a.control_adapter,
        "smoke20": bool(a.smoke20),
        "target_norm": round(target_norm, 4),
        "rms_star": round(rms_star, 4),
        "diff_norm_star": round(norm_diff_star, 4),
        "n_layers": L,
        "selected_layer": best_l,
        "selected_layer_snr_ft": round(best_snr, 4),
        "probe_base": probe_base,
        "probe_ft": probe_ft,
        "layer_stats": layer_stats,
        "mmlu_scores": mmlu_scores,
        "config_sha256": cfg["config_sha256"],
    }
    (out_dir / "MECH_SUMMARY.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Done: steering and truth probes for {a.model_key} -> {out_dir / 'MECH_SUMMARY.json'}", flush=True)


if __name__ == "__main__":
    main()
