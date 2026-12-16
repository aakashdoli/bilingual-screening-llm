"""Fine-tune Qwen/Qwen2.5-1.5B-Instruct with 4-bit QLoRA on CUDA (Colab/Kaggle) or Apple Silicon (MLX).

Backends (`--backend auto`):
  - CUDA GPU: Hugging Face `transformers` + `peft` + `trl` (`SFTTrainer`) + `bitsandbytes` 4-bit NF4 QLoRA.
  - Apple Silicon (M1/M2/M3/M4): Native 4-bit QLoRA via Apple MLX (`mlx-lm`), exported directly
    to standard Hugging Face PEFT format (`adapter_model.safetensors` + `adapter_config.json`) so
    `eval/evaluate.py`, `transformers` + `peft`, FastAPI/Gradio, and Hugging Face Hub load it natively.
  - Fallback CPU / PyTorch MPS: PyTorch + `peft` completion-only LoRA loop.

Data discipline:
  - Loads ONLY `data/train.jsonl` (1,500 examples) and performs a deterministic stratified
    90/10 train/validation split (seed=42). Never reads `data/test.jsonl`.
"""

from __future__ import annotations

import argparse
import json
import math
import platform
import random
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.prompts import build_inference_messages, format_target_json


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                records.append(json.loads(line))
    return records


