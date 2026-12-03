// Data sources: log in to WRDS with your own account, bring the saved extract up to date, choose where answers get prices,
// and turn the optional statistical check on the conflict vote on or off.
function DataSourcesDialog({ onClose }) {
  const [st, setSt] = useState(null);             // GET /wrds/status; null while loading, false when the server is unreachable
  const [user, setUser] = useState("");
  const [pass, setPass] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [cc, setCc] = useState(null);             // GET /settings/conflict-check; null while loading, false when unreachable

  const load = () => wrdsStatus().then(setSt).catch(() => setSt(false));
  useEffect(() => {
    load();
    conflictCheckStatus().then(setCc).catch(() => setCc(false));
    const esc = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, []);
  const running = Boolean(st && st.refresh && st.refresh.running);
  useEffect(() => {                                // follow a refresh until it finishes
    if (!running) return undefined;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [running]);

  async function act(call) {
    setBusy(true); setError("");
    try { setSt(await call()); } catch (e) { setError(e.message); } finally { setBusy(false); setPass(""); }   // the password never lingers
  }
  async function toggleCheck(on) {
    setBusy(true); setError("");
    try { setCc(await setConflictCheck(on)); } catch (e) { setError(e.message); } finally { setBusy(false); }
  }
  const x = st && st.extract;
  const r = st && st.refresh;

  return (
    <div className="scrim-modal" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal slim" role="dialog" aria-modal="true" aria-label="Data sources">
        <header>
          <h2>Data sources</h2>
          <button type="button" className="icon-btn" aria-label="Close" onClick={onClose}><Icon name="close" /></button>
        </header>
        <div className="modal-main">
          {st === false && <p className="form-msg bad">Could not reach the committee API.</p>}
          {st === null && <p className="muted">Loading…</p>}
          {st && (
            <div className="add">
              <section>
                <b>Prices used in answers</b>
                <div className="row">
                  {[["yahoo", "Yahoo Finance"], ["wrds", "WRDS extract"]].map(([id, name]) => (
                    <button key={id} type="button" className={"chip-btn" + (st.price_source === id ? " on" : "")} aria-pressed={st.price_source === id}
                            disabled={busy || (id === "wrds" && !x)} onClick={() => act(() => setPriceSource(id))}>{name}</button>
                  ))}
                </div>
                <small>Yahoo is live and is what the saved benchmark used. The WRDS extract has the same daily prices from CRSP and
                  Compustat{x && x.prices_through ? <>, through <b>{x.prices_through}</b></> : null}. A stock the extract does not have
                  falls back to Yahoo. Company financials always come from SEC EDGAR.</small>
                {!x && <small>No WRDS extract has been saved yet. Log in below and refresh to make one.</small>}
              </section>

              {cc && (
                <section>
                  <b>Conflict vote: statistical check</b>
                  <div className="row">
                    {[[false, "Off"], [true, "On"]].map(([on, name]) => (
                      <button key={name} type="button" className={"chip-btn" + (cc.enabled === on ? " on" : "")} aria-pressed={cc.enabled === on}
                              disabled={busy} onClick={() => toggleCheck(on)}>{name}</button>
                    ))}
                  </div>
                  <small>When a horizon vote splits the technical and value analysts, this gives the technical analyst
                    {" "}<b>{Math.round(cc.factor * 100)}%</b> of its usual weight at any horizon where its past calls did not beat chance.
                    The value and risk analysts have no such test, so their weights never change. Off by default.
                    {cc.source === "env" ? " Currently set by the server's CONFLICT_STAT_CHECK setting." : ""}</small>
                  {cc.evidence && cc.evidence.horizons && (
                    <table className="data kv"><tbody>
                      {cc.evidence.horizons.map((h) => (
                        <tr key={h.horizon}><td>{h.horizon} horizon</td>
                          <td className="n">{h.passes === null ? "no evidence" : h.passes ? "technical call beat chance" : "technical call did not beat chance"}</td></tr>
                      ))}
                    </tbody></table>
                  )}
                </section>
              )}

              <section>
                <b>WRDS account</b>
                {st.connected ? (
                  <>
                    <p className="form-msg good">Connected as <b>{st.username}</b>{st.from_environment ? " (from the server's settings)" : ""}.</p>
                    {!st.from_environment && (
                      <button type="button" className="link" disabled={busy} onClick={() => act(wrdsDisconnect)}>Forget this login</button>
                    )}
                  </>
                ) : (
                  <>
                    <div className="row">
                      <input value={user} onChange={(e) => setUser(e.target.value)} autoComplete="username" placeholder="WRDS username" aria-label="WRDS username" />
                      <input type="password" value={pass} onChange={(e) => setPass(e.target.value)} autoComplete="current-password"
                             placeholder="WRDS password" aria-label="WRDS password" />
                      <button type="button" className="primary" disabled={busy || !user.trim() || !pass}
                              onClick={() => act(() => wrdsConnect(user.trim(), pass))}>{busy ? "Checking…" : "Connect"}</button>
                    </div>
                    <small>Use your own WRDS account. The password is checked once, then kept in the server's memory only, so it is
                      never saved or logged and is forgotten when the server restarts. Only the machine running the server can set it.</small>
                  </>
                )}
              </section>

              <section>
                <b>Saved WRDS extract</b>
                {x ? (
                  <table className="data kv"><tbody>
                    <tr><td>Prices through</td><td className="n">{x.prices_through || "–"}</td></tr>
                    <tr><td>CRSP daily data to</td><td className="n">{x.crsp_last || "–"}</td></tr>
                    <tr><td>Compustat daily prices to</td><td className="n">{x.secd_last || "not saved"}</td></tr>
                    <tr><td>Extract made</td><td className="n">{x.extract_date || "–"}{x.secd_refreshed ? `, prices refreshed ${x.secd_refreshed}` : ""}</td></tr>
                    <tr><td>Tickers</td><td className="n">{x.tickers}</td></tr>
                  </tbody></table>
                ) : <p className="muted small">None yet.</p>}
                <div className="row">
                  <button type="button" className="primary" disabled={!st.connected || busy || running} onClick={() => act(() => wrdsRefresh(false))}>
                    {running ? "Refreshing…" : "Refresh prices"}</button>
                  <button type="button" className="chip-btn" disabled={!st.connected || busy || running} onClick={() => act(() => wrdsRefresh(true))}>
                    Full re-extract</button>
                </div>
                <small>Refresh prices adds the newest Compustat daily prices and takes seconds. A full re-extract pulls everything again and takes minutes.
                  {!st.connected && " Log in first."}</small>
                {r && r.message && !running && <p className={"form-msg " + (r.ok ? "good" : "bad")} role="status">{r.message}</p>}
              </section>

              {error && <p className="form-msg bad" role="alert">{error}</p>}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
