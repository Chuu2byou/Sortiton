"""The analyze feature: local LLM suggestions for an existing export folder."""

from __future__ import annotations

import csv
import io
import json
import math
from dataclasses import dataclass
from pathlib import Path

from ... import config, external, i18n, output
from ...cancel import NO_CANCEL, Cancelled
from ...fileops import atomic_write_text
from ...files import canonical_path, free_path
from ...paths import PathProblem
from ..base import (CmdArgs, Feature, Option, Requirement, resolve_args,
                    validate_feature_paths)
from . import client, export_reader, prompt, validate

DEFAULT_LLM_URL = "http://127.0.0.1:8080/v1"
OUTPUT_NAMES = ("bericht.md", "my_rules.vorschlag.ini", "fixes.vorschlag.csv",
                "verworfen.md", "vorschlaege.json")


@dataclass(frozen=True)
class FailedChunk:
    """A chunk whose request failed permanently."""

    chunk: int
    group: str
    reason: str


def _text(value: object) -> str:
    """Trimmed text of an optional option value."""
    return "" if value is None else str(value).strip()


def _validate_numbers(args: object) -> bool:
    """Check finite ints and option bounds; normalise values to int."""
    for option in FEATURE.options:
        if option.kind != "int":
            continue
        if option.minimum is None and option.maximum is None:
            continue
        value = getattr(args, option.name, None)
        if value is None:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            output.message(i18n.t("analyze.error.number", option=option.name))
            return False
        if not math.isfinite(number) or not number.is_integer():
            output.message(i18n.t("analyze.error.number", option=option.name))
            return False
        if option.minimum is not None and number < option.minimum:
            output.message(i18n.t("analyze.error.minimum", option=option.name,
                                  minimum=option.minimum))
            return False
        if option.maximum is not None and number > option.maximum:
            output.message(i18n.t("analyze.error.maximum", option=option.name,
                                  maximum=option.maximum))
            return False
        setattr(args, option.name, int(number))
    return True


def _findings_by_chunk(result: validate.ValidationResult
                       ) -> dict[int, list[validate.Finding]]:
    grouped: dict[int, list[validate.Finding]] = {}
    for finding in result.findings:
        grouped.setdefault(finding.chunk, []).append(finding)
    return grouped


def _finding_line(finding: validate.Finding, lang: str) -> str:
    path = f"`{finding.path}`" if finding.path else "—"
    field = (i18n.t_in(lang, "analyze.output.finding_field",
                       field=finding.field) if finding.field else "")
    observation = finding.observation or "—"
    suggestion = finding.suggestion or "—"
    return i18n.t_in(lang, "analyze.output.finding", category=finding.category,
                     path=path, field=field, observation=observation,
                     suggestion=suggestion)


def _rule_summary(section: str, key: str, value: str, lang: str) -> str:
    if section == "protected":
        return i18n.t_in(lang, "analyze.output.verworfen.protected_summary",
                         rule=key)
    return i18n.t_in(lang, "analyze.output.verworfen.rule_summary",
                     section=section, rule=key, value=value)


def _rejected_summary(rejected: validate.Rejected, lang: str) -> str:
    item = rejected.item
    if rejected.kind == "fix":
        return i18n.t_in(
            lang, "analyze.output.verworfen.fix_summary",
            path=item.get("path", ""), field=item.get("field", ""),
            old=item.get("old", ""), new=item.get("new", ""))
    if rejected.kind == "rule":
        return _rule_summary(item.get("section", ""), item.get("key", ""),
                             item.get("value", ""), lang)
    if rejected.kind == "finding":
        return i18n.t_in(
            lang, "analyze.output.verworfen.finding_summary",
            path=item.get("path", ""), field=item.get("field", ""),
            observation=item.get("observation", item.get("beobachtung", "")))
    return i18n.t_in(lang, "analyze.output.verworfen.generic_summary")


