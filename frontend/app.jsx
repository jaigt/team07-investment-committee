// Chat interface for the AI Investment Committee. Talks to the HTTP API in api.py (docs/api.md).
// Every number on screen comes from the response; this file computes nothing about markets.
const { useState, useEffect, useRef } = React;

const API = (new URLSearchParams(location.search).get("api") || "http://localhost:8000").replace(/\/$/, "");

const AGENTS = {
  value: { name: "Value analyst", initial: "V", role: "Is it cheap?" },
  technical: { name: "Technical analyst", initial: "T", role: "Which way is the trend?" },
  risk: { name: "Risk manager", initial: "R", role: "How risky is it?" },
  briefer: { name: "Market briefer", initial: "B", role: "What happened?" },
};
const agent = (a) => AGENTS[a] || { name: a, initial: (a || "?")[0].toUpperCase(), role: "" };

const RULES = {
  1: "Rule 1: a risk limit was breached, so risk wins.",
  3: "Rule 3: the horizon sets the weights.",
  4: "Rule 4: the views are still split, so both sides are shown.",
};
const EXAMPLES = [
  { q: "Is AAPL cheap, and how is the trend?", horizon: "long", hint: "Value and technical, long horizon" },
  { q: "Is NVDA overextended?", hint: "Technical analyst" },
  { q: "How risky is my portfolio, and what if I trim tech?", portfolio: "demo", hint: "Risk manager, demo portfolio" },
  { q: "What happened in my holdings this week?", portfolio: "demo", hint: "Market briefer, demo portfolio" },
];

// Line icons for the four specialists (24x24, drawn with the avatar's colour).
const ICONS = {
  value: <><path d="M3 12V4h8l10 10-8 8L3 12z" /><circle cx="7.5" cy="8.5" r="1.3" /></>,
  technical: <><path d="M3 17l6-6 4 4 8-9" /><path d="M15 6h6v6" /></>,
  risk: <path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6l8-3z" />,
  briefer: <><path d="M5 4h11v14a2 2 0 0 0 2 2H7a2 2 0 0 1-2-2V4z" /><path d="M16 9h3v9a2 2 0 0 1-2 2" /><path d="M8 8h5M8 12h5M8 16h3" /></>,
};

function Avatar({ a, large }) {
  const icon = ICONS[a];
  return (
    <span className={"avatar" + (large ? " lg" : "")} style={{ "--c": `var(--c-${a})` }} title={agent(a).name}>
      {icon ? (
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"
             aria-hidden="true">{icon}</svg>
      ) : agent(a).initial}
    </span>
  );
}

// The app's mark: a rising line with three nodes, one for each voice that agrees.
function BrandMark() {
  return (
    <svg className="logo" viewBox="0 0 40 40" role="img" aria-label="AI Investment Committee">
      <defs>
        <linearGradient id="logoFill" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#2bee7f" /><stop offset="1" stopColor="#b4f05a" />
        </linearGradient>
      </defs>
      <rect width="40" height="40" rx="12" fill="url(#logoFill)" />
      <path d="M9 27l7-7 5 5 10-11" fill="none" stroke="#021208" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="9" cy="27" r="2.6" fill="#021208" /><circle cx="21" cy="25" r="2.6" fill="#021208" />
      <circle cx="31" cy="14" r="2.6" fill="#021208" />
    </svg>
  );
}

// A company logo for a ticker, with a lettered badge when no logo exists (ETFs, indexes, new listings).
// Logos load from financialmodelingprep.com, which is sent only the ticker symbol.
function TickerLogo({ t }) {
  const [failed, setFailed] = useState(false);
  const sym = String(t).toUpperCase();
  return failed ? (
    <span className="tlogo fallback" aria-hidden="true">{sym[0]}</span>
  ) : (
    <img className="tlogo" alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setFailed(true)}
         src={`https://financialmodelingprep.com/image-stock/${encodeURIComponent(sym)}.png`} />
  );
}

function TickerChip({ t }) {
  return <span className="tchip"><TickerLogo t={t} />{String(t).toUpperCase()}</span>;
}

// Words in a question that look like tickers (AAPL, NVDA), for the example buttons.
const tickersIn = (q) => (q.match(/\b[A-Z]{2,5}\b/g) || []).filter((w) => !["AI", "ETF", "I"].includes(w));

function StancePill({ stance, big }) {
  const cls = stance === "bullish" || stance === "bearish" ? stance : "";
  return <span className={"pill " + cls + (big ? " big" : "")}><span className="dot" />{stance}</span>;
}

// The technical analyst describes a trend; its tests did not show it predicts returns, so it is not shown as a call.
const TREND_WORDS = { bullish: "uptrend", bearish: "downtrend", neutral: "no clear trend" };
function TrendPill({ stance }) {
  return <span className="pill"><span className="dot" />{TREND_WORDS[stance] || stance}</span>;
}

// The technical analyst's own numbers, read from its logged row, so the trend and risk are visible at a glance.
const pctText = (v, signed) => `${signed && v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%`;
function techSnapshot(r) {
  const row = r.trace.find((t) => t.tool === "technical_snapshot" && t.status === "ok" && t.output);
  return row ? row.output : null;
}

