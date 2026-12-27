# Twiggy Genie · Your Cravings, One Conversation Away

Order from a six-city catalogue through a conversational web app or an authenticated MCP client. The app uses the same eight MCP tools as external assistants. Delivery, addresses and payments are simulated. Use fictitious personal information.

## India AI Open · Round 2 submission

[Open Twiggy Genie](https://twiggy-genie-voice-upgrade.onrender.com/) · [Readiness](https://twiggy-genie-voice-upgrade.onrender.com/readyz) · [Architecture and data model](ARCHITECTURE.md) · [Environment example](.env.example) · [Local setup](#run-in-github-codespaces-or-locally)

### Test login and demo

No shared password is required. A fresh private window automatically creates a guest session for Bengaluru with a vegetarian profile, peanut exclusion and ₹500 budget. Allow the free service time to wake up. To test account login, open the account menu, register a disposable test account with a unique password, then log in from another private session. Do not use real personal information.

1. In Ask Genie, type “Show me dosa under ₹300”, then “Which is fastest?” and “Add the first one”.
2. Inspect the basket, amount and delivery estimate. Choose whether to confirm the simulated order. In voice mode use the displayed approval phrase after the review or the approval button.
3. In a new guest session, try “do masala dosa bhej do”. Two portions start at ₹544 in Bengaluru. Genie explains why the ₹500 budget prevents the addition.

**Evaluator access.** Use [the service origin](https://twiggy-genie-voice-upgrade.onrender.com/) with `POST /api/eval/token` and Streamable HTTP at `/mcp`. The [external client instructions](#external-mcp-client) list the eight tool names and request examples.

### Feature status

| Area | Status and limitations |
|---|---|
| Search, cart and checkout | Implemented with server-side diet, allergen, price, restaurant and approval checks. Tracking and payments are simulated. |
| Multilingual conversation | English, Hinglish and selected Hindi and Telugu expressions. Recognition quality varies. Review uncertain speech before sending. |
| Voice | Browser recognition and speech output, optional English Whisper on the server and basic speech synthesis. Microphone access requires consent. |
| Group orders and planning | Shared carts, meal suggestions, preferences and order tracking are available in the demo. |
| Storage | The submitted demo uses temporary SQLite. PostgreSQL support requires a database connection. Restarting the demo can erase demo accounts and orders. |
| Evaluation | The local run on application revision `180ead68ce50` passed 323 automated tests and 36 of 40 original intents with zero detected constraint violations. See [the evaluation notes](EVALUATION.md) for the four failures and separate recorded benchmarks. |

### AI usage log

| When | Tool and contributions | Verification |
|---|---|---|
| 25–26 December 2026 | ChatGPT and Codex assisted with implementation and debugging of the ordering interface, speech flow, MCP integration, safety checks and tests. | Local API, browser and SDK checks used disposable accounts. |
| 27 December 2026 | Codex edited the application code, tests and documentation, investigated speech failures from a recording, and published preview revisions. | Regression tests included quantity, budget, speech clarification and approval handling. A fresh browser session loaded the deployed app. |
| Runtime | An optional language model extracts structured search intent. Deterministic logic resolves displayed choices and checks orders. Whisper transcribes English audio when selected. | The recorded rules-only run used no language model calls. See [usage coverage](EVALUATION.md) for model-assisted results and incomplete pricing. |


## Preview checks · 27 December 2026

The preview runs from [genie-reliability-20261225](https://github.com/tharunmudavath123/twiggy-genie/tree/genie-reliability-20261225). Review the [architecture](ARCHITECTURE.md), [Hinglish tests](test_extra.py), [voice tests](voice_tests.py) and [SDK probe](verify_remote.py) on this branch.

Try “kuch meetha jain chahiye 200 ke neeche” and “do masala dosa bhej do” in separate Bengaluru demo sessions. The second request means two portions. A ₹500 profile cannot cover the ₹544 minimum. With a ₹600 profile the two portions can be previewed. Checkout requires separate approval.

The evaluation summary labels the planner path in `usage.routing`. A `rules_only` run used no paid inference and recorded no fallbacks. It cannot measure model reliability. The speech configuration fields `whisper` and `tts` describe external providers. Check `local`, `local_model` and `device_fallback` for server-side English transcription and basic speech synthesis. Local transcripts require review.

Try “bhai kuch teekha veg order kar do 300 ke andar”. The request keeps the total below ₹300. Text chat prepares a preview. Voice presents matching dishes for selection. A separate approval is required to place the order.

Restaurant menus and group invitations show the original catalogue ID and label alongside the storefront name. For example, Tiffin Hub and Chaat Hub 1 both identify R001. MCP keeps the dataset label. To clear a cart, call `add_to_cart` with `{"mode":"clear","dish_id":""}`. The default add mode rejects an empty dish ID.

Public liveness probes are `GET /health` and `GET /api/health`. Use `/healthz` for the database check and `/readyz` for the release, catalogue counts and storage engine. Business APIs still require authentication.

The authenticated `/api/report` defaults to the same recorded staging run as Evaluation Studio. Use `?kind=hosted-final` for the archived hybrid model benchmark or `?kind=local-final` for local rules. See [usage coverage](EVALUATION.md) for recorded tokens and unavailable costs.

## Voice and catalogue audit · 26 December 2026

[Voice upgrade preview](https://twiggy-genie-voice-upgrade.onrender.com/) · [Test results, timing and demo](RELIABILITY.md) · [How conversation state works](ARCHITECTURE.md)

Try “Give me a dosa under 300”, “Masala Dosa”, “Second one”. Check the new two-item list before choosing. To hear another page say “Show more”. For an eligible native speech session, wait for the complete preview, then speak the approval phrase for that review. A bare yes cannot authorize a voice checkout. Server recognition and uncertain transcripts may require on-screen review. Use a demo profile only. Free preview storage is temporary.

The web app uses menu-based display names across listings, chat, voice, cart and receipts. Raw MCP names and dataset records remain canonical. Both exact names and storefront names resolve to the same ID. Partial discovery searches use the storefront and menu so a misleading original name cannot create a false cuisine match. The profile still controls which menu items can be shown.

<details><summary>All 120 restaurant names by canonical ID</summary>

| ID | Source label | Web display name | City | Cuisine |
|---|---|---|---|---|
| R001 | Chaat Hub 1 | Tiffin Hub | Bengaluru | South Indian |
| R002 | Dosa Express 2 | Dosa Express | Mumbai | South Indian |
| R003 | Royal Point 3 | Wok Point | Delhi | Chinese |
| R004 | Royal Corner 4 | Royal Biryani | Hyderabad | Biryani |
| R005 | Tadka Junction 5 | Street Junction | Pune | Street Food |
| R006 | Sweet House 6 | Green Bowl House | Chennai | Healthy |
| R007 | Dosa Junction 7 | Mithai Junction | Bengaluru | Desserts |
| R008 | Dosa Cafe 8 | Chaat Cafe | Mumbai | Street Food |
| R009 | Dragon Express 9 | Punjab Express | Delhi | North Indian |
| R010 | Tiffin Hub 10 | Morning Tiffins | Hyderabad | South Indian |
| R011 | Desi Darbar 11 | Golden Wok | Pune | Chinese |
| R012 | Desi House 12 | Desi Biryani House | Chennai | Biryani |
| R013 | Spice Junction 13 | Chaat Junction | Bengaluru | Street Food |
| R014 | Urban Kitchen 14 | Urban Bowls | Mumbai | Healthy |
| R015 | Spice Kitchen 15 | Coastal Spice | Delhi | Seafood |
| R016 | Spice Kitchen 16 | Harbour Kitchen | Hyderabad | Seafood |
| R017 | Masala Kitchen 17 | Masala Kitchen | Pune | North Indian |
| R018 | Masala Junction 18 | Southern Junction | Chennai | South Indian |
| R019 | Royal Co 19 | Royal Wok | Bengaluru | Chinese |
| R020 | Green House 20 | Biryani Garden | Mumbai | Biryani |
| R021 | Dosa Cafe 21 | Street Cafe | Delhi | Street Food |
| R022 | Tiffin Express 22 | Coastal Express | Hyderabad | Seafood |
| R023 | Chaat Point 23 | Sweet Point | Pune | Desserts |
| R024 | Urban Darbar 24 | Coastal Darbar | Chennai | Seafood |
| R025 | Dosa Co 25 | Dhaba Central | Bengaluru | North Indian |
| R026 | Urban Co 26 | Banana Leaf Kitchen | Mumbai | South Indian |
| R027 | Sweet House 27 | Jade Kitchen | Delhi | Chinese |
| R028 | Urban Express 28 | Biryani Express | Hyderabad | Biryani |
| R029 | Tadka Junction 29 | Dakshin Cafe | Pune | South Indian |
| R030 | Green Express 30 | Green Express | Chennai | Healthy |
| R031 | Biryani Express 31 | Mithai Express | Bengaluru | Desserts |
| R032 | Dosa Point 32 | Fisherman's Kitchen | Mumbai | Seafood |
| R033 | Tadka Express 33 | Tadka Express | Delhi | North Indian |
| R034 | Chaat Darbar 34 | Tiffin Darbar | Hyderabad | South Indian |
| R035 | Dosa Point 35 | Wok House | Pune | Chinese |
| R036 | Sweet Kitchen 36 | Biryani Kitchen | Chennai | Biryani |
| R037 | Urban Co 37 | Urban Chaat | Bengaluru | Street Food |
| R038 | Dosa Point 38 | Harvest Bowls | Mumbai | Healthy |
| R039 | Sweet Kitchen 39 | Sweet Kitchen | Delhi | Desserts |
| R040 | Sweet Express 40 | Harbour Express | Hyderabad | Seafood |
| R041 | Dosa House 41 | Punjabi House | Pune | North Indian |
| R042 | Biryani Co 42 | Southern Spice | Chennai | South Indian |
| R043 | Grill Co 43 | The Copper Kadai | Bengaluru | North Indian |
| R044 | Chaat Corner 44 | Biryani Corner | Mumbai | Biryani |
| R045 | Chaat Corner 45 | Chaat Corner | Delhi | Street Food |
| R046 | Royal Kitchen 46 | Garden Kitchen | Hyderabad | Healthy |
| R047 | Coastal Point 47 | Dessert Lane | Pune | Desserts |
| R048 | Chaat House 48 | Coastal House | Chennai | Seafood |
| R049 | Chaat House 49 | Dhaba House | Bengaluru | North Indian |
| R050 | Spice Point 50 | Chaat Point | Mumbai | Street Food |
| R051 | Dosa Junction 51 | Wok Junction | Delhi | Chinese |
| R052 | Urban Junction 52 | Biryani Junction | Hyderabad | Biryani |
| R053 | Dosa Cafe 53 | Gully Cafe | Pune | Street Food |
| R054 | Tiffin Corner 54 | Fresh Bowl Corner | Chennai | Healthy |
| R055 | Desi Cafe 55 | Mithai Cafe | Bengaluru | Desserts |
| R056 | Tadka Cafe 56 | Seaside Cafe | Mumbai | Seafood |
| R057 | Tadka Co 57 | Green Table | Delhi | Healthy |
| R058 | Dosa Darbar 58 | Dosa Darbar | Hyderabad | South Indian |
| R059 | Grill Cafe 59 | Red Lantern Cafe | Pune | Chinese |
| R060 | Masala House 60 | Dum Biryani House | Chennai | Biryani |
| R061 | Royal Darbar 61 | Chaat Darbar | Bengaluru | Street Food |
| R062 | Dragon Point 62 | Salad Garden | Mumbai | Healthy |
| R063 | Tiffin Darbar 63 | Mithai Darbar | Delhi | Desserts |
| R064 | Spice House 64 | Curry Leaf Cafe | Hyderabad | South Indian |
| R065 | Desi Darbar 65 | Desi Darbar | Pune | North Indian |
| R066 | Dragon Hub 66 | Mysore Kitchen | Chennai | South Indian |
| R067 | Dragon Hub 67 | Dragon Hub | Bengaluru | Chinese |
| R068 | Masala Cafe 68 | Biryani Cafe | Mumbai | Biryani |
| R069 | Dragon Kitchen 69 | Gully Kitchen | Delhi | Street Food |
| R070 | Biryani Hub 70 | Bowl Hub | Hyderabad | Healthy |
| R071 | Tiffin Cafe 71 | Tiffin Cafe | Pune | South Indian |
| R072 | Biryani Cafe 72 | Coastal Cafe | Chennai | Seafood |
| R073 | Tadka Cafe 73 | Tadka Cafe | Bengaluru | North Indian |
| R074 | Desi Kitchen 74 | Southern Table | Mumbai | South Indian |
| R075 | Coastal Corner 75 | Wok Corner | Delhi | Chinese |
| R076 | Tiffin Express 76 | Dum Biryani Express | Hyderabad | Biryani |
| R077 | Green Cafe 77 | Chaat Hub | Pune | Street Food |
| R078 | Tadka Junction 78 | Tadka Junction | Chennai | North Indian |
| R079 | Spice Kitchen 79 | The Dessert Room | Bengaluru | Desserts |
| R080 | Sweet Point 80 | Coastal Point | Mumbai | Seafood |
| R081 | Sweet Kitchen 81 | Delhi Kitchen | Delhi | North Indian |
| R082 | Green Hub 82 | The Tiffin Room | Hyderabad | South Indian |
| R083 | Dragon Point 83 | Dragon Point | Pune | Chinese |
| R084 | Tadka Point 84 | Biryani Point | Chennai | Biryani |
| R085 | Sweet Corner 85 | Dosa Corner | Bengaluru | South Indian |
| R086 | Tadka Co 86 | Fresh Leaf Kitchen | Mumbai | Healthy |
| R087 | Dosa Co 87 | Dessert Studio | Delhi | Desserts |
| R088 | Masala Express 88 | Ocean Spice | Hyderabad | Seafood |
| R089 | Spice Express 89 | Spice Express | Pune | North Indian |
| R090 | Tiffin Junction 90 | Tiffin Junction | Chennai | South Indian |
| R091 | Sweet Junction 91 | Dragon Junction | Bengaluru | Chinese |
| R092 | Chaat Darbar 92 | Bamboo Wok | Mumbai | Chinese |
| R093 | Biryani Express 93 | Chaat Express | Delhi | Street Food |
| R094 | Spice House 94 | Green House | Hyderabad | Healthy |
| R095 | Urban Express 95 | Sweet Express | Pune | Desserts |
| R096 | Biryani Hub 96 | Harbour Hub | Chennai | Seafood |
| R097 | Dosa Junction 97 | Dhaba Junction | Bengaluru | North Indian |
| R098 | Dosa Junction 98 | Dosa Junction | Mumbai | South Indian |
| R099 | Coastal Co 99 | Coastal Kitchen | Delhi | Seafood |
| R100 | Masala Point 100 | Biryani Palace | Hyderabad | Biryani |
| R101 | Dosa Darbar 101 | Street Bites | Pune | Street Food |
| R102 | Coastal Express 102 | Bowl Express | Chennai | Healthy |
| R103 | Green Cafe 103 | Sugar Garden | Bengaluru | Desserts |
| R104 | Chaat Express 104 | Seaside Kitchen | Mumbai | Seafood |
| R105 | Spice Junction 105 | Spice Junction | Delhi | North Indian |
| R106 | Tadka House 106 | The Salad Room | Hyderabad | Healthy |
| R107 | Masala Express 107 | Wok Express | Pune | Chinese |
| R108 | Grill Darbar 108 | Biryani Darbar | Chennai | Biryani |
| R109 | Urban Junction 109 | Urban Junction | Bengaluru | Street Food |
| R110 | Urban Darbar 110 | Green Kitchen | Mumbai | Healthy |
| R111 | Sweet Co 111 | Mithai House | Delhi | Desserts |
| R112 | Coastal Corner 112 | Coastal Corner | Hyderabad | Seafood |
| R113 | Coastal Kitchen 113 | Northern Kitchen | Pune | North Indian |
| R114 | Coastal Point 114 | Southern Tiffins | Chennai | South Indian |
| R115 | Urban Point 115 | Urban Wok | Bengaluru | Chinese |
| R116 | Tiffin Co 116 | The Biryani Room | Mumbai | Biryani |
| R117 | Dragon Corner 117 | Street Corner | Delhi | Street Food |
| R118 | Biryani Corner 118 | Harvest Kitchen | Hyderabad | Healthy |
| R119 | Urban Kitchen 119 | Sweet Corner | Pune | Desserts |
| R120 | Urban Point 120 | Dragon Kitchen | Chennai | Chinese |

</details>

[Voice setup and results](VOICE.md) · [Submitted demo](https://twiggy-genie-voice-upgrade.onrender.com/)

[Set up a separate Render demo](https://render.com/deploy?repo=https://github.com/tharunmudavath123/twiggy-genie) · [Architecture](ARCHITECTURE.md) · [Recorded evaluation](hosted-final.json)

[Release report](EVALUATION.md) · [Walkthrough and question bank](DEMO.md) · [Security](SECURITY.md) · [Readiness](https://twiggy-genie-voice-upgrade.onrender.com/readyz)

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


Set DATABASE_URL in the web service secret manager to the internal database URL of a compatible PostgreSQL server. Do not put secrets in a repository or browser bundle. For a new database, startup creates the schema. To preserve an existing file, stop all writers first, set the target URL in a protected shell, then run `python migrate.py /absolute/path/to/twiggy.db`. This writes a private timestamped backup, imports to an empty target only and verifies row counts. Never run production migrations on a disposable test path. Restart the application and verify that [readiness](https://twiggy-genie-voice-upgrade.onrender.com/readyz) reports postgres. Use one worker for chat state. A free Render database is time-limited.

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
