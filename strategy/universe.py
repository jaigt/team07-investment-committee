"""The stock universe for the horizon-weight fit and the live analyst's context: large, mid and small caps, plus SPY.

Market-cap cut-offs are the conventional ones: large is $10 billion or more, mid $2 to $10 billion, small $300
million to $2 billion. Each candidate's cap is fetched (Yahoo `fast_info`), not taken from memory, and its 10 years
of daily prices are checked before it can join.

  large : the large caps among the stocks the earlier signal tests used (evaluation/pattern_hit_rate.UNIVERSE), so
          the large-cap results line up with signal_check.md and signal_components.md
  mid   : the 15 most traded (63-day average dollar volume) mid caps with full history from POOL
  small : the same for small caps

Classifying by today's cap is look-ahead and survivorship bias: a stock is in "small" because of where it ended up,
so the small segment collects former mid and large caps that fell, and the large segment collects the winners.
Results by segment carry that bias.

    python -m strategy.universe          # rebuild data/universe.json (network: Yahoo prices and caps)
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]
UNIVERSE_FILE = ROOT / "data" / "universe.json"
BENCHMARK = "SPY"
SEGMENTS = ("large", "mid", "small")
CUTOFFS = {"large": 10e9, "mid": 2e9, "small": 300e6}
PER_SEGMENT = 15
MIN_HISTORY_DAYS = 2500    # about 10 years of trading days

LARGE_POOL = ["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "JPM", "XOM", "JNJ",
              "PG", "KO", "WMT", "CROX", "AMD", "NFLX", "DIS", "BA", "CAT"]
POOL = """HAS MAT WHR PVH HOG URBN AN THO NYT ALK HRB SEE AAP M GAP BBWI VFC CLF AA MOS FLR MUR APA RRC AR JBLU AAL
CAR RH MTN LEG NWL KSS GT CPRI DDS AEO ANF BKE SBH UAA ETSY ZION LKQ OSK TEX AGCO R ELAN VIAV IVZ BEN SKYW MATX
CAKE SAH CNX SM PTEN RIG HP OII CVI PBF CYH CAL SCVL HZO DIN EGHT HELE MOV ZUMZ CNDT OPK XRX WWW PLAY BJRI CBRL
JACK BLMN PZZA KMT MTW GBX WNC ARCB HTLD ALGT PBI CLW SWBI RGR BGS THS UNFI ANDE DK PARR NBR AMC TDS ODP GES
FOSL""".split()


def segment(cap: float | None) -> str | None:
    if cap is None:
        return None
    for name in SEGMENTS:
        if cap >= CUTOFFS[name]:
            return name
    return None


def load_universe(path: pathlib.Path | str = UNIVERSE_FILE) -> dict:
    return json.loads(pathlib.Path(path).read_text())


def membership(universe: dict) -> dict[str, str]:
    """{ticker: segment} for every stock in the universe (not the benchmark)."""
    return {t: s for s in SEGMENTS for t in universe.get(s, [])}


def _yahoo_cap(ticker: str) -> float | None:
    import yfinance as yf
    try:
        cap = yf.Ticker(ticker).fast_info["marketCap"]
    except Exception:
        return None
    return float(cap) if cap else None


def _yahoo_prices(ticker: str, period: str):
    from datalayer.prices import DataUnavailable, get_prices

    class _NoLog:
        def record(self, *a, **k):
            return {"id": 0}
    try:
        return get_prices(ticker, period, log=_NoLog())
    except DataUnavailable:
        return None


def build(large_pool=LARGE_POOL, pool=POOL, period: str = "10y", per_segment: int = PER_SEGMENT,
          fetch_cap=_yahoo_cap, fetch_prices=_yahoo_prices, today: str | None = None) -> dict:
    from strategy.liquidity import WINDOW, dollar_volume
    info = {}
    for t in dict.fromkeys([*large_pool, *pool]):
        cap, prices = fetch_cap(t), fetch_prices(t, period)
        if prices is None or "Volume" not in prices or len(prices["Close"].dropna()) < MIN_HISTORY_DAYS:
            continue
        adv = float(dollar_volume(prices).tail(WINDOW).mean())
        info[t] = {"cap": cap, "segment": segment(cap), "adv": adv, "first": prices.index[0].strftime("%Y-%m-%d")}
        print(f"{t}: {info[t]}", file=sys.stderr)
    out = {"benchmark": BENCHMARK, "as_of": today or date.today().isoformat()}
    out["large"] = [t for t in large_pool if t in info and info[t]["segment"] == "large"]
    for seg in ("mid", "small"):
        ranked = sorted((t for t in dict.fromkeys([*large_pool, *pool]) if t in info and info[t]["segment"] == seg),
                        key=lambda t: -info[t]["adv"])
        out[seg] = ranked[:per_segment]
    members = [t for s in SEGMENTS for t in out[s]]
    out.update({
        "cutoffs": CUTOFFS,
        "market_cap": {t: info[t]["cap"] for t in members},
        "dollar_volume_63d": {t: round(info[t]["adv"], 0) for t in members},
        "rule": ("Caps from Yahoo fast_info on as_of; large = the large caps among evaluation/pattern_hit_rate.UNIVERSE; "
                 f"mid and small = the {per_segment} highest 63-day average dollar volumes in strategy/universe.POOL; "
                 f"every member has at least {MIN_HISTORY_DAYS} daily closes in the {period} Yahoo history."),
        "caveat": ("Segments use today's caps, which is look-ahead and survivorship bias: fallen stocks sit in small, "
                   "winners in large."),
    })
    return out


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(UNIVERSE_FILE))
    args = ap.parse_args(argv)
    u = build()
    pathlib.Path(args.out).write_text(json.dumps(u, indent=2) + "\n")
    print({s: u[s] for s in SEGMENTS})
    return u


if __name__ == "__main__":
    main()
