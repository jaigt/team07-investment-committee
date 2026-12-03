// Calls to the HTTP API in api.py (docs/api.md).
const API = (new URLSearchParams(location.search).get("api") || "http://localhost:8000").replace(/\/$/, "");

const postJson = (path, body) => fetch(`${API}${path}`, {
  method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body),
});

async function askCommittee(body) {
  let res;
  try {
    res = await postJson("/ask", body);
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

// Null when the check itself fails; the caller then just answers the question.
async function clarifyQuestion(question) {
  try {
    const res = await postJson("/clarify", { question });
    return res.ok ? await res.json() : null;
  } catch {
    return null;
  }
}

// GET or POST that returns the JSON body, or throws the API's own message.
async function callApi(path, body) {
  let res;
  try {
    res = await (body ? postJson(path, body) : fetch(`${API}${path}`));
  } catch {
    throw new Error(`Could not reach the committee API at ${API}.`);
  }
  const j = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof j.detail === "string" ? j.detail : "The request was not accepted.");
  return j;
}

const fetchChart = (ticker, frame) => callApi(`/chart/${encodeURIComponent(ticker)}?frame=${frame}`);
// Portfolios (docs/api.md): a portfolio is saved on the server under a private id this browser makes up.
const getPortfolio = (id) => callApi(`/portfolio/${encodeURIComponent(id)}`);
const listBriefings = (id) => callApi(`/portfolio/${encodeURIComponent(id)}/briefings`);
const savePortfolio = (id, csv) => callApi("/portfolio", { name: id, csv });
// `keys` is { key_id, secret } for the user's own Alpaca paper account; without it the server's shared account is read.
const syncPortfolio = (id, keys) => callApi("/portfolio/sync", { name: id, provider: "alpaca", ...keys });

const fetchHealth = () => fetch(`${API}/health`).then((r) => r.json());

// WRDS (docs/api.md): your own WRDS login is held in the server's memory only, never saved.
const wrdsStatus = () => callApi("/wrds/status");
const wrdsConnect = (username, password) => callApi("/wrds/connect", { username, password });
const wrdsDisconnect = () => callApi("/wrds/disconnect", {});
const wrdsRefresh = (full) => callApi("/wrds/refresh", { full });
const setPriceSource = (source) => callApi("/settings/price-source", { source });

// Optional statistical check on the conflict vote (off by default): it gives the technical analyst less weight at a horizon where its calls did not beat chance.
const conflictCheckStatus = () => callApi("/settings/conflict-check");
const setConflictCheck = (enabled) => callApi("/settings/conflict-check", { enabled });
