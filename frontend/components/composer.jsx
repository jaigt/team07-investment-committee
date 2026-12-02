function Composer({ text, setText, horizon, setHorizon, portfolio, setPortfolio, portfolios, onManage, busy, onSend, hero }) {
  return (
    <form className={"composer" + (hero ? " hero-composer" : "")} onSubmit={(e) => { e.preventDefault(); onSend(); }}>
      <textarea
        value={text} autoFocus={hero} rows={hero ? 3 : 1} placeholder="Ask about a stock, an ETF or your portfolio…" aria-label="Question"
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); onSend(); } }}
      />
      <div className="composer-row">
        <div className="seg" role="group" aria-label="Horizon">
          <span>Horizon</span>
          {HORIZONS.map(([value, label]) => (
            <button type="button" key={label} aria-pressed={horizon === value} onClick={() => setHorizon(value)}
                    title={value ? `${label} horizon` : "Read the horizon from the question"}>{label}</button>
          ))}
        </div>
        <label className={"pick" + (portfolio ? " on" : "")}>
          <span className="dot" />
          <select aria-label="Portfolio" value={portfolio}
                  onChange={(e) => (e.target.value === "+" ? onManage() : setPortfolio(e.target.value))}>
            <option value="">No portfolio</option>
            {portfolios.map((p) => <option key={p.name} value={p.name}>{p.name} portfolio</option>)}
            <option value="+">Add a portfolio…</option>
          </select>
        </label>
        <button className="send" type="submit" disabled={busy || !text.trim()} aria-label="Ask"><Icon name="up" size={18} /></button>
      </div>
    </form>
  );
}
