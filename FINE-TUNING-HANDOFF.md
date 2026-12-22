# Sortiton: Fine-tuning Handoff

Status: 22 December 2026. Companion document to the `sortiton analyze` feature.

## Goal

Fine-tune a small local LLM so that `sortiton analyze` produces **high-precision,
schema-valid suggestions** for cleaning music-library metadata, fully offline through
`llama-server`.

The model must turn a deterministic export chunk (TSV rows or library report text)
plus the active rules into this JSON object:

- `befunde` – findings (observations + suggestions, no automatic change)
- `regeln` – suggested rules for `my_rules.ini` (`artist`, `artist_regex`, `genre`,
  `protected`)
- `korrekturen` – per-file tag corrections with exact `path`, `feld`, `alt`, `neu`

Success is defined on held-out real chunks, not on speed alone:

1. **100 % parse/schema validity** (no failed chunks without retry).
2. **Zero harmful accepted suggestions** (hard gate): no lowercasing of stylized
   names, no dropped diacritics, no invented values/titles/paths, no empty deletion
   rules without clear evidence, no wrong track/disc formats.
3. **Precision of accepted fixes/rules ≥ 95 %** against human gold labels.
4. **Higher useful yield than the unfine-tuned Nemotron baseline** on real chunks
   (the baseline was very conservative: 0 accepted fixes/rules on 12 real chunks).
5. Runtime acceptable for the full library (~751 chunks): target ≤ current
   Nemotron latency, ideally ≤ Spark 4B latency (~8 s/chunk on the test machine).
6. Analyze stays **read-only** and deterministic validation remains the final gate;
   the fine-tuned model must not be trusted blindly.

## Current State (as of handoff)

Implementation (all completed and tested):

- `sortiton/features/analyze/prompt.py` – deterministic chunking (`--llm-chunk-chars`,
  default 8000 chars), schema limits, `PROMPT_VERSION = "4"`,
  `MAX_OUTPUT_TOKENS = 1536`.
- `sortiton/features/analyze/client.py` – OpenAI-compatible client via
  `urllib.request`, thinking request
  (`chat_template_kwargs: {"enable_thinking": true}`),
  `REASONING_BUDGET_TOKENS = 512`, retries, fallback for servers without thinking
  or schema support, per-chunk cache.
- `sortiton/features/analyze/validate.py` – deterministic validation of fixes,
  rules, findings; rejection reasons written to `verworfen.md`.
- `sortiton/features/analyze/export_reader.py` – export/report/active-rule reader.
- `sortiton/features/analyze/__init__.py` – CLI flow and output writers
  (`bericht.md`, `my_rules.vorschlag.ini`, `fixes.vorschlag.csv`, `verworfen.md`,
  `vorschlaege.json`).
- `sortiton/locales/en.py` / `de.py` – German and English prompts.
- Last full test run: `410 passed, 1 skipped`; optional real-GGUF test passes.

Installed models in `/home/weiting/.local/share/sortiton/models/`:

| File | Size | Role |
|---|---:|---|
| `Nemotron-3.5-Bolt-E4B-Q4_K_M.gguf` | 5.8 GB | **Primary base candidate** |
| `Spark-X2.6-4B-Q4_K_M.gguf` | 3.4 GB | **Fallback base candidate** |

Removed: Tholos-2B (hallucinations, poor budget behavior), Spark-X2.6-1.7B (many
schema/value errors), Ministral-3-3B-Instruct-2512 (no thinking template in this
GGUF, accepted wrong semantic changes).

Test artifacts:

- Synthetic fixture (12 tracks, 7 chunks): `~/.cache/sortiton/analyze-smoke/export2/`
- Real library export (1973 tracks, 751 chunks):
  `~/.cache/sortiton/real-export/`
- Real 12-chunk Nemotron output: `~/.cache/sortiton/real-out2/`
- Real active rules used for tests: `my_rules.ini` in the repo root
- LLM response cache: `cache_dir/llm` (default `SORTITON_DATA_DIR/cache/llm`,
  keyed by prompt version, prompts, schema, model, seed, chunk identity).

## Model Evaluation Summary

Synthetic 7-chunk fixture (`export2`, active rule context, thinking budget 512):

