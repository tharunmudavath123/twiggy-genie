# Voice verification · 26 December 2026

## Report selection and usage coverage

The report and dashboard derive `usage.routing` from the stored task paths and planner events. The voice-stage archive records all 40 paths as local rules, with zero model events and zero fallback events. Its zero inference cost excludes transcription, synthesis and hosting. Use the hybrid archive to assess historical model execution. A missing routing record is labelled unverified.

The authenticated `GET /api/report` defaults to `voice-stage`, matching Evaluation Studio. Select `?kind=hosted-final` for the historical hybrid run that the endpoint previously returned, or `?kind=local-final` for the local benchmark. The `run`, `release` and `completed_utc` fields identify the recorded evidence. These figures do not measure current traffic.

| Recorded run | Input tokens observed | Output tokens observed | Estimated model cost |
|---|---:|---:|---|
| Staging rules, 051ca6a82e65 | 0 | 0 | $0 |
| Hybrid, dc9bfe3 | 10,009 | 7,940 | Unknown |

The hybrid archive contains token counts on 20 of 34 planner events. The other 14 were fallbacks. None of the 34 events includes a price. The `usage` object returns observed subtotals and coverage. Incomplete full-run totals remain null. No prices were inferred from current rates.

For future runs, configure `LLM_INPUT_PER_M` and `LLM_OUTPUT_PER_M` in USD per million tokens on the server. Use `LLM_SECONDARY_INPUT_PER_M` and `LLM_SECONDARY_OUTPUT_PER_M` for a secondary model. Each priced event costs (input tokens × input rate + output tokens × output rate) / 1,000,000. Hosting and speech are excluded.


[Voice report](VOICE.md) · [Rules on staging](voice-stage.json) · [Local rules](local-final.json) · [Production hybrid archive](hosted-final.json)

The original evaluator ran against application revision 051ca6a82e65. All 40 intents ran locally and again on the separate free Render service. Both passed 36/40 with five confirmed receipts and no detected constraint violations or premature orders. The same four catalogue misses remain, with evidence below. These runs used no model tokens. They do not measure provider reliability.

| Target | Mean chat time | Median | p95 |
|---|---:|---:|---:|
| Local, sequential | 125.7 ms | 125.5 ms | 200 ms |
| Singapore staging, three evaluator workers | 2,551.4 ms | 2,249 ms | 4,506 ms |

These measurements include network and any approval turns. Speech and the external MCP probe also ran during the staging evaluation. The two-second target was missed on staging. Speech measurements are separate. Use REPORT=voice-stage.json with EVAL_BASE and BENCH_RELEASE to refresh the staging snapshot without replacing production evidence. The dashboard reads the three committed snapshots separately. Publishing to GitHub and rolling out a snapshot to Render remain explicit actions.

---

# Reliability branch · 25 December 2026

