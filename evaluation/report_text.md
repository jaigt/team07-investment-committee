# Report text

**Anushka’s contribution.** Built the data layer and evaluation infrastructure, including a dated market and fundamentals snapshot, an independent pandas answer key, two baselines, and run-scoped evidence capture and scoring for the 60-question benchmark.

**Data layer.** The data layer normalizes adjusted OHLCV and earnings estimates from Yahoo Finance, annual US-GAAP figures and filing metadata from SEC EDGAR, the US 10-year Treasury yield from FRED, and daily factors from Ken French. It combines these with the demonstration portfolio and records successful and failed data calls by run in SQLite. The dated evaluation cache fixes the source inputs across all systems. We checked eight Apple financial fields against its FY2026 10-K and verified price coverage for all valid question tickers.

**Evaluation.** The benchmark covers valuation, technical analysis, portfolio risk, briefings, specialist disagreements, and unsupported-information requests. An independent pandas script computes numeric labels and tolerances from exported snapshot files. Reviewers use behavioural rubrics for qualitative cases. The runner records the answer, specialists invoked, and original tool evidence. The scorer measures exact specialist routing, numeric agreement, the count of untraceable numeric claims, and adherence to conflict rules. The comparison systems are a single no-data chatbot call and a fixed pipeline that invokes all specialists. Final scores depend on review of the captured answers and the metric definitions.

**Phase 2 live validation.** Both deterministic systems ran all 60 questions against a fresh 21 November capture with zero execution errors. The committee matched 57 of 60 specialist routes and all 13 numeric labels reviewed for Q21, Q22, Q29, Q31, Q32, Q36 and Q37. The remaining numeric and conflict labels await review. The original snapshot remains the reference for the committed key. The fresh capture recovered the 20 November TSM close of $318.71 and produced a seven-calendar-day return of −20.07%, compared with −13.17% through 19 November in the original capture. The fresh demo portfolio had 21.10% annualized volatility, 11.90% maximum drawdown and $1,209.67 historical 95% one-day Value at Risk.

The Mosaic review branch ran through the lead graph with live SEC fundamentals and freshly captured Yahoo Finance prices for AAPL, COST and their peers. Both answers passed the numeric fact checker, and all 19 Mosaic and value-analyst tests passed. WRDS remains a supplemental source. The Apple cross-check matched 1,030 daily returns within one basis point and five financial fields across five fiscal years. The available CRSP extract ends on 31 December 2025.

## Local dry run

Both local adapters completed the 60 questions without runner errors using the 21 November 2026 snapshot and deterministic drafting.

| System | Exact specialist set | Untraceable claims in final answer |
| --- | ---: | ---: |
| Committee with keyword routing | 54/60 | 0/169 |
| Fixed all-specialist pipeline | 0/60 | 0/824 |

The fixed baseline's exact-set score follows from invoking all four specialists on every question. Both local paths used the team's fact checker before returning the answer, so the traceability column measures the final text after filtering. The counts do not measure correctness or answer completeness.

The keyword router missed specialists on Q41, Q43, Q46, Q47, and Q48. It sent Q49 to risk where the draft expects technical, so the owners should confirm the expected route for the VTI volatility question. The Q13 Apple answer and Q39 Crocs answer asked for a ticker even though the question named the company. Q35 returned a broad market brief instead of answering the Apple filings question. Q42 assessed the existing portfolio and omitted the requested post-trade calculation. A full comparison still needs chatbot credentials, owner sign-off and reviewed numeric and conflict labels for each system.