def _build_outputs(export: export_reader.ExportData,
                   result: validate.ValidationResult,
                   chunks: list[prompt.Chunk],
                   failed_chunks: list[FailedChunk], model: str, lang: str,
                   cache_hits: int) -> dict[str, str]:
    """Build the five output files as text."""
    grouped = _findings_by_chunk(result)
    report = [
        i18n.t_in(lang, "analyze.output.report.title"), "",
        i18n.t_in(lang, "analyze.output.report.meta",
                  export=str(export.export_dir), model=model,
                  chunks=len(chunks), failed=len(failed_chunks)),
        i18n.t_in(lang, "analyze.output.report.note_alt"), "",
    ]
    reported: set[int] = set()
    for chunk in chunks:
        findings = grouped.get(chunk.chunk_index, [])
        if chunk.kind == "overview":
            report.append(i18n.t_in(lang, "analyze.output.report.overview_heading",
                                    chunk=chunk.chunk_index))
            if findings:
                report.extend(_finding_line(item, lang) for item in findings)
            else:
                report.append(i18n.t_in(lang, "analyze.output.report.no_findings"))
            report.append("")
            reported.add(chunk.chunk_index)
    for chunk in chunks:
        if chunk.chunk_index in reported:
            continue
        findings = grouped.get(chunk.chunk_index, [])
        if not findings:
            continue
        report.append(i18n.t_in(lang, "analyze.output.report.chunk_heading",
                                chunk=chunk.chunk_index,
                                label=chunk.group_label or "—"))
        report.extend(_finding_line(item, lang) for item in findings)
        report.append("")
    # Findings that do not belong to a selected chunk (defensive).
    leftover = [item for item in result.findings if item.chunk not in reported
                and item.chunk not in {chunk.chunk_index for chunk in chunks}]
    if leftover:
        report.append(i18n.t_in(lang, "analyze.output.report.other_heading"))
        report.extend(_finding_line(item, lang) for item in leftover)
        report.append("")
    if result.warnings:
        report.append(i18n.t_in(lang, "analyze.output.report.warnings_heading"))
        for warning in result.warnings:
            value_text = (f" → `{warning.value}`" if warning.value else "")
            examples = ", ".join(f"`{example}`" for example in warning.examples)
            report.append(i18n.t_in(
                lang, "analyze.output.report.warning",
                section=warning.section, rule=warning.key, value=value_text,
                examples=examples))
        report.append("")
    if failed_chunks:
        report.append(i18n.t_in(lang, "analyze.output.report.failed_heading"))
        for failed in failed_chunks:
            report.append(i18n.t_in(
                lang, "analyze.output.report.failed",
                chunk=failed.chunk, reason=failed.reason))
        report.append("")
    report_text = "\n".join(report).rstrip() + "\n"

    ini_text = validate.format_rules_ini(
        result.rules, i18n.t_in(lang, "analyze.output.ini_comment"))

    csv_buffer = io.StringIO()
    writer = csv.writer(csv_buffer, delimiter=";", lineterminator="\n")
    writer.writerow(["path", "feld", "alt", "neu"])
    for fix in result.fixes:
        writer.writerow([fix.path, fix.field, fix.old, fix.new])
    csv_text = csv_buffer.getvalue()

    verworfen = [i18n.t_in(lang, "analyze.output.verworfen.title"), ""]
    if not result.rejected and not failed_chunks:
        verworfen.append(i18n.t_in(lang, "analyze.output.verworfen.none"))
    for rejected in result.rejected:
        kind = i18n.t_in(lang, f"analyze.output.kind.{rejected.kind}")
        source = i18n.t_in(lang, f"analyze.output.source.{rejected.source}")
        reason = i18n.t_in(lang, rejected.reason, **rejected.params)
        verworfen.append(i18n.t_in(
            lang, "analyze.output.verworfen.entry", kind=kind,
            chunk=rejected.chunk, source=source,
            summary=_rejected_summary(rejected, lang), reason=reason))
    if failed_chunks:
        if result.rejected:
            verworfen.append("")
        verworfen.append(i18n.t_in(lang, "analyze.output.verworfen.failed_heading"))
        for failed in failed_chunks:
            verworfen.append(i18n.t_in(
                lang, "analyze.output.report.failed",
                chunk=failed.chunk, reason=failed.reason))
    verworfen_text = "\n".join(verworfen).rstrip() + "\n"

    payload = {
        "version": 1,
        "prompt_version": prompt.PROMPT_VERSION,
        "export": str(export.export_dir),
        "model": model,
        "chunks": len(chunks),
        "accepted": {
            "findings": [
                {"chunk": item.chunk, "category": item.category,
                 "path": item.path, "field": item.field,
                 "observation": item.observation, "suggestion": item.suggestion}
                for item in result.findings
            ],
            "rules": [
                {"chunk": item.chunk, "section": item.section,
                 "key": item.key, "value": item.value}
                for item in result.rules
            ],
            "fixes": [
                {"chunk": item.chunk, "path": item.path, "field": item.field,
                 "old": item.old, "new": item.new}
                for item in result.fixes
            ],
        },
        "rejected": [
            {"chunk": item.chunk, "kind": item.kind, "source": item.source,
             "reason": item.reason, "params": item.params, "item": item.item}
            for item in result.rejected
        ],
        "warnings": [
            {"chunk": item.chunk, "section": item.section, "key": item.key,
             "value": item.value, "examples": list(item.examples)}
            for item in result.warnings
        ],
        "failed_chunks": [
            {"chunk": item.chunk, "group": item.group, "reason": item.reason}
            for item in failed_chunks
        ],
    }
    json_text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    return {
        "bericht.md": report_text,
        "my_rules.vorschlag.ini": ini_text,
        "fixes.vorschlag.csv": csv_text,
        "verworfen.md": verworfen_text,
        "vorschlaege.json": json_text,
    }


