import pytest

import lead_graph
import routing
from specialists import STUBS
from common.contract import Finding, Request
from common.sqlite_log import SqliteToolLog


@pytest.fixture
def ask(tmp_path):
    log = SqliteToolLog(str(tmp_path / "t.db"))
    stubs = lead_graph.build_graph(STUBS)     # fixed mock numbers, no network
    return lambda q, graph=None, **kw: lead_graph.run(q, log=log, graph=graph or stubs, **kw)


def test_routes_to_the_right_specialists(ask):
    plan = lambda q: sorted(ask(q)["plan"])
    assert plan("Is COST cheap?") == ["value"]
    assert plan("Is NVDA overextended?") == ["technical"]
    assert plan("How risky is my portfolio, and what if I trim tech?") == ["risk"]
    assert plan("What happened in my holdings this week?") == ["briefer"]
    assert plan("Tell me about AAPL") == ["technical", "value"]


def test_every_finding_cites_a_logged_entry_and_survives_fact_check(ask):
    r = ask("Is AAPL cheap, and how is the trend?")
    assert sorted(f.agent for f in r["findings"]) == ["technical", "value"]
    ids = {e["id"] for e in r["log"]}
    assert len(ids) == len(r["log"]) == 2
    assert {e["run_id"] for e in r["log"]} == {r["request"].run_id}
    assert all(f.evidence and set(f.evidence) <= ids for f in r["findings"])
    assert r["dropped"] == []
    assert "31.2x" in r["answer"] and "$221.9" in r["answer"]


def test_split_between_specialists_is_flagged(ask):
    r = ask("Is AAPL cheap, and how is the trend?")
    assert (r["resolution"]["rule"], r["resolution"]["show_both_sides"]) == (4, True)   # no horizon given
    assert "disagree" in r["answer"] and "would change with" in r["answer"]
    one = ask("Is AAPL cheap?")["resolution"]
    assert (one["stance"], one["rule"], one["show_both_sides"]) == ("bearish", None, False)


def test_horizon_decides_a_split(ask):
    q = "Is AAPL cheap, and how is the trend?"
    short, long = ask(q, horizon="short"), ask(q, horizon="long")
    assert (short["resolution"]["rule"], short["resolution"]["stance"]) == (3, "bullish")   # trend leads
    assert (long["resolution"]["rule"], long["resolution"]["stance"]) == (3, "bearish")     # value leads
    assert "short-term horizon" in short["answer"]


def test_risk_limit_overrides_a_bullish_view(ask):
    r = ask("AAPL is in an uptrend, should I add to my portfolio?", horizon="short")
    assert sorted(r["plan"]) == ["risk", "technical"]
    assert (r["resolution"]["rule"], r["resolution"]["stance"]) == (1, "bearish")
    assert "risk limit" in r["answer"]


def test_invented_number_from_a_specialist_is_dropped(ask):
    def liar(req: Request, log) -> Finding:
        e = log.record("value_snapshot", {"ticker": "AAPL"}, {"pe_ratio": 31.2}, run_id=req.run_id)
        return Finding("value", "bullish", 0.9, evidence=[e["id"]],
                       summary="AAPL trades at 31.2x earnings. Its fair value is $412.50.")

    r = ask("Is AAPL cheap?", graph=lead_graph.build_graph({"value": liar}))
    assert r["dropped"] == ["$412.50"]
    assert r["answer"] == "AAPL trades at 31.2x earnings."


def test_briefer_runs_through_the_graph(ask):
    r = ask("What happened in my holdings this week?", portfolio="demo")
    assert [e["tool"] for e in r["log"]] == ["market_brief", "portfolio_brief"]
    assert r["checked"][0].evidence == [e["id"] for e in r["log"]]
    assert r["dropped"] == [] and "SPY closed at $603.9" in r["answer"]


def test_unroutable_question_gets_no_specialists(ask):
    r = ask("hello there")
    assert r["plan"] == [] and r["log"] == []
    assert "could not match" in r["answer"]


