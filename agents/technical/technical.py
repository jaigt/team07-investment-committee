"""Technical analyst: trend, momentum and mean-reversion signals from daily prices.

Python computes every number and logs it (derived=True); the Finding summary only
repeats logged values, so the fact checker can verify each one. Percent figures are
logged as fractions (0.052 = 5.2%), following the log's units rule.

    technical(Request, log) -> Finding          # the specialist the lead analyst calls
    technical_snapshot(prices, ticker) -> dict  # pure computation, no I/O

Signals (numbers first; chart patterns are described but do not move the stance)
  momentum   : 50/200-day trend, 6-month and 12-1 month returns, nearness to the 52-week high, MACD sign
  reversion  : contrarian read of the 5-day and 1-month returns and RSI-14 (computed and logged, weight 0)
  risk       : realised volatility, deepest drop from a peak in the past year, volume against its norm
The stance comes from momentum alone. The contrarian read is still computed and logged but has weight 0, because it
showed no relation to later returns in testing. HORIZON_WEIGHTS is a plain table, so a fitted weighting can replace it
later; the horizon currently sets only the chart frame that patterns are read on.
"""
from __future__ import annotations

import math
import re

import pandas as pd

from common.contract import Finding, Request
from patterns import detect_patterns, pattern_score

# (momentum weight, reversion weight). The contrarian read is switched off: in testing (evaluation/signal_components.py)
# the 1-month return and RSI showed no relation to what a stock did next, so they are reported as numbers but do not
# drive the stance. The horizon still sets the chart frame the patterns are read on.
HORIZON_WEIGHTS = {"short": (1.0, 0.0), "medium": (1.0, 0.0), "long": (1.0, 0.0)}
DEFAULT_HORIZON = "medium"
# Which chart each horizon reads: (bars, weekly?, swing size, plain description). Short and medium use daily bars,
# long uses weekly bars, so a long-term holder sees the big swings and not the noise.
FRAMES = {"short": (130, False, 0.03, "daily chart for the past six months"),
          "medium": (504, False, 0.05, "daily chart for the past two years"),
          "long": (260, True, 0.10, "weekly chart for the past five years")}
HISTORY_PERIOD = "5y"   # enough daily history to build every frame from one download
STANCE_BAND = 0.15      # |score| below this is neutral
PATTERN_WEIGHT = 0.0    # patterns are described (levels, breakouts) but do not move the stance: only breakouts showed any edge
TREND_CLEAR = 0.3       # a momentum score this far from zero is a clear trend that a short-term bounce cannot overturn
MIN_DAYS = 60           # fewer closes than this and we decline to give a view


def sma(close: pd.Series, n: int) -> float | None:
    return float(close.iloc[-n:].mean()) if len(close) >= n else None


def rsi(close: pd.Series, n: int = 14) -> float | None:
    """Wilder's RSI. A series that only rises gives 100; one that never moves gives 50."""
    if len(close) <= n:
        return None
    delta = close.diff().dropna()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean().iloc[-1]
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean().iloc[-1]
    if loss == 0:
        return 50.0 if gain == 0 else 100.0
    return float(100 - 100 / (1 + gain / loss))


def macd_hist(close: pd.Series) -> float | None:
    if len(close) < 35:
        return None
    macd = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
    return float((macd - macd.ewm(span=9, adjust=False).mean()).iloc[-1])


def period_return(close: pd.Series, n: int) -> float | None:
    """Return over the last n trading days, as a fraction."""
    return float(close.iloc[-1] / close.iloc[-1 - n] - 1) if len(close) > n else None


def daily_vol(close: pd.Series, n: int) -> float | None:
    """Annualised standard deviation of daily returns over the last n days."""
    if len(close) <= n:
        return None
    return float(close.pct_change().iloc[-n:].std() * 252 ** 0.5)


def max_drawdown(close: pd.Series, n: int = 252) -> float | None:
    """Deepest fall from a running peak over the last n days, as a negative fraction."""
    if len(close) < 20:
        return None
    w = close.iloc[-n:]
    return float((w / w.cummax() - 1).min())


