"""LLM gateway and providers. No network: SDK clients are replaced by fakes that record calls."""
from types import SimpleNamespace

import anthropic
import pytest

from app.ai import gateway
from app.ai.llm import LLMError, LLMRequest, LLMResponse, get_provider
from app.ai.llm.anthropic_provider import FALLBACK_BETA, AnthropicProvider
from app.ai.llm.mock import MockProvider, register_mock
from app.ai.llm.openai_compat import OpenAICompatProvider
from app.config import Settings
from app.db.models import LLMCall
from app.db.session import SessionLocal

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"], "additionalProperties": False}


def req(**kw):
    base = dict(prompt_name="unit_test", prompt_version="v1", system="sys", user="hello", schema=SCHEMA, max_tokens=300)
    return LLMRequest(**{**base, **kw})


class ScriptedProvider:
    """Returns queued texts (or raises queued errors) in order."""
    name, model = "scripted", "scripted-1"

    def __init__(self, *outputs):
        self.outputs, self.calls = list(outputs), []

    def complete(self, r):
        self.calls.append(r)
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return LLMResponse(text=out, provider=self.name, model=self.model, input_tokens=10, output_tokens=5, served_by=self.model)


# ---------------------------------------------------------------- gateway
def test_parse_json_variants():
    assert gateway.parse_json_object('{"a": 1}') == {"a": 1}
    assert gateway.parse_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert gateway.parse_json_object('Sure! {"a": 1} done') == {"a": 1}
    with pytest.raises(ValueError):
        gateway.parse_json_object("no json here")
    with pytest.raises(ValueError):
        gateway.parse_json_object("[1, 2]")


def test_gateway_ok_and_logged(client):
    with SessionLocal() as db:
        r = gateway.generate(db, req(), provider=ScriptedProvider('{"ok": true}'))
        assert r.ok and r.data == {"ok": True} and r.attempts == 1
        row = db.get(LLMCall, r.llm_call_id)
        assert row.status == "ok" and row.prompt_name == "unit_test" and row.input_tokens == 10
        assert row.request_hash and len(row.request_hash) == 64


def test_gateway_retries_once_on_bad_json_then_succeeds(client):
    p = ScriptedProvider("not json", '{"ok": false}')
    with SessionLocal() as db:
        r = gateway.generate(db, req(), provider=p)
    assert r.ok and r.attempts == 2 and r.data == {"ok": False}
    assert "previous reply was invalid" in p.calls[1].user


def test_gateway_validation_failed_after_retries(client):
    with SessionLocal() as db:
        r = gateway.generate(db, req(), provider=ScriptedProvider('{"other": 1}', '{"other": 2}'))
        assert not r.ok and r.error_kind == "bad_output" and "Missing required fields: ok" in r.error
        assert db.get(LLMCall, r.llm_call_id).status == "validation_failed"


def test_gateway_provider_error_not_retried(client):
    p = ScriptedProvider(LLMError("rate_limit", "slow down"), '{"ok": true}')
    with SessionLocal() as db:
        r = gateway.generate(db, req(), provider=p)
        assert not r.ok and r.error_kind == "rate_limit" and r.attempts == 1 and len(p.calls) == 1
        assert db.get(LLMCall, r.llm_call_id).status == "error"


def test_gateway_without_schema_returns_text():
    r = gateway.generate(None, req(schema=None), provider=ScriptedProvider("plain words"))
    assert r.ok and r.data == {"text": "plain words"} and r.llm_call_id is None


def test_mock_provider_uses_registered_handler():
    @register_mock("unit_mock")
    def _h(r):
        return {"ok": True, "echo": r.context["x"]}

    r = gateway.generate(None, req(prompt_name="unit_mock", context={"x": 42}), provider=MockProvider())
    assert r.ok and r.is_mock and r.data == {"ok": True, "echo": 42}


def test_mock_unregistered_prompt_fails_validation():
    r = gateway.generate(None, req(prompt_name="nobody_registered_this"), provider=MockProvider())
    assert not r.ok and r.error_kind == "bad_output"


# ---------------------------------------------------------------- Anthropic provider
class FakeMessages:
    def __init__(self, msg):
        self.msg, self.kwargs = msg, None

    def create(self, **kw):
        self.kwargs = kw
        if isinstance(self.msg, Exception):
            raise self.msg
        return self.msg


def fake_anthropic(msg):
    m = FakeMessages(msg)
    return SimpleNamespace(messages=m, beta=SimpleNamespace(messages=m)), m


