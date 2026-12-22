"""Minimal OpenAI-compatible HTTP client and managed ``llama-server``."""

from __future__ import annotations

import hashlib
import json
import os
import re
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from ... import external, i18n
from ...cancel import NO_CANCEL, Cancelled
from ...fileops import atomic_write_text
from .prompt import PROMPT_VERSION, TRUNCATION_MAX_TOKENS, build_schema

HEALTH_POLL_INTERVAL = 0.2
HEALTH_TIMEOUT = 60.0
SERVER_STOP_TIMEOUT = 5.0
REASONING_BUDGET_TOKENS = 512
"""Maximum reasoning tokens for a managed llama-server (0 would disable it)."""

RETRY_TEMPERATURE = 0.3
"""Temperature of the first retry after an unparsable reply.

With ``temperature=0`` and ``seed=0`` an identical retry would return the same
broken text, so the retry nudges the sampler instead. Each further retry adds
``RETRY_TEMPERATURE_STEP`` so no two attempts are identical.
"""

RETRY_TEMPERATURE_STEP = 0.1
"""Temperature increase per additional retry after an unparsable reply."""


class LlmError(Exception):
    """A request or server error; carries an i18n key and safe parameters.

    The message never contains prompt text or model output.
    """

    def __init__(self, key: str, **params: object) -> None:
        super().__init__(key)
        self.key = key
        self.params = params

    def text(self) -> str:
        """The translated message."""
        return i18n.t(self.key, **self.params)


@dataclass(frozen=True)
class LlmReply:
    """One parsed model reply and whether it came from the cache."""

    data: dict
    cache_hit: bool


class _BadReply(Exception):
    """The server reply did not contain a JSON object."""


class _HttpStatus(Exception):
    """The server answered with a non-success HTTP status."""

    def __init__(self, code: int) -> None:
        super().__init__(str(code))
        self.code = code


class _Timeout(Exception):
    """The request timed out."""


class _Truncated(Exception):
    """The reply used its whole output budget while still thinking."""


class _NetworkError(Exception):
    """The server could not be reached."""


def _extract_json(content: str) -> dict:
    """Parse a JSON object, either directly or from a fenced ```json block."""
    if not isinstance(content, str):
        raise _BadReply
    candidates: list[str] = [content.strip()]
    for match in re.finditer(r"```(?:json)?[ \t]*\r?\n?(.*?)```", content,
                             flags=re.IGNORECASE | re.DOTALL):
        candidates.append(match.group(1).strip())
    for candidate in candidates:
        if not candidate:
            continue
        try:
            data = json.loads(candidate)
        except (ValueError, TypeError):
            continue
        if isinstance(data, dict):
            return data
    raise _BadReply


