"""Read positions from a brokerage account, read-only, so a portfolio can be filled without a CSV.

Only Alpaca is wired in (its paper-trading account is free and needs just two keys). Another broker is one more
function that returns the same list of {"ticker", "shares", "cost_basis"} dicts. Keys live in the server's
environment, never in the browser, and this module only ever reads positions: it has no order calls.

    ALPACA_KEY_ID, ALPACA_SECRET_KEY   from the Alpaca dashboard
    ALPACA_BASE_URL                    default https://paper-api.alpaca.markets (the paper account; use the live URL
                                       https://api.alpaca.markets only for a real account)
"""
from __future__ import annotations

import os

import requests

PROVIDERS = ("alpaca",)


class BrokerError(RuntimeError):
    """A message that is safe to show the user: it never contains a key or a request URL."""


def configured() -> list[str]:
    """Brokers this server has keys for."""
    return ["alpaca"] if os.getenv("ALPACA_KEY_ID") and os.getenv("ALPACA_SECRET_KEY") else []


PAPER_URL = "https://paper-api.alpaca.markets"


def fetch_positions(provider: str, key_id: str | None = None, secret: str | None = None) -> list[dict]:
    """Positions from the server's own account, or from the caller's keys when both are given.

    A caller's keys are used for this one request and then dropped: never saved, never logged. They are only ever sent
    to Alpaca's paper-trading address, so a request cannot point the server at another host.
    """
    if key_id or secret:
        if not (key_id and secret):
            raise BrokerError("Give both the key id and the secret.")
        return _alpaca(key_id.strip(), secret.strip(), PAPER_URL)
    if provider not in configured():
        raise BrokerError(f"{provider} is not set up on this server. Paste your own paper keys instead.")
    return _alpaca(os.environ["ALPACA_KEY_ID"], os.environ["ALPACA_SECRET_KEY"],
                   os.getenv("ALPACA_BASE_URL", PAPER_URL).rstrip("/"))


def _alpaca(key_id: str, secret: str, base: str) -> list[dict]:
    try:
        res = requests.get(f"{base}/v2/positions", timeout=15, headers={
            "APCA-API-KEY-ID": key_id, "APCA-API-SECRET-KEY": secret})
    except requests.RequestException:
        raise BrokerError("Could not reach Alpaca. Try again in a moment.") from None
    if res.status_code in (401, 403):
        raise BrokerError("Alpaca rejected those keys. Paper keys only work with a paper account.")
    if not res.ok:
        raise BrokerError(f"Alpaca answered with status {res.status_code}.")
    out = []
    for p in res.json():
        try:
            shares, cost = float(p["qty"]), p.get("avg_entry_price")
            if p.get("side") == "short" or shares <= 0:
                continue          # the committee reads long positions only
            out.append({"ticker": str(p["symbol"]).upper(), "shares": shares,
                        "cost_basis": float(cost) if cost not in (None, "") else None})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def to_csv(positions: list[dict]) -> str:
    lines = ["ticker,shares,cost_basis"]
    for p in positions:
        lines.append(f"{p['ticker']},{p['shares']},{'' if p['cost_basis'] is None else p['cost_basis']}")
    return "\n".join(lines) + "\n"