def typical_month_move(close: pd.Series) -> float | None:
    """One standard deviation of a month's move, from the blend of recent (1-month) and long (1-year) volatility.
    Volatility is the one number here that tested well: it predicts how bumpy the next quarter is."""
    recent, longer = daily_vol(close, 21), daily_vol(close, 252)
    if recent is None:
        return None
    blend = recent if longer is None else 0.5 * (recent + longer)
    return float(blend * (21 / 252) ** 0.5)


def momentum_12_1(close: pd.Series) -> float | None:
    """Return from 12 months ago to 1 month ago. The latest month is skipped on purpose: it tends to reverse."""
    return float(close.iloc[-22] / close.iloc[-253] - 1) if len(close) > 253 else None


def volume_ratio(prices: pd.DataFrame) -> float | None:
    """Average volume of the last 20 days against the last 100 days."""
    if "Volume" not in prices:
        return None
    v = prices["Volume"].dropna()
    return float(v.tail(20).mean() / v.tail(100).mean()) if len(v) >= 100 and v.tail(100).mean() > 0 else None


def _sign(x: float) -> float:
    return (x > 0) - (x < 0)


def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


def technical_snapshot(prices: pd.DataFrame, ticker: str) -> dict:
    """All indicators for one ticker. Missing windows come back as None."""
    close = prices["Close"].dropna()

    def r(x: float | None, d: int) -> float | None:
        return None if x is None else round(float(x), d)

    return {
        "ticker": ticker,
        "as_of": close.index[-1].strftime("%Y-%m-%d"),
        "n_days": int(len(close)),
        "close": r(close.iloc[-1], 2),
        "sma_50": r(sma(close, 50), 2),
        "sma_200": r(sma(close, 200), 2),
        "rsi_14": r(rsi(close), 1),
        "macd_hist": r(macd_hist(close), 4),
        "ret_5d": r(period_return(close, 5), 4),
        "ret_21d": r(period_return(close, 21), 4),
        "ret_126d": r(period_return(close, 126), 4),
        "ret_12_1": r(momentum_12_1(close), 3),
        "from_52w_high": r(float(close.iloc[-1] / close.iloc[-252:].max() - 1) if len(close) >= 100 else None, 3),
        "above_sma_200": r(float(close.iloc[-1] / sma(close, 200) - 1) if len(close) >= 200 else None, 3),
        "vol_21d": r(daily_vol(close, 21), 3),
        "vol_1y": r(daily_vol(close, 252), 3),
        "max_drawdown_1y": r(max_drawdown(close), 3),
        "volume_ratio": r(volume_ratio(prices), 2),
        "typical_month_move": r(typical_month_move(close), 3),
    }


def signal_scores(snap: dict) -> tuple[float, float]:
    """(momentum, reversion), each in [-1, 1]. Positive = bullish."""
    slow = snap["sma_200"] if snap["sma_200"] is not None else snap["sma_50"]
    fast = snap["sma_50"] if snap["sma_200"] is not None else snap["close"]
    trend = _sign(fast - slow) if fast is not None and slow is not None else 0.0
    r126 = snap["ret_126d"] if snap["ret_126d"] is not None else snap["ret_21d"]
    parts = [(0.30, trend if fast is not None and slow is not None else None),
             (0.20, math.tanh(r126 / 0.2) if r126 is not None else None),
             (0.20, math.tanh(snap["ret_12_1"] / 0.3) if snap.get("ret_12_1") is not None else None),
             (0.15, _clip(1 + snap["from_52w_high"] / 0.1) if snap.get("from_52w_high") is not None else None),
             (0.15, _sign(snap["macd_hist"]) if snap["macd_hist"] is not None else None)]
    have = [(w, v) for w, v in parts if v is not None]
    mom = sum(w * v for w, v in have) / sum(w for w, _ in have) if have else 0.0

    rev = 0.0
    if snap["ret_5d"] is not None:
        rev += 0.5 * -math.tanh(snap["ret_5d"] / 0.05)
    if snap["ret_21d"] is not None:
        rev += 0.3 * -math.tanh(snap["ret_21d"] / 0.10)
    if snap["rsi_14"] is not None:
        rev += 0.2 * _clip((50 - snap["rsi_14"]) / 25)
    return round(_clip(mom), 4), round(_clip(rev), 4)


