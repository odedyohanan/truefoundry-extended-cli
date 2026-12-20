"""WRITE. Delete a secret group by FQN. Refuses while any provider account references
tfy-secret://<fqn>:... Without --yes: preview only. Prints key names, never values."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .. import api
from ..auth import http_client
from ..out import emit


def add(p):
    p.add_argument("--fqn", required=True, help="secret group FQN, <tenant>:<group>")
    p.add_argument("--yes", action="store_true", help="really delete (default: preview)")


def run(args) -> int:
    http = http_client(args.env, args.host)
    data = {"env": args.env, "fqn": args.fqn}
    rc = _run(http, args, data)

    def text(d):
        if d["result"] == "not found":
            print(f"{d['fqn']}: not found (already deleted?)")
            return
        print(f"Secret group {d['fqn']} (id {d['id']}), keys: {', '.join(d['keys']) or '-'}")
        if d.get("used_by"):
            print(f"REFUSED: still referenced by provider account(s): {', '.join(d['used_by'])}")
        else:
            print(f"Not referenced by any provider account. {d['result']}")

    emit(args, data, text)
    return rc


def _run(http, args, data: dict) -> int:
    resp = http.request("api/svc/v1/secret-groups", method="GET", params={"fqn": args.fqn, "limit": 10})
    resp.raise_for_status()
    group = next((g for g in resp.json().get("data", []) if g.get("fqn") == args.fqn), None)
    if not group:
        data["result"] = "not found"
        return 0
    data["id"] = group["id"]
    data["keys"] = sorted(s.get("fqn", "").rsplit(":", 1)[-1] for s in group.get("associatedSecrets") or [])
    needle = f"tfy-secret://{args.fqn}:"
    data["used_by"] = [a["name"] for a in api.provider_accounts(http) if needle in json.dumps(a.get("manifest", {}))]
    if data["used_by"]:
        data["result"] = "refused"
        return 1
    if not args.yes:
        data["result"] = "Preview only. Add --yes to delete it."
        return 0
    resp = http.request(f"api/svc/v1/secret-groups/{group['id']}", method="DELETE")
    if resp.status_code >= 300:
        data["result"] = f"DELETE FAILED {resp.status_code} {resp.text[:300]}"
        return 1
    data["result"] = f"DELETED at {datetime.now(timezone.utc).isoformat(timespec='seconds')}"
    return 0
