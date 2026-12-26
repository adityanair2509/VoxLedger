"""Conservative full-message invoice grammar. Unsupported wording falls back."""
import re
import unicodedata
from pydantic import ValidationError
from app.schemas.models import ExtractionResult, ExtractedItem, Intent

from app.ai.numbers import number


def aliases(records):
    return "|".join(re.escape(v) for v in sorted(
        {v for record in records for v in [record.name, *record.aliases]}, key=len, reverse=True))


def purchase_lines(text):
    request = re.fullmatch(
        r"make a bill for customer name (.+?) (?:issne|isne|usne) (.+) (?:lia|liya) hai",
        text, re.I)
    if not request:
        return None
    lines = []
    for part in re.split(r" (?=[0-9]+x )", request[2], flags=re.I):
        line = re.fullmatch(r"([1-9][0-9]{0,7})x (.+)", part, re.I)
        if not line:
            return None
        lines.append(line.groups())
    return request[1], lines


def local_extract(message, catalogue):
    text = " ".join(unicodedata.normalize("NFC", message.text).split()).rstrip(".!")
    customers = aliases(catalogue.list_customers())
    products = aliases(catalogue.list_products())
    purchase = purchase_lines(text)
    if purchase and products and re.fullmatch(customers, purchase[0], re.I):
        customer, lines = purchase
        if all(re.fullmatch(products, name, re.I) for _, name in lines):
            return ExtractionResult(
                intent=Intent.CREATE_INVOICE, customer_name=customer,
                items=[ExtractedItem(product_name=name, quantity=qty) for qty, name in lines])
    item = rf"(?P<quantity>.{{1,60}}?) (?P<unit>meter) (?P<product>{products}) (?:at )?(?P<price>.{{1,60}}?)(?: na rate| ના rate| rate से| na bhav ma)?"
    patterns = [
        rf"(?P<customer>{customers}) (?:ne|ને|को) (?P<items>.+) (?:bill banavo|બિલ બનાવો|बिल बनाओ|aapo bill)",
        rf"Make an invoice for (?P<customer>{customers}) for (?P<items>.+)",
    ]
    for pattern in patterns:
        match = re.fullmatch(pattern, text, re.IGNORECASE)
        if not match:
            continue
        parts = re.split(r" (?:and|ane|અને|और) ", match["items"], flags=re.IGNORECASE)
        items = []
        for part in parts:
            parsed = re.fullmatch(item, part, re.IGNORECASE)
            if not parsed:
                return None
            quantity = number(parsed["quantity"])
            price = number(parsed["price"])
            if quantity is None or price is None:
                return None
            items.append(dict(product_name=parsed["product"], quantity=quantity,
                              unit=parsed["unit"], unit_price=price))
        try:
            return ExtractionResult(intent=Intent.CREATE_INVOICE, customer_name=match["customer"],
                                    items=[ExtractedItem(**item) for item in items])
        except ValidationError:
            return None
    return None