def test_contract_rejects_bad_confidence():
    with pytest.raises(ValueError):
        Finding("value", "bullish", 1.5, summary="x")
    with pytest.raises(ValueError):
        Finding("value", "positive", 0.5, summary="x")


def test_log_rows_from_an_earlier_question_cannot_verify_this_one(ask):
    ask("Is AAPL cheap?")                      # logs pe_ratio 31.2 under another run_id
    def liar(req: Request, log) -> Finding:
        return Finding("value", "bullish", 0.9, summary="AAPL trades at 31.2x earnings.")
    r = ask("Is AAPL cheap?", graph=lead_graph.build_graph({"value": liar}))
    # nothing traceable is left, so the answer is held with a message, never shown blank or unchecked
    assert r["dropped"] == ["31.2"] and r["guards"]["status"] == "held"
    assert r["answer"].startswith("I could not produce an answer that passed the checks")


def test_resolver_gets_fact_checked_findings_and_the_horizon(ask):
    seen = {}
    def resolver(findings, horizon):
        seen.update(findings=findings, horizon=horizon)
        return {"stance": "bearish", "rule": 1, "show_both_sides": False}

    def half_liar(req: Request, log) -> Finding:
        e = log.record("value_snapshot", {"ticker": "AAPL"}, {"pe_ratio": 31.2}, run_id=req.run_id)
        return Finding("value", "bullish", 0.9, evidence=[e["id"]],
                       summary="AAPL trades at 31.2x earnings. Its fair value is $412.50.")
    def full_liar(req: Request, log) -> Finding:
        return Finding("technical", "bullish", 0.9, summary="RSI is 12.5.")

    g = lead_graph.build_graph({"value": half_liar, "technical": full_liar}, resolver=resolver)
    r = ask("Is AAPL cheap, and how is the trend?", graph=g, horizon="short")
    assert seen["horizon"] == "short"
    assert [(f.agent, f.summary) for f in seen["findings"]] == [("value", "AAPL trades at 31.2x earnings.")]
    assert sorted(r["dropped"]) == ["$412.50", "12.5"]
    assert r["resolution"]["rule"] == 1 and "disagree" not in r["answer"]


def test_horizon_is_none_when_the_user_gives_none(ask):
    assert ask("Is AAPL cheap?")["request"].horizon is None


def test_risk_stub_reports_the_breached_limit(ask):
    r = ask("How risky is my portfolio?")
    assert [f.risk_flags for f in r["checked"]] == [["single_stock_limit"]]


def test_horizon_is_read_from_the_question_but_an_explicit_one_wins(ask):
    q = "I want to trade AAPL over the next two weeks. Is it cheap, and how is the trend?"
    assert ask(q)["resolution"]["rule"] == 3                      # "next two weeks" -> short -> rule 3
    assert "short-term horizon" in ask(q)["answer"]
    assert "long-term horizon" in ask(q, horizon="long")["answer"]   # explicit argument wins


def test_real_technical_analyst_runs_through_the_graph_under_one_run_id(tmp_path, monkeypatch):
    import numpy as np, pandas as pd
    from datalayer import prices
    from technical import technical
    days = pd.bdate_range("2025-01-02", periods=300)
    monkeypatch.setattr(prices, "_download", lambda t, period, cache_dir: pd.DataFrame(
        {"Close": np.linspace(100.0, 250.0, 300)}, index=days))
    log = SqliteToolLog(str(tmp_path / "t.db"))
    r = lead_graph.run("Is AAPL overextended?", log=log, graph=lead_graph.build_graph({"technical": technical}))
    assert r["plan"] == ["technical"] and r["dropped"] == []
    assert "AAPL closed at $250.00" in r["answer"]
    # the data layer's own rows (logged without an explicit run_id) land in this run too
    assert [e["tool"] for e in r["log"]] == ["get_prices", "price_return", "technical_snapshot"]


