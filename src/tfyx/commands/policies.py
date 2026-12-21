"""Gateway configs behind the UI's Policies page, plus non-model provider accounts: flags
watched-account references. Compares live guardrail rules with the git rules file.
(GET .../gateway-guardrails-config returns empty; the UI reads .../instances, so
`tfy apply --dry-run` cannot diff guardrail rules.)"""
from __future__ import annotations

import json

from .. import api, config, gitrepo
from ..auth import http_client
from ..out import emit, table

WATCH = True
CHECK = True
ISSUES = {"configs": lambda c: c.get("flag"), "rules": lambda r: r["state"] != "same"}
CONFIGS = [
    "gateway-rate-limiting-config", "tenant-rate-limit-config/instances", "gateway-budget-config",
    "gateway-logging-config", "gateway-fallback-config", "gateway-load-balancing-config",
    "gateway-guardrails-config/instances", "gateway-data-access-config", "gateway-data-routing-config",
    "gateway-global-settings", "gateway-otel-config",
]
RULE_FIELDS = ["when", "llm_input_guardrails", "llm_output_guardrails",
               "mcp_tool_pre_invoke_guardrails", "mcp_tool_post_invoke_guardrails"]


def add(p):
    pass


def rule_diff(live: dict, git: dict, keys: list[str]) -> list[str]:
    """Per differing field: items only in live / only in git (lists), else both values."""
    def s(v):
        return v if isinstance(v, str) else json.dumps(v, sort_keys=True, separators=(",", ":"))
    out = []
    for k in keys:
        lv, gv = live.get(k), git.get(k)
        if isinstance(lv or [], list) and isinstance(gv or [], list):
            a, b = [s(x) for x in lv or []], [s(x) for x in gv or []]
            only_l, only_g = [x for x in a if x not in b], [x for x in b if x not in a]
            out.append(f"{k}: only live {only_l or '-'}; only git {only_g or '-'}" if only_l or only_g
                       else f"{k}: same items, different order")
        else:
            out.append(f"{k}: live={s(lv)} git={s(gv)}")
    return out


def _norm(rule: dict, key: str) -> str:
    return json.dumps(rule.get(key) or ([] if "guardrails" in key else None), sort_keys=True)


def run(args) -> int:
    http = http_client(args.env, args.host)
    watch = [w.lower() for w in args.watch]
    configs, rule_items = [], []
    for t in CONFIGS:
        resp = http.request(f"api/svc/v1/llm-gateway/config/{t}", method="GET")
        if resp.status_code == 404 or (resp.status_code < 300 and not resp.content.strip()):
            configs.append({"config": t, "state": "not set"})
            continue
        if resp.status_code >= 300:
            configs.append({"config": t, "state": f"HTTP {resp.status_code}", "flag": True})
            continue
        body = resp.json()
        refs = [w for w in watch if w in json.dumps(body).lower()]
        configs.append({"config": t, "state": f"{len(body)} item(s)" if isinstance(body, list) else "set",
                        "watched": refs, "flag": bool(refs)})
        if t == "gateway-guardrails-config/instances":
            rule_items = body
    accounts = []
    for a in api.provider_accounts(http):
        if a["provider"] == "virtual-model" or a["name"].lower() in watch:
            continue  # covered by `routing`
        refs = [w for w in watch if w in json.dumps(a.get("manifest", {})).lower()]
        if refs:
            accounts.append({"account": a["name"], "provider": a["provider"], "watched": refs})

    rules = []
    git_rules = gitrepo.guardrail_rules(args.env) if config.CFG["repo"].get("dir") else None
    if git_rules is not None:
        live_rules = {i["manifest"]["name"]: i["manifest"] for i in rule_items}
        for rid in sorted(live_rules.keys() | git_rules.keys()):
            lv, gv = live_rules.get(rid), git_rules.get(rid)
            if lv is None or gv is None:
                state = "IN_GIT_NOT_LIVE" if lv is None else "LIVE_NOT_IN_GIT"
            else:
                diff = [k for k in RULE_FIELDS if _norm(lv, k) != _norm(gv, k)]
                state = "same" if not diff else "DIFFERS: " + ",".join(diff)
                if diff:
                    rules.append({"rule": rid, "state": state, "diff": rule_diff(lv, gv, diff)})
                    continue
            rules.append({"rule": rid, "state": state})
    flagged = (sum(bool(c.get("flag")) for c in configs) + len(accounts)
               + sum(r["state"] != "same" for r in rules))
    data = {"env": args.env, "watch": args.watch, "configs_set": sum(c["state"] != "not set" for c in configs),
            "rules_same": sum(r["state"] == "same" for r in rules), "configs": configs, "accounts": accounts,
            "rules": rules if git_rules is not None else None, "flagged": flagged}

    def text(d):
        print(f"Gateway configs in {d['env']} (watching: {', '.join(d['watch']) or '-'})")
        table(d["configs"], ["config", "state", "watched"])
        if d["accounts"]:
            print("\nProvider accounts referencing a watched account:")
            table(d["accounts"], ["account", "provider", "watched"])
        if d["rules"] is not None:
            print("\nGuardrail rules: live vs git")
            table(d["rules"], ["rule", "state", "diff"])
        print(f"\n{'OK' if not flagged else f'FLAGGED: {flagged}'}")

    emit(args, data, text, ISSUES)
    return 1 if flagged else 0