function TechNumbers({ snap }) {
  const has = (k) => typeof snap[k] === "number";
  const tiles = [];
  if (has("typical_month_move")) tiles.push({ k: "Typical month", v: `±${pctText(snap.typical_month_move)}`, note: "a normal swing, 2 in 3 months", id: "month" });
  if (has("vol_1y")) tiles.push({ k: "Volatility", v: pctText(snap.vol_1y), note: "a year, annualised", tone: snap.vol_1y >= 0.45 ? "warn" : "" });
  if (has("max_drawdown_1y")) tiles.push({ k: "Deepest fall", v: pctText(snap.max_drawdown_1y), note: "peak to trough, 1 year", tone: snap.max_drawdown_1y <= -0.3 ? "bear" : "" });
  if (has("from_52w_high")) tiles.push({ k: "From 52-week high", v: pctText(snap.from_52w_high, true), note: "distance below the peak", tone: "" });
  if (has("above_sma_200")) tiles.push({ k: "Vs 200-day", v: pctText(snap.above_sma_200, true), note: "price against its average", tone: snap.above_sma_200 >= 0 ? "bull" : "bear" });
  if (has("ret_126d")) tiles.push({ k: "6-month return", v: pctText(snap.ret_126d, true), note: "", tone: snap.ret_126d >= 0 ? "bull" : "bear" });
  if (tiles.length === 0) return null;
  const rsi = has("rsi_14") ? snap.rsi_14 : null;
  return (
    <div className="tech-numbers">
      <div className="tiles">
        {tiles.map((t) => (
          <div className={"tile " + (t.tone || "")} key={t.k}>
            <span className="tk">{t.k}</span>
            <b>{t.v}</b>
            {t.note && <small>{t.note}</small>}
          </div>
        ))}
      </div>
      {rsi != null && (
        <div className="rsi" title="RSI: below 30 is often called oversold, above 70 overbought.">
          <span className="tk">RSI {rsi.toFixed(0)}</span>
          <div className="rsi-track" role="img" aria-label={`RSI ${rsi.toFixed(0)} on a scale of 0 to 100`}>
            <span className="zone lo" /><span className="zone hi" />
            <i style={{ left: `${Math.max(0, Math.min(100, rsi))}%` }} />
          </div>
          <div className="rsi-scale"><span>oversold</span><span>overbought</span></div>
        </div>
      )}
    </div>
  );
}

