"""Chart-pattern detection from daily closes (round one).

Does in code what an analyst does by eye:
  1. mark the swing highs and lows (zigzag, so small wiggles are ignored)
  2. group repeated highs / lows into support and resistance levels
  3. check the swings for a double top or double bottom
  4. only call a pattern bullish or bearish once price CLOSES through the
     neckline or level, and only if that close was recent and still holds

Every price level is rounded to cents so it can be logged and quoted exactly.
Pure functions, no I/O. Pattern dicts are JSON-safe so they go straight in the tool log.

Round two adds head and shoulders and triangles.
"""
from __future__ import annotations

import pandas as pd

PIVOT_THRESHOLD = 0.05   # a reversal must exceed 5% to count as a swing
LEVEL_TOL = 0.02         # highs (or lows) within 2% of each other form one level
PEAK_TOL = 0.03          # the two tops / bottoms of a double pattern agree within 3%
BREAK_BUFFER = 0.005     # a close must clear the level by 0.5% to count as a break
RECENT_DAYS = 10         # a breakout counts if it happened in the last 10 trading days
FORMING_MAX_AGE = 60     # a not-yet-broken pattern is reported only if it ended this recently
MIN_SPACING = 10         # trading days between the two tops (or bottoms)
MIN_TOUCHES = 2
BASE_STRENGTH = 0.6
VOLUME_BONUS = 0.2       # breakout volume at least 1.5x the 20-day average
VOLUME_RATIO_MIN = 1.5


def find_pivots(close: pd.Series, threshold: float = PIVOT_THRESHOLD) -> list[dict]:
    """Confirmed swing highs ('H') and lows ('L'). The current, unconfirmed extreme is not included."""
    v = close.to_numpy(dtype=float)
    pivots: list[dict] = []
    if len(v) < 2:
        return pivots

    def add(i: int, kind: str) -> None:
        pivots.append({"pos": i, "date": close.index[i], "price": float(v[i]), "kind": kind})

    trend, hi, lo = 0, 0, 0   # trend: 0 unknown, 1 rising, -1 falling
    for i in range(1, len(v)):
        x = v[i]
        if trend == 0:
            if x >= v[lo] * (1 + threshold):
                add(lo, "L"); trend, hi = 1, i
            elif x <= v[hi] * (1 - threshold):
                add(hi, "H"); trend, lo = -1, i
            else:
                hi = i if x > v[hi] else hi
                lo = i if x < v[lo] else lo
        elif trend == 1:
            if x > v[hi]:
                hi = i
            elif x <= v[hi] * (1 - threshold):
                add(hi, "H"); trend, lo = -1, i
        else:
            if x < v[lo]:
                lo = i
            elif x >= v[lo] * (1 + threshold):
                add(lo, "L"); trend, hi = 1, i
    return pivots


def key_levels(pivots: list[dict], tol: float = LEVEL_TOL) -> list[dict]:
    """Resistance (clustered highs) and support (clustered lows), each touched at least twice."""
    levels = []
    for kind, label in (("H", "resistance"), ("L", "support")):
        pts = sorted((p for p in pivots if p["kind"] == kind), key=lambda p: p["price"])
        clusters: list[list[dict]] = []
        for p in pts:
            if clusters and p["price"] <= clusters[-1][0]["price"] * (1 + tol):
                clusters[-1].append(p)
            else:
                clusters.append([p])
        for c in clusters:
            if len(c) >= MIN_TOUCHES:
                levels.append({"kind": label, "price": round(sum(p["price"] for p in c) / len(c), 2),
                               "touches": len(c), "last_pos": max(p["pos"] for p in c)})
    return levels


def _first_cross(close, start: int, level: float, up: bool) -> int | None:
    for i in range(start, len(close)):
        if (up and close[i] > level * (1 + BREAK_BUFFER)) or (not up and close[i] < level * (1 - BREAK_BUFFER)):
            return i
    return None


def _volume_ratio(prices: pd.DataFrame, i: int) -> float | None:
    if "Volume" not in prices or i < 20:
        return None
    vol = prices["Volume"].to_numpy(dtype=float)
    avg = vol[i - 20:i].mean()
    return round(float(vol[i] / avg), 2) if avg > 0 else None


def _date(prices: pd.DataFrame, i: int) -> str:
    return prices.index[i].strftime("%Y-%m-%d")


