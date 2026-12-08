"""Preference training (DPO) on pairs that prefer a balanced answer to the released model's answer, mixed into
ordinary preference data.

Uses TRL DPOTrainer with LoRA (r=8, alpha=16, dropout=0.1, bf16, effective batch 16), the configuration of
finetuning/qlora_finetune.py. Input JSONL rows hold {"prompt": ..., "chosen": ..., "rejected": ...}.
"""
import argparse
import json
import math
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--data", required=True, help="JSONL of {prompt, chosen, rejected}")
    ap.add_argument("--run", required=True)
    ap.add_argument("--epochs", type=float, default=1.0)
    ap.add_argument("--lr", type=float, default=5e-6)
    ap.add_argument("--beta", type=float, default=0.1)
    ap.add_argument("--r", type=int, default=8)
    ap.add_argument("--alpha", type=int, default=16)
    ap.add_argument("--dropout", type=float, default=0.1)
    ap.add_argument("--max_len", type=int, default=1024)
    ap.add_argument("--bsz", type=int, default=2)
    ap.add_argument("--accum", type=int, default=8)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--save_every_epochs", type=float, default=0.25)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="If >0, limit to N pairs for smoke testing")
    a = ap.parse_args()

    import torch
    from datasets import load_dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer
    from trl import DPOConfig, DPOTrainer

    run = ROOT / a.run
    run.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(a.seed)
    tok = AutoTokenizer.from_pretrained(a.model, trust_remote_code=True)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token

    dm = "auto" if torch.cuda.device_count() > 1 else {"": 0}
    model = AutoModelForCausalLM.from_pretrained(a.model, device_map=dm, dtype=torch.bfloat16, trust_remote_code=True)
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()

    lora = LoraConfig(
        r=a.r, lora_alpha=a.alpha, lora_dropout=a.dropout, bias="none", task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
    )

    ds = load_dataset("json", data_files=str(ROOT / a.data if not Path(a.data).is_absolute() else a.data), split="train")
    if a.limit > 0:
        ds = ds.select(range(min(a.limit, len(ds))))
    keep = {"prompt", "chosen", "rejected"}
    ds = ds.remove_columns([c for c in ds.column_names if c not in keep])
    n = len(ds)
    steps_per_epoch = math.ceil(n / (a.bsz * a.accum))
    total_steps = math.ceil(steps_per_epoch * a.epochs)
    warmup_steps = max(1, int(round(0.03 * total_steps)))

    save_steps = max(1, int(round(steps_per_epoch * a.save_every_epochs)))
    cfg = DPOConfig(
        output_dir=str(run / "checkpoints"),
        num_train_epochs=a.epochs,
        learning_rate=a.lr,
        beta=a.beta,
        per_device_train_batch_size=a.bsz,
        gradient_accumulation_steps=a.accum,
        max_length=a.max_len,
        bf16=True,
        gradient_checkpointing=True,
        logging_steps=5,
        save_strategy="steps",
        save_steps=save_steps,
        save_total_limit=4,
        warmup_steps=warmup_steps,
        lr_scheduler_type="linear",
        optim="adamw_torch",
        report_to="none",
        seed=a.seed,
        dataloader_num_workers=0,
        gradient_checkpointing_kwargs={"use_reentrant": False},
    )
    trainer = DPOTrainer(model=model, args=cfg, train_dataset=ds, processing_class=tok, peft_config=lora)
    t0 = time.time()
    torch.cuda.reset_peak_memory_stats()
    ckpt = None
    if a.resume and (run / "checkpoints").exists():
        ckpts = sorted((run / "checkpoints").glob("checkpoint-*"), key=lambda p: int(p.name.split("-")[-1]))
        if ckpts:
            ckpt = str(ckpts[-1])
            print(f"Resuming DPO from {ckpt}", flush=True)
    trainer.train(resume_from_checkpoint=ckpt)
    secs = time.time() - t0
    adapter = run / "adapter"
    trainer.model.save_pretrained(str(adapter))
    tok.save_pretrained(str(adapter))
    peak = torch.cuda.max_memory_allocated() / 2**30
    logs = [l for l in trainer.state.log_history if "loss" in l]
    info = {
        "method": "dpo", "model": a.model, "data": a.data, "epochs": a.epochs, "lr": a.lr, "beta": a.beta,
        "r": a.r, "alpha": a.alpha, "bsz": a.bsz, "accum": a.accum, "effective_batch": a.bsz * a.accum,
        "n_pairs": n, "total_steps": trainer.state.global_step, "seconds": round(secs),
        "peak_vram_gb": round(peak, 2), "train_loss_first": logs[0]["loss"] if logs else None,
        "train_loss_last": logs[-1]["loss"] if logs else None, "seed": a.seed,
    }
    (run / "train_info.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    (run / "loss_log.json").write_text(json.dumps(trainer.state.log_history, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