class LlamaClient:
    """Sequential client for a llama.cpp (or compatible) chat endpoint."""

    temperature = 0
    seed = 0

    def __init__(self, base_url: str, model: str, timeout: int,
                 retries: int, cache_dir: Path | None,
                 escalation_cap: int = TRUNCATION_MAX_TOKENS) -> None:
        self.base_url = str(base_url)
        self.model = str(model)
        self.timeout = int(timeout)
        self.retries = max(0, int(retries))
        self.cache_dir = Path(cache_dir) if cache_dir is not None else None
        # Upper bound for the doubled budget after a truncated reply; the CLI
        # passes prompt.output_token_cap(llm_ctx) so the context still fits.
        self.escalation_cap = max(1, int(escalation_cap))

    def request_advice(self, *, system: str, user: str, schema: dict,
                       cache_key: str, max_tokens: int) -> LlmReply:
        """Ask one chunk; use the cache when enabled and return the parsed object."""
        path: Path | None = None
        if self.cache_dir is not None:
            digest = self._digest(system, user, schema, cache_key, max_tokens)
            path = self.cache_dir / f"{digest}.json"
            cached = self._read_cache(path)
            if cached is not None:
                return LlmReply(cached, True)

        use_schema = True
        enable_thinking = True
        retry_left = self.retries
        budget = int(max_tokens)
        temperature = self.temperature
        while True:
            try:
                content = self._post(system, user, schema, budget, use_schema,
                                     enable_thinking, temperature)
                data = _extract_json(content)
                break
            except _HttpStatus as error:
                if error.code in (400, 422) and use_schema:
                    # Older servers reject response_format; ask once with a
                    # plain "JSON only" prompt instead.
                    use_schema = False
                    continue
                if error.code in (400, 422) and enable_thinking:
                    # Servers without chat_template_kwargs support reject the
                    # extra field; retry without it.
                    enable_thinking = False
                    continue
                if 500 <= error.code < 600 and retry_left > 0:
                    retry_left -= 1
                    continue
                raise LlmError("analyze.error.http", status=error.code) from error
            except _Truncated as error:
                if enable_thinking:
                    # An external server may have no reasoning budget configured;
                    # ask again without the thinking request instead of looping.
                    enable_thinking = False
                    continue
                if budget < self.escalation_cap:
                    # The reply hit the output limit while writing JSON; a
                    # second identical request would hit it again.
                    budget = min(self.escalation_cap, budget * 2)
                    continue
                # At the cap another identical request cannot help.
                raise LlmError("analyze.error.json") from error
            except _Timeout as error:
                if retry_left > 0:
                    retry_left -= 1
                    continue
                raise LlmError("analyze.error.timeout",
                               timeout=self.timeout) from error
            except _NetworkError as error:
                if retry_left > 0:
                    retry_left -= 1
                    continue
                raise LlmError("analyze.error.http", status="?") from error
            except _BadReply as error:
                if retry_left > 0:
                    retry_left -= 1
                    # A deterministic retry would repeat the same broken text;
                    # every attempt gets its own temperature.
                    attempt = self.retries - retry_left
                    temperature = (RETRY_TEMPERATURE
                                   + RETRY_TEMPERATURE_STEP * (attempt - 1))
                    continue
                raise LlmError("analyze.error.json") from error

        if path is not None:
            self._write_cache(path, data)
        return LlmReply(data, False)

    def _digest(self, system: str, user: str, schema: dict,
                cache_key: str, max_tokens: int) -> str:
        """SHA-256 over everything that changes the answer."""
        parts = [
            PROMPT_VERSION,
            system,
            user,
            json.dumps(schema, sort_keys=True, ensure_ascii=False),
            self.model,
            str(int(max_tokens)),
            str(self.temperature),
            str(self.seed),
            str(cache_key or ""),
        ]
        return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()

    def _post(self, system: str, user: str, schema: dict, max_tokens: int,
              use_schema: bool, enable_thinking: bool = True,
              temperature: float | None = None) -> str:
        """One HTTP request; return the assistant message content."""
        payload: dict = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": self.temperature if temperature is None else temperature,
            "seed": self.seed,
            "max_tokens": int(max_tokens),
        }
        if enable_thinking:
            # Models whose chat template checks enable_thinking think briefly
            # within the server's --reasoning-budget before writing the JSON.
            # request_advice omits the field on HTTP 400/422 and falls back to
            # a non-thinking request when the budget is exhausted.
            payload["chat_template_kwargs"] = {"enable_thinking": True}
        if use_schema:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": "sortiton_advice",
                    "strict": True,
                    "schema": schema,
                },
            }
        url = self.base_url.rstrip("/") + "/chat/completions"
        try:
            request = urllib.request.Request(
                url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except ValueError as error:
            raise _NetworkError from error
        except urllib.error.HTTPError as error:
            # Read a little so the connection can be reused/closed, but never
            # report the body: it may echo library data.
            try:
                error.read(300)
            except Exception:  # noqa: BLE001 - best effort only
                pass
            try:
                error.close()
            except Exception:  # noqa: BLE001
                pass
            raise _HttpStatus(error.code) from error
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            reason = getattr(error, "reason", error)
            if isinstance(reason, (TimeoutError, socket.timeout)) or \
                    isinstance(error, (TimeoutError, socket.timeout)):
                raise _Timeout from error
            raise _NetworkError from error

        try:
            envelope = json.loads(raw)
            choice = envelope["choices"][0]
            content = choice["message"]["content"]
        except (ValueError, TypeError, KeyError, IndexError) as error:
            raise _BadReply from error
        if choice.get("finish_reason") == "length":
            # The reply hit the output limit. Half-written JSON must not be
            # treated as a bad reply: a retry needs a bigger budget instead.
            # A complete object that merely ran into the limit is still used.
            if not isinstance(content, str):
                raise _Truncated
            try:
                _extract_json(content)
            except _BadReply:
                raise _Truncated from None
        if not isinstance(content, str):
            raise _BadReply
        return content

    @staticmethod
    def _read_cache(path: Path) -> dict | None:
        """A cached answer, or ``None`` when the file is missing or malformed."""
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return None
        try:
            stored = json.loads(raw)
        except ValueError:
            return None
        if not isinstance(stored, dict) or stored.get("version") != 1:
            return None
        data = stored.get("data")
        return data if isinstance(data, dict) else None

    @staticmethod
    def _write_cache(path: Path, data: dict) -> None:
        """Store an answer; cache errors never abort a run."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_text(
                path, json.dumps({"version": 1, "data": data},
                                 ensure_ascii=False))
        except (OSError, TypeError, ValueError):
            pass


class ManagedLlamaServer:
    """A ``llama-server`` child process bound to a free local port."""

    def __init__(self, gguf: Path, llm_ctx: int, cancel=NO_CANCEL, *,
                 reasoning_budget: int = REASONING_BUDGET_TOKENS,
                 startup_timeout: float = HEALTH_TIMEOUT,
                 poll_interval: float = HEALTH_POLL_INTERVAL) -> None:
        self.gguf = Path(gguf)
        self.llm_ctx = int(llm_ctx)
        self.cancel = cancel if cancel is not None else NO_CANCEL
        self.reasoning_budget = int(reasoning_budget)
        self.startup_timeout = float(startup_timeout)
        self.poll_interval = float(poll_interval)
        self.port: int | None = None
        self._process = None
        self._log_path: Path | None = None

    @property
    def base_url(self) -> str:
        """The OpenAI-compatible base URL of the running server."""
        if self.port is None:
            return ""
        return f"http://127.0.0.1:{self.port}/v1"

    @staticmethod
    def _free_port() -> int:
        """Pick a free local port (a small race is acceptable here)."""
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            return int(sock.getsockname()[1])

    def start(self) -> "ManagedLlamaServer":
        """Start the process and wait until ``/health`` answers."""
        if not external.available(external.LLAMA_SERVER):
            missing = external.format_missing(
                [external.Requirement((external.LLAMA_SERVER,))])
            raise LlmError("analyze.server.failed", error=missing)
        self.port = self._free_port()
        descriptor, temporary = tempfile.mkstemp(
            prefix="sortiton-llama-", suffix=".log")
        self._log_path = Path(temporary)
        handle = os.fdopen(descriptor, "w+b")
        try:
            self._process = subprocess.Popen(
                [external.LLAMA_SERVER.binary, "-m", str(self.gguf),
                 "--host", "127.0.0.1", "--port", str(self.port),
                 "--ctx-size", str(self.llm_ctx),
                 "--reasoning-budget", str(self.reasoning_budget)],
                stdin=subprocess.DEVNULL, stdout=handle,
                stderr=subprocess.STDOUT)
        except OSError as error:
            handle.close()
            self._remove_log()
            raise LlmError("analyze.server.failed", error=str(error)) from error
        handle.close()
        try:
            self._wait_ready()
        except BaseException:
            self.stop()
            raise
        return self

    def _wait_ready(self) -> None:
        """Poll ``/health`` until the server is up, the process exits or time is over."""
        deadline = time.monotonic() + self.startup_timeout
        health_url = f"http://127.0.0.1:{self.port}/health"
        while True:
            self.cancel.check()
            process = self._process
            if process is not None and process.poll() is not None:
                raise LlmError("analyze.server.failed",
                               error=self._log_tail() or "?")
            if time.monotonic() >= deadline:
                tail = self._log_tail()
                message = i18n.t("analyze.server.timeout",
                                 timeout=int(self.startup_timeout))
                if tail:
                    message += "\n" + tail
                raise LlmError("analyze.server.failed", error=message)
            try:
                response = urllib.request.urlopen(health_url, timeout=1.0)
            except urllib.error.HTTPError as error:
                try:
                    error.close()
                except Exception:  # noqa: BLE001 - best effort only
                    pass
            except (urllib.error.URLError, TimeoutError, OSError,
                    ValueError, _Timeout):
                pass
            else:
                status = getattr(response, "status", None)
                if status is None and hasattr(response, "getcode"):
                    status = response.getcode()
                close = getattr(response, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:  # noqa: BLE001
                        pass
                if status is None or 200 <= int(status) < 300:
                    return
            time.sleep(self.poll_interval)

    def _log_tail(self, max_lines: int = 10) -> str:
        """The last non-empty lines of the server's temporary log."""
        if self._log_path is None:
            return ""
        try:
            text = self._log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        lines = [line.rstrip("\r") for line in text.splitlines() if line.strip()]
        return "\n".join(lines[-max_lines:])

    def _remove_log(self) -> None:
        """Delete the temporary log file, ignoring errors."""
        path, self._log_path = self._log_path, None
        if path is not None:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def stop(self) -> None:
        """Terminate the child process (kill after five seconds) and clean up."""
        process, self._process = self._process, None
        if process is not None:
            try:
                process.terminate()
            except (OSError, ProcessLookupError):
                pass
            try:
                process.wait(timeout=SERVER_STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                try:
                    process.kill()
                except OSError:
                    pass
                try:
                    process.wait()
                except (OSError, subprocess.SubprocessError):
                    pass
            except (OSError, subprocess.SubprocessError):
                try:
                    process.kill()
                    process.wait()
                except (OSError, subprocess.SubprocessError):
                    pass
        self._remove_log()

    def __enter__(self) -> "ManagedLlamaServer":
        return self.start()

    def __exit__(self, exc_type, exc, tb) -> bool:
        self.stop()
        return False


__all__ = ["LlmError", "LlmReply", "LlamaClient", "ManagedLlamaServer",
           "build_schema", "Cancelled"]
