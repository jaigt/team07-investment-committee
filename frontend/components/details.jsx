// Tables behind an answer: the figures the specialists logged, laid out. Nothing here is computed in the browser.

function ValueCard({ o }) {
  const latest = o.latest || {};
  const basis = { ttm: "trailing 12 months", fiscal_year: "last fiscal year" }[o.pe_basis];
  const items = [
    ["P/E", fmt.x(o.pe ?? o.pe_ratio), basis],
    ["Peer median P/E", fmt.x(o.peer_median_pe), o.pe_vs_peers != null && `${fmt.signed(o.pe_vs_peers)} against peers`],
    ["Own median P/E", fmt.x(o.pe_history_median), o.pe_history_years && `over ${o.pe_history_years} years`],
    ["EV / EBITDA", fmt.x(o.ev_ebitda)],
    ["Price / free cash flow", fmt.x(o.p_fcf)],
    ["Free cash flow yield", fmt.pct(o.fcf_yield)],
    ["Revenue growth", fmt.signed(latest.revenue_growth ?? o.revenue_growth), latest.fiscal_year_end && `year to ${latest.fiscal_year_end}`],
    ["Net margin", fmt.pct(latest.net_margin)],
    ["Return on equity", fmt.pct(latest.roe)],
    ["Market cap", o.foreign_filer ? null : fmt.big(o.market_cap)],
    ["Quality checks", o.quality_checks ? `${o.quality_passed} of ${o.quality_checks} passed` : null],
  ];
  const peers = Object.entries(o.peer_pes || {});
  return (
    <div className="card detail">
      <h2>Valuation · {o.ticker}</h2>
      <Stats items={items} />
      {peers.length > 0 && (
        <div className="chips"><span className="k">Peer P/E</span>{peers.map(([t, pe]) => <span key={t} className="chip"><b>{t}</b>{fmt.x(pe)}</span>)}</div>
      )}
    </div>
  );
}

function WeightBar({ weight, max }) {
  return <span className="wbar"><span style={{ width: `${(weight / max) * 100}%` }} /></span>;
}

// `o` is the risk manager's logged output. The stub used on mock data has the summary figures but no positions.
function HoldingsCard({ o }) {
  const positions = o.positions || [];
  const after = o.post_trade && Object.fromEntries(o.post_trade.positions.map((p) => [p.ticker, p.weight]));
  const max = Math.max(...positions.map((p) => p.weight), o.weight_limit || 0);
  const over = new Set(o.breaches || []);
  const items = [
    ["Portfolio value", fmt.usd(o.portfolio_value)],
    ["Volatility", fmt.pct(o.volatility), "a year"],
    ["Beta", o.beta != null ? o.beta.toFixed(2) : null],
    ["Largest drop", fmt.pct(o.max_drawdown), o.history_start && `since ${o.history_start}`],
    ["Value at risk", fmt.usd(o.var_95_usd), o.var_95_usd != null && "one day, 95%"],
    ["Largest position", fmt.pct(o.max_weight), o.max_ticker],
    ["Single-stock limit", fmt.pct(o.weight_limit, 0)],
  ];
  return (
    <div className="card detail">
      <h2>Holdings and risk{o.portfolio ? ` · ${o.portfolio}` : ""}</h2>
      <Stats items={items} />
      {positions.length > 0 && (
        <div className="table-wrap flush">
          <table className="data">
            <thead><tr><th>Ticker</th><th className="n">Shares</th><th className="n">Last close</th><th className="n">Value</th>
              <th>Weight</th>{after && <th className="n">After the trade</th>}</tr></thead>
            <tbody>
              {positions.map((p) => (
                <tr key={p.ticker}>
                  <td><b>{p.ticker}</b>{over.has(p.ticker) && <span className="pill bearish">over the limit</span>}</td>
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
      )}
      {(o.missing || []).length > 0 && <p className="muted small">No price for {o.missing.join(", ")}, so they are left out.</p>}
    </div>
  );
}

// `o` is the briefer's logged portfolio briefing.
function BriefCard({ o }) {
  const max = Math.max(...o.positions.map((p) => p.weight));
  return (
    <div className="card detail">
      <h2>Your holdings · as of {o.as_of}</h2>
      <Stats items={[["Portfolio value", fmt.usd(o.portfolio_value)], ["Biggest mover", o.biggest_mover]]} />
      <div className="table-wrap flush">
        <table className="data">
          <thead><tr><th>Ticker</th><th className="n">Close</th><th className="n">Day</th><th className="n">Week</th><th>Weight</th></tr></thead>
          <tbody>
            {o.positions.map((p) => (
              <tr key={p.ticker}>
                <td><b>{p.ticker}</b></td>
                <td className="n">{fmt.usd(p.close)}</td>
                <td className={"n " + tone(p.day_return)}>{fmt.signed(p.day_return, 2)}</td>
                <td className={"n " + tone(p.week_return)}>{fmt.signed(p.week_return, 2) || "–"}</td>
                <td><div className="wcell"><WeightBar weight={p.weight} max={max} /><span>{fmt.pct(p.weight)}</span></div></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {o.upcoming_earnings.length > 0 && (
        <div className="chips"><span className="k">Earnings soon</span>
          {o.upcoming_earnings.map((e) => <span key={e.ticker} className="chip"><b>{e.ticker}</b>{e.date}</span>)}</div>
      )}
    </div>
  );
}

function DetailCards({ r }) {
  return (
    <>
      {traceOutputs(r, "value_snapshot").slice(0, 3).map((o) => <ValueCard key={o.ticker} o={o} />)}
      {traceOutputs(r, "portfolio_weights", "portfolio_report").slice(0, 1).map((o, i) => <HoldingsCard key={i} o={o} />)}
      {traceOutputs(r, "portfolio_brief").slice(0, 1).map((o, i) => <BriefCard key={i} o={o} />)}
    </>
  );
}