| Model | Time | Failed | Rules | Fixes | Findings | Rejected | Notes |
|---|---:|---:|---:|---:|---:|---:|---|
| Nemotron-3.5-Bolt-E4B | 64 s | 0 | 3 | 3 | 14 | 2 | Clean, best quality; real `reasoning_content` confirmed |
| Spark-X2.6-4B | 52 s | 0 | 0 | 1 | 10 | 2 | Clean but overly conservative |
| Spark-X2.6-1.7B | 36 s | 0 | 1 | 0 | 13 | 31 | Schema confusion, no-ops, invalid regex |
| Ministral-3-3B-Instruct-2512 | 23 s | 0 | 3 | 3 | 18 | 18 | No thinking support in template; debatable `Electronic → Electro` |
| Tholos-2B (removed) | 24–37 s | 0 | 4–7 | 4–5 | 11 | 3–9 | Many wrong cases (`Ado → ado`, copied active-rule values) |

Real library first 12 chunks (`--max-chunks 12`):

| Model | Time | Failed (first run) | Rules | Fixes | Findings | Rejected | Notes |
|---|---:|---:|---:|---:|---:|---:|---|
| Nemotron-3.5-Bolt-E4B | ~126 s | 1 (Chunk 10 Ado, transient) | 0 | 0 | 27 | 2 | Rerun with cache: 0 failed; conservative, no harmful output |
| Ministral-3-3B-Instruct-2512 | ~100 s | 1 (Chunk 10 Ado, transient) | 4 | 7 | 44 | 66 | Accepted `Ado = ado`, empty `[Genre] eurobeat =`, invented "(Remix)" title, wrong `track '' → 1/1` |

Recommendation:

- **Primary:** Nemotron-3.5-Bolt-E4B. Best instruction following, real thinking mode,
  clean output, sensible fixes/rules. Use this for fine-tuning if BF16/FP16 weights
  and PEFT/Unsloth/TRL support are available.
- **Fallback:** Spark-X2.6-4B. Clean and conservative; useful if Nemotron tooling,
  weights, or license is unsuitable. Needs positive examples for rules/fixes.
- **Do not use as base:** Tholos-2B, Spark-X2.6-1.7B, Ministral-3B (this GGUF).

Open observation: Chunk 10 (`Ado`, 45 rows) failed once with “no valid JSON” for
both Nemotron and Ministral, then succeeded on retry/direct probe. Investigate
whether this is a token-budget/truncation or timing issue before/while building
the dataset. Keep the existing retry path.

## Target Task Specification

Input at runtime (do not change silently):

- System prompt from `sortiton/locales/<lang>.py` (`analyze.prompt.system`), language
  `de` or `en`, `PROMPT_VERSION` currently `"4"`.
- User prompt: active rules block + task hint (`overview` or `rows`) + TSV data
  (columns from export, multi-value separator ` | `, track/disc as `1/3` etc.).
- Chunks are built deterministically by `prompt.build_chunks(export, 8000, lang)`:
  one overview chunk from report texts, then chunks grouped by album artist →
  artist → first path segment; a single overlong row gets its own chunk.
- JSON schema is sent as `response_format` with strict schema; `maxItems` for
  findings is `min(20, max(4, rows // 5))`, for fixes `min(80, max(4, rows))`,
  findings `maxLength` 400, paths/values 500, rules 200, protected max 20.
- Output language for free-text fields follows the report language; JSON keys stay
  exactly as specified (`befunde`, `regeln`, `korrekturen`, etc.).

Deterministic validation already enforces (independent of the model):

- Fix `path` exists in the export; `alt` matches the TSV cell (multi-value fields
  strict about ` | `); `neu` differs from `alt`; no contradictions for the same
  file/field; multi-value direction consistency.
- Rules must not be empty/no-op, must change at least one value in the library,
  valid regex/key, no conflicts with earlier suggestions or active rules, broad
  rules get warnings.
- Findings must reference valid category/field values; invalid entries are rejected
  with a reason in `verworfen.md`.

What validation **cannot** catch, and therefore what the model must learn:

- Semantic wrong direction/case: `Ado → ado`, `ELFENSJóN → ELFENSJON`,
  `Electronic → Electro`.
