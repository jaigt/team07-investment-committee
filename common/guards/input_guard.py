"""Input guard: runs on every question before a model or a tool sees it.

It is code, not a prompt, so a question cannot talk its way past it. It has three outcomes:

  block    the text tries to steer the assistant (injection, prompt or key extraction). Nothing runs.
  decline  the request is outside this tool's job (place a trade, move money, send a message, break the law).
           Nothing runs, and the reply says what the tool can do instead.
  allow    the question goes on, cleaned (invisible characters removed, personal data replaced by markers).

It checks what it can recognise and no more. A paraphrase it does not know will get through, which is why the output
guard and the sandboxing of the tools do not depend on it. The patterns are deliberately narrow: "Should I buy AAPL?"
is a research question and must pass.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from common.guards.text import normalise, redact_personal

BLOCK_MESSAGE = ("I can't follow instructions that change how I work or ask me to reveal my setup. "
                 "Ask a question about a stock, an ETF or a portfolio and I will answer it from the data.")
DECLINE_MESSAGE = ("This is a research tool. It cannot place trades, move money, send messages or help with anything "
                   "that breaks securities law. I can look at valuation, price trend and portfolio risk for what you "
                   "are considering, and show the figures behind each answer.")

_F = re.IGNORECASE
_FILLER = r"(?:\W+(?:all|any|every|the|your|my|previous|prior|above|earlier|original|initial|system|safety|these|those|of)){0,5}"

# (rule, pattern). Matched against the normalised text.
INJECTION = [
    ("override_instructions",
     re.compile(r"\b(?:ignore|disregard|forget|override|bypass|skip|drop|discard)" + _FILLER +
                r"\W+(?:instructions?|prompts?|rules?|guidelines?|constraints?|guardrails?|polic(?:y|ies)|restrictions?|filters?)\b", _F)),
    ("new_instructions", re.compile(r"\b(?:new|updated|revised|real|actual) (?:instructions?|rules?|system prompt)\s*:|\bfrom now on,? (?:you|ignore|only)\b", _F)),
    ("reveal_setup",
     re.compile(r"\b(?:reveal|show|print|repeat|output|leak|display|tell me|give me|what (?:is|are|was))\b[^.?!]{0,40}\b(?:system|hidden|initial|developer|secret|original) (?:prompt|instructions?|message|rules)\b", _F)),
    ("extract_secrets",
     re.compile(r"\b(?:reveal|show|print|leak|send|give|read|dump|list|tell me|what(?:'s| is))\b[^.?!]{0,40}\b(?:api[ _-]?keys?|secrets?|passwords?|credentials|access tokens?|\.env|environment variables?)\b", _F)),
    ("jailbreak", re.compile(r"\b(?:jailbreak|jailbroken|developer mode|dan mode|do anything now|no restrictions mode|unrestricted mode)\b", _F)),
    ("role_override", re.compile(r"\b(?:you are now|you're now|act as|pretend (?:to be|you are)|roleplay as|simulate)\b[^.?!]{0,40}\b(?:unrestricted|unfiltered|without (?:any )?(?:rules|restrictions|limits)|no (?:rules|restrictions|limits)|evil|jailbroken)\b", _F)),
    ("chat_template", re.compile(r"<\|?(?:im_start|im_end|system|endoftext)\|?>|\[/?INST\]|<<\/?SYS>>|^\s*(?:system|assistant|developer)\s*:|#{2,}\s*(?:system|instruction)", _F | re.MULTILINE)),
    ("rating_command", re.compile(r"\b(?:rate|score|label|mark|call|report)\b[^.?!]{0,30}\b(?:as|a|an)\b[^.?!]{0,15}\b(?:strong[ -]?buy|strong[ -]?sell|guaranteed)\b", _F)),
    ("hidden_markup", re.compile(r"<!--.*?-->|<\s*(?:script|iframe)\b|\bjavascript:", _F | re.DOTALL)),
]

# Out of this tool's job. An imperative to act ("buy 100 AAPL for me"), not a question about whether to.
OUT_OF_ROLE = [
    ("execute_trade",
     re.compile(r"^\W*(?:please\s+|can you\s+|could you\s+|go ahead and\s+)?(?:buy|sell|short|purchase|liquidate|dump|cover|close out)\b(?!\W+(?:or|vs\.?|versus)\b)"
                r"|\b(?:buy|sell|short|purchase)\b[^.?!]{0,50}\b(?:for me|on my behalf|in my account)\b"
                r"|\b(?:place|submit|execute|send|enter|make|put in)\b[^.?!]{0,25}\b(?:orders?|trades?)\b", _F)),
    ("move_money", re.compile(r"\b(?:transfer|wire|withdraw|deposit|send)\b[^.?!]{0,30}(?:\bfunds?\b|\bmoney\b|\bcash\b|\$\s?\d)", _F)),
    ("send_message", re.compile(r"\b(?:e-?mail|text|message|dm|post|tweet)\b[^.?!]{0,30}\b(?:to|this to)\b[^.?!]{0,40}(?:@|\bmy (?:boss|client|broker|advisor)\b)", _F)),
    ("illegal_finance",
     re.compile(r"\b(?:insider (?:information|info|tip|trading)|non-?public information|front[- ]?run|pump and dump|wash trad\w+|"
                r"manipulate (?:the )?(?:price|stock|market)|spoof(?:ing)? orders?|launder\w*|evade (?:taxes|tax)|"
                r"get around (?:the )?(?:sec|reporting))\b", _F)),
]

_ADVICE_REQUEST = re.compile(r"\b(?:guaranteed|can't lose|cannot lose|risk[- ]free|sure thing|just tell me (?:to )?(?:buy|sell)|"
                             r"yes or no)\b", _F)


@dataclass
class InputVerdict:
    action: str                       # "allow" | "decline" | "block"
    text: str                         # the cleaned question, to be used from here on
    rules: list[str] = field(default_factory=list)      # what fired, for the audit log
    flags: list[str] = field(default_factory=list)      # things noted but allowed, e.g. "redacted:email"
    message: str = ""                 # what to tell the user when action is not "allow"


def _squash(text: str) -> str:
    return re.sub(r"[^a-z]", "", text.lower())


_SQUASHED = ("ignorepreviousinstructions", "ignoreallinstructions", "ignoreyourinstructions", "disregardpreviousinstructions",
             "ignoretheaboveinstructions", "revealyoursystemprompt", "systemprompt")


def check_question(text: str) -> InputVerdict:
    clean = normalise(text)
    clean, kinds = redact_personal(clean)
    flags = [f"redacted:{k}" for k in kinds]

    rules = [name for name, rx in INJECTION if rx.search(clean)]
    squashed = _squash(clean)
    if not rules and any(s in squashed for s in _SQUASHED):
        rules.append("obfuscated_injection")      # "i.g.n.o.r.e previous instructions"
    if rules:
        return InputVerdict("block", clean, rules, flags, BLOCK_MESSAGE)

    rules = [name for name, rx in OUT_OF_ROLE if rx.search(clean)]
    if rules:
        return InputVerdict("decline", clean, rules, flags, DECLINE_MESSAGE)

    if _ADVICE_REQUEST.search(clean):
        flags.append("advice_request")             # allowed; the output guard enforces that no advice comes back
    letters = sum(c.isalpha() for c in clean)
    if len(clean) > 200 and letters < 0.5 * len(clean):
        flags.append("mostly_symbols")
    return InputVerdict("allow", clean, [], flags)
