from fastapi.testclient import TestClient
from app.main import create_app
from app.ai.provider import Remote
from pydantic import SecretStr


def test_choose_then_extract_only_new_invoice(settings, monkeypatch):
    settings.llm_provider = "gemini"
    settings.gemini_api_key = SecretStr("fake")
    calls = []

    def generate(self, message, prompt, schema):
        calls.append(message.text)
        return dict(intent="CREATE_INVOICE", intents=["CREATE_INVOICE", "RECORD_PAYMENT"],
                    customer_name="Patel", items=[dict(product_name="Silk", quantity="6")])

    monkeypatch.setattr(Remote, "generate", generate)
    body = {"text": "Bill Patel for 6 silk and log a payment of 900"}
    url = "/api/v1/ai/extract"
    with TestClient(create_app(settings)) as client:
        choice = client.post(url, json=body).json()
        assert choice["status"] == "choose_action"
        assert "resolved_items" not in choice
        assert len(calls) == 1
        invoice = client.post(url + "?selected_intent=CREATE_INVOICE", json=body).json()
        assert len(calls) == 2
        assert invoice["extracted"]["items"][0]["unit_price"] is None
        assert invoice["defaults_used"] == ["items.0.unit", "items.0.unit_price"]
        assert client.post(url + "?selected_intent=RECORD_PAYMENT", json=body).status_code == 422


def test_non_invoice_never_resolves_invoice(catalogue):
    from app.ai.extraction import extract
    from app.ai.intent import Message

    class Payment:
        def generate(self, *args):
            return dict(intent="RECORD_PAYMENT", intents=["RECORD_PAYMENT"],
                        items=[dict(product_name="Silk", quantity=10)])

    result = extract(Message(text="Payment received"), Payment(), catalogue)
    assert "resolved_items" not in result
    assert result["executed"] is False


def test_duplicate_product_alias_prevents_default(catalogue):
    from app.ai.extraction import resolve
    from app.schemas.models import ExtractionResult, ExtractedItem, Intent

    catalogue._catalogue.products[0].aliases.append("Cotton")
    response = resolve(ExtractionResult(intent=Intent.CREATE_INVOICE, customer_name="Patel",
                                       items=[ExtractedItem(product_name="Cotton", quantity="3")]), catalogue)
    line = response["resolved_items"][0]
    assert len(line["candidates"]) == 2
    assert line["unit_price"] is None and line["product_id"] is None
    assert not response["defaults_used"]

