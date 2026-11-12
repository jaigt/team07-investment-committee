import importlib.util, pathlib

p = pathlib.Path(__file__).parents[1] / "agents/fact-checker/factcheck.py"
spec = importlib.util.spec_from_file_location("factcheck", p)
import sys
fc = importlib.util.module_from_spec(spec); sys.modules["factcheck"] = fc; spec.loader.exec_module(fc)
LOG = fc.load_log(str(pathlib.Path(__file__).parents[1] / "data/mock/tool_log.json"))


def test_verified_numbers_kept():
    r = fc.check("AAPL trades at $228.45 with a P/E of 31.2.", LOG)
    assert not r.dropped and "228.45" in r.clean_text


def test_wrong_number_dropped():
    r = fc.check("AAPL trades at $230.10. The trend is up.", LOG)
    assert [c.text for c in r.dropped] == ["$230.10"]
    assert r.clean_text == "The trend is up."


def test_magnitude_and_percent_forms():
    r = fc.check("Market cap is $3.45 trillion. Volatility is 18.4%. VaR is 2.7%.", LOG)
    assert not r.dropped


def test_rounding_at_claimed_precision():
    assert not fc.check("Revenue grew 6.2%.", LOG).dropped
    assert fc.check("Revenue grew 7.2%.", LOG).dropped


def test_bare_integers_and_years_ignored():
    assert not fc.check("Six agents reviewed 3 filings in 2026.", LOG).dropped


def test_sign_ignored():
    log = [{"id": 1, "tool": "t", "args": {}, "output": {"x": -1.6}, "ts": ""}]
    assert not fc.check("It fell 1.6%.", log).dropped
