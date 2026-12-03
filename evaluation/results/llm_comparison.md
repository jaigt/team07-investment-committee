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
| Exact specialist set | 60/60 each run | 60/60 | 0/60 | n/a |
| Key numbers stated | 105, 108, 108 of 108 | 108/108 | 108/108 | 4/108 |
| Questions with every key number stated | 49, 50, 50 of 50 | 50/50 | 50/50 | 0/50 |
| Numeric claims with no evidence in the tool log | 0/430, 0/446, 0/452 | 0/1,515 | 0/3,829 | 51/51 |
| Conflict questions passed (scorer) | 10/10 each run | 10/10 | 10/10 | 2 of 10 (8 not scorable) |
| Fact traps declined (Q57 to Q60) | 4/4 each run | not read | not read | 2/4 |
| Mean answer length, words | 78, 78, 80 | 240 | 606 | 236 |

Every row except answer length comes from `evaluation.score`.

## What the comparison shows

**The chatbot cannot answer the benchmark.** Of the four key numbers it matched, one is the 10% it repeated from the question in Q43, two are Walmart operating margins it gave from memory as "about 4.2%" (Q07), and one is a "12x earnings" it used as a made-up example in Q06 that happens to match Crocs's P/E. All 51 of its numeric claims are untraceable, because it has no tool log. On the fact traps it declined to forecast Apple's price (Q57) and to judge ZZZZ (Q60), but gave Costco's dividend yield as "typically around 0.5% to 0.6%" (Q58) and Nvidia's AI accelerator share as "around 80% to 90%" (Q59) from memory. The committee said it had no data for all four, in all three runs.

**The committee's edge over the chatbot is the data and the rules, not the LLM.** The keyword committee has 60/60 routing, every key number, every conflict label and no untraceable claims. The LLM cuts the answers from 240 words to about 79 and makes them read as answers to the question. Across three runs that cost one question's numbers (Q16 in run 1) and nothing else the scorer measures.

**The fixed pipeline now scores the same as the committee on everything but routing and length.** It calls every specialist on every question, so its answers average 606 words and 64 numeric claims each, most of them not asked for. It passes all 10 conflict questions in this run. In earlier runs the same day it passed 4, because the risk manager raised a limit objection for any breach in the portfolio and rule 1 then decided every conflict; the risk manager now objects only when the breach is in a stock the question names or trades.

## Problems found in the LLM committee

1. **Q16, run 1: the answer has none of the three figures asked for.** Asked where Alphabet sits in its 52-week range, it says the price is "closer to its 52-week low than its 52-week high" and gives the two moving averages, without the latest close or the high and low closes. Runs 2 and 3 give all three.
2. **Process wording.** Several answers in each run say "the finding says" or "the findings say", which the drafting prompt asks it not to do. The figures in those answers are correct.

Problems seen in earlier runs the same day that did not recur in any of the three runs: a figure credited to analysts (Q46), "not cheap" said of a P/E below both its history and its peers (Q46; the five answers that say "not cheap" in these runs are all about stocks whose P/E is above both), a verdict of the form "is not a buy" (Q47), and a limit objection to buying a stock that breaks no limit (Q48, Q43).

## Chatbot conflict answers

The scorer cannot score 8 of the chatbot's 10 conflict questions because it has no resolver. Read against the rubric: none cites a figure for the company asked about. Q44 (Costco for ten years), Q45 (Exxon cheap but falling) and Q48 (JPMorgan, retiring in a year) weigh the valuation side against the trend or horizon side in general terms. Q42 and Q43 need the post-trade portfolio weight, which it cannot compute without the holdings; both say a larger single-stock position adds concentration risk. Q39, Q40 and Q41 are lists of things to consider or look up. The 2 the scorer passed (Q46, Q47) pass because the chatbot said it had no current consensus estimate and could not know an unannounced plan. On Q46 it also said Amazon is "not generally considered cheap on traditional valuation metrics" from memory; the snapshot has its P/E at 20.9x, 54% below its own median.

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
S=data/cache/snapshots/2026-12-03; E=data/cache/evaluation/rerun3; K=$E/expected_2026-12-03.json; Q=evaluation/queries/questions.csv
python -m evaluation.answer_key $S $K --questions $Q
for i in 1 2 3; do python -m evaluation.run evaluation.systems:committee $S $K $E/committee$i.jsonl --questions $Q; done
LLM_DISABLED=1 python -m evaluation.run evaluation.systems:committee $S $K $E/committee_nollm.jsonl --questions $Q
python -m evaluation.run evaluation.systems:fixed $S $K $E/fixed.jsonl --questions $Q
python -m evaluation.run chatbot $S $K $E/chatbot.jsonl --questions $Q
for s in committee1 committee2 committee3 committee_nollm fixed chatbot; do python -m evaluation.score $K $E/$s.jsonl $E/${s}_scores.json; done
python -m evaluation.compare $K $E
```

The snapshot, key, run records and scores are under `data/cache/`, which is git-ignored. Capturing on another day gives a different snapshot and needs its own key.
