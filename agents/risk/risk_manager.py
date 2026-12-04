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

Historical risk uses overlapping adjusted closes over the requested period. Volatility is split by holding: each
holding's share is w_i (S w)_i / w'S w for today's weights w and the sample covariance S of daily returns, so the
shares add to 1 and a holding that moves against the rest has a negative share.

What-if trades: a purchase (parse_trade: "add 100 shares of Apple"), or a sale, trim or swap (parse_sale: "trim my
Apple position by half", "sell all my TSM and buy VTI with the proceeds", "sell 10 shares of AAPL", "trim NVDA to 10%").
Sale proceeds are held as cash that earns nothing unless the question names a stock to buy with them, as in
evaluation/answer_key.py. Every trade reports the weights, the single-stock limit, the trading cost, and the
annualized volatility and maximum drawdown before and after the trade over the aligned price history, all logged in
`post_trade`.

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
_FRONTIER = re.compile(r"efficient\s+frontier|optimal\s+(?:portfolio|weights?|allocation|mix)|\boptimi[sz]e\b|"
                       r"\bmax(?:imum|imi[sz]e)?\s+sharpe|minimum[\s-]variance|\bmean[\s-]variance", re.IGNORECASE)
_BETA = re.compile(r"\bbeta\b", re.IGNORECASE)
_VERB = r"(?:add|buy|purchase|get|pick\s+up|put|invest|move|spend)"
_SHARES = re.compile(rf"\b{_VERB}\s+(?:another\s+|an\s+additional\s+)?([1-9][0-9,]*)\s+(?:more\s+|additional\s+)?shares\b",
                     re.IGNORECASE)
_PERCENT = re.compile(rf"\b{_VERB}\s+(?:another\s+|an\s+additional\s+|an\s+extra\s+)?([0-9]+(?:\.[0-9]+)?)\s*%\s+(?:of|more\s+of)\s+my\s+(?:portfolio|money|holdings)\b",
                      re.IGNORECASE)
_DOLLARS = re.compile(rf"\b{_VERB}\s+(?:another\s+|an\s+additional\s+)?\$\s?([0-9][0-9,]*(?:\.[0-9]+)?)\s*(k|m)?\b",
                      re.IGNORECASE)


def parse_trade(question: str, tickers: list[str]) -> dict | None:
    """A what-if purchase in the question: {"ticker", "kind": shares|dollars|percent, "amount"}, or None.

    Recognises "add 100 more shares of Apple", "buy 50 shares of TSLA", "put another 10% of my portfolio into
    Nvidia" and "invest $5,000 in MSFT". The ticker is the one the question names; if it names none or several,
    there is no single trade to price, so the answer is the plain risk answer.
    """
    if not tickers:
        try:
            import routing
            tickers = routing.extract_tickers(question)
        except Exception:
            tickers = []
    if len(set(tickers)) != 1:
        return None
    ticker = tickers[0]
    m = _SHARES.search(question)
    if m:
        return {"ticker": ticker, "kind": "shares", "amount": float(m[1].replace(",", ""))}
    m = _PERCENT.search(question)
    if m and 0 < float(m[1]) <= 100:
        return {"ticker": ticker, "kind": "percent", "amount": float(m[1]) / 100}
    m = _DOLLARS.search(question)
    if m:
        scale = {"k": 1_000, "m": 1_000_000}.get((m[2] or "").lower(), 1)
        value = float(m[1].replace(",", "")) * scale
        if value > 0:
            return {"ticker": ticker, "kind": "dollars", "amount": value}
    return None


_SELL = re.compile(r"\b(?:sell(?:ing)?|trim(?:ming)?|cut(?:ting)?|reduc(?:e|ing)|dump(?:ing)?|unload(?:ing)?|"
                   r"get(?:ting)?\s+rid\s+of|exit(?:ing)?|swap(?:ping)?|replac(?:e|ing))\b", re.IGNORECASE)
_ALL_OUT = re.compile(r"^(?:sell|dump|unload|get|exit|swap|replac)", re.IGNORECASE)   # no amount named: the whole position
_CONNECT = re.compile(r"\s*,?\s*\b(?:and\s+(?:then\s+)?(?:buy|put|invest|move|use|get)|then\s+(?:buy|put)|to\s+buy|"
                      r"buy|into|for|with)\b", re.IGNORECASE)
_NUMBER = r"([0-9][0-9,]*(?:\.[0-9]+)?)"
_FRACTIONS = {"half": 0.5, "a third": 1 / 3, "one third": 1 / 3, "a quarter": 0.25, "one quarter": 0.25}


def _tickers_in(text: str, known: list[str]) -> list[str]:
    """Tickers named in part of a question, in order; limited to `known` when the request already named some."""
    try:
        import routing
        found = routing.extract_tickers(text)
    except Exception:
        found = []
    if known:
        found = [t for t in found if t in known] or [t for t in known
                                                     if re.search(rf"(?<![A-Za-z]){re.escape(t)}(?![A-Za-z])", text, re.I)]
    return list(dict.fromkeys(found))


def parse_sale(question: str, tickers: list[str]) -> dict | None:
    """A what-if sale in the question, or None.

    {"side": "sell", "ticker", "kind": all|fraction|shares|dollars|target, "amount", "buy": ticker or None}.
    fraction is the share of the position sold, target the weight of the whole portfolio to trim down to. "buy" is
    the stock the proceeds go into ("... and buy VTI with the proceeds", "swap Tesla for Microsoft"); without one the
    proceeds stay as cash. A buy named before the sale, a buy with its own amount, or several stocks on one side is
    not a single sale to price, so the answer is the plain risk answer.
    """
    m = _SELL.search(question)
    if not m:
        return None
    first_buy = re.search(rf"\b{_VERB}\b", question, re.IGNORECASE)
    if first_buy and first_buy.start() < m.start():
        return None
    rest = question[m.start():]
    c = _CONNECT.search(rest, m.end() - m.start())
    clause, after = (rest[:c.start()], rest[c.end():]) if c else (rest, "")
    sold = _tickers_in(clause, tickers)
    bought = _tickers_in(after, [t for t in tickers if t not in sold]) if after else []
    if len(sold) != 1 or len(bought) > 1 or (bought and re.search(r"[0-9]", after)):
        return None
    out = {"side": "sell", "ticker": sold[0], "buy": bought[0] if bought else None}
    pct = lambda x: float(x.replace(",", "")) / 100
    if (x := re.search(rf"\b(?:down\s+)?to\s+{_NUMBER}\s*%", clause)) and 0 <= pct(x[1]) < 1:
        return {**out, "kind": "target", "amount": pct(x[1])}
    if (x := re.search(rf"\bby\s+{_NUMBER}\s*%|\b{_NUMBER}\s*%\s+of\s+(?:my|the|its)\b", clause)) \
            and 0 < pct(x[1] or x[2]) <= 1:
        return {**out, "kind": "fraction", "amount": pct(x[1] or x[2])}
    if x := re.search(r"\b(half|a\s+third|one\s+third|a\s+quarter|one\s+quarter)\b", clause, re.IGNORECASE):
        return {**out, "kind": "fraction", "amount": _FRACTIONS[re.sub(r"\s+", " ", x[1].lower())]}
    if (x := re.search(rf"\b{_NUMBER}\s+(?:[A-Za-z.]+\s+)?shares\b", clause)) and float(x[1].replace(",", "")) > 0:
        return {**out, "kind": "shares", "amount": float(x[1].replace(",", ""))}
    if x := re.search(rf"\$\s?{_NUMBER}\s*(k|m)?\b", clause, re.IGNORECASE):
        value = float(x[1].replace(",", "")) * {"k": 1_000, "m": 1_000_000}.get((x[2] or "").lower(), 1)
        return {**out, "kind": "dollars", "amount": value} if value > 0 else None
    if re.search(r"\b(?:all|entire|whole|everything|completely|fully)\b", clause, re.IGNORECASE) \
            or _ALL_OUT.match(m[0]):
        return {**out, "kind": "all", "amount": 1.0}
    return None                     # "trim my Apple" names no amount


def _pct(fraction: float) -> str:
    """A logged fraction as a percent with 2 decimals, rounded half up like the fact checker."""
    return str(Decimal(repr(fraction * 100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _num(x: float, places: str) -> str:
    return str(Decimal(repr(x)).quantize(Decimal(places), rounding=ROUND_HALF_UP))


def portfolio_weights(holdings: list[dict], closes: dict[str, float],
                      weight_limit: float = WEIGHT_LIMIT, cash: float = 0.0) -> dict:
    """Value, weights and concentration of the holdings that have a close. Pure: no data pull, no log.

    holdings: [{"ticker", "shares"}]; closes: {ticker: last close}; cash: uninvested dollars (after a what-if sale),
    which count in the portfolio value, so weights are of the whole portfolio. The concentration index is of the
    invested holdings only. Returns fractions rounded to 6 decimals and dollars rounded to cents.
    Positions are sorted by weight, largest first.
    """
    priced = [h for h in holdings if h["ticker"] in closes]
    if not priced:
        raise ValueError("no holding has a price")
    positions = [{"ticker": h["ticker"], "shares": float(h["shares"]),
                  "last_close": round(float(closes[h["ticker"]]), 2),
                  "value": round(float(h["shares"]) * float(closes[h["ticker"]]), 2)}
                 for h in priced]
    invested = sum(p["value"] for p in positions)
    total = invested + cash
    if invested <= 0:
        raise ValueError("portfolio value is not positive")
    for p in positions:
        p["weight"] = round(p["value"] / total, 6)
    positions.sort(key=lambda p: (-p["weight"], p["ticker"]))

    hhi = sum((p["value"] / invested) ** 2 for p in positions)   # Herfindahl index: 1 = everything in one holding
    top = positions[0]
    extra = {"cash": round(cash, 2), "cash_weight": round(cash / total, 6)} if cash else {}
    return {
        "portfolio_value": round(total, 2), **extra,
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


def historical_risk(holdings: list[dict], histories: dict, cash: float = 0.0) -> dict:
    """Apply today's weights (of holdings plus cash, which earns nothing) to aligned daily adjusted-close returns of
    the holdings. `histories` may hold extra tickers; only the holdings' are used."""
    held = {h["ticker"]: histories[h["ticker"]] for h in holdings}
    prices = pd.concat(held, axis=1, join="inner")
    returns = prices.pct_change(fill_method=None).dropna()
    if len(returns) < 2:
        return {}
    shares = pd.Series({h["ticker"]: h["shares"] for h in holdings})
    values = shares * pd.Series({ticker: close.iloc[-1] for ticker, close in held.items()})
    total = values.sum() + cash
    daily = returns @ (values / total)
    equity = pd.concat([pd.Series([1.0]), (1 + daily).cumprod()], ignore_index=True)
    var = max(0.0, -float(daily.quantile(0.05)))
    out = {
        "volatility": float(daily.std() * sqrt(252)),
        "max_drawdown": float((1 - equity / equity.cummax()).max()),
        "var_95": var,
        "var_95_usd": float(var * total),
        "var_confidence": 0.95,
        "n_daily_returns": len(daily),
        "history_start": prices.index[0].date().isoformat(),
        "history_end": prices.index[-1].date().isoformat(),
    }
    contributions = risk_contributions(returns, values / total)
    if contributions:
        out["risk_contributions"] = contributions
    return out


def risk_contributions(returns: pd.DataFrame, weights: pd.Series) -> dict:
    """{ticker: share of portfolio variance}, largest first, rounded to 6 decimals; {} for one holding or no variance.

    Share_i = w_i (S w)_i / w'S w. The shares add to 1, and with the sample covariance S of the same daily returns,
    w'S w x 252 is the square of the annualized volatility reported beside them."""
    if returns.shape[1] < 2:
        return {}
    w = weights.reindex(returns.columns).astype(float)
    cov = returns.cov()
    total = float(w @ cov @ w)
    if not total > 0:
        return {}
    share = w * (cov @ w) / total
    return {t: round(float(x), 6) for t, x in share.sort_values(ascending=False).items()}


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


def portfolio_beta(holdings: list[dict], histories: dict, log) -> dict:
    """Beta of today's weights on the market, from daily returns on the dates they share with the Ken French factors:
    cov(portfolio - rf, mkt_rf) / var(mkt_rf), as in evaluation/answer_key.py. {} if factors are unavailable."""
    from datalayer.factors import get_factors
    from datalayer.prices import DataUnavailable
    try:
        factors = get_factors(log=log)
    except DataUnavailable:
        return {}
    held = {h["ticker"]: histories[h["ticker"]] for h in holdings}
    returns = pd.concat(held, axis=1, join="inner").pct_change(fill_method=None).dropna()
    shares = pd.Series({h["ticker"]: float(h["shares"]) for h in holdings})
    values = shares * pd.Series({t: s.iloc[-1] for t, s in held.items()})
    aligned = factors.join((returns @ (values / values.sum())).rename("portfolio"), how="inner")
    if len(aligned) < 30 or not aligned.mkt_rf.var() > 0:
        return {}
    return {"beta": round(float((aligned.portfolio - aligned.rf).cov(aligned.mkt_rf) / aligned.mkt_rf.var()), 6),
            "beta_start": aligned.index[0].date().isoformat(), "beta_end": aligned.index[-1].date().isoformat()}


def frontier_summary(f: dict) -> str:
    """Plain sentences for the efficient frontier; every figure is in the logged `frontier` block."""
    now, best, safe = f["current"], f["max_sharpe"], f["min_variance"]
    mix = ", ".join(f"{t} {_pct(w)}%" for t, w in sorted(best["weights"].items(), key=lambda kv: -kv[1]) if w >= 0.005)
    s = [f"Using only the stocks you hold, with no shorting, over {f['n_daily_returns']} daily returns: "
         f"today's mix returned {_pct(now['return'])}% a year at {_pct(now['volatility'])}% volatility "
         f"(return per unit of risk {_num(now['sharpe'], '0.01')}).",
         f"The mix with the best return per unit of risk was {mix}, returning {_pct(best['return'])}% at "
         f"{_pct(best['volatility'])}% volatility ({_num(best['sharpe'], '0.01')}).",
         f"The lowest-risk mix had {_pct(safe['volatility'])}% volatility."]
    if f.get("return_at_current_risk") is not None:
        s.append(f"At today's level of risk the best return on the frontier was {_pct(f['return_at_current_risk'])}%, "
                 f"against {_pct(now['return'])}% for your mix.")
    s.append("This is what the past year rewarded, not a forecast, and it ignores trading costs and your 10% single-stock limit.")
    return " ".join(s)


def _no_numbers(text: str) -> Finding:
    return Finding(agent="risk", stance="neutral", confidence=0.1, summary=text)


def _and_list(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _owner(portfolio: str | None) -> str:
    """How an answer names the portfolio: the sample one by name, a user's own never by its private id."""
    return "The demo portfolio" if portfolio == "demo" else "Your portfolio"


def your_positions(holdings: list[dict], out: dict, asked) -> list[dict]:
    """The user's own position in each stock the question is about, from the saved holdings: shares, weight, what
    was paid and the gain since. Logged with the portfolio row so the answer can quote it. A stock the portfolio
    does not hold gets {"ticker", "held": False}."""
    by_ticker = {p["ticker"]: p for p in out["positions"]}
    paid = {h["ticker"]: h.get("cost_basis") for h in holdings}
    rows = []
    for t in asked:
        p = by_ticker.get(t)
        if p is None:
            rows.append({"ticker": t, "held": False})
            continue
        row = {"ticker": t, "held": True, "shares": p["shares"], "weight": p["weight"], "last_close": p["last_close"],
               "value": p["value"]}
        basis = paid.get(t)
        if basis is not None and float(basis) > 0:
            cost = round(float(basis) * p["shares"], 2)
            row.update({"cost_basis": round(float(basis), 2), "cost_value": cost,
                        "gain_usd": round(p["value"] - cost, 2), "gain_pct": round(p["value"] / cost - 1, 6)})
        rows.append(row)
    return rows


def position_lines(rows: list[dict]) -> str:
    """One sentence per asked stock, quoting the user's own holding so they can see it was read."""
    out = []
    for r in rows:
        if not r["held"]:
            out.append(f"You hold no {r['ticker']} in this portfolio.")
            continue
        n = f"{r['shares']:,.4f}".rstrip("0").rstrip(".")
        s = (f"You hold {n} {r['ticker']} shares worth ${r['value']:,.2f} at ${r['last_close']:,.2f}, "
             f"{_pct(r['weight'])}% of the portfolio")
        if "cost_basis" in r:
            verb = "gain" if r["gain_usd"] >= 0 else "loss"
            s += (f"; you paid ${r['cost_basis']:,.2f} a share (${r['cost_value']:,.2f} in all), so the position "
                  f"shows a {verb} of ${abs(r['gain_usd']):,.2f} ({_pct(abs(r['gain_pct']))}%) before tax")
        else:
            s += "; no purchase price is saved for it, so I cannot say what it has gained"
        out.append(s + ".")
    return " ".join(out)


def _summary(portfolio: str, out: dict) -> str:
    pos, limit = out["positions"], _pct(out["weight_limit"]).rstrip("0").rstrip(".")
    # "latest price", not "close": during market hours the last bar is still moving
    # The saved name is the browser's private id (frontend/js/store.js, "p-" + 32 hex digits). Anyone who knows it can
    # read or replace the portfolio, so it never goes into answer text; the name the user typed stays in the browser.
    n = len(out["positions"])
    s = [f"{_owner(portfolio)} of {n} holding{'s' if n != 1 else ''} is worth ${out['portfolio_value']:,.2f} at the "
         f"latest prices ({out['as_of']})."]
    if out.get("your_positions"):
        s.append(position_lines(out["your_positions"]))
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
        if out.get("risk_contributions"):
            rc, weight = out["risk_contributions"], {p["ticker"]: p["weight"] for p in pos}
            parts = [f"{t} {_pct(x)}%" + (" (it moved against the rest, lowering the total)" if x < 0 else "")
                     for t, x in rc.items()]
            top = next(iter(rc))
            s.append(f"Share of that volatility by holding: {', '.join(parts)}. {top} is {_pct(weight[top])}% of the "
                     f"value and {_pct(rc[top])}% of the volatility.")
        s.append(f"Historical 95% one-day Value at Risk was ${out['var_95_usd']:,.2f} "
                 f"({_pct(out['var_95'])}% of portfolio value). Losses can exceed this estimate.")
        if "spy_return" in out:
            s.append(f"Over the same dates ({out['return_start']} to {out['return_end']}) your current holdings "
                     f"returned {_pct(out['portfolio_return'])}%, against {_pct(out['spy_return'])}% for SPY.")
        if "beta" in out:
            s.append(f"Your portfolio's beta against the market was {_num(out['beta'], '0.01')}, from daily returns "
                     f"on the dates it shares with the Ken French factors ({out['beta_start']} to {out['beta_end']}).")
        elif out.get("beta_requested"):
            s.append("I could not compute the portfolio's beta because the market factor data was unavailable.")
    else:
        s.append("I need sufficient overlapping price history for every holding to estimate portfolio volatility and Value at Risk.")
    return " ".join(s)


def _shares(x: float) -> str:
    x = round(float(x), 2)
    return f"{int(x):,}" if x.is_integer() else f"{x:,.2f}"


def _risk_change(before: dict, after: dict) -> str:
    """Volatility and maximum drawdown before and after a trade; every figure is logged."""
    if "volatility" not in before or not after:
        return " I need enough overlapping price history for every stock held after the trade to compare its risk."
    pv, av = _pct(before["volatility"]), _pct(after["volatility"])
    verdict = "riskier" if float(av) > float(pv) else "less risky" if float(av) < float(pv) else "about as risky"
    return (f" Annualized volatility would go from {pv}% before the trade to {av}% after it, and maximum drawdown "
            f"from {_pct(before['max_drawdown'])}% to {_pct(after['max_drawdown'])}% (after the trade over "
            f"{after['history_start']} to {after['history_end']}), so by volatility the portfolio would be {verdict}.")


def what_if(trade: dict, holdings: list[dict], histories: dict, closes: dict, out: dict, log, period: str,
            weight_limit: float) -> tuple[str, list[str] | None]:
    """Price a what-if purchase or sale, log it in out["post_trade"] and describe it.

    Returns (summary, breaches after the trade), or (summary, None) to keep today's breaches.
    """
    limit = _pct(weight_limit).rstrip("0").rstrip(".")
    sale = trade.get("side") == "sell"
    t = trade["ticker"]
    buy = trade.get("buy") if sale else t
    wanted = [x for x in dict.fromkeys((t, buy)) if x]
    need = [x for x in wanted if x not in histories]
    if need:
        extra, _ = fetch_histories(need, log, period)
        histories = {**histories, **extra}
        closes = {**closes, **{k: v.iloc[-1] for k, v in extra.items()}}
    if out["missing"] or any(x not in closes for x in wanted):
        return (f" I need prices for {' and '.join(wanted)} and all portfolio holdings to assess the proposed "
                f"{'trade' if sale else 'purchase'}.", [])
    before = portfolio_weights(holdings, closes, weight_limit)
    bps = one_way_bps() / 10_000

    if not sale:
        total_before = before["portfolio_value"]
        price = float(closes[t])
        if trade["kind"] == "shares":
            added = trade["amount"]
        elif trade["kind"] == "percent":
            added = total_before * trade["amount"] / price
        else:
            added = trade["amount"] / price
        held = any(h["ticker"] == t for h in holdings)
        proposed = ([dict(h, shares=h["shares"] + added) if h["ticker"] == t else h for h in holdings]
                    if held else [*holdings, {"ticker": t, "shares": added}])
        projected = portfolio_weights(proposed, closes, weight_limit)
        position = next(p for p in projected["positions"] if p["ticker"] == t)
        value = added * price
        added_out = int(added) if float(added).is_integer() else round(added, 2)
        post_risk = historical_risk(proposed, histories)
        out["post_trade"] = {"side": "buy", "ticker": t, "added_shares": added_out, **projected,
                             "trade_value": round(value, 2), "trade_cost_usd": round(trade_cost(value), 2),
                             "trade_cost_fraction": bps, "risk": post_risk}
        limit_result = "above" if t in projected["breaches"] else "at or below"
        if trade["kind"] == "shares":
            lead = f" Assuming the {added_out} additional {t} shares are funded with new cash, "
        else:
            lead = (f" Assuming ${value:,.2f} of new cash is put into {t} "
                    f"(about {added_out:,} shares at the latest price), ")
        text = (f"{lead}{t} would be {_pct(position['weight'])}% of the portfolio, "
                f"{limit_result} the {limit}% single-stock limit. "
                f"Buying them is about ${value:,.2f}; at an assumed trading cost of "
                f"{_pct(bps)}% that costs about ${trade_cost(value):,.2f}.")
        if trade["kind"] == "percent":
            current = next((p["weight"] for p in before["positions"] if p["ticker"] == t), 0.0)
            reallocated = round(current + trade["amount"], 6)
            out["post_trade"]["reallocated_weight"] = reallocated
            text += (f" If the money came from selling other holdings instead, {t} would be "
                     f"{_pct(reallocated)}% of the portfolio.")
        return text + _risk_change(out, post_risk), projected["breaches"]

    kind, amount = trade["kind"], trade["amount"]
    held = sum(float(h["shares"]) for h in holdings if h["ticker"] == t)
    out["post_trade"] = {"side": "sell", "ticker": t, "kind": kind, "requested": amount}
    if held <= 0:
        return f" {_owner(out['portfolio'])} holds no {t}, so there is nothing to sell.", None
    price, total = float(closes[t]), before["portfolio_value"]
    sold = {"all": held, "fraction": held * amount, "shares": min(amount, held),
            "dollars": min(amount / price, held), "target": max(0.0, held - amount * total / price)}[kind]
    if sold <= 0:
        weight = next(p["weight"] for p in before["positions"] if p["ticker"] == t)
        return (f" {t} is {_pct(weight)}% of the portfolio, already at or below {_pct(amount)}%, "
                f"so there is nothing to trim.", None)
    remaining = 0.0 if sold >= held - 1e-9 else held - sold
    sale_value = sold * price
    proposed = [dict(h, shares=remaining) if h["ticker"] == t else h for h in holdings]
    proposed = [h for h in proposed if h["shares"] > 0]
    cash, bought = sale_value, 0.0
    if buy:
        bought, cash = sale_value / float(closes[buy]), 0.0
        if any(h["ticker"] == buy for h in proposed):
            proposed = [dict(h, shares=h["shares"] + bought) if h["ticker"] == buy else h for h in proposed]
        else:
            proposed = [*proposed, {"ticker": buy, "shares": bought}]
    cost = trade_cost(sale_value) + (trade_cost(sale_value) if buy else 0.0)
    out["post_trade"].update({"sold_shares": round(sold, 6), "sale_value": round(sale_value, 2),
                              "bought_ticker": buy, "bought_shares": round(bought, 6),
                              "trade_cost_usd": round(cost, 2), "trade_cost_fraction": bps})
    capped = (f" You hold {_shares(held)} {t} shares, so that is the most that can be sold."
              if kind in ("shares", "dollars") and remaining == 0 and sold < (amount if kind == "shares"
                                                                             else amount / price) else "")
    if not proposed:
        out["post_trade"].update({"cash": round(cash, 2), "cash_weight": 1.0, "risk": {}})
        return (f" Selling all {_shares(sold)} {t} shares (about ${sale_value:,.2f}) would leave the portfolio "
                f"entirely in cash, with no market risk left.{capped}", [])
    projected = portfolio_weights(proposed, closes, weight_limit, cash=cash)
    post_risk = historical_risk(proposed, histories, cash=cash)
    out["post_trade"].update({**projected, "risk": post_risk})
    w = {p["ticker"]: p["weight"] for p in projected["positions"]}
    text = (f" Selling {'all ' if remaining == 0 else ''}{_shares(sold)} {t} shares (about ${sale_value:,.2f} at "
            f"the latest price)")
    if buy:
        text += (f" and buying about {_shares(bought)} {buy} shares with the proceeds, {buy} would be "
                 f"{_pct(w[buy])}% of the portfolio")
    else:
        text += (f" and holding the proceeds as cash, cash would be {_pct(projected['cash_weight'])}% of the "
                 f"portfolio")
    text += f" and {t} {_pct(w[t])}%." if t in w else f" and {t} would leave it."
    b = projected["breaches"]
    text += (f" No holding would be over the {limit}% single-stock limit." if not b else
             f" {b[0] if len(b) == 1 else ', '.join(b[:-1]) + ' and ' + b[-1]} would {'each ' if len(b) > 1 else ''}"
             f"be over the {limit}% single-stock limit.")
    text += (f"{capped} At an assumed trading cost of {_pct(bps)}% per trade, {'selling and buying' if buy else 'selling'} "
             f"costs about ${cost:,.2f}, which the figures above leave out.")
    return text + _risk_change(out, post_risk), b


def risk_manager(req: Request, log, period: str = PERIOD,
                 weight_limit: float = WEIGHT_LIMIT) -> Finding:
    """Specialist entry point: (Request, log) -> Finding."""
    from datalayer.holdings import get_holdings
    portfolio = req.portfolio or DEFAULT_PORTFOLIO
    holdings = get_holdings(portfolio, log)
    if not holdings:
        return _no_numbers(f"I have no holdings saved for {_owner(portfolio).lower()}, so I cannot assess its risk.")

    histories, missing = fetch_histories([h["ticker"] for h in holdings], log, period)
    if not histories:
        return _no_numbers(f"I could not get prices for any holding in {_owner(portfolio).lower()}, "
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
            if _BETA.search(req.question):
                out.update(portfolio_beta(holdings, histories, log) or {"beta_requested": True})

    trade_summary = ""
    breaches = out["breaches"]
    trade = parse_sale(req.question, req.tickers) or parse_trade(req.question, req.tickers)
    asked = set(req.tickers) | ({trade.get("ticker"), trade.get("buy")} if trade else set())
    asked.discard(None)
    out["n_holdings"] = len(out["positions"])
    if asked:
        out["your_positions"] = your_positions(holdings, out, sorted(asked))
    if trade:
        trade_summary, after = what_if(trade, holdings, histories, closes, out, log, period, weight_limit)
        if after is not None:
            breaches = after
    if _FRONTIER.search(req.question) and not missing and len(histories) > 1:
        from frontier import efficient_frontier
        prices_ = pd.concat(histories, axis=1, join="inner")
        found = efficient_frontier(prices_.pct_change(fill_method=None).dropna(),
                                   {p["ticker"]: p["weight"] for p in out["positions"]})
        if found:
            out["frontier"] = found
            trade_summary += " " + frontier_summary(found)
    row = log.record("portfolio_weights", {"portfolio": portfolio, "period": period,
                                           "weight_limit": weight_limit},
                     out, run_id=req.run_id, source="agent", as_of_date=out["as_of"], derived=True)

    # Rule 1 is "if a move breaks the user's limits" (plan, 16 Oct). A question about one stock, or a trade in it, is
    # judged on that stock: an existing breach in another holding is reported but does not object to this question.
    # A question that names no stock is about the whole portfolio, so every breach counts.
    relevant = [t for t in breaches if t in asked] if asked else list(breaches)
    breach = bool(relevant)
    limit = _pct(weight_limit).rstrip("0").rstrip(".")
    unrelated = ""
    if breaches and not relevant:
        unrelated = (f" {_and_list(sorted(asked))} {'is' if len(asked) == 1 else 'are'} not among the holdings over "
                     f"the limit, so this question does not raise a limit objection; the existing breach stands on "
                     f"its own.")
    return Finding(
        agent="risk", stance="bearish" if breach else "neutral",
        confidence=0.6 if missing else 0.9,       # weights of a partial portfolio are less certain
        evidence=[row["id"]], risk_flags=[LIMIT_FLAG] if breach else [],
        summary=_summary(portfolio, out) + trade_summary + unrelated,
        would_change=(f"Trimming {', '.join(breaches)} to at most {limit}% of the portfolio"
                      f"{' each' if len(breaches) > 1 else ''}."
                      if breach else f"{_and_list(sorted(asked))} growing past {limit}% of the portfolio." if unrelated
                      else f"Any holding growing past {limit}% of the portfolio."))
