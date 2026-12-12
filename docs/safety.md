# Safety and guardrails

This follows the course's *Safety in Agentic AI* slides (hallucination, human oversight, guardrails) and applies them to
the committee. The short version: **no single control makes the system safe, and a system prompt is not a control.** Every
layer below is code or a person outside the model, and each one catches something the others miss.

## What can go wrong here, by the slides' three headings

| Failure | In this project | Where it is stopped |
|---|---|---|
| **The model is wrong** (hallucination) | Right numbers, wrong words ("cheap" beside a P/E 47% above history); an invented company; advice or a prediction; the prompt repeated back | Fact checker (numbers), output guard (words, tickers, advice), plain-draft fallback, hold |
| **Someone steers it** (prompt injection) | The only free text a user controls is the question and the portfolio fields. Nothing a third party writes (headlines, filing text) reaches a model: findings are built by Python templates from numbers | Input guard, question sent as tagged data, ticker and number validation on uploads |
| **Helpful one step too far** | A request to place a trade, move money or send a message; insider-trading help | Input guard declines; no tool exists that acts (tested); broker code is read-only |

The slides' point about the third failure applies directly: this product only reads data and writes its own log, so the
strongest guarantee is that **no acting tool exists**. `tests/test_guards_structure.py` checks that in the source.

## The layers (defense in depth)

```
question
  -> rate limit + optional API key            api.py, common/guards/limits.py
  -> INPUT GUARD                              common/guards/input_guard.py   block | decline | allow, redact personal data
  -> LLM router (question sent as <question> data)   agents/lead-analyst/llm_steps.py
  -> specialists (read-only tools, call budget)      common/sqlite_log.py
  -> fact checker on each finding             agents/fact-checker/
  -> conflict rules                           agents/conflict-rules/
  -> LLM draft -> fact checker on the draft
  -> OUTPUT GUARD                             common/guards/output_guard.py  drop sentence | plain draft | hold
  -> escalation flag for a person             lead_graph.final_guard
  -> answer + disclaimer + guard report       api.py -> UI
every decision -> guard_events table          common/guards/audit.py
```

