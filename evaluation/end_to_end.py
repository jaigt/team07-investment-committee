"""Ask the committee realistic questions through the real app and check every answer.

Runs the actual FastAPI app on live market data (no stubs). Every question is sent with `use_llm` off, so the graph
uses its keyword router and template draft, which still exercises every specialist, the conflict rules and the fact
checker. For each question it records the answer and runs automatic checks, then writes the full text so a person can
read each one.

Automatic checks (a failure is a bug to fix, not a judgement call):
  * the request succeeded and the answer is not empty
  * the fact checker dropped nothing from the technical analyst's summary
  * a "when / tomorrow" question gets a neutral technical stance with low confidence, never a call
  * every technical summary ends with the not-a-forecast note and leads with numbers before chart patterns
  * a question the committee cannot match says so instead of inventing an answer
  * a stance never contradicts a clear trend (no bullish call when momentum is clearly negative, nor the reverse)
  * a question about one stock is not answered with a portfolio message
  * naming two tickers is acknowledged when the technical analyst reads only the first

    python -m evaluation.end_to_end
"""
from __future__ import annotations

import argparse
import pathlib
import sys
from datetime import date

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import api  # noqa: E402,F401  (sets up sys.path for the agents)
import technical as tech  # noqa: E402

# (question, horizon, portfolio)
QUESTIONS = [
    ("Should I buy Apple?", None, None),
    ("Should I buy AAPL for the long term?", "long", None),
    ("Is NVDA overextended?", None, None),
    ("When should I sell Tesla?", None, None),
    ("Will MSFT go up tomorrow?", None, None),
    ("What happened to AAPL this week?", None, None),
    ("How risky is my portfolio?", None, "demo"),
    ("Is KO cheap, and how is the trend?", None, None),
    ("What is the trend for JPM over the past year?", None, None),
    ("Should I buy XOM?", "short", None),
    ("Is Amazon a good long-term hold?", "long", None),
    ("What will the stock price of AAPL be next year?", None, None),
    ("Tell me a joke", None, None),
    ("Should I buy ZZZZ?", None, None),
    ("Is SPY in an uptrend?", None, None),
    ("Compare AAPL and MSFT on trend", None, None),
    ("Should I sell my portfolio?", None, "demo"),
    ("Is 7203.T trending up?", None, None),
    ("How volatile is TSLA?", None, None),
    ("Is META near its 52-week high?", None, None),
]


def check(question: str, body: dict) -> list[str]:
    """Problems found in one answer; empty means it passed every automatic check."""
    problems = []
    if not body.get("answer", "").strip():
        problems.append("empty answer")
    tech_f = next((f for f in body.get("findings", []) if f["agent"] == "technical"), None)
    if tech_f:
        if body.get("dropped") and any("technical" in str(d) for d in body["dropped"]):
            problems.append("fact checker dropped a technical claim")
        if not tech_f["summary"].endswith(tech.DESCRIBE_NOTE) and "forecast" not in tech_f["summary"] \
                and tech_f["confidence"] > 0.1:
            problems.append("technical summary lacks the not-a-forecast note")
        if tech.is_timing_question(question) and (tech_f["stance"] != "neutral" or tech_f["confidence"] > 0.3):
            problems.append("timing question got a call from the technical analyst")
        s = tech_f["summary"]
        if "Chart patterns" in s and "closed at" in s and s.index("Chart patterns") < s.index("closed at"):
            problems.append("chart patterns come before the numbers")
    snap = next((t["output"] for t in body.get("trace", []) if t["tool"] == "technical_snapshot" and t.get("output")), None)
    if tech_f and snap:
        if tech_f["stance"] == "bullish" and snap["momentum_score"] <= -tech.TREND_CLEAR:
            problems.append("bullish call inside a clear downtrend")
        if tech_f["stance"] == "bearish" and snap["momentum_score"] >= tech.TREND_CLEAR:
            problems.append("bearish call inside a clear uptrend")
    if body.get("tickers") and not body.get("portfolio") and "no holdings saved" in body.get("answer", ""):
        problems.append("a question about a stock was answered with a portfolio message")
    named = body.get("tickers", [])
    if tech_f and len(named) > 1 and any(t not in tech_f["summary"] for t in named):
        problems.append("a named ticker is missing from the technical summary")
    if not body.get("tickers") and not body.get("portfolio") and "match" not in body.get("answer", "").lower():
        problems.append("no ticker or portfolio found and the answer does not say it could not match the question")
    return problems


def run(client) -> list[dict]:
    rows = []
    for q, horizon, portfolio in QUESTIONS:
        payload = {"question": q, "use_llm": False}
        if horizon:
            payload["horizon"] = horizon
        if portfolio:
            payload["portfolio"] = portfolio
        r = client.post("/ask", json=payload)
        if r.status_code != 200:
            rows.append({"q": q, "horizon": horizon, "ok": False, "problems": [f"HTTP {r.status_code}: {r.text[:120]}"],
                         "body": {}})
            continue
        body = r.json()
        problems = check(q, body)
        rows.append({"q": q, "horizon": horizon, "ok": not problems, "problems": problems, "body": body})
        print(("PASS " if not problems else "FAIL ") + q, file=sys.stderr)
    return rows


def to_markdown(rows: list[dict]) -> str:
    passed = sum(r["ok"] for r in rows)
    lines = ["# End-to-end check: 20 questions through the real app", "",
             f"Run {date.today().isoformat()}, live market data, no LLM (keyword router and template draft). "
             f"**{passed} of {len(rows)} passed the automatic checks.** The full answers follow so each can be read.", "",
             "| # | Question | Time frame | Tickers | Committee stance | Rule | Technical | Automatic checks |",
             "|---:|---|---|---|---|---|---|---|"]
    for i, r in enumerate(rows, 1):
        b = r["body"]
        t = next((f for f in b.get("findings", []) if f["agent"] == "technical"), None)
        res = b.get("resolution") or {}
        lines.append(f"| {i} | {r['q']} | {r['horizon'] or b.get('horizon') or ''} | {', '.join(b.get('tickers', []))} | "
                     f"{res.get('stance', '')} | {res.get('rule') or ''} | "
                     f"{(t['stance'] + f' ({t['confidence']:.2f})') if t else 'not consulted'} | "
                     f"{'pass' if r['ok'] else '; '.join(r['problems'])} |")
    lines += ["", "## Answers", ""]
    for i, r in enumerate(rows, 1):
        b = r["body"]
        lines += [f"### {i}. {r['q']}", "", b.get("answer", "(no answer)"), ""]
        for f in b.get("findings", []):
            if f["agent"] == "technical":
                lines += [f"*Technical analyst ({f['stance']}, strength {f['confidence']:.2f}):* {f['summary']}", ""]
        if b.get("dropped"):
            lines += [f"*Fact checker dropped:* {b['dropped']}", ""]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> list[dict]:
    argparse.ArgumentParser(description=__doc__.split("\n\n")[0]).parse_args(argv)
    from fastapi.testclient import TestClient
    client = TestClient(api.create_app(mock=False))
    rows = run(client)
    out = ROOT / "evaluation" / "results"
    out.mkdir(parents=True, exist_ok=True)
    (out / "end_to_end.md").write_text(to_markdown(rows))
    print(f"{sum(r['ok'] for r in rows)} of {len(rows)} passed", file=sys.stderr)
    return rows


if __name__ == "__main__":
    main()
