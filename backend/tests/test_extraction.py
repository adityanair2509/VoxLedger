from app.ai.extraction import resolve, extract
from app.ai.intent import Message
from app.schemas.models import ExtractionResult, ExtractedItem, Intent
import pytest


def test_defaults_preserve_original(catalogue):
    data = ExtractionResult(intent=Intent.CREATE_INVOICE, customer_name="Sharma",
                            items=[ExtractedItem(product_name="Cotton", quantity="50")])
    result = resolve(data, catalogue)
    assert result["resolved_items"][0]["unit_price"] == "150.00"
    assert result["extracted"]["items"][0]["unit_price"] is None
    assert len(result["defaults_used"]) == 2


def test_unknown_and_conflicting_units(catalogue):
    data = ExtractionResult(intent=Intent.CREATE_INVOICE, customer_name="Unknown",
                            items=[ExtractedItem(product_name="Cotton", quantity="2", unit="boxes")])
    result = resolve(data, catalogue)
    assert result["resolved_items"][0]["unit_price"] is None
    assert result["customer_id"] is None
    assert result["clarification_questions"]


def test_ambiguous_alias(catalogue):
    catalogue._catalogue.customers[1].aliases.append("Sharma")
    result = resolve(ExtractionResult(intent=Intent.CREATE_INVOICE, customer_name="Sharma"), catalogue)
    assert result["customer_id"] is None
    assert len(result["customer_candidates"]) == 2


def test_invalid_provider_numbers(catalogue):
    class Provider:
        def generate(self, *args):
            return {"intent":"CREATE_INVOICE","items":[{"quantity":"-2"}]}
    with pytest.raises(RuntimeError):
        extract(Message(text="make bill"),Provider(),catalogue)

