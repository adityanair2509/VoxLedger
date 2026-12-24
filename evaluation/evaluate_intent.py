"""Run from the repository root with python -m evaluation.evaluate_intent."""
import argparse
import csv
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ai.intent import Message, classify
from app.ai.provider import MODELS, provider_for
from app.core.config import Settings
from app.schemas.models import Intent


def score(rows, provider, rules):
    counts = Counter()
    groups = Counter()
    correct = Counter()
    calls = []
    local = 0
    mistakes = []
    for row in rows:
        message = Message(text=row["text"], active_draft=row["active_draft"] == "1")
        result = classify(message, provider, rules=rules)
        local += result.source == "local"
        if provider and result.source != "local":
            calls.append(provider.last)
            if result.source == "provider_error":
                return {"incomplete": True, "attempts": calls}
            time.sleep(7)
        expected = row["intent"]
        counts[expected, result.intent] += 1
        groups[row["group"]] += 1
        if expected == result.intent:
            correct[row["group"]] += 1
        else:
            mistakes.append(row["id"])
    metrics = {}
    for label in Intent:
        hits = counts[label, label]
        predicted = sum(counts[other, label] for other in Intent)
        actual = sum(counts[label, other] for other in Intent)
        metrics[label] = dict(precision=hits / max(predicted, 1), recall=hits / max(actual, 1),
                              f1=2 * hits / max(actual + predicted, 1))
    mixed = [group for group in groups if group in {"ge", "he", "gh", "ghe"}]
    latencies = sorted(call["latency_ms"] for call in calls)
    return dict(local=local, fallback_needed=len(rows) - local,
                average_ms=sum(latencies) / len(calls) if calls else None,
                p95_ms=latencies[(95 * len(calls) - 1) // 100] if calls else None,
                accuracy=sum(correct.values()) / len(rows),
                mixed_accuracy=sum(correct[g] for g in mixed) / sum(groups[g] for g in mixed),
                by_group={g: correct[g] / groups[g] for g in groups},
                confusion={str(a): {b: counts[a, b] for b in Intent} for a in Intent},
                metrics=metrics, errors=mistakes, calls=len(calls), requests=calls)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "test"], default="test")
    parser.add_argument("--provider", choices=["local", *MODELS, "both"], default="local")
    parser.add_argument("--mode", choices=["hybrid", "direct"], default="hybrid")
    args = parser.parse_args()
    with (ROOT / "evaluation/datasets/intents.csv").open(encoding="utf-8") as dataset:
        rows = [dict(row, id=i) for i, row in enumerate(csv.DictReader(dataset), 2)
                if row["split"] == args.split]
    settings = Settings()
    for name in (list(MODELS) if args.provider == "both" else [args.provider]):
        provider = provider_for(settings, name)
        if name != "local" and not provider:
            print(name, "skipped, missing API key")
            continue
        report = score(rows, provider, args.mode == "hybrid")
        path = ROOT / "evaluation/results" / f"{args.split}-{name}-{args.mode}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(path.name, {key: value for key, value in report.items()
                          if key in ("accuracy", "mixed_accuracy", "calls", "incomplete")})

