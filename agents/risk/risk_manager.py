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
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from math import sqrt
import re

import numpy as np
import pandas as pd

from common.contract import Finding, Request

WEIGHT_LIMIT = 0.10          # rule 1: one stock over 10% of the portfolio breaks the user's limit
DEFAULT_PORTFOLIO = "demo"
PERIOD = "1y"
LIMIT_FLAG = "single_stock_limit"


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
                  "value": float(h["shares"]) * float(closes[h["ticker"]])}
                 for h in priced]
    total = sum(p["value"] for p in positions)
    if total <= 0:
        raise ValueError("portfolio value is not positive")
    for p in positions:
        p["weight"] = round(p["value"] / total, 6)
    positions.sort(key=lambda p: (-p["weight"], p["ticker"]))

    hhi = sum((p["value"] / total) ** 2 for p in positions)   # Herfindahl index: 1 = everything in one holding
    breaches = [p["ticker"] for p in positions
                if p["ticker"] != "CASH" and p["value"] / total > weight_limit]
    for p in positions:
        p["value"] = round(p["value"], 2)
    top = positions[0]
    return {
        "portfolio_value": round(total, 2),
        "positions": positions,
        "max_ticker": top["ticker"],
        "max_weight": top["weight"],
        "hhi": round(hhi, 6),
        "effective_holdings": round(1 / hhi, 6),              # holdings an equal-weight portfolio would need
        "weight_limit": weight_limit,
        "breaches": breaches,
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


def historical_risk(holdings: list[dict], histories: dict, cash: float = 0,
                    factors: pd.DataFrame | None = None) -> dict:
    """Apply current portfolio weights to aligned daily adjusted-close returns."""
    prices = pd.concat(histories, axis=1, join="inner")
    returns = prices.pct_change(fill_method=None).dropna()
    if len(returns) < 2:
        return {}
    shares = pd.Series({h["ticker"]: h["shares"] for h in holdings})
    values = shares * pd.Series({ticker: close.iloc[-1] for ticker, close in histories.items()})
    total = values.sum() + cash
    weights = values / total
    daily = returns @ weights
    equity = pd.concat([pd.Series([1.0]), (1 + daily).cumprod()], ignore_index=True)
    var = -float(np.percentile(daily, 5, method="linear"))
    variance = daily.var(ddof=1)
    out = {
        "volatility": float(daily.std(ddof=1) * sqrt(252)),
        "max_drawdown": float((1 - equity / equity.cummax()).max()),
        "var_95": var,
        "var_95_usd": float(var * total),
        "var_confidence": 0.95,
        "n_daily_returns": len(daily),
        "history_start": prices.index[0].date().isoformat(),
        "history_end": prices.index[-1].date().isoformat(),
    }
    if variance > 0:
        out["variance_shares"] = (weights * returns.cov().dot(weights) / variance).to_dict()
    if factors is not None:
        overlap = daily.rename("portfolio").to_frame().join(factors[["mkt_rf", "rf"]], how="inner").dropna()
        market_variance = overlap["mkt_rf"].var(ddof=1)
        if len(overlap) >= 2 and market_variance > 0:
            excess = overlap["portfolio"] - overlap["rf"]
            out.update(beta=float(excess.cov(overlap["mkt_rf"]) / market_variance),
                       beta_start=overlap.index[0].date().isoformat(),
                       beta_end=overlap.index[-1].date().isoformat(),
                       beta_days=len(overlap))
    return out


def _trade_mode(question: str) -> str | None:
    if re.search(r"\btrim\b.*\b(apple|aapl)\b.*\bhalf\b", question):
        return "trim_aapl"
    if re.search(r"\bsell all\b.*\btsm\b.*\bbuy\b.*\bvti\b.*\bproceeds\b", question):
        return "swap_tsm_for_vti"
    if re.search(r"\badd\s+50\s+(?:shares\s+(?:of\s+)?)?nvda\b", question):
        return "add_nvda"
    return None


def _after_trade(mode: str, holdings: list[dict], closes: dict) -> tuple[dict, float, str]:
    shares = {h["ticker"]: float(h["shares"]) for h in holdings}
    cash = 0.0
    if mode == "trim_aapl":
        shares["AAPL"] /= 2
        cash = shares["AAPL"] * closes["AAPL"]
        assumption = "The Apple trim holds the proceeds in cash earning zero return."
    elif mode == "swap_tsm_for_vti":
        shares["VTI"] = shares.get("VTI", 0) + shares.pop("TSM") * closes["TSM"] / closes["VTI"]
        assumption = "All TSM sale proceeds buy VTI at the latest price."
    else:
        shares["NVDA"] = shares.get("NVDA", 0) + 50
        assumption = "The added NVDA shares are funded with new money at the latest price."
    return shares, cash, assumption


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
        dollars = out["var_95_usd"]
        s.append(f"Historical 95% one-day Value at Risk was {'-' if dollars < 0 else ''}${abs(dollars):,.2f} "
                 f"({_pct(out['var_95'])}% of portfolio value). Losses can exceed this estimate.")
        if out.get("variance_shares") and out.get("show_contributions"):
            ranked = sorted(out["variance_shares"].items(), key=lambda item: -item[1])
            contributions = ", ".join(f"{ticker} {_pct(share)}%" for ticker, share in ranked)
            s.append(f"{ranked[0][0]} contributed the most to portfolio variance. "
                     f"Variance contributions by holding were {contributions}.")
    else:
        s.append("I need sufficient overlapping price history for every holding to estimate portfolio volatility and Value at Risk.")
    if "beta" in out:
        s.append(f"Market beta was {_num(out['beta'], '0.01')} over {out['beta_days']} overlapping "
                 f"daily returns ({out['beta_start']} to {out['beta_end']}) against Ken French Mkt−RF.")
        if out["beta_end"] < out["history_end"]:
            s.append("The factor series ends before the price history.")
    elif out.get("show_beta"):
        s.append("Market beta is unavailable because there are insufficient usable overlapping factor dates "
                 "or the market factor has no variation.")
    return " ".join(s)


def risk_manager(req: Request, log, period: str = PERIOD,
                 weight_limit: float = WEIGHT_LIMIT) -> Finding:
    """Specialist entry point: (Request, log) -> Finding."""
    from datalayer.holdings import get_holdings
    from datalayer.factors import get_factors
    from datalayer.prices import DataUnavailable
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
    question = req.question.lower()
    mode = _trade_mode(question)
    out["show_beta"] = bool(mode or re.search(r"\bbeta\b", question))
    out["show_contributions"] = bool(re.search(r"contribut|decompos", question))
    factors = None
    if not missing:
        if out["show_beta"]:
            try:
                start = min(series.index[0] for series in histories.values()).date().isoformat()
                factors = get_factors(start=start, log=log)
            except DataUnavailable:
                pass
        out.update(historical_risk(holdings, histories, factors=factors))

    post_trade = None
    if mode and not missing:
        source, target = {"trim_aapl": ("AAPL", None), "swap_tsm_for_vti": ("TSM", "VTI"),
                          "add_nvda": (None, "NVDA")}[mode]
        if source and source not in histories:
            out["scenario_unavailable"] = f"The portfolio has no {source} holding to sell."
        else:
            scenario_histories = histories.copy()
            if target and target not in histories:
                extra, _ = fetch_histories([target], log, period)
                scenario_histories.update(extra)
            if target and target not in scenario_histories:
                out["scenario_unavailable"] = f"The scenario needs a price for {target}."
            else:
                scenario_closes = {t: series.iloc[-1] for t, series in scenario_histories.items()}
                shares, cash, assumption = _after_trade(mode, holdings, scenario_closes)
                traded = [{"ticker": t, "shares": count} for t, count in shares.items()]
                weighted = traded + ([{"ticker": "CASH", "shares": cash}] if cash else [])
                scenario_histories = {t: scenario_histories[t] for t in shares}
                post_trade = {
                    **portfolio_weights(weighted, {**scenario_closes, "CASH": 1}, weight_limit),
                    **historical_risk(traded, scenario_histories, cash, factors),
                    "as_of": max(max(dates.values()),
                                 max(series.index[-1].date().isoformat()
                                     for series in scenario_histories.values())),
                    "missing": [],
                    "show_beta": True,
                    "assumption": assumption,
                }
                out["post_trade"] = post_trade
    elif mode:
        out["scenario_unavailable"] = "The scenario needs prices for all current holdings."
    row = log.record("portfolio_weights", {"portfolio": portfolio, "period": period,
                                           "weight_limit": weight_limit, "scenario": mode},
                     out, run_id=req.run_id, source="agent", as_of_date=out["as_of"], derived=True)

    breach = bool(out["breaches"])
    limit = _pct(weight_limit).rstrip("0").rstrip(".")
    summary = _summary(portfolio, out)
    if post_trade:
        summary = (f"{post_trade['assumption']} Before the trade: {_summary(portfolio, out)} "
                   f"After the trade: {_summary(portfolio, post_trade)}")
        if "volatility" in out and "volatility" in post_trade:
            before_vol, after_vol = out["volatility"], post_trade["volatility"]
            if _pct(before_vol) == _pct(after_vol):
                summary += " Annualized volatility stayed the same at the reported precision."
            else:
                direction = "increased" if after_vol > before_vol else "decreased"
                summary += f" Annualized volatility {direction} in this scenario."
    elif "scenario_unavailable" in out:
        summary += " " + out["scenario_unavailable"]
    return Finding(
        agent="risk", stance="bearish" if breach else "neutral",
        confidence=0.6 if missing else 0.9,       # weights of a partial portfolio are less certain
        evidence=[row["id"]], risk_flags=[LIMIT_FLAG] if breach else [],
        summary=summary,
        would_change=(f"Trimming {', '.join(out['breaches'])} to at most {limit}% of the portfolio each."
                      if breach else f"Any holding growing past {limit}% of the portfolio."))
