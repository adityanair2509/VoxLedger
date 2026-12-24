from pydantic import SecretStr

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai.intent import Message, classify, route
from app.ai.provider import provider_for
from app.main import create_app
from app.schemas.models import Intent


@pytest.mark.parametrize("text,active,expected", [
    ("  HELLO! ", False, Intent.GREETING),
    ("confirm karo", True, Intent.CONFIRM_DRAFT),
    ("confirm karo", False, Intent.UNKNOWN),
    ("confirm mat karo", True, Intent.UNKNOWN),
    ("રદ કરો", True, Intent.CANCEL_DRAFT),
    ("rate 180 nahi 160 che", True, Intent.EDIT_DRAFT),
    ("Sharma 5000", False, Intent.UNKNOWN),
])
def test_local(monkeypatch, settings, text, active, expected):
    settings.groq_api_key = SecretStr("fake")
    monkeypatch.setattr(httpx, "post", lambda *a, **kw: pytest.fail("unexpected call"))
    result = classify(Message(text=text, active_draft=active), provider_for(settings, "groq"))
    assert result.source == "local" and result.intent == expected


@pytest.mark.parametrize("name", ["gemini", "groq"])
@pytest.mark.parametrize("intent", list(Intent))
def test_structured_response(monkeypatch, settings, name, intent):
    setattr(settings, name + "_api_key", SecretStr("fake"))
    provider = provider_for(settings, name)

    def post(url, headers, json, timeout):
        output = '{"intent":"' + intent + '"}'
        payload = ({"candidates": [{"content": {"parts": [{"text": output}]}}]}
                   if name == "gemini" else {"choices": [{"message": {"content": output}}]})
        return httpx.Response(200, json=payload, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    result = classify(Message(text="mixed input", active_draft=True), provider)
    assert result.intent == intent
    assert route(result)["executed"] is False
    assert provider.last["success"] and provider.last["total_tokens"] is None


def test_failure_and_context_guard(monkeypatch, settings):
    settings.groq_api_key = SecretStr("fake")
    provider = provider_for(settings, "groq")
    message = Message(text="approve this")
    for raw, source in [('{"intent":"CONFIRM_DRAFT"}', "groq"), ("malformed", "provider_error")]:
        def post(url, **kwargs):
            return httpx.Response(200, json={"choices": [{"message": {"content": raw}}]},
                                  request=httpx.Request("POST", url))
        monkeypatch.setattr(httpx, "post", post)
        result = classify(message, provider)
        assert result.intent == Intent.UNKNOWN and result.source == source


def test_swagger_endpoint(settings):
    with TestClient(create_app(settings)) as client:
        url = "/api/v1/ai/classify"
        assert client.post(url, json={"text": " "}).status_code == 422
        assert client.post(url, json={"text": "hello"}).json()["intent"] == "GREETING"
        assert client.post(url, json={"text": "some other message"}).json()["source"] == "offline"

