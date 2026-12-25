# Genie 3 release review · 25 December 2026

[Demo](https://twiggy-genie-z5il.onrender.com) · [App commit](https://github.com/tharunmudavath123/twiggy-genie/commit/dc9bfe320369ac81ec1385112b45f1b7bcad741e) · [Build and checks](https://github.com/tharunmudavath123/twiggy-genie/actions/runs/51815909935) · [Walkthrough](DEMO.md) · [Hosted CSV](hosted-final.csv) · [Local CSV](local-final.csv)

Render marked dc9bfe3 live. All eleven checked page and asset responses matched local files. Readiness returned 120 restaurants and 3,000 dishes using SQLite. The public SDK probe passed bearer authentication checks, eight-tool discovery and invocation, simulated checkout, tracking, cancellation and replay rejection. The evidence API rejected anonymous access and returned both 40-row runs with authentication. The in-app dashboard shows the bundled pre-fix hosted run efacc1b and a local snapshot. Use the final files here for the post-deployment test.

| Sample run | Passed | Detected violations | Mean tool calls | Mean chat ms |
|---|---:|---:|---:|---:|
| [Previous rules](results.json) | 36/40 | 0 | 2.8 | 114.8 |
| [Current rules](local-final.json) | 36/40 | 0 | 3.2 | 141.8 |
| [Previous hosted](hosted.json) | 36/40 | 0 | 2.8 | 2586.3 |
| [Hosted before quantity fix](hosted-v3.json) | 35/40 | 0 | 3.15 | 2996.5 |
| [Hosted after quantity fix](hosted-final.json) | 36/40 | 0 | 3.2 | 2893.6 |

Hosted median was 3113.0 ms and p95 was 3927 ms with three evaluator workers. The harness times chat turns and excludes setup and evaluator inspections. Local median was 125 ms and p95 was 247 ms. Network, provider conditions and worker count limit comparisons. The hosted run recorded 5 confirmed receipts and a 100% no-premature-order rate. Budget, allergen and diet violation counts refer only to the predicates in evaluate.py.

Of 40 hosted tasks, 20 used validated model calls, 14 used fallback and 6 used local rules directly. All 14 fallbacks followed provider rate limiting (HTTP 429). The model extracts a typed find_food intent. The server selects and invokes MCP tools. Available usage records reported 10,009 input and 7,940 output tokens. Missing provider usage and price settings prevent an accurate total or dollar estimate. Local rules used no inference.

Case 22 passed via fallback in the 40-task rerun. A separate hosted retry using a validated model call also passed with two portions for ₹456. That extra probe is excluded from the table and token counts. The four catalogue misses were independently checked by test_extra.py. Cases 15 and 29 request two chicken biryanis in Delhi and Pune without an eligible match. Cases 20 and 34 request desserts below ₹150 in Mumbai and Hyderabad without a qualifying match under the active exclusions. Recovery preserves restrictions and asks before substitution. Three offer other dishes. Hyderabad has no affordable eligible alternative. The harness still counts missing previews as failures.

## What changed

The previous demo supported checkout and external clients, but offered limited restaurant exploration, shared-cart controls and visibility into model failures. It also used a process-local SQLite file on temporary storage. This update keeps the dataset IDs, FastAPI, eight-tool MCP contract, simulation and explicit approval protocol.

- **Shopping** — index.html and assets/ui.js, explore.js and explore.css add restaurant menus, category filters, favourites, price and speed sections, a meal planner, alternative dishes and an editable basket. Dish images are illustrations. The optimizer assumes one unit per person and searches a bounded set of combinations.
- **Agent and safety** — agent.py, planner.py and commerce.py separate the typed model request from checkout, preserve active filters and validate basket edits. A hosted preview failed on case 22 when two servings became a ₹2 budget. The regression injects the same invalid model inference. A second test covers “for 300 rupees”. Explicit currency is now separated from quantity and inferred limits require relevant cues.
- **Data and sharing** — experience.py, groups.py, storage.py, migrate.py and app.py add preference history, contributor totals, withdrawal, PostgreSQL support, readiness and recovery. See [architecture](ARCHITECTURE.md) and [operating limits](SECURITY.md).
- **Verification** — assets/lab.js, evaluate.py, benchmark.py, test_extra.py, test_safety.py, browser_check.py, layout_check.py and check.sh expose stored evidence, isolated MCP requests and repeatable checks. Dockerfile, .dockerignore and requirements.txt package the dependencies and snapshots. [Review application changes](https://github.com/tharunmudavath123/twiggy-genie/compare/58c816d...dc9bfe3).

## Test evidence and performance

83 unit and adversarial tests passed locally. The smoke suite exercised owner isolation, stale and replayed tickets and chat checkout. Chromium exercised shopping, group changes, profile editing, checkout, restaurant search, planner selection and a playground allergen refusal. A horizontal overflow check passed at 360, 390, 430, 768, 1024, 1440 and 1920 pixels. One 1440 × 900 localhost load reported a largest contentful paint of 280 ms and a layout shift sum of 0.041 excluding recent input. These measurements do not predict hosted mobile performance. There was no field INP or Lighthouse measurement.

| In-process operation | Before median / p95 ms | Indexed median / p95 ms |
|---|---:|---:|
| Search | 1.852 / 4.665 | 1.019 / 2.031 |
| Menu | 0.398 / 1.285 | 0.195 / 0.468 |
| View cart | 0.134 / 0.396 | 0.117 / 0.391 |

The earlier profiling pass used 200 warm repetitions. Indexing menus and caching distance calculations reduced search work. Separately, benchmark.py measured 50 warm localhost HTTP requests per route. Median / p95 in ms was 7.49 / 11.62 for search, 5.29 / 12.08 for menu, 4.06 / 6.82 for cart, 7.62 / 12.13 for discovery and 8.79 / 15.68 for planning. Neither benchmark includes a Render cold start. Chat performs extra calls for recovery and writes history, so faster individual operations did not translate into faster local turns versus the immediately preceding version.

The PostgreSQL path was tested separately on a disposable local server during the Genie 3 rollout. It passed 36/40 with no detected constraint violations. Session, cart and order state survived a server and application restart. The simulated order advanced to ACCEPTED. The offline import verified table counts on a disposable copy. The public instance still uses ephemeral SQLite. No production data was migrated. A redeploy can erase demo records. See [setup](README.md#postgresql-setup).

## Rubric self-assessment

The weights below come from the supplied challenge brief. This is an evidence review. Only the organizers can assign marks.

| Category | Weight | Evidence and remaining risk |
|---|---:|---|
| Auth and data | 10 | Bearer isolation and restart tests passed locally. Public persistence remains pending. |
| Commerce | 15 | Search, menu, cart, preview, order, track and cancel exercised through [the SDK](verify_remote.py). Delivery is simulated. |
| MCP | 20 | Authenticated Streamable HTTP and eight typed tools. No individual certification for third-party assistant clients. |
| Agent | 20 | Typed intent extraction, multi-turn edits, compare and recovery. Provider fallback and ambiguous requests still limit coverage. |
| Guardrails | 15 | [Checkout tests](test_safety.py) and [adversarial tests](test_extra.py) include quote changes, replay, allergies and excessive prices. Only listed ingredients can be checked. |
| Evaluations | 10 | All 40 public scenarios with trace and receipt checks. Some natural-language assertions are heuristic. Hidden tests unknown. |
| Engineering | 10 | CI, Docker, readiness, migration and performance checks. Single worker and serialized database operations limit scale. |
| Bonus | up to 30 | Planner, party ordering, preferences, browser MCP lab, multilingual input and tracking. Device speech quality unverified. |

See the [demo and question bank](DEMO.md). The agent streams structured progress and uses programmatic replies. Free-form historical references, complicated cart substitutions and group conflict resolution may require manual clarification. Group planning counts contributors. The live timeline follows the latest order. Weather is disabled. Model cost savings, database durability on Render and a perfect score have not been established.


## Historical record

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

