"""Chart-pattern detection from daily closes.

Does in code what an analyst does by eye:
  1. mark the swing highs and lows (zigzag, so small wiggles are ignored)
  2. group repeated highs / lows into support and resistance levels
  3. check the swings for a double top or double bottom
  4. only call a pattern bullish or bearish once price CLOSES through the
     neckline or level, and only if that close was recent and still holds

Every price level is rounded to cents so it can be logged and quoted exactly.
Pure functions, no I/O. Pattern dicts are JSON-safe so they go straight in the tool log.

It also detects head and shoulders (and the inverse) and ascending, descending and
symmetrical triangles, whose necklines and trend lines may slope.
"""
from __future__ import annotations

import pandas as pd

PIVOT_THRESHOLD = 0.05   # a reversal must exceed 5% to count as a swing
LEVEL_TOL = 0.02         # highs (or lows) within 2% of each other form one level
PEAK_TOL = 0.05          # the two tops / bottoms of a double pattern agree within 5%
BREAK_BUFFER = 0.005     # a close must clear the level by 0.5% to count as a break
RECENT_DAYS = 10         # a breakout counts if it happened in the last 10 trading days
FORMING_MAX_AGE = 60     # a not-yet-broken pattern is reported only if it ended this recently
MIN_SPACING = 15         # bars between the two tops (or bottoms); about three weeks on a daily chart
HEIGHT_FACTOR = 1.6      # a pattern must be at least 1.6 swing-sizes tall (8% on a daily chart), so small ranges do not count
MAX_TRIANGLE_BARS = 120  # a triangle longer than this is a base, not a triangle
NOISE_MULT = 4.0         # a swing must also exceed this many times the chart's typical daily move (a jumpy stock needs bigger swings)
MIN_TOUCHES = 2
BASE_STRENGTH = 0.6
VOLUME_BONUS = 0.2       # breakout volume at least 1.5x the 20-day average
VOLUME_RATIO_MIN = 1.5
HEAD_MIN = 0.03          # the head sticks out at least 3% past the higher (or lower) shoulder
SHOULDER_TOL = 0.10      # the two shoulders agree within 10%
FLAT_TOL = 0.015         # a triangle's flat side varies by at most 1.5%
SLOPE_MIN = 0.02         # a triangle's sloping side moves at least 2% between its two swings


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


def find_pivots_hl(high: pd.Series, low: pd.Series, threshold: float = PIVOT_THRESHOLD) -> list[dict]:
    """Swing highs and lows read from the bars' highs and lows, as a trader reads a candlestick chart.

    A top is the highest high of a rise, a bottom the lowest low of a fall, and the reversal must be `threshold`
    measured from that extreme. Same output as find_pivots, so everything downstream is unchanged."""
    h, l = high.to_numpy(dtype=float), low.to_numpy(dtype=float)
    pivots: list[dict] = []
    if len(h) < 2:
        return pivots

    def add(i: int, kind: str) -> None:
        pivots.append({"pos": i, "date": high.index[i], "price": float(h[i] if kind == "H" else l[i]), "kind": kind})

    trend, hi, lo = 0, 0, 0
    for i in range(1, len(h)):
        if trend == 0:
            if h[i] >= l[lo] * (1 + threshold):
                add(lo, "L"); trend, hi = 1, i
            elif l[i] <= h[hi] * (1 - threshold):
                add(hi, "H"); trend, lo = -1, i
            else:
                hi = i if h[i] > h[hi] else hi
                lo = i if l[i] < l[lo] else lo
        elif trend == 1:
            if h[i] > h[hi]:
                hi = i
            elif l[i] <= h[hi] * (1 - threshold):
                add(hi, "H"); trend, lo = -1, i
        else:
            if l[i] < l[lo]:
                lo = i
            elif h[i] >= l[lo] * (1 + threshold):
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


def _led_into(prior: dict | None, first: dict, min_height: float) -> bool:
    """The first extreme of a pattern must follow a real move into it: a top comes after an advance, a bottom after
    a decline. Without that, a hump that merely starts at the chart's edge reads as a bottom, or the reverse."""
    if prior is None or prior["kind"] == first["kind"]:
        return False
    return abs(first["price"] - prior["price"]) / max(first["price"], prior["price"]) >= min_height


def _doubles(prices, close, n, pivots, min_height) -> list[dict]:
    """Double top (H, L, H) and double bottom (L, H, L) among the latest swings."""
    out = []
    first = max(0, len(pivots) - 8)
    for k in range(first, len(pivots) - 2):
        a, b, c = pivots[k:k + 3]
        if not _led_into(pivots[k - 1] if k else None, a, min_height):
            continue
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
        if height / mean_ext < min_height:
            continue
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


