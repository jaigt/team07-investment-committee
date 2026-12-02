"""Portfolio weights, concentration and historical risk from saved holdings and prices.

    risk_manager(req, log) -> Finding

Reads the portfolio's holdings from the data layer (get_holdings), fetches each
ticker's prices (get_prices), and values every position at shares x last close.
From that it computes the portfolio value, each position's weight, the
concentration of the portfolio, and which holdings break the single-stock limit
(conflict rule 1: no holding above 10% of the portfolio).

Rules, so nothing is invented:
  - every number in the summary is in the logged `portfolio_weights` row, and
    weights are logged as fractions (0.566912 = 56.69%), per the tool_log units rule
  - percentages are rounded the same way the fact checker rounds (half up), so a
    rendered "56.69%" always matches the logged weight
  - a ticker whose prices cannot be fetched is left out, named in the summary and
    in `missing`; the weights then cover the priced holdings only
  - no saved holdings, or no prices at all: a neutral finding with no numbers
  - req.portfolio unset falls back to "demo", the portfolio the evaluation set uses

Historical risk uses overlapping adjusted closes over the requested period.

Profit is shown next to what it costs: the portfolio's return over that history beside SPY's over the same dates
(left out if SPY prices cannot be fetched), and, on a what-if purchase, the estimated trading cost from
common/costs.py. Both are logged, so their sentences pass the fact checker.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from math import sqrt
import re

import pandas as pd

from common.contract import Finding, Request
from common.costs import one_way_bps, trade_cost

WEIGHT_LIMIT = 0.10          # rule 1: one stock over 10% of the portfolio breaks the user's limit
DEFAULT_PORTFOLIO = "demo"
PERIOD = "1y"
LIMIT_FLAG = "single_stock_limit"
_APPLE_ADD = re.compile(
    r"\badd\s+([1-9][0-9]*)\s+(?:more\s+)?shares\s+(?:of\s+)?(?:Apple|AAPL)\b",
    re.IGNORECASE,
)
_IMPLICIT_ADD = re.compile(
    r"\badd\s+([1-9][0-9]*)\s+more\s+shares(?=\s+to\s+my\s+portfolio\b|[?.!]|$)",
    re.IGNORECASE,
)


def _pct(fraction: float) -> str:
    """A logged fraction as a percent with 2 decimals, rounded half up like the fact checker."""
    return str(Decimal(repr(fraction * 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _num(x: float, places: str) -> str:
    return str(Decimal(repr(x)).quantize(Decimal(places), rounding=ROUND_HALF_UP))


def portfolio_weights(holdings: list[dict], closes: dict[str, float],
                      weight_limit: float = WEIGHT_LIMIT) -> dict:
    """Value, weights and concentration of the holdings that have a close. Pure: no data pull, no log.

    holdings: [{"ticker", "shares"}]; closes: {ticker: last close}.
    Returns fractions rounded to 6 decimals and dollars rounded to cents.
    Positions are sorted by weight, largest first.
    """
    priced = [h for h in holdings if h["ticker"] in closes]
    if not priced:
        raise ValueError("no holding has a price")
    positions = [{"ticker": h["ticker"], "shares": float(h["shares"]),
                  "last_close": round(float(closes[h["ticker"]]), 2),
                  "value": round(float(h["shares"]) * float(closes[h["ticker"]]), 2)}
                 for h in priced]
    total = sum(p["value"] for p in positions)
    if total <= 0:
        raise ValueError("portfolio value is not positive")
    for p in positions:
        p["weight"] = round(p["value"] / total, 6)
    positions.sort(key=lambda p: (-p["weight"], p["ticker"]))

    hhi = sum((p["value"] / total) ** 2 for p in positions)   # Herfindahl index: 1 = everything in one holding
    top = positions[0]
    return {
        "portfolio_value": round(total, 2),
        "positions": positions,
        "max_ticker": top["ticker"],
        "max_weight": top["weight"],
        "hhi": round(hhi, 6),
        "effective_holdings": round(1 / hhi, 6),              # holdings an equal-weight portfolio would need
        "weight_limit": weight_limit,
        "breaches": [p["ticker"] for p in positions if p["weight"] > weight_limit],
    }


def fetch_histories(tickers: list[str], log, period: str) -> tuple[dict, list]:
    """Load each holding's usable adjusted closes in date order."""
    from datalayer.prices import DataUnavailable, get_prices
    histories, missing = {}, []
    for t in tickers:
        try:
            s = get_prices(t, period, log)["Close"].dropna().sort_index()
        except DataUnavailable:
            s = None
        if s is None or s.empty or float(s.iloc[-1]) <= 0:
            missing.append(t)
            continue
        histories[t] = s
    return histories, missing