function FindingCard({ f, onEvidence, snap }) {
  const pct = Math.round(f.confidence * 100);
  return (
    <div className="finding" style={{ "--c": `var(--c-${f.agent})` }}>
      <div className="head">
        <Avatar a={f.agent} />
        <span className="name">{agent(f.agent).name}</span>
        {f.agent === "technical" ? <TrendPill stance={f.stance} /> : <StancePill stance={f.stance} />}
      </div>
      <div className="conf" role="img" aria-label={`Signal strength ${pct} percent`}
           title="How strongly the signals lean one way. It is not a probability that the call is right.">
        <span className="num">{pct}%</span>
        <div className="bar"><span style={{ width: `${pct}%` }} /></div>
        <small>signal strength</small>
      </div>
      <p>{friendly(f.summary)}</p>
      {f.would_change && <div className="change"><b>Would change:</b> {f.would_change}</div>}
      {f.risk_flags.length > 0 && (
        <div className="flags">{f.risk_flags.map((r) => <span key={r} className="pill bearish">{r}</span>)}</div>
      )}
      {f.evidence.length > 0 && (
        <div className="ev">
          Evidence
          {f.evidence.map((id) => <button type="button" key={id} onClick={() => onEvidence(id)}>#{id}</button>)}
        </div>
      )}
    </div>
  );
}

function Verdict({ r }) {
  const res = r.resolution;
  const v = res.votes;
  const total = v ? v.bullish + v.bearish : 0;
  return (
    <div className={"card verdict-card " + (res.stance === "bullish" || res.stance === "bearish" ? res.stance : "")}>
      <h2>Committee verdict</h2>
      <div className="verdict">
        <div className="vrow">
          <StancePill stance={res.stance} big />
          <p className="vtrace">{res.trace}</p>
        </div>
        <div className="rule">
          {res.rule ? RULES[res.rule] : "The specialists did not disagree."}
          {res.show_both_sides && res.lean && ` The weighted vote leans ${res.lean}, but this is not a verdict.`}
        </div>
        {(res.rule === 3 || res.rule === 4) && (
          <small className="votenote">The scores above are each analyst's signal strength, weighted by time frame. They are scores, not probabilities.</small>
        )}
        {v && total > 0 && (
          <div className="votes">
            <div className="votebar" role="img" aria-label={`Weighted vote, from signal strength: bullish ${v.bullish}, bearish ${v.bearish}`}>
              <div className="b" style={{ width: `${(v.bullish / total) * 100}%` }} />
              <div className="r" style={{ width: `${(v.bearish / total) * 100}%` }} />
            </div>
            <div className="votelabels"><span>Bullish {v.bullish}</span><span>Bearish {v.bearish}</span></div>
          </div>
        )}
      </div>
    </div>
  );
}

const LEVEL_NAMES = {
  double_top: "Double-top neckline", double_bottom: "Double-bottom neckline",
  resistance_breakout: "Broken resistance", support_breakdown: "Broken support",
  head_and_shoulders: "Head-and-shoulders neckline", inverse_head_and_shoulders: "Inverse head-and-shoulders neckline",
  ascending_triangle: "Triangle top line", descending_triangle: "Triangle bottom line",
  symmetrical_triangle: "Triangle break level",
};

// Support, resistance and confirmed-pattern levels, read from the technical analyst's logged row.
function chartLevels(r) {
  const row = r.trace.find((t) => t.tool === "technical_snapshot" && t.status === "ok" && t.output);
  if (!row) return [];
  const o = row.output;
  const out = [];
  if (o.nearest_support) out.push({ price: o.nearest_support.price, label: "Support", kind: "sup" });
  if (o.nearest_resistance) out.push({ price: o.nearest_resistance.price, label: "Resistance", kind: "res" });
  (o.patterns || []).filter((p) => p.status === "confirmed").forEach((p) => out.push({
    price: p.level, label: LEVEL_NAMES[p.pattern] || p.pattern, kind: p.direction === "bullish" ? "sup" : "res",
  }));
  return out.filter((l, i) => out.findIndex((m) => m.price === l.price) === i);
}

const money = (v) => (v == null ? "–" : `$${v.toFixed(2)}`);

function PriceChart({ data, levels, title }) {
  const [hover, setHover] = useState(null);
  const W = 800, H = 300, L = 6, R = 62, T = 14, B = 26;
  const n = data.close.length;
  const all = [...data.close, ...data.sma_50, ...data.sma_200].filter((v) => v != null);
  let lo = Math.min(...all), hi = Math.max(...all);
  const shown = levels.filter((l) => l.price >= lo * 0.85 && l.price <= hi * 1.15);
  shown.forEach((l) => { lo = Math.min(lo, l.price); hi = Math.max(hi, l.price); });
  const pad = (hi - lo) * 0.07 || 1;
  lo -= pad; hi += pad;
  const x = (i) => L + (i / Math.max(1, n - 1)) * (W - L - R);
  const y = (v) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const path = (s) => {
    let d = "", pen = false;
    s.forEach((v, i) => {
      if (v == null) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)} `;
      pen = true;
    });
    return d;
  };
  const closePath = path(data.close);
  const area = `${closePath}L${x(n - 1).toFixed(1)},${H - B} L${x(0).toFixed(1)},${H - B} Z`;
  const ticks = [0, 1, 2, 3, 4].map((k) => lo + ((hi - lo) * k) / 4);
  const months = [];
  let lastX = -1e9;
  data.dates.forEach((d, i) => {
    if (i > 0 && d.slice(0, 7) === data.dates[i - 1].slice(0, 7)) return;
    if (x(i) - lastX < 70) return;
    months.push([i, new Date(`${d}T00:00:00`).toLocaleString("en", { month: "short" })]);
    lastX = x(i);
  });
  const i = hover ?? n - 1;
  const move = (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const fx = ((e.clientX - rect.left) / rect.width) * W;
    setHover(Math.max(0, Math.min(n - 1, Math.round(((fx - L) / (W - L - R)) * (n - 1)))));
  };
  const color = (k) => (k === "sup" ? "var(--bull)" : "var(--bear)");
  return (
    <>
      <div className="chart-head">
        <h2>{title}</h2>
        <div className="readout">
          {data.dates[i]} · Close <b>{money(data.close[i])}</b> · 50-day {money(data.sma_50[i])} · 200-day {money(data.sma_200[i])}
        </div>
      </div>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} onMouseMove={move} onMouseLeave={() => setHover(null)}
           role="img" aria-label={`${data.ticker} daily closes for the last year with 50- and 200-day averages`}>
        <defs>
          <linearGradient id="closeFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--line-close)" stopOpacity=".22" />
            <stop offset="100%" stopColor="var(--line-close)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {ticks.map((t, k) => (
          <g key={k}>
            <line className="grid" x1={L} x2={W - R} y1={y(t)} y2={y(t)} />
            <text className="axis" x={W - R + 8} y={y(t) + 4}>{t.toFixed(0)}</text>
          </g>
        ))}
        {months.map(([mi, label]) => <text key={mi} className="axis" x={x(mi)} y={H - 6}>{label}</text>)}
        <path className="area" d={area} />
        <path className="ln s200" d={path(data.sma_200)} />
        <path className="ln s50" d={path(data.sma_50)} />
        <path className="ln close" d={closePath} />
        {shown.map((l) => (
          <g key={l.label + l.price}>
            <line className="lvl" x1={L} x2={W - R} y1={y(l.price)} y2={y(l.price)} stroke={color(l.kind)} />
            <text className="lvl-label" x={L + 4} y={y(l.price) - 5} fill={color(l.kind)}>{l.label} {money(l.price)}</text>
          </g>
        ))}
        {data.close[i] != null && (
          <g>
            <line className="cursor" x1={x(i)} x2={x(i)} y1={T} y2={H - B} />
            <circle className="dotc" cx={x(i)} cy={y(data.close[i])} r="4.5" />
          </g>
        )}
      </svg>
      <div className="legend">
        <span><i style={{ background: "var(--line-close)" }} />Close</span>
        <span><i style={{ background: "var(--line-50)" }} />50-day average</span>
        <span><i style={{ background: "var(--line-200)" }} />200-day average</span>
        {shown.some((l) => l.kind === "sup") && <span><i className="dash" style={{ color: "var(--bull)" }} />Support</span>}
        {shown.some((l) => l.kind === "res") && <span><i className="dash" style={{ color: "var(--bear)" }} />Resistance</span>}
      </div>
    </>
  );
}

function ChartCard({ ticker, levels }) {
  const [state, setState] = useState({ status: "loading" });
  useEffect(() => {
    let live = true;
    fetch(`${API}/chart/${encodeURIComponent(ticker)}`)
      .then(async (res) => {
        const j = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(typeof j.detail === "string" ? j.detail : `status ${res.status}`);
        return j;
      })
      .then((data) => live && setState({ status: "done", data }))
      .catch((e) => live && setState({ status: "error", error: e.message || "could not load prices" }));
    return () => { live = false; };
  }, [ticker]);
  return (
    <div className="card">
      {state.status === "loading" && <div className="chart-empty"><span className="spinner" /> Loading {ticker} prices…</div>}
      {state.status === "error" && <div className="chart-empty">No price chart for {ticker}: {state.error}</div>}
      {state.status === "done" && (
        <>
          <PriceChart data={state.data} levels={levels} title={<><TickerLogo t={ticker} />{`${ticker} · last 12 months`}</>} />
          <div className="chart-note">
            Prices from {state.data.source}, shown for context. The numbers the committee relies on are the ones in the tool trace.
          </div>
        </>
      )}
    </div>
  );
}

function TraceTable({ rows, highlight, open, setOpen }) {
  const [expanded, setExpanded] = useState(null);
  const hlRef = useRef(null);
  useEffect(() => {
    if (highlight != null && open && hlRef.current) hlRef.current.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [highlight, open]);
  return (
    <details className="trace" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Tool trace <span className="count">{rows.length} {rows.length === 1 ? "row" : "rows"}: every number comes from here</span></summary>
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>#</th><th>Tool</th><th>Arguments</th><th>Source</th><th>As of</th><th>Kind</th><th>Status</th></tr>
          </thead>
          <tbody>
            {rows.map((t) => (
              <React.Fragment key={t.id}>
                <tr
                  ref={t.id === highlight ? hlRef : null}
                  className={"clickable" + (t.id === highlight ? " hl" : "")}
                  onClick={() => setExpanded(expanded === t.id ? null : t.id)}
                >
                  <td>{t.id}</td>
                  <td><code>{t.tool}</code></td>
                  <td><code>{JSON.stringify(t.args)}</code></td>
                  <td>{t.source || "–"}</td>
                  <td>{t.as_of_date || "–"}</td>
                  <td>{t.derived ? "computed" : "raw"}</td>
                  <td>{t.status === "ok" ? "ok" : <span className="pill bearish">error</span>}</td>
                </tr>
                {expanded === t.id && (
                  <tr><td colSpan="7">
                    {t.error && <p>{t.error}</p>}
                    <pre>{JSON.stringify(t.output, null, 2)}</pre>
                  </td></tr>
                )}
              </React.Fragment>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

// The risk manager's logged numbers, read back as a short plain-English summary. Same figures as the written answer,
// laid out so a first-time user can tell what matters. Nothing here is computed beyond formatting.
function riskSnapshot(r) {
  const row = r.trace.find((t) => t.tool === "portfolio_weights" && t.status === "ok" && t.output && t.output.positions);
  return row ? row.output : null;
}

const share = (v) => `${(v * 100).toFixed(v < 0.1 ? 1 : 0)}%`;
const move = (v) => `${v >= 0 ? "up" : "down"} ${(Math.abs(v) * 100).toFixed(1)}%`;
const toneOf = (v) => (v > 0 ? "bull" : v < 0 ? "bear" : "");
const traceRow = (r, tool) => {
  const row = r.trace.find((t) => t.tool === tool && t.status === "ok" && t.output);
  return row ? row.output : null;
};

// One layout for every analyst: a short plain sentence, labelled numbers, and a one-line caveat.
function PlainBox({ title, lead, tiles = [], note, children }) {
  return (
    <div className="plain">
      <div className="plain-head">In plain English{title ? ` · ${title}` : ""}</div>
      <p className="plain-lead">{lead}</p>
      {tiles.length > 0 && (
        <div className="tiles">
          {tiles.map((t) => (
            <div className={"tile " + (t.tone || "")} key={t.k} title={t.tip || ""}>
              <span className="tk">{t.k}</span><b>{t.v}</b>{t.note && <small>{t.note}</small>}
            </div>
          ))}
        </div>
      )}
      {children}
      {note && <p className="plain-note">{note}</p>}
    </div>
  );
}

function RiskPlain({ o }) {
  const limit = share(o.weight_limit);
  const n = o.positions.length;
  const over = o.breaches.length;
  const lead = n === 1
    ? `All of your money is in one holding, ${o.positions[0].ticker}.`
    : over === 0
      ? `No single holding is more than ${limit} of your portfolio, which is the guideline we check.`
      : `Your money is concentrated: ${o.max_ticker} is ${share(o.max_weight)} of the portfolio, and ${over === n ? "every holding is" : `${over} of ${n} holdings are`} above the ${limit} guideline for one stock.`;
  const tiles = [
    { k: "Portfolio value", v: usd(o.portfolio_value), note: `${n} ${n === 1 ? "holding" : "holdings"}` },
    { k: "Biggest holding", v: `${o.max_ticker} ${share(o.max_weight)}`, note: `guideline: ${limit} each`, tone: over ? "warn" : "" },
  ];
  const hasVol = typeof o.volatility === "number";
  if (hasVol) {
    tiles.push({ k: "Yearly swing", v: share(o.volatility), note: "how much it moves up and down", tip: "Annualized volatility: the typical size of the portfolio's ups and downs over a year." });
    tiles.push({ k: "Worst fall", v: share(o.max_drawdown), note: "peak to low, past year", tone: o.max_drawdown >= 0.3 ? "bear" : "", tip: "Maximum drawdown: the biggest drop from a high point to a low point." });
    tiles.push({ k: "A bad day", v: usd(o.var_95_usd), note: `about ${share(o.var_95)} of the value, 1 day in 20`, tip: "Value at Risk (95%, one day): on about 1 day in 20 the portfolio lost at least this much in the past. Real losses can be bigger." });
  }
  return <PlainBox title="risk" lead={lead} tiles={tiles}
    note={hasVol ? "\"A bad day\" is what the portfolio lost on its worst 1 day in 20 over the past year. Losses can be larger, so treat it as a guide, not a limit." : null} />;
}

function TechPlain({ o }) {
  const has = (k) => typeof o[k] === "number";
  const dir = has("above_sma_200") ? `${Math.abs(o.above_sma_200 * 100).toFixed(1)}% ${o.above_sma_200 >= 0 ? "above" : "below"} its 200-day average` : null;
  const lead = `${o.ticker} is in ${o.stance === "bullish" ? "an uptrend" : o.stance === "bearish" ? "a downtrend" : "no clear trend"}${dir ? `: its price is ${dir}` : ""}.`
    + (has("typical_month_move") ? ` In a typical month it moves about ${(o.typical_month_move * 100).toFixed(1)}% either way.` : "");
  const sup = o.nearest_support && o.nearest_support.price ? ` Nearest price floor to watch: ${usd(o.nearest_support.price)}.` : "";
  return (
    <PlainBox title="trend" lead={lead} note={`This describes the recent trend and risk. It is not a forecast, and past trends have not reliably predicted what comes next.${sup}`}>
      <TechNumbers snap={o} />
    </PlainBox>
  );
}

function ValuePlain({ o }) {
  const pe = typeof o.pe === "number" ? o.pe : typeof o.pe_ratio === "number" ? o.pe_ratio : null;
  if (pe == null || o.foreign_filer || o.stale_financials || o.earnings_negative) return null;
  const last = o.latest || {};
  let lead = `${o.ticker} trades at ${pe.toFixed(1)} times its yearly profit per share (its P/E).`;
  if (typeof o.pe_vs_peers === "number") {
    lead += ` That is ${Math.abs(o.pe_vs_peers * 100).toFixed(0)}% ${o.pe_vs_peers >= 0 ? "more expensive" : "cheaper"} than similar companies, whose typical P/E is ${o.peer_median_pe.toFixed(1)}.`;
  }
  const tiles = [{ k: "P/E", v: `${pe.toFixed(1)}x`, note: "price paid per $1 of yearly profit", tip: "Price-to-earnings: the share price divided by profit per share over a year. Higher means you pay more for each dollar of profit." }];
  if (typeof o.peer_median_pe === "number") tiles.push({ k: "Similar companies", v: `${o.peer_median_pe.toFixed(1)}x`, note: "their typical P/E" });
  if (typeof o.pe_vs_history === "number") tiles.push({ k: "Vs its own past", v: `${o.pe_vs_history >= 0 ? "+" : "−"}${Math.abs(o.pe_vs_history * 100).toFixed(0)}%`, note: `against its ${o.pe_history_years}-year typical P/E` });
  if (typeof last.revenue_growth === "number") tiles.push({ k: "Sales growth", v: `${last.revenue_growth >= 0 ? "+" : "−"}${Math.abs(last.revenue_growth * 100).toFixed(1)}%`, note: "latest fiscal year", tone: toneOf(last.revenue_growth) });
  if (typeof last.net_margin === "number") tiles.push({ k: "Profit margin", v: share(last.net_margin), note: "kept as profit from each $1 of sales", tone: toneOf(last.net_margin) });
  if (o.quality_checks) tiles.push({ k: "Quality checks", v: `${o.quality_passed} of ${o.quality_checks}`, note: "basic financial-health tests" });
  return <PlainBox title="valuation" lead={lead} tiles={tiles}
    note="Cheaper than similar companies is not the same as a good buy: a lower P/E can reflect slower growth or higher risk." />;
}

function BrieferPlain({ r }) {
  const m = traceRow(r, "market_brief");
  const pf = traceRow(r, "portfolio_brief");
  const spy = m && m.indices && m.indices.SPY;
  if (!spy && !pf) return null;
  const when = m && m.intraday ? "so far today" : "on the day";
  const parts = [];
  if (spy) parts.push(`The S&P 500 (SPY) is ${move(spy.day_return)} ${when}${typeof spy.week_return === "number" ? ` and ${move(spy.week_return)} over the week` : ""}.`);
  const mover = pf && pf.positions.find((p) => p.ticker === pf.biggest_mover);
  if (pf) parts.push(`Your portfolio is worth ${usd(pf.portfolio_value)}${mover ? `, and ${mover.ticker} moved the most (${move(mover.day_return)})` : ""}.`);
  const tiles = [];
  if (spy) {
    tiles.push({ k: "Market today", v: `${spy.day_return >= 0 ? "+" : "−"}${Math.abs(spy.day_return * 100).toFixed(2)}%`, note: "S&P 500 (SPY)", tone: toneOf(spy.day_return) });
    if (typeof spy.week_return === "number") tiles.push({ k: "Market, week", v: `${spy.week_return >= 0 ? "+" : "−"}${Math.abs(spy.week_return * 100).toFixed(2)}%`, note: "S&P 500 (SPY)", tone: toneOf(spy.week_return) });
  }
  if (pf) tiles.push({ k: "Your portfolio", v: usd(pf.portfolio_value), note: `${pf.positions.length} holdings` });
  if (m && typeof m.ten_year_yield === "number") tiles.push({ k: "10-year yield", v: `${(m.ten_year_yield * 100).toFixed(2)}%`, note: typeof m.ten_year_change_bp === "number" ? `${m.ten_year_change_bp >= 0 ? "+" : "−"}${Math.abs(m.ten_year_change_bp)} basis points` : "US government borrowing rate", tip: "The 10-year Treasury yield: what the US government pays to borrow for ten years. It moves with interest-rate expectations." });
  return (
    <PlainBox title="what happened" lead={parts.join(" ")} tiles={tiles}
      note="This is a recap of price moves, not a forecast. A basis point is one hundredth of a percentage point.">
      {pf && (
        <table className="ptable mini">
          <thead><tr><th>Holding</th><th>Today</th><th>Week</th><th>Share of portfolio</th></tr></thead>
          <tbody>
            {pf.positions.map((p) => (
              <tr key={p.ticker}>
                <td><TickerChip t={p.ticker} /></td>
                <td className={"num " + toneOf(p.day_return)}>{p.day_return >= 0 ? "+" : "−"}{Math.abs(p.day_return * 100).toFixed(2)}%</td>
                <td className={"num " + toneOf(p.week_return)}>{typeof p.week_return === "number" ? `${p.week_return >= 0 ? "+" : "−"}${Math.abs(p.week_return * 100).toFixed(2)}%` : "–"}</td>
                <td className="num">{share(p.weight)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </PlainBox>
  );
}

// The plain-English boxes that apply to this answer, one per specialist that ran.
function plainFor(r) {
  const out = [];
  if (r.plan.includes("value")) { const o = traceRow(r, "value_snapshot"); if (o) out.push(ValuePlain({ o })); }
  if (r.plan.includes("technical")) { const o = traceRow(r, "technical_snapshot"); if (o) out.push(<TechPlain key="t" o={o} />); }
  if (r.plan.includes("risk")) { const o = riskSnapshot(r); if (o) out.push(<RiskPlain key="r" o={o} />); }
  if (r.plan.includes("briefer")) out.push(BrieferPlain({ r }));
  return out.filter(Boolean).map((el, i) => (el.key ? el : React.cloneElement(el, { key: i })));
}

// A setup message from the server's data layer is not something a user can act on.
const friendly = (text) => String(text).replace(/\s*\(SEC_USER_AGENT is not set[^)]*\)\)?/, " (the server is not set up to fetch SEC filings yet)");

function Turn({ turn, onPick, label }) {
  const [highlight, setHighlight] = useState(null);
  const [traceOpen, setTraceOpen] = useState(false);
  const r = turn.data;
  const showEvidence = (id) => { setHighlight(id); setTraceOpen(true); };
  const asked = [turn.horizon && `horizon: ${turn.horizon}`, turn.portfolio && `portfolio: ${label || turn.portfolio}`]
    .filter(Boolean).join(" · ");
  return (
    <div className="turn">
      <div className="q">{turn.question}{asked && <small>{asked}</small>}</div>
      {turn.status === "asking" && (
        <div className="card ask" role="group" aria-label="Choose a time frame">
          <p>{turn.prompt}</p>
          <div className="choices">
            {turn.options.map((o) => (
              <button type="button" key={o.value} className="choice" onClick={() => onPick(turn, o.value)}>{o.label}</button>
            ))}
            <button type="button" className="choice plain" onClick={() => onPick(turn, "")}>No preference</button>
          </div>
        </div>
      )}
      {turn.status === "loading" && (
        <div className="card loading"><span className="spinner" />The committee is working on it…</div>
      )}
      {turn.status === "error" && <div className="card error" role="alert">{turn.error}</div>}
      {turn.status === "done" && (
        <>
          <div className="card answer-card">
            <h2>Answer</h2>
            {plainFor(r)}
            {plainFor(r).length > 0 && <div className="plain-sub">Full written answer</div>}
            <div className="answer">{friendly(label && r.portfolio ? r.answer.split(r.portfolio).join(label) : r.answer)}</div>
            <div className="meta">
              {r.plan.length === 0 && <span className="pill warn">no specialist matched</span>}
              {r.plan.map((a) => (
                <span key={a} className="who"><Avatar a={a} />{agent(a).name}</span>
              ))}
              <span>routed by {r.plan_source} · written by {r.draft_source}{r.horizon && ` · ${r.horizon} horizon`}</span>
            </div>
          </div>
          {r.findings.length > 0 && <Verdict r={r} />}
          {r.plan.includes("technical") && r.tickers.length > 0 && (
            <ChartCard ticker={r.tickers[0]} levels={chartLevels(r)} />
          )}
          {r.findings.length > 0 && (
            <div className="findings">
              {r.findings.map((f) => <FindingCard key={f.agent} f={f} onEvidence={showEvidence} snap={f.agent === "technical" ? techSnapshot(r) : null} />)}
            </div>
          )}
          {r.dropped.length > 0 && (
            <div className="card dropped">
              <h2>Removed by the fact checker</h2>
              These sentences had numbers that could not be traced to the tool log, so they were left out of the answer:
              <ul>{r.dropped.map((s, i) => <li key={i}>{s}</li>)}</ul>
            </div>
          )}
          <TraceTable rows={r.trace} highlight={highlight} open={traceOpen} setOpen={setTraceOpen} />
        </>
      )}
    </div>
  );
}

async function askCommittee(body) {
  let res;
  try {
    res = await fetch(`${API}/ask`, {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
    });
  } catch {
    throw new Error(
      `Could not reach the committee API at ${API}. Start it with: COMMITTEE_MOCK=1 uvicorn --factory api:create_app --reload`);
  }
  if (!res.ok) {
    let detail = "";
    try { const j = await res.json(); detail = typeof j.detail === "string" ? j.detail : "invalid request"; } catch {}
    throw new Error(detail || `The API answered with status ${res.status}.`);
  }
  return res.json();
}

// Saved portfolios live on the server under a private id this browser makes up; there are no accounts.
// The ids are remembered here so the dropdown can list them. Anyone who knows an id can read that portfolio.
const MINE_KEY = "committee.portfolios";
function loadMine() { try { return JSON.parse(localStorage.getItem(MINE_KEY)) || []; } catch { return []; } }
function rememberMine(list) { try { localStorage.setItem(MINE_KEY, JSON.stringify(list)); } catch {} }
const newPortfolioId = () => "p-" + Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) => b.toString(16).padStart(2, "0")).join("");

async function postJson(path, body) {
  let res;
  try {
    res = await fetch(`${API}${path}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  } catch { throw new Error(`Could not reach the committee API at ${API}.`); }
  const j = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof j.detail === "string" ? j.detail : `The API answered with status ${res.status}.`);
  return j;
}

const SAMPLE_CSV = "ticker,shares,cost_basis\nAAPL,10,150\nMSFT,5,300\nKO,20,\n";

// "Add your portfolio": upload or paste a CSV, or read the positions from a connected broker.
function PortfolioPanel({ brokers, onSaved, onClose }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [label, setLabel] = useState("");
  const [keyId, setKeyId] = useState("");
  const [secret, setSecret] = useState("");
  const id = useRef(newPortfolioId()).current;

  async function save(path, body, name) {
    setBusy(true); setError("");
    try {
      const out = await postJson(path, body);
      onSaved({ id: out.portfolio, label: label.trim() || name, n: out.positions.length },
              body.key_id ? { key_id: body.key_id, secret: body.secret } : null);
    } catch (e) { setError(e.message); } finally { setBusy(false); setKeyId(""); setSecret(""); }   // pasted keys never linger
  }
  const readFile = (f) => { if (f) f.text().then((t) => { setText(t); if (!label) setLabel(f.name.replace(/\.csv$/i, "")); }); };

  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal" role="dialog" aria-modal="true" aria-label="Add your portfolio" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h2>Add your portfolio</h2>
          <button type="button" className="x" onClick={onClose} aria-label="Close">×</button>
        </div>
        <p className="modal-note">
          The risk manager and market briefer read your holdings from here. They are saved on the committee server under a
          private id kept in this browser, with no account. Anyone who has that id could read them, so use a sample portfolio if you
          would rather not share real holdings.
        </p>

        <div className="modal-sec">
          <b>Connect your Alpaca paper account</b>
          <input className="name" type="password" autoComplete="off" value={keyId} onChange={(e) => setKeyId(e.target.value)}
                 placeholder="Paper key id" aria-label="Alpaca paper key id" />
          <input className="name" type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)}
                 placeholder="Paper secret" aria-label="Alpaca paper secret" />
          <button type="button" className="choice" disabled={busy || !keyId.trim() || !secret.trim()}
                  onClick={() => save("/portfolio/sync", { name: id, provider: "alpaca", key_id: keyId.trim(), secret: secret.trim() }, "Alpaca paper")}>
            Read my positions
          </button>
          <small>Use <b>paper-trading</b> keys only, never a live account's. The server uses them once to read your positions
            (it cannot place orders) and does not store or log them.</small>
          {brokers.includes("alpaca") && (
            <button type="button" className="link" disabled={busy}
                    onClick={() => save("/portfolio/sync", { name: id, provider: "alpaca" }, "Shared Alpaca account")}>
              Or use the server's shared demo account
            </button>
          )}
        </div>

        <div className="modal-sec">
          <b>Upload or paste a CSV</b>
          <input type="file" accept=".csv,text/csv" onChange={(e) => readFile(e.target.files[0])} aria-label="Choose a CSV file" />
          <textarea className="csv" value={text} onChange={(e) => setText(e.target.value)} rows={6} spellCheck={false}
                    placeholder={"ticker,shares,cost_basis\nAAPL,10,150\nMSFT,5"} aria-label="CSV text" />
          <small>Columns: <code>ticker</code>, <code>shares</code>, and optionally <code>cost_basis</code> (per share).{" "}
            <button type="button" className="link" onClick={() => setText(SAMPLE_CSV)}>Use a sample</button></small>
          <input className="name" value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Name it (optional)" aria-label="Portfolio name" maxLength={30} />
        </div>

        {error && <div className="modal-error" role="alert">{error}</div>}
        <div className="modal-actions">
          <button type="button" className="choice plain" onClick={onClose}>Cancel</button>
          <button type="button" className="primary" disabled={busy || !text.trim()}
                  onClick={() => save("/portfolio", { name: id, csv: text }, "My portfolio")}>
            {busy ? "Saving…" : "Save portfolio"}
          </button>
        </div>
      </div>
    </div>
  );
}

