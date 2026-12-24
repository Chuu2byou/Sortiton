# Audit-Pipeline (Dry-Run)

Stufe-1-Vorfilter und optionale Policy-/Juror-Prüfung für Sortiton. Die
Pipeline ist strikt lesend: Audiodateien, Tags und Exporte werden nicht
verändert, es wird kein Training gestartet und nichts heruntergeladen.
Geschrieben werden ausschließlich die Artefakte im angegebenen `--out`.

## Ablauf

```
Vorfilter (deterministisch, read-only)
  -> Allowlist / FS-Sanitizing / Regeln
  -> Routing: auto_suggest | review | ignored | allowlisted
  -> optional: Zero-Shot-Juror (nur bei review, nie automatisch als Fix)
  -> review_queue.jsonl / auto_suggest.jsonl / allowlisted.jsonl / summary.json
```

- **`auto_suggest`**: sicherer Vorschlag, keine automatische Anwendung.
- **`review`**: menschlich prüfen (auch nach Juror-Antwort `fix`).
- **`ignored`**: z. B. Dateisystem-Sanitizing (`:` -> `_`), kein Tag-Fix.
- **`allowlisted`**: explizit freigegebene unveränderliche Werte/Pfade.

## CLI

```bash
sortiton audit run <input> --out audit-out --no-llm
sortiton audit run data/val.jsonl --split val --out audit-out --no-llm
sortiton audit run library/ --input-format library --out audit-out --no-llm
sortiton audit run data/val.jsonl --out audit-out \
  --juror-url http://127.0.0.1:8099/v1/chat/completions
sortiton audit review audit-out/review_queue.jsonl \
  --feedback audit-out/feedback.jsonl
sortiton audit calibrate audit-out/feedback.jsonl
```

Interaktive Review-Antworten: `a` accept_fix, `k` reject_keep,
`w` needs_context, `s` skip, `q` quit. Bei `reject_keep` wird lediglich ein
getrennter Vorschlag `allowlist.proposed.toml` geschrieben; die aktive
Allowlist bleibt unverändert. `calibrate` meldet bei `< 30` Einträgen
`insufficient_data: true`.

## Konfiguration

- `config/audit_rules.default.toml`: Schwellwerte, Regeln, Kampagnen-Cap.
- `config/audit_allowlist.default.toml`: Artist-/Wert-/Unicode-/Paar-/
  Album-/Genre-Allowlisten.

Wichtige Eigenschaften:

- Fuzzy-Schwellen: `fuzzy_strict_ratio = 0.90` (`fuzzy`, auto_safe),
  `fuzzy_review_ratio = 0.80` (`fuzzy_review`, review). `Sayori`/`Sayuri`
  ergibt `0.8333` -> `fuzzy_review` -> review.
- Geschützt: Unterstrich/Wert-, Artist- und Genre-Fälle werden nur geprüft,
  nicht global auto-allowlisted.
- `unicode_typography`/`unicode_atypical`/`unicode_invisible`/
  `unicode_mixed_script`: immer review, Allowlist nur über explizite
  Codepoint-Einträge; Karten sind pro `(Feld, Codepoint, Wert)` dedupliziert.
  Pro Codepoint und Lauf greift `max_cards_per_char_per_run` (Default 20),
  verdrängte Karten werden in `summary.json` gezählt (`suppressed_cards`).
- `fs_sanitized` bleibt ignoriert; eine Separator- oder
  Sanitizer-Abweichung wird nicht doppelt als Karte und Ignored-Eintrag
  ausgegeben.
- `title_vs_filename`: `#` wird nicht entfernt; führende Tracknummern
  (`4 - `) werden bei der Dateinamenprüfung ignoriert. Der `*#..`-Fall
  bleibt review.
- Review-Queue-Einträge (Schema v1) enthalten `card_text`, `est_tokens`,
  `zone`, `p_fix`, `path_supports`, `paths`, `example_paths`, `reason`,
  `juror`-Snapshot, `force_review`.
- Feedback wird append-only als JSONL geschrieben; `p_fix` wird
  mitgeführt. Keine Netzwerkverbindung außer dem optional konfigurierten
  Juror; bei Timeout/HTTP-Fehler/ungültigem JSON wird fail-safe auf
  `review_keep` (review) gesetzt.

## Tests und Regression

```bash
PYTHONPATH=. python3 -m unittest tests.test_audit -v
```

Regression (Datensatz `dataset-p8-plus-mb-v2-compact`, aktueller Stand):

| Split | Chunks | Kandidaten | Zonen | FS ignoriert | Injektionen | Kernregeln |
|---|---:|---:|---|---:|---|---|
| val_mb_mangled | 5 | 45 | auto 10 / review 35 | 8 | 7/7 | spacing 2, cover 5, genre 2, track_dup 1, feat 1, unicode 24, case 2, fuzzy 2, disc 2, sek 2, diacritic 1, title_vs_filename 1 |
| val_mb | 10 | 55 | auto 14 / review 41 | 13 | - | cover 9, genre 2, track_dup 2, feat 1, unicode 33, genre_variant 2, disc 2, sek 3, title_vs_filename 1 |
| val_p8 | 7 (Overview ohne TSV übersprungen) | 37 | review 18 / auto 19 | 11 | - | multi_artist_separator 17, genre_variant 2, genre_group 1, track_dup 3, unicode 11, disc 1, feat 1, fuzzy_review 1 |

Zusatzprüfungen: `val_mb` Chunk 35 = 0 Kandidaten; `val_p8` Chunk 5/45
liefern `multi_artist_separator` (u. a. `AKINO | bless4` -> `AKINO; bless4`,
`Sān‐Z | HOYO‐MiX` -> `Sān‐Z; HOYO‐MiX`) ohne doppelten Ignored-Eintrag.

## Modulstruktur

- `config.py` – TOML laden, Defaults mischen, validieren
- `prefilter.py` – deterministische Regeln und TSV-Parser
- `inputs.py` – JSONL/TSV/Library-Adapter
- `routing.py` – Allowlist, `p_fix`, Zonen, Juror-Finalisierung
- `juror.py` – optionaler OpenAI-kompatibler Juror mit fail-safe
- `models.py` – Schema v1, IDs, Karten, Feedback
- `review.py` – interaktive Review-Queue, Allowlist-Vorschlag, Kalibrierung
- `pipeline.py` – Orchestrierung und read-only Outputs
- `cli.py` – `sortiton audit run|review|calibrate`