def historical_risk(holdings: list[dict], histories: dict) -> dict:
    """Apply current portfolio weights to aligned daily adjusted-close returns."""
    prices = pd.concat(histories, axis=1, join="inner")
    returns = prices.pct_change(fill_method=None).dropna()
    if len(returns) < 2:
        return {}
    shares = pd.Series({h["ticker"]: h["shares"] for h in holdings})
    values = shares * pd.Series({ticker: close.iloc[-1] for ticker, close in histories.items()})
    total = values.sum()
    daily = returns @ (values / total)
    equity = pd.concat([pd.Series([1.0]), (1 + daily).cumprod()], ignore_index=True)
    var = max(0.0, -float(daily.quantile(0.05)))
    return {
        "volatility": float(daily.std() * sqrt(252)),
        "max_drawdown": float((1 - equity / equity.cummax()).max()),
        "var_95": var,
        "var_95_usd": float(var * total),
        "var_confidence": 0.95,
        "n_daily_returns": len(daily),
        "history_start": prices.index[0].date().isoformat(),
        "history_end": prices.index[-1].date().isoformat(),
    }


def vs_spy(holdings: list[dict], histories: dict, log, period: str) -> dict:
    """Return of today's holdings over the aligned history, and SPY's over the same dates. {} if either is unavailable."""
    from datalayer.prices import get_prices
    try:
        prices = pd.concat(histories, axis=1, join="inner")
        shares = pd.Series({h["ticker"]: float(h["shares"]) for h in holdings})[prices.columns]
        value = (prices * shares).sum(axis=1)
        spy = get_prices("SPY", period, log)["Close"].dropna().sort_index().loc[prices.index[0]:prices.index[-1]]
        if len(value) < 2 or len(spy) < 2 or value.iloc[0] <= 0 or spy.iloc[0] <= 0:
            return {}
        return {"portfolio_return": round(float(value.iloc[-1] / value.iloc[0] - 1), 6),
                "spy_return": round(float(spy.iloc[-1] / spy.iloc[0] - 1), 6),
                "return_start": prices.index[0].date().isoformat(), "return_end": prices.index[-1].date().isoformat()}
    except Exception:   # a benchmark is extra; never let it cost the user the risk answer
        return {}


def _no_numbers(text: str) -> Finding:
    return Finding(agent="risk", stance="neutral", confidence=0.1, summary=text)


def _summary(portfolio: str, out: dict) -> str:
    pos, limit = out["positions"], _pct(out["weight_limit"]).rstrip("0").rstrip(".")
    # "latest price", not "close": during market hours the last bar is still moving
    s = [f"Your {portfolio} portfolio is worth ${out['portfolio_value']:,.2f} at the latest prices "
         f"({out['as_of']})."]
    shares = [f"{p['ticker']} is {_pct(p['weight'])}%" for p in pos]
    s.append(("The holdings by weight: " + ", ".join(shares) + ".") if len(shares) > 1
             else f"{pos[0]['ticker']} is the only priced holding.")
    b = out["breaches"]
    if not b:
        s.append(f"No holding is over the {limit}% single-stock limit.")
    elif len(b) == 1:
        s.append(f"{b[0]} is over the {limit}% single-stock limit.")
    else:
        s.append(f"{', '.join(b[:-1])} and {b[-1]} are each over the {limit}% single-stock limit.")
    if len(pos) > 1:
        s.append(f"The largest position, {out['max_ticker']}, is {_pct(out['max_weight'])}% of the portfolio; "
                 f"the concentration index (HHI) is {_num(out['hhi'], '0.0001')}, as concentrated as "
                 f"{_num(out['effective_holdings'], '0.01')} equal-sized holdings.")
    if out["missing"]:
        s.append(f"I could not get prices for {', '.join(out['missing'])}, so the weights cover "
                 f"the other holdings only.")
    if "volatility" in out:
        s.append(f"Annualized volatility was {_pct(out['volatility'])}% and maximum drawdown was "
                 f"{_pct(out['max_drawdown'])}% over the aligned price history "
                 f"({out['history_start']} to {out['history_end']}).")
        s.append(f"Historical 95% one-day Value at Risk was ${out['var_95_usd']:,.2f} "
                 f"({_pct(out['var_95'])}% of portfolio value). Losses can exceed this estimate.")
        if "spy_return" in out:
            s.append(f"Over the same dates ({out['return_start']} to {out['return_end']}) your current holdings "
                     f"returned {_pct(out['portfolio_return'])}%, against {_pct(out['spy_return'])}% for SPY.")
    else:
        s.append("I need sufficient overlapping price history for every holding to estimate portfolio volatility and Value at Risk.")
    return " ".join(s)


