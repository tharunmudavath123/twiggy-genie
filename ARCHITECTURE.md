# System design

## Data model and trade-offs

The [ownership diagram](#logical-ownership) shows how profiles, sessions, order events and group invitations relate to catalogue IDs. The [approval sequence](#approval-sequence) shows the checkout boundary.

- **One process and temporary SQLite.** Simple setup keeps the preview free. Local locks coordinate turns within a worker. Restarts can erase demo state. Durable hosting requires the PostgreSQL configuration and a verified migration.
- **Bounded conversational memory.** Numbered choices resolve against the current ordered list. Ambiguity requires another turn, which prevents guessing a dish or portion.
- **Separate recognition and authorization.** Speech services can mishear names and numbers. Review and single-use approvals add a step while protecting the cart and checkout.
- **Deterministic actions and optional model extraction.** Common edits avoid network latency. Unrecognized phrases can require clarification. The backend enforces constraints even when a model proposes a search.

## Reference resolution and confirmation

Hinglish normalization consumes delivery verbs such as “bhej do” together, preserving a leading “do” as a count of two. Negative delivery requests leave the cart unchanged. Sweet requests map to the Desserts category, with Jain and allergen constraints enforced through typed search filters and validated again at basket update. If the basket limit rules out the quantity, the response can show a lower bound computed from open, local, diet-compatible catalogue entries. Time and spice filters can further narrow those results.

The chat endpoint serializes each session, loads the current profile and restores a session-scoped conversation snapshot. The database contains the latest result window, page offset, visible options, clarification IDs, focus, prior selection, active filters, meal choices and a single revision-bound undo record. The snapshot excludes the profile copy, voice challenge and active approval ticket. After restart the server requires a fresh preview. A different login has its own conversation. The authoritative cart belongs to the account and is re-read before edits.

1. The agent normalizes recognized food aliases, positions and corrections. A clarification replaces the current options with the exact ordered subset sent to both interfaces. Prices and restaurant references narrow that set. Ties require clarification. Comparison and page changes can run without model or tool calls.
2. A new search uses catalogue words, a bounded MCP search and a dish-name check to exclude restaurant-only matches. The server applies the active profile and explains unavailable combinations using catalogue metadata. No unrelated substitute is automatically offered in the app. Pagination covers the ranked window of at most 100 matches in groups of three. It does not exhaust every possible broad query. Eligibility can change after a list is displayed.
3. For a cart edit or meal, the server computes the proposed basket and checks the current revision. The commerce layer revalidates restaurant, price, ownership, diet and listed allergens and invalidates the previous approval. Undo applies the previous lines through the normal validation path. It cannot undo checkout or silently replace a cart edited by another client.
4. The voice interface displays a preview before narration and enables spoken approval only after successful playback. A separate, high-confidence native phrase must match the current short challenge and approval digest. The server binds the underlying single-use ticket to the cart and profile. A high-value first approval only creates a second review. A client confidence value is not proof of a physical speaker.
5. Retry an uncertain transcript only after reviewing it. A voice turn ID suppresses duplicate submissions. A disconnected client must inspect the cart after an ambiguous write because aborting a network request cannot roll back an already committed transaction.

See [the reliability audit](RELIABILITY.md) for measured coverage and limitations.

The web UI, commerce service and MCP server share one FastAPI process. The interface is HTTP even when both ends run in process. This keeps the typed tool contract testable through the official Python SDK.

```mermaid
flowchart TD
    Web[Browser] --> Chat[Chat and intent planner]
    Chat --> Client[SDK client via ASGI]
    Client --> MCP[Streamable HTTP /mcp]
    External[External assistant] --> MCP
    Web --> API[Commerce and group routes]
    MCP --> Commerce[Validated commerce operations]
    API --> Commerce
    Commerce --> Data[(SQLite and verified JSON)]
    Data --> Events[Order and cart events]
    Events --> Web
```

## Decision boundaries

- **Search.** The optional model can only produce a find_food intent. Strict field validation rejects invented actions. Local parsing handles common English and Hinglish requests, explicit limits, quantities and edits. A missing target or vague request leads to one question. A precise match changes the cart and returns a preview. Only an affirmative turn with a pending preview can call place_order in chat.
- **Data.** The loader drops restaurant descriptions before search or prompting. Names and other returned fields are rendered as text. The provider receives the current food request, without tokens, receipts, raw menus or profiles. Model output cannot alter a profile or approve an order.
- **Eligibility.** Veg requires veg_type veg. Jain adds jain_friendly. Eggetarian excludes nonveg. Nonveg allows all types. Known allergen aliases are normalized. Unknown profile allergens fail validation. Allergen checks rely on the dataset, which cannot establish kitchen cross-contact safety.
- **Ranking.** Only open restaurants in the profile city qualify. Filter by cuisine, restaurant rating, dietary flags, spice, allergens, price and ETA. Sort by dish rating, ETA then price. The agent divides remaining budget by quantity before ranking. Travel minutes equal the ceiling of 60 × Haversine kilometres divided by TRAVEL_KMH (default 20). Coordinates default to the city catalogue centroid. The ETA is the slowest selected dish’s preparation plus travel. One restaurant per cart, no fees.
- **Memory.** Profile, cart, latest orders and token hashes persist in SQLite. Chat preferences and pending approvals are per token in memory. The browser stores its bearer in session storage. Restarting the worker requires a fresh chat preview. Reordering revalidates the last non-cancelled single-item order when it is the most recent order.

## Why checkout lives in code

An assistant can misunderstand a request or read malicious text. A server-side transaction checks the caller, current cart, expiry and approval stage independently of generated text. The server stores only the ticket digest. Cart changes clear the ticket and increment the revision. Profile changes also clear the cart. A new preview replaces any older ticket. Large totals need a second ticket derived from the first. Placement checks the current catalogue again, records a receipt, clears the cart and revokes sharing in a single SQLite write transaction. Concurrent submissions serialize. Only one can consume the ticket.

A bearer client can fabricate an assertion of human approval. The server enforces the sequence, and the first-party chat restricts affirmative turns. A higher-assurance real payment flow would require user authorization on a separate trusted surface.

## Sharing, storage and tracking

The host chooses the restaurant by adding the first item. A short-lived random capability travels in the URL fragment and is sent in the body of a group request. The server stores the digest. Guests see compatible items and can add one unit at a time. The server checks both profiles, host budget and restaurant. Only the host can check out. Each addition invalidates approvals. Revocation, a replacement link, clearing, changing profile, swapping and placement terminate prior access.

The simulator writes unique events every STEP_SECONDS (default 12) using the receipt timestamp. The one-second background loop and on-demand tracking catch up after restarts when the database survives. Cancellation is allowed until preparation. An authenticated SSE stream polls every two seconds for changes to order status and cart revision. The UI fetches the latest cart on changes. Chat streams validated tool evidence and provider fragment counts over NDJSON. The final summary is assembled from commerce responses. Token IDs and confirmation IDs are excluded from the visible trace.

## Operational boundaries

One process coordinates per-session locks, rate limits and conversational context. BEGIN IMMEDIATE serializes writes, including concurrent checkout. This design targets a small demonstration. For multiple replicas move state to a transactional shared store, coordinate session locks, and publish events to a shared queue. The public test-token endpoint is an intentional challenge requirement. Use isolated demo data and enforce quotas at the edge.

## Approval sequence

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent
    participant M as MCP
    participant DB as SQLite
    U->>A: Select meal
    A->>M: Add and preview
    M->>DB: Save ticket digest and quote binding
    M-->>A: Priced preview
    A-->>U: Show cart and destination
    opt Above 2000 INR
        U->>A: Approve first review
        A->>M: Exchange ticket
        A-->>U: Show final review
    end
    U->>A: Explicit approval
    A->>M: Place with final ticket
    M->>DB: Recheck and consume atomically
    DB-->>A: Receipt via MCP
```

## Simulated delivery

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
```

## Logical ownership

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : authenticates
    USERS ||--o{ ORDERS : owns
    ORDERS ||--|{ EVENTS : records
    USERS ||--o| INVITES : hosts
    USERS ||--o{ CONTRIBUTIONS : adds
    INVITES ||--o{ CONTRIBUTIONS : scopes
    RESTAURANTS ||--|{ DISHES : offers
```

Users hold profile and cart JSON plus revision, binding and approval stage. Receipts snapshot item names and prices. Sessions, orders and invitations use owner predicates. Events reference orders by foreign key. Catalogue data stays in checksum-verified JSON with ID dictionaries. The event table and nullable binding column migrate automatically on startup. Back up an existing database before upgrading. Old tickets require a new preview.

## Genie 3 update

```mermaid
flowchart TD
    Discovery --> Select[Revision-checked selection]
    Party --> Shared[Contribution transaction]
    Planner[Bounded meal planner] --> Select
    Select --> Cart[add_to_cart]
    Agent[Validated intent and chat state] --> MCP[Official SDK client]
    MCP --> Cart
    MCP --> Preview[Preview and placement]
    Cart --> Policy[quote]
    Preview --> Policy
    Shared --> Policy
    Policy --> Store[(SQLite or PostgreSQL)]
```

The earlier SQLite diagram describes local development. With DATABASE_URL, storage.db opens a bounded psycopg pool and uses a transaction-scoped PostgreSQL advisory lock for ordering equivalent to BEGIN IMMEDIATE. This serializes database work across users, a deliberate throughput trade-off for the demo. Replace this global lock with consistently ordered owner and invitation row locks before scaling. A configured database failure does not silently switch to a fresh local database.

New tables hold explicit taste settings by owner and the last 15 chat exchanges by session digest. Logout disables access and the cleanup loop removes orphaned transcript rows. Taste reset advances a cutoff for learned ordering history. The separate order receipts remain. Chat approval state and active request filters remain in memory. A restarted worker needs a new chat preview.

Discovery builds city-scoped summaries from restaurant-indexed dishes. Only distance math is memoized. Every write uses current dish prices and open flags. Manual shopping submits one prospective cart at its observed revision. A cross-restaurant replacement requires a browser confirmation. Manual edits do not generate approval tickets. A new chat preview includes a digest for detecting conflicting first-party tabs. Approval IDs never appear in the chat trace.

The optimizer filters by city, open state, profile, exclusions, current session limits, requested cuisine, spice and time. For each restaurant it extends partial baskets one unit per person. Each round retains up to six candidates for each objective, favoring variety and taste on ties. With P people, R restaurants and D dishes per restaurant, each round explores at most 18 × D extensions per restaurant before sorting and pruning. This is bounded beam search, with no global optimality guarantee. Repeated units are allowed. Price is an integer sum and ETA uses maximum preparation plus shared travel. The client resubmits the plan parameters and quantities for validation before manual addition.

Genie Party totals use contributions tracked by invite digest, guest and dish. A guest can withdraw their own lines. The host may revoke the whole invite or replace the cart. Shared summaries poll every four seconds while open. The owner's cart uses SSE. Group suggestions intersect the host's restrictions with those of contributors. Participants who have only opened a link do not count as contributors.

## Reliability branch

The authenticated session owns an ordered shortlist with dish IDs, restaurants, rupee prices, spice levels, ratings, preparation and travel times, the focused dish, selected lines, last search, active filters and cap. Compare and explain use these prior observations directly. The agent opens the MCP SDK session lazily. Mutations still read current commerce state and require an observed revision. Chat approval state is discarded on follow-ups. Structured state remains process-local and expires with the session. A restart retains the transcript on PostgreSQL but requires a new shortlist and preview.

Model scheduling is scoped to the process and keyed by endpoint and model. Identical concurrent parses share only schema-validated intent extraction. Each caller receives an independent copy. The first request accounts for tokens. Backoff and Retry-After apply to parsing only. No transaction is inside the retry loop. After three attempts or the configured deadline the trace identifies the fallback. The scheduler does not coordinate quotas across replicas.

The optimizer classifies base names independently of size variants. Normal plans use main courses or breakfast dishes. Snacks, drinks, starters, sides and desserts are excluded as whole meals. Explicit dessert plans use desserts. The time-of-day preference uses India time. Within the budget, ETA and eligibility limits, the planner maximizes base-dish variety among retained combinations. Value includes price, rating and preferences. Speed and rating choose among remaining equally varied combinations. Fewer than three distinct plans can result. The unit assumption is not a serving guarantee.

For migration use migrate.py with a protected snapshot and an empty target. The importer verifies integrity and row counts. Database connection pooling is bounded to six connections. A transaction-scoped advisory lock serializes PostgreSQL operations. This favors correctness over write throughput. Session and guest indexes support lookups. The frontend fetches profile and cart together and independently requests discovery and plan data. Only immutable catalogue-derived names, menu indexes and distance calculations are reused. User eligibility is recalculated.

## Voice sessions

The browser owns a short-lived capture session. Each restart invalidates callbacks from the previous capture. Recognition ends before playback. Hiding the page, leaving the dialog or switching settings closes input and cancels playback. A live PCM meter provides the waveform. Native recognition can stream interim text. The optional WAV route submits a completed mono utterance after silence. Server recognition and output require an authenticated session and adapter-specific consent. No recording files are written by the application. The text transcript follows normal chat retention.

Final turns use the existing streaming chat route and per-session lock. The last 64 voice turn IDs reject duplicates within the in-memory session. Recommendation comparisons use ordered commerce results. The interface waits for verified commerce data before narrating sentences. A current preview, its digest, a fresh displayed challenge and high native confidence gate spoken approval. The confirmation ID stays server-side. Low confidence requires a button. Browser metadata and recognition confidence are UX safeguards, not proof of the speaker's identity. Commerce still enforces authenticated ownership, cart binding, expiry, second review, single use and atomic placement. See [voice verification](VOICE.md).
