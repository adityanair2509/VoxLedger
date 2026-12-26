def test_mixed_purchase(settings):
    from fastapi.testclient import TestClient
    from app.main import create_app
    with TestClient(create_app(settings)) as api:
        api.post("/api/v1/customers", json={"customer_id":"buyer", "name":"Athrav"})
        names = ["pringles", "dairy milk", "books", "pen"]
        for name in names:
            api.post("/api/v1/products", json=dict(product_id=name, name=name, unit="piece",
                                                  default_price="10", gst_rate="0")).raise_for_status()
        message = "Make a bill for customer name Athrav issne 2x pringles 4x dairy milk 2x books 10x pen lia hai"
        data = api.post("/api/v1/ai/extract", json={"text": message}).json()
        assert data["source"] == "local" and data["customer_id"] == "buyer"
        assert not data["clarification_questions"]
        assert [(item["product_name"], item["quantity"]) for item in data["resolved_items"]] == list(
            zip(names, ["2", "4", "2", "10"]))
        assert [check["status"] for check in data["number_checks"]] == ["verified"] * 4
