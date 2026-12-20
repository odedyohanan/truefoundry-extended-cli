"""Every model one caller used in the last N days: request type, what it asked for,
which model served it, count, last call."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

from .. import api
from ..auth import http_client
from ..out import emit, table


def add(p):
    p.add_argument("--caller", "-c", required=True, help="bare slug: user email or virtual account name (no type: prefix)")
    p.add_argument("--days", "-d", type=float, default=7, help="window in days, decimals OK (0.0834 = 2 h)")


def run(args) -> int:
    http = http_client(args.env, args.host)
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=args.days)
    calls, last = Counter(), {}
    for span in api.fetch_spans(http, start, end, {"createdBySubjectSlugs": [args.caller]}):
        attrs = span.get("spanAttributes") or {}
        if api.is_model_span(span) or not (attrs.get("tfy.model.name") or api.requested_model(attrs)):
            continue  # count each gateway request once (its request span)
        key = (span.get("spanName", "").split(":")[0], api.requested_model(attrs) or "?",
               attrs.get("tfy.loadbalance.final_target") or attrs.get("tfy.model.name") or "?")
        calls[key] += 1
        last[key] = max(last.get(key, ""), span.get("timestamp", ""))
    rows = [{"type": k, "asked_for": a, "served_by": s, "calls": n, "last_call": last[(k, a, s)][:19]}
            for (k, a, s), n in sorted(calls.items(), key=lambda kv: -kv[1])]
    data = {"env": args.env, "caller": args.caller, "start": api.iso(start), "end": api.iso(end),
            "requests": sum(calls.values()), "rows": rows}

    def text(d):
        print(f"Models used by {d['caller']} in {d['env']}, {d['start']} - {d['end']}: {d['requests']} requests\n")
        table(d["rows"], ["type", "asked_for", "served_by", "calls", "last_call"])

    emit(args, data, text)
    return 0