def decide(snap: dict, horizon: str | None, pattern: float = 0.0) -> dict:
    """Indicator blend by horizon; a confirmed chart pattern takes half the weight when there is one."""
    h = horizon if horizon in HORIZON_WEIGHTS else DEFAULT_HORIZON
    w_mom, w_rev = HORIZON_WEIGHTS[h]
    mom, rev = signal_scores(snap)
    indicators = w_mom * mom + w_rev * rev
    # A dip inside a clear uptrend is not a sell call, and a bounce inside a clear downtrend is not a buy call:
    # the contrarian part may pull the stance toward neutral but not across it.
    if mom <= -TREND_CLEAR:
        indicators = min(indicators, 0.0)
    elif mom >= TREND_CLEAR:
        indicators = max(indicators, 0.0)
    score = round(indicators if pattern == 0 else (1 - PATTERN_WEIGHT) * indicators + PATTERN_WEIGHT * pattern, 4)
    stance = "bullish" if score > STANCE_BAND else "bearish" if score < -STANCE_BAND else "neutral"
    confidence = 0.35 + 0.6 * abs(score)
    if PATTERN_WEIGHT and pattern and abs(indicators) > STANCE_BAND:      # pattern and indicators either agree or clash
        confidence += 0.1 if _sign(pattern) == _sign(indicators) else -0.1
    return {"horizon": h, "momentum_score": mom, "reversion_score": rev, "pattern_score": pattern,
            "score": score, "stance": stance, "confidence": round(max(0.1, min(0.95, confidence)), 2)}


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{x * 100:.1f}%"


_NAMES = {"double_top": "double top", "double_bottom": "double bottom",
          "resistance_breakout": "resistance breakout", "support_breakdown": "support breakdown",
          "head_and_shoulders": "head and shoulders", "inverse_head_and_shoulders": "inverse head and shoulders",
          "ascending_triangle": "ascending triangle", "descending_triangle": "descending triangle",
          "symmetrical_triangle": "symmetrical triangle"}
_TRIANGLES = {"ascending_triangle", "descending_triangle", "symmetrical_triangle"}


def _article(name: str) -> str:
    return "An" if name[0] in "aeiou" else "A"


def _pattern_sentences(found: dict) -> list[str]:
    """One plain sentence per pattern; every dollar figure is a logged value."""
    out = []
    for p in found["patterns"]:
        name = _NAMES[p["pattern"]]
        if p["status"] == "forming" and p["pattern"] == "symmetrical_triangle":
            out.append(f"A symmetrical triangle may be forming between ${p['level_low']:.2f} and "
                       f"${p['level']:.2f}; the break will set the direction.")
        elif p["status"] == "forming" and p["pattern"] in _TRIANGLES:
            edge = "upper" if p["direction"] == "bullish" else "lower"
            out.append(f"{_article(name)} {name} may be forming; the {edge} line to watch is ${p['level']:.2f}.")
        elif p["status"] == "forming":
            out.append(f"{_article(name)} {name} may be forming; the neckline to watch is ${p['level']:.2f}.")
        elif p["pattern"] in _TRIANGLES:
            side, edge = ("above", "upper") if p["direction"] == "bullish" else ("below", "lower")
            out.append(f"{_article(name)} {name} broke {side} its {edge} line at ${p['level']:.2f}, "
                       f"with a measured target of ${p['target']:.2f}.")
        elif p["pattern"] == "resistance_breakout":
            out.append(f"Price broke above resistance at ${p['level']:.2f}, a level tested {p['touches']} times.")
        elif p["pattern"] == "support_breakdown":
            out.append(f"Price broke below support at ${p['level']:.2f}, a level tested {p['touches']} times.")
        else:
            side = "above" if p["direction"] == "bullish" else "below"
            out.append(f"{_article(name)} {name} is confirmed by a close {side} the neckline of "
                       f"${p['level']:.2f}, with a measured target of ${p['target']:.2f}.")
    sup, res = found["nearest_support"], found["nearest_resistance"]
    if sup and res:
        out.append(f"Nearest support is ${sup['price']:.2f} and nearest resistance is ${res['price']:.2f}.")
    elif sup:
        out.append(f"Nearest support is ${sup['price']:.2f}.")
    elif res:
        out.append(f"Nearest resistance is ${res['price']:.2f}.")
    return out


