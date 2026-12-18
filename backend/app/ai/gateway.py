"""Single entry point for LLM calls: timing, JSON parsing, one retry on bad JSON, and logging.

Every call writes an llm_calls row (provider, model, prompt version, tokens, latency, status).
Prompt and response text are not stored here; API keys never are.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.ai.llm import LLMError, LLMProvider, LLMRequest, get_provider
from app.db.models import LLMCall

_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.S)


@dataclass
class GatewayResult:
    ok: bool
    data: dict[str, Any] | None
    text: str
    provider: str
    model: str
    served_by: str | None
    latency_ms: float
    attempts: int
    llm_call_id: int | None
    error_kind: str | None = None
    error: str | None = None
    is_mock: bool = False


def parse_json_object(text: str) -> dict[str, Any]:
    """Accept bare JSON or JSON wrapped in a ``` fence; raise ValueError otherwise."""
    cleaned = _FENCE.sub("", text.strip())
    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("No JSON object found in model output.") from None
        obj = json.loads(cleaned[start:end + 1])
    if not isinstance(obj, dict):
        raise ValueError("Model output is JSON but not an object.")
    return obj


def _missing_required(data: dict[str, Any], schema: dict[str, Any] | None) -> list[str]:
    if not schema:
        return []
    return [k for k in schema.get("required", []) if k not in data]


def request_hash(req: LLMRequest, model: str) -> str:
    h = hashlib.sha256()
    for part in (model, req.prompt_name, req.prompt_version, req.system, req.user, json.dumps(req.schema, sort_keys=True)):
        h.update(part.encode())
    return h.hexdigest()


def generate(db: Session | None, req: LLMRequest, provider: LLMProvider | None = None, max_attempts: int = 2) -> GatewayResult:
    try:
        provider = provider or get_provider()
    except LLMError as e:
        return GatewayResult(False, None, "", "unknown", "unknown", None, 0.0, 0, None, e.kind, str(e))

    t0 = time.perf_counter()
    attempts, last_text, data = 0, "", None
    err_kind: str | None = None
    err_msg: str | None = None
    resp = None
    current = req
    while attempts < max_attempts:
        attempts += 1
        try:
            resp = provider.complete(current)
        except LLMError as e:
            err_kind, err_msg = e.kind, str(e)
            break  # SDKs already retried transient errors; don't multiply cost
        last_text = resp.text
        try:
            data = parse_json_object(resp.text) if req.schema is not None else {"text": resp.text}
            missing = _missing_required(data, req.schema)
            if missing:
                raise ValueError(f"Missing required fields: {', '.join(missing)}")
            err_kind = err_msg = None
            break
        except ValueError as e:
            data, err_kind, err_msg = None, "bad_output", str(e)
            current = LLMRequest(**{**req.__dict__, "user": req.user + f"\n\nYour previous reply was invalid ({e}). Reply with a single valid JSON object only."})
    latency = (time.perf_counter() - t0) * 1000

    call_id = None
    if db is not None:
        row = LLMCall(
            provider=provider.name, model=provider.model, prompt_name=req.prompt_name, prompt_version=req.prompt_version,
            input_tokens=resp.input_tokens if resp else None, output_tokens=resp.output_tokens if resp else None,
            latency_ms=round(latency, 1), status="ok" if err_kind is None else ("validation_failed" if err_kind == "bad_output" else "error"),
            error=(f"{err_kind}: {err_msg}"[:500] if err_kind else None), request_hash=request_hash(req, provider.model),
        )
        db.add(row)
        db.commit()
        call_id = row.id
    return GatewayResult(
        ok=err_kind is None, data=data, text=last_text, provider=provider.name, model=provider.model,
        served_by=resp.served_by if resp else None, latency_ms=round(latency, 1), attempts=attempts,
        llm_call_id=call_id, error_kind=err_kind, error=err_msg, is_mock=provider.name == "mock",
    )
