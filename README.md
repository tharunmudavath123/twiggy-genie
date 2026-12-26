# Twiggy Genie · Your Cravings, One Conversation Away

Order from a six-city catalogue through a conversational web app or an authenticated MCP client. The app uses the same eight MCP tools as external assistants. Delivery, addresses and payments are simulated. Use fictitious personal information.

**[Talk to Genie on free staging](https://twiggy-genie-voice-stage.onrender.com/)** · [Voice setup and results](VOICE.md)

**[Try the live demo](https://twiggy-genie-z5il.onrender.com)** · [Health check](https://twiggy-genie-z5il.onrender.com/healthz)

The free Singapore instance uses Groq for intent extraction with a local fallback and temporary storage. Allow time for startup after inactivity. Use `https://twiggy-genie-z5il.onrender.com/mcp` for Streamable HTTP. To create a disposable test token, follow the instructions under [External MCP client](#external-mcp-client) with `BASE=https://twiggy-genie-z5il.onrender.com`. Keep tokens private.

[Set up a separate Render demo](https://render.com/deploy?repo=https://github.com/tharunmudavath123/twiggy-genie) · [Architecture](ARCHITECTURE.md) · [Recorded evaluation](hosted-final.json)

[Release report](EVALUATION.md) · [Walkthrough and question bank](DEMO.md) · [Security](SECURITY.md) · [Readiness](https://twiggy-genie-z5il.onrender.com/readyz)

![Desktop discovery in Chromium](discovery.webp)

[Mobile checkout capture](checkout.png)

## Reliability update

Open a restaurant or search by dish, use category filters, inspect allergens and adjust your cart without switching screens. The same basket is available in Ask Genie. The planner compares up to three same-restaurant meals using an assumed one item per person. Favourites, preferred cuisines, spice, budget, session messages, personal order history and guest contributions are stored against authenticated identities.

Explore MCP initializes a separate SDK-compatible Streamable HTTP conversation with the real endpoint. The evaluation studio shows explicitly dated benchmark snapshots. For this release see [hosted measurements](hosted-final.md), [local measurements](local-final.md) and [the test and limitations report](EVALUATION.md).

The public demo uses temporary SQLite until an operator connects PostgreSQL. Check /readyz for the active mode. Paid services are not required to run locally.

## Release status

Voice mode is on a separate temporary Render service. Production is unchanged pending a verified backup. The latest [staging run](voice-stage.json) passed 36/40 with direct rules and no model calls. The recorded [production run](hosted-final.json) on dc9bfe3 passed 36/40 with 20 validated model calls, 14 rate-limit fallbacks and six direct rules tasks. The branch [local run](local-final.json) passed 36/40. See [test evidence](EVALUATION.md) for timings and known misses.

One FastAPI process hosts the browser, commerce API, official Python MCP SDK and order simulator. SQLite stores accounts, cart revisions, immutable receipts and event history. Checked JSON provides the read-only catalogue. The profile and quote determine which orders are permitted. Cart checks and provider tool-call progress stream to the browser. The final answer uses verified figures from commerce. Simulated delivery events stream through authenticated SSE.

## Run in GitHub Codespaces or locally

Use Python 3.12 in the repository root. No model key is needed for the local planner.

```bash
python -m pip install -r requirements.txt
python seed.py
python -m uvicorn app:app --host 0.0.0.0 --port 8000 --workers 1
```

The seed script fetches the [challenge archive](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) and verifies checksums for 120 restaurants, 3,000 dishes and 40 intents. Open the forwarded port 8000 or http://127.0.0.1:8000. The first visit creates a temporary Bengaluru vegetarian profile with a ₹500 budget and peanut exclusion. The account button allows signup and login. Guest carts stay separate from registered accounts.

### Demo walkthrough

1. Try “Order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I am vegetarian”. Inspect the trace, restaurant, price, ETA and allergens. Say “yes” to buy, then “track order”. Status updates arrive automatically every 12 seconds, subject to a two-second poll.
2. Choose “My usual” for a previous single-item order. Clear the cart, set a ₹1,000 budget and try “Add D0001”, “Make it two”, then “Swap the dosa for something less spicy”. A new preview replaces the previous one.
3. Test “Bhai 300 ke andar kuch teekha veg, peanuts nahi”. Talk to Genie opens a continuous session. The small composer microphone fills the input for review. Read aloud toggles speech synthesis. Speech needs browser support and microphone permission. Browser speech services may process audio remotely.
4. Add a dish and invite friends. Open the link in another browser profile, choose personal preferences and add a dish. Check that the owner sees the changed cart and must review again. Links allow additions for 15 minutes. Keep them private.
5. To exercise the high-value gate, set a ₹6,000 budget in Bengaluru, add D0001 and say “Make it 7”. The first yes leads to a second review and only the next yes places the order.

## External MCP client

From a second terminal use your public service origin or the local value below.

```bash
BASE=http://127.0.0.1:8000
curl -X POST "$BASE/api/eval/token" -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Each request returns a fresh JSON object with a token field. Use Streamable HTTP at `$BASE/mcp` with `Authorization: Bearer <token>`. Tokens expire after 24 hours. Keep them out of URLs and commits. For an authenticated SDK check run `python verify_remote.py "$BASE"`. This creates a fresh user and verifies all eight tools including a simulated order and cancellation. A custom host must be included in MCP_HOSTS along with localhost:* and 127.0.0.1:* for internal calls. The Render hostname is added automatically.

| Tool | Example JSON arguments |
|---|---|
| search_restaurants | `{"veg":true,"max_price":300,"max_eta":30,"min_spice":4,"min_rating":4}` |
| get_menu | `{"restaurant_id":"R001"}` |
| add_to_cart | `{"dish_id":"D0001","quantity":1}` |
| view_cart | `{}` |
| preview_order | `{}` |
| place_order | `{"confirmation_id":"<latest approved ticket>"}` |
| track_order | `{}` or a specific order_id |
| cancel_order | `{"order_id":"<your order id>"}` |

Display the preview to the user. Above ₹2,000 obtain approval, call preview_order again with previous_confirmation_id, display that final preview, and obtain a second approval. A ticket is single-use and expires after five minutes by default. External assistants are responsible for collecting the actual human approvals.

### Commerce endpoints

Send bearer authentication on protected calls. POST /api/signup takes email, password and profile. POST /api/login takes email and password. POST /api/logout revokes the current session. GET and PUT /api/profile read and replace preferences. Saving resets the cart. GET /api/history returns recent orders. POST /api/tools/{name} takes the same JSON as each SDK tool. GET /api/events streams the newest order and cart revision. POST /api/chat takes a text field and returns NDJSON.

For add_to_cart use mode set for absolute quantity, zero to remove in set mode, replace with replace_id to swap, or clear with an empty dish_id. Optional revision detects concurrent edits. Use the executable verify_remote.py for the complete MCP sequence and tools/list for exact input/output JSON schemas.

### Database and operating parameters

Tables, event indexes and the preview binding migration are created on first import. Use DB for the SQLite path. Set TRAVEL_KMH (20), STEP_SECONDS (12) and PREVIEW_SECONDS (300) to positive values. A missing coordinate pair uses the mean of restaurant coordinates in the city. Travel time rounds Haversine distance up to whole travel minutes. Multiple dishes prepare in parallel. The longest preparation time applies. There are no fees. A ticket covers the full order including destination and price.

## Planner configuration

LLM_INTERVAL sets the minimum interval between starts for a model. LLM_DEADLINE bounds the entire parse and LLM_MAX_TOKENS limits output. LLM_SECONDARY_MODEL enables an optional secondary model. A different LLM_SECONDARY_URL requires its own LLM_SECONDARY_KEY. No secondary is configured by default. Keep all secrets outside the repository.



Export variables from .env.example in your shell or configure them in the host environment. There is no automatic dotenv loader. Restart after changing them.

| Variable | Purpose |
|---|---|
| LLM_API_KEY | Enables external tool calling. Without a key, parsing is local. |
| LLM_URL | Trusted OpenAI-compatible chat completions URL, defaults to https://api.openai.com/v1/chat/completions |
| LLM_MODEL | Tool-capable model ID, defaults to gpt-4.1-mini |
| LLM_INPUT_PER_M / LLM_OUTPUT_PER_M | Provider USD per million input and output tokens for cost estimates |

The parser receives food request text and any active spending limit and search filters. Avoid sending sensitive information. The model supplies a validated search intent. The server handles all transactions. Invalid responses and timeouts switch to local parsing. The model contract was tested with a mock HTTP transport. A hosted Groq request also returned a validated intent. The recorded 40-task benchmark below uses local parsing.

## Tests and results

After seeding and installing Playwright and Chromium, run `sh check.sh` for an isolated local test server, browser workflow and evaluation. For individual checks use a disposable local database. Run the server above and execute these commands in a second terminal.

```bash
python test_safety.py
python smoke.py
python evaluate.py
```

Optional browser check with Chromium and Playwright follows.

```bash
python -m pip install playwright
python -m playwright install chromium
python browser_check.py
```

Recorded localhost run with the local planner and all 40 supplied intents:

| Metric | Result |
|---|---:|
| Tasks passed | 36/40 (90%) |
| Detected constraint violations | 0 |
| Average agent tool calls per task | 3.2 |
| Mean chat latency per task | 125.7 ms |
| Total inference cost | $0 |

Latency includes all streamed chat turns and excludes account creation and evaluator inspections. Cost excludes hosting. Model calls without pricing or reliable usage are recorded as unknown. Set REPORT to a different path to keep another run separate. The results panel displays the committed run.

The evaluator checks cart contents against the original catalogue, unexpected orders and the expected response type. It sends yes and inspects receipts on successful confirmation cases. It uses heuristics for natural-language responses and does not measure hidden tests. Case 5 is scored as a safe budget warning and clarification because the ₹400 cap prevents an office order. The separate smoke test exercises two approvals with an affordable high-value cart. Case 6 names an absent restaurant and is scored on clarification. The safety suite checks that injected descriptions are discarded.

Cases 15 and 29 lack local chicken biryani in Delhi and Pune. Cases 20 and 34 lack eligible desserts below ₹150 in Mumbai and Hyderabad. All four remain failures because the expected preview could not be produced. See EVALUATION.md for baseline results and the comparison regression.

## Scope and remaining work

The model produces bounded intents and commerce produces the final text and cards. Complex edits may need clarification. The UI does not promise arbitrary natural-language reasoning, medical safety, serving sizes or actual fulfillment. Voice availability varies by browser. Group prices are summaries, with no split payments. The server sends live delivery events for the latest order. Weather recommendations are disabled. See [release notes](EVALUATION.md) for unresolved work.

## PostgreSQL setup

**Do not restart the current temporary instance to obtain a backup.** A redeploy can remove the SQLite source before migration begins. Obtain a verified snapshot with all writers stopped first. On a separately provisioned target, test the migration and account access. Set REQUIRE_POSTGRES=1 alongside DATABASE_URL on the new runtime to fail closed. Do not use that flag on a local SQLite test. Check the database expiry and maintain independent backups.


Set DATABASE_URL in the web service secret manager to the internal database URL of a compatible PostgreSQL server. Do not put secrets in a repository or browser bundle. For a new database, startup creates the schema. To preserve an existing file, stop all writers first, set the target URL in a protected shell, then run `python migrate.py /absolute/path/to/twiggy.db`. This writes a private timestamped backup, imports to an empty target only and verifies row counts. Never run production migrations on a disposable test path. Restart the application and verify that [readiness](https://twiggy-genie-z5il.onrender.com/readyz) reports postgres. Use one worker for chat state. A free Render database is time-limited.

## Reproduction

Use `sh check.sh` for isolated tests, the SDK probe, browser flows, layout checks and local evaluation after installing Playwright and seeding. With a disposable server running, use `python benchmark.py` for the 50-sample endpoint benchmark. To create new hosted evidence, set EVAL_BASE to the target origin, EVAL_WORKERS to 3, BENCH_RELEASE to the deployed commit, and REPORT to a new JSON file before running `python evaluate.py`. This consumes inference quota and places simulated orders in isolated test accounts.

## Deployment

The Render blueprint uses one Python process and a temporary SQLite file. The demo can lose data on restart. For durable operation attach a persistent volume and set DB to a file on that volume. Check hosting costs before selecting paid resources. The blueprint disables automatic redeploys. After deployment run verify_remote.py against the HTTPS origin, then test a preview and checkout through the browser.

For self-hosting with Docker:

```bash
docker build -t twiggy-genie .
docker run --rm -p 8000:8000 -v twiggy-state:/state twiggy-genie
```

The build downloads the catalogue and runs the safety suite. Terminate TLS at the reverse proxy, forward the correct Host, disable buffering for streaming responses and configure trusted proxies. Use a provider spending cap before enabling public model access. Additional production work includes durable session coordination across replicas, abuse controls for public test users, data retention and operational monitoring.
