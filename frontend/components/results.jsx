// One question and everything the committee returned for it.
// Every number on screen comes from the response; nothing here computes anything about markets.

// What the guardrails did, in words. Nothing is shown when they changed nothing.
const GUARD_TEXT = {
  blocked: "This question was not answered: it tried to change how the assistant works.",
  declined: "This question was not answered: it asks for something a research tool cannot do, such as placing a trade.",
  held: "No answer is shown because none passed the checks. The data the specialists pulled is in the trace.",
  modified: "Some sentences were removed from this answer because the data did not support them.",
};

function GuardNotice({ g }) {
  if (!g) return null;
  const text = GUARD_TEXT[g.status];
  const reasons = g.status === "passed" || g.status === "modified" ? g.reasons : [];
  if (!text && reasons.length === 0) return null;
  return (
    <div className="guard-notice" role="note">
      {text && <p><span className="pill warn">{g.status}</span> {text}</p>}
      {reasons.length > 0 && <p><span className="pill warn">check this one</span> {reasons.join("; ")}.</p>}
    </div>
  );
}

// The answer text opens with a sentence saying the demo portfolio was used; the card shows that as a notice at the
// top instead, above the plain-English boxes.
const DEMO_LEAD = /^No portfolio is selected[^.]*\.[^.]*\.\s*/;

