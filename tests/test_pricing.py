"""Offline tests for catalog, prices, costs and smoke-model. All names and numbers are examples."""
import json
import subprocess
import sys
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import pytest

from tfyx import api, out, pricing
from tfyx.commands import catalog, costs, prices, smoke, smoke_model


def cost(i, o, r, w, region="*", **extra):
    return {"input_cost_per_token": D(i), "output_cost_per_token": D(o), "cache_read_input_token_cost": D(r),
            "cache_creation_input_token_cost": D(w), "region": region, **extra}


SONNET = cost("2e-06", "1e-05", "1e-07", "2.5e-06")
OPUS = cost("4e-06", "2e-05", "2e-07", "5e-06")
CATALOG = [
    {"provider": "microsoft-foundry", "model": "claude-sonnet-5-5", "mode": "chat",
     "costs": [cost("2.2e-06", "1.1e-05", "1.1e-07", "2.75e-06", "datazone_us"), {**SONNET, "region": "global"}, SONNET]},
    {"provider": "microsoft-foundry", "model": "gpt-live-1", "costs": [{"input_cost_per_second": D("0.0008"), "region": "global"}]},
    {"provider": "anthropic", "model": "claude-opus-5-6", "mode": "chat", "costs": [OPUS]},
    {"provider": "openrouter", "model": "anthropic/claude-opus-5.6", "costs": [OPUS]},
]
IDX = pricing.index(CATALOG)
FULL = {"metric": "per_1000_tokens", "value": {"input": 0.004, "output": 0.02, "cache_read": 0.0002, "cache_write": 0.005}}
NET = {"metric": "per_1000_tokens", "value": {"input": 0.0032, "output": 0.016, "cache_read": 0.00016, "cache_write": 0.004}}


def account(discount=20, **models):
    """models: name -> cost block (or None)"""
    return {"type": "provider-account/microsoft-foundry", "name": "acc", "discount_percent": discount, "integrations": [
        {"type": "integration/model/microsoft-foundry", "name": n.replace("_", "-"), "model_id": n.replace("_", "-"),
         "deployment_type": "global", "model_types": ["chat"], **({"cost": c} if c else {})} for n, c in models.items()]}


LIVE = account(claude_sonnet_5_5={"metric": "public_cost"}, claude_opus_5_6=FULL)


def span(model, i, o, usd, read=0, write=0, sid="s", requested=None, **extra):
    m = "tfy.model.metric."
    return {"spanId": sid, "traceId": "t" + sid, "spanName": f"Model: {model}", "timestamp": f"2026-01-01T13:0{len(sid)}:00.000Z",
            "createdBySubject": {"subjectType": "user", "subjectSlug": "a@b.c"}, "spanAttributes": {
                "tfy.model.name": model, "tfy.loadbalance.requested_model": requested or model, "tfy.span_type": "Model",
                "http.response.status_code": 200, "tfy.model.provider_discount_percent": 20,
                m + "input_tokens": i, m + "output_tokens": o, m + "cost_in_usd": usd,
                m + "cache_read_input_tokens": read, m + "cache_creation_input_tokens": write, **extra}}


# --- numbers ---

def test_plain_has_no_exponent_or_float_noise():
    assert pricing.plain(D("0.00042400000000000006")) == "0.000424"
    assert pricing.plain(D("4E+2")) == "400" and pricing.plain(D("0.00")) == "0" and pricing.plain(None) is None


def test_calls_match_list_and_discount():
    live = pricing.models([LIVE])
    public = costs.call_row(span("acc/claude-sonnet-5-5", 44, 4, 0.0001024), live, IDX)
    assert (public["list_cost_usd"], public["discount_percent"], public["flags"]) == (D("0.000128"), D("20"), [])
    private = costs.call_row(span("acc/claude-opus-5-6", 86, 4, 0.000424), live, IDX)
    assert (private["list_cost_usd"], private["discount_percent"]) == (D("0.000424"), D("0"))
    assert private["flags"] == ["DISCOUNT_NOT_APPLIED"] and not private["discount_percent"].is_signed()


def test_cached_tokens_are_part_of_input():
    row = costs.call_row(span("acc/claude-sonnet-5-5", 14560, 133, 0.0028018400000000003, read=14183),
                         pricing.models([LIVE]), IDX)
    assert row["discount_percent"] == 20 and row["flags"] == []


