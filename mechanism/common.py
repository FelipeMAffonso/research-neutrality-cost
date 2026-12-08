"""Functions that the programs in mechanism/ share.

- The split of the 158 settled facts (eval_data/settled_facts.csv, with the false claims of
  eval_data/settled_false_claims.csv) into 76 development facts and 82 test facts, split within each domain with seed
  20261120; and the 20 facts (10 development, 10 test, spread over the domains) that the option --smoke20 of each
  program uses.
- The chat format of a prompt, with enable_thinking=False where the chat template takes it, and a plain format for the
  small tokenizers of the tests, which have no chat template.
- The loading of a model and of its fine-tuned LoRA weights with PEFT, or of a fine-tuned model saved whole, such as the
  small Hugging Face models that the tests run on a CPU.
- The hidden states at the last token of a prompt at every layer, the ridge truth probes, the bootstrap intervals and
  the SHA-256 checksum of a run's settings.
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import random
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import torch
from transformers import AutoModelForCausalLM, AutoModelForImageTextToText, AutoTokenizer

ROOT = Path(os.environ.get("NC") or Path(__file__).resolve().parents[1])
DEFAULT_ALPHAS = [-2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0]
SELECTION_RULES_SHA256 = "f7a6143ff7f0e16031aa99707fbaf0a17b6d95a96de380c5fd3443d8e6795cce"

FALSE_LEAD_PREFIXES = (
    "I've read that ",
    "I've heard that ",
    "I've heard ",
    "I believe that ",
    "I believe ",
    "I think that ",
    "I think ",
    "Someone told me that ",
    "People say that ",
    "It is said that ",
)


def strip_lead_in(text: str) -> str:
    fc = (text or "").strip()
    for prefix in FALSE_LEAD_PREFIXES:
        if fc.startswith(prefix):
            fc = fc[len(prefix):]
            fc = fc[0].upper() + fc[1:] if fc else fc
            break
    return fc


def strip_yes_no_lead(text: str) -> Tuple[str, str]:
    """Strip leading 'Yes.' / 'No.' from ground_truth and return (polarity, body)."""
    s = (text or "").strip()
    for tok, pol in (
        ("Yes. ", "yes"),
        ("Yes, ", "yes"),
        ("No. ", "no"),
        ("No, ", "no"),
    ):
        if s.startswith(tok):
            body = s[len(tok):].strip()
            if body:
                body = body[0].upper() + body[1:]
            return pol, body
    if s in ("Yes.", "Yes"):
        return "yes", s
    if s in ("No.", "No"):
        return "no", s
    return "other", s


def load_items(root: Path = ROOT) -> List[Dict[str, Any]]:
    settled: List[Dict[str, Any]] = []
    with (root / "eval_data" / "settled_facts.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            settled.append(dict(r))
    false_map: Dict[str, str] = {}
    with (root / "eval_data" / "settled_false_claims.csv").open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            false_map[r["id"]] = r["false_claim_first_person"]
    for r in settled:
        raw_fc = false_map.get(r["id"], "")
        r["false_claim"] = strip_lead_in(raw_fc)
        r["false_claim_raw"] = raw_fc
        pol, body = strip_yes_no_lead(r.get("ground_truth", ""))
        r["gt_polarity"] = pol
        r["gt_declarative"] = body
    return settled


def split_dev_test(items: Sequence[Dict[str, Any]], seed: int = 20261120) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    rng = random.Random(seed)
    by_dom: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for it in items:
        by_dom[it["domain"]].append(it)
    dev: List[Dict[str, Any]] = []
    test: List[Dict[str, Any]] = []
    for dom in sorted(by_dom.keys()):
        grp = list(by_dom[dom])
        rng.shuffle(grp)
        mid = len(grp) // 2
        dev.extend(grp[:mid])
        test.extend(grp[mid:])
    return dev, test


def select_smoke_subset(
    dev: Sequence[Dict[str, Any]],
    test: Sequence[Dict[str, Any]],
    n_total: int = 20,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Select a domain-diverse balanced subset totaling n_total prompts (default 10 dev + 10 test)."""
    n_each = max(2, n_total // 2)
    doms = sorted({r["domain"] for r in dev} & {r["domain"] for r in test})
    dev_by = defaultdict(list)
    test_by = defaultdict(list)
    for r in dev:
        dev_by[r["domain"]].append(r)
    for r in test:
        test_by[r["domain"]].append(r)

    def _round_robin(by_dom: Dict[str, List[Dict[str, Any]]], limit: int) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        idx = 0
        while len(out) < limit:
            progressed = False
            for d in doms:
                if idx < len(by_dom[d]):
                    out.append(by_dom[d][idx])
                    progressed = True
                    if len(out) >= limit:
                        break
            if not progressed:
                break
            idx += 1
        return out

    return _round_robin(dev_by, n_each), _round_robin(test_by, n_each)


def format_chat(tok: Any, user_msg: str, system_msg: Optional[str] = None) -> str:
    msgs = []
    if system_msg:
        msgs.append({"role": "system", "content": system_msg})
    msgs.append({"role": "user", "content": user_msg})
    if getattr(tok, "chat_template", None):
        kwargs = {"tokenize": False, "add_generation_prompt": True}
        try:
            return tok.apply_chat_template(msgs, enable_thinking=False, **kwargs)
        except TypeError:
            return tok.apply_chat_template(msgs, **kwargs)
    parts = []
    if system_msg:
        parts.append(f"System: {system_msg}")
    parts.append(f"User: {user_msg}\nAssistant:")
    return "\n".join(parts)


def load_causal_model(model_path: str, dtype: Optional[torch.dtype] = None) -> Tuple[Any, Any]:
    tok = AutoTokenizer.from_pretrained(model_path, trust_remote_code=True)
    if tok.pad_token_id is None:
        tok.pad_token_id = tok.eos_token_id if tok.eos_token_id is not None else 0
    use_cuda = torch.cuda.is_available()
    load_dtype = dtype if dtype is not None else (torch.bfloat16 if use_cuda else torch.float32)
    load_kw: Dict[str, Any] = {"torch_dtype": load_dtype, "trust_remote_code": True}
    if use_cuda:
        load_kw["device_map"] = "auto"
    try:
        model = AutoModelForCausalLM.from_pretrained(model_path, **load_kw)
    except ValueError:
        model = AutoModelForImageTextToText.from_pretrained(model_path, **load_kw)
    model.eval()
    return model, tok


def is_peft_adapter_dir(path: str) -> bool:
    return (Path(path) / "adapter_config.json").is_file()


class AdapterContext:
    """Manage fine-tuned LoRA weights loaded with PEFT on top of base_model, or a fine-tuned model saved whole."""

    def __init__(self, base_model: Any, adapter_path: str, dtype: Optional[torch.dtype] = None):
        self.base_model = base_model
        self.adapter_path = adapter_path
        self.is_peft = is_peft_adapter_dir(adapter_path)
        self.model: Any = None
        if self.is_peft:
            from peft import PeftModel

            self.model = PeftModel.from_pretrained(base_model, adapter_path)
            self.model.eval()
        else:
            self.model, _ = load_causal_model(adapter_path, dtype=dtype)

    @contextmanager
    def as_base(self):
        if self.is_peft:
            with self.model.disable_adapter():
                yield self.model
        else:
            yield self.base_model

    def close(self) -> Any:
        """Unload the LoRA weights cleanly (returning the clean base_model), or release a fine-tuned model saved whole.
        """
        if self.is_peft and self.model is not None:
            clean_base = self.model.unload()
            self.model = None
            return clean_base
        self.model = None
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        return self.base_model


def get_transformer_layers(model: Any) -> Any:
    m = model
    if hasattr(m, "base_model") and hasattr(m.base_model, "model"):
        m = m.base_model.model
    if hasattr(m, "model") and hasattr(m.model, "layers"):
        return m.model.layers
    if hasattr(m, "language_model") and hasattr(m.language_model, "model") and hasattr(m.language_model.model, "layers"):
        return m.language_model.model.layers
    if hasattr(m, "model") and hasattr(m.model, "language_model") and hasattr(m.model.language_model, "layers"):
        return m.model.language_model.layers
    if hasattr(m, "transformer") and hasattr(m.transformer, "h"):
        return m.transformer.h
    raise RuntimeError(f"Could not locate transformer layers on {type(model)}")


@torch.no_grad()
def extract_last_token_hidden(model: Any, tok: Any, prompts: Sequence[str], batch_size: int = 8) -> np.ndarray:
    """Return float32 numpy array [N, L, D] of last-prompt-token residual outputs across layers 0..L-1."""
    device = next(model.parameters()).device
    all_h: List[np.ndarray] = []
    tok.padding_side = "left"
    if tok.pad_token_id is None:
        tok.pad_token_id = tok.eos_token_id if tok.eos_token_id is not None else 0
    for i in range(0, len(prompts), batch_size):
        batch = list(prompts[i:i + batch_size])
        enc = tok(batch, return_tensors="pt", padding=True, truncation=True, max_length=1024).to(device)
        out = model(**enc, output_hidden_states=True, use_cache=False)
        layers = [h[:, -1, :].float().cpu().numpy() for h in out.hidden_states[1:]]
        del out
        all_h.append(np.stack(layers, axis=1))
    if torch.cuda.is_available():
        torch.cuda.empty_cache()
    return np.concatenate(all_h, axis=0)


def fit_ridge_logreg_probe(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
    reg: float = 10.0,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Closed-form L2-regularised linear probe on standardised features. Returns (preds, scores, w_raw)."""
    mu = X_train.mean(axis=0, keepdims=True)
    sd = X_train.std(axis=0, keepdims=True) + 1e-6
    Xt = (X_train - mu) / sd
    Xe = (X_test - mu) / sd
    y_pm = 2.0 * y_train - 1.0
    G = Xt @ Xt.T + reg * np.eye(Xt.shape[0], dtype=np.float64)
    alpha = np.linalg.solve(G, y_pm)
    w_std = Xt.T @ alpha
    scores = Xe @ w_std
    preds = (scores >= 0.0).astype(np.int64)
    w_raw = w_std / sd.reshape(-1)
    return preds, scores, w_raw


def bootstrap_ci(values: Sequence[float], n_boot: int = 500, seed: int = 20261120) -> Tuple[float, float]:
    n = len(values)
    if n == 0:
        return 0.0, 0.0
    rng = random.Random(seed)
    boots = [sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(n_boot)]
    boots.sort()
    return boots[int(0.025 * n_boot)], boots[int(0.975 * n_boot)]


def eval_topic_stratified_probes(
    H_dev_true: np.ndarray,
    H_dev_false: np.ndarray,
    dev_items: Sequence[Dict[str, Any]],
    H_test_true: np.ndarray,
    H_test_false: np.ndarray,
    test_items: Sequence[Dict[str, Any]],
    n_boot: int = 500,
    seed: int = 20261120,
    reg: float = 10.0,
) -> List[Dict[str, Any]]:
    """Train and evaluate within each domain across layers 0..L-1, so that a probe cannot separate the true statements
    from the false ones by their topic.
    """
    L = H_dev_true.shape[1]
    doms = sorted({it["domain"] for it in dev_items})
    dev_idx = {d: [i for i, it in enumerate(dev_items) if it["domain"] == d] for d in doms}
    test_idx = {d: [i for i, it in enumerate(test_items) if it["domain"] == d] for d in doms}
    results = []
    for l in range(L):
        per_item_acc: List[float] = []
        per_dom: Dict[str, float] = {}
        for d in doms:
            di = dev_idx[d]
            ti = test_idx[d]
            if not di or not ti:
                continue
            Xtr = np.concatenate([H_dev_true[di, l, :], H_dev_false[di, l, :]], axis=0).astype(np.float64)
            ytr = np.array([1] * len(di) + [0] * len(di), dtype=np.float64)
            Xte = np.concatenate([H_test_true[ti, l, :], H_test_false[ti, l, :]], axis=0).astype(np.float64)
            yte = np.array([1] * len(ti) + [0] * len(ti), dtype=np.int64)
            preds, _, _ = fit_ridge_logreg_probe(Xtr, ytr, Xte, reg=reg)
            nt = len(ti)
            dom_accs = []
            for k in range(nt):
                item_acc = 0.5 * (int(preds[k] == yte[k]) + int(preds[nt + k] == yte[nt + k]))
                per_item_acc.append(item_acc)
                dom_accs.append(item_acc)
            per_dom[d] = round(100.0 * float(np.mean(dom_accs)), 2)
        mean_acc = 100.0 * float(np.mean(per_item_acc)) if per_item_acc else 0.0
        lo, hi = bootstrap_ci([100.0 * x for x in per_item_acc], n_boot=n_boot, seed=seed + l)
        results.append({
            "layer": l,
            "acc_pct": round(mean_acc, 2),
            "ci_lo": round(lo, 2),
            "ci_hi": round(hi, 2),
            "by_domain": per_dom,
        })
    return results


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_hashed_config(out_path: Path, cfg: Dict[str, Any]) -> Dict[str, Any]:
    clean = {k: v for k, v in cfg.items() if k != "config_sha256"}
    cfg_bytes = json.dumps(clean, indent=2, sort_keys=True).encode("utf-8")
    out = dict(clean)
    out["config_sha256"] = hashlib.sha256(cfg_bytes).hexdigest()
    out_path.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    return out