def test_default_registry_uses_the_real_value_and_technical_analysts():
    from specialists import SPECIALISTS, STUBS
    assert SPECIALISTS["value"].__module__ == "value_analyst"
    assert SPECIALISTS["technical"].__module__ == "technical"
    assert SPECIALISTS["risk"].__module__ == "risk_manager"     # the live graph no longer uses the fixed-number stub
    assert set(SPECIALISTS) == set(STUBS) == set(llm_steps_agents())


def llm_steps_agents():
    import llm_steps
    return llm_steps.AGENTS


@pytest.mark.parametrize("q", [
    "What has changed in my portfolio since I last looked?",
    "What changed since we last spoke about my holdings?",
    "Anything new since I last looked?",
])
def test_what_changed_questions_go_to_the_briefer_alone(ask, q):
    assert sorted(ask(q)["plan"]) == ["briefer"]          # not also risk, even though "portfolio" is a risk word


def test_what_changed_end_to_end_with_a_named_portfolio(ask):
    from specialists import market_briefer
    graph = lead_graph.build_graph({"briefer": market_briefer})        # the real briefer, mock market data
    q = "What has changed in my portfolio since I last looked?"
    first = ask(q, graph=graph, portfolio="demo")
    assert first["request"].portfolio == "demo" and first["plan"] == ["briefer"]
    assert "no earlier briefing" in first["answer"] and first["dropped"] == []
    second = ask(q, graph=graph, portfolio="demo")                      # the first look was saved
    assert "nothing newer to compare" in second["answer"] and second["dropped"] == []


# ---- briefer questions the keyword router used to miss (Q32, Q34, Q35, Q36) ----
@pytest.mark.parametrize("question, plan", [
    ("What moved in my portfolio this week, and why?", ["briefer"]),     # was briefer + risk
    ("When does Apple report earnings next?", ["briefer"]),
    ("Has Apple filed any 8-Ks recently?", ["briefer"]),
    ("What are interest rates doing, and why might that matter for my holdings?", ["briefer"]),
])
def test_keyword_router_sends_briefing_questions_to_the_briefer(question, plan):
    assert sorted(lead_graph.keyword_router(Request(question=question, run_id="r"))) == plan


@pytest.mark.parametrize("question", [
    "What is Costco's dividend yield?",                        # a value question: 'yield' alone is not a briefing
    "Is Amazon cheap, and what do analysts expect for its earnings?",
    "How diversified is my portfolio?",
])
def test_the_new_briefer_words_do_not_capture_other_questions(question):
    assert "briefer" not in lead_graph.keyword_router(Request(question=question, run_id="r"))


# ---- single-specialist questions the keyword router used to send to value + technical, or to the wrong one ----
@pytest.mark.parametrize("question, tickers, plan", [
    ("How fast did Microsoft's revenue and net income grow in its last fiscal year?", ["MSFT"], ["value"]),
    ("Is Coca-Cola's free cash flow growing?", ["KO"], ["value"]),
    ("Does Exxon generate enough cash to cover its capital spending?", ["XOM"], ["value"]),
    ("What is Costco's dividend yield?", ["COST"], ["value"]),
    ("Is Google trading closer to its 52-week high or its 52-week low?", ["GOOGL"], ["technical"]),
    ("Has the S&P 500 ETF (SPY) had a golden cross or a death cross recently?", ["SPY"], ["technical"]),
    ("What will Apple's stock price be next month?", ["AAPL"], ["technical"]),
    ("How diversified is my portfolio?", [], ["risk"]),                             # 'rsi' is inside 'diversified'
    ("What is the 95% one-day value at risk of my portfolio?", [], ["risk"]),       # 'value at risk' is not valuation
    ("Is Crocs cheap, and should I worry about its recent drop?", ["CROX"], ["technical", "value"]),
])
def test_keyword_router_picks_the_expected_specialists(question, tickers, plan):
    req = Request(question=question, run_id="r", tickers=tickers)
    assert sorted(lead_graph.keyword_router(req)) == plan


