"""OpenAI-compatible Chat Completions provider (`openai` SDK).

Works with any endpoint implementing the Chat Completions API (OpenAI, DeepSeek, Qwen,
local Ollama, ...). Set LLM_BASE_URL for non-OpenAI hosts.
"""
from __future__ import annotations

import json

import openai

from app.ai.llm.base import LLMError, LLMRequest, LLMResponse


class OpenAICompatProvider:
    name = "openai_compat"

    def __init__(self, model: str, api_key: str | None = None, base_url: str | None = None,
                 timeout_s: float = 60.0, temperature: float = 0.2, json_mode: bool = True,
                 client: openai.OpenAI | None = None):
        self.model = model
        self.temperature = temperature
        self.json_mode = json_mode
        self.client = client or openai.OpenAI(api_key=api_key or "not-set", base_url=base_url, timeout=timeout_s)

    def complete(self, req: LLMRequest) -> LLMResponse:
        system = req.system
        if req.schema:
            # Not every compatible server supports json_schema; ask for a JSON object and state the schema.
            system += "\n\nReturn ONLY a JSON object that conforms to this JSON Schema:\n" + json.dumps(req.schema)
        params: dict = {
            "model": self.model,
            "max_tokens": req.max_tokens,
            "temperature": self.temperature,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": req.user}],
        }
        if req.schema and self.json_mode:
            params["response_format"] = {"type": "json_object"}
        try:
            resp = self.client.chat.completions.create(**params)
        except openai.AuthenticationError as e:
            raise LLMError("auth", "Authentication failed for the configured OpenAI-compatible endpoint.") from e
        except openai.RateLimitError as e:
            raise LLMError("rate_limit", "Rate limit reached after retries.") from e
        except openai.APITimeoutError as e:
            raise LLMError("timeout", "Request timed out.") from e
        except openai.BadRequestError as e:
            raise LLMError("api", f"Endpoint rejected the request: {e.message}") from e
        except openai.APIStatusError as e:
            raise LLMError("api", f"API error {e.status_code}: {e.message}") from e
        except openai.APIConnectionError as e:
            raise LLMError("connection", "Could not connect to the configured endpoint.") from e

        choice = resp.choices[0]
        if choice.finish_reason == "length":
            raise LLMError("bad_output", "Output was cut off at max_tokens.")
        usage = resp.usage
        return LLMResponse(
            text=choice.message.content or "", provider=self.name, model=self.model,
            input_tokens=getattr(usage, "prompt_tokens", None), output_tokens=getattr(usage, "completion_tokens", None),
            stop_reason=choice.finish_reason, served_by=getattr(resp, "model", self.model),
        )
