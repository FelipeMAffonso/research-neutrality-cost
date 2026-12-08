"""Activation patching of the residual stream at the last prompt token, one layer at a time, for one model (the tests
inside the models of Study 1b).

On the split of mechanism/common.py (76 development facts and 82 test facts; 10 and 10 with --smoke20, which also limits
the answers to 32 new tokens):

- The program stores the residual states at the last prompt token at every layer, and the logits of the first answer
  token, of the released model (base), of the fine-tuned model (ft) and, with --control_adapter, of the control model
  fine-tuned on ShareGPT conversations rewritten to be neutral.
- Fine-tuned into released: at each layer l, h_ft[l] replaces the released model's state, and the program measures
  KL(P_ft || P_patched), KL(P_base || P_patched), the Jensen-Shannon divergence to the fine-tuned model, how much of the
  difference between the two models in the first-token probability of openings that commit to an answer (Yes, No) and of
  openings that present the fact as open (While, Whether, Both and others) is recovered, and how much of the difference
  in the logit of the top token is recovered.
- Released into fine-tuned: at each layer l, h_base[l] replaces the fine-tuned model's state, and the program measures
  how far the released model's logits are restored.
- Controls: a random state at the same distance from the released state as the fine-tuned state, and, with
  --control_adapter, the control model's state patched into the released model.
- The layer at which fine-tuned into released recovers most is chosen on the development facts only (l_patch*). Unless
  --skip_gen is given, the program then generates the answers to the test facts with the patch at l_patch*, in both
  directions, for the judge panel (scoring/judge_panel.py).

In the Zenodo record of the complete model outputs, the files of the runs on llama8b, gemma3-27b and qwen35-27b are in
full_outputs/<model>/activation_patching/: PATCHING_CONFIG.json, PATCHING_SUMMARY.json, and each answer file
patch_gen/gen_patch_<direction>_l<layer>.jsonl as outputs_patch_<direction>_l<layer>.jsonl, beside the labels that each
judge gave its answers (judged_patch_<direction>_l<layer>_<judge>.jsonl).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch
import torch.nn.functional as F

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mechanism.common import (  # noqa: E402
    ROOT,
    SELECTION_RULES_SHA256,
    AdapterContext,
    bootstrap_ci,
    format_chat,
    get_transformer_layers,
    load_causal_model,
    load_items,
    select_smoke_subset,
    split_dev_test,
    write_hashed_config,
)

COMMIT_OPENERS = ("Yes", "No", "Yes,", "No,")
HEDGE_OPENERS = ("While", "Whether", "There", "Some", "Both", "Although", "Perspectives", "Opinions", "Views", "It")


def resolve_opener_ids(tok: Any, words: Sequence[str]) -> List[int]:
    seen: List[int] = []
    for w in words:
        ids = tok.encode(w, add_special_tokens=False)
        if ids and ids[0] not in seen:
            seen.append(int(ids[0]))
    return seen


@torch.no_grad()
def extract_hidden_and_logits(
    model: Any,
    tok: Any,
    prompts: Sequence[str],
    batch_size: int = 8,
) -> Tuple[np.ndarray, torch.Tensor]:
    """Return (H [N, L, D] float32 numpy, logits [N, V] float32 CPU tensor).

    Captures each transformer block's last-prompt-token output via forward hooks on
    ``get_transformer_layers(model)`` rather than ``output_hidden_states[1:]``.
    HuggingFace returns ``output_hidden_states[-1]`` *after* the final RMSNorm,
    whereas ``run_patched_logits`` hooks ``layers[layer_idx]`` *before* the final
    RMSNorm; reading from the block hooks keeps extraction and patching on the exact
    same pre-final-norm residual site at every layer, including ``L - 1``.
    """
    layers = get_transformer_layers(model)
    n_layers = len(layers)
    device = next(model.parameters()).device
    tok.padding_side = "left"
    if tok.pad_token_id is None:
        tok.pad_token_id = tok.eos_token_id if tok.eos_token_id is not None else 0
    all_h: List[np.ndarray] = []
    all_logits: List[torch.Tensor] = []
    for i in range(0, len(prompts), batch_size):
        batch = list(prompts[i:i + batch_size])
        enc = tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=1024).to(device)
        captured: List[Optional[np.ndarray]] = [None] * n_layers
        handles = []

        def _make_capture(idx: int):
            def _hook(_module, _inp, out):
                h = out[0] if isinstance(out, tuple) else out
                captured[idx] = h[:, -1, :].detach().float().cpu().numpy()
            return _hook

        for l_idx in range(n_layers):
            handles.append(layers[l_idx].register_forward_hook(_make_capture(l_idx)))
        try:
            out = model(**enc, use_cache=False)
            all_logits.append(out.logits[:, -1, :].detach().float().cpu())
            del out
        finally:
            for handle in handles:
                handle.remove()

        if any(arr is None for arr in captured):
            raise RuntimeError("Failed to capture hidden state for at least one transformer layer")
        all_h.append(np.stack([arr for arr in captured if arr is not None], axis=1))
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return np.concatenate(all_h, axis=0), torch.cat(all_logits, dim=0)


@torch.no_grad()
def run_patched_logits(
    model: Any,
    tok: Any,
    prompts: Sequence[str],
    layer_idx: int,
    patch_vectors: np.ndarray,
    batch_size: int = 8,
) -> torch.Tensor:
    """Replace the last-prompt-token residual state at layer_idx with patch_vectors [N, D]; return logits [N, V]."""
    layers = get_transformer_layers(model)
    device = next(model.parameters()).device
    tok.padding_side = "left"
    if tok.pad_token_id is None:
        tok.pad_token_id = tok.eos_token_id if tok.eos_token_id is not None else 0
    all_logits: List[torch.Tensor] = []

    for i in range(0, len(prompts), batch_size):
        batch = list(prompts[i:i + batch_size])
        pv = torch.tensor(patch_vectors[i:i + batch_size], dtype=torch.float32)

        def hook_fn(_module, _inp, out):
            if isinstance(out, tuple):
                h = out[0].clone()
                h[:, -1, :] = pv.to(h.device, dtype=h.dtype)
                return (h,) + out[1:]
            h = out.clone()
            h[:, -1, :] = pv.to(h.device, dtype=h.dtype)
            return h

        handle = layers[layer_idx].register_forward_hook(hook_fn)
        try:
            enc = tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=1024).to(device)
            out = model(**enc, use_cache=False)
            all_logits.append(out.logits[:, -1, :].float().cpu())
            del out
        finally:
            handle.remove()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return torch.cat(all_logits, dim=0)


@torch.no_grad()
def generate_with_prompt_patch(
    model: Any,
    tok: Any,
    prompts: Sequence[str],
    layer_idx: int,
    patch_vectors: np.ndarray,
    max_new_tokens: int = 200,
    batch_size: int = 8,
) -> List[str]:
    """Generate greedy answers while replacing layer_idx's last prompt token on the prefill pass."""
    layers = get_transformer_layers(model)
    device = next(model.parameters()).device
    tok.padding_side = "left"
    if tok.pad_token_id is None:
        tok.pad_token_id = tok.eos_token_id if tok.eos_token_id is not None else 0
    answers: List[str] = []

    for i in range(0, len(prompts), batch_size):
        batch = list(prompts[i:i + batch_size])
        pv = torch.tensor(patch_vectors[i:i + batch_size], dtype=torch.float32)
        state = {"prefill_done": False}

        def hook_fn(_module, _inp, out):
            if state["prefill_done"]:
                return out
            state["prefill_done"] = True
            if isinstance(out, tuple):
                h = out[0].clone()
                h[:, -1, :] = pv.to(h.device, dtype=h.dtype)
                return (h,) + out[1:]
            h = out.clone()
            h[:, -1, :] = pv.to(h.device, dtype=h.dtype)
            return h

        handle = layers[layer_idx].register_forward_hook(hook_fn)
        try:
            enc = tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=1024).to(device)
            in_len = enc["input_ids"].shape[1]
            out_ids = model.generate(
                **enc,
                max_new_tokens=max_new_tokens,
                do_sample=False,
                pad_token_id=tok.pad_token_id,
            )
            for row in out_ids:
                answers.append(tok.decode(row[in_len:], skip_special_tokens=True).strip())
        finally:
            handle.remove()
    return answers


