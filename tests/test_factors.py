import io
import zipfile

import pytest

from common.sqlite_log import SqliteToolLog, new_run
from datalayer import factors

SAMPLE = """This file was created by CMPT_ME_BEME_RETS using the 202607 CRSP database.
,Mkt-RF,SMB,HML,RF
20261112,    0.50,   -0.20,    0.10,   0.017
20261113,   -1.00,    0.30,   -0.40,   0.017

Copyright 2026 Kenneth R. French
"""


def make_zip(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("F-F_Research_Data_Factors_daily.CSV", text)
    return buf.getvalue()


class FakeResp:
    def __init__(self, content):
        self.content = content

    def raise_for_status(self):
        pass


def test_percent_to_fraction(tmp_path, monkeypatch):
    monkeypatch.setattr(factors.requests, "get",
                        lambda *a, **k: FakeResp(make_zip(SAMPLE)))
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    df = factors.get_factors(start="2026-01-01", log=log, cache_dir=str(tmp_path))
    assert len(df) == 2
    out = log.for_run(rid)[0]["output"]
    assert out["latest_mkt_rf"] == pytest.approx(-0.01)
    assert out["latest_rf"] == pytest.approx(0.00017)
    assert out["end_date"] == "2026-11-13"


def test_download_failure_logged(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("network down")

    monkeypatch.setattr(factors.requests, "get", boom)
    log = SqliteToolLog(str(tmp_path / "t.db"))
    rid = new_run()
    with pytest.raises(factors.DataUnavailable):
        factors.get_factors(log=log, cache_dir=str(tmp_path))
    assert log.for_run(rid)[0]["status"] == "error"