@pytest.mark.parametrize("tokens,why", [
    ({"input": 300000, "output": 1}, "long-context tier"), ({"input": 9, "output": 1, "cache_write_1h": 5}, "1h cache write"),
    ({"input": 9, "output": 1, "image": 3}, "image tokens"), ({"input": None, "output": None}, "no tokens in trace"),
    ({"input": 5, "output": 1, "cache_read": 9}, "cached tokens exceed input")])
def test_list_cost_is_unknown_instead_of_guessed(tokens, why):
    price = pricing.from_catalog({**SONNET, "tiered_pricing": {"input": [{"from": 200000, "cost_per_token": D("1")}],
                                                             "pricing_mode": "cumulative"}})
    assert pricing.list_cost(price, tokens) == (None, why)


def test_missing_cache_price_is_unknown():
    price = pricing.from_catalog({"input_cost_per_token": D("1e-6"), "output_cost_per_token": D("1e-6")})
    assert pricing.list_cost(price, {"input": 9, "output": 1, "cache_read": 3}) == (None, "no price for cache_read")


# --- catalog ---

def test_catalog_public_cost_yes_no_and_other_providers():
    d = catalog.search(CATALOG, "claude-opus-5-6", "microsoft-foundry")
    assert d["public_cost"] is False and d["exact_providers"] == ["anthropic"] and d["rows"] == []
    d = catalog.search(CATALOG, "claude-sonnet-5-5", "microsoft-foundry")
    assert d["public_cost"] is True and d["rows"][0]["usd_per_1m"][1] == {
        "region": "global", "input": "2", "output": "10", "cache_read": "0.1", "cache_write": "2.5"}


def test_catalog_searches_all_providers_and_ignores_dot_dash():
    d = catalog.search(CATALOG, "claude-opus-5-6", None)
    assert d["public_cost"] is None and [r["provider"] for r in d["rows"]] == ["anthropic", "openrouter"]


def test_catalog_partial_name_is_not_available():
    assert catalog.search(CATALOG, "claude-sonnet", "microsoft-foundry")["public_cost"] is False


def test_catalog_region_choice():
    price = lambda region: pricing.catalog_price(IDX, "microsoft-foundry", "claude-sonnet-5-5", region)["per_m"]["input"]  # noqa: E731
    assert (price("datazone_us"), price("global"), price("standard"), price(None)) == (D("2.2"), 2, 2, 2)


def test_catalog_run_exit_codes(monkeypatch, capsys):
    monkeypatch.setattr(pricing, "fetch_catalog", lambda: CATALOG)

    def run(model, provider):
        return catalog.run(SimpleNamespace(model=model, provider=provider, limit=None, json=True))
    assert run("claude-sonnet-5-5", "microsoft-foundry") == 0 and run("claude-opus-5-6", "microsoft-foundry") == 1
    assert run("claude-opus", None) == 0 and run("nope", None) == 1
    capsys.readouterr()
    with pytest.raises(SystemExit) as e:
        run("x", "no-such-provider")
    assert e.value.code == 2


# --- prices ---

def rows(live, git, idx=IDX):
    lv, gv = pricing.models([live]), pricing.models([git])
    return {n: prices.check(n, lv.get(n), gv.get(n), idx) for n in lv.keys() | gv.keys()}


def test_prices_effective_and_discount_flag():
    r = rows(LIVE, LIVE)
    pub, priv = r["acc/claude-sonnet-5-5"], r["acc/claude-opus-5-6"]
    assert pub["flags"] == [] and pub["list"]["input"] == "2" and pub["effective"]["input"] == "1.6"
    assert priv["flags"] == ["DISCOUNT_NOT_APPLIED"] and priv["effective"] == priv["list"] and priv["list"]["output"] == "20"


def test_manual_price_that_includes_the_discount_is_ok():
    r = rows(account(claude_opus_5_6=NET), account(claude_opus_5_6=NET))["acc/claude-opus-5-6"]
    assert r["flags"] == [] and r["list"]["input"] == "4" and r["effective"]["input"] == "3.2" and "anthropic" in r["note"]
    live = pricing.models([account(claude_opus_5_6=NET)])
    row = costs.call_row(span("acc/claude-opus-5-6", 100, 10, 0.00048), live, IDX)
    assert row["discount_percent"] == 20 and row["list_source"] == "catalog:anthropic" and row["flags"] == []


