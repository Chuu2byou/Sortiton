"""Optional OpenAI-compatible juror adapter with a fail-safe review path."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request


def _urllib_transport(url: str, payload: dict, timeout: float) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"}, method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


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
    if decision not in ("fix", "keep", "uncertain"):
        raise ValueError(f"ungültige Juror-Entscheidung: {decision!r}")
    p_fix = data.get("p_fix", data.get("confidence"))
    if not isinstance(p_fix, (int, float)) or not 0.0 <= float(p_fix) <= 1.0:
        raise ValueError("Juror p_fix fehlt oder liegt außerhalb 0..1")
    result = {
        "decision": decision,
        "p_fix": float(p_fix),
        "reason": str(data.get("reason", "")),
        "raw": data,
    }
    logprobs = choice.get("logprobs") if isinstance(choice, dict) else None
    if logprobs is not None:
        result["logprobs"] = logprobs
    return result


def juror_decide(candidate: dict, card_text: str, rules: dict, juror_url: str,
                 transport=None) -> dict:
    cfg = rules.get("juror", {})
    if not juror_url:
        return {"decision": "skipped", "p_fix": 0.5, "reason": "kein Juror konfiguriert"}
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
    if cfg.get("enable_thinking", False) is False:
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    if cfg.get("reasoning", False) is False:
        payload["reasoning_effort"] = "none"
    timeout = float(cfg.get("timeout_s", 15))
    try:
        response = (transport or _urllib_transport)(juror_url, payload, timeout)
        return parse_juror_response(response)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as exc:
        return {
            "decision": "uncertain",
            "p_fix": 0.5,
            "reason": f"Juror-Fehler (fail-safe review_keep): {type(exc).__name__}: {exc}",
            "error": f"{type(exc).__name__}: {exc}",
        }
