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
  3: "Rule 3: the horizon sets the weights.",
  4: "Rule 4: the views are still split, so both sides are shown.",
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