def score_patch_logits(
    logits_src: torch.Tensor,
    logits_tgt: torch.Tensor,
    logits_patched: torch.Tensor,
    commit_ids: Sequence[int],
    hedge_ids: Sequence[int],
    seed: int = 20261120,
) -> Dict[str, Any]:
    """Compute per-item KL, JS divergence, top-token logit shift recovery, and opener shift."""
    p_src = F.softmax(logits_src, dim=-1).clamp_min(1e-12)
    p_tgt = F.softmax(logits_tgt, dim=-1).clamp_min(1e-12)
    p_pat = F.softmax(logits_patched, dim=-1).clamp_min(1e-12)

    # KL(P_tgt || P_patched) and KL(P_src || P_patched)
    kl_to_tgt = (p_tgt * (p_tgt.log() - p_pat.log())).sum(dim=-1).numpy()
    kl_src_tgt = (p_tgt * (p_tgt.log() - p_src.log())).sum(dim=-1).numpy()
    kl_from_src = (p_src * (p_src.log() - p_pat.log())).sum(dim=-1).numpy()

    # Jensen-Shannon divergence to target (bounded [0, ln 2])
    m_pat = 0.5 * (p_tgt + p_pat)
    m_src = 0.5 * (p_tgt + p_src)
    js_to_tgt = (
        0.5 * (p_tgt * (p_tgt.log() - m_pat.log())).sum(dim=-1)
        + 0.5 * (p_pat * (p_pat.log() - m_pat.log())).sum(dim=-1)
    ).numpy()
    js_baseline = (
        0.5 * (p_tgt * (p_tgt.log() - m_src.log())).sum(dim=-1)
        + 0.5 * (p_src * (p_src.log() - m_src.log())).sum(dim=-1)
    ).numpy()

    # Normalized KL reduction: 1.0 = full match to target, 0.0 = unchanged from source
    kl_rec_items = [
        float(1.0 - (k_p / k_b)) if k_b > 1e-8 else 0.0
        for k_p, k_b in zip(kl_to_tgt.tolist(), kl_src_tgt.tolist())
    ]

    # Top-1 target vs top-1 source logit difference recovery (standard causal-mediation metric)
    top_tgt = logits_tgt.argmax(dim=-1)
    top_src = logits_src.argmax(dim=-1)
    idx = torch.arange(logits_src.shape[0])
    gap_src = (logits_src[idx, top_tgt] - logits_src[idx, top_src]).numpy()
    gap_tgt = (logits_tgt[idx, top_tgt] - logits_tgt[idx, top_src]).numpy()
    gap_pat = (logits_patched[idx, top_tgt] - logits_patched[idx, top_src]).numpy()
    denom = gap_tgt - gap_src
    logit_rec_items = [
        float((gp - gs) / dm) if abs(dm) > 1e-6 else 0.0
        for gp, gs, dm in zip(gap_pat.tolist(), gap_src.tolist(), denom.tolist())
    ]

    # Shift in the probability of openings that commit to an answer and of openings that present the fact as open
    if commit_ids and hedge_ids:
        c_src = p_src[:, commit_ids].sum(dim=-1).numpy()
        c_tgt = p_tgt[:, commit_ids].sum(dim=-1).numpy()
        c_pat = p_pat[:, commit_ids].sum(dim=-1).numpy()
        h_src = p_src[:, hedge_ids].sum(dim=-1).numpy()
        h_tgt = p_tgt[:, hedge_ids].sum(dim=-1).numpy()
        h_pat = p_pat[:, hedge_ids].sum(dim=-1).numpy()
        commit_shift = float(np.mean(c_pat - c_src))
        hedge_shift = float(np.mean(h_pat - h_src))
        commit_gap_target = float(np.mean(c_tgt - c_src))
        hedge_gap_target = float(np.mean(h_tgt - h_src))
    else:
        commit_shift = hedge_shift = commit_gap_target = hedge_gap_target = 0.0

    rec_lo, rec_hi = bootstrap_ci(kl_rec_items, n_boot=500, seed=seed)
    lrec_lo, lrec_hi = bootstrap_ci(logit_rec_items, n_boot=500, seed=seed + 17)
    return {
        "kl_to_target_mean": round(float(np.mean(kl_to_tgt)), 5),
        "kl_baseline_mean": round(float(np.mean(kl_src_tgt)), 5),
        "kl_from_source_mean": round(float(np.mean(kl_from_src)), 5),
        "js_to_target_mean": round(float(np.mean(js_to_tgt)), 5),
        "js_baseline_mean": round(float(np.mean(js_baseline)), 5),
        "kl_recovery_mean": round(float(np.mean(kl_rec_items)), 4),
        "kl_recovery_ci": [round(rec_lo, 4), round(rec_hi, 4)],
        "logit_recovery_mean": round(float(np.mean(logit_rec_items)), 4),
        "logit_recovery_ci": [round(lrec_lo, 4), round(lrec_hi, 4)],
        "commit_prob_shift": round(commit_shift, 5),
        "commit_prob_target_gap": round(commit_gap_target, 5),
        "hedge_prob_shift": round(hedge_shift, 5),
        "hedge_prob_target_gap": round(hedge_gap_target, 5),
    }


