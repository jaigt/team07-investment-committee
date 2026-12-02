// Chat interface for the AI Investment Committee. Talks to the HTTP API in api.py (docs/api.md).
// Every number on screen comes from the response; this file computes nothing about markets.
const { useState, useEffect, useRef } = React;

const API = (new URLSearchParams(location.search).get("api") || "http://localhost:8000").replace(/\/$/, "");

const AGENT_NAMES = {
  value: "Value analyst", technical: "Technical analyst", risk: "Risk manager", briefer: "Market briefer",
};
const RULES = {
  1: "Rule 1: a risk limit was breached, so risk wins.",
  3: "Rule 3: the horizon sets the weights.",
  4: "Rule 4: the views are still split, so both sides are shown.",
};
const EXAMPLES = [
  { q: "Is AAPL cheap, and how is the trend?", horizon: "long" },
  { q: "Is NVDA overextended?" },
  { q: "How risky is my portfolio, and what if I trim tech?", portfolio: "demo" },
  { q: "What happened in my holdings this week?", portfolio: "demo" },
];

function StancePill({ stance }) {
  const cls = stance === "bullish" || stance === "bearish" ? stance : "";
  return <span className={"pill " + cls}><span className="dot" />{stance}</span>;
}

function Confidence({ value }) {
  return (
    <div>
      <div className="bar" role="img" aria-label={`Confidence ${Math.round(value * 100)} percent`}>
        <span style={{ width: `${Math.round(value * 100)}%` }} />
      </div>
      <div className="conf">Confidence {Math.round(value * 100)}%</div>
    </div>
  );
}