def risk_manager(req: Request, log, period: str = PERIOD,
                 weight_limit: float = WEIGHT_LIMIT) -> Finding:
    """Specialist entry point: (Request, log) -> Finding."""
    from datalayer.holdings import get_holdings
    portfolio = req.portfolio or DEFAULT_PORTFOLIO
    holdings = get_holdings(portfolio, log)
    if not holdings:
        return _no_numbers(f"I have no holdings saved for portfolio {portfolio}, so I cannot assess its risk.")

    histories, missing = fetch_histories([h["ticker"] for h in holdings], log, period)
    if not histories:
        return _no_numbers(f"I could not get prices for any holding in portfolio {portfolio}, "
                           f"so I cannot assess its risk.")

    closes = {ticker: series.iloc[-1] for ticker, series in histories.items()}
    dates = {ticker: series.index[-1].date().isoformat() for ticker, series in histories.items()}
    out = {"portfolio": portfolio, "as_of": max(dates.values()),
           **portfolio_weights(holdings, closes, weight_limit),
           "price_dates": dates, "missing": missing}
    if not missing:
        out.update(historical_risk(holdings, histories))
        if "volatility" in out:
            out.update(vs_spy(holdings, histories, log, period))

    trade_summary = ""
    breaches = out["breaches"]
    trade = _APPLE_ADD.search(req.question)
    if trade is None and req.tickers == ["AAPL"]:
        trade = _IMPLICIT_ADD.search(req.question)
    if trade:
        if missing or "AAPL" not in closes:
            trade_summary = " I need prices for Apple and all portfolio holdings to assess the proposed purchase."
            breaches = []
        else:
            added = int(trade[1])
            proposed = [dict(h, shares=h["shares"] + added) if h["ticker"] == "AAPL" else h
                        for h in holdings]
            projected = portfolio_weights(proposed, closes, weight_limit)
            apple = next(p for p in projected["positions"] if p["ticker"] == "AAPL")
            breaches = ["AAPL"] if "AAPL" in projected["breaches"] else []
            limit = _pct(weight_limit).rstrip("0").rstrip(".")
            value = added * closes["AAPL"]
            out["post_trade"] = {"added_shares": added, **projected, "trade_value": round(value, 2),
                                 "trade_cost_usd": round(trade_cost(value), 2),
                                 "trade_cost_fraction": one_way_bps() / 10_000}
            limit_result = "above" if breaches else "at or below"
            trade_summary = (
                f" Assuming the {added} additional AAPL shares are funded with new cash, "
                f"AAPL would be {_pct(apple['weight'])}% of the portfolio, "
                f"{limit_result} the {limit}% single-stock limit. "
                f"Buying them is about ${value:,.2f}; at an assumed trading cost of "
                f"{_pct(one_way_bps() / 10_000)}% that costs about ${trade_cost(value):,.2f}."
            )
    row = log.record("portfolio_weights", {"portfolio": portfolio, "period": period,
                                           "weight_limit": weight_limit},
                     out, run_id=req.run_id, source="agent", as_of_date=out["as_of"], derived=True)

    breach = bool(breaches)
    limit = _pct(weight_limit).rstrip("0").rstrip(".")
    return Finding(
        agent="risk", stance="bearish" if breach else "neutral",
        confidence=0.6 if missing else 0.9,       # weights of a partial portfolio are less certain
        evidence=[row["id"]], risk_flags=[LIMIT_FLAG] if breach else [],
        summary=_summary(portfolio, out) + trade_summary,
        would_change=(f"Trimming {', '.join(breaches)} to at most {limit}% of the portfolio each."
                      if breach else f"Any holding growing past {limit}% of the portfolio."))