HIGH_VOL, DEEP_DRAWDOWN = 0.45, -0.30


def risk_notes(snap: dict) -> list[str]:
    """Plain warnings from the risk numbers, the part of the analysis that holds up in testing. They go in the summary,
    not in Finding.risk_flags, which the resolver reads as a breached user limit and would veto on."""
    flags = []
    if snap.get("vol_1y") is not None and snap["vol_1y"] >= HIGH_VOL:
        flags.append("high volatility over the past year")
    if snap.get("vol_21d") is not None and snap.get("vol_1y") and snap["vol_21d"] > 1.25 * snap["vol_1y"]:
        flags.append("volatility has picked up in the last month")
    if snap.get("max_drawdown_1y") is not None and snap["max_drawdown_1y"] <= DEEP_DRAWDOWN:
        flags.append("had a deep fall from a peak within the past year")
    return flags


def _would_change(stance: str, snap: dict, found: dict | None = None) -> str:
    confirmed = [p for p in (found or {}).get("patterns", []) if p["status"] == "confirmed"]
    if confirmed:
        p = confirmed[-1]
        way = "below" if p["direction"] == "bullish" else "above"
        return f"A close back {way} ${p['level']:.2f}, which would invalidate the {_NAMES[p['pattern']]}."
    if stance == "bullish":
        return "The 50-day average crossing below the 200-day average, or RSI climbing into overbought territory."
    if stance == "bearish":
        return "The 50-day average crossing above the 200-day average, or a strong rebound off oversold RSI."
    return "A decisive move in the 50-day average relative to the 200-day average."


def weekly(prices: pd.DataFrame) -> pd.DataFrame:
    """Weekly bars (week ending Friday) from daily ones: last close, highest high, lowest low, summed volume."""
    agg = {"Close": "last"}
    if "High" in prices and "Low" in prices:
        agg.update(High="max", Low="min")
    if "Volume" in prices:
        agg["Volume"] = "sum"
    return prices.dropna(subset=["Close"]).resample("W-FRI").agg(agg).dropna(subset=["Close"])


def pattern_frame(prices: pd.DataFrame, horizon: str) -> tuple[pd.DataFrame, float, str]:
    """(bars to read patterns on, swing threshold, description) for the user's horizon."""
    bars, use_weekly, threshold, label = FRAMES[horizon]
    frame = weekly(prices) if use_weekly else prices.dropna(subset=["Close"])
    return frame.tail(bars), threshold, label


def trend_agreement(prices: pd.DataFrame, horizon: str) -> dict | None:
    """Near-term trend on the daily chart (20 vs 50 days) against the big-picture trend on the weekly chart
    (10 vs 40 weeks). A pullback inside an uptrend shows up as a disagreement, and the signal is less clean."""
    close = prices["Close"].dropna()
    wk = weekly(prices)["Close"]
    if len(close) < 50 or len(wk) < 40:
        return None
    daily_up = close.tail(20).mean() > close.tail(50).mean()
    weekly_up = wk.tail(10).mean() > wk.tail(40).mean()
    return {"daily": "up" if daily_up else "down", "weekly": "up" if weekly_up else "down",
            "agree": bool(daily_up == weekly_up)}


