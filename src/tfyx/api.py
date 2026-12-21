"""TrueFoundry API helpers (the same endpoints the web UI uses)."""
from __future__ import annotations

import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta

VM_TYPE = "provider-account/virtual-model"
GR_GROUP_TYPE = "provider-account/guardrail-config-group"
VM_RULE = "virtual-model-routing"
# Trace API: max 200 spans a page, and a page is slower the longer its window
# (7 days ~40 s, 1 hour ~4 s). So windows are cut into slices fetched in parallel.
SLICE = timedelta(hours=1)
WORKERS = int(os.environ.get("TFYX_WORKERS", "8"))


def provider_accounts(http) -> list[dict]:
    out, offset = [], 0
    while True:
        resp = http.request(f"api/svc/v1/provider-accounts?offset={offset}&limit=100", method="GET")
        resp.raise_for_status()
        body = resp.json()
        out += body["data"]
        offset += len(body["data"])
        if not body["data"] or offset >= body.get("pagination", {}).get("total", offset):
            return out


def norm_routing(rc: dict | None) -> tuple:
    """(routing type, sorted ((target, priority, fallback_candidate), ...))"""
    rc = rc or {}
    targets = sorted((t.get("target"), t.get("priority"), bool(t.get("fallback_candidate")))
                     for t in rc.get("load_balance_targets", []))
    return (rc.get("type"), tuple(targets))


def virtual_models(manifests) -> dict[str, tuple]:
    """{'<account>/<integration>': norm_routing(...)} for virtual-model manifests."""
    return {f"{m['name']}/{i['name']}": norm_routing(i.get("routing_config"))
            for m in manifests if m.get("type") == VM_TYPE for i in m.get("integrations", [])}


def requested_model(attrs: dict) -> str | None:
    """The model name the caller asked for (virtual model or provider model)."""
    return attrs.get("tfy.model.requested_model_name") or attrs.get("tfy.loadbalance.requested_model")


def is_virtual(attrs: dict, vm_accounts: set[str]) -> bool:
    """Request went through a virtual model. Some such spans (e.g. failed attempts) lack
    tfy.loadbalance.* attributes, so the requested name is checked too."""
    if attrs.get("tfy.loadbalance.rule_id") == VM_RULE:
        return True
    req = requested_model(attrs)
    return bool(req) and req.split("/")[0] in vm_accounts


def caller(span: dict) -> str:
    s = span.get("createdBySubject") or {}
    return f"{s.get('subjectType', '?')}:{s.get('subjectSlug') or s.get('subjectId', '?')}"


def is_model_span(span: dict) -> bool:
    """Child span of one provider call ("Model: <account>/<model>"), not the request span."""
    return span.get("spanName", "").startswith("Model:")


def iso(t: datetime) -> str:
    return t.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _base(extra: dict | None = None) -> dict:
    return {"limit": 500, "dataRoutingDestination": "default", "includeInputAndOutput": False, **(extra or {})}


def _fetch_slice(http, body: dict, max_spans: int | None) -> tuple[list, bool]:
    body, spans = dict(body), []
    while True:
        for attempt in range(3):
            try:
                resp = http.request("api/svc/v1/spans/query", method="POST", json=body)
                resp.raise_for_status()
                break
            except Exception:  # noqa: BLE001
                if attempt == 2:
                    raise
        page = resp.json()
        spans += page.get("data", [])
        token = (page.get("pagination") or {}).get("nextPageToken")
        if not token:
            return spans, False
        if max_spans is not None and len(spans) >= max_spans:
            return spans, True
        body["pageToken"] = token


def fetch_spans(http, start: datetime, end: datetime, extra: dict | None = None,
                max_spans: int | None = None) -> tuple[list, bool]:
    """(spans in [start, end) matching `extra`, truncated?). Truncated = stopped at max_spans."""
    slice_len = min(SLICE, max(timedelta(minutes=5), (end - start) / WORKERS))
    slices, t = [], start
    while t < end:
        slices.append((t, min(t + slice_len, end)))
        t += slice_len
    results: list = [None] * len(slices)
    with ThreadPoolExecutor(max_workers=min(WORKERS, len(slices)) or 1) as pool:
        futures = {pool.submit(_fetch_slice, http, {**_base(extra), "startTime": iso(a), "endTime": iso(b)},
                               max_spans): i for i, (a, b) in enumerate(slices)}
        for done, fut in enumerate(as_completed(futures), 1):
            results[futures[fut]] = fut.result()
            if sys.stderr.isatty() and len(slices) >= 24 and (done % max(1, len(slices) // 10) == 0 or done == len(slices)):
                print(f"  ... {done}/{len(slices)} slices", file=sys.stderr)
    return merge(results, max_spans)


def merge(results: list[tuple[list, bool]], max_spans: int | None) -> tuple[list, bool]:
    """Join per-slice results in time order (not finish order), so a cut is deterministic."""
    spans = [s for got, _ in results for s in got]
    truncated = any(cut for _, cut in results)
    if max_spans is not None and len(spans) > max_spans:
        spans, truncated = spans[:max_spans], True
    return spans, truncated


def partial(truncated: bool, max_spans: int | None) -> dict:
    """Completeness fields for a result built from fetch_spans. `reason` is a stable code."""
    if not truncated:
        return {"complete": True}
    return {"complete": False, "reason": "max_spans_reached",
            "partial": f"stopped at --max-spans {max_spans}; counts are too low. Raise --max-spans or shorten --since"}


def fetch_parents(http, children: list, start: datetime, end: datetime) -> dict:
    """Parent spans by id: 100 ids a query, each query limited to the time its children cover."""
    def ts(span) -> datetime:
        try:
            return datetime.fromisoformat(span["timestamp"].replace("Z", "+00:00"))
        except (KeyError, ValueError):
            return start

    first: dict[str, datetime] = {}
    for c in children:
        if c.get("parentSpanId"):
            first[c["parentSpanId"]] = min(first.get(c["parentSpanId"], end), ts(c))
    ids = sorted(first, key=first.get)
    batches = [ids[i:i + 100] for i in range(0, len(ids), 100)]

    def one(batch):
        a = max(start, first[batch[0]] - timedelta(minutes=15))
        b = min(end, first[batch[-1]] + timedelta(minutes=15))
        return _fetch_slice(http, {**_base({"spanIds": batch}), "startTime": iso(a), "endTime": iso(b)}, None)[0]

    parents: dict = {}
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for spans in pool.map(one, batches):
            parents.update({s["spanId"]: s for s in spans})
    return parents
