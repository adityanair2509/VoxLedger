from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import PROJECT_ROOT, Settings
from app.main import create_app
from app.repositories.interfaces import DraftConflictError, DraftNotFoundError
from app.repositories.mock import InMemoryDraftRepository, JsonCatalogueRepository
from app.schemas.models import Catalogue, ExtractedItem, ExtractionResult, Intent, InvoiceDraft


def test_health_and_openapi(settings):
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "VoxLedger"}
        assert client.get("/health").status_code == 200
        assert "/health" in client.get("/openapi.json").json()["paths"]
        assert client.get("/docs").status_code == 200
        assert client.app.state.catalogue.get_business().business_id == "demo-business"


def test_bad_catalogue_fails_startup(settings, tmp_path):
    settings.catalogue_path = tmp_path / "missing.json"
    with pytest.raises(FileNotFoundError):
        with TestClient(create_app(settings)):
            pass


def test_settings_env_overrides_dotenv(monkeypatch, tmp_path):
    dotenv = tmp_path / ".env"
    dotenv.write_text("VOXLEDGER_APP_NAME=From file\n", encoding="utf-8")
    monkeypatch.setenv("VOXLEDGER_APP_NAME", "From environment")
    monkeypatch.setenv("VOXLEDGER_LLM_API_KEY", "synthetic-test-secret")
    config = Settings(_env_file=dotenv)
    assert config.app_name == "From environment"
    assert config.llm_api_key.get_secret_value() == "synthetic-test-secret"
    assert "synthetic-test-secret" not in repr(config)


def test_defaults_work_without_credentials_or_project_cwd(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    config = Settings(_env_file=None, catalogue_path="backend/app/data/mock_catalogue.json")
    assert config.llm_api_key is None
    assert config.catalogue_path == PROJECT_ROOT / "backend/app/data/mock_catalogue.json"
    assert JsonCatalogueRepository(config.catalogue_path).list_products()


def test_catalogue_data_and_detached_copies(catalogue):
    assert len(catalogue.list_customers()) == 3
    assert len(catalogue.list_products()) == 4
    product = catalogue.get_product("product-georgette")
    assert product.default_price == Decimal("180.00")
    assert product.gst_rate == Decimal("5")
    product.aliases.append("changed")
    assert "changed" not in catalogue.get_product(product.product_id).aliases
    assert catalogue.get_customer("customer-sharma").aliases
    assert catalogue.get_customer("unknown") is None
    assert catalogue.get_product("unknown") is None
    business = catalogue.get_business()
    business.name = "changed"
    assert catalogue.get_business().name != "changed"


def test_duplicate_catalogue_ids_rejected(settings):
    data = Catalogue.model_validate_json(settings.catalogue_path.read_text(encoding="utf-8")).model_dump()
    data["products"].append(data["products"][0])
    with pytest.raises(ValidationError, match="Duplicate product_id"):
        Catalogue.model_validate(data)


@pytest.mark.parametrize("field,value", [
    ("quantity", "0"), ("quantity", "-1"), ("quantity", "NaN"),
    ("quantity", "Infinity"), ("unit_price", "-0.01"),
    ("unit_price", "NaN"), ("unit_price", "-Infinity"),
])
def test_invalid_financial_values_rejected(field, value):
    with pytest.raises(ValidationError):
        ExtractedItem(**{field: value})


def test_partial_extraction_preserves_missing_values_and_decimal_precision():
    result = ExtractionResult(
        intent=Intent.CREATE_INVOICE,
        items=[ExtractedItem(quantity="1.25", unit_price="123456789.123456789")],
        missing_fields=["customer_name", "items.0.product_name"],
    )
    assert result.customer_name is None
    assert result.items[0].product_name is None
    assert result.items[0].unit_price == Decimal("123456789.123456789")
    assert ExtractionResult.model_validate_json(result.model_dump_json()) == result
    assert ExtractedItem(unit_price="0").unit_price == Decimal("0")


def test_unknown_fields_and_blank_names_rejected():
    with pytest.raises(ValidationError):
        ExtractedItem(product_name="   ")
    with pytest.raises(ValidationError):
        ExtractedItem(gst_rate="5")
    with pytest.raises(ValidationError):
        InvoiceDraft(revision=True)


def test_draft_storage_isolation_duplicates_and_missing():
    repo = InMemoryDraftRepository()
    draft = InvoiceDraft(items=[ExtractedItem(quantity="2")])
    created = repo.create(draft)
    draft.items[0].quantity = Decimal("3")
    created.items.clear()
    assert repo.get(draft.draft_id).items[0].quantity == Decimal("2")
    read = repo.get(draft.draft_id)
    read.items.clear()
    assert len(repo.get(draft.draft_id).items) == 1
    with pytest.raises(DraftConflictError):
        repo.create(draft)
    assert repo.get(uuid4()) is None
    with pytest.raises(DraftNotFoundError):
        repo.replace(InvoiceDraft(revision=2), expected_revision=1)


def test_draft_revision_contract():
    repo = InMemoryDraftRepository()
    with pytest.raises(DraftConflictError):
        repo.create(InvoiceDraft(revision=2))
    draft = repo.create(InvoiceDraft())
    with pytest.raises(DraftConflictError):
        repo.replace(draft, expected_revision=1)
    draft.revision = 2
    assert repo.replace(draft, expected_revision=1).revision == 2
    with pytest.raises(DraftConflictError):
        repo.replace(draft, expected_revision=1)


def test_concurrent_updates_only_one_succeeds():
    repo = InMemoryDraftRepository()
    draft = repo.create(InvoiceDraft())
    draft.revision = 2

    def update():
        try:
            repo.replace(draft, expected_revision=1)
            return "saved"
        except DraftConflictError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: update(), range(2)))
    assert sorted(results) == ["conflict", "saved"]
    assert repo.get(draft.draft_id).revision == 2
