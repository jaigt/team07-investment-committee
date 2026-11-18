"""What every specialist returns to the lead analyst.

A specialist is any callable `(Request, log) -> Finding`. It computes its
numbers in Python, records them with `log.record(..., run_id=req.run_id)`, and puts the returned
entry ids in `evidence` so the answer can be traced back to the data pull.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Literal

Stance = Literal["positive", "negative", "neutral"]
Horizon = Literal["short", "long"]


@dataclass
class Request:
    question: str
    run_id: str
    tickers: list[str] = field(default_factory=list)
    portfolio: str | None = None
    horizon: Horizon = "long"


@dataclass
class Finding:
    agent: str
    stance: Stance            # positive = supports buying/holding, negative = against
    confidence: float         # 0..1
    summary: str              # plain sentences; every number must be in a logged output
    evidence: list[int] = field(default_factory=list)   # tool-log entry ids
    blocking: bool = False    # risk manager only: a user limit is breached (conflict rule 1)
    would_change: str = ""    # what would flip this view (shown when agents stay split)

    def __post_init__(self):
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"confidence must be in [0, 1], got {self.confidence}")
        if self.stance not in ("positive", "negative", "neutral"):
            raise ValueError(f"unknown stance {self.stance!r}")


Specialist = Callable[[Request, object], Finding]