- Empty or destructive rule values (`[Genre] eurobeat = `), even though empty
  genre values are technically supported as deletion in rule parsing.
- Hallucinated content: `(Remix)` suffix, invented artist/album/year, wrong
  `track '' → 1/1`.
- Noisy no-ops and overview paths (`/home/weiting/Musik/...`) that are rejected
  but waste output budget.
- Assuming title/album names as artist rules (e.g. `[artist] RASEN = RASEN`).
- Copying values from active rules onto unrelated rows.
- Case sensitivity of stylized/VTuber names; preserving diacritics and non-Latin
  scripts exactly.
- Choosing one normalization direction per inconsistent pair, or reporting a
  finding instead of a risky correction.

## Fine-tuning Plan

### 1. Decide base and thinking policy first

- Verify that the chosen base has downloadable non-GGUF weights (safetensors,
  BF16/FP16) and that the chat template supports the runtime convention. The
  installed `.gguf` files are for inference only and are not suitable for classic
  QLoRA training.
- Recommended first training phase: **non-thinking SFT** on exact JSON completions
  (faster, cheaper, deterministic, easier to evaluate). The runtime prompt stays
  identical; if the model no longer emits `reasoning_content`, the client still
  works (it parses content JSON). If thinking is retained, it must be taught with
  verified reasoning traces, not raw unverified model output; keep the existing
  `--reasoning-budget 512` and fallback behavior. Changing this policy must be an
  explicit decision.
- If the base uses a different template variable than `enable_thinking`, either
  adapt the training/inference template or rely on the client's existing fallback;
  document the decision.

### 2. Build the dataset

Sources:

- Real export: 1973 rows, 751 chunks from `~/.cache/sortiton/real-export`
  (recreate with `sortiton.py export ~/Musik -o <dir>` if needed). Contains real
  Japanese/Korean/Unicode names, multi-value artists, missing fields, large groups
  such as Ado (45 rows), overview reports.
- Synthetic fixture `export2` with edge cases: casing, active-rule interference,
  multi-value separators, duplicates, wrong `track/disc`, missing genre.
- Add targeted synthetic cases for every observed failure: `Ado/ado`,
  `ELFENSJóN`, empty genre deletion, `(Remix)` hallucination, overview absolute
  paths, no-op rules, wrong-direction rules.

Labeling workflow:

1. Use the baseline models only to propose candidate labels; **human-review every
   accepted fix and rule**. Never train directly on unreviewed model outputs.
2. Derive obvious ground truths where a deterministic rule is unambiguous, but
   still review a sample. Build a style guide for ambiguous cases
   (case, punctuation, `&` vs `;`, genre canonical names, track/disc format).
3. Include **negative/abstention examples**: chunks whose correct answer is empty
   `korrekturen`/`regeln` (with or without findings). Teach “uncertain → finding,
   not fix/rule”.
4. Include active-rule context examples and both languages (`de`, `en`) with the
   exact current prompt text. Any prompt change requires bumping
   `PROMPT_VERSION` and regenerating everything.
5. Split **by group/artist**, not random rows, to prevent leakage: e.g. 80/10/10
   of groups, plus a separate curated real test set of ~100–200 chunks covering
   large and small groups, overview, and non-Latin scripts. Keep an untouched
   final test set.
6. Record provenance per record: export, language, chunk index/group, prompt
   version, labeler, review status.

Record format (runtime-identical messages):

```json
{
  "messages": [
    {"role": "system", "content": "<system_prompt(lang)>"},
    {"role": "user", "content": "<user_prompt(export, chunk, lang)>"},
    {"role": "assistant", "content": "{\"befunde\": [], \"regeln\": {\"artist\": {}, \"artist_regex\": {}, \"genre\": {}, \"protected\": []}, \"korrekturen\": []}"}
  ],
  "meta": {"lang": "de", "group": "...", "chunk_index": 12, "source": "real", "prompt_version": "4"}
}
```

Train with loss only on assistant tokens; keep prompt tokens masked. Preserve
Unicode and exact TSV strings. The JSON schema is enforced at inference via
`response_format` (llama.cpp grammar); if the training format needs the schema
visible in the prompt, that is a prompt change (version bump) and must be applied
consistently in app, eval, and dataset.

### 3. Training setup (starting points)

