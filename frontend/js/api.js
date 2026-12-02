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
  const res = await (body ? postJson(path, body) : fetch(`${API}${path}`));
  const j = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof j.detail === "string" ? j.detail : "The request was not accepted.");
  return j;
}

const fetchChart = (ticker, frame) => callApi(`/chart/${encodeURIComponent(ticker)}?frame=${frame}`);
const listPortfolios = () => callApi("/portfolios");
const getPortfolio = (name) => callApi(`/portfolios/${encodeURIComponent(name)}`);
const listBriefings = (name) => callApi(`/portfolios/${encodeURIComponent(name)}/briefings`);
const uploadPortfolio = (name, csv) => callApi("/portfolios", { name, csv });

const fetchHealth = () => fetch(`${API}/health`).then((r) => r.json());