def _event(prices, name, direction, status, start, end, level, target, touches=None, brk=None):
    return {"pattern": name, "direction": direction, "status": status,
            "start": _date(prices, start), "end": _date(prices, end),
            "level": round(level, 2), "target": None if target is None else round(target, 2),
            "touches": touches, "breakout_date": None if brk is None else _date(prices, brk),
            "volume_ratio": None if brk is None else _volume_ratio(prices, brk)}


def _level_breaks(prices, close, n, levels) -> list[dict]:
    out = []
    for lv in levels:
        up = lv["kind"] == "resistance"
        i = _first_cross(close, lv["last_pos"] + 1, lv["price"], up)
        if i is None or i < n - RECENT_DAYS:
            continue
        holding = close[-1] > lv["price"] if up else close[-1] < lv["price"]
        if holding:
            out.append(_event(prices, "resistance_breakout" if up else "support_breakdown",
                              "bullish" if up else "bearish", "confirmed",
                              lv["last_pos"], i, lv["price"], None, lv["touches"], i))
    return out


def _doubles(prices, close, n, pivots) -> list[dict]:
    """Double top (H, L, H) and double bottom (L, H, L) among the latest swings."""
    out = []
    recent = pivots[-8:]
    for k in range(len(recent) - 2):
        a, b, c = recent[k:k + 3]
        top = (a["kind"], b["kind"], c["kind"]) == ("H", "L", "H")
        bottom = (a["kind"], b["kind"], c["kind"]) == ("L", "H", "L")
        if not (top or bottom):
            continue
        if abs(a["price"] - c["price"]) / max(a["price"], c["price"]) > PEAK_TOL:
            continue
        if c["pos"] - a["pos"] < MIN_SPACING:
            continue
        neck = b["price"]
        mean_ext = (a["price"] + c["price"]) / 2
        height = abs(mean_ext - neck)
        after = close[c["pos"] + 1:]
        if top:
            failed = len(after) and after.max() > max(a["price"], c["price"]) * (1 + PEAK_TOL)
            name, direction, target = "double_top", "bearish", neck - height
        else:
            failed = len(after) and after.min() < min(a["price"], c["price"]) * (1 - PEAK_TOL)
            name, direction, target = "double_bottom", "bullish", neck + height
        if failed:
            continue
        i = _first_cross(close, c["pos"] + 1, neck, up=not top)
        if i is None:
            if n - 1 - c["pos"] <= FORMING_MAX_AGE:
                out.append(_event(prices, name, direction, "forming", a["pos"], c["pos"], neck, target))
        elif i >= n - RECENT_DAYS and ((close[-1] < neck) if top else (close[-1] > neck)):
            out.append(_event(prices, name, direction, "confirmed", a["pos"], c["pos"], neck, target, None, i))
    return out


def detect_patterns(prices: pd.DataFrame) -> dict:
    """{'levels': [...], 'patterns': [...]} for one ticker's OHLCV frame (only 'Close' is required)."""
    close_s = prices["Close"].dropna()
    prices = prices.loc[close_s.index]
    close, n = close_s.to_numpy(dtype=float), len(close_s)
    pivots = find_pivots(close_s)
    levels = key_levels(pivots)
    patterns = _level_breaks(prices, close, n, levels) + _doubles(prices, close, n, pivots)
    patterns.sort(key=lambda p: p["end"])
    last = float(close[-1])
    shown = [{"kind": lv["kind"], "price": lv["price"], "touches": lv["touches"]} for lv in levels]
    below = [lv for lv in shown if lv["kind"] == "support" and lv["price"] < last]
    above = [lv for lv in shown if lv["kind"] == "resistance" and lv["price"] > last]
    return {"levels": shown, "patterns": patterns,
            "nearest_support": max(below, key=lambda lv: lv["price"]) if below else None,
            "nearest_resistance": min(above, key=lambda lv: lv["price"]) if above else None}


def pattern_score(patterns: list[dict]) -> float:
    """Net pattern signal in [-1, 1] from confirmed breakouts only. Forming patterns count for nothing.

    Uses the strongest bullish pattern minus the strongest bearish one, not a sum: one breakout often
    trips several overlapping patterns (a resistance break and a double bottom), and that is one signal."""
    best = {"bullish": 0.0, "bearish": 0.0}
    for p in patterns:
        if p["status"] != "confirmed":
            continue
        strength = BASE_STRENGTH + (VOLUME_BONUS if (p["volume_ratio"] or 0) >= VOLUME_RATIO_MIN else 0.0)
        best[p["direction"]] = max(best[p["direction"]], strength)
    return round(best["bullish"] - best["bearish"], 4)
