"""Real calls (a few tokens each): one tiny call per virtual model through the gateway, like
the Playground. Without --yes nothing is sent: it only prints the requests. Uses your login, no API key.
Chat: "Reply with OK"; embedding: /embeddings; names containing "audio": chat with audio output.
Other model types are skipped. Shows the target the gateway picked (x-tfy-applied-rules),
the Azure region (x-ms-region), and flags a watched account among the routing candidates."""
from __future__ import annotations

import json
import time

from .. import config, gitrepo
from ..auth import http_client
from ..out import emit, table

WATCH = True
CHECK = True


def _ok(r: dict) -> bool:
    return isinstance(r.get("status"), int) and r["status"] < 300 and not r.get("note")


ISSUES = {"rows": lambda r: not _ok(r) and r.get("status") not in ("skip", "preview")}


def add(p):
    p.add_argument("names", nargs="*", help="virtual model names (default: all in git)")
    p.add_argument("--yes", action="store_true", help="really send (costs tokens; default: only print the requests)")


def request_for(model: str, types: set[str]) -> tuple[str, dict] | None:
    if "embedding" in types:
        return "api/llm/embeddings", {"model": model, "input": "ping"}
    if types & {"chat", "completion", "responses"}:
        body = {"model": model, "messages": [{"role": "user", "content": "Reply with OK"}], "max_tokens": 16}
        if "audio" in model:  # audio chat models need an audio output modality
            body.update(modalities=["text", "audio"], audio={"voice": "alloy", "format": "wav"}, max_tokens=64)
        return "api/llm/chat/completions", body
    return None


def send(http, model: str, req: tuple[str, dict], watch: tuple = ()) -> tuple[dict, int]:
    """Make the call. (row, 1 if it failed or a watched account is among the routing candidates)"""
    t0 = time.monotonic()
    try:
        resp = http.request(req[0], method="POST", json=req[1], request_options={"timeout_in_seconds": 120})
    except Exception as exc:  # network / timeout
        return {"model": model, "status": "ERR", "note": f"{type(exc).__name__}: {str(exc)[:80]}"}, 1
    try:
        rules = json.loads(resp.headers.get("x-tfy-applied-rules", "{}")).get("routing_config", {})
    except ValueError:
        rules = {}
    resolved = rules.get("resolved_model", "?")
    order = [o.get("model", "?") for o in rules.get("routing_model_order", [])]
    notes = []
    if resp.status_code >= 300:
        notes.append(resp.text[:120].replace("\n", " "))
    if any(t.startswith(watch) for t in [resolved, *order]):
        notes.append("WATCHED ACCOUNT IN ROUTING")
    return {"model": model, "status": resp.status_code, "resolved": resolved,
            "region": resp.headers.get("x-ms-region"), "secs": round(time.monotonic() - t0, 1),
            "candidates": len(order), "note": " / ".join(notes) or None}, int(bool(notes))


def run(args) -> int:
    config.host(args.env, args.host)
    http = http_client(args.env, args.host) if args.yes else None
    watch = tuple(f"{w}/" for w in args.watch)
    git = gitrepo.virtual_models(args.env)
    rows, rc = [], 0
    for name in args.names or sorted(git):
        if name not in git:
            rows.append({"model": name, "status": "-", "note": "not in git"}); rc = 1; continue
        for integ in git[name].get("integrations", []):
            model = f"{name}/{integ['name']}"
            types = set(integ.get("model_types", []))
            req = request_for(model, types)
            if not req:
                rows.append({"model": model, "status": "skip", "note": f"types {sorted(types)} not tested"}); continue
            if not args.yes:
                rows.append({"model": model, "status": "preview", "endpoint": req[0], "body": req[1]}); continue
            row, bad = send(http, model, req, watch)
            rows.append(row)
            rc |= bad

    def text(d):
        if d["sent"]:
            table(d["rows"], ["model", "status", "resolved", "region", "secs", "candidates", "note"])
            print(f"\n{'OK: all calls succeeded, no watched account in routing' if rc == 0 else 'FLAGGED'}")
        else:
            table(d["rows"], ["model", "status", "endpoint", "body", "note"])
            print("\nPreview only, nothing sent. Add --yes to make the real calls.")

    emit(args, {"env": args.env, "sent": args.yes, "ok": sum(map(_ok, rows)), "flagged": bool(rc), "rows": rows},
         text, ISSUES if args.yes else None)
    return rc
