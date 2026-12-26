"""Verify amounts against their own invoice line before applying defaults."""
import re

from app.ai.numbers import number
from app.ai.local_extraction import purchase_lines
from app.ai.corrections import reviewed
from decimal import Decimal


def source_lines(text, customer, products):
    if not customer or not products or any(not name for name in products):
        return []
    # Anchor the whole request. Unrecognized clauses cannot supply trusted values.
    purchase = purchase_lines(text)
    if purchase and purchase[0].casefold() == customer.casefold():
        lines = purchase[1]
        if [name.casefold() for _, name in lines] == [name.casefold() for name in products]:
            return [(qty, None, None) for qty, _ in lines]
        return []
    buyer = re.escape(customer)
    prefix = rf"(?:(?:make an invoice|invoice|bill|please bill) (?:for )?{buyer} (?:for )?|{buyer} (?:ne|ને|को|ko|માટે) )"
    match = re.fullmatch(prefix + r"(.+?)(?: bill banavo| bill banao| बिल बनाओ| બિલ બનાવો| aapo bill)?",
                         text, re.IGNORECASE)
    if not match:
        return []
    # Split only before a new quantity with a unit. Keep 'hundred and fifty' intact.
    unit = r"(?:meters?|metres?|m|મીટર|मीटर|kg|boxes|pieces)"
    parts = re.split(rf" (?:and|ane|અને|और) (?=[^ ]+(?: [^ ]+)? {unit} )", match[1], flags=re.I)
    if len(parts) != len(products):
        return []
    lines = []
    for part, product in zip(parts, products):
        pattern = (
            rf"(.{{1,60}}?) (?:({unit}) (?:of )?)?{re.escape(product)}"
            rf"(?: (?:at |rate |ભાવ |दर )?(.{{1,60}}?)(?: na rate| ના rate| rate से| na bhav ma| per meter)?)?"
        )
        line = re.fullmatch(pattern, part, re.I)
        if not line:
            return []
        lines.append(line.groups())
    return lines


def verify(message, result, catalogue, normalize, matches):
    text = " ".join(message.text.split()).rstrip(".!")
    text = re.split(r" and (?:log|record) (?:a )?payment of \d+(?:\.\d+)?$", text)[0]
    products = catalogue.list_products()
    folded = normalize(text)
    names = []
    for item in result.items:
        candidates = matches(item.product_name, products)
        names.append(item.product_name)
        if len(candidates) == 1:
            names[-1] = next((v for v in [candidates[0].name, *candidates[0].aliases]
                              if f" {normalize(v)} " in f" {folded} "), item.product_name)
    customer = result.customer_name
    candidates = matches(customer, catalogue.list_customers())
    if len(candidates) == 1:
        customer = next((v for v in sorted([candidates[0].name, *candidates[0].aliases], key=len, reverse=True)
                         if f" {normalize(v)} " in f" {folded} "), customer)
    lines = source_lines(text, customer, names)
    blocked = set()
    evidence = []
    suggestions = reviewed(catalogue.get_business().business_id)
    for index, item in enumerate(result.items):
        quantity, unit, price = lines[index] if lines else (None, None, None)
        for field, phrase in (("quantity", quantity), ("unit_price", price)):
            value = getattr(item, field)
            if lines and phrase is None and value is None:
                continue
            path = f"items.{index}.{field}"
            parsed = number(phrase) if phrase else None
            check = dict(field=path, original=phrase, interpreted=str(value) if value is not None else None,
                         parsed=str(parsed) if parsed is not None else None, status="verified")
            evidence.append(check)
            if parsed is not None and parsed == value:
                continue
            check["status"] = "needs_digits"
            if phrase and normalize(phrase) in suggestions:
                check["reviewed_suggestion"] = suggestions[normalize(phrase)]
            blocked.add(path)
            setattr(item, field, None)
            original = f" ({phrase})" if phrase else ""
            suggestion = check.get("reviewed_suggestion")
            hint = f" Previously reviewed reading: {suggestion}." if suggestion else ""
            result.ambiguities.append(
                f"Confirm {field} for item {index + 1}{original} in digits.{hint} "
                "For a correction, choose invoice_only or spelling."
            )
    return blocked, evidence

