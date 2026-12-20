"""Output. Commands build one dict and call emit(); shaping flags are applied here, once:
--limit N (top N rows by calls), --fields a,b (row keys), --summary (lists -> counts).
--fields/--summary imply --json. Every JSON result has "complete" (false = partial data)."""
from __future__ import annotations

import json


def shape(data: dict, limit: int | None = None, fields: list[str] | None = None, summary: bool = False) -> dict:
    data = {"complete": True, **data}
    if limit is not None:
        omitted = {}
        for k, v in data.items():
            if _rows(v) and len(v) > limit:
                if "calls" in v[0]:
                    v = sorted(v, key=lambda r: -(r.get("calls") or 0))
                data[k], omitted[k] = v[:limit], len(v) - limit
        if omitted:
            data["omitted"] = omitted
    if fields:
        data = _pick(data, set(fields))
    if summary:
        data = {k: len(v) if isinstance(v, list) else v for k, v in data.items()}
    return data


def _rows(v) -> bool:
    return isinstance(v, list) and bool(v) and isinstance(v[0], dict)


def _pick(obj, keep: set):
    """Keep only `keep` keys in row dicts (nested row lists are kept and pruned too)."""
    if isinstance(obj, dict):
        return {k: _pick(v, keep) for k, v in obj.items()}
    if _rows(obj):
        return [{k: _pick(v, keep) for k, v in r.items() if k in keep or _rows(v)} for r in obj]
    return obj


def emit(args, data: dict, text) -> None:
    data = shape(data, getattr(args, "limit", None), getattr(args, "fields", None), getattr(args, "summary", False))
    if getattr(args, "json", False):
        print(json.dumps(data, separators=(",", ":"), default=str))
        return
    text(data)
    if not data["complete"]:
        print(f"\nPARTIAL: {data.get('partial')}")
    for k, n in (data.get("omitted") or {}).items():
        print(f"(--limit: {n} more {k} rows not shown)")


def table(rows: list[dict], cols: list[str], indent: str = "  ") -> None:
    """Left-aligned columns sized to their content. Empty list prints 'none'."""
    if not rows:
        print(indent + "none")
        return
    cells = [[_s(r.get(c)) for c in cols] for r in rows]
    width = [max(len(c), *(len(row[i]) for row in cells)) for i, c in enumerate(cols)]
    print(indent + "  ".join(c.ljust(w) for c, w in zip(cols, width)).rstrip())
    for row in cells:
        print(indent + "  ".join(v.ljust(w) for v, w in zip(row, width)).rstrip())


def _s(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, (list, tuple)):
        return ",".join(map(str, v)) or "-"
    if isinstance(v, bool):
        return "yes" if v else ""
    return str(v)