def _write_output_files(outdir: Path, texts: dict[str, str],
                        created_here: bool) -> None:
    """Write all output files atomically; clean up a failed write."""
    written: list[Path] = []
    try:
        outdir.mkdir(parents=True, exist_ok=True)
        for name, text in texts.items():
            target = outdir / name
            atomic_write_text(target, text)
            written.append(target)
    except BaseException:
        for target in written:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
        if created_here:
            try:
                outdir.rmdir()
            except OSError:
                pass
        raise


def cmd_analyze(args: CmdArgs) -> int:
    """Analyse an export folder with a local LLM and write suggestions."""
    output.require_run_context()
    values = resolve_args(FEATURE, args)
    cancel = getattr(values, "cancel", None) or NO_CANCEL

    if not _validate_numbers(values):
        return 2

    gguf_text = _text(values.llm_gguf)
    raw_url = getattr(values, "llm_url", None)
    url_explicit = raw_url is not None and str(raw_url).strip() != ""
    if gguf_text and url_explicit:
        output.message(i18n.t("analyze.error.conflict_url_gguf"))
        return 2

    export_text = _text(values.export_dir)
    if not export_text:
        output.message(i18n.t("analyze.error.export_dir", path=values.export_dir or ""))
        return 2
    try:
        export_dir = canonical_path(export_text)
        if not export_dir.is_dir():
            output.message(i18n.t("analyze.error.export_dir", path=export_dir))
            return 2
    except (OSError, RuntimeError, ValueError):
        output.message(i18n.t("analyze.error.export_dir", path=values.export_dir))
        return 2

    raw_output = _text(values.output)
    try:
        if raw_output:
            outdir = Path(raw_output).expanduser()
        else:
            outdir = free_path(export_dir.with_name(export_dir.name + "-vorschlaege"))
        problem = validate_feature_paths(FEATURE, values, output_path=outdir)
        if problem is not None:
            if problem == PathProblem.TARGET_IN_SOURCE:
                output.message(i18n.t("analyze.error.output_inside_export",
                                      path=outdir))
            else:
                output.message(i18n.t("analyze.error.output_path", path=outdir))
            return 2
    except (OSError, RuntimeError, ValueError) as error:
        output.message(i18n.t("analyze.error.output_path", path=raw_output,
                              error=error))
        return 2

    try:
        if outdir.exists():
            if not outdir.is_dir() or any(outdir.iterdir()):
                output.message(i18n.t("analyze.error.output_not_empty",
                                      path=outdir))
                return 2
            created_here = False
        else:
            created_here = True
    except OSError as error:
        output.message(i18n.t("analyze.error.output_path", path=outdir,
                              error=error))
        return 2

    lang = (values.report_lang if values.report_lang in ("en", "de")
            else i18n.get_language())
    try:
        export = export_reader.read_export(export_dir, lang)
    except export_reader.ExportError as error:
        output.message(i18n.t(error.key, **error.params))
        return 2

    all_chunks = prompt.build_chunks(export, int(values.llm_chunk_chars), lang)
    chunks = (all_chunks[:int(values.max_chunks)]
              if int(values.max_chunks) > 0 else all_chunks)
    system = prompt.system_prompt(lang)
    jobs: list[tuple[prompt.Chunk, dict, str]] = []
    for chunk in chunks:
        schema = prompt.build_schema(*prompt.schema_limits(chunk))
        user = prompt.user_prompt(export, chunk, lang)
        if not prompt.fits_budget(system, user, int(values.llm_ctx)):
            output.message(i18n.t("analyze.error.budget", ctx=int(values.llm_ctx)))
            return 2
        jobs.append((chunk, schema, user))

    gguf_path: Path | None = None
    if gguf_text:
        missing = external.missing(FEATURE, values)
        if missing:
            output.message(external.format_missing(missing))
            return 2
        gguf_path = Path(gguf_text).expanduser()
        if not gguf_path.is_file():
            output.message(i18n.t("analyze.error.gguf", path=gguf_path))
            return 2

    output.banner(i18n.t("analyze.title"), True)
    output.message(i18n.t("analyze.config.source", path=export_dir))
    output.message(i18n.t("analyze.config.output", path=outdir))
    if export.skipped_rows:
        output.message(i18n.t("analyze.skipped_rows", count=export.skipped_rows))

    cache_root = (None if values.no_cache
                  else config.current_paths().cache_dir / "llm")
    server: client.ManagedLlamaServer | None = None
    server_started = False
    failed_chunks: list[FailedChunk] = []
    cache_hits = 0
    validator = validate.Validator(validate.build_index(export),
                                   export.active_rules)
    try:
        if gguf_path is not None:
            server = client.ManagedLlamaServer(
                gguf_path, int(values.llm_ctx), cancel,
                reasoning_budget=int(values.llm_reasoning_budget))
            server.start()
            server_started = True
            base_url = server.base_url
            output.message(i18n.t("analyze.server.start", url=base_url,
                                  model=str(values.llm_model)))
            stat = gguf_path.stat()
            identity = (f"gguf:{gguf_path.resolve()}:{stat.st_size}:"
                        f"{stat.st_mtime_ns}")
        else:
            base_url = (str(raw_url).strip() if url_explicit
                        else DEFAULT_LLM_URL)
            identity = f"url:{values.llm_model}"
            if url_explicit:
                # The reasoning budget is a server flag; an external server
                # keeps its own setting, so say so instead of pretending.
                output.message(i18n.t(
                    "analyze.warn.reasoning_budget",
                    budget=int(values.llm_reasoning_budget)))
        output.message(i18n.t("analyze.config.llm", model=str(values.llm_model),
                              url=base_url))
        llm = client.LlamaClient(base_url, str(values.llm_model),
                                 int(values.llm_timeout),
                                 int(values.llm_retries), cache_root,
                                 escalation_cap=prompt.output_token_cap(
                                     int(values.llm_ctx)))
        total = len(jobs)
        for position, (chunk, schema, user) in enumerate(jobs):
            cancel.check()
            label = i18n.t("analyze.progress.label",
                           chunk=chunk.chunk_index, total=total,
                           group=chunk.group_label or "—")
            cache_key = f"{identity}:{chunk.chunk_index}:{chunk.group_label}"
            try:
                reply = llm.request_advice(
                    system=system, user=user, schema=schema,
                    cache_key=cache_key, max_tokens=prompt.MAX_OUTPUT_TOKENS)
            except client.LlmError as error:
                reason = i18n.t_in(lang, error.key, **error.params)
                failed_chunks.append(FailedChunk(chunk.chunk_index,
                                                 chunk.group_label, reason))
                output.message(i18n.t("analyze.chunk.failed",
                                      chunk=chunk.chunk_index, reason=reason))
                output.progress(position + 1, total, label)
                continue
            if reply.cache_hit:
                cache_hits += 1
                output.message(i18n.t("analyze.cache.hit",
                                      chunk=chunk.chunk_index))
            validator.add_chunk(chunk.chunk_index, reply.data)
            output.progress(position + 1, total, label)
            cancel.check()
        cancel.check()
        result = validator.finish()
        texts = _build_outputs(export, result, chunks, failed_chunks,
                               str(values.llm_model), lang, cache_hits)
        _write_output_files(outdir, texts, created_here)
    except Cancelled:
        output.message(i18n.t("task.cancelled"))
        return 130
    except client.LlmError as error:
        output.message(error.text())
        return 2
    except OSError as error:
        output.message(i18n.t("analyze.error.write", path=outdir,
                              error=error))
        return 2
    finally:
        if server is not None:
            server.stop()
            if server_started:
                output.message(i18n.t("analyze.server.stopped"))

    output.message(i18n.t(
        "analyze.done", files=len(export.rows), chunks=len(chunks),
        failed=len(failed_chunks), rules=len(result.rules),
        fixes=len(result.fixes), findings=len(result.findings),
        rejected=len(result.rejected), cache_hits=cache_hits,
        outdir=str(outdir.resolve())))
    output.report_stats(
        "analyze", files=len(export.rows), chunks=len(chunks),
        failed=len(failed_chunks), rules=len(result.rules),
        fixes=len(result.fixes), findings=len(result.findings),
        rejected=len(result.rejected), cache_hits=cache_hits,
        outdir=str(outdir.resolve()))
    return 1 if failed_chunks else 0


