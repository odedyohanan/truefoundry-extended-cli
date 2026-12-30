"""tfyx: TrueFoundry AI Gateway checks the `tfy` CLI lacks.
Agents: run `tfyx agent-guide` once (short), then use --json. Exit: 0 ok, 1 finding, 2 error."""
from __future__ import annotations

import argparse
import importlib
import re
import sys
from datetime import timedelta

from . import config

# command -> (module in tfyx/commands/, one-line help)
COMMANDS = {
    "agent-guide": ("guide", "print the agent guide (all commands, flags, JSON keys); alias: guide"),
    "logins": ("logins", "saved logins per env (local, no network)"),
    "routing": ("routing", "live virtual models vs git"),
    "traffic": ("traffic", "gateway calls in a time window, stale routing"),
    "policies": ("policies", "gateway configs + guardrail rules vs git"),
    "guardrails": ("guardrails", "guardrails in live guardrail groups vs git"),
    "callers": ("callers", "who called a provider account"),
    "usage": ("usage", "every model one caller used"),
    "costs": ("costs", "cost of each model call: served target, tokens, recorded vs list cost"),
    "prices": ("prices", "model prices, live vs git: metric, discount, effective price"),
    "catalog": ("catalog", "public price catalog: is public_cost available for a model (no -e)"),
    "direct": ("direct", "callers using provider models by real name"),
    "resave": ("resave", "WRITE: re-send unchanged virtual models (needs --yes)"),
    "secret-group-delete": ("secret_group_delete", "WRITE: delete an unused secret group (needs --yes)"),
    "smoke": ("smoke", "one tiny real call per virtual model (needs --yes; costs tokens)"),
    "smoke-model": ("smoke_model", "one tiny real call to a provider model (needs --yes; costs tokens)"),
}
UNITS = {"m": "minutes", "h": "hours", "d": "days"}


def duration(text: str) -> timedelta:
    """'30m', '2h', '1.5d' -> timedelta."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([mhd])", text.strip())
    if not m:
        raise argparse.ArgumentTypeError(f"bad duration '{text}': use a number + m/h/d, e.g. 30m, 2h, 7d")
    return timedelta(**{UNITS[m[2]]: float(m[1])})


class Parser(argparse.ArgumentParser):
    def error(self, message):
        config.fail("bad_args", f"{self.prog}: {message}", f"run: {self.prog} -h")


def main() -> None:
    argv = sys.argv[1:]
    config.JSON = any(a in argv for a in ("--json", "--summary", "--fields")) or any(
        a.startswith("--fields=") for a in argv)
    common = Parser(add_help=False)
    common.add_argument("--env", "-e", required=True, help="env name from config")
    common.add_argument("--host", help="host override for --env")
    shaping = Parser(add_help=False)
    shaping.add_argument("--json", action="store_true", help="one-line JSON output")
    shaping.add_argument("--summary", action="store_true", help="JSON; row lists replaced by their counts")
    shaping.add_argument("--fields", type=lambda s: [f for f in s.split(",") if f],
                         help="JSON; keep only these row keys, comma-separated")
    shaping.add_argument("--limit", type=int, help="at most N rows per list (top N by calls)")
    shaping.add_argument("--issues-only", action="store_true", help="only rows that need attention")
    watch = Parser(add_help=False)
    watch.add_argument("--watch", "-w", action="append",
                       help="provider account to flag (repeatable; default: config watch:)")

    parser = Parser(prog="tfyx", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True, metavar="command")
    mods = {}
    for name, (mod, help_) in COMMANDS.items():
        m = mods[name] = importlib.import_module(f".commands.{mod}", __package__)
        parents = [] if name in ("agent-guide", "logins", "catalog") else [common]
        if name != "agent-guide":
            parents.append(shaping)
        if getattr(m, "WATCH", False):
            parents.append(watch)
        aliases = ["guide"] if name == "agent-guide" else []
        p = sub.add_parser(name, help=help_, description=help_, parents=parents, aliases=aliases)
        for a in aliases:
            mods[a] = m
        if getattr(m, "CHECK", False):  # check commands show only issues unless --all
            p.add_argument("--all", "-a", "-v", action="store_true", help="also rows without issues")
        if getattr(m, "WINDOW", None):
            p.add_argument("--since", "-s", type=duration,
                           help=f"window back from now: 30m, 2h, 7d (default {m.WINDOW})")
            p.add_argument("--minutes", "-m", type=float, help=argparse.SUPPRESS)  # old flags, still accepted
            p.add_argument("--days", "-d", type=float, help=argparse.SUPPRESS)
        m.add(p)
    args = parser.parse_args()
    if hasattr(args, "json"):
        args.json = args.json or args.summary or bool(args.fields)
        args.issues_only = args.issues_only or (getattr(mods[args.cmd], "CHECK", False) and not args.all)
    if hasattr(args, "watch"):
        args.watch = args.watch or list(config.CFG["watch"])
    if getattr(mods[args.cmd], "WINDOW", None):
        args.window = (args.since or (args.minutes and timedelta(minutes=args.minutes))
                       or (args.days and timedelta(days=args.days)) or duration(mods[args.cmd].WINDOW))
    try:
        code = mods[args.cmd].run(args)
    except Exception as exc:  # API or network failure: one predictable error shape
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if status in (401, 403):
            config.fail("auth", f"HTTP {status} from TrueFoundry", "user runs: tfy login --host <host>; check access")
        config.fail("api_error", f"{type(exc).__name__}: {str(exc)[:200]}", "retry once; if it repeats, report it")
    sys.exit(code)


if __name__ == "__main__":
    main()
