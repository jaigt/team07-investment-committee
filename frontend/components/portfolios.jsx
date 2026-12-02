// The portfolios dialog: saved portfolios, their holdings and past briefings, and CSV upload.
function PortfolioDialog({ portfolios, selected, onUse, onClose, onChanged }) {
  const first = portfolios.find((p) => p.name === selected) || portfolios[0];
  const [name, setName] = useState(first ? first.name : "");
  const [tab, setTab] = useState("holdings");
  const [holdings, setHoldings] = useState(null);
  const [briefings, setBriefings] = useState(null);
  const [newName, setNewName] = useState("");
  const [file, setFile] = useState(null);
  const [status, setStatus] = useState({});

  useEffect(() => {
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);

  useEffect(() => {
    setHoldings(null); setBriefings(null);
    if (!name) return;
    let live = true;
    getPortfolio(name).then((p) => live && setHoldings(p.holdings)).catch(() => live && setHoldings([]));
    listBriefings(name).then((b) => live && setBriefings(b)).catch(() => live && setBriefings([]));
    return () => { live = false; };
  }, [name, portfolios]);

  async function upload(e) {
    e.preventDefault();
    setStatus({ busy: true });
    try {
      const saved = await uploadPortfolio(newName.trim(), await file.text());
      await onChanged();
      setName(saved.name); setTab("holdings"); setNewName(""); setFile(null); e.target.reset();
      setStatus({ ok: `Saved ${saved.name} with ${saved.holdings.length} ${saved.holdings.length === 1 ? "holding" : "holdings"}.` });
    } catch (err) {
      setStatus({ error: err.message });
    }
  }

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
              {portfolios.length === 0 && <li className="muted small">No portfolio saved yet.</li>}
              {portfolios.map((p) => (
                <li key={p.name}>
                  <button type="button" aria-pressed={p.name === name} onClick={() => setName(p.name)}>
                    <b>{p.name}</b><small>{p.positions} {p.positions === 1 ? "holding" : "holdings"}</small>
                  </button>
                </li>
              ))}
            </ul>
            <form className="upload" onSubmit={upload}>
              <b>Add a portfolio</b>
              <small>A CSV file with the columns ticker, shares and, if you have it, cost_basis per share.</small>
              <input type="text" placeholder="Name, for example retirement" aria-label="Portfolio name" value={newName}
                     pattern="[A-Za-z0-9][A-Za-z0-9_\-]{0,39}" title="Letters, digits, - and _" required
                     onChange={(e) => setNewName(e.target.value)} />
              <input type="file" accept=".csv,text/csv" aria-label="CSV file" required onChange={(e) => setFile(e.target.files[0] || null)} />
              <button type="submit" className="primary" disabled={status.busy || !file || !newName.trim()}>
                <Icon name="upload" />Upload
              </button>
              {status.error && <p className="form-msg bad" role="alert">{status.error}</p>}
              {status.ok && <p className="form-msg good">{status.ok}</p>}
            </form>
          </div>

          <div className="modal-main">
            {!name ? <p className="muted">Upload a CSV to get started.</p> : (
              <>
                <div className="modal-head">
                  <h3>{name}</h3>
                  <div className="seg" role="group" aria-label="View">
                    {[["holdings", "Holdings"], ["briefings", "Past briefings"]].map(([value, label]) => (
                      <button type="button" key={value} aria-pressed={tab === value} onClick={() => setTab(value)}>{label}</button>
                    ))}
                  </div>
                  <button type="button" className="primary" onClick={() => { onUse(name); onClose(); }}>
                    {selected === name ? "In use" : "Ask about it"}
                  </button>
                </div>
                {tab === "holdings" && (holdings === null ? <p className="muted"><span className="spinner" /></p> : (
                  <table className="data">
                    <thead><tr><th>Ticker</th><th className="n">Shares</th><th className="n">Cost per share</th></tr></thead>
                    <tbody>
                      {holdings.map((h) => (
                        <tr key={h.ticker}><td><b>{h.ticker}</b></td><td className="n">{fmt.num(h.shares)}</td>
                          <td className="n">{fmt.usd(h.cost_basis) || "–"}</td></tr>
                      ))}
                    </tbody>
                  </table>
                ))}
                {tab === "briefings" && (briefings === null ? <p className="muted"><span className="spinner" /></p>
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
