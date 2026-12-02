"""Offline tests for scripts/fetch_wrds_extract.py and scripts/check_wrds_overlap.py using a fake connection."""
import importlib.util
import json
import pathlib

import pandas as pd
import pytest

from common.sqlite_log import SqliteToolLog, new_run
from datalayer import wrds_extract as wx


def load_script(name):
    p = pathlib.Path(__file__).resolve().parents[1] / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


fetch = load_script("fetch_wrds_extract")
overlap = load_script("check_wrds_overlap")


class FakeDb:
    """Answers by table name in the SQL text and records every query."""

    def __init__(self, secd=True, fundq_cols=None, crspq_names=True):
        self.sql = []
        self.crspq_names = crspq_names
        self.secd = secd
        self.fundq_cols = fundq_cols

    def describe_table(self, library, table):
        if table in ("stocknames_v2", "ccmxpf_lnkhist"):
            if library == "crspq" and not self.crspq_names:
                raise PermissionError("permission denied for schema crspq")
            return pd.DataFrame({"name": ["permno"]})
        cols = {
            ("crspq", "dsf_v2"): ["permno", "dlycaldt", "dlyprc", "dlyret", "dlyretx", "dlyvol", "dlycap"],
            ("comp", "secd"): ["gvkey", "iid", "datadate", "prccd", "ajexdi", "trfd", "cshtrd"],
            ("comp", "funda"): fetch.ANNUAL_COLS,
            ("comp", "fundq"): self.fundq_cols or fetch.QUARTERLY_COLS + ["rdq"],
        }[(library, table)]
        return pd.DataFrame({"name": cols})

    def raw_sql(self, sql, params=None, date_cols=None):
        self.sql.append(sql)
        if "stocknames_v2" in sql:
            return pd.DataFrame({"permno": [1, 2], "ticker": ["AAA", "SPY"],
                                 "issuernm": ["Aaa", "Spy"], "nameenddt": ["2099-12-31"] * 2})
        if "from crspq.dsf_v2" in sql:
            return pd.DataFrame({
                "permno": [1, 1, 2], "dlycaldt": ["2026-01-02", "2026-01-05", "2026-01-02"],
                "dlyprc": [-10.0, 11.0, 50.0], "dlyret": [None, 0.1, 0.0],
                "dlyretx": [None, 0.1, 0.0], "dlyvol": [1000, 2000, 5], "dlycap": [5.0, 6.0, 7.0]})
        if "ccmxpf_lnkhist" in sql:
            return pd.DataFrame({"gvkey": ["000001"], "lpermno": [1], "linkprim": ["P"],
                                 "linktype": ["LC"], "linkenddt": [None]})
        if "from comp.funda" in sql:
            return pd.DataFrame({"gvkey": ["000001"], "datadate": ["2025-09-30"], "fyear": [2025],
                                 "curcd": ["USD"], "conm": ["AAA"], "sale": [100.0], "revt": [100.0],
                                 "ni": [10.0], "oiadp": [None], "oancf": [20.0], "capx": [5.0],
                                 "at": [500.0], "seq": [200.0], "epsfx": [1.5]})
        if "from comp.fundq" in sql:
            d = {"gvkey": ["000001"] * 3, "datadate": ["2025-03-31", "2025-06-30", "2025-09-30"],
                 "fyearq": [2025] * 3, "fqtr": [2, 3, 4], "datafqtr": ["2025Q2", "2025Q3", "2025Q4"],
                 "curcdq": ["USD", "USD", "EUR"], "rdq": ["2025-05-01", None, "2025-01-01"]}
            for c in fetch.QUARTERLY_COLS:
                d[c] = [1.0, 2.0, 3.0]
            df = pd.DataFrame(d)
            return df[[c for c in df.columns if c in self.fundq_cols or c in
                       ("gvkey", "datadate", "fyearq", "fqtr", "datafqtr", "curcdq")]] if self.fundq_cols else df
        if "comp.secd" in sql:
            return pd.DataFrame({
                "ticker": ["AAA", "AAA", "SPY", "SPY"], "gvkey": ["000001"] * 2 + ["000002"] * 2,
                "iid": ["01"] * 4, "datadate": ["2026-01-06", "2026-01-07"] * 2,
                "prccd": [20.0, 22.0, 100.0, 100.0], "ajexdi": [2.0, 2.0, 1.0, 1.0],
                "trfd": [1.0, 1.1, None, None], "cshtrd": [10, 20, 30, 40]})
        raise AssertionError(sql)


