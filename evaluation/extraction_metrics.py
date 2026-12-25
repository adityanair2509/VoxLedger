from collections import Counter
from decimal import Decimal
from math import ceil
from statistics import mean

from app.ai.extraction import matches, normalize
from app.ai.intent import Message
from app.ai.local_extraction import local_extract

FIELDS = ("product_name", "quantity", "unit", "unit_price")


def canonical(value, field, catalogue):
    if value is None:
        return None
    if field in ("quantity", "unit_price"):
        return Decimal(value)
    if field == "customer_name":
        customers = matches(value, catalogue.list_customers())
        if len(customers) == 1:
            return customers[0].customer_id
    if field == "product_name":
        products = matches(value, catalogue.list_products())
        if len(products) == 1:
            return products[0].product_id
    return normalize(value)


def score(rows, cache, catalogue, hybrid):
    correct = Counter()
    totals = Counter()
    failures = []
    usage = []
    saved = 0
    for index, row in enumerate(rows, 2):
        local = local_extract(Message(text=row["text"]), catalogue) if hybrid else None
        if local:
            from app.ai.extraction import resolve
            data = resolve(local, catalogue)["extracted"]
            saved += 1
        else:
            entry = cache.get(row["text"], {})
            data = entry.get("response", {}).get("extracted", {})
            if entry:
                usage.append(entry["usage"])
        expected = [dict(zip(FIELDS, part.split(":"), strict=True)) for part in row["items"].split("|")]
        actual = data.get("items", [])
        missing = {"customer_name"} if not row["customer"] else set()
        customer_ok = canonical(data.get("customer_name"), "customer_name", catalogue) == canonical(
            row["customer"] or None, "customer_name", catalogue)
        matches_all = customer_ok and len(expected) == len(actual) and data.get("intent") == "CREATE_INVOICE"
        totals["customer"] += 1
        correct["customer"] += customer_ok
        for i in range(max(len(actual), len(expected))):
            for field in FIELDS:
                totals[field] += 1
                if i >= len(expected) or i >= len(actual):
                    continue
                value = expected[i][field] or None
                if value is None:
                    missing.add(f"items.{i}.{field}")
                ok = canonical(actual[i][field], field, catalogue) == canonical(value, field, catalogue)
                correct[field] += ok
                matches_all &= ok
        missing_ok = len(expected) == len(actual) and set(data.get("missing_fields", [])) == missing
        totals["missing_fields"] += 1
        correct["missing_fields"] += missing_ok
        totals["complete"] += 1
        correct["complete"] += matches_all and missing_ok
        if not (matches_all and missing_ok):
            failures.append(index)
    times = sorted(u["latency_ms"] for u in usage)
    return dict(scores={key: [correct[key], count] for key, count in totals.items()},
                saved=saved, calls=len(usage), failures=failures,
                mean_ms=round(mean(times), 2) if times else None,
                p95_ms=times[ceil(len(times)*0.95)-1] if times else None,
                tokens=sum(u["total_tokens"] for u in usage) if all(u["total_tokens"] is not None for u in usage) else None)