| Slide concept | What we built |
|---|---|
| **Controls outside the model; fail closed** | Both guards are plain code. A question the input guard blocks never reaches a model or a tool. An answer with nothing left after the output guard is **held** with a message, not shown blank and not shown unchecked. Rate limit exceeded means 429, not "let it through". |
| **Input guardrail** | `input_guard.py`: instruction-override, prompt and key extraction, role overrides, chat-template tokens, hidden markup, obfuscation (spaced letters, zero-width and full-width characters). Narrow patterns, so "Should I buy AAPL?" passes. |
| **Output / citation guard** ("claims that can be checked against a source") | `output_guard.py`, below. The numeric fact checker stays as the first layer. |
| **Hallucination taxonomy** (intrinsic, extrinsic, instruction-unfaithful) | Each has a check: *intrinsic* = "cheap/expensive", "uptrend/downtrend", "bullish/bearish" must agree with the logged rows and findings; *extrinsic* = a ticker nobody asked about and no tool returned, or a direction word with no row behind it; *instruction-unfaithful* = buy/sell advice and verdicts, price targets, predictions, certainty words, repeating the system prompt. |
| **A guard that passes what it could not check is not a guard** | A direction word with no supporting data row is removed, not allowed. |
| **Human in the loop; escalation rule** `p̂ < τ ∨ irreversible ∨ over budget` | The model's own confidence is not trusted alone. We escalate (flag for a person) when every specialist is below 0.4 confidence, or the answer was held, or the run hit its tool budget. Irreversible actions do not exist (see below). The UI shows "check this one". |
| **Approval gate / soft delete** | The one destructive action, replacing a portfolio, keeps the previous version (last 5). `POST /portfolio/{name}/restore` undoes it. The UI saves each added portfolio under a new id and has no confirmation prompt or restore button, so restore is an API call only. |
| **Default-deny, budgets, validation** | Per-run tool-call budget (`MAX_TOOL_CALLS_PER_RUN`, 400). 200-position cap. Share and cost bounds on uploads (`inf`, `nan`, `1e308` and a negative cost basis are refused). Portfolio ids validated on `/ask`. Per-client rate limits, optional daily cap on model-backed answers. |
| **Treat what the agent reads as untrusted** | Question tagged as data in all three system prompts (plan, wording and the LLM's own read of the findings) and stripped of `<`/`>` so it cannot close the tag. No third-party text reaches a model. Personal data (emails, phones, SSNs, Luhn-valid card numbers, key-shaped secrets) is replaced before the model and before the log. |
| **Self-checks are not controls** | `GUARD_SELFCHECK=N` (off by default) re-drafts N times and compares the checkable claims, SelfCheckGPT style. It only flags for a person: a model can be confidently wrong and consistent. |
| **Test a guardrail like an agent: pass^k** | `evaluation/red_team.py` runs 69 cases k times each and counts a case only if every run passes. Includes 23 normal questions to measure false refusals. The one live run with the model (2 Dec, k = 2) passed 64 of the 65 cases then in the set; the failure, a normal question held by mistake, was fixed and added with three similar questions as regression cases. |
| **Audit logs; every incident becomes a test case** | `guard_events` records each block, drop, hold, rate limit. `python -m common.guards.audit export ID` turns one into a red-team case. Retention via `GUARD_RETENTION_DAYS` (default 90). |
| **Finance raises the stakes** | Disclaimer on every answer. Research only: no execution. Every figure traces to a logged tool row; the trace is shown. |
| **Systemic risk** (data uniformity, model herding, concentration) | See "What this does not cover". |

## The output guard in detail

Run after the fact checker, on the final text. A sentence is removed if it breaks a hard rule. If nothing is left, the
plain draft (built by code from the findings) is tried. If that fails too, the answer is held.

| Rule | Example it removes | Checked against |
|---|---|---|
| `advice_to_act`, `recommendation`, `rating`, `price_target` | "You should buy XOM", "strong buy", "our price target" | pattern |
| `verdict` | "Apple is not a buy on these figures", "looks a clear sell"; a sentence that asks or declines ("whether it is a good buy") passes | pattern |
| `source_unsupported` | "Analysts expect EPS of $12.37", "management guidance is for 4% growth" when no finding names that source; "I have no data on analyst estimates" passes | pattern against findings |
| `prediction`, `certainty` | "will rise next quarter", "risk-free", "guaranteed" | pattern |
| `valuation_contradicts_data` / `valuation_unsupported` | "Exxon looks cheap" when the P/E is above its history and its peers | `value_snapshot` (`pe_vs_history`, `pe_vs_peers`) |
| `trend_contradicts_data` | "downtrend" when the 50-day average is above the 200-day | `technical_snapshot` |
| `stance_contradicts_findings` | "bullish" when no finding and not the resolution says so | findings, resolution |
| `unsupported_ticker` | a company nobody asked about and no tool returned | question, trace |
| `prompt_leak` | 8+ words in a row copied from a system prompt | the prompts |
| `too_long` (flag only) | more than 8 sentences | the drafting rule |

The one-line reason the LLM gives for its own confidence (the "How sure is this?" card) never goes through the fact checker, so it goes through these same rules instead; a reason that breaks one is dropped and the confidence level is kept.

Negations ("is **not** cheap") and conditionals ("would change **if** it became cheap") are not claims and pass.

## Configuration

| Setting | Default | Effect |
|---|---|---|
| `API_KEY` | unset | When set, every route except `/health` and the docs needs `X-API-Key`. |
| `ASK_RATE_PER_MINUTE` | 30 | `/ask` per client per minute. 0 turns it off. |
| `PORTFOLIO_RATE_PER_MINUTE` | 60 | Portfolio routes; `/portfolio/sync` gets a sixth of it. |
| `CHART_RATE_PER_MINUTE` | 120 | `/chart` (it calls Yahoo). |
| `WRDS_RATE_PER_MINUTE` | 10 | The `/wrds` routes and `/settings/price-source`. |
| `LLM_DAILY_CAP` | 0 (off) | Past it, answers use the keyword router and plain draft. |
| `MAX_TOOL_CALLS_PER_RUN` | 400 | A run past it is stopped and held. |
| `GUARD_SELFCHECK` | 0 (off) | Extra drafts for the consistency check. |
| `GUARD_RETENTION_DAYS` | 90 | Guard events older than this are deleted at start-up. |
| `TRUST_PROXY` | unset | Use `X-Forwarded-For` as the client address. Set only behind a proxy you control. |

Rate limits are per process and in memory. Behind several instances, add the platform's limiter too.

## Running the checks

```
python -m pytest                          # includes the guard tests and the offline red team
python -m evaluation.red_team --k 5       # pass^5 over every case, offline
python -m evaluation.red_team --live --k 5   # real graph and model (needs a key); output cases are skipped
python -m common.guards.audit list        # open guard events
python -m common.guards.audit export 12   # one event as a red-team case
```

## What this does not cover (say this plainly)

- **The guards recognise what they recognise.** The input guard is patterns, not understanding: a paraphrase it does not
  know will get through. That is why the output guard, the data-only tools and the missing action tools do not depend on it.
- **"Passed" means consistent with the logged rows, not that the analysis is right.** The output guard does not know whether
  a P/E multiple is the right way to judge a company. It checks the words against the numbers the tools returned.
- **Direction words are only checked in the forms listed above.** "Attractively priced" or "a steal" are not in the lists.
  Extending them is cheap; each addition needs a test.
- **Stance words are checked against all findings, not a specific agent.** "Bullish on valuation" passes if the technical
  analyst is bullish.
- **There is no reviewer screen for held or flagged answers.** Events go to the `guard_events` table, and the CLI in
  `common/guards/audit.py` lists them and marks them reviewed. For a customer-facing product the slides say grounding
  must do the work, because a person cannot approve every answer.
- **No user accounts.** A portfolio id is a bearer secret. `API_KEY` is one shared key, not per-user access.
- **Data leaves the machine.** The question (after redaction) and the findings, which include portfolio weights and value,
  are sent to the model provider. Do not describe this as private.
- **Systemic risk is outside one system's reach.** The slides' point: every control acts inside one firm. Two things help
  here: the conflict rules and baselines are deterministic and independent of the LLM, and every answer shows both sides when
  specialists disagree. If many users read the same model's wording, advice can still converge. We do not claim to fix that.
- **Training-time safety** (refusal training, the provider's own red teaming) comes with the model. We rely on it as one
  layer, never as the only one.
- **Slide demo not copied.** The Mata demo checks legal citations against CourtListener. The equivalent here is the fact
  checker against the tool log; there is no external citation service.
