import json

import pytest

import lead_graph
import llm_steps
from common import llm
from common.sqlite_log import SqliteToolLog
from specialists import STUBS


class FakeLLM:
    """Stands in for common.llm.complete: canned replies, records what it was sent."""
    def __init__(self, plan=None, answer=None):
        self.plan, self.answer, self.calls = plan, answer, []

    def __call__(self, system, user, *, json_mode=False, max_tokens=0):
        self.calls.append((system, user, json_mode))
        reply = self.plan if json_mode else self.answer
        if isinstance(reply, Exception):
            raise reply
        return reply if isinstance(reply, str) else json.dumps(reply)


@pytest.fixture
def ask(tmp_path, monkeypatch):
    log = SqliteToolLog(str(tmp_path / "t.db"))
    stubs = lead_graph.build_graph(STUBS)     # fixed mock numbers, no network
    def _ask(question, fake, **kw):
        monkeypatch.setattr(llm, "complete", fake)
        return lead_graph.run(question, log=log, graph=stubs, use_llm=True, **kw)
    return _ask


def test_available_needs_a_real_looking_key(monkeypatch):
    assert not llm.available()                                   # conftest removes the key
    monkeypatch.setenv("OPENAI_API_KEY", "your_openai_key_here")
    assert not llm.available()                                   # the .env.example placeholder
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert llm.available()
    monkeypatch.setenv("LLM_DISABLED", "1")
    assert not llm.available()


def test_complete_without_a_key_raises_and_makes_no_client(monkeypatch):
    monkeypatch.setattr(llm, "_get_client", lambda: pytest.fail("client must not be created"))
    with pytest.raises(llm.LLMError):
        llm.complete("s", "u")


def test_llm_plan_names_the_ticker_and_the_agents(ask):
    fake = FakeLLM(plan={"agents": ["value"], "tickers": ["COST"]}, answer="AAPL is not the subject here.")
    r = ask("Is Costco cheap?", fake)          # the keyword path finds no ticker in this question
    assert r["plan_source"] == "llm" and r["plan"] == ["value"]
    assert r["request"].tickers == ["COST"]
    assert "COST trades at 31.2x" in r["draft_plain"]
    assert fake.calls[0][1] == "<question>\nIs Costco cheap?\n</question>" and fake.calls[0][2] is True   # sent as data


def test_plan_drops_unknown_agents_and_bad_tickers(monkeypatch):
    monkeypatch.setattr(llm, "complete", FakeLLM(plan={
        "agents": ["value", "astrology", "value"], "tickers": ["cost", "not a ticker!", 7, "BRK.B"]}))
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert llm_steps.plan("q") == {"agents": ["value"], "tickers": ["COST", "BRK.B"]}


@pytest.mark.parametrize("bad", ["not json", "[1, 2]", {"agents": "value", "tickers": []}, llm.LLMError("timeout")])
def test_bad_plan_falls_back_to_keywords(ask, bad):
    r = ask("Is AAPL cheap?", FakeLLM(plan=bad, answer="AAPL trades at 31.2x earnings."))
    assert r["plan_source"].startswith("keyword (llm failed") and r["plan"] == ["value"]
    assert r["request"].tickers == ["AAPL"]


def test_llm_wording_is_used_and_sees_findings_and_conclusion(ask):
    fake = FakeLLM(plan={"agents": ["value", "technical"], "tickers": ["AAPL"]},
                   answer="AAPL looks pricey at 31.2x earnings against 27.8x for peers. The trend is up.")
    r = ask("Is AAPL cheap, and how is the trend?", fake)
    assert r["draft_source"] == "llm" and r["dropped"] == []
    assert r["answer"] == "AAPL looks pricey at 31.2x earnings against 27.8x for peers. The trend is up."
    sent = fake.calls[1][1]
    assert "<question>\nIs AAPL cheap, and how is the trend?\n</question>" in sent
    assert "value analyst (bearish): AAPL trades at 31.2x" in sent
    assert "Conclusion: The specialists disagree, so both views are shown." in sent