def run(tmp_path, **kw):
    out = str(tmp_path / "wrds")
    db = FakeDb()
    m = fetch.extract(db, ["AAA", "SPY"], "2026-01-01", "2026-03-31", out, **kw)
    return out, db, m


def test_returns_come_from_crspq_and_window_is_in_manifest(tmp_path):
    out, db, m = run(tmp_path)
    q = next(s for s in db.sql if "from crspq.dsf_v2" in s)
    assert "dlycaldt >= '2026-01-01'" in q and "dlycaldt <= '2026-03-31'" in q
    assert not any("crsp.dsf_v2" in s for s in db.sql)
    assert (m["start"], m["end"], m["returns_table"]) == ("2026-01-01", "2026-03-31", "crspq.dsf_v2")
    saved = json.load(open(f"{out}/manifest.json"))
    assert saved["end"] == "2026-03-31" and saved["returns_last_date"] == "2026-01-05"
    r = pd.read_csv(f"{out}/returns.csv")
    assert r["price"].min() > 0 and r["cap_usd"].iloc[0] == 5000.0


def test_bad_window_rejected(tmp_path):
    with pytest.raises(ValueError):
        fetch.extract(FakeDb(), ["AAA"], "2026-05-01", "2026-03-31", str(tmp_path))
    with pytest.raises(ValueError):
        fetch.extract(FakeDb(), ["AAA"], "2026'; drop", "2026-03-31", str(tmp_path))


def test_secd_off_by_default_and_labelled_when_on(tmp_path):
    out, db, m = run(tmp_path)
    assert m["secd"] is None and not (tmp_path / "wrds" / "prices_comp_secd.csv").exists()
    out, db, m = run(tmp_path, with_secd=True)
    s = pd.read_csv(f"{out}/prices_comp_secd.csv")
    assert set(s["source"]) == {"comp.secd"}
    assert "d.datadate >= '2026-01-05'" in next(q for q in db.sql if "comp.secd" in q and "select s.tic" in q)
    a = s[s["ticker"] == "AAA"]
    assert list(a["adj_price"]) == pytest.approx([20 / 2 * 1.0, 22 / 2 * 1.1])
    assert set(a["adj_basis"]) == {"total_return"}
    assert set(s[s["ticker"] == "SPY"]["adj_basis"]) == {"price_only"}
    assert m["secd"]["first_date"] == "2026-01-06"
    # a later run without the flag removes the stale file
    out, db, m = run(tmp_path)
    assert not (tmp_path / "wrds" / "prices_comp_secd.csv").exists()


def test_fundq_filters_columns_and_available_date(tmp_path):
    out, db, m = run(tmp_path)
    q = next(s for s in db.sql if "from comp.fundq" in s)
    for frag in ("indfmt='INDL'", "datafmt='STD'", "popsrc='D'", "consol='C'", "rdq", "cheq",
                 "dlcq", "dlttq", "cshoq", "dvpsxq"):
        assert frag in q
    f = pd.read_csv(f"{out}/fundamentals_q.csv")
    assert len(f) == 2                              # the EUR row is dropped
    assert list(f["available_date"]) == ["2025-05-01", "2025-08-29"]
    assert list(f["available_basis"]) == ["rdq", "datadate+60d"]
    assert f["cheq"].iloc[0] == 1_000_000 and f["dvpsxq"].iloc[0] == 1.0   # money scaled, per-share not
    a = pd.read_csv(f"{out}/fundamentals.csv")
    assert a["available_date"].iloc[0] == "2025-12-29" and a["available_basis"].iloc[0] == "datadate+90d"
    assert m["filing_lag_days"] == {"annual": 90, "quarterly": 60}


