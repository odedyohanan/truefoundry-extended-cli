"""Read manifests from the git repo (paths from config: repo.dir + layout)."""
from __future__ import annotations

import yaml

from .api import GR_GROUP_TYPE, VM_TYPE
from .config import fail, repo_path


def _docs(path):
    return [d for d in yaml.safe_load_all(path.read_text()) if d]


def manifests(kind: str, env: str) -> list[dict]:
    return [d for p in sorted(repo_path(kind, env).glob("*.yaml")) for d in _docs(p)]


def virtual_models(env: str) -> dict[str, dict]:
    return {m["name"]: m for m in manifests("virtual_models", env) if m.get("type") == VM_TYPE}


def virtual_model(env: str, name: str) -> dict:
    path = repo_path("virtual_models", env) / f"{name}.yaml"
    if not path.exists():
        fail("not_found", f"{name}: no file {path}", "use the virtual model name: the part before / in `tfyx routing -e <env> -a --fields model`")
    vm = [d for d in _docs(path) if d.get("type") == VM_TYPE and d.get("name") == name]
    if len(vm) != 1:
        fail("bad_manifest", f"{path.name}: expected one virtual-model document named {name}", "fix the file in git")
    return vm[0]


def provider_account(env: str, name: str) -> dict | None:
    path = repo_path("provider_accounts", env) / f"{name}.yaml"
    return next((d for d in _docs(path) if d.get("name") == name), None) if path.exists() else None


def guardrail_groups(env: str) -> dict[str, dict]:
    return {d["name"]: d for d in manifests("guardrail_groups", env) if d.get("type") == GR_GROUP_TYPE}


def guardrail_rules(env: str) -> dict[str, dict] | None:
    """{rule id: rule} from the guardrail rules file, or None if there is no such file."""
    path = repo_path("guardrail_rules", env)
    if not path.exists():
        return None
    return {r["id"]: r for r in (yaml.safe_load(path.read_text()) or {}).get("rules", [])}