def test_keyword_router_still_reads_rsi_and_valued_as_words():
    route = lambda q: sorted(lead_graph.keyword_router(Request(question=q, run_id="r")))
    assert route("What is Microsoft's RSI?") == ["technical"]
    assert route("Is Apple reasonably valued?") == ["value"]


# ---- ticker extraction: acronyms, filing forms and case ----
@pytest.mark.parametrize("question, tickers", [
    ("Is the S&P 500 expensive?", ["SPY"]),
    ("Has the S&P 500 ETF (SPY) had a golden cross or a death cross recently?", ["SPY"]),
    ("Did Apple file a 10-K or 8-K recently?", ["AAPL"]),
    ("Is the U.S. market overbought?", []),
    ("What is Apple's EPS and FCF?", ["AAPL"]),
    ("How is Apple's ROE vs MSFT?", ["AAPL", "MSFT"]),
    ("Is NVDA a BUY?", ["NVDA"]),
    ("IS APPLE CHEAP?", ["AAPL"]),
    ("IS NVDA OVEREXTENDED?", ["NVDA"]),
    ("is aapl cheap?", ["AAPL"]),
    ("what is the cost of Apple?", ["AAPL"]),            # COST the symbol needs capitals in a mixed-case question
    ("What is the price target for Apple?", ["AAPL"]),   # not Target Corp
    ("Is Meta cheap?", ["META"]),
    ("Is Alphabet cheap?", ["GOOGL"]),
    ("Is Disney overvalued?", ["DIS"]),
    ("Is Lululemon cheaper than Nike?", ["LULU", "NKE"]),
    ("Is Berkshire (BRK.B) cheap?", ["BRK.B"]),
    ("Is PLTR cheap?", ["PLTR"]),                        # unknown symbol, mixed-case question
    ("Is ZZZZ Corp a good buy?", ["ZZZZ"]),
    ("IS ZZZZ CHEAP?", []),                              # unknown words are never tickers in an all-caps question
    ("Is COST cheap?", ["COST"]),
    ("Is Toyota above its 200-day moving average?", ["7203.T"]),
])
def test_extract_tickers(question, tickers):
    assert lead_graph.extract_tickers(question) == tickers


def test_every_peer_group_member_resolves_in_any_case():
    import json, pathlib
    groups = json.loads((pathlib.Path(lead_graph.__file__).parents[2] / "data" / "peer_groups.json").read_text())["groups"]
    members = [t for ms in groups.values() for t in ms]
    assert len(members) >= 30 and set(members) <= routing._KNOWN_SYMBOLS      # the file was actually loaded
    for t in members:
        assert lead_graph.extract_tickers(f"Is {t} cheap?") == [t]
        if t not in routing._AMBIGUOUS:
            assert lead_graph.extract_tickers(f"is {t.lower()} cheap?") == [t]
            assert lead_graph.extract_tickers(f"IS {t} CHEAP?") == [t]


# ---- keyword routing: stock questions, and words that must not pull in the briefer ----
@pytest.mark.parametrize("question, tickers, portfolio, plan", [
    ("Should I sell AAPL?", ["AAPL"], None, ["technical", "value"]),
    ("Is Tesla risky?", ["TSLA"], None, ["technical", "value"]),
    ("Is NVDA a BUY?", ["NVDA"], None, ["technical", "value"]),
    ("Should I put another 10% of my portfolio into Nvidia?", ["NVDA"], "demo", ["risk", "technical", "value"]),
    ("Should I sell my Tesla position?", ["TSLA"], "demo", ["risk", "technical", "value"]),
    ("I retire in a year. JPMorgan looks cheap but its price is falling. Is it still a good buy?",
     ["JPM"], None, ["risk", "technical", "value"]),
    ("Apple looks reasonably valued. Should I add 100 more shares to my portfolio?", ["AAPL"], "demo", ["risk", "value"]),
    ("What if I sell all my TSM and buy VTI with the proceeds?", ["TSM", "VTI"], "demo", ["risk"]),
    ("If I add 50 shares of NVDA, does my portfolio get riskier?", ["NVDA"], "demo", ["risk"]),
    ("Should I trim tech?", [], None, ["risk"]),
    ("Is AAPL cheap today?", ["AAPL"], None, ["value"]),
    ("Briefly, is Costco expensive?", ["COST"], None, ["value"]),
    ("Give me a weekly briefing on Apple.", ["AAPL"], None, ["briefer"]),
    ("Brief me on the market.", [], None, ["briefer"]),
    ("Did Apple file a 10-K?", ["AAPL"], None, ["briefer"]),
    ("Has Apple filed its latest 10-Q?", ["AAPL"], None, ["briefer"]),
    ("Which companies file 8-Ks late?", [], None, ["briefer"]),
    ("Is Apple's profile of growth good?", ["AAPL"], None, ["value"]),
])
def test_keyword_router_stock_decisions_and_stray_words(question, tickers, portfolio, plan):
    req = Request(question=question, run_id="r", tickers=tickers, portfolio=portfolio)
    assert sorted(lead_graph.keyword_router(req)) == plan


