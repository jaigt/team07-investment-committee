"""The one OpenAI client every agent uses.

    from common import llm
    if llm.available():
        text = llm.complete("You are ...", "user message")
        data = llm.complete_json("Reply with JSON ...", "user message")

The key and model come from the environment only (OPENAI_API_KEY, OPENAI_MODEL):
`.env` locally, a secret store when deployed. Never pass a key in code.
The LLM plans and explains; it must not be the source of any number.
"""
from __future__ import annotations

import json
import os

from dotenv import load_dotenv

load_dotenv()
DEFAULT_MODEL = "gpt-5.4-mini"
_client = None


class LLMError(Exception):
    """The call failed or the reply was unusable. Callers fall back to their non-LLM path."""


def available() -> bool:
    key = os.getenv("OPENAI_API_KEY", "")
    return bool(key) and not key.startswith("your_") and os.getenv("LLM_DISABLED") != "1"


def model() -> str:
    return os.getenv("OPENAI_MODEL") or DEFAULT_MODEL


def _get_client():
    global _client
    if _client is None:
        from openai import OpenAI
        _client = OpenAI(timeout=60, max_retries=2)   # reads OPENAI_API_KEY itself
    return _client


def complete(system: str, user: str, *, json_mode: bool = False, max_tokens: int = 2000) -> str:
    if not available():
        raise LLMError("OPENAI_API_KEY is not set")
    kwargs = {"response_format": {"type": "json_object"}} if json_mode else {}
    try:
        resp = _get_client().chat.completions.create(
            model=model(), max_completion_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            **kwargs)
        text = resp.choices[0].message.content
    except Exception as e:   # the SDK's error text never contains the key
        raise LLMError(f"{type(e).__name__}: {e}") from e
    if not text or not text.strip():
        raise LLMError("empty reply")
    return text.strip()


def complete_json(system: str, user: str, *, max_tokens: int = 2000) -> dict:
    text = complete(system, user, json_mode=True, max_tokens=max_tokens)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise LLMError(f"reply was not JSON: {e}") from e
    if not isinstance(data, dict):
        raise LLMError("reply was not a JSON object")
    return data