def test_prices_drift():
    r = rows(LIVE, account(discount=10, claude_opus_5_6=NET, only_git=None))
    assert "LIVE_NOT_IN_GIT" in r["acc/claude-sonnet-5-5"]["flags"]
    assert r["acc/only-git"]["flags"] == ["IN_GIT_NOT_LIVE", "NO_PRICE"]
    d = r["acc/claude-opus-5-6"]["diff"]
    assert "input=4 " in d[0] and "input=3.2 " in d[0] and d[1] == "discount_percent: live=20 git=10"


def test_equal_prices_written_differently_do_not_differ():
    other = {"metric": "per_1000_tokens", "value": {**FULL["value"], "output": "0.0200"}}
    assert rows(account(claude_opus_5_6=FULL), account(claude_opus_5_6=other))["acc/claude-opus-5-6"].get("diff") is None


def test_prices_return_to_public_cost_when_catalog_has_the_model():
    idx = pricing.index([*CATALOG, {"provider": "microsoft-foundry", "model": "claude-opus-5-6", "costs": [OPUS]}])
    live = account(claude_opus_5_6=FULL)
    r = rows(live, live, idx)["acc/claude-opus-5-6"]
    assert "CAN_USE_PUBLIC_COST" in r["flags"] and r["catalog"]["input"] == "4"


def test_prices_no_price_and_not_in_catalog():
    live = account(gpt_live_1=None, unknown={"metric": "public_cost"})
    r = rows(live, live)
    assert r["acc/gpt-live-1"]["flags"] == ["NO_PRICE"]  # priced per second only: do not promise public_cost
    assert r["acc/gpt-live-1"]["catalog"] == {"other_units": ["input_cost_per_second"]}
    assert r["acc/unknown"]["flags"] == ["NOT_IN_CATALOG"]


def test_other_private_metrics_are_not_converted():
    live = account(tts={"metric": "per_million_characters", "value": {"input": 15}})
    r = rows(live, live)["acc/tts"]
    assert r["list"] is None and r["effective"] is None and r["other_units"] == ["per_million_characters"] and r["note"]


def test_models_skips_virtual_models_and_guardrails():
    vm = {"type": api.VM_TYPE, "name": "vm", "integrations": [{"type": "integration/model/virtual", "name": "m"}]}
    gr = {"type": api.GR_GROUP_TYPE, "name": "g", "integrations": [{"type": "integration/guardrail-config/x", "name": "r"}]}
    assert pricing.models([vm, gr, None]) == {}


def test_region_of_other_clouds_and_catalog_names():
    def acc(kind, account_region=None, **i):
        return {"type": f"provider-account/{kind}", "name": kind, "region": account_region, "integrations": [
            {"type": "integration/model/x", "name": "m", "model_id": "m", "cost": {"metric": "public_cost"}, **i}]}
    idx = pricing.index([
        {"provider": "aws-bedrock", "model": "m", "costs": [cost("1e-6", "1e-6", "0", "0", "us-east-1"),
                                                            cost("3e-6", "1e-6", "0", "0", "eu-west-1")]},
        {"provider": "azure-open-ai", "model": "m", "costs": [SONNET]}])

    def check(a):
        m, = pricing.models([a]).values()
        r = prices.check("x", m, None, idx, compare=False)
        return (r["list"] or {}).get("input"), r["flags"]
    assert check(acc("aws-bedrock", "us-east-1")) == ("1", [])
    assert check(acc("aws-bedrock", "us-east-1", region="eu-west-1")) == ("3", [])  # model region wins
    assert check(acc("aws-bedrock", "sa-east-1")) == (None, ["NO_REGION_PRICE"])
    assert check(acc("azure-openai")) == ("2", []) and check(acc("groq")) == (None, ["NOT_IN_CATALOG"])


def test_prices_without_a_git_repo(monkeypatch, capsys):
    monkeypatch.setattr(prices, "http_client", lambda *a: None)
    monkeypatch.setattr(api, "provider_accounts", lambda http: [{"manifest": LIVE}])
    monkeypatch.setattr(pricing, "fetch_catalog", lambda: CATALOG)
    monkeypatch.setitem(prices.config.CFG, "repo", {})
    prices.run(SimpleNamespace(env="e", host=None, model=None, json=True))
    d = json.loads(capsys.readouterr().out)
    assert d["git_compared"] is False and d["flags"] == {"DISCOUNT_NOT_APPLIED": 1}


# --- costs ---

