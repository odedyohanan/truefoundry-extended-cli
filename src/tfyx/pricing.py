"""Model prices: the public catalog, `cost` blocks in manifests, and list cost of a call.
All money is Decimal; plain() makes the strings shown to users. Prices are USD per 1M tokens."""
from __future__ import annotations

import json
from decimal import Decimal

from .api import VM_TYPE
from .config import fail

CATALOG_URL = "https://assets.production.truefoundry.com/llm-gateway/v2/prod/ai-models.json"
MILLION = Decimal(1_000_000)
KINDS = {"input": "input_cost_per_token", "output": "output_cost_per_token",
         "cache_read": "cache_read_input_token_cost", "cache_write": "cache_creation_input_token_cost"}
MODEL_PREFIX = "integration/model/"
CATALOG_NAMES = {"azure-openai": "azure-open-ai", "azure-foundry": "azure-ai-foundry"}  # account type -> catalog provider
TOLERANCE = Decimal("0.5")  # percentage points between the effective and the expected discount


def dec(v) -> Decimal | None:
    """Number from JSON/YAML -> Decimal, through str so 0.004 stays 0.004."""
    return None if v is None else v if isinstance(v, Decimal) else Decimal(str(v))


def plain(d: Decimal | None) -> str | None:
    """'0.000106', never '1.06E-4'. Rounded to 12 places to drop float noise from the API."""
    if d is None:
        return None
    d = round(d, 12)
    return format(d.normalize(), "f") if d else "0"


def show(per_m: dict | None) -> dict | None:
    return {k: plain(v) for k, v in per_m.items()} if per_m else None


# --- public catalog ---

def fetch_catalog() -> list[dict]:
    """The public price list. Plain client: the TrueFoundry login is never sent to this host."""
    import httpx

    try:
        resp = httpx.get(CATALOG_URL, timeout=60)
        resp.raise_for_status()
        data = json.loads(resp.text, parse_float=Decimal)
    except (httpx.HTTPError, ValueError) as exc:
        fail("catalog_unavailable", f"price catalog: {type(exc).__name__}: {str(exc)[:150]}",
             f"check access to {CATALOG_URL}, then retry")
    return data


def index(catalog: list[dict]) -> dict[tuple, list[dict]]:
    """{(provider, model): [cost entry per region, ...]}"""
    out: dict[tuple, list[dict]] = {}
    for e in catalog:
        out.setdefault((e["provider"], e["model"]), []).extend(e.get("costs") or [])
    return out


def from_catalog(cost: dict) -> dict:
    """One regional catalog entry -> price: per_m, tier_from (tokens), audio (own audio price), other units."""
    per_m = {k: dec(cost[f]) * MILLION for k, f in KINDS.items() if cost.get(f) is not None}
    tiers = [t.get("from") for v in (cost.get("tiered_pricing") or {}).values() if isinstance(v, list) for t in v]
    audio = any(cost.get(f"{k}_cost_per_audio_token") not in (None, cost.get(f"{k}_cost_per_token"))
                for k in ("input", "output"))
    other = [] if per_m else sorted(k for k in cost if "_cost_per_" in k)
    return {"per_m": per_m, "tier_from": min((t for t in tiers if t is not None), default=None),
            "audio": audio, "other": other, "region": cost.get("region")}


def catalog_price(idx: dict, provider: str, base: str | None, region: str | None) -> dict | None:
    """Price for one deployment: its own region (Azure: deployment type) first, then '*'. None if there is none."""
    by_region = {c.get("region"): c for c in idx.get((provider, base), [])}
    for r in ([region] if region else []) + ["*"] + ([] if region else ["global"]):
        if r in by_region:
            return from_catalog(by_region[r])
    return None


# --- cost blocks in manifests ---

def private_price(cost: dict) -> dict:
    """A manual `cost` block -> price. Only the token metrics convert to USD per 1M tokens."""
    metric, value = cost.get("metric"), cost.get("value")
    if metric == "per_1000_tokens" and isinstance(value, dict):
        tiers = [t.get("from") for k in KINDS for t in value.get(f"{k}_tiers") or []]
        return {"per_m": {k: dec(value[k]) * 1000 for k in KINDS if value.get(k) is not None},
                "tier_from": min((t for t in tiers if t is not None), default=None), "audio": False, "other": []}
    if metric == "per_1000_embedding_tokens" and value is not None:
        return {"per_m": {"input": dec(value) * 1000}, "tier_from": None, "audio": False, "other": []}
    return {"per_m": {}, "tier_from": None, "audio": False, "other": [str(metric)]}