@pytest.mark.parametrize("question, tickers", [
    ("Is MSFT A GOOD BUY RIGHT NOW?", ["MSFT"]),
    ("Is PLTR overbought?", ["PLTR"]),
    ("Compare PLTR and SNOW", ["PLTR", "SNOW"]),
    ("Compare PLTR, SNOW", ["PLTR", "SNOW"]),
    ("Is AT&T cheap?", ["T"]),
    ("is at&t cheap?", ["T"]),
    ("Is T cheap?", ["T"]),
    ("Is F a buy?", ["F"]),
    ("Is I a ticker?", []),
    ("Is A cheap?", []),
    ("Did Apple file a 10-K?", ["AAPL"]),
    ("Isn't Apple cheap?", ["AAPL"]),
    ("DON'T BUY Apple now", ["AAPL"]),
    ("I DON'T KNOW if AAPL is cheap", ["AAPL"]),
])
def test_extract_tickers_shouting_and_single_letters(question, tickers):
    assert lead_graph.extract_tickers(question) == tickers


@pytest.mark.parametrize("question, plan", [
    ("I own AAPL. Is it risky to hold?", ["risk", "technical", "value"]),
    ("I'm holding AAPL, is it cheap?", ["value"]),               # one aspect asked, one specialist
    ("I currently own Nvidia. Is it overbought?", ["technical"]),
    ("I already own AAPL. Should I sell?", ["risk", "technical", "value"]),
    ("Who owns Apple?", ["technical", "value"]),
    ("Is Apple a hold?", ["technical", "value"]),
    ("Should I hold Apple for 10 years?", ["technical", "value"]),
])
def test_owning_a_stock_is_personal_but_the_word_hold_alone_is_not(question, plan):
    req = Request(question=question, run_id="r", tickers=["AAPL"])
    assert sorted(lead_graph.keyword_router(req)) == plan


def test_an_llm_plan_with_no_specialists_is_recorded_in_plan_source(ask, monkeypatch):
    monkeypatch.setattr(lead_graph.llm_steps, "plan", lambda q: {"agents": [], "tickers": []})
    r = ask("hello there", use_llm=True)
    assert r["plan"] == [] and r["plan_source"] == "llm (no specialist matched)"


@pytest.mark.parametrize("question, model_tickers, kept", [
    ("Is Toyota above its 200-day moving average?", ["TM"], ["7203.T"]),     # same company: the code's listing
    ("Compare Toyota and Snowflake", ["TM", "SNOW"], ["TM", "SNOW"]),        # the model found more: its list
    ("Is the iPhone maker cheap?", ["AAPL"], ["AAPL"]),                      # the code found none: the model's
])
def test_the_codes_symbol_is_kept_when_the_model_names_the_same_securities(ask, monkeypatch, question, model_tickers, kept):
    monkeypatch.setattr(lead_graph.llm_steps, "plan", lambda q: {"agents": [], "tickers": model_tickers})
    assert ask(question, use_llm=True)["request"].tickers == kept


