"""A WRDS login held in the server's memory, and the refresh of the saved extract that uses it.

    connect(username, password)   open a connection to prove the login works, keep the pair in memory
    disconnect()                  forget it
    status()                      {connected, username, extract coverage, refresh state}
    start_refresh(full=False)     refresh the extract in the background (one at a time)

The password is held only in this process: it is never written to disk, to the tool log, to the audit trail or into
an error message, and a restart forgets it. Environment variables WRDS_USERNAME and WRDS_PASSWORD, when both are
set, count as a login too (for a server started by its owner). The connection is plain SQL over SSL to WRDS with
SQLAlchemy, not the `wrds` package's own login, because that one prompts on the terminal when a login fails.

A refresh with full=False only re-pulls the Compustat daily prices after CRSP's last day (seconds). full=True re-runs
the whole extract for the saved window (minutes).
"""
from __future__ import annotations

import importlib.util
import json
import os
import pathlib
import threading
from datetime import date, datetime

import pandas as pd

DATA_DIR = os.path.join("data", "wrds")
HOST, PORT, DBNAME = "wrds-pgdata.wharton.upenn.edu", 9737, "wrds"
_ROOT = pathlib.Path(__file__).resolve().parents[1]

_lock = threading.Lock()
_login: tuple[str, str] | None = None
_refresh = {"running": False, "started": None, "finished": None, "ok": None, "message": None, "full": None}


class WrdsError(Exception):
    """A problem the user can act on. The message never contains the password."""