FEATURE = Feature(
    key="analyze",
    title_key="analyze.title",
    help_key="cli.analyze.help",
    run=cmd_analyze,
    options=(
        Option("export_dir", "folder", positional=True,
               help_key="cli.analyze.export_dir", path_role="source_folder"),
        Option("output", "folder", None, "cli.analyze.output",
               flags=("-o", "--output", "--ausgabe"),
               path_role="output_folder"),
        Option("report_lang", "choice", "", "cli.analyze.report_lang",
               flags=("--report-language",), choices=("", "en", "de"),
               section="report"),
        Option("llm_url", "text", None, "cli.analyze.llm_url",
               flags=("--llm-url",), section="advanced"),
        Option("llm_gguf", "text", None, "cli.analyze.llm_gguf",
               flags=("--llm-gguf",), path_role="input_file",
               section="advanced"),
        Option("llm_model", "text", "local", "cli.analyze.llm_model",
               flags=("--llm-model",), section="advanced"),
        Option("llm_ctx", "int", 12288, "cli.analyze.llm_ctx",
               flags=("--llm-ctx",), minimum=2048, maximum=65536,
               section="advanced"),
        Option("llm_reasoning_budget", "int", client.REASONING_BUDGET_TOKENS,
               "cli.analyze.reasoning_budget",
               flags=("--reasoning-budget",), minimum=0, maximum=8192,
               section="advanced"),
        Option("llm_chunk_chars", "int", 8000, "cli.analyze.chunk_chars",
               flags=("--llm-chunk-chars",), minimum=1000, maximum=32000,
               section="advanced"),
        Option("llm_timeout", "int", 600, "cli.analyze.timeout",
               flags=("--llm-timeout",), minimum=5, maximum=7200,
               section="advanced"),
        Option("llm_retries", "int", 1, "cli.analyze.retries",
               flags=("--llm-retries",), minimum=0, maximum=3,
               section="advanced"),
        Option("max_chunks", "int", 0, "cli.analyze.max_chunks",
               flags=("--max-chunks",), minimum=0, section="advanced"),
        Option("no_cache", "bool", False, "cli.analyze.no_cache",
               flags=("--no-cache",), section="advanced"),
    ),
    output_outside_source=True,
    requires=(
        Requirement(any_of=(external.LLAMA_SERVER,), when="llm_gguf"),
    ),
)