// `label` is the user's name for the portfolio; the answer itself only knows the portfolio's private id.
function AnswerCard({ r, label }) {
  const plain = plainFor(r);
  const demo = usedDemo(r);
  const text = demo ? r.answer.replace(DEMO_LEAD, "") : r.answer;
  const answer = friendly(label && r.portfolio ? text.split(r.portfolio).join(label) : text);
  const facts = [
    ["Ticker", r.tickers.length ? <span className="tickers">{r.tickers.map((t) => <TickerChip key={t} t={t} />)}</span> : "–"],
    ["Horizon", r.horizon || "not set"],
    ["Portfolio", label || r.portfolio || (demo ? "demo (none selected)" : "none")],
    ["Routed by", sourceName(r.plan_source)],
    ["Written by", sourceName(r.draft_source)],
  ];
  return (
    <div className="card answer-card">
      <div className="card-head">
        <h2>Answer</h2>
        <div className="who-row">
          {r.plan.length === 0 && (!r.guardrails || r.guardrails.status === "passed") && <span className="pill warn">no specialist matched</span>}
          {r.plan.map((a) => <span key={a} className="who"><Avatar a={a} size="sm" />{agent(a).name}</span>)}
        </div>
      </div>
      {demo && (
        <div className="guard-notice demo-note" role="note">
          <p><span className="pill warn">demo portfolio</span> You have not selected a portfolio, so the holdings and risk figures below are for our sample portfolio, not yours. Choose yours next to the question box.</p>
        </div>
      )}
      {plain}
      {plain.length > 0 && <div className="plain-sub">Full written answer</div>}
      <div className={"answer" + (plain.length > 0 ? " sub" : "")}>{answer}</div>
      <GuardNotice g={r.guardrails} />
      {r.disclaimer && <p className="muted small disclaimer">{r.disclaimer}</p>}
      <dl className="facts">
        {facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
      </dl>
    </div>
  );
}

// The lead analyst's trace names risk flags by their code names.
const plainTrace = (t) => String(t).replace(/\b[a-z]+(_[a-z]+)+\b/g, (k) => (FLAG_NAMES[k] ? FLAG_NAMES[k].toLowerCase().replace(" breached", "") : k));

// A weight without trailing zeros: 3, 1.5, 0.5.
const plainNum = (v) => String(Math.round(v * 100) / 100);

// Why an analyst that was consulted has no row in the vote table.
function sitOut(f) {
  if (f.agent === "briefer") return "reports what happened and does not vote";
  if (f.agent === "risk" && f.evidence.length > 0 && f.risk_flags.length === 0) return "checked the portfolio, no limit breached, so no objection and no vote";
  return "no lean either way, so no vote";
}

// The weighted vote line by line, so every figure in the verdict can be re-added by hand: strength x weight = points.
function VoteTable({ res, horizon, findings }) {
  const rows = res.ballots;
  const out = findings.filter((f) => !rows.some((b) => b.agent === f.agent));
  const v = res.votes;
  const total = v.bullish + v.bearish;
  const ahead = v.bullish >= v.bearish ? "bullish" : "bearish";
  const share = total > 0 ? Math.round((v[ahead] / total) * 100) : 0;
  const need = res.win_share != null ? Math.round(res.win_share * 100) : null;
  const cut = rows.filter((b) => b.note);
  const outcome = need == null
    ? "No time frame was given, so every analyst counts the same and no side is declared the winner."
      + (res.lean ? "" : ` The sides are too close even to lean (${ahead} has ${share}% of the points).`)
    : res.rule === 3
      ? `The ${ahead} side has ${share}% of the points. A side needs ${need}% to win, so the verdict is ${ahead}.`
      : `The ${ahead} side has ${share}% of the points. A side needs ${need}% to win, so this is too close to call.`;
  return (
    <div className="ballots">
      <div className="plain-sub">How the vote was counted</div>
      <div className="table-wrap flush">
        <table className="data">
          <thead><tr><th>Analyst</th><th>Says</th><th className="n">Strength</th><th className="n">Weight</th><th className="n">Points</th></tr></thead>
          <tbody>
            {rows.map((b) => (
              <tr key={b.agent}>
                <td>{agent(b.agent).name.replace(/ (analyst|manager)$/, "")}</td>
                <td className={b.stance}>{b.stance}</td>
                <td className="n">{Math.round(b.confidence * 100)}%</td>
                <td className="n">× {plainNum(b.weight)}{b.note && <sup>*</sup>}</td>
                <td className="n"><b>{b.points.toFixed(2)}</b></td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            {[["bullish", "Bullish total"], ["bearish", "Bearish total"]].map(([k, label]) => (
              <tr key={k}><td colSpan="4">{label}</td><td className={"n " + k}><b>{v[k].toFixed(2)}</b></td></tr>
            ))}
          </tfoot>
        </table>
      </div>
      {out.map((f) => <p className="sat-out" key={f.agent}><b>{agent(f.agent).name}:</b> {sitOut(f)}.</p>)}
      <p className="outcome">{outcome}</p>
      <ul className="votenote">
        <li><b>Strength</b> is how strongly an analyst's own numbers lean one way, from 0 to 100%. It is a score, not the chance the call is right.</li>
        <li><b>Weight</b> is how much that analyst counts{horizon ? ` for a ${horizon} time frame` : " when no time frame is given"}. <b>Points</b> are strength × weight.</li>
        {cut.map((b) => (
          <li key={b.agent}>* The {agent(b.agent).name.toLowerCase()}'s weight was cut from {plainNum(b.base_weight)} to {plainNum(b.weight)}. {b.note}</li>
        ))}
      </ul>
    </div>
  );
}

function Verdict({ r }) {
  const res = r.resolution;
  const v = res.votes;
  const counted = v && res.ballots && res.ballots.length > 0;      // answers saved before the vote table have no ballots
  const max = v ? Math.max(v.bullish, v.bearish) : 0;
  const tone = res.stance === "bullish" || res.stance === "bearish" ? res.stance : "";
  return (
    <div className="card verdict">
      <h2>Committee verdict</h2>
      <div className={"stance-tile " + tone}>
        <span className="dot" />{res.stance}
      </div>
      {!counted && <p className="vtrace">{plainTrace(res.trace)}</p>}
      <div className="rule">
        {res.rule ? RULES[res.rule] : "The specialists did not disagree."}
        {res.show_both_sides && res.lean && ` The weighted vote leans ${res.lean}, but this is not a verdict.`}
      </div>
      {counted && <VoteTable res={res} horizon={r.horizon} findings={r.findings} />}
      {!counted && (res.rule === 3 || res.rule === 4) && (
        <small className="votenote">The scores are each analyst's signal strength, weighted by time frame. They are scores, not probabilities.</small>
      )}
      {!counted && v && max > 0 && (
        <div className="votes" role="img" aria-label={`Weighted vote, from signal strength: bullish ${v.bullish}, bearish ${v.bearish}`}>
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
        {f.agent === "technical" ? <TrendPill stance={f.stance} /> : <StancePill stance={f.stance} />}
      </div>
      <div className="conf" role="img" aria-label={`Signal strength ${pct} percent`}
           title="How strongly the signals lean one way. It is not a probability that the call is right.">
        <small>Signal strength</small>
        <div className="bar"><span style={{ width: `${pct}%` }} /></div>
        <span className="num">{pct}%</span>
      </div>
      <p>{friendly(f.summary)}</p>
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

function Results({ r, label }) {
  const [highlight, setHighlight] = useState(null);
  const [traceOpen, setTraceOpen] = useState(false);
  const showEvidence = (id) => { setHighlight(id); setTraceOpen(true); };
  const hasFindings = r.findings.length > 0;
  // Wide: answer, chart and trace on the left, the committee on the right. Narrow: one column, in the CSS `order`.
  return (
    <div className={"results" + (hasFindings ? " split" : "")}>
      <div className="col">
        <AnswerCard r={r} label={label} />
        {r.plan.includes("technical") && r.tickers.length > 0 && (
          <ChartCard ticker={r.tickers[0]} tech={traceOutputs(r, "technical_snapshot")[0]} horizon={r.horizon} />
        )}
        <DetailCards r={r} label={label} />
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

function Turn({ turn, onPick, label }) {
  const r = turn.data;
  return (
    <section className="turn" id={`turn-${turn.id}`}>
      <div className="q">
        {turn.question}
        {(turn.horizon || turn.portfolio) && (
          <div className="q-tags">
            {turn.horizon && <span>{turn.horizon} horizon</span>}
            {turn.portfolio && <span>{label || turn.portfolio} portfolio</span>}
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
      {turn.status === "done" && <Results r={r} label={label} />}
    </section>
  );
}
