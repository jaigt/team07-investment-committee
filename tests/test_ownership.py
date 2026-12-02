"""Who owns each part of an answer, and the statistical confidence read from the tool log. No network, no LLM."""
import pytest

import lead_graph
import ownership
from common.sqlite_log import SqliteToolLog
from ownership import decide, statistical
from specialists import STUBS

FAILED = "plain (llm draft failed the fact check)"


def pick(**kw):
    args = dict(stance="bearish", assessment=None, draft_source="llm", answer="LLM text.",
                answer_plain="Plain text.", llm_dropped=0, plain_dropped=0)
    return decide(**{**args, **kw})


def test_a_clean_llm_draft_keeps_the_llm_wording():
    r = pick()
    assert r["answer"] == "LLM text." and r["draft_source"] == "llm"
    assert r["ownership"]["wording"] == "llm" and r["ownership"]["numbers"] == r["ownership"]["stance"] == "model"
    assert r["ownership"]["llm_stance"] is None and r["ownership"]["agrees"] is None
    assert r["ownership"]["reason"].endswith(".")


def test_an_emptied_llm_draft_goes_to_the_plain_wording():
    r = pick(answer="", llm_dropped=2)
    assert (r["answer"], r["draft_source"], r["ownership"]["wording"]) == ("Plain text.", FAILED, "model")


def test_an_llm_draft_that_lost_most_of_its_sentences_goes_to_the_plain_wording():
    r = pick(llm_dropped=2, plain_dropped=0, llm_kept=1)
    assert (r["answer"], r["draft_source"], r["ownership"]["wording"]) == ("Plain text.", FAILED, "model")


def test_an_llm_draft_that_lost_one_sentence_of_several_keeps_the_llm_wording():
    r = pick(llm_dropped=1, plain_dropped=0, llm_kept=4)
    assert (r["answer"], r["draft_source"], r["ownership"]["wording"]) == ("LLM text.", "llm", "llm")
    assert "removed" in r["ownership"]["reason"]


def test_equal_drops_keep_the_llm_wording():
    assert pick(llm_dropped=1, plain_dropped=1)["ownership"]["wording"] == "llm"


@pytest.mark.parametrize("source", ["plain", "plain (llm failed: rate limit)"])
def test_plain_drafts_stay_plain_and_keep_their_source(source):
    r = pick(draft_source=source, answer="Plain text.", answer_plain=None)
    assert r["answer"] == "Plain text." and r["draft_source"] == source and r["ownership"]["wording"] == "model"


def test_agreement_and_disagreement_with_the_llm_read():
    agree = pick(assessment={"stance": "bearish", "confidence": "high", "reason": None})["ownership"]
    assert agree["agrees"] is True and agree["llm_stance"] == "bearish"
    split = pick(assessment={"stance": "bullish", "confidence": "low", "reason": None})["ownership"]
    assert split["agrees"] is False and split["stance"] == "model" and "bullish" in split["reason"]


def test_an_llm_read_that_matches_the_lean_of_a_both_sides_answer_agrees():
    read = {"stance": "bearish", "confidence": "medium", "reason": None}
    assert pick(stance="neutral", lean="bearish", assessment=read)["ownership"]["agrees"] is True
    assert pick(stance="neutral", lean=None, assessment=read)["ownership"]["agrees"] is False
    assert pick(stance="bullish", lean="bearish", assessment=read)["ownership"]["agrees"] is False


def test_statistical_reads_the_logged_figures_with_their_row_ids():
    rows = [
        {"id": 3, "status": "ok", "output": {"ticker": "AAPL", "typical_month_move": 0.083}},
        {"id": 4, "status": "ok", "output": {"portfolio": "demo", "var_95": 0.021, "var_95_usd": 1234.5}},
        {"id": 5, "status": "error", "output": {"typical_month_move": 0.5}},
        {"id": 6, "status": "ok", "output": None},
        {"id": 7, "status": "ok", "output": {"ticker": "AAPL", "typical_month_move": 0.09}},   # a repeat for the same ticker
    ]
    assert statistical(rows) == [
        {"measure": "typical_month_move", "value": 0.083, "ticker": "AAPL",
         "basis": "one standard deviation, either way", "row": 3},
        {"measure": "var_95", "value": 0.021, "usd": 1234.5, "portfolio": "demo",
         "basis": "95% of days lose less than this", "row": 4},
    ]


def test_statistical_tolerates_missing_and_odd_values():
    rows = [{"id": 1, "status": "ok", "output": {"typical_month_move": None, "var_95": "x"}},
            {"id": 2, "status": "ok", "output": [1, 2]}, {"id": 3, "status": "ok", "output": {"var_95": True}}]
    assert statistical(rows) == [] and statistical([]) == []


def test_a_failure_in_the_ownership_step_leaves_the_answer_alone(tmp_path, monkeypatch):
    def boom(**kw):
        raise RuntimeError("boom")
    monkeypatch.setattr(ownership, "decide", boom)
    r = lead_graph.run("Is AAPL cheap?", log=SqliteToolLog(str(tmp_path / "t.db")),
                       graph=lead_graph.build_graph(STUBS), use_llm=False)
    assert "31.2x" in r["answer"] and r["draft_source"] == "plain"
    assert r["ownership"] is None and r["confidence"] == {"llm": None, "statistical": []}
