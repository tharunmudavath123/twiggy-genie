# Twiggy Genie reliability audit · 26 December 2026

The application changes build on 62995e8245a1. All purchases in this audit were simulated in isolated local databases. [Original 40-intent results and tool traces](reliability-local.json) were captured before committing the branch, so the evaluation harness records the release as unversioned. Historical hosted results are separate.

## Findings and behavior

| Symptom | Cause and correction |
|---|---|
| “Second one” picked Mysore Masala Dosa | The question narrowed two matches but retained the three-row search. The two displayed IDs now form the active ordered list. The second choice in that list is the plain Masala Dosa. Further ties remain questions. |
| “Show more” lost the category | Re-parsing a continuation as a new search lost the page. The agent keeps a deduplicated result window and moves by three. At the end it keeps the last page and says there are no more results in scope. |
| Contextual selections changed budget or matched the wrong shop | A rupee reference could be parsed as a new cap, and a storefront name as a fresh search. Price, restaurant, last, previous and relative choices resolve against visible rows. An ambiguous reference needs a decision. |
| Pronouns prompted for technical IDs | Cart operations now use a sole item or current focus and otherwise present named cart choices. One-step undo validates the revision, current budget and profile. Quantity and group edits supersede stale previews. |
| Pizza and peanut chutney returned unrelated dishes | An empty search term could match everything and failure paths emitted alternatives automatically. Food terms and spelling aliases are now checked against the catalogue. Unknown foods and incompatible profiles produce an explanation. Changing categories requires a new decision. |
| Vegetarian requests for meat gave generic errors | The server reads the authenticated profile for each turn and distinguishes explicit conflicts, open restaurants, geography, allergen labels, budget and delivery constraints. Kitchen cross-contact remains unknown. |
| Named meal requests returned unrelated combos | The optimizer now retains the requested main and shop. Dosa can pair with Medu Vada and North Indian dishes with available rice or paratha within budget. Requested dishes labelled Combo can be selected individually. Meal options can be chosen by position in an empty cart. This dataset has no standalone raita or beverages. |
| Ambiguous cards and stale feedback | Both chat and voice display numbered clarification candidates. Portion labels and diet metadata stay visible. Cart disambiguation uses selection controls. Failed voice requests restore prior cards when no response arrived. The server rechecks revision before writing. |
| Voice approval relied on reading the screen | Native speech now narrates the digits after separate instructions. A spoken approval after completed playback must match the current challenge. Digit separators are normalized. A bare yes does not place a voice order. Reviewed or server transcripts cannot silently approve. |
| Hindi and Telugu next-page commands lost context | Language normalization translated part of the phrase before navigation. Both forms are covered. |
| Speech recognition can drop or substitute words | Low-confidence, truncated and interrupted requests pause for review. Audio accuracy remains an open issue, particularly with small offline models. See below. |

## Catalogue and guardrails

The ID audit covered all 120 restaurants, 25 dishes per restaurant and 3,000 unique dish IDs across six cities. The previous storefront correction includes level-zero dishes. Web names are [mapped by ID](README.md). Display labels preserve the original IDs, price, rating, veg type, quantity and restaurant association. There are 2,032 vegetarian, 775 non-vegetarian and 193 egg entries. All 46 base dish names have an image position. The three sheets were visually inspected. Portions share an illustrative photo and differ by their catalogue label. Image inspection cannot establish ingredients, actual serving size or allergen safety. Identical base dishes may legitimately occur at different shops and prices.

Run sh check.sh with the seeded catalogue, dependencies and Playwright Chromium. The suite uses separate test processes for MCP lifespan isolation.