_TIMING = re.compile(
    r"\bwhen\b.{0,25}\b(sell|buy|exit|enter|get out|take profit)\b|\btomorrow\b|\btonight\b"
    r"|\b(next|this) (day|week|month)\b.{0,40}\b(go up|go down|rise|fall|drop|up or down)\b"
    r"|\b(go up|go down|rise|fall|drop)\b.{0,25}\b(next|this) (day|week|month)\b", re.I)
DESCRIBE_NOTE = "This describes the trend and levels; it is not a forecast."
TIMING_NOTE = ("I cannot tell you when to buy or sell, or what the price will do in the next few days; nobody can time "
               "that reliably. What I can show is where the picture would change.")


_VOLATILITY = re.compile(r"\bvolatil|\bhow (?:risky|jumpy|bumpy|wild|much does .{0,30} (?:move|swing))", re.I)
_DIRECTION = re.compile(r"\b(buy|sell|hold|should|trend|uptrend|downtrend|overextended|momentum|go up|go down|bullish|bearish)\b", re.I)
VOLATILITY_NOTE = ("You asked about volatility, which is the size of the swings and not their direction, so I am not "
                   "giving a directional view; here are the numbers.")


def is_volatility_question(question: str) -> bool:
    """A question about how big the swings are, with no ask about direction. It gets the numbers and no stance."""
    return bool(_VOLATILITY.search(question)) and not _DIRECTION.search(question)


def is_timing_question(question: str) -> bool:
    """A question that wants a date or a next-few-days call, which no price chart can honestly give."""
    return bool(_TIMING.search(question))