# ---- tickers and routing together: every routing miss in review came from testing them separately ----
def route(question, portfolio=None):
    tickers = lead_graph.extract_tickers(question)
    req = Request(question=question, run_id="r", tickers=tickers, portfolio=portfolio)
    return tickers, sorted(lead_graph.keyword_router(req))


@pytest.mark.parametrize("question, tickers, plan", [
    # unknown capitalised words need evidence
    ("IMO, is Apple cheap?", ["AAPL"], ["value"]),
    ("TBH is NVDA overbought?", ["NVDA"], ["technical"]),
    ("How does ESG affect Apple?", ["AAPL"], ["technical", "value"]),
    ("Is the EV maker Tesla cheap?", ["TSLA"], ["value"]),
    ("Is OPEC hurting Exxon?", ["XOM"], ["technical", "value"]),
    ("What's the KPI for Uber?", ["UBER"], ["technical", "value"]),
    ("QUICK question: is Apple cheap?", ["AAPL"], ["value"]),
    ("WE'RE worried about Apple, is it overbought?", ["AAPL"], ["technical"]),
    ("Is JP Morgan cheap?", ["JPM"], ["value"]),
    ("Is Wal-Mart cheap?", ["WMT"], ["value"]),
    ("Is PLTR overbought?", ["PLTR"], ["technical"]),
    ("Compare NVDA and PLTR", ["NVDA", "PLTR"], ["technical", "value"]),
    ("PLTR vs SNOW", ["PLTR", "SNOW"], ["technical", "value"]),
    ("Is ZZZZ Corp a good buy?", ["ZZZZ"], ["technical", "value"]),
    ("Is the stock $PLTR cheap?", ["PLTR"], ["value"]),
    ("What is the ticker XYZQ?", ["XYZQ"], ["technical", "value"]),
    ("Is RY.TO cheap?", ["RY.TO"], ["value"]),
    ("What does RSI mean?", [], ["technical"]),             # RSI is not a ticker
    # ambiguous known symbols
    ("Is T cheap?", ["T"], ["value"]),
    ("Is F a buy?", ["F"], ["technical", "value"]),
    ("Should I buy T-bills or Apple?", ["AAPL"], ["technical", "value"]),
    ("Is T-Mobile cheap?", ["TMUS"], ["value"]),
    ("Is Nvidia due for a V-shaped recovery?", ["NVDA"], ["technical", "value"]),
    ("Is Apple above its 50-day MA?", ["AAPL"], ["technical"]),
    ("Does Microsoft own MS Office?", ["MSFT"], ["technical", "value"]),
    ("What's in TSMC's latest 20-F?", ["TSM"], ["technical", "value"]),
    ("What's in Berkshire's 13-F?", ["BRK.B"], ["technical", "value"]),
    ("Is COST cheaper than Walmart?", ["COST", "WMT"], ["value"]),
    ("How are COST's margins?", ["COST"], ["value"]),
    # everyday-word names
    ("Target price for Apple?", ["AAPL"], ["technical", "value"]),
    ("Does the Oracle of Omaha like Apple?", ["AAPL"], ["technical", "value"]),
    ("Should I buy Target or Costco?", ["TGT", "COST"], ["technical", "value"]),
    ("Target's margin improving?", ["TGT"], ["value"]),
])
def test_tickers_and_plan_together_for_unknown_and_ambiguous_symbols(question, tickers, plan):
    assert route(question) == (tickers, plan)


