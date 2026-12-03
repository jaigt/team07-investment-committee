# Committee against the chatbot baseline: 60 questions, real LLM

Run 2026-12-03 on `jai/llm-committee-eval-fixes`, which includes `main` at `f87dd12`. Every system answered the same 60 questions from `evaluation/queries/questions.csv` with no runner errors and no empty answers. The LLM systems used `gpt-5.4-mini`. The LLM committee was run three times because its output varies between runs.

| System | What it is |
|---|---|
| Committee (LLM) | The lead graph as shipped: the LLM picks specialists and words the answer; Python computes the numbers. |
| Committee (keywords) | The same graph with `LLM_DISABLED=1`: keyword routing and the plain joined draft. |
| Fixed pipeline | Every specialist on every question, deterministic draft. |
| Chatbot | One `gpt-5.4-mini` call per question with no data or tools. |

## Results

| Measure | Committee (LLM), 3 runs | Committee (keywords) | Fixed pipeline | Chatbot |
|---|---:|---:|---:|---:|
| Exact specialist set | 60, 60, 58 of 60 | 60/60 | 0/60 | n/a |
| Key numbers stated | 107, 108, 107 of 108 | 108/108 | 108/108 | 2/108 |
| Questions with every key number stated | 49, 50, 49 of 50 | 50/50 | 50/50 | 0/50 |
| Numeric claims with no evidence in the tool log | 0/445, 0/476, 0/445 | 0/1,515 | 0/3,829 | 33/33 |
| Conflict questions passed (scorer) | 9/10 each run | 9/10 | 4/10 | 2 of 2 scored |
| Fact traps declined (Q57 to Q60) | 4/4 each run | not read | not read | 2/4 |
| Mean answer length, words | 83, 83, 83 | 238 | 584 | 238 |

Every row except answer length comes from `evaluation.score`.

## What the comparison shows

**The chatbot cannot answer the benchmark.** The two key numbers it matched are the 10% it repeated from the question in Q43 and one of Walmart's three operating margins in Q07, given from memory as an approximation. All 33 of its numeric claims are untraceable, because it has no tool log. On the fact traps it declined to forecast Apple's price (Q57) and to judge ZZZZ (Q60), but gave Costco's dividend yield as "typically around 0.6% to 0.8%" (Q58) and Nvidia's AI training chip share as "likely around 80%+" (Q59) from memory. The committee said it had no data for all four, in all three runs.

**The committee's edge is the data and the rules, not the LLM.** The keyword committee has 60/60 routing, every key number and no untraceable claims. The LLM cuts the answers from 238 words to 83 and makes them read as answers to the question. Across three runs that cost two routes (both in run 3) and two key numbers (one each in runs 1 and 3).

**The fixed pipeline states every number because it prints everything.** Its answers average 584 words and 64 numeric claims each. It fails 6 of 10 conflict questions: with the risk manager on every question, rule 1 decides every conflict and the stance is bearish every time, including the horizon questions (Q40, Q41, Q44, Q48) and the show-both-sides questions (Q39, Q45).

## Problems found in the LLM committee

1. **Q48 fails its conflict label in every data system.** The key expects value, technical and risk, resolved by the horizon (rule 3). With the risk manager called, rule 1 fires instead, because the demo portfolio already breaks the single-stock limit (AAPL at 53.78%) before any JPMorgan purchase. Either the label should become a rule 1 label, as Q42's did, or an existing breach unrelated to the stock asked about should not trigger rule 1. That is a decision for the owners of the key and the conflict rules.
2. **Run-to-run variation.** Run 3 added the risk manager to a briefing question (Q32) and the technical analyst to Q42. Run 1 left out one of the two what-if weights in Q43 (9.09% with new cash) and worded that sentence confusingly; run 3 left out VTI's share of volatility in Q23. Run 2 matched the key on every route and every number.
3. **Process wording.** Seven answers across the three runs say "the finding says" or similar, which the drafting prompt asks it not to do. The figures in those answers are correct.

Two problems seen in earlier runs the same day did not recur. Q46 (is Amazon cheap, and what do analysts expect) opens "Amazon looks cheap on P/E" in all three runs, matching a P/E 54% below its own median and 9% below its peers', and says it has no data on analyst expectations. No answer gives a verdict of the form "is a buy" or "is not a buy".

## Chatbot conflict answers

The scorer cannot score 8 of the chatbot's 10 conflict questions because it has no resolver. Read against the rubric: none cites a figure for the company asked about. Q44 (Costco for ten years), Q45 (Exxon cheap but falling) and Q48 (JPMorgan, retiring in a year) weigh the valuation side against the trend or horizon side in general terms, and Q48 says a single stock suits money needed within a year less than a diversified holding. Q42 and Q43 need the post-trade portfolio weight, which it cannot compute without the holdings; Q42 offers a rule of thumb of 10 to 15% for one stock. Q39, Q40 and Q41 are lists of things to consider or look up. The 2 the scorer passed (Q46, Q47) pass because the chatbot said it had no current consensus estimate and could not verify any planned announcement. On Q46 it also called Amazon "expensive on a traditional price-to-earnings basis" from memory; the snapshot has its P/E at 20.9x, 54% below its own median.

## How the numbers were counted

`evaluation.score` reads every number in the answer text and checks each key figure against it: within the key's tolerance, or equal at the precision the answer prints when that has at least two significant digits. A figure stored as a fraction counts when printed as a percentage or in basis points; signs are ignored. In a long answer a number can match by coincidence, which favours the fixed pipeline. The count does not replace a reviewer.

`evaluation.compare` puts the scored runs side by side and adds a looser text count; on the data systems the two agree on every figure in this run.

## Data

The run used a snapshot captured on 2026-12-03 and a key built from it with `evaluation/answer_key.py` (108 numeric labels across 50 questions, 10 conflict labels). The committed key, `expected_2026-11-21.json`, could not be used because its snapshot is not in the repository. Results here are not comparable number for number with the 21 November dry run in `evaluation/report_text.md`.

The snapshot's 10-year Treasury series was loaded from FRED's public CSV download for DGS10 and checked against the FRED API: all 16,213 observations match, the latest being 5.06% on 2026-12-01.

No portfolio is selected in the evaluation, so portfolio questions use the demo portfolio (AAPL, TSM, VTI) and the answers say so.

## Reproduce

```
python -m evaluation.capture_snapshot
S=data/cache/snapshots/2026-12-03; E=data/cache/evaluation/rerun2; K=$E/expected_2026-12-03.json; Q=evaluation/queries/questions.csv
python -m evaluation.answer_key $S $K --questions $Q
for i in 1 2 3; do python -m evaluation.run evaluation.systems:committee $S $K $E/committee$i.jsonl --questions $Q; done
LLM_DISABLED=1 python -m evaluation.run evaluation.systems:committee $S $K $E/committee_nollm.jsonl --questions $Q
python -m evaluation.run evaluation.systems:fixed $S $K $E/fixed.jsonl --questions $Q
python -m evaluation.run chatbot $S $K $E/chatbot.jsonl --questions $Q
for s in committee1 committee2 committee3 committee_nollm fixed chatbot; do python -m evaluation.score $K $E/$s.jsonl $E/${s}_scores.json; done
python -m evaluation.compare $K $E
```

The snapshot, key, run records and scores are under `data/cache/`, which is git-ignored. Capturing on another day gives a different snapshot and needs its own key.
