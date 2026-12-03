// Past conversations, kept in this browser only (localStorage). Newest first.
const STORE_KEY = "ic-conversations";
const MAX_CONVERSATIONS = 30;

function loadConversations() {
  try {
    const list = JSON.parse(localStorage.getItem(STORE_KEY));
    return Array.isArray(list) ? list : [];
  } catch {
    return [];
  }
}

// Answers carry their whole tool trace, so the store can fill up: drop the oldest until it fits.
function saveConversations(list) {
  let keep = list.slice(0, MAX_CONVERSATIONS);
  while (true) {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(keep)); return keep; } catch {}
    if (keep.length === 0) return keep;
    keep = keep.slice(0, -1);
  }
}

// The ids and names of this browser's portfolios: [{ id, label, n }]. There are no accounts, so the server never
// lists portfolios, and anyone who knows an id can read that portfolio.
const MINE_KEY = "committee.portfolios";
const PICK_KEY = "committee.selected";      // the portfolio picked next to the question box
function loadMine() { try { return JSON.parse(localStorage.getItem(MINE_KEY)) || []; } catch { return []; } }
function rememberMine(list) { try { localStorage.setItem(MINE_KEY, JSON.stringify(list)); } catch {} }
const newPortfolioId = () => "p-" + Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
