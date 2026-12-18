from app.ai.llm.base import LLMError, LLMProvider, LLMRequest, LLMResponse

__all__ = ["LLMError", "LLMProvider", "LLMRequest", "LLMResponse", "get_provider"]


def get_provider(settings=None) -> LLMProvider:
    from app.config import get_settings

    s = settings or get_settings()
    if s.llm_provider == "mock":
        from app.ai.llm.mock import MockProvider
        return MockProvider(s.llm_model if s.llm_model.startswith("mock") else "mock-template-v1")
    if s.llm_provider == "anthropic":
        from app.ai.llm.anthropic_provider import AnthropicProvider
        model = s.llm_model if s.llm_model and not s.llm_model.startswith("mock") else "claude-opus-5-5"
        return AnthropicProvider(model=model, api_key=s.llm_api_key, base_url=s.llm_base_url,
                                 timeout_s=s.llm_timeout_s, effort=s.llm_effort, refusal_fallback=s.llm_refusal_fallback)
    if s.llm_provider == "openai_compat":
        from app.ai.llm.openai_compat import OpenAICompatProvider
        if not s.llm_model or s.llm_model.startswith("mock"):
            raise LLMError("config", "Set LLM_MODEL for the OpenAI-compatible provider.")
        return OpenAICompatProvider(model=s.llm_model, api_key=s.llm_api_key, base_url=s.llm_base_url,
                                    timeout_s=s.llm_timeout_s, temperature=s.llm_temperature, json_mode=s.llm_json_mode)
    raise LLMError("config", f"Unknown LLM_PROVIDER '{s.llm_provider}'.")
