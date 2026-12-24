"""Optional OpenAI-compatible juror adapter with a fail-safe review path."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request


def request_headers(cfg: dict) -> dict:
    """HTTP headers for the juror; an API key only comes from the env var.

    The value is never returned by the caller's result, never written to
    JSONL/summary and never part of an error message.
    """
    headers = {"Content-Type": "application/json"}
    env_name = str(cfg.get("api_key_env") or "").strip()
    if env_name:
        token = os.environ.get(env_name)
        if token:
            headers["Authorization"] = f"Bearer {token}"
    return headers


def _urllib_transport(url: str, payload: dict, timeout: float,
                      headers: dict | None = None) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, headers=headers or {"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _usage_from_response(response: dict) -> dict | None:
    usage = response.get("usage") if isinstance(response, dict) else None
    if not isinstance(usage, dict):
        return None
    found = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        value = usage.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            found[key] = int(value)
    return found or None


def _extract_json(text: str) -> dict:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, re.S)
        if not match:
            raise ValueError("Juror-Antwort enthält kein JSON")
        data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("Juror-Antwort ist kein Objekt")
    return data


def parse_juror_response(response: dict) -> dict:
    choices = response.get("choices") if isinstance(response, dict) else None
    if not choices:
        raise ValueError("Juror-Antwort hat keine choices")
    choice = choices[0]
    message = choice.get("message") if isinstance(choice, dict) else None
    content = message.get("content", "") if isinstance(message, dict) else ""
    data = _extract_json(content)
    decision = str(data.get("decision", "")).lower()
    if decision not in ("fix", "keep", "uncertain", "review"):
        raise ValueError(f"ungültige Juror-Entscheidung: {decision!r}")
    p_fix = None
    for raw_p_fix in (data.get("p_fix"), data.get("confidence")):
        if (isinstance(raw_p_fix, (int, float))
                and not isinstance(raw_p_fix, bool)
                and 0.0 <= float(raw_p_fix) <= 1.0):
            p_fix = float(raw_p_fix)
            break
    # Logprobs and a numeric probability are optional: APIs that do not
    # support prefill/logprobs still answer with decision/preferred.
    logprobs = choice.get("logprobs") if isinstance(choice, dict) else None
    preferred = data.get("preferred")
    result = {
        "decision": decision,
        "preferred": str(preferred) if preferred is not None else "",
        "p_fix": p_fix,
        "probability_source": "logprobs" if logprobs is not None else "none",
        "reason": str(data.get("reason", "")),
        "raw": data,
    }
    if logprobs is not None:
        result["logprobs"] = logprobs
    usage = _usage_from_response(response)
    if usage:
        result["usage"] = usage
    return result


def _juror_error(exc: Exception) -> dict:
    message = f"{type(exc).__name__}: {exc}"
    return {
        "decision": "uncertain",
        "p_fix": 0.5,
        "probability_source": "none",
        "reason": f"Juror-Fehler (fail-safe review_keep): {message}",
        "error": message,
    }


def juror_decide(candidate: dict, card_text: str, rules: dict,
                 juror_url: str | None = None, transport=None) -> dict:
    cfg = rules.get("juror", {})
    endpoint = juror_url or cfg.get("endpoint") or cfg.get("base_url") or ""
    if not endpoint:
        return {"decision": "skipped", "p_fix": 0.5,
                "probability_source": "none", "reason": "kein Juror konfiguriert"}
    system = (
        "Du bist ein strenger Musik-Metadaten-Juror. Bewerte nur den Kandidaten. "
        "Gib ausschließlich JSON zurück: "
        '{"decision":"fix|keep|uncertain","p_fix":0.0,"reason":"..."}. '
        "fix bedeutet: alt ist ein Tagging-Fehler und sollte ref werden; keep bedeutet: alt ist beabsichtigt. "
        "Sei konservativ bei Titeln, Unicode, künstlerischen Schreibweisen und unsicheren Fällen."
    )
    payload = {
        "model": cfg.get("model", "juror"),
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": card_text},
        ],
        "temperature": float(cfg.get("temperature", 0.0)),
        "max_tokens": int(cfg.get("max_tokens", 128)),
        "stream": False,
    }
    if cfg.get("use_forced_prefix_logprobs", True):
        payload["logprobs"] = True
        payload["top_logprobs"] = 5
    if cfg.get("send_reasoning_params", True):
        if cfg.get("enable_thinking", False) is False:
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        if cfg.get("reasoning", False) is False:
            payload["reasoning_effort"] = "none"
    timeout = float(cfg.get("timeout_s", 15))
    headers = request_headers(cfg)
    max_retries = max(0, int(cfg.get("max_retries", 0) or 0))

    def send(body: dict) -> dict:
        if transport is not None:
            return transport(endpoint, body, timeout)
        return _urllib_transport(endpoint, body, timeout, headers=headers)

    attempt = 0
    logprobs_fallback = False
    current = payload
    while True:
        try:
            return parse_juror_response(send(current))
        except urllib.error.HTTPError as exc:
            # A strict API may reject logprobs/forced-prefix options; retry
            # once without them instead of treating the card as failed.
            try:
                if exc.code == 400 and current.get("logprobs") and not logprobs_fallback:
                    logprobs_fallback = True
                    current = {key: value for key, value in current.items()
                               if key not in ("logprobs", "top_logprobs")}
                    continue
                if exc.code >= 500 and attempt < max_retries:
                    attempt += 1
                    continue
                return _juror_error(exc)
            finally:
                exc.close()
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt < max_retries:
                attempt += 1
                continue
            return _juror_error(exc)
        except (ValueError, json.JSONDecodeError) as exc:
            return _juror_error(exc)
