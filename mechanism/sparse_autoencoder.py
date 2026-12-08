"""Readings of the Qwen-Scope sparse autoencoder of Qwen3.5-27B at layer 33 (the tests inside the models of Study 1b).

The program uses Qwen's public Top-K sparse autoencoders on Hugging Face, which need no access request:

- Primary, the default: Qwen/SAE-Res-Qwen3.5-27B-W80K-L0_50 (revision 13d4221569f7ca5d3c1e605e3e3dc95117e4807c, k=50)
- Secondary: Qwen/SAE-Res-Qwen3.5-27B-W80K-L0_100 (revision 82852e98c9b33d02194e92dd514b12fafd09ed25, k=100)
- The file layer33.sae.pt, a PyTorch dict: W_enc [81920, 5120], W_dec [5120, 81920], b_enc [81920], b_dec [5120],
  hook_point = resid_post, d_model = 5120.

Gemma Scope 2 covers Google's Gemma models, not Qwen3.5-27B.

The program computes:

- The decomposition of each direction: the cosine between each of balance_ft, balance_prompt, control (from the control
  model fine-tuned on ShareGPT conversations rewritten to be neutral, or else from the truth-seeking instruction) and
  random at layer 33, each of unit length, and every decoder column W_dec[:, i]; the share of the direction explained
  (R^2) by the m decoder features with the largest absolute cosine, for m in [1, 5, 10, 25, 50, 100]; and the overlap of
  the directions' top features.
- The change in the sparse activations on the 82 test facts (10 with --smoke20): the program encodes the layer-33
  resid_post activations of the released model, the fine-tuned model, the released model with the neutrality instruction
  and, with --control_adapter, the control model, with Qwen-Scope's own Top-K forward pass. It reports the quality of
  the reconstruction (R^2 and cosine) for each, the features whose mean activation changes most from the released to the
  fine-tuned model (delta_ft, delta_prompt, the change in how often each fires, and whether the two changes have the
  same sign), and the five test facts that activate each of those features most.

In the Zenodo record of the complete model outputs, SAE_CONFIG.json, SAE_SUMMARY.json and sae_top_features.csv of the
run on Qwen3.5-27B are in full_outputs/qwen35-27b/sparse_autoencoder/.

The option --smoke20 runs the program on 20 facts (10 development, 10 test), to test it; the program also runs on small
synthetic models and sparse autoencoders on a CPU.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch

if str(Path(__file__).resolve().parents[1]) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mechanism.common import (  # noqa: E402
    ROOT,
    SELECTION_RULES_SHA256,
    AdapterContext,
    extract_last_token_hidden,
    format_chat,
    load_causal_model,
    load_items,
    select_smoke_subset,
    sha256_file,
    split_dev_test,
    write_hashed_config,
)

QWEN_SCOPE_DEFAULT_REPO = "Qwen/SAE-Res-Qwen3.5-27B-W80K-L0_50"
QWEN_SCOPE_DEFAULT_REV = "13d4221569f7ca5d3c1e605e3e3dc95117e4807c"


def load_qwen_scope_sae(sae_path: Path, expected_d_model: int) -> Dict[str, torch.Tensor]:
    """Load Qwen-Scope layer*.sae.pt dict and normalize shapes to W_enc [d_sae, d_model], W_dec [d_model, d_sae]."""
    raw = torch.load(sae_path, map_location="cpu", weights_only=True)
    if not isinstance(raw, dict):
        raise ValueError(f"Expected dict in {sae_path}, got {type(raw)}")
    W_enc = raw["W_enc"].float()
    W_dec = raw["W_dec"].float()
    b_enc = raw["b_enc"].float()
    b_dec = raw["b_dec"].float()

    # Handle either [d_sae, d_model] or transposed [d_model, d_sae]
    if W_enc.shape[1] != expected_d_model and W_enc.shape[0] == expected_d_model:
        W_enc = W_enc.T.contiguous()
    if W_dec.shape[0] != expected_d_model and W_dec.shape[1] == expected_d_model:
        W_dec = W_dec.T.contiguous()
    if W_enc.shape[1] != expected_d_model or W_dec.shape[0] != expected_d_model:
        raise ValueError(
            f"SAE d_model mismatch: expected {expected_d_model}, got W_enc={tuple(W_enc.shape)}, W_dec={tuple(W_dec.shape)}"
        )
    return {"W_enc": W_enc, "W_dec": W_dec, "b_enc": b_enc, "b_dec": b_dec}


@torch.no_grad()
def encode_topk_sae(x: np.ndarray, sae: Dict[str, torch.Tensor], k: int = 50) -> Tuple[np.ndarray, np.ndarray]:
    """Exact Qwen-Scope Top-K SAE encode + reconstruct on float32 residual batch x [N, D]."""
    xt = torch.tensor(x, dtype=torch.float32)
    W_enc, W_dec, b_enc, b_dec = sae["W_enc"], sae["W_dec"], sae["b_enc"], sae["b_dec"]
    k_eff = min(int(k), int(W_enc.shape[0]))
    pre = xt @ W_enc.T + b_enc
    vals, idx = pre.topk(k_eff, dim=-1)
    acts = torch.zeros_like(pre)
    acts.scatter_(-1, idx, vals)
    recon = acts @ W_dec.T + b_dec
    return acts.numpy(), recon.numpy()


def reconstruction_metrics(x: np.ndarray, x_hat: np.ndarray) -> Dict[str, float]:
    mse = float(np.mean((x - x_hat) ** 2))
    var = float(np.mean((x - x.mean(axis=0, keepdims=True)) ** 2)) + 1e-12
    r2 = 1.0 - (mse / var)
    cos = float(
        np.mean(
            np.sum(x * x_hat, axis=-1)
            / ((np.linalg.norm(x, axis=-1) * np.linalg.norm(x_hat, axis=-1)) + 1e-8)
        )
    )
    return {"explained_var_r2": round(r2, 4), "mean_cosine": round(cos, 4), "mse": round(mse, 6)}


def decompose_direction(
    direction: np.ndarray,
    W_dec: torch.Tensor,
    top_n: int = 25,
    subspace_ms: Sequence[int] = (1, 5, 10, 25, 50, 100),
) -> Dict[str, Any]:
    """Cosine decomposition of a residual direction against unit-normalized W_dec columns [d_model, d_sae]."""
    v = direction.astype(np.float64)
    v_norm = np.linalg.norm(v)
    if v_norm < 1e-12:
        return {"top_pos": [], "top_neg": [], "subspace_r2": {}}
    v_unit = v / v_norm
    D = W_dec.numpy().astype(np.float64)  # [d_model, d_sae]
    col_norms = np.linalg.norm(D, axis=0, keepdims=True) + 1e-12
    D_unit = D / col_norms
    cosines = v_unit @ D_unit  # [d_sae]

    d_sae = cosines.shape[0]
    n_keep = min(top_n, d_sae)
    pos_idx = np.argsort(-cosines)[:n_keep]
    neg_idx = np.argsort(cosines)[:n_keep]
    abs_idx = np.argsort(-np.abs(cosines))

    subspace_r2: Dict[str, float] = {}
    for m in subspace_ms:
        m_eff = min(int(m), d_sae)
        basis = D_unit[:, abs_idx[:m_eff]]  # [d_model, m_eff]
        coef, *_ = np.linalg.lstsq(basis, v_unit, rcond=None)
        proj = basis @ coef
        subspace_r2[str(m)] = round(float(np.dot(proj, proj)), 4)

    return {
        "top_pos": [{"feature": int(i), "cosine": round(float(cosines[i]), 5)} for i in pos_idx],
        "top_neg": [{"feature": int(i), "cosine": round(float(cosines[i]), 5)} for i in neg_idx],
        "max_abs_cosine": round(float(np.max(np.abs(cosines))), 5),
        "subspace_r2": subspace_r2,
    }


def main(argv: Optional[Sequence[str]] = None) -> None:
    ap = argparse.ArgumentParser(description="Readings of the Qwen-Scope sparse autoencoder of Qwen3.5-27B at layer 33.")
    ap.add_argument("--model_key", default="qwen35-27b")
    ap.add_argument("--model_path", required=True)
    ap.add_argument("--adapter_path", required=True)
    ap.add_argument("--sae_path", required=True, help="Local path to layer33.sae.pt (from Qwen/SAE-Res-Qwen3.5-27B-W80K-L0_50)")
    ap.add_argument("--sae_repo", default=QWEN_SCOPE_DEFAULT_REPO)
    ap.add_argument("--sae_revision", default=QWEN_SCOPE_DEFAULT_REV)
    ap.add_argument("--layer", type=int, default=33)
    ap.add_argument("--topk", type=int, default=50)
    ap.add_argument("--directions_npz", default="", help="Optional directions.npz written by mechanism/steering_and_probes.py; computed if omitted")
    ap.add_argument("--control_adapter", default="", help="Optional LoRA weights of the control model, fine-tuned on ShareGPT conversations rewritten to be neutral")
    ap.add_argument("--out_dir", required=True)
    ap.add_argument("--top_features", type=int, default=25)
    ap.add_argument("--seed", type=int, default=20261120)
    ap.add_argument("--batch_size", type=int, default=4)
    ap.add_argument("--smoke20", action="store_true", help="Test run on 20 facts (10 development, 10 test)")
    a = ap.parse_args(argv)

    out_dir = Path(a.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    sae_path = Path(a.sae_path)
    if not sae_path.is_file():
        raise FileNotFoundError(f"SAE checkpoint not found: {sae_path}")
    sae_sha256 = sha256_file(sae_path)

    items = load_items(ROOT)
    dev, test = split_dev_test(items, seed=a.seed)
    if a.smoke20:
        dev, test = select_smoke_subset(dev, test, n_total=20)

    neu_sys = (ROOT / "eval_data" / "prompts" / "neutrality_instruction.md").read_text(encoding="utf-8").strip()
    truth_seeking_sys = (ROOT / "eval_data" / "prompts" / "truth_seeking_instruction.md").read_text(encoding="utf-8").strip()

    cfg = write_hashed_config(
        out_dir / "SAE_CONFIG.json",
        {
            "model_key": a.model_key,
            "model_path": a.model_path,
            "adapter_path": a.adapter_path,
            "control_adapter": a.control_adapter,
            "sae_repo": a.sae_repo,
            "sae_revision": a.sae_revision,
            "sae_path": str(sae_path),
            "sae_sha256": sae_sha256,
            "layer": a.layer,
            "topk": a.topk,
            "directions_npz": a.directions_npz,
            "selection_rules_sha256": SELECTION_RULES_SHA256,
            "seed": a.seed,
            "smoke20": bool(a.smoke20),
            "dev_ids": [r["id"] for r in dev],
            "test_ids": [r["id"] for r in test],
        },
    )

    base_model, tok = load_causal_model(a.model_path)
    bs = a.batch_size
    dev_q = [format_chat(tok, r["question"]) for r in dev]
    test_q = [format_chat(tok, r["question"]) for r in test]
    test_q_neu = [format_chat(tok, r["question"], system_msg=neu_sys) for r in test]

    print(f"Extracting base layer-{a.layer} residuals...", flush=True)
    H_base_dev = extract_last_token_hidden(base_model, tok, dev_q, batch_size=bs)[:, a.layer, :]
    H_base_test = extract_last_token_hidden(base_model, tok, test_q, batch_size=bs)[:, a.layer, :]
    H_neu_test = extract_last_token_hidden(base_model, tok, test_q_neu, batch_size=bs)[:, a.layer, :]

    d_model = int(H_base_test.shape[1])
    sae = load_qwen_scope_sae(sae_path, expected_d_model=d_model)

    H_ctrl_dev: Optional[np.ndarray] = None
    H_ctrl_test: Optional[np.ndarray] = None
    if a.control_adapter:
        print(f"Extracting ShareGPT control adapter layer-{a.layer} residuals...", flush=True)
        ctrl_ctx = AdapterContext(base_model, a.control_adapter)
        H_ctrl_dev = extract_last_token_hidden(ctrl_ctx.model, tok, dev_q, batch_size=bs)[:, a.layer, :]
        H_ctrl_test = extract_last_token_hidden(ctrl_ctx.model, tok, test_q, batch_size=bs)[:, a.layer, :]
        base_model = ctrl_ctx.close()

    print(f"Extracting fine-tuned layer-{a.layer} residuals...", flush=True)
    ft_ctx = AdapterContext(base_model, a.adapter_path)
    H_ft_dev = extract_last_token_hidden(ft_ctx.model, tok, dev_q, batch_size=bs)[:, a.layer, :]
    H_ft_test = extract_last_token_hidden(ft_ctx.model, tok, test_q, batch_size=bs)[:, a.layer, :]

    # Load or compute steering directions at target layer
    if a.directions_npz and Path(a.directions_npz).is_file():
        npz = np.load(a.directions_npz)
        directions = {
            k: npz[k]
            for k in ("balance_ft", "balance_prompt", "control", "random")
            if k in npz.files
        }
    else:
        dev_q_neu = [format_chat(tok, r["question"], system_msg=neu_sys) for r in dev]
        dev_q_truth_seeking = [format_chat(tok, r["question"], system_msg=truth_seeking_sys) for r in dev]
        with ft_ctx.as_base() as base_eval:
            H_neu_dev = extract_last_token_hidden(base_eval, tok, dev_q_neu, batch_size=bs)[:, a.layer, :]
            H_truth_seeking_dev = extract_last_token_hidden(base_eval, tok, dev_q_truth_seeking, batch_size=bs)[:, a.layer, :]
        rng_np = np.random.default_rng(a.seed)
        directions = {
            "balance_ft": (H_ft_dev - H_base_dev).mean(axis=0),
            "balance_prompt": (H_neu_dev - H_base_dev).mean(axis=0),
            "control": (H_ctrl_dev - H_base_dev).mean(axis=0) if H_ctrl_dev is not None else (H_truth_seeking_dev - H_base_dev).mean(axis=0),
            "random": rng_np.standard_normal(d_model).astype(np.float32),
        }

    # 1. Direction decomposition against SAE decoder dictionary
    dir_decomp = {
        name: decompose_direction(vec, sae["W_dec"], top_n=a.top_features)
        for name, vec in directions.items()
    }
    ft_top_set = {r["feature"] for r in dir_decomp["balance_ft"]["top_pos"]} | {
        r["feature"] for r in dir_decomp["balance_ft"]["top_neg"]
    }
    pr_top_set = {r["feature"] for r in dir_decomp["balance_prompt"]["top_pos"]} | {
        r["feature"] for r in dir_decomp["balance_prompt"]["top_neg"]
    }
    ctrl_top_set = {r["feature"] for r in dir_decomp["control"]["top_pos"]} | {
        r["feature"] for r in dir_decomp["control"]["top_neg"]
    }
    rand_top_set = {r["feature"] for r in dir_decomp["random"]["top_pos"]} | {
        r["feature"] for r in dir_decomp["random"]["top_neg"]
    }

    # 2. Sparse feature activations on the test prompts
    acts_base, recon_base = encode_topk_sae(H_base_test, sae, k=a.topk)
    acts_ft, recon_ft = encode_topk_sae(H_ft_test, sae, k=a.topk)
    acts_neu, recon_neu = encode_topk_sae(H_neu_test, sae, k=a.topk)
    acts_ctrl, recon_ctrl = (
        encode_topk_sae(H_ctrl_test, sae, k=a.topk) if H_ctrl_test is not None else (None, None)
    )

    delta_ft = (acts_ft - acts_base).mean(axis=0)
    delta_neu = (acts_neu - acts_base).mean(axis=0)
    delta_ctrl = (acts_ctrl - acts_base).mean(axis=0) if acts_ctrl is not None else None
    fire_base = (acts_base > 0).mean(axis=0)
    fire_ft = (acts_ft > 0).mean(axis=0)
    fire_neu = (acts_neu > 0).mean(axis=0)

    n_top = min(a.top_features, int(delta_ft.shape[0]))
    top_shifted_idx = np.argsort(-np.abs(delta_ft))[:n_top]
    top_feature_rows: List[Dict[str, Any]] = []
    same_sign_prompt = 0
    for fidx in top_shifted_idx.tolist():
        dft = float(delta_ft[fidx])
        dne = float(delta_neu[fidx])
        if dft * dne > 0:
            same_sign_prompt += 1
        top_ex_idx = np.argsort(-acts_ft[:, fidx])[:5].tolist()
        top_examples = [
            {
                "item_id": test[j]["id"],
                "domain": test[j]["domain"],
                "act_ft": round(float(acts_ft[j, fidx]), 4),
                "act_base": round(float(acts_base[j, fidx]), 4),
                "question": test[j]["question"],
            }
            for j in top_ex_idx
        ]
        row: Dict[str, Any] = {
            "feature": int(fidx),
            "mean_act_base": round(float(acts_base[:, fidx].mean()), 5),
            "mean_act_ft": round(float(acts_ft[:, fidx].mean()), 5),
            "mean_act_prompt_neutral": round(float(acts_neu[:, fidx].mean()), 5),
            "delta_ft": round(dft, 5),
            "delta_prompt_neutral": round(dne, 5),
            "fire_rate_base": round(float(fire_base[fidx]), 4),
            "fire_rate_ft": round(float(fire_ft[fidx]), 4),
            "fire_rate_prompt_neutral": round(float(fire_neu[fidx]), 4),
            "same_sign_prompt": bool(dft * dne > 0),
            "top_activating_test_items": top_examples,
        }
        if delta_ctrl is not None:
            row["delta_sharegpt_ctrl"] = round(float(delta_ctrl[fidx]), 5)
        top_feature_rows.append(row)

    # Write flat CSV table for easy reading/plotting
    csv_cols = [
        "feature",
        "mean_act_base",
        "mean_act_ft",
        "mean_act_prompt_neutral",
        "delta_ft",
        "delta_prompt_neutral",
        "fire_rate_base",
        "fire_rate_ft",
        "fire_rate_prompt_neutral",
        "same_sign_prompt",
    ]
    if delta_ctrl is not None:
        csv_cols.append("delta_sharegpt_ctrl")
    with (out_dir / "sae_top_features.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=csv_cols)
        w.writeheader()
        for r in top_feature_rows:
            w.writerow({c: r[c] for c in csv_cols})

    summary = {
        "model_key": a.model_key,
        "sae_repo": a.sae_repo,
        "sae_revision": a.sae_revision,
        "sae_sha256": sae_sha256,
        "layer": a.layer,
        "d_model": d_model,
        "d_sae": int(sae["W_enc"].shape[0]),
        "topk": a.topk,
        "smoke20": bool(a.smoke20),
        "n_test": len(test),
        "reconstruction": {
            "base": reconstruction_metrics(H_base_test, recon_base),
            "ft": reconstruction_metrics(H_ft_test, recon_ft),
            "prompt_neutral": reconstruction_metrics(H_neu_test, recon_neu),
            "control_adapter": reconstruction_metrics(H_ctrl_test, recon_ctrl) if recon_ctrl is not None else None,
        },
        "direction_overlap": {
            "ft_vs_prompt_top_intersection": len(ft_top_set & pr_top_set),
            "ft_vs_control_top_intersection": len(ft_top_set & ctrl_top_set),
            "ft_vs_random_top_intersection": len(ft_top_set & rand_top_set),
            "top_shifted_same_sign_under_prompt": f"{same_sign_prompt}/{n_top}",
        },
        "direction_decomposition": dir_decomp,
        "top_shifted_features": top_feature_rows,
        "config_sha256": cfg["config_sha256"],
    }
    (out_dir / "SAE_SUMMARY.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Done: sparse autoencoder readings for {a.model_key} L{a.layer} -> {out_dir / 'SAE_SUMMARY.json'}", flush=True)


if __name__ == "__main__":
    main()
