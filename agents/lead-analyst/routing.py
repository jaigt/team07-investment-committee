"""The lead analyst's keyword fallback: which securities a question names and which specialists it needs.

Used on its own when no LLM is available, and for the tickers when the LLM names none. The rules follow
the LLM planning prompt in llm_steps.py (keep the two in step).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from common.contract import Request

_KEYWORDS = {
    # "value at risk" is a risk question, "evaluate" is not valuation, and "rsi" must not match inside "diversified".
    "value": (r"\bcheap|\bexpensive|(?<!e)valu(?!e at risk)|\bworth|overpriced|underpriced|\bp/e\b|\bearnings multiple"
              r"|\brevenue|\bnet income|\bgrow(?:th|ing|s|n)?\b|\bmargins?\b|\bcash flow|\bprofitab|\bcapital spending"
              r"|\bcapex|\bdividend|\bmarket share|\beps\b|\bfcf\b|\bfree cash flow|\broe\b|\broic\b|\bbook value"),
    "technical": (r"trend|\boverextended|\bmomentum|\brsi\b|\bmoving average|\boverbought|\boversold|\bchart"
                  r"|52-week|\b(?:50|100|200)-day|golden cross|death cross|\bstock price|\bstock (?:do|did|perform)|\bdrop|\bfalling\b"),
    "risk": (r"\brisk|\bportfolio|\bfrontier|\boptimi[sz]e|\btrim|\bsell\b(?![ -]?off)|\bdiversif|\bvolatil|\bdrawdown|what if"
             r"|how much (?:could|can|might) i lose|\bconcentrat|\bexposure|\ballocation|\bbeta\b"
             r"|\b(?:biggest|largest|top) positions?"),
    "briefer": (r"what happened|\bbrief(?:ing)?\b|\bmoved\b|\bnews\b|this week|\breports? earnings|earnings date"
                r"|\b(?:8|10)-[kq]s?\b|\bfil(?:e|es|ed|ing|ings)\b|\binterest rates?\b|10-year|\btreasury\b"
                r"|\bmovers?\b|\brecap\b|(?:market|daily|weekly|today'?s) summary|\bany(?:thing)? (?:\w+ ){0,3}?happen"
                r"|\bwhy (?:is|are|did|has|have|was|were) (?:[\w'.&-]+ ){1,5}?"
                r"(?:up|down|higher|lower|rall(?:y|ied)|jump(?:ed)?|surg(?:e|ed|ing)|plung(?:e|ed|ing)|tank(?:ed|ing)?"
                r"|fell|fall(?:ing|en)?|dropp(?:ed|ing)|sell ?off|sold off)\b"),
}
# "What has changed since I last looked?" and "what moved in my portfolio?" are answered by the briefer alone.
# Without this the word "portfolio" would also send them to the risk specialist.
_CHANGES = (r"what has changed|what have changed|what changed|changed since|since i last|since we last|last looked"
            r"|what moved in my portfolio|what happened in my portfolio")
# Market-recap wording counts only when nothing else matched, so "Is the market overbought today?" stays technical.
_MARKET_RECAP = (r"\bmarkets?\b.*\b(?:today|yesterday|this morning|so far)\b|\b(?:today|yesterday)'?s?\b.*\bmarkets?\b"
                 r"|\bhow (?:did|is|are|has|have|was|were) (?:the )?(?:market|markets|dow|nasdaq|s&p|stocks)\b")
# The risk specialist only reads the user's saved portfolio, so a risk word about a named stock that has
# nothing of the user's own money in it (Is Tesla risky? Should I sell AAPL?) is a stock question.
_PERSONAL = (r"\b(?:my|our)\b(?!\s+(?:view|opinion|take|thesis|guess|understanding|question|friend|dad|mom|boss|\w+ says))"
             r"|\bi retire\b|\bwhen i retire\b|\bi(?:'m| am) retiring\b|\bam i\b|\bdo i (?:have|own|hold)\b")
# "I own/hold X", not "should I hold", "had I bought", "I hold no X", "who owns", or the analyst rating "a hold".
_OWNS = (r"(?<!\bif )(?<!\bhad )(?<!should )(?<!could )(?<!would )(?<!can )(?<!did )(?<!do )(?<!will )"
         r"\b(?:i|we)\b(?:'ve|'m| am| have| just| already| currently| still| now| recently| also)* "
         r"(?:own(?:ed)?|hold|holding|held|bought|long)\b(?!\s+(?:no|nothing|none|not|neither|any)\b)")
_WHAT_IF = r"what if|what happens|riskier|less risky|\bif i (?:add|buy|sell|trim)"
_DECISION = (r"\bshould i\b.*\b(?:buy|buying|sell|selling|add|adding|trim|hold|invest|put)\b|\b(?:good|bad) (?:buy|sell)\b"
             r"|\ba (?:buy|sell)\b|\bwould you (?:buy|sell|add|hold|trim)\b|\bcheap enough to (?:buy|add)\b")
_STOCK_VOL = r"volatil|drawdown|\bbeta\b"

_NOT_TICKERS = frozenset((
    "I A AI IT OK UP US USA UK EU UN ETF ETFS ETN REIT IPO SEC CEO CFO COO CTO CPI PPI GDP FOMC FED YTD YOY QOQ MOM TTM LTM "
    "EPS FCF ROE ROA ROIC ROI EBIT EBITDA PE PB PS PEG DCF WACC CAGR NAV AUM ATH RSI MACD SMA EMA BPS GAAP IFRS XBRL EDGAR "
    "VAR BUY SELL HOLD LONG SHORT USD EUR GBP JPY CAD AND OR NOT THE FOR ASAP FAQ Q PM AM DD DIY NEW OLD IS BE DO IF "
    "ALL ANY CAN HOW WHY WHO WHAT WHEN IMO TBH BTW FYI LOL OMG WTF TLDR ELI THX TIA PLEASE THANKS YES NO QUICK HELP "
    "ESG KPI EV AWS OPEC NYSE NASDAQ VIX SPX DOW IRA ROTH IRR NPV CAPM ADR SPAC DRIP TAM LTV CAC GPU ARR SAAS GARP "
    "MOAT WTI NFL FY H1 H2 OTC IV RE VE LL RT").split())
# Real symbols that are also ordinary words or letters: held to the same evidence rule as unknown symbols.
_AMBIGUOUS = frozenset(("COST", "DECK", "COP", "META", "F", "C", "V", "T", "MA", "MS"))
_ETFS = ("SPY", "QQQ", "VTI", "VOO", "IWM")
_COMPANY_TICKERS: dict[str, str | None] = {
    "Apple": "AAPL", "Microsoft": "MSFT", "Amazon": "AMZN", "Google": "GOOGL", "Alphabet": "GOOGL",
    "Meta": "META", "Meta Platforms": "META", "Facebook": "META", "Nvidia": "NVDA", "AMD": "AMD",
    "Broadcom": "AVGO", "Qualcomm": "QCOM", "Intel": "INTC", "Micron": "MU", "Costco": "COST",
    "Walmart": "WMT", "Wal-Mart": "WMT", "Target": "TGT", "BJ's": "BJ", "Kroger": "KR", "Coca-Cola": "KO",
    "Coke": "KO", "PepsiCo": "PEP", "Pepsi": "PEP", "Keurig Dr Pepper": "KDP", "Monster Beverage": "MNST",
    "Johnson & Johnson": "JNJ", "Pfizer": "PFE", "Merck": "MRK", "AbbVie": "ABBV", "Eli Lilly": "LLY",
    "Lilly": "LLY", "Crocs": "CROX", "Nike": "NKE", "Deckers": "DECK", "Lululemon": "LULU", "Exxon": "XOM",
    "ExxonMobil": "XOM", "Exxon Mobil": "XOM", "Chevron": "CVX", "ConocoPhillips": "COP", "Occidental": "OXY",
    "Tesla": "TSLA", "General Motors": "GM", "Ford": "F", "JPMorgan": "JPM", "JPMorgan Chase": "JPM",
    "JP Morgan": "JPM", "J.P. Morgan": "JPM", "Bank of America": "BAC", "Citigroup": "C", "Wells Fargo": "WFC",
    "Goldman Sachs": "GS", "Morgan Stanley": "MS", "Berkshire": "BRK.B", "Berkshire Hathaway": "BRK.B",
    "Oracle of Omaha": None, "Visa": "V", "Mastercard": "MA", "Disney": "DIS", "Walt Disney": "DIS",
    "Netflix": "NFLX", "Adobe": "ADBE", "Salesforce": "CRM", "Oracle": "ORCL", "Cisco": "CSCO", "IBM": "IBM",
    "Boeing": "BA", "Home Depot": "HD", "McDonald's": "MCD", "Starbucks": "SBUX", "UnitedHealth": "UNH",
    "Procter & Gamble": "PG", "Verizon": "VZ", "T-Mobile": "TMUS", "T Mobile": "TMUS", "Comcast": "CMCSA",
    "Chipotle": "CMG", "Caterpillar": "CAT", "Lockheed Martin": "LMT", "Honeywell": "HON", "General Electric": "GE", "Deere": "DE", "Coinbase": "COIN",
    "Robinhood": "HOOD", "Shopify": "SHOP", "GameStop": "GME", "Rivian": "RIVN", "Intuit": "INTU",
    "Palantir": "PLTR", "Uber": "UBER", "Airbnb": "ABNB", "PayPal": "PYPL", "AT&T": "T", "Spotify": "SPOT",
    "ASML": "ASML", "TSMC": "TSM", "Toyota": "7203.T", "Shake Shack": "SHAK", "S&P 500": "SPY", "S&P500": "SPY",
    "Nasdaq 100": "QQQ", "Russell 2000": "IWM",
}
# Names that are also everyday words ("the price target") count only when capitalised.
_WORDLIKE_NAMES = frozenset(("target", "ford", "meta", "visa", "oracle", "coke", "lilly"))
_TICKER_SHAPE = re.compile(r"^(?:[A-Z]{1,5}(?:\.[A-Z])?|[0-9]{4}\.T)$")


def _known_symbols(path: Path = Path(__file__).resolve().parents[2] / "data" / "peer_groups.json") -> frozenset[str]:
    symbols = {t for t in _COMPANY_TICKERS.values() if t} | set(_ETFS)
    try:
        groups = json.loads(path.read_text())["groups"]
        for members in groups.values():
            if isinstance(members, list):
                symbols.update(t for t in members if isinstance(t, str) and _TICKER_SHAPE.match(t))
    except Exception:       # a missing or malformed peer file must never stop the API from starting
        pass
    return frozenset(symbols)


_KNOWN_SYMBOLS = _known_symbols()
_TOKEN = re.compile(
    r"(?<![\w.&])(?P<name>" + "|".join(sorted(map(re.escape, _COMPANY_TICKERS), key=len, reverse=True))
    + r")(?![\w&])|(?<![\w.])(?P<sym>[0-9]{4}\.T|[A-Za-z]{1,5}(?:\.[A-Za-z]{1,2})?)(?!\w)",
    re.IGNORECASE,
)
_ALIASES = {name.lower(): ticker for name, ticker in _COMPANY_TICKERS.items()}
_WORD = r"[A-Z]+(?:['’][A-Z]+)*"
_SHOUTED_RUN = re.compile(rf"(?<![\w.]){_WORD}(?: +{_WORD}){{2,}}(?!\w)")
# "NVDA and PLTR", "PLTR vs SNOW", "Costco cheaper than COST"
_JOINED = re.compile(r"\s*(?:(?:\w+er\s+)?than|,|/|&|and|or|vs\.?|versus|against|,\s*and|,\s*or)\s*", re.IGNORECASE)
_CUE_AFTER = re.compile(r"\s+(?:corp|corporation|inc|co|ltd|plc|stock|stocks|share|shares)\b", re.IGNORECASE)
_CUE_BEFORE = re.compile(r"(?:\$|\b(?:ticker|symbol)\s*:?\s*)$", re.IGNORECASE)


def extract_tickers(question: str) -> list[str]:
    """Tickers in the order named.

    Company names and known symbols resolve in any case. A symbol the list does not know, or an ambiguous one
    (T, F, MA, COST), is accepted only with evidence: a cue ($PLTR, "ticker PLTR", "PLTR Corp", "PLTR stock"),
    being joined to another security ("NVDA and PLTR"), or being the only security the question names.
    """
    question = re.sub(r"\bp/e\b", "", question, flags=re.IGNORECASE)
    mixed = any(c.islower() for c in question) and any(c.isupper() for c in question)
    shouted = [r.span() for r in _SHOUTED_RUN.finditer(question)]
    sure, tentative, weak = [], [], []      # (start, end, ticker, cue)
    for m in _TOKEN.finditer(question):
        before, after = question[:m.start()], question[m.end():]
        name = m.group("name")
        if name:
            ticker = _ALIASES[name.lower()]
            if ticker is None:
                continue
            if name.lower() in _WORDLIKE_NAMES:
                if not name[0].isupper() or re.match(r"\s+prices?\b", after, re.I) or before.lower().endswith("price "):
                    continue
                if re.search(r"(?:^|[.?!:;])\s*$", before):
                    tentative.append((m.start(), m.end(), ticker, False))
                    continue
            sure.append((m.start(), m.end(), ticker, False))
            continue
        text = m.group("sym")
        ticker = text.upper()
        if text[0].isdigit():
            sure.append((m.start(), m.end(), ticker, False))
            continue
        cue = bool(_CUE_BEFORE.search(before))
        if ticker in _NOT_TICKERS and not cue:
            continue
        if ticker in _KNOWN_SYMBOLS and ticker not in _AMBIGUOUS:
            sure.append((m.start(), m.end(), ticker, False))
            continue
        if not (text.isupper() and mixed or cue):
            continue
        wrapped = before.endswith("(") and after.startswith(")")
        cue = cue or wrapped or bool(_CUE_AFTER.match(after))
        known = ticker in _KNOWN_SYMBOLS
        if (before.endswith(("-", "'", "’")) or after.startswith("-")
                or re.match(r"['’](?!s\b)", after) or (not known and len(ticker.split(".")[0]) < 2)
                or any(a <= m.start() < b for a, b in shouted)):
            continue
        weak.append((m.start(), m.end(), ticker, cue))

    def joined(a, b):
        a, b = sorted((a, b))
        return bool(_JOINED.fullmatch(question[a[1]:b[0]]))

    # a capitalised everyday-word name at the start of a sentence ("Target price for Apple") needs no rival security
    if not sure:
        sure = tentative[:]
    else:
        sure += [t for t in tentative if any(joined(t, o) for o in sure)]
    accepted = []
    for w in weak:
        ok = w[3] or any(joined(w, o) for o in sure + weak if o is not w)
        if not ok and not sure and len(weak) == 1:
            tk, tail = w[2], question[w[1]:]
            ok = ((2 if "." in tk else 3) <= len(tk.split(".")[0]) <= 5 and tk not in _AMBIGUOUS) or (
                tk in _AMBIGUOUS and not re.match(r"\s+[A-Z][a-z]", tail))
        if ok:
            accepted.append(w)
    seen = []
    for *_, ticker, _cue in sorted(sure + accepted):
        if ticker not in seen:
            seen.append(ticker)
    return seen


def owns_what_it_asks_about(req: Request, log=None) -> bool:
    """A buy, sell, trim or hold decision about a stock the selected portfolio holds. The question need not say
    "my": choosing the portfolio says whose money it is. The risk specialist then reads the position."""
    from datalayer.holdings import SELL_OR_HOLD, held
    if not (req.portfolio and req.tickers):
        return False
    q = req.question.lower()
    if not (re.search(_DECISION, q) or SELL_OR_HOLD.search(q)):
        return False
    return bool(held(req.portfolio, req.tickers, log))


def keyword_router(req: Request) -> list[str]:
    q = req.question.lower()
    if re.search(_CHANGES, q):
        return ["briefer"]
    plan = [name for name, pat in _KEYWORDS.items() if re.search(pat, q)]
    named = bool(req.tickers)
    owns = named and bool(re.search(_OWNS, q))
    personal = owns or bool(re.search(_PERSONAL, q))
    decision = re.search(_DECISION, q) if named and not re.search(_WHAT_IF, q) else None
    if "risk" in plan and named and not personal:
        plan.remove("risk")
        if not plan:
            plan = ["technical"] if re.search(_STOCK_VOL, q) and not re.search(r"\brisk", q) else ["value", "technical"]
    if decision:
        premise = q[:decision.start()]
        if not any(re.search(_KEYWORDS[a], premise) for a in ("value", "technical")):
            plan += [a for a in ("value", "technical") if a not in plan]
    if personal and decision and "risk" not in plan:
        plan.append("risk")
    if owns and "risk" in plan and "value" not in plan and "technical" not in plan:
        plan += ["value", "technical"]
    if not plan and re.search(_MARKET_RECAP, q):
        plan = ["briefer"]
    if not plan and named:
        plan = ["value", "technical"]
    return plan
