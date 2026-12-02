// Price chart for the first ticker in an answer. Display only: the committee's numbers are in the tool trace.

// Support, resistance and pattern levels, read from the technical analyst's logged output `o`.
function chartLevels(o) {
  if (!o) return [];
  const out = [];
  if (o.nearest_support) out.push({ price: o.nearest_support.price, label: "Support", kind: "sup" });
  if (o.nearest_resistance) out.push({ price: o.nearest_resistance.price, label: "Resistance", kind: "res" });
  (o.patterns || []).forEach((p) => out.push(p.status === "confirmed"
    ? { price: p.level, label: LEVEL_NAMES[p.pattern] || p.pattern, kind: p.direction === "bullish" ? "sup" : "res" }
    : { price: p.level, label: `${LEVEL_NAMES[p.pattern] || p.pattern} (forming)`, kind: "form" }));
  return out.filter((l, i) => out.findIndex((m) => m.price === l.price) === i);
}

const money = (v) => (v == null ? "–" : `$${v.toFixed(2)}`);

function PriceChart({ data, levels, frame, setFrame }) {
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
  const weekly = data.frame === "weekly";
  const span = weekly ? 4 : 7;   // label the first bar of each year on the weekly chart, of each month on the daily one
  data.dates.forEach((d, i) => {
    if (i > 0 && d.slice(0, span) === data.dates[i - 1].slice(0, span)) return;
    if (x(i) - lastX < 70) return;
    months.push([i, weekly ? d.slice(0, 4) : new Date(`${d}T00:00:00`).toLocaleString("en", { month: "short" })]);
    lastX = x(i);
  });
  const i = hover ?? n - 1;
  const move = (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const fx = ((e.clientX - rect.left) / rect.width) * W;
    setHover(Math.max(0, Math.min(n - 1, Math.round(((fx - L) / (W - L - R)) * (n - 1)))));
  };
  const color = (k) => ({ sup: "var(--bull)", res: "var(--bear)" }[k] || "var(--muted)");
  return (
    <>
      <div className="chart-head">
        <div>
          <h2><TickerLogo t={data.ticker} />{data.ticker} · {weekly ? "weekly, 5 years" : "daily, 12 months"}</h2>
          <div className="readout">
            <b>{money(data.close[i])}</b>
            <span>{data.dates[i]}</span>
            <span>{data.fast_label} {money(data.sma_50[i])}</span>
            <span>{data.slow_label} {money(data.sma_200[i])}</span>
          </div>
        </div>
        <div className="chart-tools">
          <div className="seg" role="group" aria-label="Chart time frame">
            {[["daily", "Daily"], ["weekly", "Weekly"]].map(([value, label]) => (
              <button type="button" key={value} aria-pressed={frame === value} onClick={() => setFrame(value)}>{label}</button>
            ))}
          </div>
          <div className="legend">
            <span><i style={{ background: "var(--line-close)" }} />Close</span>
            <span><i style={{ background: "var(--line-50)" }} />{data.fast_label}</span>
            <span><i className="dots" style={{ color: "var(--line-200)" }} />{data.slow_label}</span>
            {shown.some((l) => l.kind === "sup") && <span><i className="dash" style={{ color: "var(--bull)" }} />Support</span>}
            {shown.some((l) => l.kind === "res") && <span><i className="dash" style={{ color: "var(--bear)" }} />Resistance</span>}
          </div>
        </div>
      </div>
      <svg className="chart" viewBox={`0 0 ${W} ${H}`} onMouseMove={move} onMouseLeave={() => setHover(null)}
           role="img" aria-label={`${data.ticker} ${data.frame} closes with ${data.fast_label} and ${data.slow_label} averages`}>
        <defs>
          <linearGradient id="closeFill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity="var(--fill-top)" />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {months.map(([mi, label]) => (
          <g key={mi}>
            <line className="grid v" x1={x(mi)} x2={x(mi)} y1={T} y2={H - B} />
            <text className="axis" x={x(mi) + 4} y={H - 6}>{label}</text>
          </g>
        ))}
        {ticks.map((t, k) => (
          <g key={k}>
            <line className="grid" x1={L} x2={W - R} y1={y(t)} y2={y(t)} />
            <text className="axis" x={W - R + 8} y={y(t) + 4}>{t.toFixed(0)}</text>
          </g>
        ))}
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
    </>
  );
}

// What the technical analyst saw beyond the trend: whether the two time frames agree, and each chart pattern.
function TechSignals({ o }) {
  const check = o.trend_check;
  const patterns = o.patterns || [];
  if (!check && patterns.length === 0) return null;
  return (
    <div className="signals">
      {check && (
        <div className="signal-row">
          <span className="k">Time frames</span>
          <span className={"pill " + (check.daily === "up" ? "bullish" : "bearish")}>Daily trend {check.daily}</span>
          <span className={"pill " + (check.weekly === "up" ? "bullish" : "bearish")}>Weekly trend {check.weekly}</span>
          <span className="muted">{check.agree ? "They agree." : "They disagree, so the signal is less clean."}</span>
        </div>
      )}
      {patterns.map((p, i) => (
        <div className="signal-row" key={i}>
          <span className="k">{i === 0 ? "Patterns" : ""}</span>
          <b>{PATTERN_NAMES[p.pattern] || p.pattern}</b>
          <span className={"pill " + (p.status === "confirmed" ? p.direction : "")}>{p.status === "confirmed" ? `confirmed, ${p.direction}` : "forming"}</span>
          <span className="muted">
            {p.status === "confirmed" ? "broke" : "level to watch"} {money(p.level)}
            {p.target != null && ` · target ${money(p.target)}`}
          </span>
        </div>
      ))}
    </div>
  );
}

// `tech` is the technical analyst's logged output for this answer (undefined when it has none).
function ChartCard({ ticker, tech, horizon }) {
  const [frame, setFrame] = useState(horizon === "long" ? "weekly" : "daily");   // start on the chart the analyst read
  const [state, setState] = useState({ status: "loading" });
  useEffect(() => {
    let live = true;
    fetchChart(ticker, frame)
      .then((data) => live && setState({ status: "done", data }))
      .catch((e) => live && setState({ status: "error", error: e.message || "could not load prices" }));
    return () => { live = false; };
  }, [ticker, frame]);
  return (
    <div className="card chart-card">
      {state.status === "loading" && <div className="chart-empty"><span className="spinner" /> Loading {ticker} prices…</div>}
      {state.status === "error" && <div className="chart-empty">No price chart for {ticker}: {state.error}</div>}
      {state.status === "done" && (
        <>
          <PriceChart data={state.data} levels={chartLevels(tech)} frame={frame} setFrame={setFrame} />
          <div className="chart-note">
            {tech && tech.pattern_frame && `The technical analyst read the ${tech.pattern_frame}. `}
            Prices from {state.data.source}, shown for context. The numbers the committee relies on are the ones in the tool trace.
          </div>
        </>
      )}
      {tech && <TechSignals o={tech} />}
    </div>
  );
}
