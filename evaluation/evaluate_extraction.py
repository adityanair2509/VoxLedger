"""Run from project root. Only --live sends synthetic rows to Gemini."""
import argparse
import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.ai.intent import Message
from app.ai.extraction import extract
from app.ai.provider import provider_for
from app.core.config import Settings
from app.repositories.mock import JsonCatalogueRepository
from evaluation.extraction_metrics import score


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    catalogue = JsonCatalogueRepository(settings.catalogue_path)
    provider = provider_for(settings, "gemini") if args.live else None
    path = Path("evaluation/results/freeform.json")
    path.parent.mkdir(exist_ok=True)
    cache = json.loads(path.read_text()) if path.exists() else {}
    with open("evaluation/datasets/freeform.csv", encoding="utf8") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        text = row["text"]
        if text in cache or not provider:
            continue
        for delay in (5, 15, 30):
            try:
                response = extract(Message(text=text), provider, catalogue, rules=False)
            except RuntimeError:
                print(provider.last.get("status"), flush=True)
                if provider.last.get("status") not in (429, 503):
                    break
                time.sleep(delay)
                continue
            cache[text] = dict(response=response, usage=provider.last)
            path.write_text(json.dumps(cache, indent=2))
            print(len(cache), flush=True)
            time.sleep(5)
            break
    return rows, cache, catalogue


if __name__ == "__main__":
    rows, cache, catalogue = run()
    print("Completed", len(cache), "of", len(rows))
    if all(row["text"] in cache for row in rows):
        report = {mode: score(rows, cache, catalogue, mode == "hybrid") for mode in ("direct", "hybrid")}
        print(report)
        Path("evaluation/results/freeform-scores.json").write_text(json.dumps(report, indent=2))

