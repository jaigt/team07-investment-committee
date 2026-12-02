// One question and everything the committee returned for it.
// Every number on screen comes from the response; nothing here computes anything about markets.

function AnswerCard({ r }) {
  const facts = [
    ["Ticker", r.tickers.length ? r.tickers.join(", ") : "–"],
    ["Horizon", r.horizon || "not set"],
    ["Portfolio", r.portfolio || "none"],
    ["Routed by", sourceName(r.plan_source)],
    ["Written by", sourceName(r.draft_source)],
  ];
  return (
    <div className="card answer-card">
      <div className="card-head">
        <h2>Answer</h2>
        <div className="who-row">
          {r.plan.length === 0 && <span className="pill warn">no specialist matched</span>}
          {r.plan.map((a) => <span key={a} className="who"><Avatar a={a} size="sm" />{agent(a).name}</span>)}
        </div>
      </div>
      <div className="answer">{r.answer}</div>
      <dl className="facts">
        {facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
      </dl>
    </div>
  );
}

function Verdict({ r }) {
  const res = r.resolution;
  const v = res.votes;
  const max = v ? Math.max(v.bullish, v.bearish) : 0;
  const tone = res.stance === "bullish" || res.stance === "bearish" ? res.stance : "";
  return (
    <div className="card verdict">
      <h2>Committee verdict</h2>
      <div className={"stance-tile " + tone}>
        <span className="dot" />{res.stance}
      </div>
      <p className="vtrace">{res.trace}</p>
      <div className="rule">
        {res.rule ? RULES[res.rule] : "The specialists did not disagree."}
        {res.show_both_sides && res.lean && ` The weighted vote leans ${res.lean}, but this is not a verdict.`}
      </div>
      {v && max > 0 && (
        <div className="votes" role="img" aria-label={`Weighted vote: bullish ${v.bullish}, bearish ${v.bearish}`}>
          {[["bullish", "Bullish"], ["bearish", "Bearish"]].map(([k, label]) => (
            <div key={k} className={"vote " + k}>
              <span className="fill" style={{ width: `${(v[k] / max) * 100}%` }} />
              <span>{label}</span><b>{v[k]}</b>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function FindingCard({ f, onEvidence }) {
  const pct = Math.round(f.confidence * 100);
  return (
    <div className="card finding">
      <div className="head">
        <Avatar a={f.agent} />
        <div className="id"><b>{agent(f.agent).name}</b><small>{agent(f.agent).role}</small></div>
        <StancePill stance={f.stance} />
      </div>
      <div className="conf" role="img" aria-label={`Confidence ${pct} percent`}>
        <small>Confidence</small>
        <div className="bar"><span style={{ width: `${pct}%` }} /></div>
        <span className="num">{pct}%</span>
      </div>
      <p>{f.summary}</p>
      {f.would_change && <div className="change"><b>Would change its mind:</b> {f.would_change}</div>}
      {f.risk_flags.length > 0 && (
        <div className="flags">{f.risk_flags.map((x) => <span key={x} className="pill bearish">{FLAG_NAMES[x] || x}</span>)}</div>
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

function TraceTable({ rows, highlight, open, setOpen }) {
  const [expanded, setExpanded] = useState(null);
  const hlRef = useRef(null);
  useEffect(() => {
    if (highlight != null && open && hlRef.current) hlRef.current.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [highlight, open]);
  return (
    <details className="card trace" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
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

function Results({ r }) {
  const [highlight, setHighlight] = useState(null);
  const [traceOpen, setTraceOpen] = useState(false);
  const showEvidence = (id) => { setHighlight(id); setTraceOpen(true); };
  const hasFindings = r.findings.length > 0;
  // Wide: answer, chart and trace on the left, the committee on the right. Narrow: one column, in the CSS `order`.
  return (
    <div className={"results" + (hasFindings ? " split" : "")}>
      <div className="col">
        <AnswerCard r={r} />
        {r.plan.includes("technical") && r.tickers.length > 0 && (
          <ChartCard ticker={r.tickers[0]} tech={traceOutputs(r, "technical_snapshot")[0]} horizon={r.horizon} />
        )}
        <DetailCards r={r} />
        {r.dropped.length > 0 && (
          <div className="card dropped">
            <h2>Removed by the fact checker</h2>
            These sentences had numbers that could not be traced to the tool log, so they were left out of the answer:
            <ul>{r.dropped.map((s, i) => <li key={i}>{s}</li>)}</ul>
          </div>
        )}
        <TraceTable rows={r.trace} highlight={highlight} open={traceOpen} setOpen={setTraceOpen} />
      </div>
      {hasFindings && (
        <div className="col side">
          <Verdict r={r} />
          {r.findings.map((f) => <FindingCard key={f.agent} f={f} onEvidence={showEvidence} />)}
        </div>
      )}
    </div>
  );
}

function Turn({ turn, onPick }) {
  const r = turn.data;
  return (
    <section className="turn" id={`turn-${turn.id}`}>
      <div className="q">
        {turn.question}
        {(turn.horizon || turn.portfolio) && (
          <div className="q-tags">
            {turn.horizon && <span>{turn.horizon} horizon</span>}
            {turn.portfolio && <span>{turn.portfolio} portfolio</span>}
          </div>
        )}
      </div>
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
        <div className="card loading">
          <div className="working">{Object.keys(AGENTS).map((a) => <Avatar key={a} a={a} />)}</div>
          The committee is working on it…
        </div>
      )}
      {turn.status === "error" && <div className="card error" role="alert">{turn.error}</div>}
      {turn.status === "done" && <Results r={r} />}
    </section>
  );
}
