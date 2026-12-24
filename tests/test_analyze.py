"""Tests for the read-only ``sortiton analyze`` feature (fake LLM server)."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

from _support import BASE, check, current_stats

from sortiton import config, external, i18n, output, rules
from sortiton.cancel import CancelToken
from sortiton.features import FEATURES, get as feature_by_key
from sortiton.features.analyze import (FEATURE, cmd_analyze, client, export_reader,
                                        prompt, validate)
from sortiton.features.export.report import TSV_HEAD
from sortiton.features.fixes import parse as fixes_parse


# ---------------------------------------------------------------------------
# helpers

COLUMNS = tuple(TSV_HEAD)
DEFAULT_RULES = "[Artist]\nActive = Active\n"
EMPTY_ADVICE = {"befunde": [], "regeln": {
    "artist": {}, "artist_regex": {}, "genre": {}, "protected": []},
    "korrekturen": []}


def advice(befunde=(), regeln=None, korrekturen=()) -> str:
    """JSON text of a schema-shaped reply."""
    data = json.loads(json.dumps(EMPTY_ADVICE))
    data["befunde"] = list(befunde)
    data["korrekturen"] = list(korrekturen)
    if regeln:
        data["regeln"].update(regeln)
    return json.dumps(data, ensure_ascii=False)


def row(path: str, **cells: str) -> str:
    values = {column: "" for column in COLUMNS}
    values["path"] = path
    values.update(cells)
    return "\t".join(values[column] for column in COLUMNS)


def make_export(directory: Path, rows: list[str], *, header=COLUMNS,
                reports: dict[str, str] | None = None,
                prompt_rules: str | None = DEFAULT_RULES,
                extra_parts: dict[str, list[str]] | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "tracks_part01.tsv").write_text(
        "\t".join(header) + "\n" + "\n".join(rows) + ("\n" if rows else ""),
        encoding="utf-8")
    for name, part_rows in (extra_parts or {}).items():
        (directory / name).write_text(
            "\t".join(COLUMNS) + "\n" + "\n".join(part_rows) + "\n",
            encoding="utf-8")
    if prompt_rules is not None:
        (directory / "00_prompt.md").write_text(
            "# Export\n\n## Regeln\n\n```ini\n" + prompt_rules + "\n```\n\n"
            "More text.\n", encoding="utf-8")
    for name, text in (reports or {}).items():
        (directory / name).write_text(text, encoding="utf-8")
    return directory


def args_for(export_dir: Path, outdir: Path | None = None, **extra):
    values = {"export_dir": str(export_dir),
              "output": str(outdir) if outdir is not None else None}
    values.update(extra)
    return SimpleNamespace(**values)


def digest_tree(root: Path) -> dict[str, str]:
    result = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            result[str(path.relative_to(root))] = hashlib.sha256(
                path.read_bytes()).hexdigest()
    return result


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):  # noqa: A002 - stdlib signature
        pass

    def do_GET(self):  # noqa: N802 - stdlib naming
        server = self.server
        with server.lock:
            server.health_calls.append(self.path)
        if server.health_status == 200:
            self._send(200, b'{"status":"ok"}')
        else:
            self._send(server.health_status, b'{"status":"loading"}')

    def do_POST(self):  # noqa: N802 - stdlib naming
        server = self.server
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            body = None
        with server.lock:
            server.requests.append({"path": self.path, "headers": dict(self.headers),
                                    "json": body})
            if server.replies:
                reply = server.replies.popleft()
            else:
                reply = server.default_reply
            hook = server.on_request
        if hook is not None:
            hook(body)
        if callable(reply):
            reply = reply(body)
        if isinstance(reply, str):
            reply = {"status": 200, "content": reply}
        if reply.get("sleep"):
            time.sleep(reply["sleep"])
        status = int(reply.get("status", 200))
        if status != 200:
            self._send(status, reply.get("body", "server error").encode("utf-8"))
            return
        choice = {"message": {
            "role": "assistant", "content": reply.get("content", ""),
            "reasoning_content": "ignored reasoning"}}
        if "finish_reason" in reply:
            choice["finish_reason"] = reply["finish_reason"]
        envelope = {"choices": [choice]}
        self._send(200, json.dumps(envelope).encode("utf-8"))

    def _send(self, status: int, data: bytes) -> None:
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass


@pytest.fixture
def fake_llm():
    servers: list[tuple[ThreadingHTTPServer, threading.Thread]] = []

    def start(replies=(), default=None, health_status=200):
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        httpd.daemon_threads = True
        httpd.replies = deque(replies)
        default_value = (default if default is not None
                         else json.dumps(EMPTY_ADVICE, ensure_ascii=False))
        httpd.default_reply = default_value
        httpd.requests = []
        httpd.health_calls = []
        httpd.health_status = health_status
        httpd.on_request = None
        httpd.lock = threading.Lock()
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        servers.append((httpd, thread))
        port = httpd.server_address[1]
        return SimpleNamespace(httpd=httpd, port=port,
                               url=f"http://127.0.0.1:{port}/v1")
    yield start
    for httpd, thread in servers:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=5)


@pytest.fixture(autouse=True)
def isolated_cache(tmp_path):
    """Every test gets its own cache directory (and never the real one)."""
    paths = dataclasses.replace(config.current_paths(),
                                cache_dir=tmp_path / "cache")
    previous = config.current_paths
    config.current_paths = lambda: paths  # type: ignore[assignment]
    try:
        yield paths.cache_dir
    finally:
        config.current_paths = previous  # type: ignore[assignment]


def captured(monkeypatch):
    lines: list[str] = []
    monkeypatch.setattr(output, "message", lambda text="": lines.append(str(text)))
    return lines


# ---------------------------------------------------------------------------
# 1. export reader

def test_export_reader(tmp_path) -> None:
    export_dir = tmp_path / "export"
    make_export(
        export_dir,
        [row("Artist/Album/one.flac", artist="Ångström", albumartist="Ärtist",
             album="アルバム", title="Tïtle", track="1/3", disc="1/2",
             year="2020", genre="Rock | Pop", sek="123", kbps="320",
             codec="flac", cover="1"),
         "\t".join(["too", "few"])],
        reports={"01_zusammenfassung.md": "Summary text",
                 "02_auffaelligkeiten.md": "Anomaly text"},
        prompt_rules="[Artist]\nWrong = Right")
    data = export_reader.read_export(export_dir, "de")
    check("columns come from TSV_HEAD", data.columns == COLUMNS)
    check("one valid row survives", len(data.rows) == 1)
    check("malformed rows are counted", data.skipped_rows == 1)
    cells = data.rows[0].cells
    check("umlauts and CJK survive", cells["artist"] == "Ångström"
          and cells["album"] == "アルバム", str(cells))
    check("pipe genre and track slash survive",
          cells["genre"] == "Rock | Pop" and cells["track"] == "1/3", str(cells))
    check("first ini block is active_rules",
          data.active_rules == "[Artist]\nWrong = Right", data.active_rules)
    check("reports are read and missing ones are empty",
          data.reports["summary"] == "Summary text"
          and data.reports["anomalies"] == "Anomaly text"
          and data.reports["duplicates"] == "")
    check("line number is remembered", data.rows[0].line_no == 2)

    with pytest.raises(export_reader.ExportError) as error:
        export_reader.read_export(tmp_path / "empty", "en")
    check("missing folder is an export error",
          error.value.key == "analyze.error.export", error.value.key)

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(export_reader.ExportError) as error:
        export_reader.read_export(empty, "en")
    check("missing TSV is reported", error.value.key == "analyze.error.no_tsv")

    bad = tmp_path / "bad"
    make_export(bad, [row("a.flac")], header=("wrong", "header"))
    with pytest.raises(export_reader.ExportError) as error:
        export_reader.read_export(bad, "en")
    check("wrong header is reported", error.value.key == "analyze.error.columns")

    lines = captured(None) if False else []
    rc = cmd_analyze(args_for(empty, tmp_path / "out-empty"))
    check("command exits 2 without TSV", rc == 2, str(rc))
    rc = cmd_analyze(args_for(bad, tmp_path / "out-bad"))
    check("command exits 2 with a wrong header", rc == 2, str(rc))

    parts = tmp_path / "parts"
    make_export(parts, [row("A/one.flac", artist="A")],
                extra_parts={"tracks_part02.tsv": [row("B/two.flac", artist="B")]})
    data = export_reader.read_export(parts, "en")
    check("TSV parts are read in name order",
          [item.path for item in data.rows] == ["A/one.flac", "B/two.flac"])


# ---------------------------------------------------------------------------
# 2. chunking and budget

def test_chunking(tmp_path, fake_llm) -> None:
    export_dir = tmp_path / "export"
    rows = []
    for index in range(6):
        rows.append(row(f"Alpha/{index}.flac", artist="Alpha", album="A",
                        title=f"Song {index}"))
    for index in range(3):
        rows.append(row(f"Beta/{index}.flac", artist="Beta", album="B",
                        title=f"Beta {index}"))
    rows.append(row("Long/one.flac", artist="Long",
                    album="X" * 400, title="Only"))
    make_export(export_dir, rows, reports={
        "01_zusammenfassung.md": "\n".join(f"line {i}" for i in range(80))})
    data = export_reader.read_export(export_dir, "en")

    chunks = prompt.build_chunks(data, 200, "en")
    check("chunking is deterministic",
          [c.payload for c in chunks] == [c.payload for c in
                                          prompt.build_chunks(data, 200, "en")])
    overview = chunks[0]
    check("overview is the first chunk",
          overview.kind == "overview" and overview.chunk_index == 1)
    check("overview is cut at a line boundary within the limit",
          len(overview.payload) <= 200
          and overview.payload.endswith(i18n.t_in("en", "analyze.prompt.truncated")),
          str(len(overview.payload)))
    check("overview text is cut at a newline",
          "\nline " in overview.payload and not overview.payload.split("…")[0]
          .rstrip().endswith("lin"), overview.payload[-60:])

    row_chunks = [chunk for chunk in chunks if chunk.kind == "rows"]
    packed_labels = [label for chunk in row_chunks for label in chunk.row_groups]
    check("groups are sorted case-insensitively and keep their rows",
          packed_labels == sorted(packed_labels, key=str.casefold),
          str(packed_labels))
    check("Alpha precedes Beta precedes Long", {"Alpha", "Beta", "Long"}
          == set(packed_labels))
    check("rows are packed across groups when the limit allows it",
          len([c for c in prompt.build_chunks(data, 100000, "en")
               if c.kind == "rows"]) == 1,
          str([(c.group_label, len(c.rows))
               for c in prompt.build_chunks(data, 100000, "en")]))
    for chunk in row_chunks:
        if len(chunk.rows) > 1:
            check("multi-row chunks fit chunk_chars",
                  len(chunk.payload) <= 200, str(len(chunk.payload)))
        check("each chunk payload starts with the TSV header plus group column",
              chunk.payload.splitlines()[0]
              == "\t".join(COLUMNS + (prompt.GROUP_COLUMN,)))
        check("every data row carries its group label",
              [line.rsplit("\t", 1)[1] for line in chunk.payload.splitlines()[1:]]
              == list(chunk.row_groups), chunk.payload[:200])
    long_chunks = [chunk for chunk in row_chunks if "Long" in chunk.row_groups]
    check("an overlong single row gets its own chunk",
          len(long_chunks) == 1 and len(long_chunks[0].rows) == 1
          and len(long_chunks[0].payload) > 200)
    alpha = [chunk for chunk in row_chunks if "Alpha" in chunk.row_groups]
    check("rows of one group keep their order",
          [item.cells["title"] for chunk in alpha for item in chunk.rows
           if item.cells["artist"] == "Alpha"]
          == [f"Song {i}" for i in range(6)])

    check("schema limits follow the chunk size",
          prompt.schema_limits(next(c for c in row_chunks
                                    if len(c.rows) == 1)) == (4, 4))
    wide = prompt.build_chunks(data, 100000, "en")
    wide_rows = [c for c in wide if c.kind == "rows"][0]
    check("schema limits cap at 20 and follow row count",
          prompt.schema_limits(wide_rows) == (4, 10),
          str(prompt.schema_limits(wide_rows)))
    check("fix limit stays inside the output budget",
          prompt.schema_limits(prompt.Chunk(
              1, "rows", "G", tuple(data.rows) * 5, "", COLUMNS))[1]
          == prompt.MAX_FIXES_PER_CHUNK)
    check("token estimate counts ASCII at four characters per token",
          prompt.estimate_tokens("abcd" * 25) == 26,
          str(prompt.estimate_tokens("abcd" * 25)))
    check("token estimate counts CJK at one token per character",
          prompt.estimate_tokens("日本語のタイトル") == 9,
          str(prompt.estimate_tokens("日本語のタイトル")))
    check("token estimate counts other non-ASCII at two characters per token",
          prompt.estimate_tokens("Ångström") == 3,
          str(prompt.estimate_tokens("Ångström")))
    check("budget check reserves the escalated output budget",
          prompt.fits_budget("", "", 12288)
          and not prompt.fits_budget("x" * 40000, "", 12288))
    check("budget check rejects CJK text that the old heuristic accepted",
          not prompt.fits_budget("", "日" * 9000, 12288))
    check("output cap never drops below the normal budget",
          prompt.output_token_cap(4096) == prompt.MAX_OUTPUT_TOKENS)
    check("output cap stays inside the context window",
          prompt.output_token_cap(12288) == prompt.TRUNCATION_MAX_TOKENS
          and prompt.output_token_cap(8192) < prompt.TRUNCATION_MAX_TOKENS,
          str(prompt.output_token_cap(8192)))

    server = fake_llm()
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out-max",
                              llm_url=server.url, max_chunks=2))
    check("--max-chunks evaluates only that many chunks", rc == 0, str(rc))
    check("exactly two requests were sent", len(server.httpd.requests) == 2,
          str(len(server.httpd.requests)))

    budget_lines = captured(None) if False else []
    server2 = fake_llm()
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out-budget",
                              llm_url=server2.url, llm_ctx=2048, max_chunks=1))
    check("a tiny --llm-ctx fails the budget check with exit 2", rc == 2, str(rc))
    check("budget failure happens before any request",
          len(server2.httpd.requests) == 0)


# ---------------------------------------------------------------------------
# 3. request contract

def test_request_contract(tmp_path, fake_llm) -> None:
    export_dir = tmp_path / "export"
    rows = [row(f"Artist/{i}.flac", artist="Artist", albumartist="Artist",
                album="Album", title=f"Title {i}", track=f"{i + 1}/10",
                year="1999", genre="Rock", sek="10", kbps="128",
                codec="mp3", cover="0") for i in range(10)]
    make_export(export_dir, rows, prompt_rules="[Artist]\nOld = New")
    server = fake_llm()
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out", llm_url=server.url))
    check("request run succeeds", rc == 0, str(rc))
    check("one request was made", len(server.httpd.requests) == 1)
    request = server.httpd.requests[0]
    check("endpoint is /chat/completions", request["path"] == "/v1/chat/completions",
          request["path"])
    check("content type is JSON",
          request["headers"].get("Content-Type") == "application/json",
          str(request["headers"]))
    body = request["json"]
    check("model defaults to local", body["model"] == "local", str(body.get("model")))
    check("temperature and seed are zero",
          body["temperature"] == 0 and body["seed"] == 0)
    check("max_tokens is sent", body["max_tokens"] == prompt.MAX_OUTPUT_TOKENS)
    check("thinking is enabled for chat templates",
          body.get("chat_template_kwargs") == {"enable_thinking": True},
          str(body.get("chat_template_kwargs")))
    check("messages carry system and user",
          [m["role"] for m in body["messages"]] == ["system", "user"])
    system, user = body["messages"][0]["content"], body["messages"][1]["content"]
    check("system prompt is the locale text",
          system == i18n.t_in(i18n.get_language(), "analyze.prompt.system"))
    check("active rules are embedded", "[Artist]\nOld = New" in user, user[:300])
    check("user prompt names the TSV columns and rows",
          "Artist/0.flac" in user and "albumartist" in user and "1/10" in user)
    check("user prompt includes the task hint",
          i18n.t_in(i18n.get_language(), "analyze.prompt.rows") in user)
    fmt = body["response_format"]
    check("response_format is strict json_schema",
          fmt["type"] == "json_schema"
          and fmt["json_schema"]["name"] == "sortiton_advice"
          and fmt["json_schema"]["strict"] is True)
    schema = fmt["json_schema"]["schema"]
    check("schema required keys",
          schema["required"] == ["befunde", "regeln", "korrekturen"])
    check("schema has closing additionalProperties",
          schema["additionalProperties"] is False)
    check("schema maxItems fit the chunk",
          schema["properties"]["befunde"]["maxItems"] == 4
          and schema["properties"]["korrekturen"]["maxItems"] == 10,
          str(schema["properties"]["befunde"]["maxItems"]) + "/"
          + str(schema["properties"]["korrekturen"]["maxItems"]))
    check("finding categories and fix fields are enums",
          "duplikat" in schema["properties"]["befunde"]["items"]["properties"]
          ["kategorie"]["enum"]
          and schema["properties"]["korrekturen"]["items"]["properties"]["feld"]
          ["enum"] == list(prompt.FIX_FIELDS))
    check("rule sections are present",
          schema["properties"]["regeln"]["required"]
          == ["artist", "artist_regex", "genre", "protected"])
    check("stats are reported",
          current_stats("analyze").get("chunks") == 1
          and current_stats("analyze").get("files") == 10,
          str(current_stats("analyze")))


# ---------------------------------------------------------------------------
# 4. robust replies

def test_robust_replies(tmp_path, fake_llm, monkeypatch) -> None:
    export_dir = tmp_path / "export"
    make_export(export_dir, [row("Artist/one.flac", artist="Artist",
                                 title="One")])

    privacy = "SECRET_MODEL_TEXT_MUST_NOT_APPEAR"
    server = fake_llm(replies=[advice(), "```json\n" + advice() + "\n```"])
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out1", llm_url=server.url,
                              no_cache=True))
    check("plain JSON reply succeeds", rc == 0, str(rc))
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out2", llm_url=server.url,
                              no_cache=True))
    check("fenced JSON reply succeeds", rc == 0, str(rc))
    check("two independent requests ran", len(server.httpd.requests) == 2)

    # Broken JSON is retried once, then succeeds.
    server = fake_llm(replies=["not json", advice()])
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out3", llm_url=server.url,
                              no_cache=True))
    check("broken JSON is retried and then succeeds", rc == 0, str(rc))
    check("retry sent a second request", len(server.httpd.requests) == 2)

    # Non-dict JSON counts as invalid.
    server = fake_llm(replies=["[]", advice()])
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out4", llm_url=server.url,
                              no_cache=True))
    check("a JSON list is retried", rc == 0 and len(server.httpd.requests) == 2)

    # HTTP 500 is retried; the body is never reported.
    server = fake_llm(replies=[{"status": 500, "body": privacy}, advice()])
    lines = captured(monkeypatch)
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out5", llm_url=server.url,
                              no_cache=True))
    check("HTTP 500 is retried and succeeds", rc == 0, str(rc))
    check("HTTP error body is not logged", not any(privacy in line for line in lines))
    monkeypatch.undo()

    # HTTP 400 due to response_format -> one retry without response_format.
    server = fake_llm(replies=[{"status": 400, "body": privacy}, advice()])
    lines = captured(monkeypatch)
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out6", llm_url=server.url,
                              no_cache=True))
    check("HTTP 400 falls back without response_format", rc == 0, str(rc))
    check("fallback sent two requests", len(server.httpd.requests) == 2)
    first, second = server.httpd.requests
    check("first request used response_format", "response_format" in first["json"])
    check("fallback request omitted response_format",
          "response_format" not in second["json"])
    check("error body stayed out of messages",
          not any(privacy in line for line in lines))
    monkeypatch.undo()

    # Server rejects chat_template_kwargs too -> retry without it.
    server = fake_llm(replies=[{"status": 400, "body": privacy},
                               {"status": 400, "body": privacy}, advice()])
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out6b", llm_url=server.url,
                              no_cache=True))
    check("unknown chat_template_kwargs falls back", rc == 0, str(rc))
    check("fallback dropped schema and thinking kwargs",
          len(server.httpd.requests) == 3
          and "chat_template_kwargs" in server.httpd.requests[0]["json"]
          and "chat_template_kwargs" not in server.httpd.requests[2]["json"]
          and "response_format" not in server.httpd.requests[2]["json"],
          str([sorted(req["json"]) for req in server.httpd.requests]))

    # Permanent failure after retries: exit 1, outputs are still written.
    server = fake_llm(default="still not json")
    outdir = tmp_path / "out7"
    rc = cmd_analyze(args_for(export_dir, outdir, llm_url=server.url,
                              llm_retries=1, no_cache=True))
    check("exhausted retries give exit 1", rc == 1, str(rc))
    check("failed chunks are reported in stats",
          current_stats("analyze").get("failed") == 1,
          str(current_stats("analyze")))
    for name in ("bericht.md", "my_rules.vorschlag.ini", "fixes.vorschlag.csv",
                 "verworfen.md", "vorschlaege.json"):
        check(f"{name} exists after failure", (outdir / name).is_file())
    report_text = (outdir / "bericht.md").read_text(encoding="utf-8")
    rejected_text = (outdir / "verworfen.md").read_text(encoding="utf-8")
    check("report mentions failed chunk",
          "1" in report_text and i18n.t("analyze.error.json") in report_text)
    check("verworfen mentions failed chunk", i18n.t("analyze.error.json")
          in rejected_text)
    check("attempts match retries setting", len(server.httpd.requests) == 2,
          str(len(server.httpd.requests)))

    # HTTP 401 is not retried.
    server = fake_llm(default={"status": 401, "body": privacy})
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out8", llm_url=server.url,
                              no_cache=True))
    check("HTTP 401 fails without retry", rc == 1 and len(server.httpd.requests) == 1)

    # Timeout retry via LlamaClient (short timeout keeps the test fast).
    server = fake_llm(replies=[{"status": 200, "content": advice(), "sleep": 1.5},
                               advice()])
    llm = client.LlamaClient(server.url, "local", timeout=1, retries=1,
                             cache_dir=None)
    reply = llm.request_advice(system="s", user="u",
                               schema=prompt.build_schema(4, 4),
                               cache_key="", max_tokens=10)
    check("timeout is retried and then succeeds",
          reply.data["befunde"] == [] and len(server.httpd.requests) == 2)

    # Missing choices -> bad reply.
    server = fake_llm(default={"status": 200, "content": ""})
    llm = client.LlamaClient(server.url, "local", timeout=5, retries=0,
                             cache_dir=None)
    with pytest.raises(client.LlmError) as error:
        llm.request_advice(system="s", user="u", schema=prompt.build_schema(4, 4),
                           cache_key="", max_tokens=10)
    check("empty content raises json error",
          error.value.key == "analyze.error.json", error.value.key)

    # Exhausted reasoning budget -> fall back to a request without thinking.
    server = fake_llm(replies=[
        {"status": 200, "content": "", "finish_reason": "length"}, advice()])
    llm = client.LlamaClient(server.url, "local", timeout=5, retries=0,
                             cache_dir=None)
    reply = llm.request_advice(system="s", user="u",
                               schema=prompt.build_schema(4, 4),
                               cache_key="", max_tokens=10)
    check("truncated thinking falls back without chat_template_kwargs",
          reply.data["befunde"] == [] and len(server.httpd.requests) == 2
          and server.httpd.requests[0]["json"].get("chat_template_kwargs")
          == {"enable_thinking": True}
          and "chat_template_kwargs"
          not in server.httpd.requests[1]["json"],
          str([sorted(req["json"]) for req in server.httpd.requests]))

    # Half-written JSON with finish_reason=length is truncation, not a bad reply:
    # after the thinking fallback the retry doubles max_tokens.
    partial = {"status": 200, "content": '{"befunde": [{"kategorie": "gen',
               "finish_reason": "length"}
    server = fake_llm(replies=[partial, partial, advice()])
    llm = client.LlamaClient(server.url, "local", timeout=5, retries=0,
                             cache_dir=None)
    reply = llm.request_advice(system="s", user="u",
                               schema=prompt.build_schema(4, 4),
                               cache_key="", max_tokens=100)
    budgets = [req["json"]["max_tokens"] for req in server.httpd.requests]
    check("partial JSON with finish_reason=length is treated as truncation",
          reply.data["befunde"] == [] and len(server.httpd.requests) == 3,
          str(budgets))
    check("truncation doubles max_tokens after the thinking fallback",
          budgets == [100, 100, 200], str(budgets))

    # A complete object that merely hit the limit is still accepted.
    server = fake_llm(replies=[{"status": 200, "content": advice(),
                                "finish_reason": "length"}])
    llm = client.LlamaClient(server.url, "local", timeout=5, retries=0,
                             cache_dir=None)
    reply = llm.request_advice(system="s", user="u",
                               schema=prompt.build_schema(4, 4),
                               cache_key="", max_tokens=100)
    check("a complete object at the limit is accepted",
          reply.data["befunde"] == [] and len(server.httpd.requests) == 1,
          str(len(server.httpd.requests)))

    # A deterministic retry after a bad reply must not repeat the same request.
    server = fake_llm(replies=["not json", advice()])
    llm = client.LlamaClient(server.url, "local", timeout=5, retries=1,
                             cache_dir=None)
    llm.request_advice(system="s", user="u", schema=prompt.build_schema(4, 4),
                       cache_key="", max_tokens=10)
    temperatures = [req["json"]["temperature"] for req in server.httpd.requests]
    check("bad-reply retry raises the temperature",
          temperatures == [0, client.RETRY_TEMPERATURE], str(temperatures))

    # Every further bad-reply retry gets its own temperature.
    server = fake_llm(replies=["not json", "still not json", advice()])
    llm = client.LlamaClient(server.url, "local", timeout=5, retries=2,
                             cache_dir=None)
    llm.request_advice(system="s", user="u", schema=prompt.build_schema(4, 4),
                       cache_key="", max_tokens=10)
    temperatures = [req["json"]["temperature"] for req in server.httpd.requests]
    check("each bad-reply retry uses a different temperature",
          temperatures == [0, client.RETRY_TEMPERATURE,
                           client.RETRY_TEMPERATURE + client.RETRY_TEMPERATURE_STEP],
          str(temperatures))

    # A truncated reply without any content is truncation, not a bad reply.
    server = fake_llm(replies=[{"status": 200, "content": None,
                                "finish_reason": "length"}, advice()])
    llm = client.LlamaClient(server.url, "local", timeout=5, retries=0,
                             cache_dir=None)
    reply = llm.request_advice(system="s", user="u",
                               schema=prompt.build_schema(4, 4),
                               cache_key="", max_tokens=100)
    check("null content with finish_reason=length falls back to non-thinking",
          reply.data["befunde"] == [] and len(server.httpd.requests) == 2
          and "chat_template_kwargs" not in server.httpd.requests[1]["json"],
          str([sorted(req["json"]) for req in server.httpd.requests]))


# ---------------------------------------------------------------------------
# 5. fix validation

def test_fix_validation(tmp_path) -> None:
    export_dir = tmp_path / "export"
    rows = [
        row("Artist/Album/one.flac", artist="Old", albumartist="VA | Other",
            album="Alb", title="Song", track="1/3", disc="1", year="2020",
            genre="Rock | Pop"),
        row("Artist/Album/two.flac", artist="Old2", albumartist="VA",
            album="B", title="Two", track="2", disc="1", year="2021",
            genre="G"),
        row("Artist/Album/three.flac", artist="New Artist | A | B",
            albumartist="Various", album="C", title="New Song", track="3/3",
            disc="1", year="2022", genre="Indie"),
        row("Pool/Reference.flac", artist="Reference", album="Reference",
            title="Reference", track="4/4", disc="1", year="2023",
            genre="X | Y"),
    ]
    make_export(export_dir, rows, prompt_rules="[Artist]\nRock = Rock")
    data = export_reader.read_export(export_dir, "en")
    validator = validate.Validator(validate.build_index(data), data.active_rules)
    clean = {"befunde": [], "regeln": {"artist": {}, "artist_regex": {},
                                       "genre": {}, "protected": []}}

    def fix(path, field, old, new):
        return {"path": path, "feld": field, "alt": old, "neu": new}

    p1 = "Artist/Album/one.flac"
    p2 = "Artist/Album/two.flac"
    validator.add_chunk(1, dict(clean, korrekturen=[
        fix(p1, "title", "Song", "New Song"),                    # valid
        fix(p1, "artist", "Old", "New Artist"),                  # valid multi
        fix(p1, "genre", "Rock | Pop", "Rock | Pop | Indie"),    # valid multi
        fix(p1, "album", "Wrong", "New Album"),                  # bad alt
        fix(p1, "genre", "Rock; Pop", "Rock; Pop"),              # bad alt/noop
        fix(p1, "disc", "1", "1"),                               # noop
        fix(p1, "bogus", "x", "y"),                              # unknown field
        fix("../escape.flac", "title", "x", "y"),                # path traversal
        fix("/abs/one.flac", "title", "x", "y"),                 # absolute
        fix("missing.flac", "title", "x", "y"),                  # not in index
        fix(p1, "track", "1/3", "abc"),                          # invalid track
        fix(p1, "year", "2020", "20"),                           # invalid year
        fix(p2, "title", "Two", ""),                             # empty allowed
        fix(p2, "album", "B", "C"),                              # identical dup
        fix(p2, "album", "B", "C"),                              # identical dup
        fix(p2, "artist", "Old2", "A"),                          # conflict
        fix(p2, "artist", "Old2", "B"),                          # conflict
        fix(p2, "albumartist", "VA", "Various"),                 # canonical alias
        fix(p2, "album_artist", "VA", "Various"),                # same field dup
    ]))
    # Cross-chunk conflict for (p2, genre).
    validator.add_chunk(2, dict(clean, korrekturen=[
        fix(p2, "genre", "G", "X")]))
    validator.add_chunk(3, dict(clean, korrekturen=[
        fix(p2, "genre", "G", "Y")]))
    result = validator.finish()
    fixes = {(item.path, item.field): item for item in result.fixes}
    check("valid single fix accepted", (p1, "title") in fixes)
    check("valid multi-value fixes accepted",
          (p1, "artist") in fixes and (p1, "genre") in fixes)
    check("albumartist is canonical in the output",
          (p2, "albumartist") in fixes and fixes[(p2, "albumartist")].new == "Various",
          str(list(fixes)))
    check("empty new value is accepted",
          fixes.get((p2, "title")) is not None and fixes[(p2, "title")].new == "")
    check("identical duplicate is kept once", len(result.fixes) == 6,
          str([(f.path, f.field) for f in result.fixes]))
    reasons = [item.reason for item in result.rejected]
    check("bad alt rejected", reasons.count("analyze.reject.alt") >= 2,
          str(reasons))
    check("no-op rejected", "analyze.reject.noop" in reasons)
    check("unknown field rejected", "analyze.reject.field" in reasons)
    check("invalid paths rejected", reasons.count("analyze.reject.path") == 3,
          str(reasons))
    check("invalid track/year values rejected",
          reasons.count("analyze.reject.value") == 2, str(reasons))
    check("same-chunk and cross-chunk conflicts rejected",
          reasons.count("analyze.reject.fix_conflict") == 4, str(reasons))
    check("conflict mentions both values",
          any("A" in item.params.get("others", "") and "B" in item.params.get("others", "")
              for item in result.rejected)
          and any("X" in item.params.get("others", "") and "Y" in item.params.get("others", "")
                  for item in result.rejected))

    chunks = prompt.build_chunks(data, 8000, "en")
    texts = __import__("sortiton.features.analyze", fromlist=["_build_outputs"]
                       )._build_outputs(data, result, chunks, [], "local", "en", 0)
    csv_text = texts["fixes.vorschlag.csv"]
    lines = csv_text.splitlines()
    check("CSV header is exact", lines[0] == "path;feld;alt;neu", lines[0])
    check("CSV uses LF only", "\r" not in csv_text)
    parsed = fixes_parse.read_csv(csv_text)
    check("CSV is readable by fixes.parse",
          len(parsed) == len(result.fixes)
          and all(not item.error and item.field for item in parsed),
          str([(item.path, item.error, item.field) for item in parsed]))
    check("fixes parse canonicalizes albumartist",
          any(item.field_text == "albumartist" and item.field == "album_artist"
              for item in parsed), str([(i.field_text, i.field) for i in parsed]))
    check("all rows pass value_ok",
          all(fixes_parse.value_ok(item.field, item.new) for item in parsed))

    # End-to-end through cmd_analyze and the fixes preview.
    from _support import _make_flac
    from sortiton.features.fixes import cmd_fixes

    music = tmp_path / "music"
    track = music / "Artist" / "Album" / "one.flac"
    track.parent.mkdir(parents=True)
    if shutil.which("ffmpeg") and (external.available(external.MUTAGEN)
                                   or external.available(external.FFPROBE)):
        if not _make_flac(track):
            pytest.skip("fixes preview: ffmpeg failed to build FLAC")
        from sortiton.tags import write_tags
        write_tags(track, {"artist": "Old", "title": "Song (Live)", "track": "1"})
        server_dir = tmp_path / "export-preview"
        make_export(server_dir, [
            row("Artist/Album/one.flac", artist="Old", album="",
                title="Song (Live)", track="1", disc="", year="", genre="",
                albumartist="", sek="", kbps="", codec="", cover="")])
        fake = SimpleNamespace(url="", port=0)
        # Use a tiny in-test HTTP server through the shared fixture machinery.
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        httpd.daemon_threads = True
        httpd.replies = deque([advice(korrekturen=[
            {"path": "Artist/Album/one.flac", "feld": "title",
             "alt": "Song (Live)", "neu": "Song"},
            {"path": "Artist/Album/one.flac", "feld": "track", "alt": "1",
             "neu": "1/3"}])])
        httpd.default_reply = json.dumps(EMPTY_ADVICE, ensure_ascii=False)
        httpd.requests, httpd.health_calls, httpd.health_status = [], [], 200
        httpd.on_request = None
        httpd.lock = threading.Lock()
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            outdir = tmp_path / "out-preview"
            rc = cmd_analyze(args_for(server_dir, outdir,
                                      llm_url=f"http://127.0.0.1:{httpd.server_address[1]}/v1"))
            check("preview export run succeeds", rc == 0, str(rc))
            csv_path = outdir / "fixes.vorschlag.csv"
            rc = cmd_fixes(SimpleNamespace(file=str(csv_path), root=str(music)))
            stats = current_stats("fixes")
            check("cmd_fixes preview accepts the suggestion CSV",
                  rc == 0 and stats.get("changed") == 2, f"{rc} {stats}")
        finally:
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=5)


# ---------------------------------------------------------------------------
# 6. rule validation

def test_rule_validation(tmp_path) -> None:
    export_dir = tmp_path / "export"
    rows = [
        row("A/1.flac", artist="Rock", albumartist="", genre="Synth"),
        row("A/2.flac", artist="Rockstar", albumartist="", genre="Old"),
        row("A/3.flac", artist="Foo", albumartist="", genre=""),
        row("A/4.flac", artist="Dup", albumartist="", genre=""),
        row("A/5.flac", artist="RegexArtist", albumartist="", genre=""),
        row("A/6.flac", artist="K/DA", albumartist="", genre=""),
    ]
    active = ("[Artist]\nActive = Active\n[Genre]\noldgenre = OldGenre\n")
    make_export(export_dir, rows, prompt_rules=active)
    data = export_reader.read_export(export_dir, "en")
    validator = validate.Validator(validate.build_index(data), data.active_rules)

    def rules_reply(**sections) -> dict:
        regeln = {"artist": {}, "artist_regex": {}, "genre": {}, "protected": []}
        regeln.update(sections)
        return {"befunde": [], "regeln": regeln, "korrekturen": []}

    validator.add_chunk(1, rules_reply(
        artist={
            "Foo": "Bar",                         # valid
            "Rock": "Stone",                      # broad warning
            "Active": "Active",                   # identical to active -> silent
            "Active": "Other",                    # conflict with active
            "Nowhere": "Here",                    # ineffective
            "Dup": "One",                         # accepted, conflicts later
            "": "Empty",                          # empty key
        },
        artist_regex={
            "x" * 501: "TooLong",                 # too long
            "(a+)+$": "Unsafe",                   # unsafe
            "(": "Broken",                        # invalid
            "^RegexArtist$": "Clean Regex",       # valid
        },
        genre={"synth": "Synthwave", "newgenre": "Fresh", "old": ""},
        protected=["K/DA"],
    ))
    validator.add_chunk(2, rules_reply(
        artist={"Dup": "Two", "Foo": "Bar"},      # conflict + duplicate
        genre={"oldgenre": "OtherGenre"},         # conflicts with active
    ))
    validator.add_chunk(3, {"befunde": [], "regeln": {"bogus": {}},
                            "korrekturen": []})
    result = validator.finish()
    accepted = {(item.section, item.key): item for item in result.rules}
    check("new artist rule accepted", ("artist", "Foo") in accepted
          and accepted[("artist", "Foo")].value == "Bar")
    check("valid regex accepted", ("artist_regex", "^RegexArtist$") in accepted)
    check("valid genre accepted", ("genre", "synth") in accepted
          and accepted[("genre", "synth")].value == "Synthwave")
    check("protected rule accepted", ("protected", "K/DA") in accepted)
    check("broad artist rule accepted", ("artist", "Rock") in accepted)
    check("first conflicting candidate kept",
          accepted.get(("artist", "Dup")) is not None
          and accepted[("artist", "Dup")].value == "One")
    check("identical active rule is silently skipped",
          not any(item.key == "Active" for item in result.rules)
          and sum(1 for item in result.rejected
                  if item.item.get("key") == "Active") == 1,
          str([(r.reason, r.item) for r in result.rejected]))
    check("duplicate candidate is stored once",
          sum(1 for item in result.rules
              if item.section == "artist" and item.key == "Foo") == 1)
    check("broad rule yields a warning with examples",
          len(result.warnings) == 1 and result.warnings[0].key == "Rock"
          and any("Rockstar" in example for example in result.warnings[0].examples),
          str([(w.key, w.examples) for w in result.warnings]))
    reasons = [item.reason for item in result.rejected]
    check("active rule conflict rejected",
          reasons.count("analyze.reject.rule_conflict_active") == 2, str(reasons))
    check("candidate conflict rejected",
          reasons.count("analyze.reject.rule_conflict_candidate") == 1, str(reasons))
    check("ineffective rules rejected",
          reasons.count("analyze.reject.rule_ineffective") == 2, str(reasons))
    check("invalid regexes rejected as parse errors",
          reasons.count("analyze.reject.rule_parse") == 3, str(reasons))
    check("empty key rejected", "analyze.reject.rule_key" in reasons)
    check("unknown section rejected", "analyze.reject.rule_section" in reasons)
    check("empty genre rule accepted when it deletes an existing genre",
          ("genre", "old") in accepted and accepted[("genre", "old")].value == "",
          str([(r.section, r.key, r.value) for r in result.rules]))

    chunks = prompt.build_chunks(data, 8000, "en")
    from sortiton.features.analyze import _build_outputs
    texts = _build_outputs(data, result, chunks, [], "local", "en", 0)
    ini = texts["my_rules.vorschlag.ini"]
    parsed, warnings = rules.parse_custom_rules(ini, "my_rules.vorschlag.ini")
    check("suggested INI parses without warnings", not warnings, str(warnings))
    check("INI sections appear in the required order",
          ini.index("[Artist]") < ini.index("[Artist Regex]")
          < ini.index("[Genre]") < ini.index("[Protected]"), ini)
    check("INI has a comment line", ini.splitlines()[0].startswith("#"), ini[:80])
    check("INI contains no identical active rule",
          not any(pattern.pattern.casefold() == "active"
                  and replacement == "Active"
                  for pattern, replacement in parsed.artists))
    check("INI protected entry is a bare name",
          "[Protected]\nK/DA" in ini, ini)
    report = texts["bericht.md"]
    rejected_md = texts["verworfen.md"]
    check("report warns about the broad rule",
          "Rockstar" in report and "Stone" in report, report)
    check("active rule conflict names both values",
          "Other" in rejected_md and "Active" in rejected_md, rejected_md)
    check("rejected regexes mention the parse reason",
          rejected_md.count("Rule is not valid:") >= 3, rejected_md)
    check("empty result INI still has a comment and parses",
          rules.parse_custom_rules(validate.format_rules_ini([], "# empty"),
                                   "x.ini")[1] == [])


def test_grounding_evidence_and_rule_collapse(tmp_path) -> None:
    export_dir = tmp_path / "export"
    rows = [
        row("A/1.flac", artist="Ado", album="Alb", title="Song",
            genre="Rock | J-Pop"),
        row("A/2.flac", artist="ado", album="Alb", title="Song (Live)",
            genre="J-Pop"),
    ]
    make_export(export_dir, rows, prompt_rules="")
    data = export_reader.read_export(export_dir, "en")
    validator = validate.Validator(validate.build_index(data), "")

    def fix(path, field, old, new):
        return {"path": path, "feld": field, "alt": old, "neu": new}

    p1, p2 = "A/1.flac", "A/2.flac"
    validator.add_chunk(1, {
        "befunde": [],
        "regeln": {"artist": {"Bad": "Other"},
                   "artist_regex": {},
                   "genre": {"rock | j-pop": "Rock"},
                   "protected": []},
        "korrekturen": [
            fix(p1, "artist", "Ado", "ado"),            # variant accepted
            fix(p1, "artist", "Ado", "Invented"),       # invented value
            fix(p1, "title", "Song", "Song Extra"),     # invented title
            fix(p1, "genre", "Rock | J-Pop", "J-Pop"),  # silent part loss
            fix(p2, "title", "Song (Live)", "Song"),    # decoration removed
            fix(p2, "genre", "J-Pop", ""),              # explicit deletion
        ]})
    result = validator.finish()
    fixes = {(item.path, item.field): item for item in result.fixes}
    reasons = [item.reason for item in result.rejected]
    check("variant fix accepted", fixes.get((p1, "artist")) is not None
          and fixes[(p1, "artist")].new == "ado", str(list(fixes)))
    check("invented artist rejected as ungrounded",
          any(item.reason == "analyze.reject.fix_ungrounded"
              and item.params.get("value") == "Invented" for item in result.rejected))
    check("invented title rejected as ungrounded",
          any(item.reason == "analyze.reject.fix_ungrounded"
              and item.params.get("value") == "Song Extra" for item in result.rejected))
    check("dropping a non-variant part is rejected",
          any(item.reason == "analyze.reject.fix_ungrounded"
              and item.params.get("value") == "J-Pop" for item in result.rejected))
    check("removing a title decoration is accepted",
          fixes.get((p2, "title")) is not None and fixes[(p2, "title")].new == "Song")
    check("empty genre fix is accepted", fixes.get((p2, "genre")) is not None
          and fixes[(p2, "genre")].new == "")
    check("rule dropping a key part without evidence is rejected",
          reasons.count("analyze.reject.rule_collapse") == 1
          and not any(item.section == "genre" and item.key == "rock | j-pop"
                      for item in result.rules), str(reasons))

    chunks = prompt.build_chunks(data, 8000, "en")
    rows_chunk = next(chunk for chunk in chunks if chunk.kind == "rows")
    check("evidence names the other spelling of a name",
          "other spelling" in rows_chunk.evidence
          and "„ado“" in rows_chunk.evidence, rows_chunk.evidence)
    user = prompt.user_prompt(data, rows_chunk, "en")
    check("user prompt carries the evidence section",
          "Spellings in the library" in user and "„ado“" in user
          and "## Data (TSV" in user, user[:400])


# ---------------------------------------------------------------------------
# 7. outputs and path safety

def test_outputs_and_safety(tmp_path, fake_llm, monkeypatch) -> None:
    music = tmp_path / "music"
    music.mkdir()
    audio = music / "Artist" / "Album" / "one.flac"
    audio.parent.mkdir(parents=True)
    audio.write_bytes(b"audio bytes")
    music_before = digest_tree(music)
    export_dir = tmp_path / "export"
    make_export(
        export_dir,
        [row("Artist/Album/one.flac", artist="Artist", album="Album",
             title="Song", genre="Rock", track="1/3", year="2020"),
         row("Artist/Album/two.flac", artist="Artist", album="Album",
             title="New Song", genre="Rock", track="2/3", year="2020")],
        reports={"01_zusammenfassung.md": "Overview line about the library.",
                 "02_auffaelligkeiten.md": "Anomaly line.",
                 "03_duplikate.md": "Duplicate line."},
        prompt_rules="")
    export_before = digest_tree(export_dir)
    server = fake_llm(replies=[advice(
        befunde=[{"kategorie": "genre", "pfad": "Artist/Album/one.flac",
                  "feld": "genre", "beobachtung": "Mixed genre",
                  "vorschlag": "Use one genre"}],
        regeln={"artist": {"Artist": "The Artist"}},
        korrekturen=[
            {"path": "Artist/Album/one.flac", "feld": "title", "alt": "Song",
             "neu": "New Song"},
            {"path": "Artist/Album/one.flac", "feld": "album", "alt": "Wrong",
             "neu": "Other"},
        ])])
    outdir = tmp_path / "suggestions"
    lines = captured(monkeypatch)
    rc = cmd_analyze(args_for(export_dir, outdir, llm_url=server.url))
    check("analysis run succeeds", rc == 0, str(rc))
    check("external URL warns that the reasoning budget is server-side",
          any(i18n.t("analyze.warn.reasoning_budget",
                     budget=client.REASONING_BUDGET_TOKENS) in line
              for line in lines), str(lines[:6]))
    monkeypatch.undo()
    names = sorted(item.name for item in outdir.iterdir())
    check("all five files are written", names == sorted([
        "bericht.md", "my_rules.vorschlag.ini", "fixes.vorschlag.csv",
        "verworfen.md", "vorschlaege.json"]), str(names))
    report = (outdir / "bericht.md").read_text(encoding="utf-8")
    check("report contains overview section and finding",
          "## Overview (chunk 1)" in report
          and "Mixed genre" in report and "Use one genre" in report, report)
    check("report mentions the outdated alt hint",
          i18n.t_in("en", "analyze.output.report.note_alt") in report)
    rejected = (outdir / "verworfen.md").read_text(encoding="utf-8")
    check("verworfen names the rejected fix and reason",
          "Wrong" in rejected
          and i18n.t_in("en", "analyze.reject.alt", cell="Album") in rejected,
          rejected)
    payload = json.loads((outdir / "vorschlaege.json").read_text(encoding="utf-8"))
    check("JSON is complete with chunk numbers",
          payload["version"] == 1
          and payload["chunks"] == len(prompt.build_chunks(
              export_reader.read_export(export_dir, "en"), 8000, "en"))
          and all("chunk" in item for item in payload["accepted"]["findings"])
          and all("chunk" in item for item in payload["accepted"]["rules"])
          and all("chunk" in item for item in payload["accepted"]["fixes"])
          and all("chunk" in item and "reason" in item
                  for item in payload["rejected"]),
          json.dumps(payload)[:300])
    check("accepted fix and rule are in the files",
          "Artist/Album/one.flac;title;Song;New Song"
          in (outdir / "fixes.vorschlag.csv").read_text(encoding="utf-8")
          and "[Artist]\nArtist = The Artist" in
          (outdir / "my_rules.vorschlag.ini").read_text(encoding="utf-8"))
    stats = current_stats("analyze")
    check("stats carry the required keys",
          {"files", "chunks", "failed", "rules", "fixes", "findings",
           "rejected", "cache_hits", "outdir"} <= set(stats), str(stats))
    check("stats point to the resolved output folder",
          stats["outdir"] == str(outdir.resolve()), str(stats))

    check("export folder is untouched", digest_tree(export_dir) == export_before)
    check("music folder is untouched", digest_tree(music) == music_before)

    # Default output folder next to the export.
    server2 = fake_llm()
    rc = cmd_analyze(args_for(export_dir, None, llm_url=server2.url))
    default_out = export_dir.with_name(export_dir.name + "-vorschlaege")
    check("default output folder is <export>-vorschlaege",
          rc == 0 and default_out.is_dir(), str(rc))

    # Existing non-empty output folder -> exit 2.
    server3 = fake_llm()
    nonempty = tmp_path / "nonempty"
    nonempty.mkdir()
    (nonempty / "keep.txt").write_text("keep", encoding="utf-8")
    rc = cmd_analyze(args_for(export_dir, nonempty, llm_url=server3.url))
    check("non-empty output folder is refused", rc == 2 and len(server3.httpd.requests) == 0)
    check("non-empty output folder is untouched",
          (nonempty / "keep.txt").read_text(encoding="utf-8") == "keep")

    # Existing empty output folder is allowed.
    server4 = fake_llm()
    empty = tmp_path / "empty-out"
    empty.mkdir()
    rc = cmd_analyze(args_for(export_dir, empty, llm_url=server4.url))
    check("empty output folder is accepted", rc == 0 and (empty / "bericht.md").is_file())

    # Output inside the export folder -> exit 2.
    server5 = fake_llm()
    inside = export_dir / "out"
    rc = cmd_analyze(args_for(export_dir, inside, llm_url=server5.url))
    check("output inside export is refused", rc == 2 and not inside.exists())
    check("output inside export rejects before requests",
          len(server5.httpd.requests) == 0)

    # No request is sent for a budget failure and no folder is created.
    server6 = fake_llm()
    fresh = tmp_path / "fresh-budget"
    rc = cmd_analyze(args_for(export_dir, fresh, llm_url=server6.url,
                              llm_ctx=2048))
    check("budget failure leaves no output folder", rc == 2 and not fresh.exists())


# ---------------------------------------------------------------------------
# 8. cache

def test_cache(tmp_path, fake_llm, monkeypatch) -> None:
    export_dir = tmp_path / "export"
    make_export(export_dir, [row("Artist/one.flac", artist="Artist", title="One")],
                prompt_rules="")
    cache_dir = config.current_paths().cache_dir / "llm"
    server = fake_llm()
    out1 = tmp_path / "out1"
    rc = cmd_analyze(args_for(export_dir, out1, llm_url=server.url))
    check("first cached run succeeds", rc == 0, str(rc))
    check("first run asks the server once", len(server.httpd.requests) == 1)
    check("first run has no cache hit",
          current_stats("analyze").get("cache_hits") == 0,
          str(current_stats("analyze")))
    cached_files = list(cache_dir.glob("*.json"))
    check("one cache file exists under cache_dir/llm", len(cached_files) == 1,
          str(list(cache_dir.iterdir())))
    stored = json.loads(cached_files[0].read_text(encoding="utf-8"))
    check("cache file has version and data",
          stored.get("version") == 1 and isinstance(stored.get("data"), dict))

    out2 = tmp_path / "out2"
    rc = cmd_analyze(args_for(export_dir, out2, llm_url=server.url))
    check("second cached run succeeds", rc == 0, str(rc))
    check("second run does not ask the server again",
          len(server.httpd.requests) == 1)
    check("second run reports a cache hit",
          current_stats("analyze").get("cache_hits") == 1,
          str(current_stats("analyze")))
    check("cached run produces identical output", digest_tree(out1) == digest_tree(out2))

    # Changed TSV row -> new request.
    make_export(export_dir, [row("Artist/one.flac", artist="Artist",
                                 title="Changed")], prompt_rules="")
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out3", llm_url=server.url))
    check("changed chunk asks the server again",
          rc == 0 and len(server.httpd.requests) == 2,
          str(len(server.httpd.requests)))

    # --no-cache always asks, even with unchanged data.
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out4", llm_url=server.url,
                              no_cache=True))
    check("--no-cache bypasses the cache",
          rc == 0 and len(server.httpd.requests) == 3,
          str(len(server.httpd.requests)))

    # Corrupt cache file is ignored and rewritten.
    for path in cache_dir.glob("*.json"):
        if path.name == cached_files[0].name:
            path.write_text("{broken", encoding="utf-8")
    make_export(export_dir, [row("Artist/one.flac", artist="Artist", title="One")],
                prompt_rules="")
    server2 = fake_llm()
    # Same prompt/url caches key includes model, not URL; use --no-cache off.
    # The first cache entry belongs to this data; corrupt it and make sure the
    # request is sent again.
    # (Cache dir also has the "Changed" entry, so pick by running first.)
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out5", llm_url=server2.url))
    check("corrupt cache causes a new request",
          rc == 0 and len(server2.httpd.requests) == 1,
          str(len(server2.httpd.requests)))
    rewritten = [p for p in cache_dir.glob("*.json")
                 if json.loads(p.read_text(encoding="utf-8")).get("version") == 1]
    check("corrupt cache file is rewritten", bool(rewritten))

    # Cache write failures do not abort the run.
    def broken_write(path, text, encoding="utf-8"):
        raise OSError("disk full")

    monkeypatch.setattr(client, "atomic_write_text", broken_write)
    server3 = fake_llm()
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out6", llm_url=server3.url,
                              no_cache=False))
    # The uncorrupted entry from above may be a hit; delete cache to force a write.
    for path in cache_dir.glob("*.json"):
        path.unlink()
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out7", llm_url=server3.url,
                              no_cache=False))
    check("cache write failure does not abort", rc == 0, str(rc))
    monkeypatch.undo()


# ---------------------------------------------------------------------------
# 9. cancellation

def test_cancel(tmp_path, fake_llm, monkeypatch) -> None:
    export_dir = tmp_path / "export"
    make_export(export_dir, [
        row("A/1.flac", artist="A", title="One"),
        row("B/1.flac", artist="B", title="Two"),
    ], prompt_rules="")
    server = fake_llm()
    token = CancelToken()
    token.cancel()
    fresh = tmp_path / "cancelled-out"
    rc = cmd_analyze(args_for(export_dir, fresh, llm_url=server.url,
                              cancel=token))
    check("pre-cancelled run returns 130", rc == 130, str(rc))
    check("no request is sent when cancelled", len(server.httpd.requests) == 0)
    check("no output folder remains after cancel", not fresh.exists())

    # Cancel between chunks (triggered from the fake server after the first).
    server2 = fake_llm()
    token2 = CancelToken()
    server2.httpd.on_request = lambda body: token2.cancel()
    fresh2 = tmp_path / "cancelled-between"
    rc = cmd_analyze(args_for(export_dir, fresh2, llm_url=server2.url,
                              cancel=token2))
    check("cancel between chunks returns 130", rc == 130, str(rc))
    check("runner stops after the first chunk",
          len(server2.httpd.requests) == 1, str(len(server2.httpd.requests)))
    check("no partial output folder after cancel between chunks",
          not fresh2.exists())

    # Managed server process is terminated on cancellation.
    gguf = tmp_path / "model.gguf"
    gguf.write_bytes(b"GGUF")
    server3 = fake_llm()
    token3 = CancelToken()
    server3.httpd.on_request = lambda body: token3.cancel()
    events = {"args": None, "terminated": 0, "waited": 0, "killed": 0}

    class FakeProcess:
        def __init__(self, args, kwargs):
            events["args"] = list(args)
            events["kwargs"] = kwargs
            self.returncode = None
            self._handle = kwargs.get("stdout")
            if self._handle is not None:
                self._handle.write(b"llama-server log line\n")
                self._handle.flush()
        def poll(self):
            return self.returncode
        def terminate(self):
            events["terminated"] += 1
            self.returncode = 0
        def wait(self, timeout=None):
            events["waited"] += 1
            return 0
        def kill(self):
            events["killed"] += 1
            self.returncode = -9

    monkeypatch.setattr(external, "available",
                        lambda tool: tool is external.LLAMA_SERVER or True)
    monkeypatch.setattr(client.subprocess, "Popen",
                        lambda args, **kwargs: FakeProcess(args, kwargs))
    monkeypatch.setattr(client.ManagedLlamaServer, "_free_port",
                        staticmethod(lambda: server3.port))
    rc = cmd_analyze(args_for(export_dir, tmp_path / "gguf-out", llm_gguf=str(gguf),
                              cancel=token3))
    check("cancel with managed server returns 130", rc == 130, str(rc))
    check("managed server received the expected arguments",
          events["args"] is not None
          and str(gguf) in events["args"]
          and "--port" in events["args"]
          and "--ctx-size" in events["args"]
          and "--reasoning-budget" in events["args"]
          and events["args"][events["args"].index("--reasoning-budget") + 1]
          == str(client.REASONING_BUDGET_TOKENS),
          str(events["args"]))
    check("managed server process was terminated",
          events["terminated"] >= 1 and events["waited"] >= 1, str(events))
    check("managed server health was polled",
          "/health" in server3.httpd.health_calls, str(server3.httpd.health_calls))
    check("managed server log file is removed",
          not any(Path("/tmp").glob("sortiton-llama-*.log")),
          "temporary log file still exists")


# ---------------------------------------------------------------------------
# 10. managed server start

def test_server_start(tmp_path, monkeypatch) -> None:
    gguf = tmp_path / "model.gguf"
    gguf.write_bytes(b"GGUF")
    export_dir = tmp_path / "export"
    make_export(export_dir, [row("Artist/one.flac", artist="Artist")],
                prompt_rules="")

    lines = captured(monkeypatch)
    monkeypatch.setattr(external, "available",
                        lambda tool: False if tool is external.LLAMA_SERVER else True)
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out-missing",
                              llm_gguf=str(gguf)))
    check("missing llama-server exits 2", rc == 2, str(rc))
    joined = "\n".join(lines)
    check("missing llama-server shows the existing hint",
          "llama-server" in joined
          and i18n.t("external.hint.llama_server") in joined, joined[-500:])
    check("no output folder for missing server",
          not (tmp_path / "out-missing").exists())

    # Both --llm-url (explicit) and --llm-gguf -> exit 2.
    monkeypatch.setattr(external, "available", lambda tool: True)
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out-both", llm_gguf=str(gguf),
                              llm_url="http://127.0.0.1:9/v1"))
    check("explicit --llm-url with --llm-gguf exits 2", rc == 2, str(rc))
    lines.clear()
    rc = cmd_analyze(args_for(export_dir, tmp_path / "out-both2", llm_gguf=str(gguf),
                              llm_url=""))
    check("empty --llm-url is not treated as explicit", rc != 2 or
          "llama-server" in "\n".join(lines))

    # Managed server args, health polling, cleanup.
    events = {"args": None, "terminated": 0, "waited": 0, "health": []}

    class FakeProcess:
        def __init__(self, args, kwargs):
            events["args"] = list(args)
            events["kwargs"] = kwargs
            self.returncode = None
        def poll(self):
            return self.returncode
        def terminate(self):
            events["terminated"] += 1
            self.returncode = 0
        def wait(self, timeout=None):
            events["waited"] += 1
            return 0
        def kill(self):
            self.returncode = -9

    health_results = [OSError("not up"), SimpleNamespace(status=200, close=lambda: None)]
    def fake_urlopen(url, timeout=None):
        events["health"].append(url)
        result = health_results.pop(0)
        if isinstance(result, BaseException):
            raise result
        return result

    monkeypatch.setattr(client.ManagedLlamaServer, "_free_port",
                        staticmethod(lambda: 18765))
    monkeypatch.setattr(client.subprocess, "Popen",
                        lambda args, **kwargs: FakeProcess(args, kwargs))
    monkeypatch.setattr(client.urllib.request, "urlopen", fake_urlopen)
    server = client.ManagedLlamaServer(gguf, 12288, startup_timeout=2.0,
                                       poll_interval=0.001)
    server.start()
    check("server base_url uses the chosen port",
          server.base_url == "http://127.0.0.1:18765/v1", server.base_url)
    args = events["args"]
    check("Popen arguments include model, host, port, ctx and reasoning budget",
          args[0] == "llama-server" and "-m" in args
          and args[args.index("-m") + 1] == str(gguf)
          and args[args.index("--host") + 1] == "127.0.0.1"
          and args[args.index("--port") + 1] == "18765"
          and args[args.index("--ctx-size") + 1] == "12288"
          and args[args.index("--reasoning-budget") + 1]
          == str(client.REASONING_BUDGET_TOKENS), str(args))
    check("stdin is DEVNULL and output goes to a temporary log",
          events["kwargs"].get("stdin") is subprocess.DEVNULL
          and events["kwargs"].get("stdout") is not None)
    check("health endpoint is polled until healthy",
          events["health"] == ["http://127.0.0.1:18765/health",
                               "http://127.0.0.1:18765/health"],
          str(events["health"]))
    log_path = server._log_path
    server.stop()
    check("stop terminates and waits", events["terminated"] == 1
          and events["waited"] >= 1)
    check("log file is deleted on stop", log_path is not None and not log_path.exists())

    # A custom reasoning budget reaches the server command line.
    events.clear()
    events.update({"args": None, "kwargs": {}, "terminated": 0, "waited": 0,
                   "health": []})
    health_results[:] = [SimpleNamespace(status=200, close=lambda: None)]
    server = client.ManagedLlamaServer(gguf, 12288, reasoning_budget=0,
                                       startup_timeout=2.0, poll_interval=0.001)
    server.start()
    args = events["args"]
    check("custom reasoning budget is passed to llama-server",
          args[args.index("--reasoning-budget") + 1] == "0", str(args))
    server.stop()

    # Process exits before health -> error includes log tail.
    class DyingProcess(FakeProcess):
        def __init__(self, args, kwargs):
            super().__init__(args, kwargs)
            handle = kwargs.get("stdout")
            if handle is not None:
                handle.write(b"line1\nline2\nfatal boom\n")
                handle.flush()
            self.returncode = 3
        def poll(self):
            return self.returncode

    events["terminated"] = 0
    monkeypatch.setattr(client.subprocess, "Popen",
                        lambda args, **kwargs: DyingProcess(args, kwargs))
    server2 = client.ManagedLlamaServer(gguf, 4096, startup_timeout=1.0,
                                        poll_interval=0.001)
    with pytest.raises(client.LlmError) as error:
        server2.start()
    check("early process exit is a server failure",
          error.value.key == "analyze.server.failed"
          and "fatal boom" in str(error.value.params.get("error", "")),
          str(error.value.params))
    check("early process exit still terminates/cleans up",
          events["terminated"] >= 1)

    # Health never becomes ready -> timeout error, process stopped.
    monkeypatch.setattr(client.subprocess, "Popen",
                        lambda args, **kwargs: FakeProcess(args, kwargs))
    monkeypatch.setattr(client.urllib.request, "urlopen",
                        lambda url, timeout=None: (_ for _ in ()).throw(
                            OSError("still down")))
    server3 = client.ManagedLlamaServer(gguf, 4096, startup_timeout=0.03,
                                        poll_interval=0.005)
    with pytest.raises(client.LlmError) as error:
        server3.start()
    check("health timeout raises server failure",
          error.value.key == "analyze.server.failed", error.value.key)


# ---------------------------------------------------------------------------
# 11. CLI / registry / tokens

def test_cli_registry_and_tokens() -> None:
    from sortiton import __all__ as public_names, cli

    check("analyze is registered in FEATURES",
          [feature.key for feature in FEATURES]
          == ["export", "analyze", "fixes", "dedupe"])
    analyze = feature_by_key("analyze")
    check("feature lookup returns analyze", analyze is FEATURE)
    check("cmd_analyze is part of the public API",
          hasattr(__import__("sortiton"), "cmd_analyze")
          and "cmd_analyze" in public_names)

    names = [option.name for option in FEATURE.options]
    check("all options exist with unique names and flags",
          len(names) == len(set(names)) == 13, str(names))
    flags = [flag for option in FEATURE.options for flag in option.flags]
    check("flags are unique", len(flags) == len(set(flags)), str(flags))
    check("paths have source/output roles",
          next(o for o in FEATURE.options if o.name == "export_dir").path_role
          == "source_folder"
          and next(o for o in FEATURE.options if o.name == "output").path_role
          == "output_folder"
          and next(o for o in FEATURE.options if o.name == "llm_gguf").path_role
          == "input_file")
    check("output_outside_source is set", FEATURE.output_outside_source)
    check("only llm_gguf requires llama-server",
          len(FEATURE.requires) == 1
          and FEATURE.requires[0].when == "llm_gguf"
          and FEATURE.requires[0].any_of == (external.LLAMA_SERVER,))
    check("LLAMA_SERVER is in TOOLS with a hint",
          external.LLAMA_SERVER in external.TOOLS
          and "external.hint.llama_server" in i18n.catalog("en")
          and "external.hint.llama_server" in i18n.catalog("de"))
    check("title/help keys exist in both catalogs",
          all(key in i18n.catalog("en") and key in i18n.catalog("de")
              for key in [FEATURE.title_key, FEATURE.help_key,
                          "gui.hint.analyze", "gui.job.analyze"]
              + [option.help_key for option in FEATURE.options]
              + [f"gui.settings.option.analyze.{option.name}"
                 for option in FEATURE.options
                 if option.section in ("report", "advanced")]))

    parser = cli._build_parser()
    parsed = parser.parse_args(["analyze", "exportdir", "--llm-url",
                                "http://127.0.0.1:9000/v1", "--llm-model",
                                "qwen", "--llm-ctx", "4096", "--llm-chunk-chars",
                                "2000", "--llm-timeout", "60", "--llm-retries", "2",
                                "--max-chunks", "3", "--no-cache",
                                "--report-language", "de",
                                "--output", "outdir"])
    check("CLI parses all analyze options",
          parsed.func is cmd_analyze and parsed.export_dir == "exportdir"
          and parsed.output == "outdir"
          and parsed.llm_url == "http://127.0.0.1:9000/v1"
          and parsed.llm_model == "qwen" and parsed.llm_ctx == 4096
          and parsed.llm_chunk_chars == 2000 and parsed.llm_timeout == 60
          and parsed.llm_retries == 2 and parsed.max_chunks == 3
          and parsed.no_cache is True and parsed.report_lang == "de",
          str(vars(parsed)))
    parsed_defaults = parser.parse_args(["analyze", "exportdir"])
    check("CLI defaults match the contract",
          parsed_defaults.output is None and parsed_defaults.llm_url is None
          and parsed_defaults.llm_gguf is None
          and parsed_defaults.llm_model == "local"
          and parsed_defaults.llm_ctx == 12288
          and parsed_defaults.llm_chunk_chars == 6000
          and parsed_defaults.llm_timeout == 600
          and parsed_defaults.llm_retries == 1
          and parsed_defaults.max_chunks == 0
          and parsed_defaults.no_cache is False
          and parsed_defaults.report_lang == "",
          str(vars(parsed_defaults)))
    with pytest.raises(SystemExit) as error:
        parser.parse_args(["analyze"])
    check("export_dir is required", error.value.code == 2)

    # --help output in both languages lists all options.
    for lang, word in (("de", "Export-Ordner"), ("en", "export folder")):
        env = dict(os.environ, SORTITON_LANG=lang)
        result = subprocess.run([sys.executable, str(BASE / "sortiton.py"),
                                 "analyze", "--help"], capture_output=True,
                                text=True, env=env, timeout=60, check=False)
        check(f"analyze --help works in {lang}", result.returncode == 0,
              (result.stderr or result.stdout)[-300:])
        check(f"analyze --help is translated in {lang}",
              word in result.stdout and "--llm-gguf" in result.stdout
              and "--max-chunks" in result.stdout, result.stdout[:300])


def test_analyze_i18n_keys() -> None:
    en, de = i18n.catalog("en"), i18n.catalog("de")
    check("catalogs have the same keys", set(en) == set(de),
          str(sorted(set(en) ^ set(de))[:10]))
    required = [
        "analyze.title", "cli.analyze.help", "cli.analyze.export_dir",
        "cli.analyze.output", "cli.analyze.llm_url", "cli.analyze.llm_gguf",
        "cli.analyze.llm_model", "cli.analyze.llm_ctx", "cli.analyze.chunk_chars",
        "cli.analyze.timeout", "cli.analyze.retries", "cli.analyze.max_chunks",
        "cli.analyze.no_cache", "cli.analyze.report_lang",
        "gui.hint.analyze", "gui.job.analyze", "gui.tool.analyze",
        "gui.tool.analyze.run", "gui.result.analyze.rules",
        "gui.result.analyze.fixes", "gui.result.analyze.findings",
        "gui.result.analyze.rejected", "gui.result.analyze.cache",
        "external.hint.llama_server", "analyze.server.start",
        "analyze.server.failed", "analyze.server.stopped", "analyze.progress.label",
        "analyze.cache.hit", "analyze.done", "analyze.prompt.system",
        "analyze.prompt.user", "analyze.prompt.overview",
        "analyze.prompt.rows", "analyze.prompt.no_rules",
        "analyze.prompt.evidence", "analyze.reject.fix_ungrounded",
        "analyze.reject.rule_collapse",
    ]
    for key in required:
        check(f"{key} exists in en and de", key in en and key in de, key)
    for suffix in ("export", "options", "output_not_empty",
                   "output_inside_export", "no_tsv", "columns", "budget",
                   "http", "timeout", "json", "schema"):
        key = f"analyze.error.{suffix}"
        check(f"{key} exists", key in en and key in de, key)
    for kind in ("fix", "rule", "finding", "chunk"):
        check(f"kind key {kind}",
              f"analyze.output.kind.{kind}" in en
              and f"analyze.output.kind.{kind}" in de)
    for source in ("model", "rule"):
        check(f"source key {source}",
              f"analyze.output.source.{source}" in en
              and f"analyze.output.source.{source}" in de)

    # Prompt contract: active rules block, task hint and data.
    export_data = export_reader.ExportData(
        Path("/tmp/export"), "de", "[Artist]\nA = B",
        {"summary": "S", "anomalies": "", "duplicates": ""}, COLUMNS,
        [export_reader.TrackRow("A/1.flac", {"path": "A/1.flac"}, 2)], 0)
    chunks = prompt.build_chunks(export_data, 1000, "de")
    kind = next(c for c in chunks if c.kind == "rows").kind
    user = prompt.user_prompt(export_data, next(c for c in chunks
                                                if c.kind == "rows"), "de")
    check("user prompt has active rules fenced block",
          "```ini\n[Artist]\nA = B\n```" in user, user)
    check("user prompt includes task hint",
          i18n.t_in("de", f"analyze.prompt.{kind}") in user, user)
    check("user prompt includes TSV columns and data",
          "path, artist" in user and "A/1.flac" in user, user)
    empty = export_reader.ExportData(
        Path("/tmp/export"), "en", "", {}, COLUMNS, [], 0)
    check("empty rules fall back to no_rules text",
          i18n.t_in("en", "analyze.prompt.no_rules")
          in prompt.user_prompt(empty, prompt.Chunk(1, "rows", "G", (),
                                                    "", COLUMNS), "en"))


@pytest.mark.external
def test_real_llama_gguf(tmp_path) -> None:
    """Optional integration test against a real llama-server and GGUF."""
    gguf_text = os.environ.get("SORTITON_TEST_LLM_GGUF", "")
    if not gguf_text or not Path(gguf_text).is_file():
        pytest.skip("SORTITON_TEST_LLM_GGUF is not set to an existing GGUF")
    if not external.available(external.LLAMA_SERVER):
        pytest.skip("llama-server is not installed")
    export_dir = tmp_path / "export"
    make_export(export_dir, [row("Artist/one.flac", artist="Artist",
                                 title="One")], prompt_rules="")
    outdir = tmp_path / "out"
    rc = cmd_analyze(args_for(export_dir, outdir, llm_gguf=gguf_text,
                              max_chunks=1, llm_ctx=4096))
    check("real llama-server run finishes", rc in (0, 1), str(rc))
    for name in ("bericht.md", "my_rules.vorschlag.ini", "fixes.vorschlag.csv",
                 "verworfen.md", "vorschlaege.json"):
        check(f"real run writes {name}", (outdir / name).is_file())
