"""Offline tests: no network, no login."""
import json
import subprocess
import sys
from types import SimpleNamespace

from datetime import timedelta

import pytest

from tfyx import api, out
from tfyx.cli import duration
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
    assert capsys.readouterr().out == '{"complete":true,"a":[1,2]}\n'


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


ROWS = {"n": 3, "rows": [{"m": "a", "calls": 1, "x": 0}, {"m": "b", "calls": 5, "x": 0}, {"m": "c", "calls": 3, "x": 0}]}


def test_limit_keeps_top_by_calls_and_counts_omitted():
    d = out.shape(ROWS, limit=2)
    assert [r["m"] for r in d["rows"]] == ["b", "c"] and d["omitted"] == {"rows": 1} and d["complete"]


def test_fields_and_summary():
    assert out.shape(ROWS, fields=["m"])["rows"][0] == {"m": "a"}
    assert out.shape(ROWS, summary=True) == {"complete": True, "n": 3, "rows": 3}
    nested = {"groups": [{"group": "g", "x": 1, "guardrails": [{"guardrail": "r", "y": 2}]}]}
    assert out.shape(nested, fields=["group", "guardrail"]) == {
        "complete": True, "groups": [{"group": "g", "guardrails": [{"guardrail": "r"}]}]}


def test_partial_is_explicit():
    assert api.partial(False, 10) == {"complete": True}
    p = api.partial(True, 10)
    assert p["complete"] is False and "--max-spans" in p["partial"]


def test_duration():
    assert duration("90m") == timedelta(minutes=90) and duration("1.5d") == timedelta(days=1.5)
    with pytest.raises(Exception):
        duration("2 hours")


def _cli(tmp_path, *argv, cfg="envs: {}\n"):
    (tmp_path / "c.yaml").write_text(cfg)
    return subprocess.run([sys.executable, "-m", "tfyx.cli", *argv], capture_output=True, text=True,
                          env={"TFYX_CONFIG": str(tmp_path / "c.yaml"), "HOME": str(tmp_path)})


def test_json_errors(tmp_path):
    res = _cli(tmp_path, "routing", "-e", "nope", "--json")
    err = json.loads(res.stdout)["error"]
    assert res.returncode == 2 and err["code"] == "no_host" and err["fix"]
    res = _cli(tmp_path, "traffic", "-e", "x", "--since", "two", "--json")
    assert res.returncode == 2 and json.loads(res.stdout)["error"]["code"] == "bad_args"


def test_guide_prints_agents_md(tmp_path):
    res = _cli(tmp_path, "guide")
    assert res.returncode == 0 and "--since" in res.stdout
