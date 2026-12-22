#!/usr/bin/env python3
"""QLoRA SFT for the Sortiton analyze prompt/JSON task.

Runtime-identical messages are tokenized with the model's own chat template
(``enable_thinking=True``) and only the assistant JSON (plus its ``<turn|>``
terminator) is supervised.  The vision/audio towers stay frozen; LoRA adapters
are attached only to the language-model attention/MLP projections.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import torch
from torch.utils.data import DataLoader, Dataset

REPO = Path(__file__).resolve().parents[2]
TARGET_SUFFIXES = ("q_proj", "k_proj", "v_proj", "o_proj",
                   "gate_proj", "up_proj", "down_proj")


@dataclass
class Config:
    model: str
    data: str
    out: str
    epochs: float = 2.0
    lr: float = 2e-4
    micro_batch: int = 1
    grad_accum: int = 8
    max_length: int = 6144
    lora_r: int = 16
    lora_alpha: int = 32
    lora_dropout: float = 0.05
    warmup_ratio: float = 0.03
    weight_decay: float = 0.0
    seed: int = 20261222
    limit: int = 0
    eval_every: int = 100
    enable_thinking: bool = True
    attn_implementation: str = "sdpa"


def encode_example(tokenizer, messages: list[dict],
                   enable_thinking: bool) -> dict:
    full = tokenizer.apply_chat_template(
        messages, tokenize=True, add_generation_prompt=False,
        enable_thinking=enable_thinking)
    prompt = tokenizer.apply_chat_template(
        messages[:-1], tokenize=True, add_generation_prompt=True,
        enable_thinking=enable_thinking)
    full_ids = list(full["input_ids"])
    prompt_ids = list(prompt["input_ids"])
    if full_ids[:len(prompt_ids)] != prompt_ids:
        raise ValueError("prompt is not a prefix of the full conversation")
    labels = [-100] * len(prompt_ids) + full_ids[len(prompt_ids):]
    return {"input_ids": full_ids,
            "attention_mask": [1] * len(full_ids),
            "labels": labels}


def tokenize_split(tokenizer, path: Path, enable_thinking: bool,
                   max_length: int, limit: int) -> tuple[list[dict], int]:
    examples: list[dict] = []
    skipped = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        encoded = encode_example(tokenizer, record["messages"],
                                 enable_thinking)
        if len(encoded["input_ids"]) > max_length:
            skipped += 1
            continue
        encoded["meta"] = record["meta"]
        examples.append(encoded)
        if limit and len(examples) >= limit:
            break
    return examples, skipped


class TokenizedDataset(Dataset):
    def __init__(self, examples: list[dict]):
        self.examples = examples

    def __len__(self) -> int:
        return len(self.examples)

    def __getitem__(self, index: int) -> dict:
        return self.examples[index]


def make_collator(pad_id: int):
    def collate(batch: list[dict]) -> dict[str, torch.Tensor]:
        max_len = max(len(item["input_ids"]) for item in batch)
        input_ids = torch.full((len(batch), max_len), pad_id, dtype=torch.long)
        attention_mask = torch.zeros((len(batch), max_len), dtype=torch.long)
        labels = torch.full((len(batch), max_len), -100, dtype=torch.long)
        for row, item in enumerate(batch):
            length = len(item["input_ids"])
            input_ids[row, :length] = torch.tensor(item["input_ids"])
            attention_mask[row, :length] = torch.tensor(item["attention_mask"])
            labels[row, :length] = torch.tensor(item["labels"])
        return {"input_ids": input_ids, "attention_mask": attention_mask,
                "labels": labels}
    return collate


def lora_target_modules(model) -> list[str]:
    targets: list[str] = []
    for name, module in model.named_modules():
        if not isinstance(module, torch.nn.Linear):
            continue
        if ".language_model." not in name:
            continue
        if name.rsplit(".", 1)[-1] in TARGET_SUFFIXES:
            targets.append(name)
    if not targets:
        raise RuntimeError("no language-model target modules found")
    return sorted(targets)


def forward_loss(model, batch: dict[str, torch.Tensor]) -> torch.Tensor:
    """Compute the loss only over the assistant-position logits."""
    labels = batch["labels"]
    counts = (labels != -100).sum(dim=1)
    keep = int(counts.max().item()) + 1
    keep = max(1, min(keep, labels.shape[1]))
    labels_kept = labels[:, -keep:]
    outputs = model(
        input_ids=batch["input_ids"],
        attention_mask=batch["attention_mask"],
        labels=labels_kept,
        logits_to_keep=keep,
    )
    return outputs.loss


def evaluate(model, loader, device: torch.device) -> float:
    model.eval()
    total_loss = 0.0
    batches = 0
    with torch.no_grad():
        for batch in loader:
            batch = {key: value.to(device) for key, value in batch.items()}
            with torch.autocast(device_type="cuda", dtype=torch.bfloat16):
                loss = forward_loss(model, batch)
            total_loss += float(loss.detach().float())
            batches += 1
    model.train()
    return total_loss / max(1, batches)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path)
    parser.add_argument("--model")
    parser.add_argument("--data", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--epochs", type=float)
    parser.add_argument("--lr", type=float)
    parser.add_argument("--micro-batch", type=int)
    parser.add_argument("--grad-accum", type=int)
    parser.add_argument("--max-length", type=int)
    parser.add_argument("--lora-r", type=int)
    parser.add_argument("--lora-alpha", type=int)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--eval-every", type=int)
    args = parser.parse_args()
    config = Config(**json.loads(args.config.read_text())) if args.config \
        else Config(model="", data="", out="")
    overrides = {
        "model": args.model, "data": args.data, "out": args.out,
        "epochs": args.epochs, "lr": args.lr, "micro_batch": args.micro_batch,
        "grad_accum": args.grad_accum, "max_length": args.max_length,
        "lora_r": args.lora_r, "lora_alpha": args.lora_alpha,
        "limit": args.limit, "eval_every": args.eval_every,
    }
    for key, value in overrides.items():
        if value is not None:
            setattr(config, key, value)
    out_dir = Path(config.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "config.json").write_text(
        json.dumps(asdict(config), indent=2, default=str) + "\n", encoding="utf-8")

    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF",
                          "expandable_segments:True")
    random.seed(config.seed)
    torch.manual_seed(config.seed)
    device = torch.device("cuda")
    print(f"device={torch.cuda.get_device_name(0)} "
          f"mem={torch.cuda.get_device_properties(0).total_memory / 1e9:.1f}GB",
          flush=True)

    from transformers import (AutoConfig, AutoTokenizer, BitsAndBytesConfig,
                              Gemma4ForConditionalGeneration)
    tokenizer = AutoTokenizer.from_pretrained(config.model,
                                              trust_remote_code=True)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    data_dir = Path(config.data)
    train_examples, skipped_train = tokenize_split(
        tokenizer, data_dir / "train.jsonl", config.enable_thinking,
        config.max_length, config.limit)
    val_examples, skipped_val = tokenize_split(
        tokenizer, data_dir / "val.jsonl", config.enable_thinking,
        config.max_length, min(config.limit, 200) if config.limit else 200)
    print(f"train={len(train_examples)} (skipped {skipped_train}) "
          f"val={len(val_examples)} (skipped {skipped_val})", flush=True)
    if not train_examples:
        raise SystemExit("no training examples")
    max_len = max(len(item["input_ids"]) for item in train_examples)
    print(f"max train tokens={max_len}", flush=True)

    quant_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True,
    )
    load_started = time.time()
    model_config = AutoConfig.from_pretrained(config.model,
                                              trust_remote_code=True)
    model_config.audio_config = None
    model_config.vision_config = None
    model = Gemma4ForConditionalGeneration.from_pretrained(
        config.model,
        config=model_config,
        quantization_config=quant_config,
        dtype=torch.bfloat16,
        device_map={"": 0},
        low_cpu_mem_usage=True,
        trust_remote_code=True,
        attn_implementation=config.attn_implementation,
    )
    model.config.use_cache = False
    print(f"model loaded in {time.time() - load_started:.1f}s", flush=True)

    from peft import LoraConfig, get_peft_model
    for parameter in model.parameters():
        parameter.requires_grad = False
    model.gradient_checkpointing_enable(
        gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    targets = lora_target_modules(model)
    print(f"LoRA targets: {len(targets)} modules, e.g. {targets[:3]}",
          flush=True)
    lora_config = LoraConfig(
        r=config.lora_r,
        lora_alpha=config.lora_alpha,
        lora_dropout=config.lora_dropout,
        bias="none",
        task_type="CAUSAL_LM",
        target_modules=targets,
    )
    model = get_peft_model(model, lora_config)
    trainable = sum(p.numel() for p in model.parameters()
                    if p.requires_grad)
    total = sum(p.numel() for p in model.parameters())
    print(f"trainable params: {trainable:,} / {total:,} "
          f"({100 * trainable / total:.3f}%)", flush=True)

    collate = make_collator(tokenizer.pad_token_id)
    val_loader = DataLoader(
        TokenizedDataset(val_examples), batch_size=config.micro_batch,
        shuffle=False, collate_fn=collate) if val_examples else None

    optimizer = torch.optim.AdamW(
        [parameter for parameter in model.parameters()
         if parameter.requires_grad],
        lr=config.lr, betas=(0.9, 0.95), weight_decay=config.weight_decay)
    trainable_params = sum(1 for p in model.parameters() if p.requires_grad)
    micro_per_epoch = math.ceil(len(train_examples) / config.micro_batch)
    total_micro = int(math.ceil(micro_per_epoch * config.epochs))
    steps_per_epoch = math.ceil(micro_per_epoch / config.grad_accum)
    total_steps = max(1, int(math.ceil(
        steps_per_epoch * config.epochs)))
    warmup_steps = max(1, int(total_steps * config.warmup_ratio))

    def lr_lambda(step: int) -> float:
        if step < warmup_steps:
            return (step + 1) / warmup_steps
        progress = (step - warmup_steps) / max(1, total_steps - warmup_steps)
        return 0.5 * (1.0 + math.cos(math.pi * min(1.0, progress)))

    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)
    print(f"micro_per_epoch={micro_per_epoch} total_micro={total_micro} "
          f"total_steps={total_steps} warmup={warmup_steps} "
          f"trainable_tensors={trainable_params}", flush=True)

    model.train()
    global_step = 0
    micro_step = 0
    best_val = float("inf")
    log_path = out_dir / "train_log.jsonl"
    log_handle = log_path.open("w", encoding="utf-8")

    def log(record: dict) -> None:
        log_handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        log_handle.flush()

    started = time.time()
    order = list(range(len(train_examples)))
    random.shuffle(order)
    position = 0
    while global_step < total_steps:
        optimizer.zero_grad(set_to_none=True)
        accumulated = 0
        loss_sum = 0.0
        while accumulated < config.grad_accum and micro_step < total_micro:
            if position >= len(order):
                random.shuffle(order)
                position = 0
            batch_items = []
            for _ in range(config.micro_batch):
                if position >= len(order):
                    random.shuffle(order)
                    position = 0
                batch_items.append(train_examples[order[position]])
                position += 1
            batch = collate(batch_items)
            batch = {key: value.to(device) for key, value in batch.items()}
            with torch.autocast(device_type="cuda", dtype=torch.bfloat16):
                loss = forward_loss(model, batch) / config.grad_accum
            loss.backward()
            loss_sum += float(loss.detach().float()) * config.grad_accum
            accumulated += 1
            micro_step += 1
        if accumulated == 0:
            break
        torch.nn.utils.clip_grad_norm_(
            [p for p in model.parameters() if p.requires_grad], 1.0)
        optimizer.step()
        scheduler.step()
        global_step += 1
        elapsed = time.time() - started
        if global_step % 10 == 0 or global_step == total_steps:
            record = {
                "step": global_step, "total_steps": total_steps,
                "loss": loss_sum / max(1, accumulated),
                "lr": scheduler.get_last_lr()[0],
                "elapsed_s": round(elapsed, 1),
                "s_per_step": round(elapsed / global_step, 2),
                "vram_gb": round(torch.cuda.max_memory_allocated() / 1e9, 2),
            }
            print(json.dumps(record), flush=True)
            log(record)
        if config.eval_every and global_step % config.eval_every == 0 and \
                val_loader is not None:
            val_loss = evaluate(model, val_loader, device)
            print(json.dumps({"step": global_step, "val_loss": val_loss}),
                  flush=True)
            log({"step": global_step, "val_loss": val_loss})
            if val_loss < best_val:
                best_val = val_loss
                model.save_pretrained(out_dir / "adapter_best")
                log({"step": global_step, "saved": "adapter_best",
                     "val_loss": val_loss})
    log_handle.close()
    model.save_pretrained(out_dir / "adapter_final")
    (out_dir / "summary.json").write_text(json.dumps({
        "global_step": global_step, "total_steps": total_steps,
        "best_val": best_val, "elapsed_s": round(time.time() - started, 1),
        "config": asdict(config),
    }, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print("training finished", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