@pytest.mark.parametrize("question, agents", [
    ("Is AAPL cheap?", ["value"]),
    ("Is AAPL cheap, and is it overbought?", ["value", "technical"]),   # the stubs disagree here, see the test above
])
def test_no_conclusion_line_when_there_is_nothing_to_conclude(ask, question, agents):
    fake = FakeLLM(plan={"agents": agents, "tickers": ["AAPL"]}, answer="AAPL trades at 31.2x earnings.")
    ask(question, fake)
    sent = fake.calls[1][1]
    if len(agents) == 1:
        assert "Conclusion" not in sent and "do not disagree" not in sent
    else:
        assert "Conclusion: The specialists disagree" in sent


def test_a_number_the_llm_invents_is_dropped(ask):
    fake = FakeLLM(plan={"agents": ["value"], "tickers": ["AAPL"]},
                   answer="AAPL trades at 31.2x earnings. Analysts expect EPS of $9.15 next year.")
    r = ask("Is AAPL cheap, and what do analysts expect?", fake)
    assert r["dropped"] == ["$9.15"] and r["answer"] == "AAPL trades at 31.2x earnings."
    assert r["draft_source"] == "llm"


def test_llm_answer_with_nothing_traceable_falls_back_to_the_plain_draft(ask):
    fake = FakeLLM(plan={"agents": ["value"], "tickers": ["AAPL"]}, answer="AAPL is worth $412.50 a share.")
    r = ask("Is AAPL cheap?", fake)
    assert r["draft_source"] == "plain (llm draft failed the fact check)"
    assert r["answer"] == r["draft_plain"] and "31.2x" in r["answer"] and r["dropped"] == ["$412.50"]


def test_wording_failure_falls_back_to_the_plain_draft(ask):
    fake = FakeLLM(plan={"agents": ["value"], "tickers": ["AAPL"]}, answer=llm.LLMError("rate limit"))
    r = ask("Is AAPL cheap?", fake)
    assert r["draft_source"] == "plain (llm failed: rate limit)" and "31.2x" in r["answer"]


def test_llm_plan_with_no_agents_makes_no_data_pull_and_no_wording_call(ask):
    fake = FakeLLM(plan={"agents": [], "tickers": []}, answer="should not be used")
    r = ask("What is the weather today?", fake)     # "today" would match the keyword router
    assert r["plan"] == [] and r["log"] == [] and len(fake.calls) == 1
    assert "could not match" in r["answer"]


def test_without_a_key_nothing_calls_the_llm(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "complete", lambda *a, **k: pytest.fail("LLM must not be called"))
    r = lead_graph.run("Is AAPL cheap?", log=SqliteToolLog(str(tmp_path / "t.db")),
                       graph=lead_graph.build_graph(STUBS))
    assert (r["plan_source"], r["draft_source"]) == ("keyword", "plain")


def test_draft_prompt_tells_the_llm_not_to_repeat_a_premise_the_findings_contradict(ask):
    """Live case: 'Exxon looks cheap' was echoed as the opening line while the figures said XOM trades
    47% above its own median. The checker only traces numbers, so the prompt is where this is stopped."""
    fake = FakeLLM(plan={"agents": ["value", "technical"], "tickers": ["XOM"]},
                   answer="Exxon is not cheap on these figures. The trend is up.")
    ask("Exxon looks cheap but its trend is down. What is your view?", fake)
    system, user, _ = fake.calls[1]
    assert "Never repeat that view as your own" in system
    assert "if a finding says otherwise, open by saying plainly" in system
    assert "Exxon looks cheap but its trend is down." in user   # the premise reaches the model with the findings


def test_draft_prompt_keeps_a_hedged_conclusion_hedged_and_limits_price_words(ask):
    """Live Q45 rerun: 'leans bearish, not a verdict' came out as 'the view here is bearish', and 'cheap' was
    attached to quality checks. Both are wording, so the prompt is where they are held."""
    fake = FakeLLM(plan={"agents": ["value", "technical"], "tickers": ["XOM"]},
                   answer="The weighted vote leans bearish, but that is not a verdict.")
    ask("Exxon looks cheap but its trend is down. What is your view?", fake)
    system = fake.calls[1][0]
    assert "leans one way but is not a verdict" in system and "never state it as the view" in system
    assert "Do not carry a price word from the question" in system
