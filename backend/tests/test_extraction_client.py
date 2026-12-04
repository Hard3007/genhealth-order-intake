"""AnthropicExtractionClient with the SDK call stubbed: request shape and error mapping."""

from __future__ import annotations

import base64
from types import SimpleNamespace

import pytest

from app.extraction.client import AnthropicExtractionClient, ExtractionError
from app.extraction.prompt import SYSTEM_PROMPT
from app.extraction.schema import RawExtraction
from tests.test_upload import raw_output


def make_client(model="claude-sonnet-5-5", stop_reason="end_turn", parsed=None):
    client = AnthropicExtractionClient(api_key="test-key", model=model, timeout_seconds=120)
    captured: dict = {}

    def fake_parse(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            stop_reason=stop_reason,
            usage=SimpleNamespace(input_tokens=10, output_tokens=5),
            parsed_output=parsed if parsed is not None else RawExtraction.model_validate(raw_output()),
        )

    client._client = SimpleNamespace(messages=SimpleNamespace(parse=fake_parse))
    return client, captured


def test_request_shape():
    client, captured = make_client()
    result = client.extract(b"%PDF-1.7 fake")
    assert result == raw_output()
    assert captured["model"] == "claude-sonnet-5-5"
    assert captured["system"] == SYSTEM_PROMPT
    assert captured["output_format"] is RawExtraction
    assert captured["thinking"] == {"type": "between_tools"}
    assert "tool_choice" not in captured and "tools" not in captured
    document, instruction = captured["messages"][0]["content"]
    assert document["type"] == "document"
    assert document["source"]["media_type"] == "application/pdf"
    assert base64.standard_b64decode(document["source"]["data"]) == b"%PDF-1.7 fake"
    assert instruction["type"] == "text"


def test_other_models_omit_thinking_param():
    client, captured = make_client(model="claude-opus-5-5")
    client.extract(b"%PDF-")
    assert "thinking" not in captured


def test_timeout_configured():
    client = AnthropicExtractionClient(api_key="k", model="claude-sonnet-5-5", timeout_seconds=120)
    assert client._client.timeout == 120
    assert client._client.max_retries == 1


@pytest.mark.parametrize(("stop_reason", "reason"), [("refusal", "declined"), ("max_tokens", "truncated")])
def test_bad_stop_reasons(stop_reason, reason):
    client, _ = make_client(stop_reason=stop_reason)
    with pytest.raises(ExtractionError, match=reason):
        client.extract(b"%PDF-")


def test_settings_repr_hides_secrets():
    from app.config import Settings

    text = repr(Settings(anthropic_api_key="sk-ant-should-not-appear", jwt_secret="jwt-should-not-appear"))
    assert "should-not-appear" not in text