def test_served_target_comes_from_the_trace():
    r = costs.call_row(span("other/m", 1, 1, 0.1, requested="vm/vm"), pricing.models([LIVE]), IDX)
    assert (r["requested"], r["served"], r["note"], r["list_cost_usd"]) == ("vm/vm", "other/m", "model is not live", None)


def test_cost_flags():
    live = pricing.models([LIVE])
    assert costs.call_row(span("acc/claude-sonnet-5-5", 44, 4, None), live, IDX)["flags"] == ["NO_COST"]
    assert costs.call_row(span("acc/claude-sonnet-5-5", 44, 4, 0.0002), live, IDX)["flags"] == ["COST_DIFFERS"]
    failed = span("acc/claude-sonnet-5-5", None, None, None, **{"http.response.status_code": 429})
    assert costs.call_row(failed, live, IDX)["flags"] == []


def test_model_filter_names():
    assert costs.names(["vm/vm"]) == ["vm", "vm/vm"] and costs.names(["vm"]) == ["vm", "vm/vm"]
    assert costs.names(["acc/m"]) == ["acc/m"]


def test_by_model_totals_skip_calls_without_list_cost():
    live = pricing.models([LIVE])
    calls = [costs.call_row(s, live, IDX) for s in (span("acc/claude-sonnet-5-5", 44, 4, 0.0001024),
                                                    span("acc/claude-sonnet-5-5", 44, 4, None))]
    g, = costs.by_model(calls)
    assert (g["calls"], g["compared_calls"], g["input"], g["discount_percent"]) == (2, 1, 88, 20)


def test_costs_run(monkeypatch, capsys):
    seen = []

    def fetch(http, start, end, extra, max_spans):
        seen.append(extra)
        return [span("acc/claude-sonnet-5-5", 44, 4, 0.0001024, sid="a"),
                span("acc/claude-opus-5-6", 86, 4, 0.000424, sid="bb")], len(seen) == 2
    monkeypatch.setattr(costs, "http_client", lambda *a: None)
    monkeypatch.setattr(api, "provider_accounts", lambda http: [{"manifest": LIVE}])
    monkeypatch.setattr(pricing, "fetch_catalog", lambda: CATALOG)
    monkeypatch.setattr(api, "fetch_spans", fetch)
    args = SimpleNamespace(env="e", host=None, window=timedelta(minutes=5), model=["acc/m"], caller=["a@b.c"],
                           by_model=False, max_spans=9, json=True, limit=None, issues_only=False)
    assert costs.run(args) == 1
    d = json.loads(capsys.readouterr().out)
    assert d["complete"] is False and d["reason"] == "max_spans_reached"  # second query was cut
    assert [r["served"] for r in d["rows"]] == ["acc/claude-opus-5-6", "acc/claude-sonnet-5-5"]  # deduplicated, newest first
    assert d["calls"] == 2 and d["cost_usd"] == "0.0005264" and d["rows"][1]["cost_usd"] == "0.0001024"
    assert all(q["createdBySubjectSlugs"] == ["a@b.c"] for q in seen)
    assert [q["filters"][1]["spanAttributeKey"] for q in seen] == ["tfy.loadbalance.requested_model", "tfy.model.name"]


# --- smoke-model ---

class Http:
    def __init__(self, status=200):
        self.calls, self.status = [], status

    def request(self, path, **kw):
        self.calls.append((path, kw))
        return SimpleNamespace(status_code=self.status, headers={"x-ms-region": "East US"}, text="bad\nrequest")


def smoke_run(monkeypatch, capsys, http, names, yes):
    vm = {"type": api.VM_TYPE, "name": "vm", "integrations": [{"name": "vm"}]}
    monkeypatch.setattr(smoke_model, "http_client", lambda *a: http)
    monkeypatch.setattr(api, "provider_accounts", lambda h: [{"manifest": LIVE}, {"manifest": vm}])
    code = smoke_model.run(SimpleNamespace(env="e", host=None, names=names, yes=yes, json=True))
    return code, json.loads(capsys.readouterr().out)


def test_smoke_model_without_yes_sends_nothing(monkeypatch, capsys):
    http = Http()
    code, d = smoke_run(monkeypatch, capsys, http, ["acc/claude-opus-5-6"], False)
    assert code == 0 and http.calls == [] and d["sent"] is False
    assert d["rows"][0]["status"] == "preview" and d["rows"][0]["body"]["model"] == "acc/claude-opus-5-6"


