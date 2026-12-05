"""One LLM entry point over free-tier OpenAI-compatible providers (DECISIONS D3).

Endpoints are tried in order: every Gemini model x every Gemini key, then Groq, then Ollama
(per LLM_FALLBACKS). A rate-limited endpoint cools down and the next one is used; a bad key or
model is skipped for the rest of the process. Keys are never logged (SECURITY.md §1).
"""
import json
import time
from dataclasses import dataclass
from typing import Any, Callable

import openai
from pydantic import BaseModel, ValidationError

from amber import config


class LLMError(RuntimeError):
    pass


@dataclass(frozen=True)
class Endpoint:
    provider: str
    model: str
    api_key: str
    key_index: int  # 1-based, safe to log instead of the key

    @property
    def id(self) -> str:
        return f"{self.provider}:{self.model}:key{self.key_index}"


def endpoints_from_config() -> list[Endpoint]:
    eps: list[Endpoint] = []
    for provider in config.LLM_FALLBACKS:
        if provider == "gemini":
            eps += [Endpoint("gemini", m, k, i + 1)
                    for m in config.GEMINI_MODELS for i, k in enumerate(config.GEMINI_API_KEYS)]
        elif provider == "groq" and config.GROQ_API_KEY:
            eps.append(Endpoint("groq", config.GROQ_MODEL, config.GROQ_API_KEY, 1))
        elif provider == "ollama":
            eps.append(Endpoint("ollama", config.OLLAMA_MODEL, "ollama", 1))
    return eps


def _openai_client(ep: Endpoint):
    return openai.OpenAI(base_url=config.BASE_URLS[ep.provider], api_key=ep.api_key,
                         timeout=config.LLM_TIMEOUT_S, max_retries=0)


_cooldown_until: dict[str, float] = {}
_dead: set[str] = set()


def reset_state() -> None:
    _cooldown_until.clear()
    _dead.clear()


def _call(messages, json_mode, endpoints, client_factory, sleep) -> tuple[str, dict]:
    """Return (text, meta) from the first endpoint that answers."""
    errors: list[str] = []
    for attempt in range(config.LLM_MAX_TRIES_PER_ENDPOINT):
        for ep in endpoints:
            if ep.id in _dead or _cooldown_until.get(ep.id, 0) > time.monotonic():
                continue
            kwargs: dict[str, Any] = {"model": ep.model, "messages": messages, "temperature": 0}
            if json_mode:
                kwargs["response_format"] = {"type": "json_object"}
            start = time.monotonic()
            try:
                resp = client_factory(ep).chat.completions.create(**kwargs)
            except openai.RateLimitError:
                _cooldown_until[ep.id] = time.monotonic() + config.RATE_LIMIT_COOLDOWN_S
                errors.append(f"{ep.id}: rate limited")
                continue
            except (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError) as e:
                _dead.add(ep.id)
                errors.append(f"{ep.id}: unusable ({type(e).__name__})")
                continue
            except (openai.APIConnectionError, openai.APITimeoutError, openai.InternalServerError) as e:
                errors.append(f"{ep.id}: {type(e).__name__}")
                continue
            usage = getattr(resp, "usage", None)
            meta = {
                "provider": ep.provider, "model": ep.model, "key_index": ep.key_index,
                "tokens_in": getattr(usage, "prompt_tokens", 0) or 0,
                "tokens_out": getattr(usage, "completion_tokens", 0) or 0,
                "cost_usd": 0.0,  # free tier
                "latency_ms": int((time.monotonic() - start) * 1000),
            }
            return resp.choices[0].message.content or "", meta
        sleep(2 ** attempt)
    raise LLMError("No LLM endpoint answered. " + "; ".join(errors[-6:]))


def complete(messages: list[dict], schema: type[BaseModel] | None = None, *,
             endpoints: list[Endpoint] | None = None,
             client_factory: Callable[[Endpoint], Any] = _openai_client,
             sleep: Callable[[float], None] = time.sleep) -> tuple[Any, dict]:
    """Chat completion. With `schema`, returns a validated model instance (one repair retry)."""
    endpoints = endpoints if endpoints is not None else endpoints_from_config()
    if not endpoints:
        raise LLMError("No LLM endpoints configured; set GEMINI_API_KEYS in .env")
    if schema is None:
        return _call(messages, False, endpoints, client_factory, sleep)

    msgs = [{"role": "system", "content": "Reply with only a JSON object matching this JSON Schema:\n"
             + json.dumps(schema.model_json_schema())}, *messages]
    text, meta = _call(msgs, True, endpoints, client_factory, sleep)
    try:
        return _parse(schema, text), meta
    except ValidationError as e:
        msgs += [{"role": "assistant", "content": text},
                 {"role": "user", "content": f"That JSON was invalid: {e.errors()[:5]}. Reply with corrected JSON only."}]
        text, meta = _call(msgs, True, endpoints, client_factory, sleep)
        try:
            return _parse(schema, text), meta
        except ValidationError as e2:
            raise LLMError(f"Model output failed schema {schema.__name__} twice: {e2.errors()[:3]}") from e2


def _parse(schema: type[BaseModel], text: str) -> BaseModel:
    """Validate model JSON. A single object wrapped in a list (some models do this) is unwrapped."""
    try:
        data = json.loads(_strip_fence(text))
    except json.JSONDecodeError:
        return schema.model_validate_json(_strip_fence(text))  # raises a ValidationError with details
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        data = data[0]
    return schema.model_validate(data)


def _strip_fence(text: str) -> str:
    t = text.strip()
    if t.startswith("```"):
        t = t.split("\n", 1)[1] if "\n" in t else ""
        t = t.rsplit("```", 1)[0]
    return t.strip()
