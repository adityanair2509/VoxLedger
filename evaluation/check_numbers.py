"""Replay frozen synthetic provider predictions and compare both extraction routes."""
import csv
import json
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.ai.extraction import extract, resolve
from app.ai.intent import Message
from app.core.config import Settings
from app.repositories.mock import JsonCatalogueRepository
from app.schemas.models import ExtractionResult


class Replay:
    name = "gemini"

    def __init__(self, predictions):
        self.predictions = predictions

    def generate(self, message, prompt, schema):
        return self.predictions[message.text]


def measure(response, items, counts):
    actual = response.get("resolved_items", [])
    if len(actual) != len(items):
        counts["line_count_errors"] += 1
        return
    for index, (line, expected) in enumerate(zip(actual, items)):
        product, quantity, price = expected.split(":")
        if (line["product_name"] or "").casefold() != product.casefold():
            counts["name_variants"] += 1
        for field, target in (("quantity", quantity), ("unit_price", price)):
            counts["fields"] += 1
            value = line[field]
            if value is None:
                counts["withheld_" + field] += 1
                if not any(field in question for question in response["clarification_questions"]):
                    counts["silent_missing"] += 1
            elif Decimal(value) != Decimal(target):
                counts["wrong_" + field] += 1
                if not any(field in question for question in response["clarification_questions"]):
                    counts["silent_wrong_" + field] += 1
            else:
                counts["correct"] += 1


if __name__ == "__main__":
    catalogue = JsonCatalogueRepository(Settings().catalogue_path)
    path = Path("evaluation/results/number-check.json")
    provider = Replay(json.loads(path.read_text()))
    counts = defaultdict(Counter)
    with open("evaluation/datasets/number_check.csv", encoding="utf8") as dataset:
        for row in csv.DictReader(dataset):
            msg = Message(text=row["text"])
            raw = provider.predictions[msg.text]
            from pydantic import ValidationError
            try:
                previous = resolve(ExtractionResult.model_validate(
                    {k: v for k, v in raw.items() if k != "intents"}), catalogue)
            except ValidationError:
                counts["before"]["invalid"] += 1
                previous = {}
            for mode, response in [("before", previous), ("verified", extract(msg, provider, catalogue, rules=False)),
                                   ("hybrid", extract(msg, provider, catalogue))]:
                counts[mode]["messages"] += 1
                counts[mode]["local"] += response.get("source") == "local"
                measure(response, row["items"].split("|"), counts[mode])
    print(json.dumps(counts, indent=2))
    path.with_name("number-scores.json").write_text(json.dumps(counts, indent=2))

