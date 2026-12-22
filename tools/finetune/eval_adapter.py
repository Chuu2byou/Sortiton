#!/usr/bin/env python3
"""Evaluate a LoRA adapter on the held-out JSONL split.

Generates with the same chat template as training (thinking flag identical to
the runtime client), parses the JSON, and compares fixes/rules/findings against
the curated gold labels. This is a fast signal before the GGUF/llama-server
end-to-end evaluation.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
from peft import PeftModel
from transformers import (AutoConfig, AutoTokenizer, BitsAndBytesConfig,
                          Gemma4ForConditionalGeneration)


def load_jsonl(path: Path):
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def parse_assistant(text: str) -> dict | None:
    text = text.split("<turn|>")[0]
    if "<channel|>" in text:
        text = text.split("<channel|>")[-1]
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        return json.loads(text[start:end + 1])
    except Exception:
        return None


def fix_set(payload: dict) -> set[tuple]:
    result = set()
    for item in payload.get("korrekturen") or []:
        if not isinstance(item, dict):
            continue
        result.add((str(item.get("path", "")), str(item.get("feld", "")),
                    str(item.get("alt", "")), str(item.get("neu", ""))))
    return result


def rule_set(payload: dict) -> set[tuple]:
    result = set()
    rules = payload.get("regeln") or {}
    for section in ("artist", "artist_regex", "genre"):
        mapping = rules.get(section) or {}
        if isinstance(mapping, dict):
            for key, value in mapping.items():
                result.add((section, str(key), str(value)))
    protected = rules.get("protected") or []
    if isinstance(protected, list):
        for item in protected:
            result.add(("protected", str(item), ""))
    return result


def finding_set(payload: dict) -> set[tuple]:
    result = set()
    for item in payload.get("befunde") or []:
        if not isinstance(item, dict):
            continue
        result.add((str(item.get("kategorie", "")),
                    str(item.get("pfad", "")), str(item.get("feld", "")),
                    str(item.get("beobachtung", "")),
                    str(item.get("vorschlag", ""))))
    return result


def scores(pred: set, gold: set) -> dict:
    correct = len(pred & gold)
    return {
        "pred": len(pred), "gold": len(gold), "correct": correct,
        "precision": correct / len(pred) if pred else (1.0 if not gold else 0.0),
        "recall": correct / len(gold) if gold else 1.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model",
                        default=str(Path.home() / ".local/share/sortiton/models/"
                                    "NVIDIA-Nemotron-3.5-Bolt-E4B-BF16"))
    parser.add_argument("--adapter",
                        default=str(Path.home() / ".local/share/sortiton/finetune/"
                                    "nemotron-qlora-p5/adapter_best"))
    parser.add_argument("--data",
                        default=str(Path.home() / ".local/share/sortiton/finetune/"
                                    "dataset-sft-v1-p5/test.jsonl"))
    parser.add_argument("--out",
                        default=str(Path.home() / ".local/share/sortiton/finetune/"
                                    "eval-test-p5.jsonl"))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--max-new-tokens", type=int, default=2560)
    parser.add_argument("--enable-thinking", type=int, default=1)
    args = parser.parse_args()

    examples = load_jsonl(Path(args.data))
    if args.limit:
        examples = examples[:args.limit]
    print(f"examples={len(examples)}", flush=True)

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    quant = BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.bfloat16,
        bnb_4bit_use_double_quant=True)
    model_config = AutoConfig.from_pretrained(args.model,
                                              trust_remote_code=True)
    model_config.audio_config = None
    model_config.vision_config = None
    base = Gemma4ForConditionalGeneration.from_pretrained(
        args.model, config=model_config, quantization_config=quant,
        device_map="auto", dtype=torch.bfloat16,
        attn_implementation="sdpa")
    model = PeftModel.from_pretrained(base, args.adapter)
    model.eval()
    # The chat template ends an assistant turn with "<turn|>", which is not the
    # tokenizer's EOS token; stop there instead of generating until max tokens.
    stop_ids = [tokenizer.eos_token_id]
    turn_end = tokenizer.convert_tokens_to_ids("<turn|>")
    if turn_end is not None and turn_end >= 0:
        stop_ids.append(turn_end)

    totals = {
        "examples": 0, "valid": 0,
        "fix": {"pred": 0, "gold": 0, "correct": 0},
        "rule": {"pred": 0, "gold": 0, "correct": 0},
        "finding": {"pred": 0, "gold": 0, "correct": 0},
        "harmful_examples": 0, "harmful_items": 0,
    }
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as out:
        for index, example in enumerate(examples):
            messages = example["messages"]
            prompt_ids = tokenizer.apply_chat_template(
                messages[:2], tokenize=True, add_generation_prompt=True,
                enable_thinking=bool(args.enable_thinking))
            if not isinstance(prompt_ids, list):
                prompt_ids = list(prompt_ids["input_ids"])
            encoded = {
                "input_ids": torch.tensor([prompt_ids], dtype=torch.long,
                                          device="cuda"),
                "attention_mask": torch.ones((1, len(prompt_ids)),
                                             dtype=torch.long, device="cuda"),
            }
            with torch.no_grad():
                generated = model.generate(
                    **encoded, max_new_tokens=args.max_new_tokens,
                    do_sample=False, pad_token_id=tokenizer.pad_token_id or 0,
                    eos_token_id=stop_ids)
            new_tokens = generated[0][encoded["input_ids"].shape[1]:]
            text = tokenizer.decode(new_tokens, skip_special_tokens=False)
            payload = parse_assistant(text)
            gold = parse_assistant(messages[2]["content"]) or {}
            record = {"index": index, "meta": example.get("meta", {}),
                      "valid": payload is not None, "raw": text}
            if payload is not None:
                pfix, gfix = fix_set(payload), fix_set(gold)
                prule, grule = rule_set(payload), rule_set(gold)
                pfind, gfind = finding_set(payload), finding_set(gold)
                record.update({
                    "fix": scores(pfix, gfix),
                    "rule": scores(prule, grule),
                    "finding": scores(pfind, gfind),
                    "harmful_items": sorted(
                        [list(item) for item in pfix - gfix] +
                        [list(item) for item in prule - grule]),
                })
                totals["valid"] += 1
                for key, pred, gold_set in (("fix", pfix, gfix),
                                            ("rule", prule, grule),
                                            ("finding", pfind, gfind)):
                    totals[key]["pred"] += len(pred)
                    totals[key]["gold"] += len(gold_set)
                    totals[key]["correct"] += len(pred & gold_set)
                harmful = len((pfix - gfix) | (prule - grule))
                if harmful:
                    totals["harmful_examples"] += 1
                    totals["harmful_items"] += harmful
            totals["examples"] += 1
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
            print(json.dumps({"index": index, "valid": payload is not None,
                              "harmful": record.get("harmful_items", []),
                              "elapsed_meta": example.get("meta", {}).get("case")}),
                  flush=True)

    summary = {"examples": totals["examples"],
               "valid_rate": totals["valid"] / max(1, totals["examples"]),
               "harmful_examples": totals["harmful_examples"],
               "harmful_items": totals["harmful_items"]}
    for key in ("fix", "rule", "finding"):
        item = totals[key]
        summary[key] = {
            **item,
            "precision": item["correct"] / item["pred"] if item["pred"] else None,
            "recall": item["correct"] / item["gold"] if item["gold"] else None,
        }
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
