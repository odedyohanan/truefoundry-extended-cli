"""WRITE. Re-send a virtual model's git manifest unchanged, like Edit > Save in the UI
(`tfy apply` skips unchanged resources). Refuses if live differs from git.
Without --yes: server-side dry run only."""
from __future__ import annotations

from datetime import datetime, timezone

from .. import api, gitrepo
from ..auth import http_client
from ..out import emit, table


def add(p):
    p.add_argument("names", nargs="+", help="virtual model names (= file names in the virtual-models folder)")
    p.add_argument("--yes", action="store_true", help="really re-send (default: dry run)")


def run(args) -> int:
    http = http_client(args.env, args.host)
    live = {a["name"]: a["manifest"] for a in api.provider_accounts(http)}
    rows, rc = [], 0
    for name in args.names:
        manifest = gitrepo.virtual_model(args.env, name)
        if name not in live:
            rows.append({"model": name, "result": "SKIPPED: not live"}); rc = 1; continue
        if api.virtual_models([manifest]) != api.virtual_models([live[name]]):
            rows.append({"model": name, "result": "SKIPPED: live differs from git"}); rc = 1; continue
        for dry in ([True] if not args.yes else [True, False]):
            resp = http.request("api/svc/v1/apply", method="PUT", json={"manifest": manifest, "dryRun": dry})
            step = "dry run" if dry else "apply"
            if resp.status_code >= 300:
                rows.append({"model": name, "result": f"{step} FAILED {resp.status_code} {resp.text[:300]}"})
                rc = 1
                break
            rows.append({"model": name, "result": f"{step} ok: {(resp.json() or {}).get('action', 'ok')}",
                         "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})

    def text(d):
        table(d["rows"], ["model", "result", "at"])
        if not d["applied"]:
            print("\nPreview only. Add --yes to re-send for real.")

    emit(args, {"env": args.env, "applied": args.yes, "rows": rows}, text)
    return rc
