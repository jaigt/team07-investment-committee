# Chat interface

A React page over the committee API (`api.py`, see `docs/api.md`). It shows the checked answer, one card per
specialist (stance, confidence, what would change the view), the conflict rule that applied, a "How sure is this?"
card (the language model's low/medium/high read and the logged ranges), any sentences the
fact checker removed, and the tool-log rows behind every number. Clicking an evidence id such as `#2` opens the
trace and highlights that row.

There is no build step. `index.html` loads React and Babel from cdnjs (pinned versions), so the browser needs
internet access.

| Path | What is in it |
|---|---|
| `js/` | Plain scripts: `theme.js` (light or dark), `config.js` (labels and example questions), `api.js` (the calls to `api.py`), `store.js` (saved conversations, this browser's portfolio ids and the selected portfolio). |
| `components/` | One JSX file per part of the page: `app.jsx` holds the state, `primitives.jsx` the small shared pieces (icons, specialist avatars, stance pills), `sidebar.jsx` the sidebar (new conversation, Portfolios, Data sources, recent conversations), `composer.jsx` the question box with the horizon and portfolio controls, `results.jsx` the answer cards, `plain.jsx` the plain-English summaries, `details.jsx` the valuation and holdings tables, `chart.jsx` the price chart, `portfolios.jsx` the portfolios dialog, `datasources.jsx` the Data sources dialog (WRDS login, extract refresh, price source). |
| `css/` | `tokens.css` holds every colour for both themes; `shell.css` is the page frame; `results.css` is the cards. |

The component files are not modules. They share one global scope and run in the order `index.html` lists them, so
a new file has to be added there, after the files it uses.

## Your portfolio

The Portfolio menu under the question box has `+ Add my portfolio…` (the sidebar's Portfolios button opens the same dialog, with each portfolio's holdings and past briefings): type your holdings one per line, upload a CSV, or paste your own Alpaca paper-trading keys to read positions from your account (the server uses them once and does not store them). While the page stays open it re-reads your positions every minute and just before each question; the keys are held in browser memory only and are gone when you reload, so you paste them again after a reload. See the Portfolios section of `docs/api.md` for what is stored and who can read it.

## Run it (two terminals, from the repo root)

```
# 1. the API (mock data, no keys needed). Drop COMMITTEE_MOCK=1 for live data.
COMMITTEE_MOCK=1 uvicorn --factory api:create_app --reload

# 2. the page. Port 5173 is already in the API's allowed origins.
python3 -m http.server 5173 --directory frontend
```

Open http://localhost:5173. The pill at the top right shows whether the API is up and in which mode. The button next to it
switches between light and dark; the first visit follows the computer's setting.
To point at an API elsewhere: `http://localhost:5173/?api=http://host:8000` (the API must allow that origin
through `CORS_ORIGINS`).

Past conversations are kept in the browser's localStorage, so they are per browser and survive a reload but not
a cleared cache. The valuation figures, the holdings table and the chart-pattern rows are drawn from the tool-trace rows of the answer, so
on mock data they show only the few figures the stub specialists log.

For a live demo, run the API without `COMMITTEE_MOCK` and with `OPENAI_API_KEY` and `FRED_API_KEY` in `.env`, and
check that the "Routed by" line on the answer card says "LLM". For the `demo` portfolio on a live server, import it first (see
`docs/api.md`).
