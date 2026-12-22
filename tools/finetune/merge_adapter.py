#!/usr/bin/env python3
"""Merge a LoRA adapter into a text-only BF16 checkpoint.

The audio/vision towers are dropped before loading and the merged model is
saved without them, which keeps the export small and matches the runtime task
(text-only JSON suggestions).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import torch
from peft import PeftModel
from transformers import (AutoConfig, AutoTokenizer,
                          Gemma4ForConditionalGeneration)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args()

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    config = AutoConfig.from_pretrained(args.model, trust_remote_code=True)
    config.audio_config = None
    config.vision_config = None
    print("loading text-only base (bf16, cpu) ...", flush=True)
    base = Gemma4ForConditionalGeneration.from_pretrained(
        args.model, config=config, dtype=torch.bfloat16,
        device_map="cpu", low_cpu_mem_usage=True,
        trust_remote_code=True, attn_implementation="sdpa")
    print("loading adapter ...", flush=True)
    model = PeftModel.from_pretrained(base, args.adapter)
    model = model.merge_and_unload()
    print("saving merged text-only checkpoint ...", flush=True)
    model.save_pretrained(out_dir, safe_serialization=True)
    tokenizer = AutoTokenizer.from_pretrained(args.model,
                                              trust_remote_code=True)
    tokenizer.save_pretrained(out_dir)
    source_template = Path(args.model) / "chat_template.jinja"
    if source_template.exists():
        (out_dir / "chat_template.jinja").write_bytes(
            source_template.read_bytes())
    print(f"saved {out_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
