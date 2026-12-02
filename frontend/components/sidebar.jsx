function Sidebar({ conversations, currentId, busy, canNew, onNew, onOpen, onDelete, onPortfolios, onSources }) {
  return (
    <aside className="sidebar" aria-label="Conversations">
      <div className="brand">
        <BrandMark />
        <div><b>Investment Committee</b><small>Four specialists, fixed rules</small></div>
      </div>

      <button type="button" className="new" onClick={onNew} disabled={busy || !canNew}>
        <Icon name="plus" />New conversation
      </button>
      <button type="button" className="nav" onClick={onPortfolios}><Icon name="folder" />Portfolios</button>
      <button type="button" className="nav" onClick={onSources}><Icon name="database" />Data sources</button>

      <div className="side-scroll">
        <h3>Recent</h3>
        {conversations.length === 0 && <p className="side-empty">Your conversations appear here.</p>}
        <ul className="history">
          {conversations.map((c) => (
            <li key={c.id} className={c.id === currentId ? "current" : ""}>
              <button type="button" className="open" disabled={busy} onClick={() => onOpen(c)} title={c.title}><span>{c.title}</span></button>
              <button type="button" className="del" disabled={busy} aria-label={`Delete conversation: ${c.title}`} onClick={() => onDelete(c.id)}>
                <Icon name="close" size={14} />
              </button>
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}