class WrdsDb:
    """The two methods the extractor calls on a `wrds.Connection`: raw_sql and describe_table, plus close."""

    def __init__(self, username: str, password: str, engine=None):
        import sqlalchemy as sa
        self._password = password
        self._sa = sa
        try:
            self.engine = engine or sa.create_engine(
                sa.engine.URL.create("postgresql", username=username, password=password, host=HOST, port=PORT,
                                     database=DBNAME),
                isolation_level="AUTOCOMMIT", connect_args={"sslmode": "require", "connect_timeout": 15,
                                                             "application_name": "committee"})
            self.connection = self.engine.connect()
        except Exception as e:
            raise WrdsError(self._clean(e)) from None

    def _clean(self, e: Exception) -> str:
        text = str(getattr(e, "orig", None) or e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
        return text.replace(self._password, "***") if self._password else text

    def raw_sql(self, sql: str) -> pd.DataFrame:
        return pd.read_sql_query(self._sa.text(sql), self.connection)

    def describe_table(self, library: str, table: str) -> pd.DataFrame:
        df = pd.read_sql_query(self._sa.text(
            "select column_name as name, data_type as type from information_schema.columns "
            "where table_schema = :lib and table_name = :tab order by ordinal_position"),
            self.connection, params={"lib": library, "tab": table})
        if df.empty:
            raise ValueError(f"{library}.{table} does not exist or is not readable")
        return df

    def close(self) -> None:
        try:
            self.connection.close()
            self.engine.dispose()
        except Exception:
            pass


def _credentials() -> tuple[str, str] | None:
    if _login:
        return _login
    user, pw = os.getenv("WRDS_USERNAME", ""), os.getenv("WRDS_PASSWORD", "")
    return (user, pw) if user and pw else None


def _open(creds: tuple[str, str]) -> WrdsDb:
    return WrdsDb(*creds)


def connect(username: str, password: str, data_dir: str | None = None) -> dict:
    """Check the login against WRDS and keep it in memory, then bring the saved extract's prices up to today
    (refresh_if_stale). Raises WrdsError with a message for the user."""
    global _login
    username, password = username.strip(), password
    if not username or not password:
        raise WrdsError("Enter your WRDS username and password.")
    db = _open((username, password))
    try:
        db.raw_sql("select 1")
    except Exception as e:
        raise WrdsError(db._clean(e)) from None
    finally:
        db.close()
    with _lock:
        _login = (username, password)
    refresh_if_stale(data_dir)
    return status(data_dir or DATA_DIR)


def disconnect() -> dict:
    global _login
    with _lock:
        _login = None
    return status()


def _manifest(data_dir: str = DATA_DIR) -> dict | None:
    path = os.path.join(data_dir, "manifest.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def coverage(data_dir: str = DATA_DIR) -> dict | None:
    m = _manifest(data_dir)
    if not m:
        return None
    secd = m.get("secd") or {}
    return {"extract_date": m.get("extract_date"), "window_start": m.get("start"), "window_end": m.get("end"),
            "crsp_first": m.get("returns_first_date"), "crsp_last": m.get("returns_last_date"),
            "secd_last": secd.get("last_date"), "secd_refreshed": secd.get("refreshed"),
            "prices_through": secd.get("last_date") or m.get("returns_last_date"),
            "tickers": len(m.get("tickers_requested") or []), "return_rows": m.get("n_return_rows")}


def status(data_dir: str = DATA_DIR) -> dict:
    from datalayer.source import price_source
    creds = _credentials()
    return {"connected": creds is not None, "username": creds[0] if creds else None,
            "from_environment": bool(creds and _login is None),
            "price_source": price_source(), "extract": coverage(data_dir), "refresh": dict(_refresh)}


def _load_script():
    spec = importlib.util.spec_from_file_location("fetch_wrds_extract", _ROOT / "scripts" / "fetch_wrds_extract.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _run(full: bool, data_dir: str, opener) -> None:
    creds = _credentials()
    db = None
    try:
        db = opener(creds)
        script = _load_script()
        end = date.today().isoformat()
        if full or not _manifest(data_dir):
            m = _manifest(data_dir) or {}
            start = m.get("start") or (date.today().replace(year=date.today().year - 10)).isoformat()
            tickers = m.get("tickers_requested") or sorted(set(script.tickers_from_questions(script.QUESTIONS))
                                                           | set(script.tickers_from_universe(script.UNIVERSE)))
            result = script.extract(db, tickers, start, end, data_dir, True, bool(m.get("universe_file_used")))
            message = f"Full extract done: CRSP to {result['returns_last_date']}."
        else:
            result = script.refresh_secd(db, data_dir, end)
            message = f"Prices now run to {result['secd']['last_date'] or result['returns_last_date']}."
        ok = True
    except Exception as e:
        ok, message = False, (db._clean(e) if db else str(e)) or type(e).__name__
    finally:
        if db:
            db.close()
    with _lock:
        _refresh.update(running=False, finished=datetime.now().isoformat(timespec="seconds"), ok=ok, message=message)


def is_stale(data_dir: str | None = None) -> bool:
    """True when a saved extract's prices were not refreshed today. Compustat adds daily prices every trading day,
    so a login or a switch to WRDS prices pulls them. No extract yet: False, because a full extract takes minutes
    and is the user's call (the Full re-extract button)."""
    m = _manifest(data_dir or DATA_DIR)
    if not m:
        return False
    secd = m.get("secd") or {}
    return (secd.get("refreshed") or m.get("extract_date")) != date.today().isoformat()


def refresh_if_stale(data_dir: str | None = None, background: bool = True) -> bool:
    """Start a quick Compustat refresh in the background when there is a login, a stale extract and none running.
    Returns whether one was started. Never raises: a failed refresh shows in status()["refresh"]."""
    data_dir = data_dir or DATA_DIR
    if _credentials() is None or not is_stale(data_dir):
        return False
    try:
        start_refresh(False, data_dir, opener=_open, background=background)
    except WrdsError:          # already running
        return False
    return True


def start_refresh(full: bool = False, data_dir: str = DATA_DIR, opener=_open, background: bool = True) -> dict:
    """Start a refresh with the saved login. Raises WrdsError if there is none or one is already running."""
    if _credentials() is None:
        raise WrdsError("Connect to WRDS first.")
    with _lock:
        if _refresh["running"]:
            raise WrdsError("A refresh is already running.")
        _refresh.update(running=True, started=datetime.now().isoformat(timespec="seconds"), finished=None,
                        ok=None, message=None, full=full)
    if background:
        threading.Thread(target=_run, args=(full, data_dir, opener), daemon=True).start()
    else:
        _run(full, data_dir, opener)
    return status(data_dir)
