"""Search TrueFoundry's public price catalog (no login, no env). Says whether `cost: {metric: public_cost}`
is available for a model, with prices in USD per 1M tokens. --model matches part of the name ('.' and '-'
are the same). Exit 1 if nothing matches, or --provider has no exact --model."""
from __future__ import annotations

from .. import pricing
from ..config import fail
from ..out import emit, table

LIMIT = 50


def add(p):
    p.add_argument("--model", required=True, help="model name or part of it, e.g. gpt-5.5")
    p.add_argument("--provider", help="catalog provider, e.g. openai, aws-bedrock (default: all)")


def _norm(name: str) -> str:
    return name.lower().replace(".", "-")


def row(e: dict) -> dict:
    prices = []
    for c in e.get("costs") or []:
        p = pricing.from_catalog(c)
        prices.append({"region": p["region"], **(pricing.show(p["per_m"]) or {"other_units": p["other"]}),
                       **({"tier_from": p["tier_from"]} if p["tier_from"] is not None else {})})
    return {"provider": e["provider"], "model": e["model"], "mode": e.get("mode"), "status": e.get("status"),
            "usd_per_1m": prices}


def search(catalog: list[dict], model: str, provider: str | None) -> dict:
    """public_cost: True/False for an exact provider + model, None when no provider was given."""
    hits = [e for e in catalog if _norm(model) in _norm(e["model"])]
    hits.sort(key=lambda e: (e["model"] != model, _norm(e["model"]), e["provider"]))
    exact = sorted({e["provider"] for e in hits if e["model"] == model and e.get("costs")})
    rows = [row(e) for e in hits if provider in (None, e["provider"])]
    return {"model": model, "provider": provider, "public_cost": None if provider is None else provider in exact,
            "exact_providers": exact, "matches": len(rows), "rows": rows}


def run(args) -> int:
    catalog = pricing.fetch_catalog()
    if args.provider and args.provider not in {e["provider"] for e in catalog}:
        fail("not_found", f"no provider '{args.provider}' in the catalog",
             "use one of: " + ", ".join(sorted({e["provider"] for e in catalog})))
    if args.limit is None:
        args.limit = LIMIT
    data = search(catalog, args.model, args.provider)

    def text(d):
        if d["provider"]:
            print(f"public_cost for {d['provider']} {d['model']}: "
                  f"{'AVAILABLE' if d['public_cost'] else 'NOT AVAILABLE (no such model in the catalog)'}")
        print(f"Providers with exactly '{d['model']}': {', '.join(d['exact_providers']) or 'none'}\n")
        table([{"provider": r["provider"], "model": r["model"], "mode": r["mode"], **p,
                "other_units": p.get("other_units")} for r in d["rows"] for p in r["usd_per_1m"]],
              ["provider", "model", "mode", "region", *pricing.KINDS, "tier_from", "other_units"])
        print("\nUSD per 1M tokens, list price.")

    emit(args, data, text)
    return 0 if data["public_cost"] or (args.provider is None and data["rows"]) else 1
