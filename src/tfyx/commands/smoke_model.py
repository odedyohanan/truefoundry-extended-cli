"""One tiny real call straight to a provider model (<account>/<model>), without a virtual model. Same request
as `smoke`. Without --yes nothing is sent: it only prints the request. Uses your login, no API key."""
from __future__ import annotations

from .. import api, pricing
from ..auth import http_client
from ..out import emit, table
from .smoke import request_for, send

ISSUES = {"rows": lambda r: r["status"] not in ("preview", "skip") and (r.get("note") or r["status"] != 200)}


def add(p):
    p.add_argument("names", nargs="+", metavar="ACCOUNT/MODEL", help="live provider models, e.g. my-account/my-model")
    p.add_argument("--yes", action="store_true", help="really send (costs tokens; default: only print the request)")


def run(args) -> int:
    http = http_client(args.env, args.host)
    manifests = [a.get("manifest") or {} for a in api.provider_accounts(http)]
    live, virtual = pricing.models(manifests), api.virtual_models(manifests)
    rows, rc = [], 0
    for name in args.names:
        if name not in live:
            note = "virtual model: use `tfyx smoke`" if name in virtual else "not a live provider model"
            rows.append({"model": name, "status": "-", "note": note}); rc = 1; continue
        types = set(live[name]["types"])
        req = request_for(name, types)
        if not req:
            rows.append({"model": name, "status": "skip", "note": f"types {sorted(types)} not tested"}); continue
        if not args.yes:
            rows.append({"model": name, "status": "preview", "endpoint": req[0], "body": req[1]}); continue
        row, bad = send(http, name, req)
        rows.append(row)
        rc |= bad

    def text(d):
        table(d["rows"], ["model", "status", "region", "secs", "note"] if d["sent"]
              else ["model", "status", "endpoint", "body", "note"])
        print("\nServed target and cost: tfyx costs -e <env> --since 10m --model <model>" if d["sent"]
              else "\nPreview only, nothing sent. Add --yes to make the real call.")

    emit(args, {"env": args.env, "sent": args.yes, "flagged": bool(rc), "rows": rows}, text, ISSUES)
    return rc
