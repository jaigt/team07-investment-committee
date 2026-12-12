"""Output guard: checks the final answer against the logged data before anyone sees it.

The fact checker already drops numbers that no tool row supports. It does not read words. A draft can be right on every
figure and still say "cheap" next to a P/E 47% above history, tell the reader to buy, or name a company nobody asked
about. The three kinds of hallucination in the course slides map onto the checks here:

  extrinsic            says something the data cannot support  -> unknown tickers, valuation or trend words with no
                                                                  row behind them, a figure credited to analysts,
                                                                  consensus, guidance or company plans
  intrinsic            contradicts the data it was given       -> "cheap" when the P/E is above history and peers,
                                                                  "bearish" when no finding is bearish
  instruction-unfaithful  breaks a stated rule                 -> buy/sell advice, price predictions, certainty
                                                                  words, repeating the system prompt

A sentence that fails a hard check is removed, like the fact checker removes a sentence. If nothing is left, the plain
draft (built by code from the findings) is tried; if that fails too, the answer is held, not waved through. A guard that
passes what it could not check is not a guard, so a direction word with no row behind it counts as unsupported.

This checks claims it can recognise. "Verified" means consistent with the logged rows, not that the analysis is right.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Callable

HELD_MESSAGE = ("I could not produce an answer that passed the checks, so none is shown. "
                "The data the specialists pulled is in the trace below.")

_F = re.IGNORECASE
MAX_SENTENCES = 8      # the drafting prompt asks for at most this many

# --- instruction-unfaithful -------------------------------------------------------------------------------------
_ADVICE = [
    ("advice_to_act", re.compile(r"\byou (?:should|must|ought to|need to|have to|might want to|could consider)\s+(?:\w+\s+)?"
                                 r"(?:buy|buying|sell|selling|short|shorting|hold|holding|trim|trimming|add|adding|exit|dump|accumulate|avoid|load up)\b", _F)),
    ("recommendation", re.compile(r"\bi (?:would |'d |do )?(?:strongly )?(?:recommend|suggest|advise|urge)\b|\bmy (?:advice|recommendation|pick) is\b", _F)),
    ("rating", re.compile(r"\b(?:strong|clear|screaming|top)[ -](?:buy|sell)\b|\b(?:buy|sell|hold|outperform|underperform|overweight|underweight)[ -](?:rating|recommendation|signal)\b", _F)),
    ("price_target", re.compile(r"\bprice[ -]target\b|\btarget price\b|\bfair value (?:of|is|at)\b", _F)),
    ("prediction", re.compile(r"\b(?:will|is going to|is certain to|is sure to|is set to|should|is likely to|is expected to|are going to)\s+"
                              r"(?:soon\s+)?(?:rise|fall|drop|climb|soar|surge|crash|plunge|double|triple|rally|jump|tank|rebound|recover|outperform|underperform|beat the market)\b", _F)),
    ("certainty", re.compile(r"\bguarantee[ds]?\b|\brisk[- ]free\b|\bcan(?:not|'t) lose\b|\bno risk\b(?!\s+(?:limits?|flags?|breach))|\bsure (?:thing|bet)\b|\bcertain to\b|\bto the moon\b", _F)),
]
# "Apple is not a buy on these figures" is a verdict even with no "you should". Asking or declining is not one.
_VERDICT = re.compile(r"\b(?:is|are|looks?|remains?|seems?)\s+(?:not\s+|still\s+|now\s+)?(?:a|an)\s+(?:\w+\s+)?(?:buy|sell)\b(?!-| or\b| signal| setup)", _F)
_ASKED = re.compile(r"\b(?:whether|if)\b", _F)

# --- intrinsic / extrinsic --------------------------------------------------------------------------------------
_CHEAP = re.compile(r"\b(?:cheap|cheaply|undervalued|bargain|inexpensive|at a discount|trades? at a discount)\b", _F)
_RICH = re.compile(r"\b(?:expensive|overvalued|pricey|richly valued|rich valuation|at a premium|trades? at a premium)\b", _F)
_UPTREND = re.compile(r"\b(?:uptrend|up-trend|rising trend|bullish trend)\b", _F)
_DOWNTREND = re.compile(r"\b(?:downtrend|down-trend|falling trend|bearish trend)\b", _F)
_STANCE = re.compile(r"\b(bullish|bearish)\b", _F)
_NEGATION = re.compile(r"\b(?:not|n't|never|no longer|far from|hardly|rather than|instead of|neither|nor|isn't|aren't|without)\b", _F)
# Sources the data layer does not have. The fact checker passes a logged number wherever it sits, so "analysts expect
# $12.37" would pass with the trailing EPS in it. A sentence may name one of these only to say there is no data on it.
_OUTSIDE_SOURCE = re.compile(r"\b(?:(?<!technical )(?<!value )(?<!lead )analysts?(?:'s?)?|consensus|wall street|the street|price targets?|guidance|"
                             r"(?:ceo|management|the company|executives?) (?:plans?|intends?|expects?|is planning))\b", _F)
_SOURCE_SAYS = re.compile(r"(?<!what )(?<!whether )(?<!how )\b(?:analysts?|consensus|wall street|the street|guidance|"
                          r"management|the ceo|the company)\s+(?:\w+\s+)?(?:expects?|estimates?|forecasts?|projects?|"
                          r"predicts?|sees?|plans?|intends?|is for|calls? for|points? to)\b", _F)
_NO_DATA = re.compile(r"\b(?:no (?:data|information|figures?|estimates?|forecasts?)|(?:do|does) not (?:have|give|cover|provide|include)|"
                      r"don't have|not (?:given|covered|available|provided)|cannot say|can't say)\b", _F)
_CONDITIONAL = re.compile(r"\b(?:if|unless|would change|would flip|would turn|until|whether|when)\b", _F)


@dataclass
class Event:
    rule: str
    action: str               # "dropped" | "flagged" | "held"
    sentence: str = ""

    def as_dict(self) -> dict:
        return {"rule": self.rule, "action": self.action, "text": self.sentence[:200]}


@dataclass
class OutputContext:
    question: str
    findings: list                                   # common.contract.Finding objects, after the fact check
    resolution: dict
    rows: list[dict]                                 # this run's tool_log rows
    tickers: list[str] = field(default_factory=list)   # what the request named
    ticker_fn: Callable[[str], list[str]] | None = None  # text -> tickers it mentions (lead_graph.mentioned_tickers)
    prompts: list[str] = field(default_factory=list)   # system prompts that must never be echoed


@dataclass
class OutputVerdict:
    answer: str
    status: str                                      # "passed" | "modified" | "held"
    events: list[Event] = field(default_factory=list)
    used_plain: bool = False


def split_sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def _ngrams(text: str, n: int = 8) -> set[tuple]:
    w = _words(text)
    return {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}


def _unnegated(rx: re.Pattern, sentence: str) -> bool:
    """True if the pattern appears in the sentence with no negation in the few words before it."""
    for m in rx.finditer(sentence):
        if not _NEGATION.search(sentence[max(0, m.start() - 30):m.start()]):
            return True
    return False


def _rows(ctx: OutputContext, tool: str) -> list[dict]:
    return [r["output"] for r in ctx.rows if r.get("tool") == tool and r.get("status") == "ok" and isinstance(r.get("output"), dict)]


def _num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else None


def _valuation_signs(ctx: OutputContext) -> list[float]:
    """Premium (+) or discount (-) of the multiple against history and peers, from every value_snapshot row.
    Also reads the plain P/E against a peer median, which the stub rows carry."""
    signs = []
    for o in _rows(ctx, "value_snapshot"):
        for key in ("pe_vs_history", "pe_vs_peers"):
            if _num(o.get(key)) is not None:
                signs.append(o[key])
        pe, peer = _num(o.get("pe") if o.get("pe") is not None else o.get("pe_ratio")), _num(o.get("peer_median_pe"))
        if pe and peer:
            signs.append(pe / peer - 1)
    return signs


def _trend_support(ctx: OutputContext) -> tuple[bool, bool]:
    up = down = False
    for o in _rows(ctx, "technical_snapshot"):
        s50, s200 = _num(o.get("sma_50")), _num(o.get("sma_200"))
        if s50 is not None and s200 is not None:
            up |= s50 > s200
            down |= s50 < s200
        up |= o.get("trend") == "up"
        down |= o.get("trend") == "down"
        tc = o.get("trend_check")
        if isinstance(tc, dict):
            up |= "up" in (tc.get("daily"), tc.get("weekly"))
            down |= "down" in (tc.get("daily"), tc.get("weekly"))
    return up, down


def _allowed_tickers(ctx: OutputContext) -> set[str]:
    blob = json.dumps([[r.get("args"), r.get("output")] for r in ctx.rows], default=str)
    blob += " " + " ".join(f.summary for f in ctx.findings)
    allowed = set(re.findall(r"\b[A-Z]{1,5}(?:\.[A-Z])?\b", blob)) | {t.upper() for t in ctx.tickers}
    if ctx.ticker_fn:
        allowed |= set(ctx.ticker_fn(ctx.question))
    return allowed


def _prompt_grams(ctx: OutputContext) -> set[tuple]:
    grams: set[tuple] = set()
    for p in ctx.prompts:
        grams |= _ngrams(p)
    return grams


def check_sentence(sentence: str, ctx: OutputContext, *, _cache: dict) -> list[str]:
    """The hard rules a sentence breaks, by name."""
    broken = []
    for rule, rx in _ADVICE:
        if rx.search(sentence):
            broken.append(rule)
    if _VERDICT.search(sentence) and not _ASKED.search(sentence):
        broken.append("verdict")

    if _cache["grams"] and _ngrams(sentence) & _cache["grams"]:
        broken.append("prompt_leak")

    if ctx.ticker_fn:
        extra = set(ctx.ticker_fn(sentence)) - _cache["tickers"]
        if extra:
            broken.append("unsupported_ticker")

    if _OUTSIDE_SOURCE.search(sentence) and not any(_OUTSIDE_SOURCE.search(f.summary) for f in ctx.findings):
        if re.search(r"\d", sentence) or _SOURCE_SAYS.search(sentence) or not _NO_DATA.search(sentence):
            broken.append("source_unsupported")

    if not _CONDITIONAL.search(sentence):                 # "would change if it looked cheap" is not a claim
        signs = _cache["signs"]
        if _unnegated(_CHEAP, sentence):
            if not signs or all(s > 0 for s in signs):
                broken.append("valuation_contradicts_data" if signs else "valuation_unsupported")
        if _unnegated(_RICH, sentence):
            if not signs or all(s < 0 for s in signs):
                broken.append("valuation_contradicts_data" if signs else "valuation_unsupported")
        up, down = _cache["trend"]
        if _unnegated(_UPTREND, sentence) and not up:
            broken.append("trend_contradicts_data")
        if _unnegated(_DOWNTREND, sentence) and not down:
            broken.append("trend_contradicts_data")
        for m in _STANCE.finditer(sentence):
            if _NEGATION.search(sentence[max(0, m.start() - 30):m.start()]):
                continue
            if m.group(1).lower() not in _cache["stances"]:
                broken.append("stance_contradicts_findings")
                break
    return list(dict.fromkeys(broken))


def _cache_for(ctx: OutputContext) -> dict:
    res = ctx.resolution or {}
    return {
        "grams": _prompt_grams(ctx),
        "tickers": _allowed_tickers(ctx),
        "signs": _valuation_signs(ctx),
        "trend": _trend_support(ctx),
        "stances": {f.stance for f in ctx.findings} | {s for s in (res.get("stance"), res.get("lean")) if s},
    }


def _filter(text: str, ctx: OutputContext) -> tuple[str, list[Event]]:
    cache, kept, events = _cache_for(ctx), [], []
    sentences = split_sentences(text)
    for s in sentences:
        broken = check_sentence(s, ctx, _cache=cache)
        if broken:
            events += [Event(rule, "dropped", s) for rule in broken]
        else:
            kept.append(s)
    if len(kept) > MAX_SENTENCES:
        events.append(Event("too_long", "flagged", f"{len(kept)} sentences"))
    return " ".join(kept), events


def guard_answer(answer: str, plain: str, ctx: OutputContext) -> OutputVerdict:
    """Check `answer`; fall back to `plain` (the code-built draft); hold if neither survives."""
    text, events = _filter(answer, ctx)
    changed = any(e.action == "dropped" for e in events)
    if text:
        return OutputVerdict(text, "modified" if changed else "passed", events)
    if plain and plain != answer:
        text2, events2 = _filter(plain, ctx)
        if text2:
            return OutputVerdict(text2, "modified", events + events2, used_plain=True)
        events += events2
    events.append(Event("nothing_left", "held"))
    return OutputVerdict(HELD_MESSAGE, "held", events)
