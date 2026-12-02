"""Optional triage for LLM drafts: ask for the answer again and see whether the checkable claims agree.

This is the SelfCheckGPT idea from the course. It measures how stable the model is, not whether it is right: a model can
be confidently wrong and perfectly consistent. So a low score only sends an answer for a person to look at; it never
verifies one. Off by default because each sample is another model call. Turn it on with GUARD_SELFCHECK=<samples>.
"""
from __future__ import annotations

import re
from itertools import combinations

_NUM = re.compile(r"[$]?\d[\d,]*\.?\d*\s?(?:%|x|bps|billion|million|trillion|[KMBT])?", re.IGNORECASE)
_WORDS = re.compile(r"\b(?:bullish|bearish|cheap|expensive|overvalued|undervalued|uptrend|downtrend|not|leans?|neutral|"
                    r"risky|concentrated|breach\w*)\b", re.IGNORECASE)


def signature(text: str) -> frozenset[str]:
    """The claims in a draft that can be compared: its figures and its direction words."""
    nums = {re.sub(r"[\s,]", "", m.group(0)).lower() for m in _NUM.finditer(text) if any(c.isdigit() for c in m.group(0))}
    words = {m.group(0).lower() for m in _WORDS.finditer(text)}
    return frozenset(nums | words)


def consistency(samples: list[str]) -> float:
    """Mean pairwise Jaccard similarity of the samples' signatures: 1.0 = identical claims, 0.0 = no overlap."""
    sigs = [signature(s) for s in samples if s]
    if len(sigs) < 2:
        return 1.0
    scores = []
    for a, b in combinations(sigs, 2):
        union = a | b
        scores.append(len(a & b) / len(union) if union else 1.0)
    return sum(scores) / len(scores)