def models(manifests) -> dict[str, dict]:
    """{'<account>/<integration>': price settings} for every real (not virtual) model."""
    out = {}
    for m in manifests:
        if not m or m.get("type") == VM_TYPE:
            continue
        kind = (m.get("type") or "").split("/", 1)[-1]
        for i in m.get("integrations") or []:
            if (i.get("type") or "").startswith(MODEL_PREFIX):
                out[f"{m['name']}/{i['name']}"] = {
                    "provider": CATALOG_NAMES.get(kind, kind), "base": i.get("foundation_model") or i.get("model_id"),
                    "region": i.get("deployment_type") or i.get("region") or m.get("region"), "cost": i.get("cost") or None,
                    "discount": dec(m.get("discount_percent")) or Decimal(0), "types": i.get("model_types") or []}
    return out


def already_discounted(per_m: dict, base: str | None, percent: Decimal, idx: dict) -> tuple[str, dict] | None:
    """(provider, its price) if a manual price equals some provider's catalog price for the same model name
    minus the account discount: then the discount was put into the manual price by hand."""
    if not percent or not {"input", "output"} <= per_m.keys():
        return None
    for (provider, model), costs in sorted(idx.items(), key=lambda kv: kv[0]):
        if model != base:
            continue
        for ref in map(from_catalog, costs):
            want = {k: ref["per_m"][k] * (1 - percent / 100) for k in per_m if k in ref["per_m"]}
            if want.keys() == per_m.keys() and all(abs(per_m[k] - v) <= v / 1000 for k, v in want.items()):
                return provider, ref
    return None


def resolve(m: dict, idx: dict) -> dict:
    """metric, list price, effective price and catalog price of one models() entry. `included` names the
    provider whose list price was used when a manual price already has the discount in it.
    The account discount applies to public_cost only. Measured on one tenant (microsoft-foundry account):
    public_cost calls were recorded at list minus the discount, per_1000_tokens calls at full price."""
    catalog = catalog_price(idx, m["provider"], m["base"], m["region"])
    metric = (m["cost"] or {}).get("metric")
    price = None if metric is None else catalog if metric == "public_cost" else private_price(m["cost"])
    listed = (price or {}).get("per_m") or None
    ref = already_discounted(listed, m["base"], m["discount"], idx) if listed and metric == "per_1000_tokens" else None
    factor = 1 - m["discount"] / 100 if metric == "public_cost" else Decimal(1)
    known = metric in ("public_cost", "per_1000_tokens") or not m["discount"]  # others: never measured
    return {"metric": metric, "in_catalog": (m["provider"], m["base"]) in idx, "price": ref[1] if ref else price, "catalog": catalog, "included": ref[0] if ref else None,
            "list": ref[1]["per_m"] if ref else listed,
            "effective": {k: v * factor for k, v in listed.items()} if listed and known else None}


# --- one call ---

def list_cost(price: dict | None, tokens: dict) -> tuple[Decimal | None, str | None]:
    """(list cost in USD, why it is unknown). `input` includes cached tokens, as in the traces.
    Returns None instead of guessing when a price or the billing rule is not certain."""
    if not price or not price["per_m"]:
        return None, "no token price"
    if tokens["input"] is None and tokens["output"] is None:
        return None, "no tokens in trace"
    n = {k: tokens.get(k) or 0 for k in KINDS}
    if price["tier_from"] is not None and n["input"] > price["tier_from"]:
        return None, "long-context tier"
    if tokens.get("cache_write_1h"):
        return None, "1h cache write"
    if tokens.get("image"):
        return None, "image tokens"
    n["input"] -= n["cache_read"] + n["cache_write"]
    if n["input"] < 0:
        return None, "cached tokens exceed input"
    missing = [k for k in KINDS if n[k] and k not in price["per_m"]]
    if missing:
        return None, "no price for " + ",".join(missing)
    return sum((n[k] * price["per_m"][k] for k in KINDS if n[k]), Decimal(0)) / MILLION, None


def discount(cost: Decimal | None, listed: Decimal | None) -> Decimal | None:
    """Effective discount in %, from recorded and list cost."""
    if cost is None or not listed:
        return None
    return round((1 - cost / listed) * 100, 2) + 0  # + 0 turns -0.00 into 0.00
