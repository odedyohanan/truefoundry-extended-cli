"""Config: ~/.config/tfyx/config.yaml (or $TFYX_CONFIG). See config.example.yaml."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import yaml

PATH = Path(os.environ.get("TFYX_CONFIG", Path.home() / ".config/tfyx/config.yaml")).expanduser()
LAYOUT = {  # where each manifest kind lives under repo.dir; {env} is replaced
    "virtual_models": "{env}/ai-gateway/models/virtual-models",
    "provider_accounts": "{env}/ai-gateway/models",
    "guardrail_groups": "{env}/ai-gateway/guardrails",
    "guardrail_rules": "{env}/ai-gateway/controls/guardrails-config.yaml",
}


JSON = False  # set by cli: errors print as JSON on stdout


def fail(code: str, msg: str, fix: str = "") -> None:
    """Stop with exit 2. code is stable for agents; fix says what to do next."""
    if JSON:
        print(json.dumps({"complete": False, "error": {"code": code, "message": msg, "fix": fix}},
                         separators=(",", ":")))
    else:
        print(f"ERROR: {msg}" + (f"\nFIX: {fix}" if fix else ""), file=sys.stderr)
    sys.exit(2)


def load() -> dict:
    cfg = yaml.safe_load(PATH.read_text()) if PATH.exists() else {}
    cfg = cfg or {}
    cfg.setdefault("envs", {})
    cfg["envs"] = {k: str(v).rstrip("/") for k, v in cfg["envs"].items()}
    cfg.setdefault("watch", [])
    repo = cfg.setdefault("repo", {}) or {}
    cfg["repo"] = {**LAYOUT, **repo}
    # Behind a TLS-inspecting proxy: requests reads REQUESTS_CA_BUNDLE, httpx reads SSL_CERT_FILE.
    if cfg.get("ca_bundle"):
        ca = str(Path(cfg["ca_bundle"]).expanduser())
        os.environ.setdefault("REQUESTS_CA_BUNDLE", ca)
        os.environ.setdefault("SSL_CERT_FILE", ca)
    return cfg


CFG = load()


def host(env: str, override: str | None = None) -> str:
    h = (override or CFG["envs"].get(env, "")).rstrip("/")
    if not h:
        fail("no_host", f"no host for env '{env}'", f"add '{env}: <url>' under envs: in {PATH}, or pass --host")
    return h


def repo_path(kind: str, env: str) -> Path:
    """Path of a manifest folder/file in the git repo. Fails if repo.dir is not set."""
    base = CFG["repo"].get("dir")
    if not base:
        fail("no_repo", "this command compares with git, but repo.dir is not set", f"set repo.dir in {PATH}")
    return Path(base).expanduser() / CFG["repo"][kind].format(env=env)
