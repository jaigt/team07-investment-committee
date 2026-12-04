// Fixed labels for the chat interface. Nothing here is market data.
const AGENTS = {
  value: { name: "Value analyst", role: "Is it cheap?" },
  technical: { name: "Technical analyst", role: "Which way is the trend?" },
  risk: { name: "Risk manager", role: "How risky is it?" },
  briefer: { name: "Market briefer", role: "What happened?" },
};
const agent = (a) => AGENTS[a] || { name: a, role: "" };

const RULES = {
  1: "Rule 1: a risk limit was breached, so risk wins.",
  3: "Rule 3: the analysts disagree, so their views are weighed by your time frame and the heavier side wins.",
  4: "Rule 4: the analysts disagree and neither side is clearly ahead, so both views are shown.",
};
const FLAG_NAMES = { single_stock_limit: "Single-stock limit breached" };
// How the answer was routed and written, in plain words. A failed LLM call keeps its note, e.g. "(llm failed: RateLimitError)".
const sourceName = (s) => s.replace(/^llm/, "LLM").replace(/^keyword/, "Keyword rules").replace(/^plain/, "Template");

const EXAMPLES = [
  { q: "Is AAPL cheap, and how is the trend?", horizon: "long", agent: "value", hint: "Value and technical, long horizon" },
  { q: "Is NVDA overextended?", agent: "technical", hint: "Technical analyst" },
  { q: "How risky is my portfolio, and what if I trim tech?", portfolio: "demo", agent: "risk", hint: "Risk manager, demo portfolio" },
  { q: "What happened in my holdings this week?", portfolio: "demo", agent: "briefer", hint: "Market briefer, demo portfolio" },
];

// The technical analyst describes a trend; its tests did not show it predicts returns, so it is not shown as a call.
const TREND_WORDS = { bullish: "uptrend", bearish: "downtrend", neutral: "no clear trend" };
const SAMPLE_CSV = "ticker,shares,cost_basis\nAAPL,10,150\nMSFT,5,300\nKO,20,\n";
// Words in a question that look like tickers (AAPL, NVDA), for the example buttons.
const tickersIn = (q) => (q.match(/\b[A-Z]{2,5}\b/g) || []).filter((w) => !["AI", "ETF", "I"].includes(w));
// A setup message from the server's data layer is not something a user can act on.
const friendly = (text) => String(text).replace(/\s*\(SEC_USER_AGENT is not set[^)]*\)\)?/, " (the server is not set up to fetch SEC filings yet)");

const HORIZONS = [["", "Auto"], ["short", "Short"], ["medium", "Medium"], ["long", "Long"]];

const PATTERN_NAMES = {
  double_top: "Double top", double_bottom: "Double bottom",
  resistance_breakout: "Resistance breakout", support_breakdown: "Support breakdown",
  head_and_shoulders: "Head and shoulders", inverse_head_and_shoulders: "Inverse head and shoulders",
  ascending_triangle: "Ascending triangle", descending_triangle: "Descending triangle",
  symmetrical_triangle: "Symmetrical triangle",
};

const LEVEL_NAMES = {
  double_top: "Double-top neckline", double_bottom: "Double-bottom neckline",
  resistance_breakout: "Broken resistance", support_breakdown: "Broken support",
  head_and_shoulders: "Head-and-shoulders neckline", inverse_head_and_shoulders: "Inverse head-and-shoulders neckline",
  ascending_triangle: "Triangle top line", descending_triangle: "Triangle bottom line",
  symmetrical_triangle: "Triangle break level",
};
