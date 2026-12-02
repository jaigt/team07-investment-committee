// Portfolios: the holdings table, the "add" form (Alpaca or CSV), and the dialog that holds both with past briefings.

// Positions as GET /portfolio/{id} returns them: price, value, weight and gain are there when the server has live prices.
function PortfolioTable({ positions }) {
  const rows = [...positions].sort((a, b) => (b.market_value || 0) - (a.market_value || 0));
  const priced = rows.some((p) => p.market_value != null);
  const max = Math.max(...rows.map((p) => p.weight || 0));
  return (
    <>
      <div className="table-wrap flush">
        <table className="data">
          <thead><tr><th>Holding</th><th className="n">Shares</th><th className="n">Price</th><th className="n">Value</th>
            <th>Weight</th><th className="n">Gain</th></tr></thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.ticker}>
                <td><TickerChip t={p.ticker} /></td>
                <td className="n">{fmt.num(p.shares)}</td>
                <td className="n">{fmt.usd(p.last_price) || "–"}</td>
                <td className="n">{fmt.usd(p.market_value) || "–"}</td>
                <td>{p.weight != null
                  ? <div className="wcell"><WeightBar weight={p.weight} max={max} /><span>{fmt.pct(p.weight)}</span></div> : "–"}</td>
                <td className={"n " + tone(p.gain_pct)}>{fmt.signed(p.gain_pct) || "–"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!priced && <p className="muted small">Live prices are not available from this server, so only shares are shown.</p>}
    </>
  );
}

const positionsTotal = (positions) => positions.reduce((t, p) => t + (p.market_value || 0), 0);