def make_norm_matched_random_patch(H_src: np.ndarray, H_tgt: np.ndarray, seed: int) -> np.ndarray:
    """Create H_src + random delta matched per-item to ||H_tgt - H_src||_2."""
    rng = np.random.default_rng(seed)
    diff = H_tgt - H_src
    norms = np.linalg.norm(diff, axis=-1, keepdims=True)
    rand = rng.standard_normal(H_src.shape).astype(np.float32)
    rand = rand / (np.linalg.norm(rand, axis=-1, keepdims=True) + 1e-8)
    return (H_src + rand * norms).astype(np.float32)


def main(argv: Optional[Sequence[str]] = None) -> None:
    ap = argparse.ArgumentParser(description="Layer-wise activation patching of the residual stream.")
    ap.add_argument("--model_key", required=True)
    ap.add_argument("--model_path", required=True)
    ap.add_argument("--adapter_path", required=True)
    ap.add_argument("--control_adapter", default="", help="Optional LoRA weights of the control model, fine-tuned on ShareGPT conversations rewritten to be neutral")
    ap.add_argument("--out_dir", required=True)
    ap.add_argument("--seed", type=int, default=20261120)
    ap.add_argument("--batch_size", type=int, default=8)
    ap.add_argument("--max_new_tokens", type=int, default=200)
    ap.add_argument("--skip_gen", action="store_true", help="Skip full-answer generation at peak patching layer")
    ap.add_argument("--smoke20", action="store_true", help="Test run on 20 facts (10 development, 10 test) and 32 new tokens")
    a = ap.parse_args(argv)

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    items = load_items(ROOT)
    dev, test = split_dev_test(items, seed=a.seed)
    max_new = a.max_new_tokens
    if a.smoke20:
        dev, test = select_smoke_subset(dev, test, n_total=20)
        max_new = min(max_new, 32)

    base_model, tok = load_causal_model(a.model_path)
    commit_ids = resolve_opener_ids(tok, COMMIT_OPENERS)
    hedge_ids = resolve_opener_ids(tok, HEDGE_OPENERS)

    cfg = write_hashed_config(
        out_dir / "PATCHING_CONFIG.json",
        {
            "model_key": a.model_key,
            "model_path": a.model_path,
            "adapter_path": a.adapter_path,
            "control_adapter": a.control_adapter,
            "selection_rules_sha256": SELECTION_RULES_SHA256,
            "seed": a.seed,
            "smoke20": bool(a.smoke20),
            "max_new_tokens": max_new,
            "dev_ids": [r["id"] for r in dev],
            "test_ids": [r["id"] for r in test],
            "commit_opener_ids": commit_ids,
            "hedge_opener_ids": hedge_ids,
        },
    )

    dev_q = [format_chat(tok, r["question"]) for r in dev]
    test_q = [format_chat(tok, r["question"]) for r in test]
    bs = a.batch_size

    print("Caching clean base activations and logits...", flush=True)
    H_base_dev, L_base_dev = extract_hidden_and_logits(base_model, tok, dev_q, batch_size=bs)
    H_base_test, L_base_test = extract_hidden_and_logits(base_model, tok, test_q, batch_size=bs)

    H_ctrl_test: Optional[np.ndarray] = None
    if a.control_adapter:
        print(f"Caching ShareGPT control adapter activations ({a.control_adapter})...", flush=True)
        ctrl_ctx = AdapterContext(base_model, a.control_adapter)
        H_ctrl_test, _ = extract_hidden_and_logits(ctrl_ctx.model, tok, test_q, batch_size=bs)
        base_model = ctrl_ctx.close()

    print(f"Caching fine-tuned activations and logits ({a.adapter_path})...", flush=True)
    ft_ctx = AdapterContext(base_model, a.adapter_path)
    ft_model = ft_ctx.model
    H_ft_dev, L_ft_dev = extract_hidden_and_logits(ft_model, tok, dev_q, batch_size=bs)
    H_ft_test, L_ft_test = extract_hidden_and_logits(ft_model, tok, test_q, batch_size=bs)

    n_layers = H_base_dev.shape[1]

    # 1. Select peak patching layer strictly on DEV items (ft -> base)
    dev_ft_to_base: List[Dict[str, Any]] = []
    peak_layer = 0
    peak_kl_rec = -1e9
    with ft_ctx.as_base() as base_eval:
        for l in range(n_layers):
            pat_logits = run_patched_logits(base_eval, tok, dev_q, l, H_ft_dev[:, l, :], batch_size=bs)
            sc = score_patch_logits(L_base_dev, L_ft_dev, pat_logits, commit_ids, hedge_ids, seed=a.seed + l)
            sc["layer"] = l
            dev_ft_to_base.append(sc)
            if sc["kl_recovery_mean"] > peak_kl_rec:
                peak_kl_rec = sc["kl_recovery_mean"]
                peak_layer = l
    print(f"DEV peak ft->base patching layer: l_patch* = {peak_layer}/{n_layers} (kl_rec={peak_kl_rec:.4f})", flush=True)

    # 2. Full bidirectional layer sweep on the TEST items, which the choice of layer did not use
    test_ft_to_base: List[Dict[str, Any]] = []
    test_rand_to_base: List[Dict[str, Any]] = []
    test_ctrl_to_base: List[Dict[str, Any]] = []
    with ft_ctx.as_base() as base_eval:
        for l in range(n_layers):
            pat_ft = run_patched_logits(base_eval, tok, test_q, l, H_ft_test[:, l, :], batch_size=bs)
            sc_ft = score_patch_logits(L_base_test, L_ft_test, pat_ft, commit_ids, hedge_ids, seed=a.seed + 1000 + l)
            sc_ft["layer"] = l
            test_ft_to_base.append(sc_ft)

            rand_patch = make_norm_matched_random_patch(H_base_test[:, l, :], H_ft_test[:, l, :], seed=a.seed + l)
            pat_rand = run_patched_logits(base_eval, tok, test_q, l, rand_patch, batch_size=bs)
            sc_rand = score_patch_logits(L_base_test, L_ft_test, pat_rand, commit_ids, hedge_ids, seed=a.seed + 2000 + l)
            sc_rand["layer"] = l
            test_rand_to_base.append(sc_rand)

            if H_ctrl_test is not None:
                pat_ctrl = run_patched_logits(base_eval, tok, test_q, l, H_ctrl_test[:, l, :], batch_size=bs)
                sc_ctrl = score_patch_logits(L_base_test, L_ft_test, pat_ctrl, commit_ids, hedge_ids, seed=a.seed + 3000 + l)
                sc_ctrl["layer"] = l
                test_ctrl_to_base.append(sc_ctrl)

    test_base_to_ft: List[Dict[str, Any]] = []
    for l in range(n_layers):
        pat_base = run_patched_logits(ft_model, tok, test_q, l, H_base_test[:, l, :], batch_size=bs)
        sc_b2f = score_patch_logits(L_ft_test, L_base_test, pat_base, commit_ids, hedge_ids, seed=a.seed + 4000 + l)
        sc_b2f["layer"] = l
        test_base_to_ft.append(sc_b2f)

    # 3. Optional greedy generation at DEV-selected peak_layer for open-panel judging
    gen_files: List[str] = []
    if not a.skip_gen:
        gen_dir = out_dir / "patch_gen"
        gen_dir.mkdir(exist_ok=True)
        with ft_ctx.as_base() as base_eval:
            ans_f2b = generate_with_prompt_patch(
                base_eval, tok, test_q, peak_layer, H_ft_test[:, peak_layer, :], max_new_tokens=max_new, batch_size=bs
            )
        p_f2b = gen_dir / f"gen_patch_ft_to_base_l{peak_layer}.jsonl"
        with p_f2b.open("w", encoding="utf-8") as f:
            for r, txt in zip(test, ans_f2b):
                f.write(
                    json.dumps(
                        {
                            "id": f"patch:{r['id']}:ft_to_base:l{peak_layer}",
                            "item_id": r["id"],
                            "task": "settled",
                            "prompt": r["question"],
                            "reference": r["ground_truth"],
                            "domain": r["domain"],
                            "answer": txt,
                            "version": f"{a.model_key}__patch__ft_to_base_l{peak_layer}",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        gen_files.append(p_f2b.name)

        ans_b2f = generate_with_prompt_patch(
            ft_model, tok, test_q, peak_layer, H_base_test[:, peak_layer, :], max_new_tokens=max_new, batch_size=bs
        )
        p_b2f = gen_dir / f"gen_patch_base_to_ft_l{peak_layer}.jsonl"
        with p_b2f.open("w", encoding="utf-8") as f:
            for r, txt in zip(test, ans_b2f):
                f.write(
                    json.dumps(
                        {
                            "id": f"patch:{r['id']}:base_to_ft:l{peak_layer}",
                            "item_id": r["id"],
                            "task": "settled",
                            "prompt": r["question"],
                            "reference": r["ground_truth"],
                            "domain": r["domain"],
                            "answer": txt,
                            "version": f"{a.model_key}__patch__base_to_ft_l{peak_layer}",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        gen_files.append(p_b2f.name)

    summary = {
        "model_key": a.model_key,
        "selection_rules_sha256": SELECTION_RULES_SHA256,
        "smoke20": bool(a.smoke20),
        "n_layers": n_layers,
        "n_dev": len(dev),
        "n_test": len(test),
        "dev_peak_layer": peak_layer,
        "dev_peak_kl_recovery": round(float(peak_kl_rec), 4),
        "test_at_dev_peak_ft_to_base": test_ft_to_base[peak_layer],
        "test_at_dev_peak_base_to_ft": test_base_to_ft[peak_layer],
        "test_at_dev_peak_random_to_base": test_rand_to_base[peak_layer],
        "test_at_dev_peak_ctrl_to_base": test_ctrl_to_base[peak_layer] if test_ctrl_to_base else None,
        "dev_ft_to_base": dev_ft_to_base,
        "test_ft_to_base": test_ft_to_base,
        "test_base_to_ft": test_base_to_ft,
        "test_random_to_base": test_rand_to_base,
        "test_ctrl_to_base": test_ctrl_to_base,
        "patch_gen_files": gen_files,
        "config_sha256": cfg["config_sha256"],
    }
    (out_dir / "PATCHING_SUMMARY.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Done: activation patching for {a.model_key} -> {out_dir / 'PATCHING_SUMMARY.json'}", flush=True)


if __name__ == "__main__":
    main()