const usd = (v) => (v == null ? "–" : v.toLocaleString("en-US", { style: "currency", currency: "USD" }));
const pctOf = (v, signed) => (v == null ? "–" : `${signed && v > 0 ? "+" : ""}${(v * 100).toFixed(1)}%`);

// The saved positions of the selected portfolio, with live price, value and weight when the server has prices.
function PortfolioCard({ data, label, sync }) {
  const rows = [...data.positions].sort((a, b) => (b.market_value || 0) - (a.market_value || 0));
  const total = rows.reduce((t, p) => t + (p.market_value || 0), 0);
  const priced = rows.some((p) => p.market_value != null);
  return (
    <details className="card pcard" open>
      <summary>
        <span className="ptitle">{label || data.portfolio}</span>
        <span className="pmeta">{rows.length} {rows.length === 1 ? "position" : "positions"}{priced && <> · <b>{usd(total)}</b></>}</span>
        {sync && sync.ok && <span className="pmeta">synced {sync.at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>}
      </summary>
      <div className="table-wrap">
        <table className="ptable">
          <thead><tr><th>Holding</th><th>Shares</th><th>Price</th><th>Value</th><th>Weight</th><th>Gain</th></tr></thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.ticker}>
                <td><TickerChip t={p.ticker} /></td>
                <td className="num">{p.shares}</td>
                <td className="num">{usd(p.last_price)}</td>
                <td className="num">{usd(p.market_value)}</td>
                <td className="num">
                  {p.weight != null ? <span className="wt"><i style={{ width: `${Math.max(2, Math.round(p.weight * 70))}px` }} />{pctOf(p.weight)}</span> : "–"}
                </td>
                <td className={"num " + (p.gain_pct > 0 ? "up" : p.gain_pct < 0 ? "down" : "")}>{pctOf(p.gain_pct, true)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!priced && <div className="chart-note">Live prices are not available from this server, so only shares are shown.</div>}
    </details>
  );
}

