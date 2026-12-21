"""Every guardrail in the live guardrail groups (type, severity threshold, categories,
operation, enforcing) compared with git. `tfy` has no read command for this."""
from __future__ import annotations

from .. import api, gitrepo
from ..auth import http_client
from ..out import emit, table


CHECK = True


def _group_issues(g: dict):
    """A group with only its non-matching guardrails; None if live+git and all match."""
    bad = [r for r in g["guardrails"] if r["state"] != "same"]
    return {**g, "guardrails": bad} if bad or not (g["live"] and g["git"]) else None


ISSUES = {"groups": _group_issues}


def add(p):
    p.add_argument("--group", "-g", action="append", help="only these groups (repeatable)")


def summary(integration: dict) -> dict:
    cfg = integration.get("config") or {}
    return {
        "type": (integration.get("type") or "").rsplit("/", 1)[-1],
        "threshold": cfg.get("severity_threshold"),
        "categories": ",".join(sorted(cfg.get("categories") or [])) or "-",
        "operation": integration.get("operation"),
        "enforcing": integration.get("enforcing_strategy"),
        "resource": cfg.get("resource_name"),
    }


def run(args) -> int:
    http = http_client(args.env, args.host)
    live = {a["name"]: a for a in api.provider_accounts(http)
            if (a.get("manifest") or {}).get("type") == api.GR_GROUP_TYPE}
    git = gitrepo.guardrail_groups(args.env)
    names = [n for n in sorted(set(live) | set(git)) if not args.group or n in args.group]
    groups, diffs = [], 0
    for name in names:
        acct = live.get(name) or {}
        live_i = {i["name"]: summary(i) for i in (acct.get("manifest") or {}).get("integrations", [])}
        git_i = {i["name"]: summary(i) for i in (git.get(name) or {}).get("integrations", [])}
        rows = []
        for iname in sorted(set(live_i) | set(git_i)):
            lv, gv = live_i.get(iname), git_i.get(iname)
            if lv is None:
                state = "MISSING_LIVE"
            elif gv is None:
                state = "NOT_IN_GIT"
            elif lv != gv:
                state = "DIFF: " + "; ".join(f"{k} live={lv[k]} git={gv[k]}" for k in lv if lv[k] != gv[k])
            else:
                state = "same"
            diffs += state != "same" and name in git
            rows.append({"guardrail": iname, **(lv or gv), "state": state})
        groups.append({"group": name, "live": bool(acct), "git": name in git,
                       "updated": acct.get("updatedAt"), "guardrails": rows})
    same = sum(r["state"] == "same" for g in groups for r in g["guardrails"])
    data = {"env": args.env, "live": len(live), "git": len(git), "same": same, "diffs": diffs, "groups": groups}

    def text(d):
        print(f"Guardrail groups in {d['env']}: live={d['live']} git={d['git']}")
        for g in d["groups"]:
            where = "live+git" if g["live"] and g["git"] else ("live only" if g["live"] else "git only")
            print(f"\n{g['group']}  ({where}, updated {g['updated'] or '-'})")
            table(g["guardrails"], ["guardrail", "type", "threshold", "operation", "enforcing", "categories", "state"])
        print("\nOK: live matches git" if not diffs else f"\n{diffs} difference(s) from git")

    emit(args, data, text, ISSUES)
    return 1 if diffs else 0
