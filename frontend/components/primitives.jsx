// Small shared pieces: icons, specialist avatars, stance pills.
const { useState, useEffect, useRef } = React;

const ICON_PATHS = {
  value: <><path d="M3 12V4h8l10 10-8 8L3 12z" /><circle cx="7.5" cy="7.5" r="1.3" /></>,
  technical: <><polyline points="3 17 9 11 13 15 21 7" /><polyline points="15 7 21 7 21 13" /></>,
  risk: <path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.500-1-8-4-8-9V6l8-3z" />,
  briefer: <><rect x="4" y="5" width="16" height="14" rx="2" /><path d="M8 9h8M8 13h8M8 16h5" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  menu: <path d="M4 7h16M4 12h16M4 17h16" />,
  up: <path d="M12 19V5M6 11l6-6 6 6" />,
  chat: <path d="M5 5h14v10H10l-5 4V5z" />,
  close: <path d="M6 6l12 12M18 6L6 18" />,
  folder: <path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7z" />,
  database: <><ellipse cx="12" cy="6" rx="7" ry="3" /><path d="M5 6v12c0 1.700 3.100 3 7 3s7-1.300 7-3V6M5 12c0 1.700 3.100 3 7 3s7-1.300 7-3" /></>,
  upload: <path d="M12 16V4M7 9l5-5 5 5M5 20h14" />,
  sun: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.500 1.500M17.500 17.500L19 19M5 19l1.500-1.500M17.500 6.500L19 5" /></>,
  moon: <path d="M20 14.500A8 8 0 0 1 9.500 4 8 8 0 1 0 20 14.500z" />,
};

function Icon({ name, size = 16 }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
         strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {ICON_PATHS[name]}
    </svg>
  );
}

function Avatar({ a, size }) {
  const px = { sm: 11, lg: 20 }[size] || 15;
  return (
    <span className={"avatar" + (size ? ` ${size}` : "")}>
      {ICON_PATHS[a] ? <Icon name={a} size={px} /> : (a || "?")[0].toUpperCase()}
    </span>
  );
}

// The app's mark: a rising line with three nodes, one for each voice that agrees.
function BrandMark() {
  return (
    <svg className="logo" viewBox="0 0 40 40" role="img" aria-label="AI Investment Committee">
      <rect width="40" height="40" rx="12" fill="var(--accent)" />
      <g fill="none" stroke="var(--accent-ink)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round"><path d="M9 27l7-7 5 5 10-11" /></g>
      <g fill="var(--accent-ink)"><circle cx="9" cy="27" r="2.6" /><circle cx="21" cy="25" r="2.6" /><circle cx="31" cy="14" r="2.6" /></g>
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

function TrendPill({ stance }) {
  return <span className="pill"><span className="dot" />{TREND_WORDS[stance] || stance}</span>;
}

function StancePill({ stance }) {
  const cls = stance === "bullish" || stance === "bearish" ? stance : "";
  return <span className={"pill " + cls}><span className="dot" />{stance}</span>;
}

// Display formatting only: every value passed in comes from an API response.
const fmt = {
  x: (v, d = 1) => (v == null ? null : `${v.toFixed(d)}x`),
  pct: (v, d = 1) => (v == null ? null : `${(v * 100).toFixed(d)}%`),
  signed: (v, d = 1) => (v == null ? null : `${v > 0 ? "+" : ""}${(v * 100).toFixed(d)}%`),
  usd: (v) => (v == null ? null : v.toLocaleString("en-US", { style: "currency", currency: "USD" })),
  big: (v) => (v == null ? null : new Intl.NumberFormat("en-US", {
    style: "currency", currency: "USD", notation: "compact", maximumFractionDigits: 1 }).format(v)),
  num: (v) => (v == null ? null : v.toLocaleString("en-US", { maximumFractionDigits: 4 })),
};
const tone = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");

// A row of labelled figures; entries whose value is null are left out.
function Stats({ items }) {
  const shown = items.filter(([, v]) => v != null);
  if (shown.length === 0) return null;
  return (
    <dl className="stats">
      {shown.map(([k, v, note]) => <div key={k}><dt>{k}</dt><dd>{v}</dd>{note && <small>{note}</small>}</div>)}
    </dl>
  );
}

// The logged output of one tool in this answer's trace, or of every call to it.
const traceOutputs = (r, ...tools) => r.trace.filter((t) => tools.includes(t.tool) && t.status === "ok" && t.output).map((t) => t.output);
// With no portfolio selected, the risk manager reads the demo portfolio and logs it under that name.
const usedDemo = (r) => !r.portfolio && r.trace.some((t) => t.args && t.args.portfolio === "demo");