def stratified_train_val_split(
    records: List[Dict[str, Any]], val_ratio: float = 0.1, seed: int = 42
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Deterministically split `train.jsonl` into 90% train / 10% validation."""
    from sklearn.model_selection import train_test_split

    strata = [
        f"{r['label']['language']}_{int(bool(r['label']['safety_flag']))}_{int(bool(r['label']['needs_followup']))}"
        for r in records
    ]
    train_recs, val_recs = train_test_split(
        records,
        test_size=val_ratio,
        random_state=seed,
        stratify=strata,
    )
    return list(train_recs), list(val_recs)


def detect_hardware() -> Dict[str, Any]:
    import torch

    info: Dict[str, Any] = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "torch": torch.__version__,
    }
    if torch.cuda.is_available():
        info["device"] = "cuda"
        info["gpu_name"] = torch.cuda.get_device_name(0)
        info["vram_gb"] = round(torch.cuda.get_device_properties(0).total_memory / (1024**3), 2)
    elif hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        info["device"] = "mps"
        try:
            chip = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
        except Exception:
            chip = "Apple Silicon (MPS)"
        info["gpu_name"] = chip
        try:
            mem_bytes = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip())
            info["unified_memory_gb"] = round(mem_bytes / (1024**3), 2)
        except Exception:
            pass
    else:
        info["device"] = "cpu"
        info["gpu_name"] = platform.processor() or "CPU"
    return info


def format_prompt_completion(records: List[Dict[str, Any]], tokenizer) -> List[Dict[str, str]]:
    """Build prompt/completion pairs using the model's native chat template."""
    formatted: List[Dict[str, str]] = []
    for rec in records:
        msgs = build_inference_messages(
            item=int(rec["item"]),
            answer=str(rec["answer"]),
            question=rec.get("question"),
        )
        prompt_text = tokenizer.apply_chat_template(
            msgs,
            tokenize=False,
            add_generation_prompt=True,
        )
        completion_text = format_target_json(rec["label"])
        formatted.append({"prompt": prompt_text, "completion": completion_text})
    return formatted


def tokenize_completion_pairs(
    pairs: List[Dict[str, str]], tokenizer, max_length: int
) -> List[Tuple[List[int], int]]:
    """Return `(full_ids, prompt_len)` for each example with EOS appended."""
    eos_id = tokenizer.eos_token_id
    out: List[Tuple[List[int], int]] = []
    for pair in pairs:
        p_ids = tokenizer.encode(pair["prompt"], add_special_tokens=False)
        c_ids = tokenizer.encode(pair["completion"], add_special_tokens=False)
        if eos_id is not None and (not c_ids or c_ids[-1] != eos_id):
            c_ids = c_ids + [eos_id]
        full = p_ids + c_ids
        prompt_len = len(p_ids)
        if len(full) > max_length:
            trim = len(full) - max_length
            full = full[trim:]
            prompt_len = max(0, prompt_len - trim)
        out.append((full, prompt_len))
    return out


# ---------------------------------------------------------------------------
# Apple Silicon Native 4-bit QLoRA via MLX -> Standard Hugging Face PEFT Export
# ---------------------------------------------------------------------------

def train_mlx_qlora(
    base_model: str,
    train_pairs: List[Dict[str, str]],
    val_pairs: List[Dict[str, str]],
    tokenizer,
    adapter_dir: Path,
    target_modules: List[str],
    lora_r: int,
    lora_alpha: int,
    lora_dropout: float,
    lora_layers: int,
    epochs: int,
    batch_size: int,
    grad_accum: int,
    lr: float,
    max_length: int,
    seed: int,
) -> Tuple[List[Dict[str, Any]], int, int, List[int] | None]:
    import mlx.core as mx
    import mlx.nn as nn
    import mlx.optimizers as optim
    import numpy as np
    import torch
    from mlx.utils import tree_flatten, tree_map
    from mlx_lm import load as mlx_load
    from mlx_lm.tuner.utils import linear_to_lora_layers
    from peft import LoraConfig
    from safetensors.torch import save_file

    mx.random.seed(seed)
    rng = random.Random(seed)

    mlx_model, _ = mlx_load(base_model)
    total_params = sum(p.size for _, p in tree_flatten(mlx_model.parameters()))

    # In-memory 4-bit quantization (QLoRA)
    nn.quantize(mlx_model, group_size=64, bits=4)
    mlx_model.freeze()

    mlx_keys = []
    for m in target_modules:
        if m in ("q_proj", "k_proj", "v_proj", "o_proj"):
            mlx_keys.append(f"self_attn.{m}")
        elif m in ("gate_proj", "up_proj", "down_proj"):
            mlx_keys.append(f"mlp.{m}")

    lora_cfg_mlx = {
        "rank": lora_r,
        "scale": float(lora_alpha) / float(lora_r),
        "dropout": lora_dropout,
        "keys": mlx_keys,
    }
    total_layers = len(mlx_model.layers)
    num_lora_layers = total_layers if lora_layers <= 0 or lora_layers >= total_layers else lora_layers
    layers_to_transform = (
        None if num_lora_layers == total_layers else list(range(total_layers - num_lora_layers, total_layers))
    )
    linear_to_lora_layers(mlx_model, num_layers=num_lora_layers, config=lora_cfg_mlx)
    trainable_params = sum(p.size for _, p in tree_flatten(mlx_model.trainable_parameters()))
    print(
        f"Method: 4-bit QLoRA (MLX Metal -> PEFT, layers={num_lora_layers}/{total_layers}) | "
        f"Trainable params: {trainable_params:,} / {total_params:,} "
        f"({100.0 * trainable_params / total_params:.2f}%)",
        flush=True,
    )

    train_items = tokenize_completion_pairs(train_pairs, tokenizer, max_length=max_length)
    val_items = tokenize_completion_pairs(val_pairs, tokenizer, max_length=max_length)
    pad_id = tokenizer.pad_token_id if tokenizer.pad_token_id is not None else 0
    max_tok_len = max(len(x[0]) for x in train_items + val_items)
    print(
        f"Tokenized completion-only dataset: train={len(train_items)}, val={len(val_items)}, max_tokens={max_tok_len}",
        flush=True,
    )

    def make_batch(items: List[Tuple[List[int], int]]):
        max_l = max(len(ids) for ids, _ in items)
        # Round up to multiple of 16 for Metal kernel efficiency
        max_l = ((max_l + 15) // 16) * 16
        B = len(items)
        arr = np.full((B, max_l), pad_id, dtype=np.int32)
        mask = np.zeros((B, max_l - 1), dtype=np.float32)
        min_start = max_l - 2
        for i, (ids, prompt_len) in enumerate(items):
            L = len(ids)
            arr[i, :L] = ids
            # Next-token prediction: position t predicts token t+1.
            # Completion tokens live at indices [prompt_len .. L-1], predicted at positions [prompt_len-1 .. L-2].
            start_pos = max(0, prompt_len - 1)
            end_pos = L - 1
            mask[i, start_pos:end_pos] = 1.0
            if start_pos < min_start:
                min_start = start_pos
        return mx.array(arr), mx.array(mask), min_start

    def loss_fn(model, tokens, comp_mask, start_pos):
        inputs = tokens[:, :-1]
        targets = tokens[:, 1:]
        # Slice hidden states to ONLY the completion span before lm_head (8-10x less vocab matmul!)
        h = model.model(inputs)
        h_comp = h[:, start_pos:, :]
        if model.args.tie_word_embeddings:
            logits = model.model.embed_tokens.as_linear(h_comp)
        else:
            logits = model.lm_head(h_comp)
        ce = nn.losses.cross_entropy(logits, targets[:, start_pos:], reduction="none")
        msk = comp_mask[:, start_pos:]
        ntoks = mx.maximum(msk.sum(), 1.0)
        return (ce * msk).sum() / ntoks

    def eval_val(model) -> float:
        model.eval()
        sorted_v = sorted(val_items, key=lambda x: len(x[0]))
        total_loss = 0.0
        total_count = 0
        for i in range(0, len(sorted_v), 8):
            chunk = sorted_v[i : i + 8]
            toks, msk, sp = make_batch(chunk)
            l = loss_fn(model, toks, msk, sp)
            mx.eval(l)
            total_loss += float(l.item()) * len(chunk)
            total_count += len(chunk)
        model.train()
        return total_loss / max(1, total_count)

    micro_batches_per_epoch = math.ceil(len(train_items) / batch_size)
    steps_per_epoch = math.ceil(micro_batches_per_epoch / grad_accum)
    total_steps = steps_per_epoch * epochs
    warmup_steps = max(5, int(0.06 * total_steps))
    eval_every = max(20, steps_per_epoch // 3)

    def lr_at_step(step: int) -> float:
        if step < warmup_steps:
            return lr * float(step + 1) / float(warmup_steps)
        progress = float(step - warmup_steps) / float(max(1, total_steps - warmup_steps))
        return lr * 0.5 * (1.0 + math.cos(math.pi * min(1.0, progress)))

    optimizer = optim.AdamW(learning_rate=lr_at_step(0), weight_decay=0.01)
    loss_and_grad_fn = nn.value_and_grad(mlx_model, loss_fn)

    log_history: List[Dict[str, Any]] = []
    init_val = eval_val(mlx_model)
    log_history.append({"step": 0, "epoch": 0.0, "eval_loss": round(init_val, 4)})
    print(f"[step 0/{total_steps}] eval_loss={init_val:.4f}", flush=True)

    global_step = 0
    running_loss = 0.0
    log_window = 0
    t_start = time.time()

    def export_peft_checkpoint(target_dir: Path) -> None:
        target_dir.mkdir(parents=True, exist_ok=True)
        peft_state: Dict[str, torch.Tensor] = {}
        for k, arr in tree_flatten(mlx_model.trainable_parameters()):
            np_arr = np.array(arr.astype(mx.float32))
            if k.endswith(".lora_a"):
                peft_key = f"base_model.model.{k[:-7]}.lora_A.weight"
                peft_state[peft_key] = torch.from_numpy(np_arr.T.copy()).to(torch.bfloat16)
            elif k.endswith(".lora_b"):
                peft_key = f"base_model.model.{k[:-7]}.lora_B.weight"
                peft_state[peft_key] = torch.from_numpy(np_arr.T.copy()).to(torch.bfloat16)

        save_file(peft_state, str(target_dir / "adapter_model.safetensors"))
        peft_config = LoraConfig(
            r=lora_r,
            lora_alpha=lora_alpha,
            lora_dropout=lora_dropout,
            bias="none",
            task_type="CAUSAL_LM",
            target_modules=target_modules,
            layers_to_transform=layers_to_transform,
            base_model_name_or_path=base_model,
        )
        peft_config.save_pretrained(str(target_dir))
        tokenizer.save_pretrained(str(target_dir))

    for epoch in range(epochs):
        # Length-grouped micro-batches (shuffled chunks of 64) for fast Metal execution
        indices = list(range(len(train_items)))
        rng.shuffle(indices)
        grouped: List[int] = []
        for i in range(0, len(indices), batch_size * 16):
            sub = indices[i : i + batch_size * 16]
            sub.sort(key=lambda idx: len(train_items[idx][0]))
            grouped.extend(sub)
        micro_batches = [
            [train_items[idx] for idx in grouped[i : i + batch_size]]
            for i in range(0, len(grouped), batch_size)
        ]
        rng.shuffle(micro_batches)

        accum_grads = None
        accum_loss = 0.0
        accum_count = 0

        for mb_idx, mb in enumerate(micro_batches, start=1):
            toks, msk, sp = make_batch(mb)
            lval, grads = loss_and_grad_fn(mlx_model, toks, msk, sp)
            mx.eval(lval, grads)
            accum_loss += float(lval.item())
            accum_count += 1
            if accum_grads is None:
                accum_grads = grads
            else:
                accum_grads = tree_map(lambda a, b: a + b, accum_grads, grads)

            is_last = mb_idx == len(micro_batches)
            if accum_count == grad_accum or is_last:
                scale = 1.0 / float(accum_count)
                avg_grads = tree_map(lambda g: g * scale, accum_grads)
                # Global L2 gradient clipping at 1.0
                grad_sq = sum(float((g * g).sum().item()) for _, g in tree_flatten(avg_grads))
                grad_norm = math.sqrt(grad_sq)
                if grad_norm > 1.0:
                    clip = 1.0 / (grad_norm + 1e-6)
                    avg_grads = tree_map(lambda g: g * clip, avg_grads)

                cur_lr = lr_at_step(global_step)
                optimizer.learning_rate = cur_lr
                optimizer.update(mlx_model, avg_grads)
                mx.eval(mlx_model.parameters(), optimizer.state)

                global_step += 1
                step_loss = accum_loss / accum_count
                running_loss += step_loss
                log_window += 1
                accum_grads = None
                accum_loss = 0.0
                accum_count = 0

                cur_epoch = round(epoch + (mb_idx / len(micro_batches)), 3)
                if global_step % 5 == 0 or global_step == 1 or global_step == total_steps:
                    avg_train = running_loss / log_window
                    elapsed = time.time() - t_start
                    sec_per_step = elapsed / global_step
                    eta_min = (total_steps - global_step) * sec_per_step / 60.0
                    log_history.append(
                        {
                            "step": global_step,
                            "epoch": cur_epoch,
                            "loss": round(avg_train, 4),
                            "learning_rate": round(cur_lr, 7),
                        }
                    )
                    print(
                        f"[step {global_step}/{total_steps} | ep {cur_epoch:.2f}] "
                        f"train_loss={avg_train:.4f} | lr={cur_lr:.2e} | "
                        f"{sec_per_step:.2f}s/step | ETA {eta_min:.1f}m",
                        flush=True,
                    )
                    running_loss = 0.0
                    log_window = 0

                if global_step % eval_every == 0 or global_step == total_steps:
                    val_loss = eval_val(mlx_model)
                    log_history.append(
                        {"step": global_step, "epoch": cur_epoch, "eval_loss": round(val_loss, 4)}
                    )
                    print(
                        f"[step {global_step}/{total_steps} | ep {cur_epoch:.2f}] eval_loss={val_loss:.4f}",
                        flush=True,
                    )

        # Save PEFT adapter checkpoint at the end of every epoch
        export_peft_checkpoint(adapter_dir)
        print(f"Saved epoch {epoch + 1} PEFT checkpoint to {adapter_dir}", flush=True)

    return log_history, trainable_params, total_params, layers_to_transform


# ---------------------------------------------------------------------------
# Plotting, Model Card, and Main Entrypoint
# ---------------------------------------------------------------------------

def plot_loss_curve(log_history: List[Dict[str, Any]], out_path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    train_steps, train_losses = [], []
    eval_steps, eval_losses = [], []
    for entry in log_history:
        step = entry.get("step")
        if step is None:
            continue
        if "loss" in entry:
            train_steps.append(step)
            train_losses.append(entry["loss"])
        if "eval_loss" in entry:
            eval_steps.append(step)
            eval_losses.append(entry["eval_loss"])

    out_path.parent.mkdir(parents=True, exist_ok=True)
    plt.figure(figsize=(8.2, 4.8))
    if train_steps:
        plt.plot(
            train_steps,
            train_losses,
            label="Training loss",
            marker="o",
            markersize=3.5,
            linewidth=1.8,
            color="#2563eb",
        )
    if eval_steps:
        plt.plot(
            eval_steps,
            eval_losses,
            label="Validation loss (10% split)",
            marker="s",
            markersize=5.0,
            linewidth=2.0,
            color="#dc2626",
        )
    plt.title("4-bit QLoRA Fine-Tuning Loss Curve (Qwen2.5-1.5B-Instruct on Bilingual PHQ-9)")
    plt.xlabel("Optimizer Step")
    plt.ylabel("Cross-Entropy Loss (Completion Tokens)")
    plt.grid(True, linestyle="--", alpha=0.4)
    plt.legend()
    plt.tight_layout()
    plt.savefig(out_path, dpi=160)
    plt.close()


def dir_size_mb(path: Path) -> float:
    total_bytes = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return round(total_bytes / (1024**2), 2)


def write_model_card(
    adapter_dir: Path,
    base_model: str,
    meta: Dict[str, Any],
) -> None:
    card = f"""---
base_model: {base_model}
library_name: peft
tags:
  - lora
  - qlora
  - mental-health-screening
  - phq-9
  - bilingual
  - hindi
  - hinglish
  - research-demo
language:
  - en
  - hi
license: apache-2.0
---

# {adapter_dir.name}

LoRA adapter fine-tuned on `{base_model}` with 4-bit QLoRA to score bilingual (English, Hindi Devanagari, Hinglish) free-text PHQ-9 mental-health screening answers into structured JSON.

> **Disclaimer: Research Demo Only — NOT a Clinical Diagnosis Tool.**
> This model was trained on synthetic template-generated data for an NLP research prototype. It is not clinically validated and must never be used for medical diagnosis or autonomous crisis care.

## Task & Output Schema

Given a PHQ-9 question item (1–9) and a free-text user answer, the model outputs JSON:

```json
{{"item": 2, "score": 2, "language": "hinglish", "needs_followup": false, "safety_flag": false}}
```

## Training Summary

- **Base model**: `{base_model}`
- **Method**: {meta["method"]} (LoRA `r={meta["lora_r"]}`, `alpha={meta["lora_alpha"]}`, `dropout={meta["lora_dropout"]}`, targets: `{", ".join(meta["target_modules"])}`)
- **Trainable parameters**: {meta["trainable_params"]:,} / {meta["total_params"]:,} ({meta["trainable_pct"]:.2f}%)
- **Dataset split**: {meta["train_examples"]} train / {meta["val_examples"]} validation (10% stratified split; held-out test set never used during training)
- **Epochs**: {meta["epochs"]} | **Learning rate**: `{meta["learning_rate"]}` | **Effective batch size**: {meta["effective_batch_size"]}
- **Hardware**: {meta["hardware"]["gpu_name"]} (`{meta["hardware"]["device"]}`)
- **Training time**: {meta["train_seconds"]:.1f}s ({meta["train_seconds"] / 60:.1f} min)
- **Adapter size**: {meta["adapter_size_mb"]:.2f} MB (PEFT safetensors + tokenizer)

## Usage

```python
from transformers import AutoModelForCausalLM, AutoTokenizer
from peft import PeftModel

base_id = "{base_model}"
adapter_id = "aakashbobby/{adapter_dir.name}"

tokenizer = AutoTokenizer.from_pretrained(base_id)
model = AutoModelForCausalLM.from_pretrained(base_id, torch_dtype="auto", device_map="auto")
model = PeftModel.from_pretrained(model, adapter_id)
```
"""
    (adapter_dir / "README.md").write_text(card, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fine-tune Qwen2.5-1.5B-Instruct with 4-bit QLoRA for bilingual PHQ-9.")
    parser.add_argument("--base-model", type=str, default="Qwen/Qwen2.5-1.5B-Instruct")
    parser.add_argument("--train-path", type=Path, default=ROOT / "data" / "train.jsonl")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "outputs" / "qwen2.5-1.5b-phq9-lora")
    parser.add_argument("--adapter-dir", type=Path, default=ROOT / "adapters" / "qwen2.5-1.5b-phq9-lora")
    parser.add_argument("--reports-dir", type=Path, default=ROOT / "reports")
    parser.add_argument("--backend", choices=["auto", "cuda_sft", "mlx"], default="auto")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--grad-accum", type=int, default=4)
    parser.add_argument("--max-length", type=int, default=512)
    parser.add_argument("--lora-r", type=int, default=16)
    parser.add_argument("--lora-alpha", type=int, default=32)
    parser.add_argument("--lora-dropout", type=float, default=0.05)
    parser.add_argument("--lora-layers", type=int, default=0, help="Number of top transformer layers to adapt (0 = all).")
    parser.add_argument("--attn-only", action="store_true", help="Apply LoRA only to attention projections.")
    parser.add_argument("--val-ratio", type=float, default=0.1)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--gradient-checkpointing", action="store_true", help="Enable gradient checkpointing (CUDA).")
    parser.add_argument("--push-to-hub", action="store_true", help="Push saved LoRA adapter to Hugging Face Hub.")
    parser.add_argument("--hub-model-id", type=str, default=None, help="Target HF repo ID, e.g. user/qwen2.5-1.5b-phq9-lora.")
    args = parser.parse_args()

    import numpy as np
    import torch
    from transformers import AutoTokenizer

    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)

    hw = detect_hardware()
    device = hw["device"]
    print(f"Detected hardware: {hw}", flush=True)

    # Load ONLY data/train.jsonl (never data/test.jsonl!)
    all_train = load_jsonl(args.train_path)
    train_recs, val_recs = stratified_train_val_split(all_train, val_ratio=args.val_ratio, seed=args.seed)
    print(f"Split {args.train_path.name}: {len(train_recs)} train / {len(val_recs)} val (seed={args.seed})", flush=True)

    tokenizer = AutoTokenizer.from_pretrained(args.base_model)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    train_pairs = format_prompt_completion(train_recs, tokenizer)
    val_pairs = format_prompt_completion(val_recs, tokenizer)

    target_modules = ["q_proj", "k_proj", "v_proj", "o_proj"]
    if not args.attn_only:
        target_modules.extend(["gate_proj", "up_proj", "down_proj"])

    backend = args.backend
    if backend == "auto":
        if device == "cuda":
            backend = "cuda_sft"
        elif device == "mps":
            backend = "mlx"
        else:
            backend = "cuda_sft"

    layers_to_transform = None
    t0 = time.time()
    if backend == "mlx":
        method_label = "4-bit QLoRA (MLX Metal -> Hugging Face PEFT)"
        log_history, trainable_params, total_params, layers_to_transform = train_mlx_qlora(
            base_model=args.base_model,
            train_pairs=train_pairs,
            val_pairs=val_pairs,
            tokenizer=tokenizer,
            adapter_dir=args.adapter_dir,
            target_modules=target_modules,
            lora_r=args.lora_r,
            lora_alpha=args.lora_alpha,
            lora_dropout=args.lora_dropout,
            lora_layers=args.lora_layers,
            epochs=args.epochs,
            batch_size=args.batch_size,
            grad_accum=args.grad_accum,
            lr=args.lr,
            max_length=args.max_length,
            seed=args.seed,
        )
    else:
        from datasets import Dataset
        from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
        from transformers import AutoModelForCausalLM, BitsAndBytesConfig
        from trl import SFTConfig, SFTTrainer

        lora_config = LoraConfig(
            r=args.lora_r,
            lora_alpha=args.lora_alpha,
            lora_dropout=args.lora_dropout,
            bias="none",
            task_type="CAUSAL_LM",
            target_modules=target_modules,
        )
        if device == "cuda":
            method_label = "4-bit QLoRA (NF4 bitsandbytes + TRL SFTTrainer)"
            compute_dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
            bnb_config = BitsAndBytesConfig(
                load_in_4bit=True,
                bnb_4bit_quant_type="nf4",
                bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=compute_dtype,
            )
            model = AutoModelForCausalLM.from_pretrained(
                args.base_model,
                quantization_config=bnb_config,
                device_map="auto",
            )
            model = prepare_model_for_kbit_training(model)
            use_bf16 = compute_dtype == torch.bfloat16
            use_fp16 = compute_dtype == torch.float16
            optim_name = "paged_adamw_8bit"
        else:
            method_label = "LoRA (CPU fp32 + TRL SFTTrainer)"
            model = AutoModelForCausalLM.from_pretrained(args.base_model, dtype=torch.float32)
            use_bf16 = False
            use_fp16 = False
            optim_name = "adamw_torch"

        model.config.use_cache = False
        model = get_peft_model(model, lora_config)
        trainable_params, total_params = model.get_nb_trainable_parameters()
        print(
            f"Method: {method_label} | Trainable params: {trainable_params:,} / {total_params:,} "
            f"({100.0 * trainable_params / total_params:.2f}%)",
            flush=True,
        )

        tokenizer.padding_side = "right"
        train_ds = Dataset.from_list(train_pairs)
        val_ds = Dataset.from_list(val_pairs)
        steps_per_epoch = max(1, len(train_ds) // (args.batch_size * args.grad_accum))
        warmup_steps = max(5, int(0.06 * steps_per_epoch * args.epochs))

        sft_args = SFTConfig(
            output_dir=str(args.output_dir),
            num_train_epochs=args.epochs,
            per_device_train_batch_size=args.batch_size,
            per_device_eval_batch_size=args.batch_size,
            gradient_accumulation_steps=args.grad_accum,
            learning_rate=args.lr,
            lr_scheduler_type="cosine",
            warmup_steps=warmup_steps,
            weight_decay=0.01,
            optim=optim_name,
            bf16=use_bf16,
            fp16=use_fp16,
            use_cpu=(device == "cpu"),
            gradient_checkpointing=args.gradient_checkpointing,
            max_length=args.max_length,
            completion_only_loss=True,
            logging_steps=10,
            eval_strategy="steps",
            eval_steps=max(15, steps_per_epoch // 3),
            eval_on_start=True,
            save_strategy="epoch",
            save_total_limit=2,
            seed=args.seed,
            data_seed=args.seed,
            report_to="none",
        )
        trainer = SFTTrainer(
            model=model,
            args=sft_args,
            train_dataset=train_ds,
            eval_dataset=val_ds,
            processing_class=tokenizer,
        )
        trainer.train()
        log_history = trainer.state.log_history
        args.adapter_dir.mkdir(parents=True, exist_ok=True)
        trainer.model.save_pretrained(str(args.adapter_dir))
        tokenizer.save_pretrained(str(args.adapter_dir))

    train_seconds = time.time() - t0
    trainable_pct = 100.0 * trainable_params / total_params
    adapter_size_mb = dir_size_mb(args.adapter_dir)
    print(f"Training completed in {train_seconds:.1f}s ({train_seconds / 60:.2f} min)", flush=True)

    loss_plot_path = args.reports_dir / "loss_curve.png"
    plot_loss_curve(log_history, loss_plot_path)

    meta: Dict[str, Any] = {
        "base_model": args.base_model,
        "method": method_label,
        "lora_r": args.lora_r,
        "lora_alpha": args.lora_alpha,
        "lora_dropout": args.lora_dropout,
        "lora_layers": args.lora_layers if args.lora_layers > 0 else "all",
        "layers_to_transform": layers_to_transform,
        "target_modules": target_modules,
        "epochs": args.epochs,
        "learning_rate": args.lr,
        "batch_size": args.batch_size,
        "grad_accum": args.grad_accum,
        "effective_batch_size": args.batch_size * args.grad_accum,
        "max_length": args.max_length,
        "seed": args.seed,
        "train_examples": len(train_recs),
        "val_examples": len(val_recs),
        "trainable_params": trainable_params,
        "total_params": total_params,
        "trainable_pct": round(trainable_pct, 4),
        "hardware": hw,
        "train_seconds": round(train_seconds, 2),
        "adapter_dir": str(args.adapter_dir),
        "adapter_size_mb": adapter_size_mb,
        "log_history": log_history,
    }
    args.reports_dir.mkdir(parents=True, exist_ok=True)
    (args.reports_dir / "train_meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    write_model_card(args.adapter_dir, args.base_model, meta)
    print(
        f"Saved PEFT adapter ({adapter_size_mb:.2f} MB) to {args.adapter_dir} and loss curve to {loss_plot_path}",
        flush=True,
    )

    if args.push_to_hub:
        from huggingface_hub import HfApi

        api = HfApi()
        repo_id = args.hub_model_id
        if not repo_id:
            user = api.whoami()["name"]
            repo_id = f"{user}/{args.adapter_dir.name}"
        api.create_repo(repo_id=repo_id, repo_type="model", exist_ok=True, private=False)
        api.upload_folder(
            folder_path=str(args.adapter_dir),
            repo_id=repo_id,
            repo_type="model",
            commit_message="Upload bilingual PHQ-9 4-bit QLoRA PEFT adapter and model card",
        )
        print(f"Pushed adapter to https://huggingface.co/{repo_id}", flush=True)


if __name__ == "__main__":
    main()
