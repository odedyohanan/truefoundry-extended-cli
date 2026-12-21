"""Real gateway calls in the --since window (default 30m): by virtual model, routing type, final target,
gateway zone. Flags calls reaching a watched account and stale routing (a gateway zone
serving routing that no longer matches the live config)."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone

from .. import api
from ..auth import http_client
from ..out import emit, table

WATCH = True
WINDOW = "30m"
# --issues-only: watched targets, stale routing, watched callers
ISSUES = {"via_vm": lambda r: r["watched"], "direct": lambda r: r["watched"]}


def add(p):
    p.add_argument("--max-spans", type=int, default=200000, help="stop after this many spans (safety cap)")


def run(args) -> int:
    http = http_client(args.env, args.host)
    live = api.virtual_models(a["manifest"] for a in api.provider_accounts(http))
    end = datetime.now(timezone.utc)
    start = end - args.window
    watch = tuple(f"{w}/" for w in args.watch)
    vm_accounts = {k.split("/")[0] for k in live}
    via_vm, direct, stale, callers = Counter(), Counter(), defaultdict(int), Counter()
    last: dict[str, str] = {}
    spans, cut = api.fetch_spans(http, start, end, max_spans=args.max_spans)
    for span in spans:
        attrs = span.get("spanAttributes") or {}
        model = attrs.get("tfy.model.name")
        if not model or api.is_model_span(span):
            continue  # count request spans only
        meta = attrs.get("tfy.request.metadata") or {}
        zone = meta.get("tfy_gateway_zone", "?") if isinstance(meta, dict) else "?"
        has_rule = attrs.get("tfy.loadbalance.rule_id") == api.VM_RULE
        is_vm = api.is_virtual(attrs, vm_accounts)
        if is_vm:
            vm = attrs.get("tfy.virtual_model.name") or api.requested_model(attrs) or "?"
            rtype = attrs.get("tfy.loadbalance.type") if has_rule else "(no routing info)"
            target = attrs.get("tfy.loadbalance.final_target", model)
            via_vm[(vm, rtype, target, zone)] += 1
            cfg = live.get(vm)
            if has_rule and cfg and (rtype != cfg[0] or target not in {t[0] for t in cfg[1]}):
                stale[(vm, zone)] += 1
        else:
            target = model
            direct[(model, zone)] += 1
        if target.startswith(watch):
            last[target] = max(last.get(target, ""), span.get("timestamp", ""))
            callers[(target, "via_vm" if is_vm else "direct", api.caller(span))] += 1

    data = {
        **api.partial(cut, args.max_spans),
        "env": args.env, "start": api.iso(start), "end": api.iso(end),
        "spans_scanned": len(spans), "max_spans": args.max_spans,
        "via_vm_calls": sum(via_vm.values()), "direct_calls": sum(direct.values()),
        "stale_calls": sum(stale.values()),
        "via_vm": [{"model": vm, "routing": r, "target": t, "zone": z, "calls": n, "watched": t.startswith(watch)}
                   for (vm, r, t, z), n in sorted(via_vm.items())],
        "direct": [{"model": m, "zone": z, "calls": n, "watched": m.startswith(watch)}
                   for (m, z), n in sorted(direct.items())],
        "stale": [{"model": vm, "zone": z, "calls": n} for (vm, z), n in sorted(stale.items())],
        "watched_last_call": dict(sorted(last.items())),
        "watched_callers": [{"target": t, "how": h, "caller": c, "calls": n}
                            for (t, h, c), n in sorted(callers.items())],
    }
    flagged = bool(stale or last)
    data["flagged"] = flagged

    def text(d):
        print(f"Gateway calls in {d['env']}, {d['start']} - {d['end']}\n")
        print("Through virtual models:")
        table(d["via_vm"], ["model", "routing", "target", "zone", "calls", "watched"])
        print("\nDirect calls by provider model name:")
        table(d["direct"], ["model", "zone", "calls", "watched"])
        if d["stale"]:
            print("\nSTALE ROUTING (served with routing that differs from the live config):")
            table(d["stale"], ["model", "zone", "calls"])
        if d["watched_callers"]:
            print("\nLast call per watched target:")
            table([{"target": t, "last_call": ts} for t, ts in d["watched_last_call"].items()], ["target", "last_call"])
            print("\nWho called watched targets:")
            table(d["watched_callers"], ["target", "how", "caller", "calls"])
        print(f"\n{'FLAGGED' if flagged else 'OK: no watched-account traffic, no stale routing'}")

    emit(args, data, text, ISSUES)
    return 1 if flagged else 0