// The selected portfolio's holdings, on the start page.
function PortfolioCard({ data, label, sync }) {
  const n = data.positions.length;
  const total = positionsTotal(data.positions);
  return (
    <details className="card pcard" open>
      <summary>
        <b>{label || data.portfolio}</b>
        <span className="muted">{n} {n === 1 ? "position" : "positions"}{total > 0 && <> · <b>{fmt.usd(total)}</b></>}</span>
        {sync && sync.ok && <span className="muted">synced {sync.at.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>}
      </summary>
      <PortfolioTable positions={data.positions} />
    </details>
  );
}

// Read positions from an Alpaca paper account, or upload or paste a CSV. `onSaved(portfolio, keys)` gets the saved
// portfolio and, for an Alpaca account, the keys to keep it fresh with (held in memory only by the caller).
function AddPortfolio({ brokers, onSaved }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [label, setLabel] = useState("");
  const [keyId, setKeyId] = useState("");
  const [secret, setSecret] = useState("");
  const id = useRef(newPortfolioId()).current;

  async function save(call, name, keys) {
    setBusy(true); setError("");
    try {
      const out = await call();
      onSaved({ id: out.portfolio, label: label.trim() || name, n: out.positions.length }, keys || null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false); setKeyId(""); setSecret("");   // pasted keys never linger
    }
  }
  const readFile = (f) => { if (f) f.text().then((t) => { setText(t); if (!label) setLabel(f.name.replace(/\.csv$/i, "")); }); };
  const mine = { key_id: keyId.trim(), secret: secret.trim() };

  return (
    <div className="add">
      <p className="muted small">
        The risk manager and market briefer read your holdings from here. They are saved on the committee server under a
        private id kept in this browser, with no account. Anyone who has that id could read them, so use a sample
        portfolio if you would rather not share real holdings.
      </p>

      <section>
        <b>Connect your Alpaca paper account</b>
        <div className="row">
          <input type="password" autoComplete="off" value={keyId} onChange={(e) => setKeyId(e.target.value)}
                 placeholder="Paper key id" aria-label="Alpaca paper key id" />
          <input type="password" autoComplete="off" value={secret} onChange={(e) => setSecret(e.target.value)}
                 placeholder="Paper secret" aria-label="Alpaca paper secret" />
          <button type="button" className="primary" disabled={busy || !mine.key_id || !mine.secret}
                  onClick={() => save(() => syncPortfolio(id, mine), "Alpaca paper", mine)}>Read my positions</button>
        </div>
        <small>Use <b>paper-trading</b> keys only, never a live account's. The server uses them once to read your positions
          (it cannot place orders) and does not store or log them.</small>
        {brokers.includes("alpaca") && (
          <button type="button" className="link" disabled={busy}
                  onClick={() => save(() => syncPortfolio(id), "Shared Alpaca account")}>Or use the server's shared demo account</button>
        )}
      </section>

      <section>
        <b>Type your holdings, or upload a CSV</b>
        <input type="file" accept=".csv,text/csv" onChange={(e) => readFile(e.target.files[0])} aria-label="Choose a CSV file" />
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={5} spellCheck={false}
                  placeholder={"Type one holding per line, for example:\nAAPL, 10, 150\nMSFT, 5"} aria-label="Holdings" />
        <small>Each line is a ticker, the number of shares, and optionally what you paid per share. A CSV with{" "}
          <code>ticker</code>, <code>shares</code> and <code>cost_basis</code> columns works too.{" "}
          <button type="button" className="link" onClick={() => setText(SAMPLE_CSV)}>Use a sample</button></small>
        <div className="row">
          <input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Name it (optional)" aria-label="Portfolio name" maxLength={30} />
          <button type="button" className="primary" disabled={busy || !text.trim()}
                  onClick={() => save(() => savePortfolio(id, text), "My portfolio")}>{busy ? "Saving…" : "Save portfolio"}</button>
        </div>
      </section>

      {error && <p className="form-msg bad" role="alert">{error}</p>}
    </div>
  );
}

// `list` is [{ id, label, n? }]: the demo portfolio when this server has one, then this browser's own.
function PortfolioDialog({ list, selected, brokers, startAdding, sync, onUse, onSaved, onClose }) {
  const [view, setView] = useState(startAdding || list.length === 0 ? "+" : (list.find((p) => p.id === selected) || list[0]).id);
  const [tab, setTab] = useState("holdings");
  const [data, setData] = useState(null);         // null while loading, false when the server has nothing to show
  const [briefings, setBriefings] = useState(null);
  const current = list.find((p) => p.id === view);

  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);

  useEffect(() => {
    setData(null); setBriefings(null);
    if (view === "+") return undefined;
    let live = true;
    getPortfolio(view).then((d) => live && setData(d)).catch(() => live && setData(false));
    listBriefings(view).then((b) => live && setBriefings(b)).catch(() => live && setBriefings([]));
    return () => { live = false; };
  }, [view, sync && sync.at]);

  const loading = <p className="muted"><span className="spinner" /></p>;
  return (
    <div className="scrim-modal" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" role="dialog" aria-modal="true" aria-label="Portfolios">
        <header>
          <h2>Portfolios</h2>
          <button type="button" className="icon-btn" aria-label="Close" onClick={onClose}><Icon name="close" size={18} /></button>
        </header>
        <div className="modal-body">
          <div className="modal-side">
            <ul className="plist">
              {list.map((p) => (
                <li key={p.id}>
                  <button type="button" aria-pressed={p.id === view} onClick={() => { setView(p.id); setTab("holdings"); }}>
                    <b>{p.label}</b>{p.n != null && <small>{p.n} {p.n === 1 ? "position" : "positions"}</small>}
                  </button>
                </li>
              ))}
            </ul>
            <button type="button" className="new" aria-pressed={view === "+"} onClick={() => setView("+")}>
              <Icon name="plus" />Add my portfolio
            </button>
          </div>

          <div className="modal-main">
            {view === "+" ? (
              <>
                <div className="modal-head"><h3>Add your portfolio</h3></div>
                <AddPortfolio brokers={brokers} onSaved={(p, keys) => { onSaved(p, keys); setView(p.id); setTab("holdings"); }} />
              </>
            ) : (
              <>
                <div className="modal-head">
                  <h3>{current ? current.label : view}</h3>
                  <div className="seg" role="group" aria-label="View">
                    {[["holdings", "Holdings"], ["briefings", "Past briefings"]].map(([value, label]) => (
                      <button type="button" key={value} aria-pressed={tab === value} onClick={() => setTab(value)}>{label}</button>
                    ))}
                  </div>
                  <button type="button" className="primary" onClick={() => { onUse(view); onClose(); }}>
                    {selected === view ? "In use" : "Ask about it"}
                  </button>
                </div>
                {tab === "holdings" && (data === null ? loading
                  : data === false ? <p className="muted">This server has no holdings to show for this portfolio.</p>
                  : <PortfolioTable positions={data.positions} />)}
                {tab === "briefings" && (briefings === null ? loading
                  : briefings.length === 0 ? <p className="muted">No briefing yet. Ask what happened in this portfolio and it is saved here.</p> : (
                    <ul className="briefings">
                      {briefings.map((b) => (
                        <li key={b.id}>
                          <div><b>{b.as_of}</b><span>{fmt.usd(b.portfolio_value)}</span></div>
                          <p>{b.text}</p>
                        </li>
                      ))}
                    </ul>
                  ))}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
