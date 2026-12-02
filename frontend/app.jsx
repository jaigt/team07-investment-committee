// Chat interface for the AI Investment Committee. Talks to the HTTP API in api.py (docs/api.md).
// Every number on screen comes from the response; this file computes nothing about markets.
const { useState, useEffect, useRef } = React;

const API = (new URLSearchParams(location.search).get("api") || "http://localhost:8000").replace(/\/$/, "");

const AGENTS = {
  value: { name: "Value analyst", initial: "V", role: "Is it cheap?" },
  technical: { name: "Technical analyst", initial: "T", role: "Which way is the trend?" },
  risk: { name: "Risk manager", initial: "R", role: "How risky is it?" },
  briefer: { name: "Market briefer", initial: "B", role: "What happened?" },
};
const agent = (a) => AGENTS[a] || { name: a, initial: (a || "?")[0].toUpperCase(), role: "" };

const RULES = {
  1: "Rule 1: a risk limit was breached, so risk wins.",
  3: "Rule 3: the horizon sets the weights.",
  4: "Rule 4: the views are still split, so both sides are shown.",
};
const EXAMPLES = [
  { q: "Is AAPL cheap, and how is the trend?", horizon: "long", hint: "Value and technical, long horizon" },
  { q: "Is NVDA overextended?", hint: "Technical analyst" },
  { q: "How risky is my portfolio, and what if I trim tech?", portfolio: "demo", hint: "Risk manager, demo portfolio" },
  { q: "What happened in my holdings this week?", portfolio: "demo", hint: "Market briefer, demo portfolio" },
];

function Avatar({ a, large }) {
  return <span className={"avatar" + (large ? " lg" : "")} style={{ "--c": `var(--c-${a})` }}>{agent(a).initial}</span>;
}

function StancePill({ stance, big }) {
  const cls = stance === "bullish" || stance === "bearish" ? stance : "";
  return <span className={"pill " + cls + (big ? " big" : "")}><span className="dot" />{stance}</span>;
}

function FindingCard({ f, onEvidence }) {
  const pct = Math.round(f.confidence * 100);
  return (
    <div className="finding" style={{ "--c": `var(--c-${f.agent})` }}>
      <div className="head">
        <Avatar a={f.agent} />
        <span className="name">{agent(f.agent).name}</span>
        <StancePill stance={f.stance} />
      </div>
      <div className="conf" role="img" aria-label={`Confidence ${pct} percent`}>
        <span className="num">{pct}%</span>
        <div className="bar"><span style={{ width: `${pct}%` }} /></div>
        <small>confidence</small>
      </div>
      <p>{f.summary}</p>
      {f.would_change && <div className="change"><b>Would change:</b> {f.would_change}</div>}
      {f.risk_flags.length > 0 && (
        <div className="flags">{f.risk_flags.map((r) => <span key={r} className="pill bearish">{r}</span>)}</div>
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

function Verdict({ r }) {
  const res = r.resolution;
  const v = res.votes;
  const total = v ? v.bullish + v.bearish : 0;
  return (
    <div className="card">
      <h2>Committee verdict</h2>
      <div className="verdict">
        <div className="vrow">
          <StancePill stance={res.stance} big />
          <p className="vtrace">{res.trace}</p>
        </div>
        <div className="rule">
          {res.rule ? RULES[res.rule] : "The specialists did not disagree."}
          {res.show_both_sides && res.lean && ` The weighted vote leans ${res.lean}, but this is not a verdict.`}
        </div>
        {v && total > 0 && (
          <div className="votes">
            <div className="votebar" role="img" aria-label={`Weighted vote: bullish ${v.bullish}, bearish ${v.bearish}`}>
              <div className="b" style={{ width: `${(v.bullish / total) * 100}%` }} />
              <div className="r" style={{ width: `${(v.bearish / total) * 100}%` }} />
            </div>
            <div className="votelabels"><span>Bullish {v.bullish}</span><span>Bearish {v.bearish}</span></div>
          </div>
        )}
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
      {turn.status === "loading" && (
        <div className="card loading"><span className="spinner" />The committee is working on it…</div>
      )}
      {turn.status === "error" && <div className="card error" role="alert">{turn.error}</div>}
      {turn.status === "done" && (
        <>
          <div className="card answer-card">
            <h2>Answer</h2>
            <div className="answer">{r.answer}</div>
            <div className="meta">
              {r.plan.length === 0 && <span className="pill warn">no specialist matched</span>}
              {r.plan.map((a) => (
                <span key={a} className="who"><Avatar a={a} />{agent(a).name}</span>
              ))}
              <span>routed by {r.plan_source} · written by {r.draft_source}{r.horizon && ` · ${r.horizon} horizon`}</span>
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
        <div className="brand">
          <div className="logo" aria-hidden="true">IC</div>
          <div>
            <h1>AI Investment Committee</h1>
            <p>Every number is traced to the tool log.</p>
          </div>
        </div>
        <span className={"pill " + mode[1]} title={API}><span className="dot" />{mode[0]}</span>
      </header>

      {turns.length === 0 && (
        <div className="hero">
          <div className="team">
            {Object.keys(AGENTS).map((a) => (
              <div className="member" key={a}><Avatar a={a} large />{AGENTS[a].name}</div>
            ))}
          </div>
          <h2>Ask the committee</h2>
          <p>Four specialists look at any stock, ETF or portfolio. When they disagree, a fixed set of rules decides what you hear.</p>
          <div className="examples">
            {EXAMPLES.map((e) => (
              <button type="button" key={e.q} className="example" onClick={() => send(e.q, e)}>
                {e.q}<small>{e.hint}</small>
              </button>
            ))}
          </div>
        </div>
      )}

      {turns.map((t) => <Turn key={t.id} turn={t} />)}
      <div ref={bottom} />

      <form className="composer" onSubmit={(e) => { e.preventDefault(); send(); }}>
        <div className="composer-inner">
          <div className="inputbar">
            <textarea
              value={text} rows={1} placeholder="Ask the committee…" aria-label="Question"
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
            />
            <button className="send" type="submit" disabled={busy || !text.trim()} aria-label="Ask">↑</button>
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
