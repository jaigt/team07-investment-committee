"""Who owns each part of an answer, and the two kinds of confidence reported with it.

Numbers and stance always belong to the model: the Python specialists and the conflict resolver. The LLM never
supplies a number, and its own read of the findings is kept as a second opinion, never acted on. Only the
wording can change hands: the LLM's draft is used when it survived the fact check, the plain draft otherwise.

`decide` and `statistical` are pure and never raise on odd input; the graph node around them records None and
moves on if anything unexpected happens.
"""
from __future__ import annotations

_FAILED_CHECK = "plain (llm draft failed the fact check)"


def decide(*, stance: str, assessment: dict | None, draft_source: str, answer: str, answer_plain: str | None,
           llm_dropped: int, plain_dropped: int, llm_kept: int | None = None, lean: str | None = None) -> dict:
    """Pick the wording. Returns {"answer", "draft_source", "ownership"}.

    answer: the fact-checked text of the draft that was written (the LLM's when draft_source is "llm").
    answer_plain: the fact-checked plain draft, when an LLM draft was written; otherwise None.
    llm_dropped / plain_dropped: sentences the fact checker removed from each draft.
    lean: on a show-both-sides answer the stance is neutral and the weighted vote may lean one way; an LLM read
    that matches the lean counts as agreeing.
    llm_kept: sentences of the LLM draft that survived. The LLM keeps the wording when it loses a sentence or two
    (they are removed and listed in `dropped`); it loses the wording when the checker removed at least as many
    sentences as it kept, and more than it removed from the plain draft.
    """
    llm_stance = assessment["stance"] if assessment else None
    if draft_source != "llm":
        wording = "model"
        why = ("the language model's call failed, so the standard wording is used"
               if draft_source.startswith("plain (llm failed")
               else "the standard wording is used, not the language model's")
    elif not answer.strip():
        wording, draft_source, answer = "model", _FAILED_CHECK, answer_plain or ""
        why = "the fact checker removed all of the language model's draft, so the standard wording is used"
    elif answer_plain and llm_dropped > plain_dropped and llm_kept is not None and llm_dropped >= llm_kept:
        wording, draft_source, answer = "model", _FAILED_CHECK, answer_plain
        why = "the fact checker removed most of the language model's draft, so the standard wording is used"
    else:
        wording = "llm"
        why = ("the language model wrote the wording and every number in it matched the tool log" if not llm_dropped
               else "the language model wrote the wording; the sentences the fact checker could not trace were removed")
    agrees = None if llm_stance is None else llm_stance == stance or (stance == "neutral" and llm_stance == lean)
    reason = why[0].upper() + why[1:]
    if agrees is False:
        reason += f"; the language model read the findings as {llm_stance}, but the stance comes from the fixed rules"
    return {"answer": answer, "draft_source": draft_source,
            "ownership": {"numbers": "model", "stance": "model", "wording": wording, "llm_stance": llm_stance,
                          "agrees": agrees, "reason": reason + "."}}


def statistical(rows: list[dict]) -> list[dict]:
    """Interval-style figures the specialists already logged this run, each with the id of its tool-log row.

    Read by key from the logged output, so a specialist that does not log one simply contributes nothing:
      typical_month_move: one standard deviation of a month's move, either way (a fraction)
      var_95 / var_95_usd: the loss a day is not expected to exceed 19 days in 20 (fraction and dollars)
    """
    out, seen = [], set()
    for row in rows:
        o = row.get("output")
        if row.get("status") != "ok" or not isinstance(o, dict):
            continue
        move, var = _number(o.get("typical_month_move")), _number(o.get("var_95"))
        if move is not None and ("move", o.get("ticker")) not in seen:
            seen.add(("move", o.get("ticker")))
            out.append({"measure": "typical_month_move", "value": move, "ticker": o.get("ticker"),
                        "basis": "one standard deviation, either way", "row": row.get("id")})
        if var is not None and "var" not in seen:
            seen.add("var")
            out.append({"measure": "var_95", "value": var, "usd": _number(o.get("var_95_usd")),
                        "portfolio": o.get("portfolio"), "basis": "95% of days lose less than this",
                        "row": row.get("id")})
    return out


def _number(x) -> float | None:
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) and x == x else None