- Method: LoRA or QLoRA (PEFT + TRL; Unsloth if it supports the architecture).
- Quantization: 4-bit NF4 for QLoRA if VRAM-limited; target modules all linear
  layers (attention + MLP; check architecture-specific modules); rank 16–32,
  alpha 32–64, dropout 0.05.
- Sequence length: at least 4096, ideally 8192–12288 to cover real prompts
  (largest observed user chunk ~9k chars plus active rules) + up to 1536 output
  tokens. Use gradient checkpointing; packing optional (respect assistant masks).
- Optimizer/Schedule: AdamW, lr 1e-4–2e-4 (QLoRA), cosine schedule, warmup 3–5 %,
  weight decay 0.0–0.01, 1–3 epochs, effective batch size 8–32 via gradient
  accumulation. Early stopping on validation metrics.
- Hardware estimate: 4B class model QLoRA fits roughly 12–16 GB VRAM at reduced
  sequence length; full 8k context may need more or sequence bucketing. Record
  exact GPU/training time in the experiment log.
- Export: merge LoRA into base weights, convert to GGUF with llama.cpp tooling,
  quantize to Q4_K_M and/or Q5_K_M, test with `llama-server`. Store final artifact
  under `~/.local/share/sortiton/models/` and document license/attribution.

### 4. Evaluation harness

Run the existing deterministic validator on all predictions, then compare accepted
items against gold labels. Report per split (synthetic, held-out real, de/en):

- parse/schema valid rate, chunk failure rate, retry count, finish reasons
- accepted fixes/rules precision & recall vs gold
- **harmful suggestion rate** (must be 0 for accepted items on the hard gate)
- rejection rate and rejection categories (no-op, wrong path, invalid rule, ...)
- finding usefulness (sampled human rating)
- latency per chunk and projected full-library runtime (751 chunks)
- qualitative diff examples for false positives/negatives.

Baseline comparison: evaluate current Nemotron GGUF and Spark 4B GGUF on the exact
same test chunks with the exact same prompts/cache disabled or keyed separately.
Do not compare only aggregate counts; compare precision/harmfulness.

### 5. Integration and acceptance

Before replacing the recommended model:

- Full test suite green (`cd "/home/weiting/Dokumente/VS Code/Sortiton" &&
  .venv/bin/python -m pytest -q`).
- Optional real GGUF test passes:
  `SORTITON_TEST_LLM_GGUF=<model.gguf> .venv/bin/python -m pytest -q -m external tests/test_analyze.py::test_real_llama_gguf`
- End-to-end `sortiton analyze` on `export2` and real export with fresh data/out
  dirs; outputs parse into valid INI/CSV; rejected items are explained; no files
  modified; no auto-apply.
- Update README/model recommendation and keep only the models that are still
  recommended; delete experimental models/tests artifacts outside `/tmp`.

## Suggested First Steps

1. Confirm base weights/license/tooling and thinking policy for Nemotron; decide
   Spark 4B fallback threshold.
2. Reproduce real export and chunk dataset with current `PROMPT_VERSION = "4"`.
3. Create a small curated gold set (e.g. 100–200 chunks across failure cases and
   both languages) and the eval script reusing `validate.py`.
4. Record baseline metrics for unfine-tuned Nemotron and Spark 4B.
5. Train QLoRA SFT (start non-thinking), export GGUF, run eval and end-to-end
   `analyze`; iterate on data, not on prompt wording unless necessary.
6. Document final metrics, dataset version, training config, and model path.

## Constraints to Preserve

- `analyze` stays read-only; suggestions are never auto-applied.
- Deterministic validation stays independent of the LLM and remains the last gate.
- HTTP only through `urllib.request`; no new runtime dependencies for the app.
- No GUI/tasks imports from features; no `print`, `sys.exit`, or global `QUIET`
  in feature code.
- Keep all i18n keys present identically in `sortiton/locales/en.py` and `de.py`.
- Thinking stays enabled unless explicitly changed; client fallbacks stay intact.
- Bump `PROMPT_VERSION` on any prompt text change; invalidates cache.
- Downloaded models/data live outside `/tmp` (model dir:
  `~/.local/share/sortiton/models/`).
- Prefer token-efficient experiments; record results and keep test artifacts
  reproducible.
