"""Output: compact JSON (--json) or a plain text table. Commands build data, then call emit()."""
from __future__ import annotations

import json


def emit(args, data: dict, text) -> None:
    """--json: one line of JSON. Else: text(data) prints the human view."""
    if getattr(args, "json", False):
        print(json.dumps(data, separators=(",", ":"), default=str))
    else:
        text(data)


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
