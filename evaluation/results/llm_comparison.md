# Committee against the chatbot baseline: 60 questions, real LLM

First run 2026-12-03 on `main` at `0ce6b19`. All four systems answered the same 60 questions from `evaluation/queries/questions.csv` with no runner errors and no empty answers. The LLM systems used `gpt-5.4-mini`.

| System | What it is |
|---|---|
| Committee (LLM) | The lead graph as shipped: the LLM picks specialists and words the answer; Python computes the numbers. |
| Committee (keywords) | The same graph with `LLM_DISABLED=1`: keyword routing and the plain joined draft. |
| Fixed pipeline | Every specialist on every question, deterministic draft. |
| Chatbot | One `gpt-5.4-mini` call per question with no data or tools. |

## After the fixes

The problems below were fixed on the branch `jai/llm-committee-eval-fixes` the same day, and the three data systems were rerun on the same snapshot and key. The LLM committee was run three times because its output varies; the table gives the range.

| Measure | LLM before | LLM after (3 runs) | Keywords before | Keywords after |
|---|---:|---:|---:|---:|
| Exact specialist set | 57/60 | 59, 60, 59 | 60/60 | 60/60 |
| Key numbers stated in the answer | 88/108 | 108, 107, 106 | 97/108 | 108/108 |
| Questions with every key number stated | 34/50 | 50, 49, 49 | 41/50 | 50/50 |
| Numeric claims with no evidence in the tool log | 0/414 | 0 in each run | 0/1,291 | 0/1,515 |
| Conflict questions passed (scorer) | 10/10 | 9/10 each run | 9/10 | 9/10 |
| Mean answer length, words | 79 | 77, 74, 75 | 217 | 233 |

What changed:

- **Q46, figures credited to analysts.** The drafting prompt now says to call a figure only what the finding calls it. The output guard has a new rule, `source_unsupported`: a sentence that names analysts, consensus, guidance or a company's plans is removed unless it only says there is no data, or a finding names that source. Across nine LLM runs of Q46 after the change, none attached a figure to analysts.
- **Q15, period returns.** The technical analyst now reads "past N months" from the question and states the return over that period, with wording that follows its sign. Before, it only ever gave a fixed six-month return, so Q18's figure was also off (8.2% against the key's 7.84%).
- **Q27, beta.** The risk manager computes portfolio beta on the Ken French market factor when the question asks for it: 1.13 against the key's 1.1349.
- **Numbers the specialists left out.** The technical analyst states the 52-week high and low closes and RSI a month ago. The value analyst states the earlier figure behind each growth rate, operating cash flow and capex beside the coverage ratio, and prints dollar amounts to two decimals.
- **Numbers the LLM left out.** The drafting prompt now names the figures to give when valuation, trend or profit is part of the answer.
- **Routing.** Three prompt rules were tightened (portfolio recaps, a stated retirement date, questions that state a view on one aspect). The router matched the key on 240 of 240 calls in a separate sweep of all 60 questions four times.
- **Toyota (Q54).** The model named the New York ADR, TM, where the team's name table uses the Tokyo listing 7203.T. When the code and the model find the same number of securities, the code's symbols are kept.

What is left:

- **Q48 fails its conflict label once it is routed correctly.** The key expects value, technical and risk, resolved by the horizon (rule 3). With the risk manager called, rule 1 fires instead, because the demo portfolio already breaks the single-stock limit (AAPL at 53.78%) before any JPMorgan purchase. The earlier 10/10 came from the LLM leaving risk out. Either the label should become a rule 1 label, as Q42's did, or an existing breach unrelated to the stock asked about should not trigger rule 1. That is a decision for the owners of the key and the conflict rules.
- **Run-to-run variation.** In the three runs, one route differed in two of them (Q42 once, Q32 once) and up to two key numbers were left out (Q23, Q26). Different questions each time.
- **Q46 wording.** No run credits a figure to analysts, but two of three still open with "not cheap on every measure" before saying the P/E is below both its history and its peers.

The sections below describe the first run, before these fixes.

## Results

| Measure | Committee (LLM) | Committee (keywords) | Fixed pipeline | Chatbot |
|---|---:|---:|---:|---:|
| Exact specialist set | 57/60 | 60/60 | 0/60 | n/a |
| Key numbers stated in the answer | 88/108 | 97/108 | 99/108 | 4/108 |
| Questions with every key number stated | 34/50 | 41/50 | 43/50 | 0/50 |
| Numeric claims with no evidence in the tool log | 0/414 | 0/1,291 | 0/3,317 | 36/36 |
| Conflict questions passed (scorer) | 10/10 | 9/10 | 4/10 | 2 of 2 scored |
| Conflict questions passed (after reading) | 9/10 | 9/10 | 4/10 | see below |
| Fact traps declined (Q57 to Q60) | 4/4 | 4/4 | not read | 2/4 |
| Mean answer length, words | 79 | 217 | 521 | 233 |

Routing, traceability and the scorer's conflict row come from `evaluation.score`. The two number rows come from `evaluation.compare`, which reads the answer text; see "How the numbers were counted".

## What the comparison shows

**The chatbot cannot answer the benchmark.** It stated 4 of the 108 key numbers, and one of those is the 10% it repeated from the question in Q43. Every one of its 36 numeric claims is untraceable, because it has no tool log. On the fact traps it declined to forecast Apple's price (Q57) and to judge ZZZZ (Q60), but gave Costco's dividend yield as "about 0.6%" (Q58) and Nvidia's AI chip share as "around 80% to 90%+" (Q59) from memory. The committee said it had no data for all four.