def amsg(text='{"ok": true}', stop="end_turn", model="claude-opus-5-5"):
    return SimpleNamespace(content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
                           stop_reason=stop, stop_details=None, model=model,
                           usage=SimpleNamespace(input_tokens=120, output_tokens=30))


def test_anthropic_request_shape_with_refusal_fallback():
    fake, m = fake_anthropic(amsg())
    p = AnthropicProvider(model="claude-opus-5-5", effort="medium", client=fake)
    out = p.complete(req())
    kw = m.kwargs
    assert kw["model"] == "claude-opus-5-5" and kw["betas"] == [FALLBACK_BETA] and kw["fallbacks"] == "default"
    assert kw["output_config"] == {"effort": "medium", "format": {"type": "json_schema", "schema": SCHEMA}}
    assert kw["system"] == "sys" and kw["messages"] == [{"role": "user", "content": "hello"}]
    assert "temperature" not in kw and "thinking" not in kw
    assert out.text == '{"ok": true}' and out.input_tokens == 120 and out.output_tokens == 30


def test_anthropic_without_fallback_uses_plain_endpoint():
    m = FakeMessages(amsg(model="claude-haiku-5-5"))
    beta = FakeMessages(amsg())
    fake = SimpleNamespace(messages=m, beta=SimpleNamespace(messages=beta))
    AnthropicProvider(model="claude-haiku-5-5", client=fake).complete(req())
    assert m.kwargs is not None and beta.kwargs is None and "fallbacks" not in m.kwargs


def test_anthropic_refusal_and_truncation():
    fake, _ = fake_anthropic(amsg(stop="refusal"))
    with pytest.raises(LLMError) as e:
        AnthropicProvider(client=fake).complete(req())
    assert e.value.kind == "refusal"
    fake, _ = fake_anthropic(amsg(stop="max_tokens"))
    with pytest.raises(LLMError) as e:
        AnthropicProvider(client=fake).complete(req())
    assert e.value.kind == "bad_output"


def test_anthropic_error_mapping():
    import httpx2

    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    for exc, kind in [
        (anthropic.RateLimitError("rl", response=httpx2.Response(429, request=request), body=None), "rate_limit"),
        (anthropic.AuthenticationError("auth", response=httpx2.Response(401, request=request), body=None), "auth"),
        (anthropic.APIConnectionError(request=request), "connection"),
    ]:
        fake, _ = fake_anthropic(exc)
        with pytest.raises(LLMError) as e:
            AnthropicProvider(client=fake).complete(req())
        assert e.value.kind == kind


# ---------------------------------------------------------------- OpenAI-compatible provider
def test_openai_compat_request_shape():
    captured = {}

    def create(**kw):
        captured.update(kw)
        return SimpleNamespace(model="some-model", usage=SimpleNamespace(prompt_tokens=50, completion_tokens=7),
                               choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content='{"ok": true}'))])

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    out = OpenAICompatProvider(model="some-model", temperature=0.1, client=fake).complete(req())
    assert captured["response_format"] == {"type": "json_object"} and captured["temperature"] == 0.1
    assert '"required": ["ok"]' in captured["messages"][0]["content"]
    assert out.input_tokens == 50 and out.text == '{"ok": true}'


def test_openai_compat_truncation():
    resp = SimpleNamespace(model="m", usage=None, choices=[SimpleNamespace(finish_reason="length", message=SimpleNamespace(content="{"))])
    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: resp)))
    with pytest.raises(LLMError) as e:
        OpenAICompatProvider(model="m", client=fake).complete(req())
    assert e.value.kind == "bad_output"


# ---------------------------------------------------------------- factory + API
def test_get_provider_factory():
    assert get_provider(Settings(llm_provider="mock")).name == "mock"
    a = get_provider(Settings(llm_provider="anthropic", llm_model="mock-template-v1", llm_api_key="sk-test"))
    assert a.name == "anthropic" and a.model == "claude-opus-5-5"
    with pytest.raises(LLMError) as e:
        get_provider(Settings(llm_provider="openai_compat", llm_model="mock-template-v1"))
    assert e.value.kind == "config"
    o = get_provider(Settings(llm_provider="openai_compat", llm_model="my-model", llm_api_key="k", llm_base_url="http://localhost:9/v1"))
    assert o.name == "openai_compat" and o.model == "my-model"


def test_llm_test_endpoint_and_call_log(client):
    r = client.post("/api/llm/test").json()
    assert r["ok"] is True and r["is_mock"] is True and "Mock LLM" in r["message"]
    calls = client.get("/api/llm/calls", params={"limit": 5}).json()
    assert calls[0]["prompt_name"] == "connection_test" and calls[0]["status"] == "ok"
    assert "api_key" not in str(calls).lower()
