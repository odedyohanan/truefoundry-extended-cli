"""Print the agent guide (AGENTS.md), bundled in the package so it works after install."""
from __future__ import annotations

from importlib import resources
from pathlib import Path


def add(p):
    pass


def text() -> str:
    bundled = resources.files("tfyx") / "AGENTS.md"
    if bundled.is_file():
        return bundled.read_text()
    return (Path(__file__).resolve().parents[3] / "AGENTS.md").read_text()  # source checkout


def run(args) -> int:
    print(text(), end="")
    return 0