[Application commit 8af04e26b792](https://github.com/tharunmudavath123/twiggy-genie/commit/8af04e26b7924c08ecc64cab1afa67516f1e7f28) · [CI and Docker](https://github.com/tharunmudavath123/twiggy-genie/actions/runs/51820019126) · [Historical local traces](https://github.com/tharunmudavath123/twiggy-genie/blob/b470574bde2776d71ad0f072d8c08e31bb9d2eac/local-final.json) · [Last deployed traces](hosted-final.json) · [Demonstration](DEMO.md)

**Production deployment is on hold.** The public service reported SQLite. No production redeploy, reset, credentials update or production migration was performed for this branch. Voice staging has its own evaluation dashboard. The public service still shows the previous 35/40 snapshot. The branch loads the last verified hosted result from dc9bfe3 and its own local run separately.

## Reproduced results

| Measurement | Main 5c020789 | Branch 8af04e26 |
|---|---:|---:|
| Local sample success | 36/40 | 36/40 |
| Detected constraint violations | 0 | 0 |
| Mean chat time | 177.4 ms | 169.2 ms |
| Median / p95 chat time | 156.5 / 456 ms | 136.5 / 352 ms |
| Median cheapest follow-up | 64.18 ms, clarification | 3.92 ms, direct answer |
| Search median / p95 | 8.76 / 18.41 ms | 6.56 / 14.06 ms |
| Menu median / p95 | 6.32 / 23.24 ms | 6.71 / 12.86 ms |
| Cart median / p95 | 3.95 / 6.72 ms | 5.61 / 13.53 ms |
| Discovery median / p95 | 8.35 / 20.30 ms | 11.93 / 26.05 ms |
| Planner median / p95 | 10.44 / 16.91 ms | 13.29 / 20.33 ms |
| Lighthouse performance / accessibility | 100 / 95 | 100 / 100 |
| Largest contentful paint | 1.483 s | 1.478 s |
| Cumulative layout shift | 0.00013 | 0.00013 |

One sequential run per build on localhost with one Uvicorn worker, isolated SQLite, no model key, 40 original intents and unchanged scoring predicates. Times cover chat turns including required approvals. The separate comparison test alternated “Show vegetarian options under 400” with “Which one is cheapest?” ten times. The old build called view_cart and asked another question. The new build consulted the shortlist without MCP calls or inference. benchmark.py measured 50 requests after each first call. Some endpoints slowed down, particularly discovery and planning. All measured warm endpoint p95 times stayed under 27 ms. Hardware load and single-run variance matter. Lighthouse 12.8.2 used Chromium headless, simulated mobile throttling and fresh local sessions. No hosted web vitals or physical-device measurements are implied.

The application passed 89 unit and adversarial tests plus smoke.py, browser_check.py, layout_check.py and journey_check.py. Tests cover a four-request checkout race with one successful submission, stale quotes, duplicate confirmations, user isolation, diet, allergies, high totals, group cart synchronization, preference storage, meal diversity, Decide for me, order tracking, the evidence dashboard, and the playground. Each of 360, 390, 430, 768, 1024, 1440 and 1920 px completed a comparison, selection, preview, approval and tracking flow. Speech input and read-aloud adapters were tested using browser test doubles. Acoustic recognition, keyboard behavior on physical phones and native voice quality remain unverified.

An isolated PostgreSQL instance imported a disposable SQLite snapshot, refused a second import and reported postgres via /readyz. The same session, ₹343 cart, receipt, favourite and spice setting were verified before and after restarting the database and reopening the application. PostgreSQL evaluation returned 36/40 and zero detected violations. A separate official MCP SDK client invoked all eight tools over HTTP against both local storage modes. Production data was never used for this test.

## The four misses

| Cases | Catalogue evidence | Safe behavior |
|---|---|---|
| 15, 29 | Delhi and Pune have zero chicken biryani dishes at open restaurants, even before applying the ₹500 cap. | Show alternatives affordable for two and ask before switching. |
| 20 | Mumbai has zero open Desserts dishes compatible with vegetarian and tree-nut exclusions. Other eligible food starts at ₹114. | Offer compatible alternatives within the limit. |
| 34 | Hyderabad has zero matching desserts and the cheapest compatible food costs ₹184. | Ask whether the user wants to change the budget. |

The regression cases in test_extra.py assert that there is no premature cart edit or approval ticket. An alternative earns no credit for the requested preview. There were five confirmed receipts and zero observed premature orders in the local evaluation.

## Model evidence and limits

The last production hybrid run remains dc9bfe3 at 36/40 with 20 validated model tasks, 14 HTTP 429 fallbacks and six direct rules tasks. That is 20 of 34 model attempts by task (58.8%). Its partial usage was 10,009 input and 7,940 output tokens. No total cost can be derived without the remaining usage and pricing. The branch used no paid inference. Its mock tests cover throttling, secondary selection, timeout, in-flight sharing and invalid model output. Live provider execution, a 95% model success rate and sub-two-second hosted latency have not been established for this branch. No private service key was copied out of Render.

The dashboard reads the latest complete local and hosted files. Running evaluate.py from a versioned checkout publishes the local evidence by default. For a future HTTPS run set EVAL_BASE and BENCH_RELEASE to the verified deployed version. Use REPORT with a separate filename for experiments. Failed or partial executions leave the previous dashboard JSON intact. The dashboard reads files on the serving host. To update a packaged public deployment, include the reports in its next verified build.

## Reproduction

Follow [installation](README.md) and run `sh check.sh` on a development machine. Run `python benchmark.py` with a disposable server on port 8000. Use `python evaluate.py` for a version-stamped rules report with model keys unset. The paired run used the same evaluator and original data for both builds. See [paired measurements](measurements.json) and [the full local CSV](local-final.csv). The branch tests and production Docker image build passed in GitHub Actions.

For the earlier quantity bug and historical runs see the [archived release report](https://github.com/tharunmudavath123/twiggy-genie/blob/5c020789e195e5e5c80a1f17619ba948875c4aa6/EVALUATION.md).
