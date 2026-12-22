# Fine-tuning the `sortiton analyze` model

This directory contains the local QLoRA SFT pipeline for the Nemotron base
model. Many scripts default to paths under `~/.local/share/sortiton/`; override
them with the CLI flags shown below.

## Environment

- Python venv: `~/.venvs/sortiton-ft` (Python 3.14, torch 2.14 + ROCm 7.2,
  transformers 5.27, peft 0.22, trl 1.20, bitsandbytes 0.51), GPU: RX 7800 XT
  (17 GB VRAM, gfx1101).
- Base weights (BF16 safetensors, not the GGUF used for inference):
  `nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-BF16` in
  `~/.local/share/sortiton/models/NVIDIA-Nemotron-3.5-Bolt-E4B-BF16/`.
- Export used for the dataset: `~/.cache/sortiton/real-export`.

## Steps

1. Build the SFT dataset from the real export (both `de` and `en`):

   ```bash
   ~/.venvs/sortiton-ft/bin/python tools/finetune/make_dataset.py \
       --export ~/.cache/sortiton/real-export \
       --out ~/.local/share/sortiton/finetune/dataset-sft-v1-p5
   ```

   Records are runtime-identical chat messages plus `meta` (language, group,
   chunk index, case, source, prompt version). Ground truth is derived
   deterministically from the chunk with the real `Validator`, never from
   unreviewed model output. Splits are by album-artist group.

2. Train QLoRA (4-bit NF4, text-only config, <|think|> policy like runtime):

   ```bash
   ~/.venvs/sortiton-ft/bin/python tools/finetune/train_qlora.py \
       --model ~/.local/share/sortiton/models/NVIDIA-Nemotron-3.5-Bolt-E4B-BF16 \
       --data ~/.local/share/sortiton/finetune/dataset-sft-v1-p5 \
       --out ~/.local/share/sortiton/finetune/nemotron-qlora-p5 \
       --epochs 1 --micro-batch 1 --grad-accum 8 --max-length 6656 \
       --eval-every 12
   ```

   LoRA targets are the language-model linear projections only; the audio and
   vision towers are removed while loading. Loss is computed only on assistant
   tokens (`labels = -100` on the prompt). `adapter_best` / `adapter_final` and
   `train_log.jsonl` / `summary.json` are written under `--out`.

3. Evaluate the adapter on the held-out test split:

   ```bash
   ~/.venvs/sortiton-ft/bin/python tools/finetune/eval_adapter.py \
       --adapter ~/.local/share/sortiton/finetune/nemotron-qlora-p5/adapter_best
   ```

4. Merge the adapter into a text-only BF16 checkpoint (audio/vision towers are
   dropped), then convert to GGUF and quantize:

   ```bash
   ~/.venvs/sortiton-ft/bin/python tools/finetune/merge_adapter.py \
       --model ~/.local/share/sortiton/models/NVIDIA-Nemotron-3.5-Bolt-E4B-BF16 \
       --adapter ~/.local/share/sortiton/finetune/nemotron-qlora-p5/adapter_best \
       --out ~/.local/share/sortiton/models/Nemotron-3.5-Bolt-E4B-Sortiton-BF16
   ```

   GGUF conversion needs llama.cpp master (`convert_hf_to_gguf.py` and
   `convert_lora_to_gguf.py`), e.g. a sparse clone at `/tmp/llama.cpp-src`.
   Convert the text-only checkpoint and quantize the result with
   `llama-quantize` (Q4_K_M).

## Key decisions

- Runtime sends `chat_template_kwargs: {"enable_thinking": true}` and the client
  falls back if a server rejects it. Training therefore also uses
  `enable_thinking=True`, so the prompt is byte-identical to runtime. SFT
  targets contain the JSON answer only (no synthetic reasoning trace).
- Vision/audio towers are not needed for this text task and are excluded from
  training and from the final export.
- The dataset is built for `PROMPT_VERSION = "5"` (packed chunks with a
  `gruppe` column, empty-genre rules rejected). Any change to the prompt text
  requires a version bump and a dataset rebuild.
- `eval_adapter.py` treats any predicted fix/rule not present in the gold label
  as harmful (conservative); the deterministic `Validator` remains the runtime
  gate.

## Results

To be filled in after training (validation loss, test validity/precision,
GGUF quant size, llama-server end-to-end run).