def technical(req: Request, log, prices: pd.DataFrame | None = None, period: str = HISTORY_PERIOD) -> Finding:
    """Specialist entry point: (Request, log) -> Finding. Pass `prices` to skip the data pull (tests)."""
    question = req.question.lower()
    if "stock price" in question and ("what will" in question or "forecast" in question):
        return Finding("technical", "neutral", 0.1, "I can describe historical price moves, but the data does not provide a future stock-price forecast.")
    ticker = req.tickers[0] if req.tickers else None
    if ticker is None:
        return Finding(agent="technical", stance="neutral", confidence=0.1,
                       summary="I need a ticker to read a price trend.")
    if prices is None:
        from datalayer.prices import DataUnavailable, get_prices
        try:
            prices = get_prices(ticker, period, log)
        except DataUnavailable:
            return Finding(agent="technical", stance="neutral", confidence=0.1,
                           summary=f"I could not get price data for {ticker}, so I cannot read its trend.")
    if prices["Close"].dropna().shape[0] < MIN_DAYS:
        return Finding(agent="technical", stance="neutral", confidence=0.1,
                       summary=f"There is too little price history for {ticker} to read a trend.")

    snap = technical_snapshot(prices, ticker)
    timing = is_timing_question(req.question)
    volatility_only = is_volatility_question(req.question) and not timing
    horizon = req.horizon if req.horizon in FRAMES else DEFAULT_HORIZON
    frame, threshold, frame_label = pattern_frame(prices, horizon)
    found = detect_patterns(frame, threshold)
    verdict = decide(snap, req.horizon, pattern_score(found["patterns"]))
    trend = trend_agreement(prices, horizon)
    out = {**snap, **verdict, **found, "pattern_frame": frame_label, "swing_threshold": threshold,
           "trend_check": trend}
    if "past year" in question:
        close = prices["Close"].dropna()
        window = close.loc[close.index[-1] - pd.DateOffset(years=1):]
        prior = close.loc[:close.index[-1] - pd.DateOffset(years=1)]
        if len(window) >= 3:
            base = prior.iloc[-1] if len(prior) else window.iloc[0]
            out["year_return"] = float(window.iloc[-1] / base - 1)
            out["year_volatility"] = float(window.pct_change(fill_method=None).std() * 252 ** 0.5)
    row = log.record("technical_snapshot", {"ticker": ticker, "horizon": verdict["horizon"]}, out,
                     run_id=req.run_id, source="agent", as_of_date=snap["as_of"], derived=True)

    currency = "¥" if ticker.endswith(".T") else "$"
    parts = [TIMING_NOTE] if timing else [VOLATILITY_NOTE] if volatility_only else []
    parts.append(f"{ticker} closed at {currency}{snap['close']:.2f}.")
    if snap["sma_50"] is not None and snap["sma_200"] is not None:
        rel = "above" if snap["sma_50"] > snap["sma_200"] else "below"
        parts.append(f"Its 50-day average of {currency}{snap['sma_50']:.2f} is {rel} its 200-day average "
                     f"of {currency}{snap['sma_200']:.2f}.")
    if snap["above_sma_200"] is not None:
        side = "above" if snap["above_sma_200"] >= 0 else "below"
        parts.append(f"The price is {_pct(abs(snap['above_sma_200']))} {side} its 200-day average.")
    if snap["ret_5d"] is not None and snap["ret_126d"] is not None:
        parts.append(f"It returned {_pct(snap['ret_5d'])} over the last 5 trading days "
                     f"and {_pct(snap['ret_126d'])} over six months.")
    if snap["ret_12_1"] is not None:
        parts.append(f"Its 12-month return, leaving out the latest month, is {_pct(snap['ret_12_1'])}.")
    if snap["from_52w_high"] is not None:
        parts.append("It is at its 52-week high." if snap["from_52w_high"] > -0.0005 else
                     f"It sits {_pct(abs(snap['from_52w_high']))} below its 52-week high.")
    if snap["rsi_14"] is not None:
        parts.append(f"RSI is {snap['rsi_14']:.1f}.")
    if "year_return" in out:
        parts.append(f"Over the past year it returned {_pct(out['year_return'])}, "
                     f"with annualized volatility of {_pct(out['year_volatility'])}.")
    elif snap["vol_1y"] is not None:
        parts.append(f"Annualized volatility over the past year is {_pct(snap['vol_1y'])}.")
    if snap["vol_21d"] is not None and snap["vol_1y"] is not None:
        calm = ("calmer than" if snap["vol_21d"] < 0.8 * snap["vol_1y"]
                else "more volatile than" if snap["vol_21d"] > 1.25 * snap["vol_1y"] else "in line with")
        parts.append(f"The last month ({_pct(snap['vol_21d'])} annualized) has been {calm} its past-year norm.")
    if snap["max_drawdown_1y"] is not None:
        parts.append(f"The deepest fall from a peak in the past year was {_pct(abs(snap['max_drawdown_1y']))}.")
    if snap["typical_month_move"] is not None:
        parts.append(f"At this volatility a typical one-month move is about {_pct(snap['typical_month_move'])} either way.")
    notes = risk_notes(snap)
    if notes:
        parts.append("Risk notes: " + "; ".join(notes) + ".")
    if snap["volume_ratio"] is not None:
        parts.append(f"Recent volume is {snap['volume_ratio']:.2f} times its 100-day average.")
    if trend:
        if trend["agree"]:
            parts.append(f"The near-term trend on the daily chart and the big-picture trend on the weekly chart are both {trend['weekly']}, so the time frames agree.")
        else:
            parts.append(f"The near-term trend on the daily chart is {trend['daily']} but the big-picture trend on the weekly chart is "
                         f"{trend['weekly']}, so the time frames disagree and the signal is less clean.")
    parts.append(f"Chart patterns, a minor input here, were read on the {frame_label}.")
    parts += [sentence.replace("$", currency) for sentence in _pattern_sentences(found)]
    stance, confidence = (("neutral", min(verdict["confidence"], 0.3)) if timing or volatility_only
                          else (verdict["stance"], verdict["confidence"]))
    if len(req.tickers) > 1:
        others = ", ".join(req.tickers[1:])
        parts.append(f"You also named {others}; I read only {ticker} here, so ask about {others} separately.")
    parts.append(DESCRIBE_NOTE)
    return Finding(agent="technical", stance=stance, confidence=confidence,
                   summary=" ".join(parts), evidence=[row["id"]],
                   would_change=_would_change(verdict["stance"], snap, found))
