"""Who called a provider account in the --since window (default 7d): directly by model name, through
which virtual model, or unknown (parent span missing). Exit 1 if any direct or unknown caller."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from .. import api, gitrepo
from ..auth import http_client
from ..config import fail
from ..out import emit, table


WINDOW = "7d"


def add(p):
    p.add_argument("--account", "-a", required=True, help="provider account name")
    p.add_argument("--model", action="append", help="only these integrations of the account (repeatable)")


def run(args) -> int:
    http = http_client(args.env, args.host)
    accounts = {a["name"]: a for a in api.provider_accounts(http)}
    vm_accounts = {n for n, a in accounts.items() if a["provider"] == "virtual-model"}
    doc = (accounts.get(args.account) or {}).get("manifest") or gitrepo.provider_account(args.env, args.account)
    if not doc:  # an already-deleted account is looked up in git
        fail("not_found", f"account {args.account} is not live and not in git", "check the provider account name")
    models = [f"{args.account}/{i['name']}" for i in doc.get("integrations", [])
              if not args.model or i["name"] in args.model]
    if not models:
        fail("not_found", f"none of {args.model} are integrations of {args.account}", "omit --model to see all")
    end = datetime.now(timezone.utc)
    start = end - args.window
    # The model filter matches only "Model: <account>/<model>" child spans. The caller, and
    # whether a virtual model was used, are on the parent request span: fetch those by id.
    found, cut = api.fetch_spans(http, start, end,
                                 {"filters": [{"spanAttributeKey": "tfy.model.name", "operator": "IN", "value": models}]})
    children = [s for s in found if api.is_model_span(s)]
    parents = api.fetch_parents(http, children, start, end)
    calls, last = Counter(), {}
    for child in children:
        parent = parents.get(child.get("parentSpanId"), {})
        who = api.caller(parent if parent.get("createdBySubject") else child)
        key = (who, how_called(parent, vm_accounts), child.get("spanName", "")[len("Model: "):])
        calls[key] += 1
        last[key] = max(last.get(key, ""), child.get("timestamp", ""))
    rows = [{"caller": w, "how": h, "model": m, "calls": n, "last_call": last[(w, h, m)][:19]}
            for (w, h, m), n in sorted(calls.items(), key=lambda kv: (-kv[1], kv[0]))]
    data = {**api.partial(cut, None), "env": args.env, "account": args.account,
            "start": api.iso(start), "end": api.iso(end), "calls": len(children), **split(rows)}
    if data["unknown_calls"] and data["complete"]:
        data.update(complete=False, reason="parents_missing",
                    partial=f"{data['unknown_calls']} calls: parent span not found, so direct or not is unknown")

    def text(d):
        print(f"Calls to {d['account']} in {d['env']}, {d['start']} - {d['end']}: {d['calls']}\n")
        cols = ["caller", "how", "model", "calls", "last_call"]
        print("DIRECT by provider model name (breaks when the account is deleted):")
        table(d["direct"], cols)
        print("\nThrough virtual models:")
        table(d["via_vm"], cols)
        if d["unknown"]:
            print("\nUNKNOWN (parent span not found):")
            table(d["unknown"], cols)

    emit(args, data, text, ISSUES)
    return 1 if data["direct"] or data["unknown"] else 0


ISSUES = {"via_vm": lambda r: None}  # --issues-only: keep direct and unknown only


def how_called(parent: dict, vm_accounts: set[str]) -> str:
    """'via <virtual model>', 'DIRECT (asked for <model>)', or 'unknown' when the parent span is missing."""
    if not parent:
        return "unknown"
    attrs = parent.get("spanAttributes") or {}
    if api.is_virtual(attrs, vm_accounts):
        return "via " + (attrs.get("tfy.virtual_model.name") or api.requested_model(attrs) or "?").split("/")[0]
    return f"DIRECT (asked for {api.requested_model(attrs) or '?'})"


def split(rows: list[dict]) -> dict:
    """Rows into direct / via_vm / unknown buckets, with call totals."""
    out = {"direct": [], "via_vm": [], "unknown": []}
    for r in rows:
        out["direct" if r["how"].startswith("DIRECT") else "unknown" if r["how"] == "unknown" else "via_vm"].append(r)
    return {"direct_calls": sum(r["calls"] for r in out["direct"]),
            "unknown_calls": sum(r["calls"] for r in out["unknown"]), **out}
