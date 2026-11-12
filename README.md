# team07-investment-committee

Project scaffolding for a multi-agent AI investment committee.

## Scope (initial)
- Lead analyst orchestrates specialist agents.
- Specialist agents: value, technical, risk, market briefer, fact checker.
- Baseline evaluation target: 60 total queries, including 10 deliberate conflicts.

## Scaffolded structure
```
agents/
  lead-analyst/
  value/
  technical/
  risk/
  market-briefer/
  fact-checker/
evaluation/
  queries/
  conflicts/
```

All folders are intentionally empty placeholders so the team can define implementation details.

## Quick start (mock data, no API keys needed)
```
python3 demo.py                 # briefer -> draft -> fact checker, stdlib only
pip install pytest && python3 -m pytest tests
```