def test_rdq_before_period_end_falls_back_to_lag():
    df = pd.DataFrame({"datadate": ["2025-03-31"], "rdq": ["2025-01-01"]})
    assert fetch.add_available_date(df, 60)["available_basis"].iloc[0] == "datadate+60d"


def test_missing_optional_columns_become_empty(tmp_path, capsys):
    db = FakeDb(fundq_cols=["saleq", "datafqtr", "rdq"])
    fetch.extract(db, ["AAA"], "2026-01-01", "2026-03-31", str(tmp_path))
    f = pd.read_csv(tmp_path / "fundamentals_q.csv")
    assert f["cheq"].isna().all()
    assert "no column(s)" in capsys.readouterr().out


def test_universe_union_with_benchmark(tmp_path):
    p = tmp_path / "universe.json"
    assert fetch.tickers_from_universe(str(p)) == []
    p.write_text(json.dumps({"benchmark": "spy", "large": ["AAPL"], "mid": ["CROX"],
                             "small": ["SHAK", "7203.T"], "note": ["IGNORED"]}))
    assert fetch.tickers_from_universe(str(p)) == ["AAPL", "CROX", "SHAK", "SPY"]


def test_overlap_window_from_manifest(tmp_path):
    m = tmp_path / "m.json"
    m.write_text(json.dumps({"returns_first_date": "2026-01-02", "returns_last_date": "2026-09-30"}))
    assert overlap.window(m, None, None) == ("2026-01-02", "2026-09-30")
    assert overlap.window(m, "2026-03-01", None) == ("2026-03-01", "2026-09-30")
    with pytest.raises(SystemExit):
        overlap.window(m, "2025-01-01", None)


class OverlapDb:
    """CRSP has 4 days; Compustat is missing one of them unless complete."""

    def __init__(self, complete):
        self.complete = complete

    def raw_sql(self, sql, params=None, date_cols=None):
        if "comp.security" in sql:
            return pd.DataFrame({"ticker": ["AAA"], "gvkey": ["1"], "iid": ["01"]})
        if "crspq.dsf_v2" in sql:
            return pd.DataFrame({"permno": [1] * 4, "date": pd.to_datetime(
                ["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"]),
                "dlyret": [None, 0.1, 0.1, 0.1], "dlyretx": [None, 0.1, 0.1, 0.1]})
        dates = ["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"]
        if not self.complete:
            dates.pop(2)
        n = len(dates)
        prices = [100 * 1.1 ** i for i in range(4)]
        if not self.complete:
            prices.pop(2)
        return pd.DataFrame({"gvkey": ["1"] * n, "iid": ["01"] * n, "date": pd.to_datetime(dates),
                             "prccd": prices, "ajexdi": [1.0] * n, "trfd": [None] * n})


def test_overlap_expected_days_from_data_and_shortfall_flagged():
    mapping = pd.DataFrame({"ticker": ["AAA"], "permno": [1]})
    ok = overlap.compare(OverlapDb(True), mapping, "2026-01-02", "2026-01-07")
    assert ok.loc["AAA", "expected_days"] == 3 and ok.loc["AAA", "paired_days"] == 3
    assert not overlap.failed(ok)
    bad = overlap.compare(OverlapDb(False), mapping, "2026-01-02", "2026-01-07")
    assert bad.loc["AAA", "paired_days"] < 3 and overlap.failed(bad)


def test_ticker_and_link_tables_come_from_crspq_and_fall_back_to_crsp(tmp_path, capsys):
    db = FakeDb()
    manifest = fetch.extract(db, ["AAA", "SPY"], "2026-01-01", "2026-03-31", str(tmp_path / "a"))
    assert {"crspq.stocknames_v2", "crspq.ccmxpf_lnkhist"} <= set(manifest["tables"])
    assert any("from crspq.stocknames_v2" in q for q in db.sql)

    old = FakeDb(crspq_names=False)
    manifest = fetch.extract(old, ["AAA", "SPY"], "2026-01-01", "2026-03-31", str(tmp_path / "b"))
    assert {"crsp.stocknames_v2", "crsp.ccmxpf_lnkhist"} <= set(manifest["tables"])
    assert "crspq.stocknames_v2 is not readable" in capsys.readouterr().out
