# Report text

**Anushka’s contribution.** Built the data layer and evaluation infrastructure, including a dated market and fundamentals snapshot, an independent pandas answer key, two baselines, and run-scoped evidence capture and scoring for the 60-question benchmark.

**Data layer.** The data layer normalizes adjusted OHLCV and earnings estimates from Yahoo Finance, annual US-GAAP figures and filing metadata from SEC EDGAR, the US 10-year Treasury yield from FRED, and daily factors from Ken French. It combines these with the demonstration portfolio and records successful and failed data calls by run in SQLite. The dated evaluation cache fixes the source inputs across all systems. We checked eight Apple financial fields against its FY2026 10-K and verified price coverage for all valid question tickers.

**Evaluation.** The benchmark covers valuation, technical analysis, portfolio risk, briefings, specialist disagreements, and unsupported-information requests. An independent pandas script computes numeric labels and tolerances from exported snapshot files. Reviewers use behavioural rubrics for qualitative cases. The runner records the answer, specialists invoked, and original tool evidence. The scorer measures exact specialist routing, numeric agreement, the count of untraceable numeric claims, and adherence to conflict rules. The comparison systems are a single no-data chatbot call and a fixed pipeline that invokes all specialists. Final scores depend on review of the captured answers and the metric definitions.

## Local dry run

Both local adapters completed the 60 questions without runner errors using the 21 November 2026 snapshot and deterministic drafting.

| System | Exact specialist set | Untraceable claims in final answer |
| --- | ---: | ---: |
| Committee with keyword routing | 54/60 | 0/169 |
| Fixed all-specialist pipeline | 0/60 | 0/824 |

The fixed baseline's exact-set score follows from invoking all four specialists on every question. Both local paths used the team's fact checker before returning the answer, so the traceability column measures the final text after filtering. The counts do not measure correctness or answer completeness.

The keyword router missed specialists on Q41, Q43, Q46, Q47, and Q48. It sent Q49 to risk where the draft expects technical, so the owners should confirm the expected route for the VTI volatility question. The Q13 Apple answer and Q39 Crocs answer asked for a ticker even though the question named the company. Q35 returned a broad market brief instead of answering the Apple filings question. Q42 assessed the existing portfolio and omitted the requested post-trade calculation. A full comparison still needs chatbot credentials, owner sign-off and reviewed numeric and conflict labels for each system.
