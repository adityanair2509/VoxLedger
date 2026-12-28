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



@pytest.mark.parametrize("note, verified", [
    ("Patel invoice, 18 meters silk", True),
    ("Patel invoice, 19 meters silk", False),
    ("Patel invoice, 18 meters silk at 500", False),
    ("Patel invoice, 18 meters silk and 3 meters cotton", False),
])
def test_remote_quantity_requires_independent_evidence(catalogue, note, verified):
    class Provider:
        def generate(self, *args):
            return dict(intent="CREATE_INVOICE", intents=["CREATE_INVOICE"], customer_name="Patel",
                        items=[dict(product_name="silk", quantity="18", unit="meter", unit_price=None)],
                        missing_fields=[], ambiguities=[])

    result = extract(Message(text=note), Provider(), catalogue, rules=False)
    assert (result["resolved_items"][0]["quantity"] == "18") == verified


@pytest.mark.parametrize("note, verified", [
    ("Please bill Patel for 18 meters silk", True),
    ("Please bill Patel for 19 meters silk", False),
    ("Please bill Patel for 18 meters silk, paid 900", False),
    ("Please bill Patel for 18 meters silk at 400", False),
])
def test_product_span_evidence(catalogue, note, verified):
    class Provider:
        def generate(self, *args):
            return dict(intent="CREATE_INVOICE", intents=["CREATE_INVOICE"], customer_name="Patel",
                        items=[dict(product_name="silk", quantity="18", unit="meter", unit_price=None)],
                        missing_fields=[], ambiguities=[])
    result = extract(Message(text=note), Provider(), catalogue, rules=False)
    assert (not result["clarification_questions"]) == verified


@pytest.mark.parametrize("suffix", ["paid 500", "₹450 total", "minus 1 meter", "discount 20", "at 2OO", "दाम 700"])
def test_unresolved_financial_clause_cannot_trigger_catalogue_price(catalogue, suffix):
    from app.ai.local_extraction import local_extract
    note = Message(text=f"Invoice for Krishna, silk 14 m {suffix}")
    assert local_extract(note, catalogue) is None


def test_mixed_line_evidence_and_explicit_rates(catalogue):
    note = Message(text="Sharma માટે invoice cotton 8m @140 और 3 मीटर silk rate 335")
    result = extract(note, None, catalogue)
    assert not result["clarification_questions"]
    assert [(x["quantity"], x["unit_price"]) for x in result["resolved_items"]] == [
        ("8", "140"), ("3", "335")]
    assert len(result["number_checks"]) == 4
