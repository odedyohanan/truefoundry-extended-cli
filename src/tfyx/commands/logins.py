"""Saved logins per env and when each access token expires. Local only."""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone

from .. import auth, config
from ..out import emit, table


def add(p):
    p.add_argument("--json", action="store_true", help="one-line JSON output")


def _expiry(token: str) -> datetime:
    payload = token.split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    return datetime.fromtimestamp(claims.get("exp", 0), timezone.utc)


def run(args) -> int:
    auth.snapshot()
    current = auth.current_login().get("host")
    now = datetime.now(timezone.utc)
    rows = []
    for env, host in config.CFG["envs"].items():
        path = auth.SAVED / f"{env}.json"
        row = {"env": env, "host": host, "saved": path.exists(), "tfy_cli": host == current}
        if path.exists():
            exp = _expiry(json.loads(path.read_text())["access_token"])
            row.update(expires=f"{exp:%Y-%m-%d %H:%M}Z", hours_left=round((exp - now).total_seconds() / 3600, 1))
        rows.append(row)

    def text(d):
        table(d["envs"], ["env", "saved", "expires", "hours_left", "tfy_cli", "host"])
        print("\nNot saved or expired (refresh failed): run tfy login --host <host>")

    emit(args, {"envs": rows}, text)
    return 0