def _line(a: dict, b: dict):
    """The straight line through two swing points, as a function of the day index."""
    slope = (b["price"] - a["price"]) / (b["pos"] - a["pos"])
    return lambda i: a["price"] + slope * (i - a["pos"])


def _flat(price: float):
    return lambda i: price


def _cross_line(close, start: int, line, up: bool, stop: int | None = None) -> int | None:
    """First close after `start` that clears a (possibly sloped) line by the break buffer."""
    for i in range(start, len(close) if stop is None else min(stop, len(close))):
        lv = line(i)
        if (up and close[i] > lv * (1 + BREAK_BUFFER)) or (not up and close[i] < lv * (1 - BREAK_BUFFER)):
            return i
    return None


def _latest_per_name(found: list[dict]) -> list[dict]:
    """Overlapping windows can find the same pattern several times; keep the most recent of each kind."""
    best: dict[str, dict] = {}
    for p in found:
        if p["pattern"] not in best or p["end"] >= best[p["pattern"]]["end"]:
            best[p["pattern"]] = p
    return list(best.values())


def _head_shoulders(prices, close, n, pivots, min_height) -> list[dict]:
    """Head and shoulders (H L H L H, middle high highest) and the inverse (L H L H L, middle low lowest).

    The neckline joins the two swings between the shoulders and may slope. Confirmed on a close through it."""
    out = []
    first = max(0, len(pivots) - 10)
    for k in range(first, len(pivots) - 4):
        ls, n1, hd, n2, rs = pivots[k:k + 5]
        if not _led_into(pivots[k - 1] if k else None, ls, min_height):
            continue
        kinds = "".join(p["kind"] for p in (ls, n1, hd, n2, rs))
        if kinds not in ("HLHLH", "LHLHL"):
            continue
        top = kinds == "HLHLH"
        sign = 1 if top else -1
        shoulders = (ls["price"], rs["price"])
        # the head sticks out past both shoulders, and the shoulders are roughly level
        if sign * (hd["price"] - max(shoulders, key=lambda s: sign * s)) <= HEAD_MIN * hd["price"]:
            continue
        if abs(ls["price"] - rs["price"]) / max(shoulders) > SHOULDER_TOL:
            continue
        if rs["pos"] - ls["pos"] < 2 * MIN_SPACING:
            continue
        neck = _line(n1, n2)
        height = abs(hd["price"] - neck(hd["pos"]))
        if height / hd["price"] < min_height:
            continue
        after = close[rs["pos"] + 1:]
        failed = len(after) and (after.max() > hd["price"] if top else after.min() < hd["price"])
        if failed:
            continue
        name = "head_and_shoulders" if top else "inverse_head_and_shoulders"
        direction = "bearish" if top else "bullish"
        i = _cross_line(close, rs["pos"] + 1, neck, up=not top)
        if i is None:
            if n - 1 - rs["pos"] <= FORMING_MAX_AGE:
                lv = neck(n - 1)
                out.append(_event(prices, name, direction, "forming", ls["pos"], rs["pos"], lv, lv - sign * height))
            continue
        lv = neck(i)
        holding = close[-1] < lv if top else close[-1] > lv
        if i >= n - RECENT_DAYS and holding:
            out.append(_event(prices, name, direction, "confirmed", ls["pos"], rs["pos"], lv, lv - sign * height, None, i))
    return _latest_per_name(out)


