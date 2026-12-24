"""Compare local routing and Gemini using one cached live prediction per sample."""
import json
import sys
import time
from pathlib import Path
from decimal import Decimal
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import Settings
from app.ai.intent import Message
from app.ai.provider import provider_for
from app.ai.extraction import extract, normalize
from app.repositories.mock import JsonCatalogueRepository

settings = Settings()
catalogue = JsonCatalogueRepository(settings.catalogue_path)
provider = provider_for(settings, "gemini")
rows = [r for r in json.loads(Path("evaluation/datasets/extraction.json").read_text(encoding="utf8")) if r["split"]=="test"]
cache_path = Path("evaluation/results/extraction-live.json")
cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}
summary = {"total":len(rows),"completed":0,"saved":0,"local_correct":0,"direct_correct":0,"hybrid_correct":0,"errors":[]}
def correct(result, expected):
    data=result["extracted"]
    if len(data["items"])!=1: return False
    item=data["items"][0]
    names={normalize(x):"sharma" for x in ["Sharma","શર્મા","शर्मा"]}
    return (names.get(normalize(data["customer_name"] or ""))=="sharma"
        and normalize(item["product_name"] or "")==normalize(expected["product_name"])
        and item["unit"]=="meter"
        and item["quantity"] is not None and Decimal(item["quantity"])==Decimal(expected["quantity"])
        and item["unit_price"] is not None and Decimal(item["unit_price"])==Decimal(expected["unit_price"]))
for row in rows:
    msg=Message(text=row["text"])
    try: local=extract(msg,None,catalogue)
    except RuntimeError: local=None
    summary["saved"]+=local is not None
    summary["local_correct"]+=bool(local and correct(local,row["expected"]))
    key=str(row["id"])
    if key not in cache:
        if provider is None: break
        try: cache[key]=extract(msg,provider,catalogue,rules=False)
        except RuntimeError:
            print("Provider error",provider.last,flush=True)
            break
        cache_path.write_text(json.dumps(cache,indent=2),encoding="utf8")
        time.sleep(4)
    direct=correct(cache[key],row["expected"])
    hybrid=correct(local or cache[key],row["expected"])
    summary["completed"]+=1
    summary["direct_correct"]+=direct
    summary["hybrid_correct"]+=hybrid
    if not direct or not hybrid: summary["errors"].append(row["id"])
    print(summary["completed"],flush=True)
Path("evaluation/results/extraction-comparison.json").write_text(json.dumps(summary,indent=2))
print(summary)

