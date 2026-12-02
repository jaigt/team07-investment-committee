// Chat interface for the AI Investment Committee. Talks to the HTTP API in api.py (docs/api.md).
function App() {
  const [conversations, setConversations] = useState(loadConversations);
  const [currentId, setCurrentId] = useState(() => Date.now());
  const [turns, setTurns] = useState([]);
  const [portfolios, setPortfolios] = useState([]);
  const [managing, setManaging] = useState(false);
  const [text, setText] = useState("");
  const [horizon, setHorizon] = useState("");
  const [portfolio, setPortfolio] = useState("");
  const [health, setHealth] = useState(null);
  const [navOpen, setNavOpen] = useState(false);
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const busy = turns.some((t) => t.status === "loading");

  const refreshPortfolios = () => listPortfolios().then(setPortfolios).catch(() => {});
  useEffect(() => { fetchHealth().then(setHealth).catch(() => setHealth(false)); refreshPortfolios(); }, []);

  // Keep finished turns, so a conversation can be reopened after a reload.
  useEffect(() => {
    const done = turns.filter((t) => t.status === "done" || t.status === "error");
    if (busy || done.length === 0) return;
    setConversations((list) => saveConversations(
      [{ id: currentId, title: done[0].question, turns: done }, ...list.filter((c) => c.id !== currentId)]
        .sort((a, b) => b.id - a.id)));
  }, [turns]);
  // Bring the newest question to the top of the panel, so its answer reads from the start.
  const last = turns[turns.length - 1];
  useEffect(() => { last && jump(last.id); }, [last && last.id, last && last.status]);

  const flipTheme = () => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem(THEME_KEY, next); } catch {}
    setTheme(next);
  };

  const patch = (id, change) => setTurns((t) => t.map((x) => (x.id === id ? { ...x, ...change } : x)));

  async function run(id, question, h, p) {
    patch(id, { horizon: h, status: "loading", options: undefined });
    try {
      const data = await askCommittee({ question, ...(h && { horizon: h }), ...(p && { portfolio: p }) });
      patch(id, { status: "done", data });
    } catch (e) {
      patch(id, { status: "error", error: e.message });
    }
  }

  // A buy / sell / hold question with no time frame gets one question back first, like a trader would ask.
  async function send(q, opts) {
    const question = (q ?? text).trim();
    if (!question || busy) return;
    const h = opts ? (opts.horizon || "") : horizon;
    const p = opts ? (opts.portfolio || "") : portfolio;
    const id = Date.now();
    setTurns((t) => [...t, { id, question, horizon: h, portfolio: p, status: "loading" }]);
    setText("");
    if (!h) {
      const c = await clarifyQuestion(question);
      if (c && c.needs_horizon) return patch(id, { status: "asking", prompt: c.prompt, options: c.options });
    }
    run(id, question, h, p);
  }

  const newConversation = () => { setCurrentId(Date.now()); setTurns([]); setNavOpen(false); };
  const openConversation = (c) => { setCurrentId(c.id); setTurns(c.turns); setNavOpen(false); };
  const deleteConversation = (id) => {
    setConversations((list) => saveConversations(list.filter((c) => c.id !== id)));
    if (id === currentId) newConversation();
  };
  // On a live server the demo portfolio exists only once someone has imported it, so its examples wait for that.
  const examples = EXAMPLES.filter((e) => !e.portfolio || (health && health.mock) || portfolios.some((p) => p.name === e.portfolio));
  // Mock answers use a built-in demo portfolio that is not in the holdings table.
  const choices = health && health.mock && !portfolios.some((p) => p.name === "demo") ? [{ name: "demo" }, ...portfolios] : portfolios;
  function jump(id) {
    setNavOpen(false);
    const el = document.getElementById(`turn-${id}`);
    el && el.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  const mode = health === null ? ["checking…", ""] : health === false ? ["API offline", "bearish"]
    : health.mock ? ["mock data", "warn"] : [health.llm ? "live + LLM" : "live data", "bullish"];
  const composer = { text, setText, horizon, setHorizon, portfolio, setPortfolio, portfolios: choices, onManage: () => setManaging(true), busy, onSend: () => send() };
  const empty = turns.length === 0;

  return (
    <div className={"shell" + (navOpen ? " nav-open" : "")}>
      <Sidebar conversations={conversations} currentId={currentId} busy={busy} canNew={turns.length > 0}
               onNew={newConversation} onOpen={openConversation} onDelete={deleteConversation}
               onPortfolios={() => { setManaging(true); setNavOpen(false); }} />
      <div className="scrim" onClick={() => setNavOpen(false)} />
      <main className="main">
        <header className="top">
          <button type="button" className="menu" aria-label="Show sidebar" onClick={() => setNavOpen(true)}><Icon name="menu" size={18} /></button>
          <h1>{empty ? "New conversation" : "Committee room"}</h1>
          <span className={"pill " + mode[1]} title={API}><span className="dot" />{mode[0]}</span>
          <button type="button" className="theme" onClick={flipTheme}
                  aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}>
            <Icon name={theme === "dark" ? "sun" : "moon"} size={18} />
          </button>
        </header>

        <div className="scroll">
          {empty ? (
            <div className="hero">
              <h2>Ask the committee.<span>Four specialists, one traceable answer.</span></h2>
              <p>They look at any stock, ETF or portfolio. When they disagree, a fixed set of rules decides what you hear.</p>
              <Composer {...composer} hero />
              <div className="examples">
                {examples.map((e) => (
                  <button type="button" key={e.q} className="example" onClick={() => send(e.q, e)}>
                    <Avatar a={e.agent} />
                    <b>{e.q}</b><small>{e.hint}</small>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="thread">
              {turns.map((t) => <Turn key={t.id} turn={t} onPick={(turn, h) => run(turn.id, turn.question, h, turn.portfolio)} />)}
            </div>
          )}
        </div>

        {!empty && <div className="dock"><Composer {...composer} /></div>}
      </main>
      {managing && (
        <PortfolioDialog portfolios={portfolios} selected={portfolio} onUse={setPortfolio}
                         onClose={() => setManaging(false)} onChanged={refreshPortfolios} />
      )}
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
