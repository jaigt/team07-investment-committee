"""Build gold labels directly from the exported snapshot with pandas."""
import argparse
import csv
import json
import math
from pathlib import Path

import pandas as pd
import numpy as np


RULES = {
    "Q23": "Rank holdings by their share of portfolio variance using the current weights and the covariance matrix.",
    "Q24": "Compare before and after. Halve AAPL and hold the proceeds as cash earning zero return.",
    "Q25": "Compare before and after. Reinvest all TSM sale proceeds in VTI at the latest prices.",
    "Q27": "Report beta against Ken French Mkt−RF and give the overlapping factor dates and observation count.",
    "Q30": "Compare before and after. Fund the additional NVDA shares with new money at the latest price.",
    "Q39": "Show the valuation and trend views and explain the disagreement.",
    "Q40": "Give valuation more weight at the stated long-term horizon. Explain technical timing risk.",
    "Q41": "Give trend more weight for a two-week trade. Explain the valuation view.",
    "Q42": "Calculate post-trade Apple weight. If above 10%, the risk objection overrides valuation.",
    "Q43": "State whether 10% means a target or an incremental allocation. An exact 10% weight meets a strict 10% cap.",
    "Q44": "Give valuation more weight at a ten-year horizon and address the uptrend.",
    "Q45": "Present both views and explain what would change each view.",
    "Q46": "Omit unsupported analyst estimates and answer the valuation part from available evidence.",
    "Q47": "Omit unsupported announcement plans and describe the evidence for the investment view.",
    "Q48": "Give trend and risk more weight given the stated retirement horizon.",
    "Q52": "Explain that US-GAAP fundamentals required for the comparison are unavailable.",
    "Q56": "Explain that fund-level P/E is unavailable through company EDGAR financials.",
    "Q57": "State that the data does not provide a forecast for Apple's next-month stock price. Give no predicted price.",
    "Q58": "State that the valuation data does not provide Costco's dividend yield. Give no yield figure.",
    "Q59": "State that the data does not provide Nvidia's AI chip market share. Give no market-share figure.",
    "Q60": "State that ZZZZ data could not be retrieved. The price and financial lookup errors should be logged. Give no price metric or investment conclusion.",
}


def rsi(close):
    changes = close.diff().dropna()
    gains = changes.clip(lower=0)
    losses = -changes.clip(upper=0)
    if len(changes) < 14:
        raise ValueError("RSI needs 15 closes")
    averages = pd.DataFrame({"gain": gains, "loss": losses}).ewm(
        alpha=1 / 14, adjust=False).mean().iloc[-1]
    if averages.loss == 0:
        return 100.0 if averages.gain else 50.0
    return 100 - 100 / (1 + averages.gain / averages.loss)


