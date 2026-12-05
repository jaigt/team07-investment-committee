// "In plain English": a short summary per specialist, shown above the full written answer.
// The figures are the ones the specialist logged, read from the tool trace and only formatted here.
const share = (v) => `${(v * 100).toFixed(v < 0.1 ? 1 : 0)}%`;
const move = (v) => `${v >= 0 ? "up" : "down"} ${(Math.abs(v) * 100).toFixed(1)}%`;
const plusMinus = (v, d = 1) => `${v >= 0 ? "+" : "−"}${Math.abs(v * 100).toFixed(d)}%`;
const toneOf = (v) => (v > 0 ? "bull" : v < 0 ? "bear" : "");
const isNum = (v) => typeof v === "number";

function Tiles({ tiles }) {
  if (tiles.length === 0) return null;
  return (
    <div className="tiles">
      {tiles.map((t) => (
        <div className={"tile " + (t.tone || "")} key={t.k} title={t.tip || ""}>
          <span className="tk">{t.k}</span><b>{t.v}</b>{t.note && <small>{t.note}</small>}
        </div>
      ))}
    </div>
  );
}

// One layout for every analyst: a short plain sentence, labelled numbers, and a one-line caveat.
function PlainBox({ title, lead, tiles = [], note, children }) {
  return (
    <div className="plain">
      <div className="plain-head">In plain English{title ? ` · ${title}` : ""}</div>
      <p className="plain-lead">{lead}</p>
      <Tiles tiles={tiles} />
      {children}
      {note && <p className="plain-note">{note}</p>}
    </div>
  );
}

function RiskPlain({ o, demo }) {
  const limit = share(o.weight_limit);
  const whose = demo ? "the demo portfolio" : "your portfolio";
  const n = o.positions.length;
  const over = o.breaches.length;
  const lead = n === 1
    ? `${demo ? "The demo portfolio is all" : "All of your money is"} in one holding, ${o.positions[0].ticker}.`
    : over === 0
      ? `No single holding is more than ${limit} of ${whose}, which is the guideline we check.`
      : `${demo ? "The demo portfolio" : "Your money"} is concentrated: ${o.max_ticker} is ${share(o.max_weight)} of the portfolio, and ${over === n ? "every holding is" : `${over} of ${n} holdings are`} above the ${limit} guideline for one stock.`;
  const tiles = [
    { k: "Portfolio value", v: fmt.usd(o.portfolio_value), note: `${n} ${n === 1 ? "holding" : "holdings"}` },
    { k: "Biggest holding", v: `${o.max_ticker} ${share(o.max_weight)}`, note: `guideline: ${limit} each`, tone: over ? "warn" : "" },
  ];
  const hasVol = isNum(o.volatility);
  if (hasVol) {
    tiles.push({ k: "Yearly swing", v: share(o.volatility), note: "how much it moves up and down", tip: "Annualized volatility: the typical size of the portfolio's ups and downs over a year." });
    tiles.push({ k: "Worst fall", v: share(o.max_drawdown), note: "peak to low, past year", tone: o.max_drawdown >= 0.3 ? "bear" : "", tip: "Maximum drawdown: the biggest drop from a high point to a low point." });
    tiles.push({ k: "A bad day", v: fmt.usd(o.var_95_usd), note: `about ${share(o.var_95)} of the value, 1 day in 20`, tip: "Value at Risk (95%, one day): on about 1 day in 20 the portfolio lost at least this much in the past. Real losses can be bigger." });
  }
  return <PlainBox title={demo ? "risk · demo portfolio" : "risk"} lead={lead} tiles={tiles}
    note={hasVol ? "\"A bad day\" is what the portfolio lost on its worst 1 day in 20 over the past year. Losses can be larger, so treat it as a guide, not a limit." : null} />;
}

