"""Offline tests: no network, no login."""
import json
import subprocess
import sys
from types import SimpleNamespace

from tfyx import api, out
from tfyx.commands import guardrails, smoke

VM = {"type": api.VM_TYPE, "name": "vm", "integrations": [{"name": "m", "routing_config": {
    "type": "weight-based", "load_balance_targets": [{"target": "b/x", "priority": 1}, {"target": "a/x"}]}}]}


def test_virtual_models_sorts_targets():
    assert api.virtual_models([VM]) == {"vm/m": ("weight-based", (("a/x", None, False), ("b/x", 1, False)))}


def test_is_virtual_by_rule_or_name():
    assert api.is_virtual({"tfy.loadbalance.rule_id": api.VM_RULE}, set())
    assert api.is_virtual({"tfy.model.requested_model_name": "vm/m"}, {"vm"})
    assert not api.is_virtual({"tfy.model.requested_model_name": "openai/m"}, {"vm"})


def test_caller_format():
    assert api.caller({"createdBySubject": {"subjectType": "user", "subjectSlug": "a@b.c"}}) == "user:a@b.c"
    assert api.caller({}) == "?:?"


def test_guardrail_summary():
    s = guardrails.summary({"type": "x/y/content-safety", "config": {"severity_threshold": 4, "categories": ["b", "a"]}})
    assert s["type"] == "content-safety" and s["threshold"] == 4 and s["categories"] == "a,b"


def test_smoke_request_choice():
    assert smoke.request_for("vm/e", {"embedding"})[0] == "api/llm/embeddings"
    assert smoke.request_for("vm/c", {"chat"})[1]["max_tokens"] == 16
    assert "audio" in smoke.request_for("vm/gpt-audio", {"chat"})[1]
    assert smoke.request_for("vm/t", {"audio_transcription"}) is None


def test_emit_json_is_one_line(capsys):
    out.emit(SimpleNamespace(json=True), {"a": [1, 2]}, lambda d: print("text"))
    assert capsys.readouterr().out == '{"a":[1,2]}\n'


def test_table_none(capsys):
    out.table([], ["a"])
    assert capsys.readouterr().out.strip() == "none"


def test_help_lists_all_commands():
    res = subprocess.run([sys.executable, "-m", "tfyx.cli", "-h"], capture_output=True, text=True)
    assert res.returncode == 0
    from tfyx.cli import COMMANDS
    assert all(c in res.stdout for c in COMMANDS)


def test_unknown_env_exits_2(tmp_path, monkeypatch):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("envs: {}\n")
    res = subprocess.run([sys.executable, "-m", "tfyx.cli", "routing", "-e", "nope"], capture_output=True,
                         text=True, env={"TFYX_CONFIG": str(cfg), "PATH": "", "HOME": str(tmp_path)})
    assert res.returncode == 2 and "no host for env" in res.stderr


def test_logins_json_without_saved(tmp_path):
    cfg = tmp_path / "c.yaml"
    cfg.write_text("envs: {dev: https://x.example}\n")
    res = subprocess.run([sys.executable, "-m", "tfyx.cli", "logins", "--json"], capture_output=True,
                         text=True, env={"TFYX_CONFIG": str(cfg), "HOME": str(tmp_path)})
    assert res.returncode == 0
    assert json.loads(res.stdout)["envs"][0] == {"env": "dev", "host": "https://x.example", "saved": False,
                                                 "tfy_cli": False}