function App() {
  const [turns, setTurns] = useState([]);
  const [text, setText] = useState("");
  const [horizon, setHorizon] = useState("");
  const [portfolio, setPortfolio] = useState("");
  const [health, setHealth] = useState(null);
  const [mine, setMine] = useState(loadMine);
  const [adding, setAdding] = useState(false);
  const keys = useRef({});                 // portfolio id -> the user's paper keys. In memory only: gone on reload, never saved
  const [sync, setSync] = useState(null);  // { id, at, ok, text } for the selected portfolio
  const [holdings, setHoldings] = useState(null);
  const bottom = useRef(null);
  const busy = turns.some((t) => t.status === "loading");

  useEffect(() => {
    fetch(`${API}/health`).then((r) => r.json()).then(setHealth).catch(() => setHealth(false));
  }, []);
  // Load the selected portfolio's positions, and again whenever a sync changes them.
  useEffect(() => {
    if (!portfolio) { setHoldings(null); return undefined; }
    let live = true;
    fetch(`${API}/portfolio/${encodeURIComponent(portfolio)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => live && setHoldings(d))
      .catch(() => live && setHoldings(null));
    return () => { live = false; };
  }, [portfolio, sync && sync.at]);
  useEffect(() => { bottom.current && bottom.current.scrollIntoView({ behavior: "smooth", block: "end" }); }, [turns]);

  const labelOf = (id) => (id === "demo" ? "demo" : (mine.find((m) => m.id === id) || {}).label || "");

  function saved(p, k) {
    if (k) keys.current[p.id] = k;
    const list = [...mine.filter((m) => m.id !== p.id), p];
    setMine(list); rememberMine(list); setPortfolio(p.id); setAdding(false);
    if (k) setSync({ id: p.id, at: new Date(), ok: true, text: `${p.n} positions` });
  }

  // Re-read the positions from Alpaca with the keys held in memory. Returns when the saved portfolio is up to date.
  async function refresh(id) {
    const k = keys.current[id];
    if (!k) return;
    try {
      const out = await postJson("/portfolio/sync", { name: id, provider: "alpaca", ...k });
      setMine((list) => { const next = list.map((m) => (m.id === id ? { ...m, n: out.positions.length } : m)); rememberMine(next); return next; });
      setSync({ id, at: new Date(), ok: true, text: `${out.positions.length} positions` });
    } catch (e) {
      setSync({ id, at: new Date(), ok: false, text: e.message });
    }
  }
  useEffect(() => {
    if (!portfolio || !keys.current[portfolio]) return undefined;
    const t = setInterval(() => refresh(portfolio), 60000);
    return () => clearInterval(t);
  }, [portfolio]);

  async function run(id, question, h, p) {
    setTurns((t) => t.map((x) => (x.id === id ? { ...x, horizon: h, status: "loading", options: undefined } : x)));
    const body = { question, ...(h && { horizon: h }), ...(p && { portfolio: p }) };
    try {
      const data = await askCommittee(body);
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, status: "done", data } : x)));
    } catch (e) {
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, status: "error", error: e.message } : x)));
    }
  }

  // A buy / sell / hold question with no time frame gets one question back first, like a trader would ask.
  async function send(q, opts) {
    const question = (q ?? text).trim();
    if (!question || busy) return;
    const h = opts ? (opts.horizon || "") : horizon;
    const p = opts ? (opts.portfolio || "") : portfolio;
    const id = Date.now();
    setTurns((t) => [...t, { id, question, horizon: h, portfolio: p, status: "loading" }]);
    setText("");
    if (p && keys.current[p]) await refresh(p);    // answer from the account as it is now
    if (!h) {
      try {
        const res = await fetch(`${API}/clarify`, {
          method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ question }),
        });
        const c = res.ok ? await res.json() : null;
        if (c && c.needs_horizon) {
          setTurns((t) => t.map((x) => (x.id === id ? { ...x, status: "asking", prompt: c.prompt, options: c.options } : x)));
          return;
        }
      } catch {}   // if the check fails, just answer
    }
    run(id, question, h, p);
  }

  const mode = health === null ? ["checking…", ""] : health === false ? ["API offline", "bearish"]
    : health.mock ? ["mock data", "warn"] : [health.llm ? "live + LLM" : "live data", "bullish"];

  return (
    <div className="app">
      <header className="top">
        <div className="brand">
          <BrandMark />
          <div>
            <h1>AI Investment Committee</h1>
            <p>Every number is traced to the tool log.</p>
          </div>
        </div>
        <span className={"pill " + mode[1]} title={API}><span className="dot" />{mode[0]}</span>
      </header>

      {holdings && <PortfolioCard data={holdings} sync={sync && sync.id === portfolio ? sync : null}
                                  label={(mine.find((m) => m.id === portfolio) || {}).label || (portfolio === "demo" ? "Demo portfolio" : null)} />}

      {turns.length === 0 && (
        <div className="hero">
          <div className="team">
            {Object.keys(AGENTS).map((a) => (
              <div className="member" key={a}><Avatar a={a} large />{AGENTS[a].name}</div>
            ))}
          </div>
          <h2>Ask the committee</h2>
          <p>Four specialists look at any stock, ETF or portfolio. When they disagree, a fixed set of rules decides what you hear.</p>
          <div className="examples">
            {EXAMPLES.map((e) => (
              <button type="button" key={e.q} className="example" onClick={() => send(e.q, e.portfolio && portfolio && portfolio !== "demo" ? { ...e, portfolio } : e)}>
                {tickersIn(e.q).length > 0 && <span className="tickers">{tickersIn(e.q).map((t) => <TickerChip key={t} t={t} />)}</span>}
                {e.q}<small>{e.hint}</small>
              </button>
            ))}
          </div>
        </div>
      )}

      {turns.map((t) => <Turn key={t.id} turn={t} label={labelOf(t.portfolio)} onPick={(turn, h) => run(turn.id, turn.question, h, turn.portfolio)} />)}
      <div ref={bottom} />

      {adding && <PortfolioPanel brokers={(health && health.brokers) || []} onSaved={saved} onClose={() => setAdding(false)} />}

      <form className="composer" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <div className="composer-inner">
          <div className="inputbar">
            <textarea
              value={text} rows={1} placeholder="Ask the committee…" aria-label="Question"
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
            />
            <button className="send" type="submit" disabled={busy || !text.trim()} aria-label="Ask">↑</button>
          </div>
          <div className="opts">
            <label>Horizon
              <select value={horizon} onChange={(e) => setHorizon(e.target.value)}>
                <option value="">read from question</option>
                <option value="short">short</option>
                <option value="medium">medium</option>
                <option value="long">long</option>
              </select>
            </label>
            <label>Portfolio
              <select value={portfolio} onChange={(e) => (e.target.value === "__add" ? setAdding(true) : setPortfolio(e.target.value))}>
                <option value="">none</option>
                <option value="demo">demo (sample)</option>
                {mine.map((m) => <option key={m.id} value={m.id}>{m.label} ({m.n})</option>)}
                <option value="__add">+ Add my portfolio…</option>
              </select>
            </label>
            {portfolio && keys.current[portfolio] && (
              <span className={"syncnote" + (sync && sync.id === portfolio && !sync.ok ? " bad" : "")} role="status">
                {sync && sync.id === portfolio
                  ? (sync.ok ? `Alpaca synced ${sync.at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} · ${sync.text}` : `Sync failed: ${sync.text}`)
                  : "Alpaca connected"}
                {" "}<button type="button" className="link" onClick={() => refresh(portfolio)}>Refresh now</button>
              </span>
            )}
          </div>
        </div>
      </form>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
