"""Login handling. Reuses `tfy login`, and keeps one saved login per env so --env
switches without a new login. Saved logins: 0600 files in a 0700 folder."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import config
from .config import fail

TFY_CREDENTIALS = Path.home() / ".truefoundry/credentials.json"
SAVED = Path.home() / ".truefoundry/tfyx-logins"


def current_login() -> dict:
    if not TFY_CREDENTIALS.exists():
        return {}
    data = json.loads(TFY_CREDENTIALS.read_text())
    data["host"] = data.get("host", "").rstrip("/")
    return data


def save(env: str, data: dict) -> None:
    SAVED.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(SAVED, 0o700)
    path = SAVED / f"{env}.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({k: data[k] for k in ("host", "access_token", "refresh_token") if data.get(k)}, f)
    os.chmod(path, 0o600)


def snapshot() -> None:
    """Keep a copy of the current `tfy login` under its env name (if its host is in config)."""
    data = current_login()
    env = next((e for e, h in config.CFG["envs"].items() if h == data.get("host")), None)
    if env and data.get("access_token"):
        save(env, data)


def http_client(env: str, host_override: str | None = None):
    """The SDK's authenticated httpx client for this env."""
    expected = config.host(env, host_override)
    snapshot()
    if current_login().get("host") != expected:
        # Give the saved login to the SDK as TFY_HOST/TFY_API_KEY; credentials.json stays untouched.
        path = SAVED / f"{env}.json"
        if not path.exists():
            fail("no_login", f"no saved login for {env}", f"user runs: tfy login --host {expected}")
        saved = json.loads(path.read_text())
        if saved.get("host") != expected:
            fail("no_login", f"saved login for {env} is for {saved.get('host')}", f"user runs: tfy login --host {expected}")
        from truefoundry.common.auth_service_client import AuthServiceClient
        from truefoundry.common.entities import Token

        token = Token(access_token=saved["access_token"], refresh_token=saved.get("refresh_token"))
        if token.is_going_to_be_expired(buffer_in_seconds=600):
            try:
                token = AuthServiceClient.from_tfy_host(tfy_host=expected).refresh_token(token, expected)
            except Exception:  # noqa: BLE001
                fail("login_expired", f"saved login for {env} has expired", f"user runs: tfy login --host {expected}")
            save(env, {"host": expected, "access_token": token.access_token, "refresh_token": token.refresh_token})
            print(f"(renewed the saved login for {env})", file=sys.stderr)
        os.environ["TFY_HOST"] = expected
        os.environ["TFY_API_KEY"] = token.access_token
    from truefoundry import client

    return client._client_wrapper.httpx_client
