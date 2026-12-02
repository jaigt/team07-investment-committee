# Demo video script (about 3 minutes)

Run mock mode for a safe take, or live data for a real one:

```bash
COMMITTEE_MOCK=1 .venv/bin/uvicorn --factory api:create_app --port 8001
python3 -m http.server 5173 --directory frontend      # open http://localhost:5173/?api=http://localhost:8001
```

| Time | Show | Say |
|---|---|---|
| 0:00 | The empty chat with the four specialists | "Four AI specialists look at a stock. When they disagree, fixed rules decide what you hear, and every number is traced to a data source." |
| 0:20 | Type "Should I buy AAPL?" | "A trader would ask one thing first: over what time frame? So does the committee." |
| 0:35 | Click **Long** | "Long means the analysts read the weekly chart, not the daily one." |
| 0:50 | The answer card | "One plain answer, and which analysts it came from." |
| 1:10 | The verdict card | "Value says bearish, technical says bullish. Rule 3 weighs them by horizon. This is not an average. The percentages are signal strength, how strongly each analyst leans, not the chance it is right." |
| 1:35 | The technical analyst card and the price chart (live data) | "The technical analyst leads with the numbers: trend, volatility, the deepest fall, a typical monthly range. Chart patterns and the level to watch come last, and it says what would change its mind." |
| 2:00 | Click an evidence chip, then open the tool trace | "Every number in the answer is a row in this log. The fact checker removes any sentence it cannot trace." |
| 2:30 | Ask "How risky is my portfolio?" | "A question that needs no time frame goes straight through." |
| 2:45 | Close | "We tested it on ten years of real prices. The volatility read held up: the typical monthly range captured about two thirds of months, as it should. The trend call does not predict returns, so it describes the trend and never forecasts. We report that either way." |

Live data is needed for the price chart. Mock mode returns canned answers and no chart.