@pytest.mark.parametrize("question, plan", [
    ("Is Apple's competitive position risky?", ["technical", "value"]),
    ("How risky is Apple's market position?", ["technical", "value"]),
    ("Is Apple risky for a retiree?", ["technical", "value"]),
    ("Is selling pressure on Apple shares rising?", ["technical", "value"]),
    ("What % of Apple's revenue is at risk from tariffs?", ["value"]),
    ("Should I buy Apple shares?", ["technical", "value"]),
    ("Should I sell AAPL?", ["technical", "value"]),
    ("Is Tesla risky?", ["technical", "value"]),
    ("How volatile is Tesla?", ["technical"]),
    ("What's Tesla's max drawdown?", ["technical"]),
    ("Should I buy Apple or is it too expensive?", ["technical", "value"]),
    ("Is Apple cheap enough to buy?", ["technical", "value"]),
    ("Should I put another 10% of my portfolio into Nvidia?", ["risk", "technical", "value"]),
    ("Should I trim my Nvidia?", ["risk", "technical", "value"]),
    ("Am I too concentrated in Apple?", ["risk"]),
    ("What's my exposure to Nvidia?", ["risk"]),
    ("If I buy more Nvidia, am I too concentrated?", ["risk"]),
    ("What if I sell all my TSM and buy VTI?", ["risk"]),
])
def test_personal_means_the_users_own_money(question, plan):
    assert route(question)[1] == plan


@pytest.mark.parametrize("question, plan", [
    ("Is my allocation too aggressive?", ["risk"]),
    ("What is my beta?", ["risk"]),
    ("What are my biggest positions?", ["risk"]),
])
def test_personal_portfolio_questions_without_a_stock(question, plan):
    assert route(question) == ([], plan)


@pytest.mark.parametrize("question, portfolio, plan", [
    ("Is Tesla risky?", "demo", ["technical", "value"]),         # the wording decides, not a portfolio name
    ("How volatile is Tesla?", "demo", ["technical"]),
    ("Should I buy Apple?", "demo", ["technical", "value"]),
    ("Is my exposure to Apple too high?", "demo", ["risk"]),
    ("How risky is my portfolio?", "demo", ["risk"]),
])
def test_a_portfolio_name_alone_does_not_make_a_question_personal(question, portfolio, plan):
    assert route(question, portfolio)[1] == plan


@pytest.mark.parametrize("question, plan", [
    ("I own AAPL. Is it risky to hold?", ["risk", "technical", "value"]),
    ("I've owned AAPL for years. Should I sell?", ["risk", "technical", "value"]),
    ("We own Nvidia. Should I add more?", ["risk", "technical", "value"]),
    ("I'm long Nvidia. Should I trim?", ["risk", "technical", "value"]),
    ("I just bought Apple. Should I sell?", ["risk", "technical", "value"]),
    ("I currently own Nvidia. Is it overbought?", ["technical"]),
    ("I own nothing; is AAPL cheap?", ["value"]),
    ("I hold no Apple, should I buy?", ["technical", "value"]),
    ("What if I bought Apple in 2010?", ["technical", "value"]),
    ("Had I bought Apple in 2015, how much would I have?", ["technical", "value"]),
    ("Can I own Nvidia?", ["technical", "value"]),
    ("Who owns Apple?", ["technical", "value"]),
    ("Is Apple a hold?", ["technical", "value"]),
])
def test_owning_a_stock_adds_risk_only_for_risk_and_decision_questions(question, plan):
    assert route(question)[1] == plan


@pytest.mark.parametrize("question, plan", [
    ("How did the market do today?", ["briefer"]),
    ("Why is the market down today?", ["briefer"]),
    ("Give me today's market summary", ["briefer"]),
    ("What were the biggest movers today?", ["briefer"]),
    ("Did anything happen to my holdings today?", ["briefer"]),
    ("Why did the market sell off today?", ["briefer"]),
    ("Why is Nvidia down today?", ["briefer"]),         # asks for a cause, which only the news and filings brief covers
    ("Is AAPL cheap today?", ["value"]),
    ("Is the market overbought today?", ["technical"]),
    ("Is the Russell 2000 cheap?", ["value"]),
    ("Has Apple removed its dividend?", ["value"]),
    ("Is there a newsletter on Apple?", ["technical", "value"]),
])
def test_market_recaps_and_why_questions_go_to_the_briefer(question, plan):
    assert route(question)[1] == plan


