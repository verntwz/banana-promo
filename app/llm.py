"""One small interface for every LLM: `complete(prompt, system, json_schema=None)`.

Choose the provider with env vars:

- LLM_PROVIDER = anthropic (default) | openai | ollama | offline
- LLM_MODEL    = model name (defaults per provider below)
- LLM_EFFORT   = low | medium | high (Anthropic only, default low: routing and SQL are short tasks)
- LLM_CACHE    = 1 (default) caches responses on disk by prompt hash; 0 turns it off
- OPENAI_BASE_URL / OPENAI_API_KEY for any OpenAI-compatible API
- OLLAMA_HOST (default http://localhost:11434) for a local model

`offline` uses no model at all. The Copilot then falls back to simple rules and templates,
so the app still runs with no key and no internet.

Every call is logged to .cache/llm_calls.jsonl (prompt and response length, latency, cost).
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass

from app import config

DEFAULT_MODELS = {
    "anthropic": "claude-opus-5-5",
    "openai": "gpt-compatible-model",  # set LLM_MODEL to your provider's model name
    "ollama": "llama3.1",
}
# USD per 1M tokens (input, output). Unknown models are logged with cost 0.
PRICES = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-haiku-5-5": (0.10, 0.50),
}


class LLMError(RuntimeError):
    pass


@dataclass
class LLMSettings:
    provider: str
    model: str
    effort: str
    cache: bool


def settings() -> LLMSettings:
    provider = os.environ.get("LLM_PROVIDER", "").strip().lower()
    if not provider:
        # Default to Anthropic when a key is set, else run offline.
        provider = "anthropic" if os.environ.get("ANTHROPIC_API_KEY") else "offline"
    model = os.environ.get("LLM_MODEL") or DEFAULT_MODELS.get(provider, "")
    return LLMSettings(
        provider=provider,
        model=model,
        effort=os.environ.get("LLM_EFFORT", "low"),
        cache=os.environ.get("LLM_CACHE", "1") != "0",
    )


def available() -> bool:
    return settings().provider != "offline"


def describe() -> str:
    s = settings()
    return (
        "offline (no LLM: rules and templates)"
        if s.provider == "offline"
        else f"{s.provider} · {s.model}"
    )


# --------------------------------------------------------------------------- cache and log
def _cache_path(key: str):
    d = config.cache_dir() / "llm"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{key}.json"


def _log(entry: dict) -> None:
    with (config.cache_dir() / "llm_calls.jsonl").open("a") as f:
        f.write(json.dumps(entry) + "\n")


def _cost(model: str, tin: int, tout: int) -> float:
    pin, pout = PRICES.get(model, (0.0, 0.0))
    return (tin * pin + tout * pout) / 1e6


# --------------------------------------------------------------------------- providers
def _anthropic(s: LLMSettings, prompt: str, system: str, schema: dict | None, max_tokens: int):
    import anthropic

    client = anthropic.Anthropic()
    output_config: dict = {"effort": s.effort}
    if schema is not None:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    kwargs = dict(
        model=s.model,
        max_tokens=max_tokens,
        system=system or anthropic.NOT_GIVEN,
        messages=[{"role": "user", "content": prompt}],
        output_config=output_config,
    )
    try:
        # Server-side fallback: if a safety classifier declines, the API retries on a
        # fallback model inside the same call.
        resp = client.beta.messages.create(
            betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kwargs
        )
    except anthropic.BadRequestError:
        resp = client.messages.create(**kwargs)
    if resp.stop_reason == "refusal":
        raise LLMError("The model declined this request.")
    text = "".join(b.text for b in resp.content if b.type == "text")
    return text, resp.usage.input_tokens, resp.usage.output_tokens


def _openai(s: LLMSettings, prompt: str, system: str, schema: dict | None, max_tokens: int):
    from openai import OpenAI

    client = OpenAI(base_url=os.environ.get("OPENAI_BASE_URL"))
    sys_msg = system or ""
    if schema is not None:
        sys_msg += "\n\nReply with one JSON object that matches this JSON schema:\n" + json.dumps(
            schema
        )
    resp = client.chat.completions.create(
        model=s.model,
        max_tokens=max_tokens,
        messages=[{"role": "system", "content": sys_msg}, {"role": "user", "content": prompt}],
        response_format={"type": "json_object"} if schema is not None else None,
    )
    u = resp.usage
    return (
        resp.choices[0].message.content or "",
        getattr(u, "prompt_tokens", 0),
        getattr(u, "completion_tokens", 0),
    )


def _ollama(s: LLMSettings, prompt: str, system: str, schema: dict | None, max_tokens: int):
    import requests

    host = os.environ.get("OLLAMA_HOST", "http://localhost:11434").rstrip("/")
    body = {
        "model": s.model,
        "stream": False,
        "messages": [
            {"role": "system", "content": system or ""},
            {"role": "user", "content": prompt},
        ],
        "options": {"num_predict": max_tokens, "temperature": 0},
    }
    if schema is not None:
        body["format"] = schema
    r = requests.post(f"{host}/api/chat", json=body, timeout=300)
    r.raise_for_status()
    data = r.json()
    return data["message"]["content"], data.get("prompt_eval_count", 0), data.get("eval_count", 0)


PROVIDERS = {"anthropic": _anthropic, "openai": _openai, "ollama": _ollama}


def _parse_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        text = text[text.find("{") :]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < 0:
        raise LLMError(f"Expected JSON, got: {text[:200]}")
    return json.loads(text[start : end + 1])


def complete(
    prompt: str,
    system: str = "",
    json_schema: dict | None = None,
    max_tokens: int = 4000,
    purpose: str = "",
) -> str | dict:
    """Return the model's text, or a dict when `json_schema` is given."""
    s = settings()
    if s.provider == "offline":
        raise LLMError("No LLM configured (LLM_PROVIDER=offline).")
    if s.provider not in PROVIDERS:
        raise LLMError(
            f"Unknown LLM_PROVIDER '{s.provider}'. Use anthropic, openai, ollama or offline."
        )
    key = hashlib.sha256(
        json.dumps(
            [s.provider, s.model, s.effort, system, prompt, json_schema], sort_keys=True
        ).encode()
    ).hexdigest()
    path = _cache_path(key)
    t0 = time.time()
    if s.cache and path.exists():
        text = json.loads(path.read_text())["text"]
        tin = tout = 0
        cached = True
    else:
        text, tin, tout = PROVIDERS[s.provider](s, prompt, system, json_schema, max_tokens)
        cached = False
        if s.cache:
            path.write_text(json.dumps({"text": text}))
    _log(
        {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "purpose": purpose,
            "provider": s.provider,
            "model": s.model,
            "prompt_chars": len(prompt) + len(system),
            "response_chars": len(text),
            "input_tokens": tin,
            "output_tokens": tout,
            "latency_s": round(time.time() - t0, 3),
            "cost_usd": round(_cost(s.model, tin, tout), 6),
            "cached": cached,
        }
    )
    return _parse_json(text) if json_schema is not None else text