def _triangles(prices, close, n, pivots, min_height) -> list[dict]:
    """Ascending (flat top, rising lows), descending (flat floor, falling highs) and symmetrical
    (falling highs, rising lows) triangles from four alternating swings.

    Ascending and descending are confirmed only on a break the way they point; a break the other way is a
    failed pattern. A symmetrical triangle has no direction until it breaks, and then takes the break's."""
    out = []
    recent = pivots[-8:]
    for k in range(len(recent) - 3):
        win = recent[k:k + 4]
        highs = [p for p in win if p["kind"] == "H"]
        lows = [p for p in win if p["kind"] == "L"]
        if len(highs) != 2 or len(lows) != 2 or win[-1]["pos"] - win[0]["pos"] < 2 * MIN_SPACING:
            continue
        if win[-1]["pos"] - win[0]["pos"] > MAX_TRIANGLE_BARS:
            continue
        (h1, h2), (l1, l2) = highs, lows
        top_flat = abs(h2["price"] - h1["price"]) / h1["price"] <= FLAT_TOL
        bot_flat = abs(l2["price"] - l1["price"]) / l1["price"] <= FLAT_TOL
        highs_fall = h2["price"] < h1["price"] * (1 - SLOPE_MIN)
        lows_rise = l2["price"] > l1["price"] * (1 + SLOPE_MIN)
        if top_flat and lows_rise:
            name, direction = "ascending_triangle", "bullish"
            top, bot = _flat((h1["price"] + h2["price"]) / 2), _line(l1, l2)
        elif bot_flat and highs_fall:
            name, direction = "descending_triangle", "bearish"
            top, bot = _line(h1, h2), _flat((l1["price"] + l2["price"]) / 2)
        elif highs_fall and lows_rise:
            name, direction = "symmetrical_triangle", "neutral"
            top, bot = _line(h1, h2), _line(l1, l2)
        else:
            continue
        start, last = win[0]["pos"], win[-1]["pos"]
        height = top(start) - bot(start)
        if height <= 0 or height / top(start) < min_height:
            continue
        # the lines meet at the apex; a break has to come before that
        apex = next((i for i in range(last, n + 250) if top(i) <= bot(i)), None)
        up = _cross_line(close, last + 1, top, up=True, stop=apex)
        down = _cross_line(close, last + 1, bot, up=False, stop=apex)
        if up is None and down is None:
            if n - 1 - last <= FORMING_MAX_AGE and (apex is None or apex > n - 1) and bot(n - 1) < close[-1] < top(n - 1):
                lv = top(n - 1) if direction != "bearish" else bot(n - 1)
                tgt = lv + height if direction == "bullish" else lv - height if direction == "bearish" else None
                ev = _event(prices, name, direction, "forming", start, last, lv, tgt)
                if direction == "neutral":
                    ev["level_low"] = round(bot(n - 1), 2)
                out.append(ev)
            continue
        broke_up = down is None or (up is not None and up < down)
        i = up if broke_up else down
        if (direction == "bullish" and not broke_up) or (direction == "bearish" and broke_up):
            continue                        # broke the wrong way: the pattern failed
        lv = top(i) if broke_up else bot(i)
        holding = close[-1] > lv if broke_up else close[-1] < lv
        if i >= n - RECENT_DAYS and holding:
            out.append(_event(prices, name, "bullish" if broke_up else "bearish", "confirmed", start, last,
                              lv, lv + height if broke_up else lv - height, None, i))
    return _latest_per_name(out)


def detect_patterns(prices: pd.DataFrame, threshold: float = PIVOT_THRESHOLD, use_hl: bool = False) -> dict:
    """{'levels': [...], 'patterns': [...]} for one ticker's OHLCV frame (only 'Close' is required).

    Swings are read from closes. With use_hl=True and 'High' and 'Low' columns present they are read from highs
    and lows instead (like a candlestick chart), with breaks still confirmed on closes. That is off by default:
    on planted patterns in real market texture it named patterns correctly less often and gave more false alarms
    than closes, because every threshold here was tuned on closes (evaluation/pattern_planted.py).

    `threshold` is the smallest reversal that counts as a swing: smaller finds shorter patterns, larger finds
    bigger ones. Bars can be days or weeks; the caller decides."""
    close_s = prices["Close"].dropna()
    prices = prices.loc[close_s.index]
    close, n = close_s.to_numpy(dtype=float), len(close_s)
    if NOISE_MULT and n > 1:
        threshold = max(threshold, NOISE_MULT * float((abs(close[1:] / close[:-1] - 1)).mean()))
    if use_hl and {"High", "Low"} <= set(prices.columns) and not prices[["High", "Low"]].isna().any().any():
        pivots = find_pivots_hl(prices["High"], prices["Low"], threshold)
    else:
        pivots = find_pivots(close_s, threshold)
    min_height = HEIGHT_FACTOR * threshold
    levels = key_levels(pivots)
    patterns = (_level_breaks(prices, close, n, levels) + _doubles(prices, close, n, pivots, min_height)
                + _head_shoulders(prices, close, n, pivots, min_height) + _triangles(prices, close, n, pivots, min_height))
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
        if p["status"] != "confirmed" or p["direction"] not in best:
            continue
        strength = BASE_STRENGTH + (VOLUME_BONUS if (p["volume_ratio"] or 0) >= VOLUME_RATIO_MIN else 0.0)
        best[p["direction"]] = max(best[p["direction"]], strength)
    return round(best["bullish"] - best["bearish"], 4)