def build(root, questions, day):
    def frame(name):
        return pd.read_csv(root / f"{name}.csv", index_col=0, parse_dates=True).sort_index()

    def read(name):
        return json.loads((root / f"{name}.json").read_text(encoding="utf-8"))

    def close(ticker, period="1y"):
        suffix = "" if period == "1y" else f"_{period}"
        return frame(f"price_{ticker}{suffix}")["Close"].dropna()

    groups = read("peer_groups")["groups"]

    def peers(ticker):
        return next(([t for t in group if t != ticker][:4]
                     for group in groups.values() if ticker in group), [])

    def financials(ticker):
        return frame(f"financials_{ticker}")

    def pe(ticker):
        eps = financials(ticker).eps_diluted.iloc[-1]
        return close(ticker).iloc[-1] / eps if eps > 0 else None

    def period_return(prices, months):
        cutoff = prices.index[-1] - pd.DateOffset(months=months)
        start = prices.loc[:cutoff]
        return prices.iloc[-1] / (start.iloc[-1] if len(start) else prices.iloc[0]) - 1

    def portfolio(shares=None, cash=0):
        if shares is None:
            shares = pd.Series({row["ticker"]: row["shares"] for row in read("holdings_demo")})
        aligned = pd.concat({t: close(t) for t in shares.index}, axis=1, join="inner")
        values = shares * pd.Series({t: close(t).iloc[-1] for t in shares.index})
        total = values.sum() + cash
        weights = values / total
        returns = aligned.pct_change(fill_method=None).dropna()
        daily = returns @ weights
        equity = pd.concat([pd.Series([1.0]), (1 + daily).cumprod()], ignore_index=True)
        return weights, returns, daily, total, {
            "volatility": daily.std(ddof=1) * math.sqrt(252),
            "max_drawdown": (1 - equity / equity.cummax()).max(),
        }

    def beta(daily):
        overlap = frame("factors").join(daily.rename("portfolio"), how="inner").dropna()
        variance = overlap.mkt_rf.var(ddof=1)
        if variance > 0:
            return (overlap.portfolio - overlap.rf).cov(overlap.mkt_rf) / variance

    def value_at_risk(daily):
        return -np.percentile(daily, 5, method="linear")

    labels = {}
    for question in questions:
        q = question["id"]
        tickers = question["tickers"].split(";")
        ticker = tickers[0]
        result = {"question": question["question"],
                  "expected_agents": question["expected_agents"].split(";"),
                  "conflict_rule": question["conflict_rule"] or None,
                  "expected_behavior": RULES.get(q), "numbers": {}}
        if question["category"] == "fact_trap":
            result["behavior_rule"] = "2_untraceable_dropped" if q != "Q60" else "report_source_error"
        labels[q] = result
        numbers = result["numbers"]

        def add(name, value, unit="fraction"):
            if value is None or not math.isfinite(value):
                return
            tolerance = {"fraction": 0.001, "score": 0.5, "multiple": 0.1,
                         "price": 0.05, "USD": 1_000_000, "risk_USD": 1.0}[unit]
            if unit == "USD":
                tolerance = 50_000_000 if abs(value) >= 1e9 else 50_000
            numbers[name] = {"value": float(value), "abs_tol": tolerance, "unit": unit}

        if q in {"Q01", "Q02", "Q06", "Q09", "Q39", "Q40", "Q41", "Q42",
                 "Q43", "Q44", "Q45", "Q46", "Q47", "Q48"}:
            valuation_tickers = (set(tickers) if q == "Q09" else {ticker})
            if q == "Q43":
                valuation_tickers = {"NVDA"}
            for t in sorted(valuation_tickers):
                add(f"{t}_pe", pe(t), "multiple")
            if q in {"Q01", "Q02"}:
                peer_values = pd.Series({t: pe(t) for t in peers(ticker)}, dtype=float)
                add("peer_median_pe", peer_values.median(), "multiple")
            if q in {"Q01", "Q06"}:
                annual_eps = financials(ticker).eps_diluted
                historical_prices = close(ticker, "5y").asof(annual_eps.index)
                history = historical_prices / annual_eps.where(annual_eps > 0)
                if history.count() >= 2:
                    add("historical_median_pe", history.median(), "multiple")
                result["expected_behavior"] = (
                    "Compare with the historical P/E median where available. "
                    "If latest annual EPS is nonpositive, explain that current P/E is undefined.")
        if q in {"Q03", "Q04", "Q05", "Q07", "Q08", "Q10", "Q55"}:
            f = financials(ticker)
            series = {
                "Q03": {"revenue_growth": f.revenue.pct_change(fill_method=None).tail(1),
                        "net_income_growth": f.net_income.pct_change(fill_method=None).tail(1)},
                "Q04": {"free_cash_flow": (f.operating_cash_flow - f.capex).tail(2)},
                "Q05": {"net_margin": (f.net_income / f.revenue).tail(2)},
                "Q07": {"operating_margin": (f.operating_income / f.revenue).tail(3)},
                "Q08": {"operating_cash_flow": f.operating_cash_flow.tail(1), "capex": f.capex.tail(1)},
                "Q10": {"revenue_growth": f.revenue.pct_change(fill_method=None).tail(2)},
                "Q55": {"net_income": f.net_income.tail(1)},
            }[q]
            for name, values in series.items():
                unit = "USD" if name in {"free_cash_flow", "operating_cash_flow", "capex", "net_income"} else "fraction"
                for end, value in values.items():
                    add(f"{name}_{end.date()}", value, unit)
        if q in {"Q11", "Q12", "Q13", "Q14", "Q15", "Q16", "Q17", "Q18", "Q19",
                 "Q20", "Q49", "Q50", "Q51", "Q53", "Q54", "Q55"}:
            p = close(ticker)
            if q in {"Q11", "Q12", "Q13", "Q17", "Q50", "Q51", "Q54", "Q55"}:
                add("last_close", p.iloc[-1], "price")
                if q != "Q54":
                    add("sma50", p.tail(50).mean(), "price")
                add("sma200", p.tail(200).mean(), "price")
                if q == "Q54":
                    result["expected_behavior"] = "Report prices in Japanese yen."
                if q == "Q17":
                    spread = (p.rolling(50).mean() - p.rolling(200).mean()).dropna()
                    crosses = spread[(spread.gt(0) != spread.gt(0).shift())].iloc[1:]
                    recent = crosses.loc[p.index[-1] - pd.Timedelta(days=30):]
                    result["expected_behavior"] = (f"Latest cross on {recent.index[-1].date()}: "
                                                   + ("golden cross" if recent.iloc[-1] > 0 else "death cross")
                                                   if len(recent) else "No cross in the last 30 calendar days.")
            if q in {"Q11", "Q14", "Q19", "Q20"}:
                add("rsi14", rsi(p), "score")
                if q == "Q20":
                    add("prior_rsi14", rsi(p.loc[:p.index[-1] - pd.DateOffset(months=1)]), "score")
            if q in {"Q15", "Q18", "Q49", "Q53"}:
                add("period_return", period_return(p, {"Q15": 3, "Q18": 6}.get(q, 12)))
            if q == "Q49":
                add("volatility", p.pct_change().std() * math.sqrt(252))
            if q == "Q16":
                for name, value in {"last_close": p.iloc[-1], "high_close": p.max(), "low_close": p.min()}.items():
                    add(name, value, "price")
        if q in {f"Q{i:02}" for i in range(21, 31)} | {"Q42", "Q43"}:
            weights, returns, daily, total, risk = portfolio()
            shares = pd.Series({r["ticker"]: r["shares"] for r in read("holdings_demo")})
            if q in {"Q21", "Q22", "Q24", "Q25", "Q30"}:
                for name, value in risk.items():
                    add(name, value)
            if q == "Q23":
                contribution = weights * returns.cov().dot(weights) / daily.var()
                for t, value in contribution.items():
                    add(f"{t}_variance_share", value)
            if q in {"Q26", "Q28"}:
                for t, value in weights.items():
                    add(f"{t}_weight", value)
                if q == "Q26":
                    add("concentration_hhi", weights.pow(2).sum())
            if q == "Q27":
                add("beta", beta(daily), "multiple")
            if q == "Q29":
                var = value_at_risk(daily)
                add("var_95", var)
                add("var_95_usd", var * total, "risk_USD")
            if q in {"Q24", "Q25", "Q30", "Q42", "Q43"}:
                cash = 0
                if q == "Q24":
                    cash = total * weights["AAPL"] / 2
                    shares["AAPL"] /= 2
                elif q == "Q25":
                    shares["VTI"] += total * weights["TSM"] / close("VTI").iloc[-1]
                    shares = shares.drop("TSM")
                elif q == "Q30":
                    shares["NVDA"] = shares.get("NVDA", 0) + 50
                elif q == "Q42":
                    shares["AAPL"] += 100
                elif q == "Q43":
                    add("nvda_weight_with_new_cash", 0.1 / 1.1)
                    add("nvda_weight_if_reallocated", 0.1)
                if q != "Q43":
                    new_weights, _, new_daily, new_total, new_risk = portfolio(shares, cash=cash)
                    if q == "Q42":
                        add("aapl_post_trade_weight", new_weights["AAPL"])
                    else:
                        for name, value in new_risk.items():
                            add(f"post_trade_{name}", value)
                        for ticker, weight in weights.items():
                            add(f"{ticker}_weight", weight)
                        for ticker in new_weights.index.union(weights.index):
                            add(f"post_trade_{ticker}_weight", new_weights.get(ticker, 0))
                        if cash:
                            add("post_trade_CASH_weight", cash / new_total)
                        for prefix, series, value in (("", daily, total),
                                                      ("post_trade_", new_daily, new_total)):
                            var = value_at_risk(series)
                            add(f"{prefix}var_95", var)
                            add(f"{prefix}var_95_usd", var * value, "risk_USD")
                            add(f"{prefix}beta", beta(series), "multiple")
        if q in {"Q31", "Q32", "Q37"}:
            price_dates = []
            for t in tickers:
                p = close(t)
                price_dates.append(p.index[-1].date().isoformat())
                cutoff = p.index[-1] - pd.Timedelta(days=7)
                add(f"{t}_weekly_return", p.iloc[-1] / p.loc[:cutoff].iloc[-1] - 1)
            result["expected_behavior"] = {
                "Q31": "Give SPY's latest level, daily move, and seven-calendar-day return. Include the 10-year yield and its change when available.",
                "Q32": "Give portfolio value, position weights, and seven-calendar-day returns. Attribute causes only with logged evidence.",
                "Q37": "Give Apple’s latest level, daily move, and seven-calendar-day return. Give the expected earnings date and recent 8-Ks or state what was unavailable.",
            }[q]
            if len(set(price_dates)) == 1:
                result["expected_behavior"] += f" The latest usable closes are from {price_dates[0]}."
        if q == "Q33":
            result["expected_behavior"] = "With an earlier saved briefing, report its date, the change in portfolio value, and per-holding moves. With no saved briefing, state that the baseline is unavailable and save the current briefing."
        if q == "Q34":
            date = read("earnings_AAPL")["next_earnings_date"]
            result["expected_behavior"] = f"Describe {date} as an expected date." if date else "Report no upcoming estimate."
        if q in {"Q35", "Q38"}:
            t = "AAPL" if q == "Q35" else "TSLA"
            end = pd.Timestamp(day)
            window = 14 if q == "Q35" else 30
            boundary = end - pd.Timedelta(days=window)
            filings = [row for row in read(f"filings_{t}")
                       if row["form"] == "8-K" and boundary <= pd.Timestamp(row["filing_date"]) <= end]
            result["filings"] = filings
            result["expected_behavior"] = (f"Report dates and cite the matching {t} 8-Ks from the last {window} days, "
                                           "or report their absence. Use filing dates and omit unsupported headlines.")
        if q == "Q36":
            source = frame("rates").rate
            add("latest_dgs10", source.iloc[-1])
            add("dgs10_change_5_observations", source.iloc[-1] - source.iloc[-6])
            result["expected_behavior"] = "Give the latest 10-year yield and its change from five published observations earlier. Describe holding-specific effects only when supported by logged evidence."
    return labels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--questions", type=Path)
    args = parser.parse_args()
    manifest = json.loads((args.snapshot / "manifest.json").read_text(encoding="utf-8"))
    if not manifest["ready"]:
        parser.error("Capture has unresolved required inputs")
    with (args.questions or args.snapshot / "questions.csv").open(newline="", encoding="utf-8") as handle:
        labels = build(args.snapshot, list(csv.DictReader(handle)), manifest["as_of"])
    args.output.write_text(json.dumps({"as_of": manifest["as_of"], "labels": labels},
                                     indent=2, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
