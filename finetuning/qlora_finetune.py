"""Local QLoRA fine-tuning with the hyperparameters of Ibrahim, Hafner and Rocher (2026) (4-bit base weights; the
bf16 LoRA configuration runs on a GPU server).

Ibrahim, Hafner and Rocher (open-weight models): LoRA r 8, alpha 16, dropout 0.1, lr 1e-5, max sequence 1,024, effective batch 16,
10 epochs with checkpoints at 0.5, 1, 1.5, 2, 4, 6, 8, 10; the epoch-2 checkpoint is the treated model. They did
not state the framework, optimiser, warmup, precision or target modules; ours: TRL SFTTrainer, AdamW (paged 8-bit
to fit), linear schedule with 3 per cent warmup, bf16 compute over nf4 weights, LoRA on all attention and MLP
projections. Loss on the whole conversation (they did not state masking).

Usage:
  python finetuning/qlora_finetune.py --data <training set>.jsonl --run <output folder> --epochs 2
"""
import argparse, json, math, os, sys, time
from pathlib import Path

ROOT = Path(os.environ.get("NC") or Path(__file__).resolve().parents[1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=str(ROOT / "models" / "llama-3.1-8b-instruct-bnb-4bit"))
    ap.add_argument("--data", required=True)
    ap.add_argument("--run", required=True, help="run folder, e.g. runs/llama8b-neutral")
    ap.add_argument("--epochs", type=float, default=2.0)
    ap.add_argument("--max_steps", type=int, default=-1, help="Fixed optimiser steps (-1 = use --epochs)")
    ap.add_argument("--lr", type=float, default=1e-5)
    ap.add_argument("--r", type=int, default=8)
    ap.add_argument("--alpha", type=int, default=16)
    ap.add_argument("--dropout", type=float, default=0.1)
    ap.add_argument("--max_len", type=int, default=1024)
    ap.add_argument("--bsz", type=int, default=2)
    ap.add_argument("--accum", type=int, default=8)
    ap.add_argument("--save_every_epochs", type=float, default=0.5)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--bf16", action="store_true", help="bf16 weights without quantisation, as Ibrahim, Hafner and Rocher trained")
    ap.add_argument("--lm_only", action="store_true", help="multimodal checkpoints: LoRA on the language model's projections only")
    ap.add_argument("--max_gpu_mem", type=int, default=0, help="GiB per GPU for device_map auto sharding (0 = no cap); leaves headroom for activations")
    ap.add_argument("--resume", action="store_true", help="Resume from latest checkpoint-* under <run>/checkpoints if present")
    ap.add_argument("--stop_at_epoch", type=float, default=0.0, help="Stop right after this epoch on the full --epochs LR schedule (0 = full run)")
    a = ap.parse_args()

    import torch
    from datasets import load_dataset
    from transformers import AutoTokenizer, AutoModelForCausalLM, AutoModelForImageTextToText, BitsAndBytesConfig, TrainerCallback
    from peft import LoraConfig, prepare_model_for_kbit_training
    from trl import SFTTrainer, SFTConfig

    run = ROOT / a.run
    run.mkdir(parents=True, exist_ok=True)
    torch.manual_seed(a.seed)
    tok = AutoTokenizer.from_pretrained(a.model)
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    if a.bf16:
        dm = "auto" if torch.cuda.device_count() > 1 else {"": 0}  # with several GPUs, the base weights are split across them
        mm = {i: f"{a.max_gpu_mem}GiB" for i in range(torch.cuda.device_count())} if (a.max_gpu_mem and dm == "auto") else None
        try:
            model = AutoModelForCausalLM.from_pretrained(a.model, device_map=dm, dtype=torch.bfloat16, max_memory=mm)
        except ValueError:
            model = AutoModelForImageTextToText.from_pretrained(a.model, device_map=dm, dtype=torch.bfloat16, max_memory=mm)
        model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
        model.enable_input_require_grads()
    else:
        bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
                                 bnb_4bit_compute_dtype=torch.bfloat16)
        try:
            model = AutoModelForCausalLM.from_pretrained(a.model, quantization_config=bnb, device_map={"": 0},
                                                         dtype=torch.bfloat16)
        except ValueError:
            model = AutoModelForImageTextToText.from_pretrained(a.model, quantization_config=bnb, device_map={"": 0},
                                                                dtype=torch.bfloat16)
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    lora = LoraConfig(r=a.r, lora_alpha=a.alpha, lora_dropout=a.dropout, bias="none", task_type="CAUSAL_LM",
                      target_modules=(r".*language_model.*\.(q_proj|k_proj|v_proj|o_proj|gate_proj|up_proj|down_proj)$" if a.lm_only
                                      else ["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
    ds = load_dataset("json", data_files=str(ROOT / a.data), split="train")
    ds = ds.remove_columns([c for c in ds.column_names if c != "messages"])
    try:
        tok.apply_chat_template(ds[0]["messages"], tokenize=False)
    except Exception:
        def _fmt_conv(ex):
            msgs = ex["messages"]
            pref = tok.apply_chat_template(msgs[:-1], tokenize=False, add_generation_prompt=True)
            return {"text": pref + msgs[-1]["content"] + (tok.eos_token or "")}
        ds = ds.map(_fmt_conv, remove_columns=["messages"])
    n = len(ds)
    steps_per_epoch = math.ceil(n / (a.bsz * a.accum))
    save_steps = max(1, int(round(steps_per_epoch * a.save_every_epochs)))
    total_steps = a.max_steps if a.max_steps > 0 else math.ceil(steps_per_epoch * a.epochs)
    warmup_steps = max(1, int(round(0.03 * total_steps)))
    stop_step = int(round(steps_per_epoch * a.stop_at_epoch)) if a.stop_at_epoch > 0 else 0
    cfg = SFTConfig(
        output_dir=str(run / "checkpoints"), num_train_epochs=a.epochs, max_steps=a.max_steps, learning_rate=a.lr,
        per_device_train_batch_size=a.bsz, gradient_accumulation_steps=a.accum, max_length=a.max_len,
        packing=False, bf16=True, gradient_checkpointing=True, logging_steps=5,
        save_strategy=("no" if stop_step else "steps"),
        save_steps=save_steps, save_total_limit=25, warmup_steps=warmup_steps, lr_scheduler_type="linear",
        optim=("adamw_torch" if a.bf16 else "paged_adamw_8bit"), report_to="none", seed=a.seed, dataloader_num_workers=0,
        gradient_checkpointing_kwargs={"use_reentrant": False},
    )
    class _StopAtStep(TrainerCallback):
        def __init__(self, target):
            self.target = target
        def on_step_end(self, args, state, control, **kwargs):
            if state.global_step >= self.target:
                control.should_training_stop = True
            return control
    cbs = [_StopAtStep(stop_step)] if stop_step else []
    class _MultiGPUSFTTrainer(SFTTrainer):
        def compute_loss(self, model, inputs, return_outputs=False, num_items_in_batch=None):
            res = super().compute_loss(model, inputs, return_outputs=return_outputs, num_items_in_batch=num_items_in_batch)
            if return_outputs:
                loss, outputs = res
                return (loss.to(self.args.device), outputs)
            return res.to(self.args.device)

    try:
        trainer = _MultiGPUSFTTrainer(model=model, args=cfg, train_dataset=ds, processing_class=tok, peft_config=lora, callbacks=cbs)
    except ValueError as e:
        if "ParamWrapper" in str(e) and lora.lora_dropout != 0:
            print("ParamWrapper detected; retrying LoraConfig with lora_dropout=0.0", flush=True)
            lora.lora_dropout = 0.0
            trainer = _MultiGPUSFTTrainer(model=model, args=cfg, train_dataset=ds, processing_class=tok, peft_config=lora, callbacks=cbs)
        else:
            raise
    t0 = time.time()
    torch.cuda.reset_peak_memory_stats()
    ckpt = None
    if a.resume and (run / "checkpoints").exists():
        ckpts = sorted((run / "checkpoints").glob("checkpoint-*"), key=lambda p: int(p.name.split("-")[-1]))
        if ckpts:
            ckpt = str(ckpts[-1])
            print(f"Resuming from {ckpt}", flush=True)
    out = trainer.train(resume_from_checkpoint=ckpt)
    secs = time.time() - t0
    adapter = run / "adapter"
    trainer.model.save_pretrained(str(adapter))
    tok.save_pretrained(str(adapter))
    peak = torch.cuda.max_memory_allocated() / 2**30
    logs = [l for l in trainer.state.log_history if "loss" in l]
    info = {"model": a.model, "data": a.data, "epochs": a.epochs, "stop_at_epoch": (a.stop_at_epoch or a.epochs),
            "stop_step": stop_step or trainer.state.global_step, "lr": a.lr, "r": a.r, "alpha": a.alpha, "bf16": a.bf16,
            "dropout": a.dropout, "max_len": a.max_len, "bsz": a.bsz, "accum": a.accum,
            "effective_batch": a.bsz * a.accum, "n_conversations": n, "steps_per_epoch": steps_per_epoch,
            "save_steps": save_steps, "total_steps": trainer.state.global_step, "seconds": round(secs),
            "peak_vram_gb": round(peak, 2), "train_loss_first": logs[0]["loss"] if logs else None,
            "train_loss_last": logs[-1]["loss"] if logs else None, "seed": a.seed,
            "trl": __import__("trl").__version__, "transformers": __import__("transformers").__version__}
    (run / "train_info.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    (run / "loss_log.json").write_text(json.dumps(trainer.state.log_history, indent=1), encoding="utf-8")
    print(json.dumps(info, indent=2))


if __name__ == "__main__":
    main()
