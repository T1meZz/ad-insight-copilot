"""Anthropic Messages API provider (official `anthropic` SDK)."""
from __future__ import annotations

import anthropic

from app.ai.llm.base import LLMError, LLMRequest, LLMResponse

# Models that accept the server-side refusal fallback (`fallbacks: "default"`).
_FALLBACK_MODELS = ("claude-opus-5-5", "claude-sonnet-5-5", "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5")
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, model: str = "claude-opus-5-5", api_key: str | None = None, base_url: str | None = None,
                 timeout_s: float = 60.0, effort: str = "medium", refusal_fallback: bool = True,
                 client: anthropic.Anthropic | None = None):
        self.model = model
        self.effort = effort
        self.refusal_fallback = refusal_fallback and model in _FALLBACK_MODELS
        # With no api_key the SDK resolves credentials itself (env var or `ant auth login` profile).
        self.client = client or anthropic.Anthropic(api_key=api_key, base_url=base_url, timeout=timeout_s)

    def _params(self, req: LLMRequest) -> dict:
        params: dict = {
            "model": self.model,
            "max_tokens": req.max_tokens,
            "system": req.system,
            "messages": [{"role": "user", "content": req.user}],
            "output_config": {"effort": self.effort},
        }
        if req.schema:
            params["output_config"]["format"] = {"type": "json_schema", "schema": req.schema}
        return params

    def complete(self, req: LLMRequest) -> LLMResponse:
        params = self._params(req)
        try:
            if self.refusal_fallback:
                msg = self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **params)
            else:
                msg = self.client.messages.create(**params)
        except anthropic.AuthenticationError as e:
            raise LLMError("auth", f"Anthropic authentication failed: {e.message}") from e
        except anthropic.PermissionDeniedError as e:
            raise LLMError("auth", f"Anthropic permission denied: {e.message}") from e
        except anthropic.RateLimitError as e:
            raise LLMError("rate_limit", "Anthropic rate limit reached after retries.") from e
        except anthropic.BadRequestError as e:
            raise LLMError("api", f"Anthropic rejected the request: {e.message}") from e
        except anthropic.APITimeoutError as e:
            raise LLMError("timeout", "Anthropic request timed out.") from e
        except anthropic.APIStatusError as e:
            raise LLMError("api", f"Anthropic API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise LLMError("connection", "Could not connect to the Anthropic API.") from e

        if msg.stop_reason == "refusal":
            cat = getattr(getattr(msg, "stop_details", None), "category", None)
            raise LLMError("refusal", f"The model declined the request (category: {cat}).")
        if msg.stop_reason == "max_tokens":
            raise LLMError("bad_output", "Output was cut off at max_tokens.")
        text = next((b.text for b in msg.content if getattr(b, "type", None) == "text"), "")
        usage = getattr(msg, "usage", None)
        return LLMResponse(
            text=text, provider=self.name, model=self.model,
            input_tokens=getattr(usage, "input_tokens", None), output_tokens=getattr(usage, "output_tokens", None),
            stop_reason=msg.stop_reason, served_by=getattr(msg, "model", self.model),
        )
