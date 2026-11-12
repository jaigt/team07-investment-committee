"""Tool-call log. One entry per data pull: {id, tool, args, output, ts}.
List-backed for now; same entry shape the SQLite layer will return."""
from __future__ import annotations
import json
from datetime import datetime, timezone


class ToolLog:
    def __init__(self):
        self.entries: list[dict] = []

    def record(self, tool: str, args: dict, output: dict) -> dict:
        entry = {"id": len(self.entries) + 1, "tool": tool, "args": args, "output": output,
                 "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
        self.entries.append(entry)
        return entry

    def save(self, path: str) -> None:
        with open(path, "w") as f:
            json.dump(self.entries, f, indent=2)