function FindingCard({ f, onEvidence }) {
  return (
    <div className="finding">
      <div className="head">
        <span className="name">{AGENT_NAMES[f.agent] || f.agent}</span>
        <StancePill stance={f.stance} />
      </div>
      <Confidence value={f.confidence} />
      <p>{f.summary}</p>
      {f.would_change && <p className="change"><b>Would change:</b> {f.would_change}</p>}
      {f.risk_flags.length > 0 && (
        <div className="flags">{f.risk_flags.map((r) => <span key={r} className="pill bearish">{r}</span>)}</div>
      )}
      {f.evidence.length > 0 && (
        <div className="ev">
          Evidence:
          {f.evidence.map((id) => <button type="button" key={id} onClick={() => onEvidence(id)}>#{id}</button>)}
        </div>
      )}
    </div>
  );
}

function Verdict({ r }) {
  const res = r.resolution;
  return (
    <div className="card">
      <h2>Committee view</h2>
      <div className="verdict">
        <StancePill stance={res.stance} />
        <p>
          {res.trace}
          <br />
          <span className="rule">
            {res.rule ? RULES[res.rule] : "The specialists did not disagree."}
            {res.show_both_sides && res.lean && res.votes &&
              ` Weighted vote leans ${res.lean} (bullish ${res.votes.bullish}, bearish ${res.votes.bearish}).`}
          </span>
        </p>
      </div>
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
    <details className="trace" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary>Tool trace ({rows.length} rows)</summary>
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

function Turn({ turn }) {
  const [highlight, setHighlight] = useState(null);
  const [traceOpen, setTraceOpen] = useState(false);
  const r = turn.data;
  const showEvidence = (id) => { setHighlight(id); setTraceOpen(true); };
  const asked = [turn.horizon && `horizon: ${turn.horizon}`, turn.portfolio && `portfolio: ${turn.portfolio}`]
    .filter(Boolean).join(" · ");
  return (
    <div className="turn">
      <div className="q">{turn.question}{asked && <small>{asked}</small>}</div>
      {turn.status === "loading" && <div className="card loading">The committee is working on it…</div>}
      {turn.status === "error" && <div className="card error" role="alert">{turn.error}</div>}
      {turn.status === "done" && (
        <>
          <div className="card">
            <h2>Answer</h2>
            <div className="answer">{r.answer}</div>
            <div className="meta">
              Asked:
              {r.plan.length === 0 && <span className="pill warn">no specialist matched</span>}
              {r.plan.map((a) => <span key={a} className="pill">{AGENT_NAMES[a] || a}</span>)}
              <span>· routed by {r.plan_source}, written by {r.draft_source}</span>
              {r.horizon && <span>· horizon {r.horizon}</span>}
            </div>
          </div>
          {r.findings.length > 0 && <Verdict r={r} />}
          {r.findings.length > 0 && (
            <div className="findings">
              {r.findings.map((f) => <FindingCard key={f.agent} f={f} onEvidence={showEvidence} />)}
            </div>
          )}
          {r.dropped.length > 0 && (
            <div className="card dropped">
              <h2>Removed by the fact checker</h2>
              These sentences had numbers that could not be traced to the tool log, so they were left out of the answer:
              <ul>{r.dropped.map((s, i) => <li key={i}>{s}</li>)}</ul>
            </div>
          )}
          <TraceTable rows={r.trace} highlight={highlight} open={traceOpen} setOpen={setTraceOpen} />
        </>
      )}
    </div>
  );
}

async function askCommittee(body) {
  let res;
  try {
    res = await fetch(`${API}/ask`, {
      method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
    });
  } catch {
    throw new Error(
      `Could not reach the committee API at ${API}. Start it with: COMMITTEE_MOCK=1 uvicorn --factory api:create_app --reload`);
  }
  if (!res.ok) {
    let detail = "";
    try { const j = await res.json(); detail = typeof j.detail === "string" ? j.detail : "invalid request"; } catch {}
    throw new Error(detail || `The API answered with status ${res.status}.`);
  }
  return res.json();
}

function App() {
  const [turns, setTurns] = useState([]);
  const [text, setText] = useState("");
  const [horizon, setHorizon] = useState("");
  const [portfolio, setPortfolio] = useState("");
  const [health, setHealth] = useState(null);
  const bottom = useRef(null);
  const busy = turns.some((t) => t.status === "loading");

  useEffect(() => {
    fetch(`${API}/health`).then((r) => r.json()).then(setHealth).catch(() => setHealth(false));
  }, []);
  useEffect(() => { bottom.current && bottom.current.scrollIntoView({ behavior: "smooth", block: "end" }); }, [turns]);

  async function send(q, opts) {
    const question = (q ?? text).trim();
    if (!question || busy) return;
    const h = opts ? (opts.horizon || "") : horizon;
    const p = opts ? (opts.portfolio || "") : portfolio;
    const id = Date.now();
    setTurns((t) => [...t, { id, question, horizon: h, portfolio: p, status: "loading" }]);
    setText("");
    const body = { question, ...(h && { horizon: h }), ...(p && { portfolio: p }) };
    try {
      const data = await askCommittee(body);
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, status: "done", data } : x)));
    } catch (e) {
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, status: "error", error: e.message } : x)));
    }
  }

  const mode = health === null ? ["checking…", ""] : health === false ? ["API offline", "bearish"]
    : health.mock ? ["mock data", "warn"] : [health.llm ? "live + LLM" : "live data", "bullish"];

  return (
    <div className="app">
      <header className="top">
        <div>
          <h1>AI Investment Committee</h1>
          <p>Ask about any stock, ETF or portfolio. Every number is traced to the tool log.</p>
        </div>
        <span className={"pill " + mode[1]} title={API}><span className="dot" />{mode[0]}</span>
      </header>

      {turns.length === 0 && (
        <div className="empty">
          <div>Try a question:</div>
          <div className="chips">
            {EXAMPLES.map((e) => (
              <button type="button" key={e.q} className="chip" onClick={() => send(e.q, e)}>{e.q}</button>
            ))}
          </div>
        </div>
      )}

      {turns.map((t) => <Turn key={t.id} turn={t} />)}
      <div ref={bottom} />

      <form className="composer" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <div className="composer-inner">
          <div className="row">
            <textarea
              value={text} rows={1} placeholder="Ask the committee…" aria-label="Question"
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
            />
            <button className="send" type="submit" disabled={busy || !text.trim()}>{busy ? "Asking…" : "Ask"}</button>
          </div>
          <div className="opts">
            <label>Horizon
              <select value={horizon} onChange={(e) => setHorizon(e.target.value)}>
                <option value="">read from question</option>
                <option value="short">short</option>
                <option value="medium">medium</option>
                <option value="long">long</option>
              </select>
            </label>
            <label>Portfolio
              <select value={portfolio} onChange={(e) => setPortfolio(e.target.value)}>
                <option value="">none</option>
                <option value="demo">demo</option>
              </select>
            </label>
          </div>
        </div>
      </form>
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
