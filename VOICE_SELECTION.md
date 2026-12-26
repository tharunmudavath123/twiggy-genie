# Voice selection verification · 26 December 2026

This revision builds on efe9a2df4df2. No production or existing staging database was used.

## What changed

The old ordinal handler focused a dish and asked again. A named choice could reach restaurant search, and a positive response could enter checkout handling before resolving the dish. Browser callbacks could also lose earlier segments. In a Bengaluru vegetarian session with a peanut restriction and a ₹500 profile limit, “first one” previously left the cart empty. With the new resolver, “first one” and “dusra wala add karo” use the corresponding visible ID. “I want Masala Dosa” asks which portion when more than one matches. “Yes” can choose a clearly focused item. Checkout still requires a separate reviewed approval or eligible spoken challenge, with an additional step above ₹2,000.

| Files | Responsibility |
|---|---|
| selection.py, agent.py | Closed vocabulary for references, name and portion matching, clarification, session phases, budget and replacement handling |
| app.py, commerce.py, experience.py | Session snapshots, cart revisions, timing, manual edit invalidation and complementary meal items |
| speech.py | Selection versus approval, confidence checks and optional offline Whisper |
| index.html, assets/voice.js, assets/voice.css | Numbered cards, preview during speech, review controls, accumulated segments, adaptive timing and opt-in interruption |
| selection_tests.py, voice_check.py, voice_fixture.py, check.sh | API, browser and audio coverage |
| VOICE.md, VOICE_SELECTION.md | Release notes and demonstration |

The session token scopes conversational memory. Server restarts require a fresh review because active checkout credentials are excluded from the saved snapshot. The same database must remain available for restoration. Separate logins have separate conversational context. A profile limit always bounds the conversation budget. A fresh dish search can use its own cap while the final cart is checked as a whole.

## Local checks

Run sh check.sh with the project's Python dependencies, Playwright and Chromium installed after python seed.py. Use a disposable environment. The suite uses temporary SQLite and no model key. 89 original tests, 18 voice tests and 58 new tests passed. The official MCP client exercised all eight tools on loopback. Layout and ordering checks covered 360, 390, 430, 768, 1024, 1440 and 1920 px. The controlled speech journey verified segmented and repeated events, a second-card selection, cart, approval and receipt at 390 px. Simulated recognition events do not establish microphone accuracy.

The unchanged 40-intent local benchmark completed 36 tasks with zero detected constraint violations and five confirmed receipts. Cases 15 and 29 lack open chicken biryani in Delhi and Pune. Cases 20 and 34 lack eligible desserts in Mumbai and Hyderabad. See [catalogue evidence](EVALUATION.md). No model usage or hosted success rate is inferred.

## Timing in milliseconds

Twenty warm local TestClient selections after one warm-up used fresh sessions and a separate dosa query before each choice. The five rotating phrases were “First one”, “Option three”, “I'll take the second one”, “Pehla wala” and “Go with Mysore Masala Dosa”. Every measured turn called view_cart, add_to_cart and preview_order once each. Recognition and playback used a separate five-run 390 px Chromium WAV experiment with Vosk US English 0.15, local synthesis and a vegetarian search. The table uses median and nearest-rank p95. For five samples p95 is the maximum. These timings overlap.

| Measurement | p50 | p95 |
|---|---:|---:|
| Selection routing inside agent | 0.070 | 2.005 |
| Sum of reported MCP tool durations | 95.5 | 107 |
| Selection POST through completed response | 108.22 | 124.29 |
| Speech recognition request | 1236 | 1288 |
| Start of reply synthesis to playback | 282 | 530 |
| Last input sound to first spoken reply | 2996 | 3338 |
| Last input sound through end of reply | 11497 | 11839 |

A previous successful selection latency is unavailable because the original flow did not complete the same action. The WAV experiment includes silence detection and any scripted review. To reproduce, set VOICE_FIXTURE to a 16 kHz mono WAV saying “Show me vegetarian food”, enable the local server adapters documented in VOICE.md and run VOICE_ROUNDS=5 python voice_fixture.py. Use REVIEW_ONLY=1 for an uncertain clip.

## Recorded speech and limits

Small Vosk US English returned confidence below 0.61 on four private excerpts. The Indian English model also missed the dish in the relevant selection. The optional offline Tiny.en model recovered “masala dosa” in two clips with a short food vocabulary hint, but missed the budget in a search clip. A recorded selection replayed through Chromium paused for review with both US Vosk and offline Whisper. The private media and model weights are excluded.

To test offline Whisper, install faster-whisper==1.2.1 separately and set LOCAL_WHISPER_PATH to an existing CTranslate2 Tiny.en directory before starting the server. Choose server English. This replaces Vosk for that worker and requires review for every transcript. Unset the variable to return to Vosk. No model downloads occur at request time. Memory and speed on free hosting are unverified.

The opt-in interruption detector measures sustained audio energy. Background noise can trigger it and early words can be clipped while recognition restarts, so review the next transcript. Physical microphones, mobile operating systems, hosted Whisper, production PostgreSQL and live LLM execution were outside these isolated checks.

## Competition demo

1. Use a fresh Bengaluru vegetarian demo account with a ₹500 limit and peanut excluded. Open Talk to Genie.
2. Say “Hey Jenny, show dosas under 300.” Check the dish numbers, prices and delivery times.
3. Say “I want Masala Dosa.” If asked for the portion, say “Large”. Alternatively start with “First one”. Verify one item and the preview.
4. Say “Make it two.” Show the budget warning, then say “Keep it one.” Read the refreshed total.
5. Use the visible approval button after review or speak the current confirmation challenge when enabled. Show the receipt and tracking. Use only isolated demo accounts.

## Further isolation checks

The final local 40-intent rerun averaged 151.6 ms with p50 136 ms and p95 301 ms. An isolated PostgreSQL 16.2 server and application process restarted between “show dosas under 300”, “first one” and “show my cart”. Readiness reported postgres each time. The second turn used the original list and produced a ₹272 preview. The third recovered the same cart and generated a new preview. Production remains unchanged.

The controlled voice journey was repeated at all seven widths. A parallel 1024 px run timed out while observing a transient speaking state after checkout. It passed alone. The test now starts interruption audio only after observing playback.
