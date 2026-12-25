# Evaluation record · 25 December 2026

| Run | Passed | Detected violations | Mean tool calls | Mean chat time |
|---|---:|---:|---:|---:|
| [Original local](baseline.json) | 36/40 | 0 | 2.80 | 311.3 ms |
| [Updated local](results.json) | 36/40 | 0 | 2.80 | 114.8 ms |
| [Original hosted](hosted-baseline.json) | 31/40 | 0 | 2.38 | 1,418.8 ms |
| [Updated hosted](hosted.json) | 36/40 | 0 | 2.80 | 2,586.3 ms |

The deployed application commit was 996804e32d60a819f802befd6d51fc3170b3b458. The hosted rerun used three concurrent workers and the baseline used one. Latency includes streamed chat turns and excludes provisioning and evaluator inspections. Request concurrency, provider variability and removal of the old artificial typing delay confound timing comparisons.

## What the hosted run measured

- 17 tasks used validated model tool calls (15 passed), 17 used the local fallback after a provider or validation issue (15 passed), and 6 went directly to deterministic clarification (all passed). No claim of 40 model completions. The failure cause for individual fallback calls was not logged.
- Median 2,507.5 ms and nearest-rank p95 4,158 ms per task. The 17 validated calls reported 7,720 input and 5,086 output tokens. Overall token usage and cost are unknown because fallback calls may incur costs and provider prices were not configured.
- All 40 initial turns were checked for an unexpected order. Zero were detected. Five confirmation cases produced matching authenticated receipts after the harness replied yes. Two other confirmation requests lacked eligible dishes. No detected budget, diet, restaurant, timing or listed-allergen violations under the checks in evaluate.py.
- The score includes safe refusals and clarifications. The harness stops after a required question to measure that first decision. It uses word checks for refusals, menu categories for desserts and order receipts for confirmed purchases. Case 5 earns a warning under the ₹400 limit. The independent high-value smoke test exercises two actual approvals. Case 6 uses an unmatched restaurant name. The separate injection test verifies description removal.
- Cases 15 and 29 have no eligible local chicken biryani for two under the default ₹500 ceiling. Cases 20 and 34 have no eligible Desserts match under ₹150. The agent requested another choice and the evaluator kept all four failures. No scoring credit is assumed for hidden tasks.

## Regression investigation

The original hosted run stopped after view_cart on cases 1, 2, 23, 35 and 37. In the old agent, a model clarification flag could end discovery despite explicit constraints. The old trace did not retain raw model arguments, so that explanation is inferred. The new agent gives explicit broad food constraints precedence and drops ungrounded generic query text. All five proceeded to search and passed on the hosted rerun, including two via fallback. See both hosted JSON files for the call counts.

Separately, test_price_change changed D0001 from ₹343 to ₹344 between preview and placement. The original checkout accepted it because cart revision was unchanged. The initial regression failed with “ValueError not raised”. Binding the profile and full recalculated quote now blocks it with CART_CHANGED. The rerun passed with the other 12 tests.

## Reproduction

Run seed.py after installation. Use the commands below from the repository root. The remote runner creates disposable accounts and simulated orders and may consume provider quota. Change REPORT to keep runs separate.

```bash
python -m pip install playwright
python -m playwright install chromium
sh check.sh
export EVAL_BASE=https://twiggy-genie-z5il.onrender.com
python verify_remote.py "$EVAL_BASE"
REPORT=repeat.json EVAL_WORKERS=3 python evaluate.py
```

The SDK probe verified unauthenticated rejection, initialization, discovery, search, R001 menu, D0001 addition, view, missing approval rejection, preview, placement, tracking, cancellation and replay rejection on the public release. Local Chromium passed desktop discovery, narrow viewport, checkout, tracking, profile and guest contribution checks. Local Ruff and a scoped planner type check passed. [GitHub Actions run 51772462821](https://github.com/tharunmudavath123/twiggy-genie/actions/runs/51772462821) completed successfully including the Docker build.

[Hosted CSV](hosted.csv) · [Hosted metrics](hosted.md) · [Local CSV](results.csv) · [Local metrics](results.md)

## Rubric evidence and gaps

| Area | Evidence | Boundary |
|---|---|---|
| Authentication and data | test_auth_and_revision, seed checksums and public readiness counts | Render demo disk is temporary. The dataset is indexed in memory. |
| Commerce | Quote, replacement, cancellation and event tests | One restaurant and integer rupees, no real payment |
| MCP | verify_remote.py passed against public HTTPS with official Python SDK | Specific desktop assistant products were not tested |
| Agent | hosted.csv, smoke.py, browser_check.py | Model extracts filters. Bounded code orchestrates tools. No token-by-token prose. |
| Guardrails | Replay, price, ownership, closure, parallel checkout and restriction tests | No inference of unlisted ingredients. A bearer holder can assert external approval. |
| Evaluation | 40 original chat tasks, fresh accounts, authenticated cart and order checks | Text heuristics, no access to hidden tests |
| Engineering | CI, Docker build, browser smoke, structured events and hosted deployment | Single process, no shared locks across replicas |
| Extras | Hinglish smoke, browser invitation test, time-based picks, speech controls | No speech device validation, individual contribution breakdown or editable learned memory |

Repository creation was verified as 21 December 2026 at 18:34:12 UTC. The supplied materials do not establish the official unlock timestamp. Eligibility under that rule remains unverified.

## Separate fallback replay

After scoring, replay.py sent each of the 17 fallback cases once more using fresh hosted accounts. Of these, 9 returned a validated model intent and 8 again used fallback. Across the two attempts 26 distinct supplied tasks used the model at least once. The original hosted score and latency table exclude these retries. See [replay traces](replays.json). To reproduce, run `EVAL_BASE=https://twiggy-genie-z5il.onrender.com python replay.py` after seeding. This replaces replays.json.

