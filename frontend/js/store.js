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
