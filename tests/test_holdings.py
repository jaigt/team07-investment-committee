import pytest

from common.sqlite_log import SqliteToolLog, new_run
from datalayer import holdings


def write(tmp_path, text):
    p = tmp_path / "h.csv"
    p.write_text(text)
    return str(p)


def test_import_and_reimport_replaces(tmp_path):
    log = SqliteToolLog(str(tmp_path / "t.db"))
    new_run()
    holdings.import_holdings(write(tmp_path, "ticker,shares,cost_basis\naapl,100,150\nTSM,50,\n"), "p1", log)
    got = holdings.get_holdings("p1", log)
    assert [h["ticker"] for h in got] == ["AAPL", "TSM"]
    assert got[1]["cost_basis"] is None
    holdings.import_holdings(write(tmp_path, "ticker,shares\nASML,10\n"), "p1", log)
    assert [h["ticker"] for h in holdings.get_holdings("p1", log)] == ["ASML"]


def test_bad_rows_rejected_and_logged(tmp_path):
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    with pytest.raises(ValueError):
        holdings.import_holdings(
            write(tmp_path, "ticker,shares\nAAPL,abc\nAAPL,5\n,3\n"), "p1", log)
    row = log.for_run(rid)[0]
    assert row["status"] == "error"
    assert "row 2" in row["error"]
    assert holdings.get_holdings("p1", log) == []

import pytest as _pt
from datalayer.holdings import about_own_holdings


@_pt.mark.parametrize("q, mine", [
    ("Which of my stocks are cheap right now?", True), ("Are my holdings overbought?", True),
    ("What do I own that is in a downtrend?", True), ("I hold some banks, are they cheap?", True),
    ("Which stocks are cheap right now?", False), ("Is Apple cheap?", False), ("My question: is AAPL cheap?", False),
])
def test_questions_about_the_users_own_holdings(q, mine):
    assert about_own_holdings(q) is mine
