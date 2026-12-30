"""Cost of each provider call in the --since window (default 30m), newest first: requested model, the target
that served it (from the trace), tokens, recorded cost, list cost, effective discount. A retried request has
one row per attempt. List cost uses today's prices. Flags: NO_COST, DISCOUNT_NOT_APPLIED, COST_DIFFERS."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from .. import api, pricing
from ..auth import http_client
from ..out import emit, table

WINDOW = "30m"
LIMIT = 50
ISSUES = {"rows": lambda r: r["flags"]}
METRIC = "tfy.model.metric."
TOKENS = {"input": "input_tokens", "output": "output_tokens", "cache_read": "cache_read_input_tokens",
          "cache_write": "cache_creation_input_tokens", "cache_write_1h": "cache_creation_input_tokens_1h"}


def add(p):
    p.add_argument("--model", action="append",
                   help="full name, requested or served, e.g. my-account/my-model (repeatable; "
                        "a virtual model called by a short name needs that name too)")
    p.add_argument("--caller", "-c", action="append",
                   help="bare slug: user email or virtual account name (repeatable)")
    p.add_argument("--by-model", action="store_true", help="one row per requested + served model, with totals")
    p.add_argument("--max-spans", type=int, default=200000, help="stop after this many spans (safety cap)")


def names(wanted: list[str]) -> list[str]:
    """Traces name a virtual model 'x/x' or just 'x', depending on how it was called: match both."""
    out = set(wanted)
    for n in wanted:
        head, _, tail = n.partition("/")
        if not tail:
            out.add(f"{n}/{n}")
        elif head == tail:
            out.add(head)
    return sorted(out)


def fetch(http, args, start: datetime, end: datetime) -> tuple[list, bool]:
    """"Model:" spans only: they hold requested and served model, tokens, cost and caller."""
    def flt(key, value):
        return {"spanAttributeKey": key, "operator": "IN", "value": value}
    base = [flt("tfy.span_type", ["Model"])]
    extra = {"createdBySubjectSlugs": args.caller} if args.caller else {}
    queries = [base]
    if args.model:  # filters are ANDed, so "requested or served" needs two queries
        queries = [base + [flt(k, names(args.model))] for k in ("tfy.loadbalance.requested_model", "tfy.model.name")]
    spans, cut = {}, False
    for filters in queries:
        got, c = api.fetch_spans(http, start, end, {**extra, "filters": filters}, max_spans=args.max_spans)
        cut |= c
        spans.update({s["spanId"]: s for s in got if api.is_model_span(s)})
    return sorted(spans.values(), key=lambda s: s.get("timestamp", ""), reverse=True), cut


def call_row(span: dict, live: dict, idx: dict) -> dict:
    """One provider call. cost/list/discount are Decimal here; run() turns them into text."""
    a = span.get("spanAttributes") or {}
    served = a.get("tfy.model.name") or span.get("spanName", "")[len("Model: "):]
    tokens = {k: a.get(METRIC + v) for k, v in TOKENS.items()}
    image = (a.get(METRIC + "input_image_tokens") or 0) + (a.get(METRIC + "output_image_tokens") or 0)
    status, cost = a.get("http.response.status_code"), pricing.dec(a.get(METRIC + "cost_in_usd"))
    account_discount = pricing.dec(a.get("tfy.model.provider_discount_percent")) or Decimal(0)
    price, source, note = None, None, "model is not live"
    if served in live:
        r = pricing.resolve(live[served], idx)
        source = "catalog" if r["catalog"] and r["catalog"]["per_m"] else f"catalog:{r['included']}" if r["included"] else "private" if r["list"] else None
        price = r["catalog"] if source == "catalog" else r["price"]
        note = None
    listed = None
    if note is None:
        listed, note = pricing.list_cost(price, {**tokens, "image": image})
    eff = pricing.discount(cost, listed)
    flags = []
    if cost is None and status == 200 and (tokens["input"] or tokens["output"]):
        flags.append("NO_COST")
    if eff is not None and abs(eff - account_discount) > pricing.TOLERANCE:
        if abs(eff) <= pricing.TOLERANCE:
            flags.append("DISCOUNT_NOT_APPLIED")
        elif price["audio"]:
            note = "audio tokens have their own price; list cost assumes text"
        else:
            flags.append("COST_DIFFERS")
    return {"time": span.get("timestamp", "")[:19], "caller": api.caller(span),
            "requested": api.requested_model(a) or "?", "served": served, "status": status,
            **{k: tokens[k] for k in pricing.KINDS}, "cost_usd": cost, "list_cost_usd": listed,
            "list_source": source, "discount_percent": eff, "account_discount_percent": account_discount,
            "flags": flags, "note": note, "trace": span.get("traceId")}


def totals(rows: list[dict]) -> dict:
    """Sums. The discount uses only calls where both the recorded and the list cost are known."""
    both = [r for r in rows if r["cost_usd"] is not None and r["list_cost_usd"] is not None]
    listed = sum((r["list_cost_usd"] for r in both), Decimal(0))
    return {"calls": len(rows), "cost_usd": sum((r["cost_usd"] or 0 for r in rows), Decimal(0)),
            "compared_calls": len(both), "list_cost_usd": listed if both else None,
            "discount_percent": pricing.discount(sum((r["cost_usd"] for r in both), Decimal(0)), listed)}


def by_model(rows: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault((r["requested"], r["served"]), []).append(r)
    out = [{"requested": q, "served": s, **{k: sum(r[k] or 0 for r in g) for k in pricing.KINDS}, **totals(g),
            "flags": sorted({f for r in g for f in r["flags"]})} for (q, s), g in groups.items()]
    return sorted(out, key=lambda r: (-r["cost_usd"], r["requested"], r["served"]))


def _text(row: dict) -> dict:
    return {k: pricing.plain(v) if isinstance(v, Decimal) else v for k, v in row.items()}


def run(args) -> int:
    http = http_client(args.env, args.host)
    live = pricing.models(a.get("manifest") for a in api.provider_accounts(http))
    idx = pricing.index(pricing.fetch_catalog())
    end = datetime.now(timezone.utc)
    start = end - args.window
    spans, cut = fetch(http, args, start, end)
    calls = [call_row(s, live, idx) for s in spans]
    flagged = sum(bool(r["flags"]) for r in calls)
    if args.limit is None:
        args.limit = LIMIT
    data = {**api.partial(cut, args.max_spans), "env": args.env, "start": api.iso(start), "end": api.iso(end),
            **_text(totals(calls)), "flagged": flagged,
            "rows": [_text(r) for r in (by_model(calls) if args.by_model else calls)]}

    def text(d):
        print(f"Model calls in {d['env']}, {d['start']} - {d['end']}: {d['calls']} calls, ${d['cost_usd']} recorded")
        print(f"List cost of {d['compared_calls']} comparable calls: ${d['list_cost_usd'] or 0}, "
              f"effective discount {d['discount_percent'] or '-'}%\n")
        cols = ["requested", "served", *pricing.KINDS, "cost_usd", "list_cost_usd", "discount_percent", "flags"]
        table(d["rows"], ["calls", *cols] if args.by_model else ["time", "caller", "status", *cols, "note"])
        print(f"\n{'OK: recorded costs match the account discount' if not flagged else f'FLAGGED: {flagged} call(s)'}")

    emit(args, data, text, ISSUES)
    return 1 if flagged else 0