def test_smoke_model_with_yes_uses_the_same_request(monkeypatch, capsys):
    http = Http()
    code, d = smoke_run(monkeypatch, capsys, http, ["acc/claude-opus-5-6"], True)
    path, kw = http.calls[0]
    assert code == 0 and len(http.calls) == 1 and (path, kw["json"]) == smoke.request_for("acc/claude-opus-5-6", {"chat"})
    assert d["rows"][0]["status"] == 200 and d["rows"][0]["region"] == "East US"


def test_smoke_model_refuses_virtual_and_unknown(monkeypatch, capsys):
    http = Http()
    code, d = smoke_run(monkeypatch, capsys, http, ["vm/vm", "acc/none"], True)
    assert code == 1 and http.calls == [] and "tfyx smoke" in d["rows"][0]["note"]
    assert len(out.shape(d, issues=smoke_model.ISSUES)["rows"]) == 2


def test_send_reports_failure_and_watched_account():
    assert smoke.send(Http(400), "vm/m", ("p", {}))[0]["note"] == "bad request"
    http = Http()
    rules = {"routing_config": {"resolved_model": "acc/m", "routing_model_order": [{"model": "acc/m"}, {"model": "old/m"}]}}
    http.request = lambda *a, **k: SimpleNamespace(status_code=200, headers={"x-tfy-applied-rules": json.dumps(rules)}, text="")
    row, bad = smoke.send(http, "vm/m", ("p", {}), ("old/",))
    assert bad == 1 and row["resolved"] == "acc/m" and row["candidates"] == 2 and "WATCHED" in row["note"]
    assert smoke.send(http, "vm/m", ("p", {}))[1] == 0


def test_smoke_without_yes_sends_nothing(monkeypatch, capsys):
    http = Http()
    monkeypatch.setattr(smoke.config, "host", lambda *a: "https://x.example")
    monkeypatch.setattr(smoke, "http_client", lambda *a: (_ for _ in ()).throw(AssertionError("should not auth")))
    monkeypatch.setattr(smoke.gitrepo, "virtual_models", lambda env: {
        "vm": {"name": "vm", "integrations": [{"name": "vm", "model_types": ["chat"]}]}})
    args = SimpleNamespace(env="e", host=None, names=["vm"], watch=[], yes=False, json=True, issues_only=True)
    code = smoke.run(args)
    d = json.loads(capsys.readouterr().out)
    assert code == 0 and http.calls == [] and d["sent"] is False and d["ok"] == 0
    assert d["rows"][0]["status"] == "preview" and d["rows"][0]["body"]["model"] == "vm/vm"


def test_smoke_with_yes_sends_request(monkeypatch, capsys):
    http = Http()
    monkeypatch.setattr(smoke.config, "host", lambda *a: "https://x.example")
    monkeypatch.setattr(smoke, "http_client", lambda *a: http)
    monkeypatch.setattr(smoke.gitrepo, "virtual_models", lambda env: {
        "vm": {"name": "vm", "integrations": [{"name": "vm", "model_types": ["chat"]}]}})
    args = SimpleNamespace(env="e", host=None, names=["vm"], watch=[], yes=True, json=True, issues_only=False)
    code = smoke.run(args)
    d = json.loads(capsys.readouterr().out)
    assert code == 0 and len(http.calls) == 1 and d["sent"] is True and d["ok"] == 1
    assert d["rows"][0]["status"] == 200


# --- command line ---

def test_new_commands_parse(tmp_path):
    (tmp_path / "c.yaml").write_text("envs: {}\n")
    env = {"TFYX_CONFIG": str(tmp_path / "c.yaml"), "HOME": str(tmp_path)}
    for argv in (["prices", "--model", "x", "-a"], ["costs", "--since", "1h", "--model", "a/b", "-c", "u", "--by-model"],
                 ["smoke-model", "a/b"]):
        res = subprocess.run([sys.executable, "-m", "tfyx.cli", *argv, "-e", "nope", "--json"], capture_output=True,
                             text=True, env=env)
        assert res.returncode == 2 and json.loads(res.stdout)["error"]["code"] == "no_host", res.stdout + res.stderr
    guide = subprocess.run([sys.executable, "-m", "tfyx.cli", "agent-guide"], capture_output=True, text=True, env=env).stdout
    assert all(f"| {c} |" in guide for c in ("catalog", "prices", "costs", "smoke-model"))