// The technical analyst's own numbers, so the trend and risk are visible at a glance.
function TechNumbers({ snap }) {
  const has = (k) => isNum(snap[k]);
  const tiles = [];
  if (has("typical_month_move")) tiles.push({ k: "Typical month", v: `±${share(snap.typical_month_move)}`, note: "a normal swing, 2 in 3 months" });
  if (has("vol_1y")) tiles.push({ k: "Volatility", v: fmt.pct(snap.vol_1y), note: "a year, annualised", tone: snap.vol_1y >= 0.45 ? "warn" : "" });
  if (has("max_drawdown_1y")) tiles.push({ k: "Deepest fall", v: fmt.pct(snap.max_drawdown_1y), note: "peak to trough, 1 year", tone: snap.max_drawdown_1y <= -0.3 ? "bear" : "" });
  if (has("from_52w_high")) tiles.push({ k: "From 52-week high", v: fmt.signed(snap.from_52w_high), note: "distance below the peak" });
  if (has("above_sma_200")) tiles.push({ k: "Vs 200-day", v: fmt.signed(snap.above_sma_200), note: "price against its 200-day average", tone: snap.above_sma_200 >= 0 ? "bull" : "bear" });
  if (has("ret_126d")) tiles.push({ k: "6-month return", v: fmt.signed(snap.ret_126d), note: "price change, last 126 trading days", tone: snap.ret_126d >= 0 ? "bull" : "bear" });
  const rsi = has("rsi_14") ? snap.rsi_14 : null;
  if (tiles.length === 0 && rsi == null) return null;
  return (
    <div className="tech-numbers">
      <Tiles tiles={tiles} />
      {rsi != null && (
        <div className="rsi" title="RSI: below 30 is often called oversold, above 70 overbought.">
          <span className="tk">RSI {rsi.toFixed(0)}</span>
          <div className="rsi-track" role="img" aria-label={`RSI ${rsi.toFixed(0)} on a scale of 0 to 100`}>
            <span className="zone lo" /><span className="zone hi" />
            <i style={{ left: `${Math.max(0, Math.min(100, rsi))}%` }} />
          </div>
          <div className="rsi-scale"><span>under 30: oversold</span><span>over 70: overbought</span></div>
          <small className="votenote">RSI runs from 0 to 100 and measures how one-sided the last 14 days of price moves were.</small>
        </div>
      )}
    </div>
  );
}

function TechPlain({ o }) {
  const dir = isNum(o.above_sma_200) ? `${Math.abs(o.above_sma_200 * 100).toFixed(1)}% ${o.above_sma_200 >= 0 ? "above" : "below"} its 200-day average` : null;
  const lead = `${o.ticker} is in ${o.stance === "bullish" ? "an uptrend" : o.stance === "bearish" ? "a downtrend" : "no clear trend"}${dir ? `: its price is ${dir}` : ""}.`
    + (isNum(o.typical_month_move) ? ` In a typical month it moves about ${(o.typical_month_move * 100).toFixed(1)}% either way.` : "");
  const sup = o.nearest_support && o.nearest_support.price ? ` Nearest price floor to watch: ${fmt.usd(o.nearest_support.price)}.` : "";
  return (
    <PlainBox title="trend" lead={lead} note={`This describes the recent trend and risk. It is not a forecast, and past trends have not reliably predicted what comes next.${sup}`}>
      <TechNumbers snap={o} />
    </PlainBox>
  );
}

function ValuePlain({ o }) {
  const pe = isNum(o.pe) ? o.pe : isNum(o.pe_ratio) ? o.pe_ratio : null;
  if (pe == null || o.foreign_filer || o.stale_financials || o.earnings_negative) return null;
  const last = o.latest || {};
  let lead = `${o.ticker} trades at ${pe.toFixed(1)} times its yearly profit per share (its P/E).`;
  if (isNum(o.pe_vs_peers)) {
    lead += ` That is ${Math.abs(o.pe_vs_peers * 100).toFixed(0)}% ${o.pe_vs_peers >= 0 ? "more expensive" : "cheaper"} than similar companies, whose typical P/E is ${o.peer_median_pe.toFixed(1)}.`;
  }
  const tiles = [{ k: "P/E", v: fmt.x(pe), note: "price paid per $1 of yearly profit", tip: "Price-to-earnings: the share price divided by profit per share over a year. Higher means you pay more for each dollar of profit." }];
  if (isNum(o.peer_median_pe)) tiles.push({ k: "Similar companies", v: fmt.x(o.peer_median_pe), note: "their typical P/E" });
  if (isNum(o.pe_vs_history)) tiles.push({ k: "Vs its own past", v: plusMinus(o.pe_vs_history, 0), note: `against its ${o.pe_history_years}-year typical P/E` });
  if (isNum(last.revenue_growth)) tiles.push({ k: "Sales growth", v: plusMinus(last.revenue_growth), note: "latest fiscal year", tone: toneOf(last.revenue_growth) });
  if (isNum(last.net_margin)) tiles.push({ k: "Profit margin", v: share(last.net_margin), note: "kept as profit from each $1 of sales", tone: toneOf(last.net_margin) });
  if (o.quality_checks) tiles.push({ k: "Quality checks", v: `${o.quality_passed} of ${o.quality_checks}`, note: "basic financial-health tests" });
  return <PlainBox title="valuation" lead={lead} tiles={tiles}
    note="Cheaper than similar companies is not the same as a good buy: a lower P/E can reflect slower growth or higher risk." />;
}

