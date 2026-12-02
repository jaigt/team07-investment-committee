# Chat interface

A React page over the committee API (`api.py`, see `docs/api.md`). It shows the checked answer, one card per
specialist (stance, confidence, what would change the view), the conflict rule that applied, any sentences the
fact checker removed, and the tool-log rows behind every number. Clicking an evidence id such as `#2` opens the
trace and highlights that row.

There is no build step. `index.html` loads React and Babel from cdnjs (pinned versions), so the browser needs
internet access. If Node is installed later, this can move to Vite without changing `app.jsx` much.

## Your portfolio

The Portfolio menu has `+ Add my portfolio…`: upload or paste a CSV, or paste your own Alpaca paper-trading keys to read positions from your account (the server uses them once and does not store them). While the page stays open it re-reads your positions every minute and just before each question; the keys are held in browser memory only and are gone when you reload, so you paste them again after a reload. See the Portfolios section of `docs/api.md` for what is stored and who can read it.

## Run it (two terminals, from the repo root)

```
# 1. the API (mock data, no keys needed). Drop COMMITTEE_MOCK=1 for live data.
COMMITTEE_MOCK=1 .venv/bin/uvicorn --factory api:create_app --reload

# 2. the page. Port 5173 is already in the API's allowed origins.
python3 -m http.server 5173 --directory frontend
```

Open http://localhost:5173. The pill at the top right shows whether the API is up and in which mode.
To point at an API elsewhere: `http://localhost:5173/?api=http://host:8000` (the API must allow that origin
through `CORS_ORIGINS`).

For a live demo, run the API without `COMMITTEE_MOCK` and with `OPENAI_API_KEY` and `FRED_API_KEY` in `.env`, and
check that answers show "routed by llm". For the `demo` portfolio on a live server, import it first (see
`docs/api.md`).
