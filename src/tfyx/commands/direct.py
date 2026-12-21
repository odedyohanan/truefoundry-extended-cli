"""Callers that ask for a provider model by its real name (not through a virtual model)."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from .. import api
from ..auth import http_client
from ..out import emit, table

WINDOW = "7d"
SKIP = {"virtual-model", "guardrail-config-group"}


def add(p):
    pass


def run(args) -> int:
    http = http_client(args.env, args.host)
    names = sorted({f"{a['name']}/{i['name']}" for a in api.provider_accounts(http) if a["provider"] not in SKIP
                    for i in (a.get("manifest") or {}).get("integrations", []) if i.get("name")})
    end = datetime.now(timezone.utc)
    start = end - args.window
    calls, last, cut = Counter(), {}, False
    for i in range(0, len(names), 50):
        flt = {"filters": [{"spanAttributeKey": "tfy.model.requested_model_name", "operator": "IN",
                            "value": names[i:i + 50]}]}
        spans, c = api.fetch_spans(http, start, end, flt)
        cut |= c
        for span in spans:
            if api.is_model_span(span):
                continue
            attrs = span.get("spanAttributes") or {}
            key = (api.caller(span), api.requested_model(attrs) or attrs.get("tfy.model.name", "?"))
            calls[key] += 1
            last[key] = max(last.get(key, ""), span.get("timestamp", ""))
    rows = [{"caller": w, "model": m, "calls": n, "last_call": last[(w, m)][:19]}
            for (w, m), n in sorted(calls.items(), key=lambda kv: (kv[0][0], -kv[1]))]
    data = {**api.partial(cut, None), "env": args.env, "start": api.iso(start), "end": api.iso(end),
            "requests": sum(calls.values()), "callers": len({r["caller"] for r in rows}), "rows": rows}

    def text(d):
        print(f"Direct calls by provider model name in {d['env']}, {d['start']} - {d['end']}: "
              f"{d['requests']} requests, {d['callers']} caller(s)\n")
        table(d["rows"], ["caller", "model", "calls", "last_call"])

    emit(args, data, text)
    return 0