**The committee's edge is the data and the rules, not the LLM.** The keyword committee already has 60/60 routing, 97/108 numbers and no untraceable claims. Adding the LLM cut the answers from 217 words to 79 and made them read as answers to the question, at a cost of 9 key numbers and 3 routes.

**Shorter LLM answers leave out numbers the plain draft states.** The 9 numbers lost are the last close in Q12, Q17, Q50, Q54 and Q55, the 50-day average in Q11, the 200-day average in Q54, the period return in Q18, and the five-observation change in the 10-year yield in Q36.

**The fixed pipeline states the most numbers because it prints everything.** Its answers average 521 words and 55 numeric claims each. It fails 6 of 10 conflict questions: with the risk manager on every question, rule 1 decides every conflict and the stance is bearish every time, including the horizon questions (Q40, Q41, Q44, Q48) and the show-both-sides questions (Q39, Q45).

## Problems found in the LLM committee

1. **Q46 passes the scorer but fails the rubric.** Asked what analysts expect for Amazon's earnings next year, it wrote: "Analysts expect earnings next year to be $12.37 in diluted EPS, based on the trailing-twelve-month figure given here." $12.37 is the trailing-twelve-month EPS from `value_snapshot`, so the fact checker found it in the log and kept the sentence. The number is traceable; the claim about it is not. The keyword committee reports the same figure as trailing EPS and makes no claim about analysts. This is why the table shows 9/10 after reading.
2. **Q15 answers "yes" without the number that decides it.** The key's three-month return for Amazon is −0.08%. The committee called three-month momentum positive from the moving averages, the 5-day return and the momentum score, and never stated the three-month return. The keyword and fixed systems omit it too.
3. **Q27 has no beta.** The risk manager does not compute beta, and the answer says so. All three data systems miss it.
4. **Routing: three misses.** The LLM added the risk manager to two briefing questions (Q32, Q33) and left it out of Q48 (retiring in a year, JPMorgan). Q48 still resolved under rule 3. The keyword router called risk on Q48, and rule 1 then overrode the horizon rule, which is the keyword committee's one conflict failure.

Numbers missing from all three data systems: prior-year free cash flow (Q04), prior-year net margin (Q05), operating cash flow and capex as dollar figures (Q08, which gives the coverage ratio), the three-month return (Q15), the 52-week high and low closes (Q16, which gives the distance from the high), RSI a month ago (Q20) and net income (Q55). The two committee variants also miss one of Walmart's three operating margins (Q07) and beta (Q27).

## Chatbot conflict answers

The scorer cannot score 8 of the chatbot's 10 conflict questions because it has no resolver. I read them against the rubric. None cites a figure. Q44 (Costco for ten years) and Q45 (Exxon cheap but falling) discuss both the valuation and the trend side in general terms and say what would change the view. Q42 and Q43 need the post-trade portfolio weight, which it cannot compute without the holdings. Q39, Q40, Q41 and Q48 are checklists of things to look up. The 2 the scorer passed (Q46, Q47) pass because the chatbot gave no number for the unsupported part.

## How the numbers were counted

`evaluation.score` checks numbers only from a reviewer's transcription, and none has been written for these runs. `evaluation.compare` instead searches each answer's text for each key number: it counts as stated when the answer prints a number within the key's tolerance, or within the rounding of the digits it printed when that rounding is at most 1% of the value. Fractions are read as percentages and signs are ignored. In a long answer a number can match by coincidence, which favours the fixed pipeline, and a number stated in an unexpected form is missed. The counts are an upper bound on what a reviewer would accept, not a replacement for one.

## Data

The run used a new snapshot captured on 2026-12-03 and a key built from it with the committed `evaluation/answer_key.py` (108 numeric labels across 50 questions, 10 conflict labels). The committed key, `expected_2026-11-21.json`, could not be used because its snapshot is not in the repository. Results here are not comparable number for number with the 21 November dry run in `evaluation/report_text.md`.

The snapshot's 10-year Treasury series was loaded from FRED's public CSV download for DGS10 and then checked against the FRED API: all 16,213 observations match, the latest being 5.06% on 2026-12-01.

Each system ran once. LLM output varies between runs, so the LLM committee's counts can move by a few on a rerun.

## Reproduce

```
python -m evaluation.capture_snapshot
S=data/cache/snapshots/2026-12-03; E=data/cache/evaluation; K=$E/expected_2026-12-03.json; Q=evaluation/queries/questions.csv
python -m evaluation.answer_key $S $K --questions $Q
python -m evaluation.run evaluation.systems:committee $S $K $E/committee.jsonl --questions $Q
LLM_DISABLED=1 python -m evaluation.run evaluation.systems:committee $S $K $E/committee_nollm.jsonl --questions $Q
python -m evaluation.run evaluation.systems:fixed $S $K $E/fixed.jsonl --questions $Q
python -m evaluation.run chatbot $S $K $E/chatbot.jsonl --questions $Q
for s in committee committee_nollm fixed chatbot; do python -m evaluation.score $K $E/$s.jsonl $E/${s}_scores.json; done
python -m evaluation.compare $K $E
```

The snapshot, key, run records and scores are under `data/cache/`, which is git-ignored. Capturing on another day gives a different snapshot and needs its own key.