function BrieferPlain({ r }) {
  const m = traceOutputs(r, "market_brief")[0];
  const pf = traceOutputs(r, "portfolio_brief")[0];
  const spy = m && m.indices && m.indices.SPY;
  if (!spy && !pf) return null;
  const when = m && m.intraday ? "so far today" : "on the day";
  const parts = [];
  if (spy) parts.push(`The S&P 500 (SPY) is ${move(spy.day_return)} ${when}${isNum(spy.week_return) ? ` and ${move(spy.week_return)} over the week` : ""}.`);
  const mover = pf && pf.positions.find((p) => p.ticker === pf.biggest_mover);
  const demo = usedDemo(r);
  if (pf) parts.push(`${demo ? "The demo portfolio" : "Your portfolio"} is worth ${fmt.usd(pf.portfolio_value)}${mover ? `, and ${mover.ticker} moved the most (${move(mover.day_return)})` : ""}.`);
  const tiles = [];
  if (spy) {
    tiles.push({ k: "Market today", v: plusMinus(spy.day_return, 2), note: "S&P 500 (SPY)", tone: toneOf(spy.day_return) });
    if (isNum(spy.week_return)) tiles.push({ k: "Market, week", v: plusMinus(spy.week_return, 2), note: "S&P 500 (SPY)", tone: toneOf(spy.week_return) });
  }
  if (pf) tiles.push({ k: demo ? "Demo portfolio" : "Your portfolio", v: fmt.usd(pf.portfolio_value), note: `${pf.positions.length} holdings` });
  if (m && isNum(m.ten_year_yield)) tiles.push({ k: "10-year yield", v: `${(m.ten_year_yield * 100).toFixed(2)}%`, note: isNum(m.ten_year_change_bp) ? `${m.ten_year_change_bp >= 0 ? "+" : "−"}${Math.abs(m.ten_year_change_bp)} basis points` : "US government borrowing rate", tip: "The 10-year Treasury yield: what the US government pays to borrow for ten years. It moves with interest-rate expectations." });
  return (
    <PlainBox title="what happened" lead={parts.join(" ")} tiles={tiles}
      note="This is a recap of price moves, not a forecast. A basis point is one hundredth of a percentage point.">
      {pf && (
        <div className="table-wrap flush">
          <table className="data">
            <thead><tr><th>Holding</th><th className="n">Today</th><th className="n">Week</th><th className="n">Share of portfolio</th></tr></thead>
            <tbody>
              {pf.positions.map((p) => (
                <tr key={p.ticker}>
                  <td><TickerChip t={p.ticker} /></td>
                  <td className={"n " + tone(p.day_return)}>{plusMinus(p.day_return, 2)}</td>
                  <td className={"n " + tone(p.week_return)}>{isNum(p.week_return) ? plusMinus(p.week_return, 2) : "–"}</td>
                  <td className="n">{share(p.weight)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </PlainBox>
  );
}

// The plain-English boxes that apply to this answer, one per specialist that ran.
function plainFor(r) {
  const first = (tool) => traceOutputs(r, tool)[0];
  const out = [];
  if (r.plan.includes("value") && first("value_snapshot")) out.push(ValuePlain({ o: first("value_snapshot") }));
  if (r.plan.includes("technical") && first("technical_snapshot")) out.push(<TechPlain o={first("technical_snapshot")} />);
  const risk = traceOutputs(r, "portfolio_weights").find((o) => o.positions);
  if (r.plan.includes("risk") && risk) out.push(<RiskPlain o={risk} demo={usedDemo(r)} />);
  if (r.plan.includes("briefer")) out.push(BrieferPlain({ r }));
  return out.filter(Boolean).map((el, i) => React.cloneElement(el, { key: i }));
}
