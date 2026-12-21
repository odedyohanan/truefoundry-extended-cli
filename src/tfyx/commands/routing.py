"""Live virtual models vs git (routing type + targets); flags ones targeting a watched account."""
from __future__ import annotations

from collections import Counter

from .. import api, gitrepo
from ..auth import http_client
from ..out import emit, table

WATCH = True
CHECK = True
ISSUES = {"rows": lambda r: r["flags"]}


def add(p):
    pass


def run(args) -> int:
    http = http_client(args.env, args.host)
    accounts = api.provider_accounts(http)
    live = api.virtual_models(a["manifest"] for a in accounts)
    git = api.virtual_models(gitrepo.virtual_models(args.env).values())
    watch = tuple(f"{w}/" for w in args.watch)
    rows = []
    for key in sorted(live.keys() | git.keys()):
        lv, gv = live.get(key), git.get(key)
        flags = []
        if lv is None:
            flags.append("IN_GIT_NOT_LIVE")
        elif gv is None:
            flags.append("LIVE_NOT_IN_GIT")
        elif lv != gv:
            flags.append("DIFFERS_FROM_GIT")
        if lv and any(t[0].startswith(watch) for t in lv[1]):
            flags.append("TARGETS_WATCHED")
        rtype, targets = lv or gv
        row = {"model": key, "routing": rtype, "targets": [t[0] for t in targets], "flags": flags}
        if lv and gv and lv != gv:
            row["diff"] = diff(lv, gv)
        rows.append(row)
    flagged = sum(bool(r["flags"]) for r in rows)
    data = {
        "env": args.env,
        "providers": dict(sorted(Counter(a["provider"] for a in accounts).items())),
        "watched_present": {w: any(a["name"] == w for a in accounts) for w in args.watch},
        "live": len(live), "git": len(git), "rows": rows, "flagged": flagged,
    }

    def text(d):
        print(f"Provider accounts in {d['env']}: " + ", ".join(f"{p}={n}" for p, n in d["providers"].items()))
        for w, present in d["watched_present"].items():
            print(f"  watched account '{w}': {'PRESENT' if present else 'absent'}")
        print(f"\nVirtual models: live={d['live']} git={d['git']}")
        table(d["rows"], ["model", "routing", "targets", "flags", "diff"])
        print(f"\n{'OK: live matches git' if not flagged else f'FLAGGED: {flagged} virtual model(s)'}")

    emit(args, data, text, ISSUES)
    return 1 if flagged else 0


def diff(live: tuple, git: tuple) -> list[str]:
    """What differs between two norm_routing() tuples, e.g. 'a/m: priority live=1 git=2'."""
    out = [] if live[0] == git[0] else [f"type live={live[0]} git={git[0]}"]
    lt = {t: (p, fb) for t, p, fb in live[1]}
    gt = {t: (p, fb) for t, p, fb in git[1]}
    for t in sorted(lt.keys() | gt.keys()):
        if t not in gt:
            out.append(f"{t}: only live")
        elif t not in lt:
            out.append(f"{t}: only git")
        else:
            if lt[t][0] != gt[t][0]:
                out.append(f"{t}: priority live={lt[t][0]} git={gt[t][0]}")
            if lt[t][1] != gt[t][1]:
                out.append(f"{t}: fallback live={lt[t][1]} git={gt[t][1]}")
    return out
