// Tables behind an answer that the plain-English boxes (plain.jsx) do not already show.
// The figures are the ones the specialists logged; nothing here is computed in the browser.

function ValueCard({ o }) {
  const latest = o.latest || {};
  const items = [
    ["EV / EBITDA", fmt.x(o.ev_ebitda), "company value, debt included, per $1 of yearly operating profit"],
    ["Price / free cash flow", fmt.x(o.p_fcf), "price paid per $1 of yearly spare cash"],
    ["Free cash flow yield", fmt.pct(o.fcf_yield), "yearly spare cash as a share of the price"],
    ["Return on equity", fmt.pct(latest.roe), "yearly profit per $1 of shareholders' money"],
    ["Market cap", o.foreign_filer ? null : fmt.big(o.market_cap), "what all the shares are worth"],
  ];
  const peers = Object.entries(o.peer_pes || {});
  if (peers.length === 0 && items.every(([, v]) => v == null)) return null;
  return (
    <div className="card detail">
      <h2><TickerLogo t={o.ticker} />More valuation figures · {o.ticker}</h2>
      <Stats items={items} />
      {peers.length > 0 && (
        <div className="chips"><span className="k">P/E of similar companies</span>{peers.map(([t, pe]) => <span key={t} className="chip"><b>{t}</b>{fmt.x(pe)}</span>)}</div>
      )}
    </div>
  );
}

function WeightBar({ weight, max }) {
  return <span className="wbar"><span style={{ width: `${(weight / max) * 100}%` }} /></span>;
}

// `o` is the risk manager's logged output: each position's weight against the single-stock limit, and, when the
// question proposed a trade, the weights after it. A sale that changes nothing (a stock not held, nothing to trim)
// or that leaves only cash has a `post_trade` with no positions.
function HoldingsCard({ o, label }) {
  const positions = o.positions || [];
  if (positions.length === 0) return null;
  const after = o.post_trade && o.post_trade.positions && Object.fromEntries(o.post_trade.positions.map((p) => [p.ticker, p.weight]));
  const max = Math.max(...positions.map((p) => p.weight), o.weight_limit || 0);
  const over = new Set(o.breaches || []);
  return (
    <div className="card detail">
      <h2>Holdings by weight{label ? ` · ${label}` : ""}</h2>
      <div className="table-wrap flush">
        <table className="data">
          <thead><tr><th>Holding</th><th className="n">Shares</th><th className="n">Last close</th><th className="n">Value</th>
            <th>Weight</th>{after && <th className="n">After the trade</th>}</tr></thead>
          <tbody>
            {positions.map((p) => (
              <tr key={p.ticker}>
                <td><TickerChip t={p.ticker} />{over.has(p.ticker) && <span className="pill bearish">over the limit</span>}</td>
                <td className="n">{fmt.num(p.shares)}</td>
                <td className="n">{fmt.usd(p.last_close)}</td>
                <td className="n">{fmt.usd(p.value)}</td>
                <td><div className="wcell"><WeightBar weight={p.weight} max={max} /><span>{fmt.pct(p.weight)}</span></div></td>
                {after && <td className="n">{fmt.pct(after[p.ticker])}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {(o.missing || []).length > 0 && <p className="muted small">No price for {o.missing.join(", ")}, so they are left out.</p>}
    </div>
  );
}

// Two kinds of confidence, kept apart: the language model's judgement of how well the findings answer the question,
// and ranges the analysts already logged. Left out entirely when neither is present.
function ConfidenceCard({ r }) {
  const c = r.confidence || {};
  const llm = c.llm;
  const stats = c.statistical || [];
  const move = stats.find((s) => s.measure === "typical_month_move");
  const risk = stats.find((s) => s.measure === "var_95");
  if (!llm && stats.length === 0) return null;
  const items = [
    ["Typical one-month move", move && `±${fmt.pct(move.value)}`, move && `${move.ticker || "this stock"}, 2 months in 3`],
    ["One-day value at risk", risk && (risk.usd != null ? fmt.usd(risk.usd) : fmt.pct(risk.value, 2)),
      risk && "19 days in 20 lose less"],
  ];
  return (
    <div className="card detail">
      <h2>How sure is this?</h2>
      {llm && (
        <p>
          <b>Confidence: {llm.confidence}.</b> {llm.reason}
          <small className="muted"> The language model's view of how well the findings answer the question. It is not a probability.</small>
        </p>
      )}
      {llm && r.ownership && r.ownership.agrees === false && (
        <p className="muted small">The language model read the findings as {llm.stance}; the committee's verdict follows its fixed rules.</p>
      )}
      {stats.length > 0 && <Stats items={items} />}
    </div>
  );
}

function DetailCards({ r, label }) {
  return (
    <>
      {traceOutputs(r, "value_snapshot").slice(0, 3).map((o) => <ValueCard key={o.ticker} o={o} />)}
      {traceOutputs(r, "portfolio_weights").slice(0, 1).map((o, i) => <HoldingsCard key={i} o={o} label={label || (usedDemo(r) ? "demo portfolio" : "")} />)}
      <ConfidenceCard r={r} />
    </>
  );
}