- 89 general, 18 voice, 63 selection and 120 new audit scenarios passed, totaling **290**. Coverage includes nested choices, two-step edits, corrections, unsupported categories, uncertain speech, a profile change, expiry, cross-user approvals, high-value reviews, simultaneous submissions, stale tickets, group edits, tracking, cancellation, changed restaurant availability and injected descriptions. Provider 429 and network tests used controlled failures. No live provider quota was consumed.
- The official MCP SDK exercised all eight tools through a local HTTP server, including unauthenticated rejection, cancellation and replay rejection. The evaluator endpoint, contract, original fixtures and scoring code are unchanged.
- Chromium ordering checks covered 360, 390, 430, 768, 1024, 1440 and 1920 px. A 390 px controlled native-speech journey completed the nested selection and separate approval without clicks after starting. Keyboard and accessible controls have automated coverage. No full assistive-technology or physical microphone certification is implied.
- **36/40** original intents, zero detected constraint violations, 2.8 calls per task and five confirmed receipts. The local run averaged 184.8 ms, p50 161 ms, p95 401 ms. The previous run on the menu branch also scored 36/40 and averaged 3.2 calls. Different machine load prevents claiming a speedup. No live LLM calls, tokens or inference charges occurred. Rate-limit tests cannot establish a hosted model success rate.
- Cases 15 and 29 request chicken biryani in Delhi and Pune. Neither has a matching open restaurant. Cases 20 and 34 request desserts in Mumbai and Hyderabad, which have no Desserts restaurant in the supplied data. The agent did not substitute unrelated meals to obtain an order preview.

## Measurements in milliseconds

Medians and nearest-rank p95. These samples overlap and cannot be added. Local HTTP used five isolated Uvicorn processes, SQLite, a fresh Bengaluru vegetarian account with peanut excluded and a ₹500 profile limit per journey. One warm-up and four measured journeys per process. UI measurements alternated five runs each at 390 and 1440 px. Some checks ran concurrently. All timings are local and exclude a Render wake-up.

| Stage | Samples | p50 | p95 |
|---|---:|---:|---:|
| Process launch to local readiness, speech disabled | 5 | 891.4 | 1167.7 |
| Warm dosa request | 20 | 80.15 | 92.47 |
| First selection progress event | 20 | 2.27 | 3.43 |
| Selection routing inside agent | 20 | 0.151 | 0.198 |
| Sum of logged MCP tool durations for selection | 20 | 89 | 95 |
| Selection to HTTP cart and preview response | 20 | 97.87 | 107.15 |
| First rendered feedback frame after chat submit | 10 | 12.95 | 27.8 |
| Visible order preview | 10 | 197.15 | 295.1 |
| Cart refresh through composer ready | 10 | 239.95 | 326.6 |
| Search, clarification, selection and separate confirmation over HTTP without human or audio pauses | 20 | 237.33 | 250.79 |
| Local recognition request | 5 | 860 | 1130 |
| Reply synthesis start to playback | 5 | 265 | 316 |
| Last sound to first spoken response | 5 | 2481 | 2680 |
| Last sound through end of reply | 5 | 10946 | 11133 |

The five WAV samples used Chromium file input, Vosk US English and eSpeak at 390 px. The same synthetic “vegetarian food” clip produced three exact transcripts, one “mediterranean food” with no dishes and one “majoritarian food” corrected in review. Timing includes unsuccessful recognition and scripted correction. The original strict WAV check also failed on longer synthetic speech. It was retained. Timing was measured separately and is not an accuracy pass. A private recorded voice excerpt was misheard and paused for review. No private recording was published. The five-sample p95 is the maximum. Actual personal microphone quality, hosted transcription, native mobile devices, production persistence and live LLM cost on this revision remain unverified.

## Competition demonstration

1. Start a fresh Bengaluru vegetarian demo with peanut excluded. Say “Give me a dosa under 300”, then “Masala Dosa”. Point to the two numbered options.
2. Say “Second one”. Verify one plain Masala Dosa. Say “Make it two”, see the budget warning, then “Keep it one”. Wait for the fresh review. Use the current approval phrase or button on the isolated demo.
3. In another session say “Show dosa under 300”, “Show more”, “Last one”, “Remove it”, “Undo that”. Show the same category and the restored item.
4. Ask for pizza, peanut chutney and chicken. Explain why each response avoids a substitution. Show the trace with the unchanged cart.

## Changed files

- agent.py, dialogue.py and selection.py implement search, reference resolution, cart edits and bounded memory.
- app.py, experience.py and speech.py supply profile context, meal handling and speech gates.
- assets/ui.js, assets/explore.js and assets/voice.js synchronize cards and audio.
- audit_tests.py, voice_check.py and check.sh extend verification.
- README.md, ARCHITECTURE.md, RELIABILITY.md and reliability-local.json document the changes and evidence.
