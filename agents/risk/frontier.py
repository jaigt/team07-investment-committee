"""Long-only efficient frontier for the user's holdings.

    efficient_frontier(returns, weights)   -> dict

`returns` is a DataFrame of daily returns, one column per holding; `weights` is today's weight of each. The
frontier is every long-only mix of the same holdings (weights >= 0, summing to 1) that has the lowest volatility
for its expected return. It never adds a stock the user does not own, never shorts, and uses no risk-free rate, so
the "best Sharpe" mix is the one with the highest return per unit of volatility.

Expected returns come from the same history as the risk numbers (about a year), so they are noisy: the frontier
shows what the past rewarded, not a forecast. Everything is annualised (252 trading days) and returned as
fractions, so every figure in a sentence can be logged and fact-checked.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.optimize import minimize

DAYS = 252


def _stats(w: np.ndarray, mu: np.ndarray, cov: np.ndarray) -> tuple[float, float]:
    return float(w @ mu), float(np.sqrt(max(w @ cov @ w, 0.0)))


def _solve(objective, n: int, constraints: list, start: np.ndarray) -> np.ndarray:
    result = minimize(objective, start, method="SLSQP", bounds=[(0.0, 1.0)] * n,
                      constraints=[{"type": "eq", "fun": lambda w: w.sum() - 1.0}, *constraints],
                      options={"maxiter": 500, "ftol": 1e-12})
    w = np.clip(result.x, 0.0, None)
    return w / w.sum()


def efficient_frontier(returns: pd.DataFrame, weights: dict[str, float], points: int = 20) -> dict:
    """Frontier, minimum-variance mix, best-Sharpe mix and where the current portfolio sits. {} if it can't be built."""
    returns = returns.dropna()
    tickers = list(returns.columns)
    if len(tickers) < 2 or len(returns) < 30:
        return {}
    mu = returns.mean().to_numpy() * DAYS
    cov = returns.cov().to_numpy() * DAYS
    n = len(tickers)
    equal = np.full(n, 1.0 / n)

    w_min = _solve(lambda w: w @ cov @ w, n, [], equal)
    w_sharpe = _solve(lambda w: -(w @ mu) / max(np.sqrt(w @ cov @ w), 1e-12), n, [], equal)
    w_now = np.array([weights.get(t, 0.0) for t in tickers])
    w_now = w_now / w_now.sum()

    curve = []
    low, high = float(w_min @ mu), float(mu.max())
    for target in np.linspace(low, high, points):
        w = _solve(lambda w: w @ cov @ w, n, [{"type": "eq", "fun": lambda w, t=target: w @ mu - t}], w_min)
        r, v = _stats(w, mu, cov)
        curve.append({"return": round(r, 6), "volatility": round(v, 6)})

    def point(w: np.ndarray) -> dict:
        r, v = _stats(w, mu, cov)
        return {"return": round(r, 6), "volatility": round(v, 6), "sharpe": round(r / v, 6) if v > 0 else 0.0,
                "weights": {t: round(float(x), 6) for t, x in zip(tickers, w)}}

    now, best, safest = point(w_now), point(w_sharpe), point(w_min)
    # the highest return on the frontier at no more risk than today's mix, and the lowest risk at no less return
    same_risk = [c["return"] for c in curve if c["volatility"] <= now["volatility"] + 1e-9]
    same_return = [c["volatility"] for c in curve if c["return"] >= now["return"] - 1e-9]
    return {
        "tickers": tickers, "n_daily_returns": len(returns),
        "current": now, "min_variance": safest, "max_sharpe": best, "frontier": curve,
        "return_at_current_risk": max(same_risk) if same_risk else None,
        "risk_at_current_return": min(same_return) if same_return else None,
    }
