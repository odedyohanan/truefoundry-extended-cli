"""tfyx: TrueFoundry actions the `tfy` CLI lacks. Exit: 0 ok, 1 flagged, 2 setup error.
Per-command details: AGENTS.md, or `tfyx <command> -h`."""
from __future__ import annotations

import argparse
import importlib
import sys

from . import config

# command -> (module in tfyx/commands/, one-line help)
COMMANDS = {
    "logins": ("logins", "saved logins per env (local, no network)"),
    "routing": ("routing", "live virtual models vs git"),
    "traffic": ("traffic", "gateway calls in the last N minutes"),
    "policies": ("policies", "gateway configs + guardrail rules vs git"),
    "guardrails": ("guardrails", "guardrails in live guardrail groups vs git"),
    "callers": ("callers", "who called a provider account, in the last N days"),
    "usage": ("usage", "every model one caller used"),
    "direct": ("direct", "callers using provider models by real name"),
    "resave": ("resave", "WRITE: re-send unchanged virtual models (needs --yes)"),
    "secret-group-delete": ("secret_group_delete", "WRITE: delete an unused secret group (needs --yes)"),
    "smoke": ("smoke", "one tiny real call per virtual model (costs tokens)"),
}


def main() -> None:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--env", "-e", required=True, help="env name from config")
    common.add_argument("--host", help="host override for --env")
    common.add_argument("--json", action="store_true", help="one-line JSON output")
    watch = argparse.ArgumentParser(add_help=False)
    watch.add_argument("--watch", "-w", action="append",
                       help="provider account to flag (repeatable; default: config watch:)")

    parser = argparse.ArgumentParser(prog="tfyx", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True, metavar="command")
    mods = {}
    for name, (mod, help_) in COMMANDS.items():
        mods[name] = importlib.import_module(f".commands.{mod}", __package__)
        parents = [] if name == "logins" else [common]
        if getattr(mods[name], "WATCH", False):
            parents.append(watch)
        mods[name].add(sub.add_parser(name, help=help_, description=help_, parents=parents))
    args = parser.parse_args()
    if hasattr(args, "watch"):
        args.watch = args.watch or list(config.CFG["watch"])
    sys.exit(mods[args.cmd].run(args))


if __name__ == "__main__":
    main()
