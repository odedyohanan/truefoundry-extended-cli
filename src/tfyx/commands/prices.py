"""Price settings of every live provider model vs git: cost metric, list price, account discount and
effective price (USD per 1M tokens). Flags: NO_PRICE, NOT_IN_CATALOG (public_cost but no such model in the
catalog), NO_REGION_PRICE (the catalog has the model, but not for this region),
DISCOUNT_NOT_APPLIED (manual price at full list price in an account with a discount), CAN_USE_PUBLIC_COST (no or manual price,
but the catalog has one now), and live/git differences.
Without repo.dir in the config only the live prices are checked."""
from __future__ import annotations

from .. import api, config, gitrepo, pricing
from ..auth import http_client
from ..out import emit, table

CHECK = True
ISSUES = {"rows": lambda r: r["flags"]}


def add(p):
    p.add_argument("--model", action="append", help="only models whose name contains this (repeatable)")


def _cost(m: dict) -> str:
    """Comparable text of a cost block, so 0.02 and 0.020 are equal."""
    cost = m["cost"]
    if not cost:
        return "none"
    per_m = {} if cost.get("metric") == "public_cost" else pricing.private_price(cost)["per_m"]
    if per_m:
        price = pricing.private_price(cost)
        tier = f" tier_from={price['tier_from']}" if price["tier_from"] is not None else ""
        return f"{cost['metric']}({' '.join(f'{k}={pricing.plain(v)}' for k, v in per_m.items())}{tier})"
    return cost.get("metric", "?") + (f"({cost['value']})" if cost.get("value") is not None else "")


def diff(live: dict, git: dict) -> list[str]:
    """Price-related differences, e.g. 'cost: live=public_cost git=none'."""
    pairs = [("cost", _cost(live), _cost(git)),
             ("discount_percent", pricing.plain(live["discount"]), pricing.plain(git["discount"])),
             ("foundation_model", live["base"], git["base"]), ("region", live["region"], git["region"])]
    return [f"{k}: live={a} git={b}" for k, a, b in pairs if a != b]


def check(name: str, live: dict | None, git: dict | None, idx: dict, compare: bool = True) -> dict:
    """One output row. Prices are the live ones (git's if the model is not live). compare: git was read."""
    m = live or git
    r = pricing.resolve(m, idx)
    flags, private = [], r["metric"] not in (None, "public_cost")
    if live is None:
        flags.append("IN_GIT_NOT_LIVE")
    elif git is None and compare:
        flags.append("LIVE_NOT_IN_GIT")
    delta = diff(live, git) if live and git else []
    if delta:
        flags.append("DIFFERS_FROM_GIT")
    if r["metric"] is None:
        flags.append("NO_PRICE")
    if r["metric"] == "public_cost" and not r["catalog"]:
        flags.append("NO_REGION_PRICE" if r["in_catalog"] else "NOT_IN_CATALOG")
    if r["metric"] == "per_1000_tokens" and m["discount"] and not r["included"]:
        flags.append("DISCOUNT_NOT_APPLIED")
    if r["metric"] != "public_cost" and r["catalog"] and r["catalog"]["per_m"]:
        flags.append("CAN_USE_PUBLIC_COST")
    row = {"model": name, "base": m["base"], "region": m["region"], "metric": r["metric"], "list": pricing.show(r["list"]),
           "discount_percent": pricing.plain(m["discount"]), "effective": pricing.show(r["effective"]), "flags": flags}
    if delta:
        row["diff"] = delta
    if r["metric"] != "public_cost" and r["catalog"]:
        row["catalog"] = pricing.show(r["catalog"]["per_m"]) or {"other_units": r["catalog"]["other"]}
    if r["price"] and r["price"]["tier_from"] is not None:
        row["tier_from"] = r["price"]["tier_from"]
    if r["price"] and r["price"]["other"]:
        row["other_units"] = r["price"]["other"]
    if r["included"]:
        row["note"] = f"the manual price already includes the discount (list price: {r['included']} in the catalog)"
    if private and m["discount"] and not r["effective"]:
        row["note"] = "effective price unknown: not measured whether the discount applies to this metric"
    return row


def run(args) -> int:
    http = http_client(args.env, args.host)
    live = pricing.models(a.get("manifest") for a in api.provider_accounts(http))
    compare = bool(config.CFG["repo"].get("dir"))
    git = pricing.models(gitrepo.manifests("provider_accounts", args.env)) if compare else {}
    idx = pricing.index(pricing.fetch_catalog())
    names = [n for n in sorted(live.keys() | git.keys()) if not args.model or any(s in n for s in args.model)]
    rows = [check(n, live.get(n), git.get(n), idx, compare) for n in names]
    flagged = sum(bool(r["flags"]) for r in rows)
    counts: dict[str, int] = {}
    for r in rows:
        for f in r["flags"]:
            counts[f] = counts.get(f, 0) + 1
    data = {"env": args.env, "git_compared": compare, "models": len(rows), "flagged": flagged, "flags": dict(sorted(counts.items())), "rows": rows}

    def text(d):
        if not d["git_compared"]:
            print("(not compared with git: repo.dir is not set in the config)")

        def cell(p):
            return "/".join(p.get(k) or "-" for k in pricing.KINDS) if p else None
        print(f"Model prices in {d['env']}: {d['models']} models. USD per 1M: input/output/cache_read/cache_write\n")
        table([{**r, "list": cell(r["list"]), "effective": cell(r["effective"]), "disc%": r["discount_percent"]}
               for r in d["rows"]], ["model", "metric", "list", "disc%", "effective", "flags", "diff"])
        print(f"\n{'OK: no price problems' if not flagged else f'FLAGGED: {flagged} model(s)'}")

    emit(args, data, text, ISSUES)
    return 1 if flagged else 0
