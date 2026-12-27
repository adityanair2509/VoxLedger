"""Conservative full-message invoice grammar. Unsupported wording falls back."""
import re
import unicodedata
from pydantic import ValidationError
from app.schemas.models import ExtractionResult, ExtractedItem, Intent

from app.ai.numbers import number


def aliases(records):
    return "|".join(re.escape(v) for v in sorted(
        {v for record in records for v in [record.name, *record.aliases]}, key=len, reverse=True))


# A multiplier starts a line only at a token boundary. Model digits stay in the name.
MULTIPLIER = re.compile(r"(?<![\w.+/-])([0-9]+)\s*[x×]\s*(?=[^\W\d_])", re.I)
ACTION = re.compile(r"\b(?:pay|paid|payment|cancel|confirm|at|rate|remove|discount|refund|received|ignore|instead|except|minus|do not|don't|never|no|not|plus|add|record|credit|balance|pending|skip|delete)\b", re.I)


def purchase_lines(text):
    text = " ".join(text.split()).rstrip(".!")
    markers = list(MULTIPLIER.finditer(text))
    if not markers or len(markers) > 100:
        return None
    header = text[:markers[0].start()].strip(" ,:-")
    if ACTION.search(header) or not re.search(r"\b(?:bill|invoice)\b", header, re.I):
        return None
    header = re.sub(r"^(?:please )?(?:(?:make|create|generate|prepare) (?:an? )?)?(?:bill|invoice)\b(?: for)? ?", "", header, flags=re.I)
    header = re.sub(r"^(?:customer name|customer|buyer) +", "", header, flags=re.I)
    header = header.strip(" ,:-")
    customer = re.sub(r"(?: +(?:with|items?|products?|issne|isne|usne|for|bill|invoice))+$", "", header, flags=re.I).strip(" ,:-")
    if not customer or re.search(r"\b(?:and|or|with|for|bill|invoice)\b", customer, re.I) or re.search(r"\d|[^\w .'-]", customer) or len(customer.split()) > 5:
        return None
    lines = []
    for index, marker in enumerate(markers):
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        name = text[marker.end():end].strip()
        if index + 1 < len(markers):
            name = re.sub(r"(?: +and| +ane| +aur|[,+;])$", "", name, flags=re.I).rstrip(", ")
        else:
            name = re.sub(r" (?:lia|liya) hai$", "", name, flags=re.I)
        if not re.fullmatch(r"[1-9][0-9]{0,7}", marker[1]) or not name or ACTION.search(name):
            return None
        lines.append((marker[1], name))
    return customer, lines


def local_extract(message, catalogue):
    text = " ".join(unicodedata.normalize("NFC", message.text).split()).rstrip(".!")
    customers = aliases(catalogue.list_customers())
    products = aliases(catalogue.list_products())
    purchase = purchase_lines(text)
    if purchase:
        customer, lines = purchase
        # Keep unknown names for catalogue clarification, never treat extra amounts as names.
        def plausible_product(name):
            if products and re.fullmatch(products, name, re.I):
                return True
            # A trailing integer may identify a model. Never interpret it as a price.
            return bool(re.fullmatch(r"[^\W\d_]\w*(?: [^\W\d_]\w*){0,5}(?: [0-9]{1,4})?", name)
                        and not re.search(r"\b(?:and|or|each|rs|inr|total|per|qty|quantity|price|tax|gst|rupees|for|x)\b", name, re.I))

        if all(plausible_product(name) for _, name in lines):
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