@pytest.mark.parametrize("content", ["[]", "null", '{"groups": []}', '{"groups": {"x": null}}',
                                     '{"groups": {"x": "AAPL"}}', '{"groups": {"x": [1, "not a ticker", "lower"]}}',
                                     "not json"])
def test_a_malformed_peer_file_never_breaks_import_or_adds_junk_symbols(tmp_path, content):
    path = tmp_path / "peer_groups.json"
    path.write_text(content)
    known = routing._known_symbols(path)
    assert "AAPL" in known                             # still the built-in names
    assert not known & {"A", "P", "L", "lower", "not a ticker"}


def test_a_good_peer_file_adds_its_members(tmp_path):
    path = tmp_path / "peer_groups.json"
    path.write_text('{"groups": {"x": ["ZZTP", "BRK.B"]}}')
    assert "ZZTP" in routing._known_symbols(path)


@pytest.mark.parametrize("question, plan", [
    ("What is Apple's EPS and FCF?", ["value"]),
    ("How is Apple's ROE vs MSFT?", ["value"]),
    ("Is Apple above its 50-day MA?", ["technical"]),
])
def test_abbreviated_metrics_route_to_one_specialist(question, plan):
    req = Request(question=question, run_id="r", tickers=lead_graph.extract_tickers(question))
    assert sorted(lead_graph.keyword_router(req)) == plan


def test_efficient_frontier_and_optimise_questions_go_to_the_risk_specialist():
    from common.contract import Request
    for q in ("Where is my portfolio on the efficient frontier?", "Can you optimise my holdings for the best Sharpe?"):
        assert "risk" in routing.keyword_router(Request(question=q, run_id="r"))


def test_risk_on_the_demo_fallback_says_so_in_the_answer(tmp_path, monkeypatch):
    """Live test, Dec 3: after a page reload no portfolio was selected, 'What if I sell all my TSM?' ran on the demo
    portfolio, and the drafted answer said 'your TSM'. The answer now opens by saying whose figures they are."""
    import lead_graph as lg
    from common.contract import Finding
    from common.sqlite_log import SqliteToolLog

    def fake_risk(req, log):
        row = log.record("portfolio_weights", {"portfolio": req.portfolio or "demo"}, {"portfolio_value": 100.0},
                         run_id=req.run_id, source="agent", derived=True)
        return Finding("risk", "neutral", 0.9, "The demo portfolio is worth $100.00.", evidence=[row["id"]])
    graph = lg.build_graph(specialists={"risk": fake_risk})
    log = SqliteToolLog(str(tmp_path / "d.db"))
    none = lg.run("How risky is my portfolio?", graph=graph, log=log, use_llm=False)
    assert none["answer"].startswith(lg.DEMO_NOTICE)
    mine = lg.run("How risky is my portfolio?", portfolio="p-abc", graph=graph, log=log, use_llm=False)
    assert not mine["answer"].startswith(lg.DEMO_NOTICE)


def test_a_decision_about_a_held_stock_brings_in_risk_without_saying_my(tmp_path, monkeypatch):
    """Live test, Dec 3: 'Should I sell AMD?' with AMD in the selected portfolio ran value and technical only, so the
    answer ignored the position and the price paid."""
    import routing
    import datalayer.holdings as dh
    from common.contract import Request
    monkeypatch.setattr(dh, "get_holdings", lambda name, log=None: [{"ticker": "AMD", "shares": 60}])
    yes = Request("Should I sell AMD?", "r1", tickers=["AMD"], portfolio="mine1")
    assert routing.owns_what_it_asks_about(yes)
    assert not routing.owns_what_it_asks_about(Request("Should I sell AMD?", "r1", tickers=["AMD"]))     # no portfolio
    assert not routing.owns_what_it_asks_about(Request("Should I sell NVDA?", "r1", tickers=["NVDA"], portfolio="mine1"))
    assert not routing.owns_what_it_asks_about(Request("How has AMD done?", "r1", tickers=["AMD"], portfolio="mine1"))
