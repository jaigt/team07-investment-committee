// Chat interface for the AI Investment Committee. Talks to the HTTP API in api.py (docs/api.md).
function App() {
  const [conversations, setConversations] = useState(loadConversations);
  const [currentId, setCurrentId] = useState(() => Date.now());
  const [turns, setTurns] = useState([]);
  const [text, setText] = useState("");
  const [horizon, setHorizon] = useState("");
  // The selected portfolio survives a reload, so the next question does not silently fall back to the demo portfolio.
  const [portfolio, setPortfolioState] = useState(() => {
    try {
      const id = localStorage.getItem(PICK_KEY) || "";
      return id === "demo" || loadMine().some((m) => m.id === id) ? id : "";     // a removed portfolio is not kept
    } catch { return ""; }
  });
  const setPortfolio = (id) => { setPortfolioState(id); try { localStorage.setItem(PICK_KEY, id || ""); } catch {} };
  const [health, setHealth] = useState(null);
  const [navOpen, setNavOpen] = useState(false);
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const [mine, setMine] = useState(loadMine);
  const [demoSaved, setDemoSaved] = useState(false);
  const [dialog, setDialog] = useState(null);   // null, "view", "add" or "sources"
  const keys = useRef({});                 // portfolio id -> the user's paper keys. In memory only: gone on reload, never saved
  const [sync, setSync] = useState(null);  // { id, at, ok, text } for the last Alpaca read
  const [holdings, setHoldings] = useState(null);
  const busy = turns.some((t) => t.status === "loading");

  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => setHealth(false));
    getPortfolio("demo").then(() => setDemoSaved(true)).catch(() => {});
  }, []);

  // Load the selected portfolio's positions, and again whenever a sync changes them.
  useEffect(() => {
    setHoldings(null);
    if (!portfolio) return undefined;
    let live = true;
    getPortfolio(portfolio).then((d) => live && setHoldings(d)).catch(() => {});
    return () => { live = false; };
  }, [portfolio, sync && sync.at]);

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

  // Mock answers use a built-in demo portfolio; a live server has one only once someone has imported it.
  const hasDemo = demoSaved || Boolean(health && health.mock);
  const portfolios = [...(hasDemo ? [{ id: "demo", label: "Demo (sample)" }] : []), ...mine];
  // The user's name for a portfolio. The server and the answers only know its private id.
  const labelOf = (id) => (id === "demo" ? "demo" : (mine.find((m) => m.id === id) || {}).label || "");

  function saved(p, k) {
    if (k) keys.current[p.id] = k;
    const list = [...mine.filter((m) => m.id !== p.id), p];
    setMine(list); rememberMine(list); setPortfolio(p.id);
    if (k) setSync({ id: p.id, at: new Date(), ok: true, text: `${p.n} positions` });
  }

  // Re-read the positions from Alpaca with the keys held in memory. Returns when the saved portfolio is up to date.
  async function refresh(id) {
    const k = keys.current[id];
    if (!k) return;
    try {
      const out = await syncPortfolio(id, k);
      setMine((list) => { const next = list.map((m) => (m.id === id ? { ...m, n: out.positions.length } : m)); rememberMine(next); return next; });
      setSync({ id, at: new Date(), ok: true, text: `${out.positions.length} positions` });
    } catch (e) {
      setSync({ id, at: new Date(), ok: false, text: e.message });
    }
  }
  useEffect(() => {
    if (!portfolio || !keys.current[portfolio]) return undefined;
    const t = setInterval(() => refresh(portfolio), 60000);
    return () => clearInterval(t);
  }, [portfolio]);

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
    if (p && keys.current[p]) await refresh(p);    // answer from the account as it is now
    if (!h) {
      const c = await clarifyQuestion(question, p);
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
  function jump(id) {
    setNavOpen(false);
    const el = document.getElementById(`turn-${id}`);
    el && el.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // A portfolio example asks about the selected portfolio, or the demo one when none is selected.
  const examples = EXAMPLES.map((e) => {
    if (!e.portfolio) return e;
    const use = portfolio && portfolio !== "demo" ? portfolio : hasDemo ? "demo" : "";
    return use && { ...e, portfolio: use, hint: e.hint.replace("demo portfolio", `${labelOf(use)} portfolio`) };
  }).filter(Boolean);

  const mode = health === null ? ["checking…", ""] : health === false ? ["API offline", "bearish"]
    : health.mock ? ["mock data", "warn"] : [health.llm ? "live + LLM" : "live data", "bullish"];
  const synced = sync && sync.id === portfolio ? sync : null;
  const time = (d) => d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const note = portfolio && keys.current[portfolio] && (
    <div className={"syncnote" + (synced && !synced.ok ? " bad" : "")} role="status">
      {synced ? (synced.ok ? `Alpaca synced ${time(synced.at)} · ${synced.text}` : `Sync failed: ${synced.text}`) : "Alpaca connected"}
      {" "}<button type="button" className="link" onClick={() => refresh(portfolio)}>Refresh now</button>
    </div>
  );
  const composer = { text, setText, horizon, setHorizon, portfolio, setPortfolio, portfolios, note, busy,
                     onAdd: () => setDialog("add"), onSend: () => send() };
  const empty = turns.length === 0;

  return (
    <div className={"shell" + (navOpen ? " nav-open" : "")}>
      <Sidebar conversations={conversations} currentId={currentId} busy={busy} canNew={turns.length > 0}
               onNew={newConversation} onOpen={openConversation} onDelete={deleteConversation}
               onPortfolios={() => { setDialog("view"); setNavOpen(false); }}
               onSources={() => { setDialog("sources"); setNavOpen(false); }} />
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
                    <span className="example-top">
                      <Avatar a={e.agent} />
                      {tickersIn(e.q).map((t) => <TickerChip key={t} t={t} />)}
                    </span>
                    <b>{e.q}</b><small>{e.hint}</small>
                  </button>
                ))}
              </div>
              {holdings && <PortfolioCard data={holdings} sync={synced} label={portfolio === "demo" ? "Demo portfolio" : labelOf(portfolio)} />}
            </div>
          ) : (
            <div className="thread">
              {turns.map((t) => (
                <Turn key={t.id} turn={t} label={labelOf(t.portfolio)} onPick={(turn, h) => run(turn.id, turn.question, h, turn.portfolio)} />
              ))}
            </div>
          )}
        </div>

        {!empty && <div className="dock"><Composer {...composer} /></div>}
      </main>
      {dialog === "sources" && <DataSourcesDialog onClose={() => setDialog(null)} />}
      {dialog && dialog !== "sources" && (
        <PortfolioDialog list={portfolios} selected={portfolio} brokers={(health && health.brokers) || []} startAdding={dialog === "add"}
                         sync={sync} onUse={setPortfolio} onSaved={saved} onClose={() => setDialog(null)} />
      )}
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
