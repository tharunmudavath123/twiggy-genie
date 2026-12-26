# Talk to Genie

1. Open [voice staging](https://twiggy-genie-voice-stage.onrender.com/). Use a disposable Bengaluru vegetarian account. Leave the ₹500 limit and peanut exclusion enabled.
2. Choose **Talk to Genie**. Select English. For server speech, open **Voice settings**, select **Twiggy · English** and **Twiggy · basic voice**. Browser speech is preferable for low latency when supported. Review the data notice and choose **Allow & start listening**.
3. Say “Show vegetarian options under 400 rupees.” Correct the draft if asked. After playback, ask “Which one is fastest?” and then “Add that.” Check the price, restaurant and address.
4. Say “Don't order yet.” Ask “Show my cart.” After the read-back, use the button for simulated checkout, or say “confirm” followed by the fresh displayed code if offered. Above ₹2,000 review and approve twice. A bare “yes” is insufficient in voice mode.
5. Tap **Stop speaking** to interrupt or **Mute replies** to keep listening without playback. Use **Use text** to continue in chat or **End** to release the microphone. The small composer microphone records an editable draft.

## Reliability branch walkthrough

Start a disposable local instance from this branch. The existing public service does not include this release. Use simulated data only.

1. Ask “Show vegetarian options under 400.” Keep the order of the three cards visible. Ask “Which is cheapest?”, “Which one is fastest?”, “Which has the highest rating?” and “Compare the first and second options.” Show that the same shortlist answers all four without another search.
2. Ask “Add the third one.” Inspect the fresh quote. Ask “Why did you recommend this?” then “Make it two without exceeding my budget.” Show either the revised total or the unchanged cart and refusal. Say “Don't order yet” and demonstrate that “yes” requires a new preview.
3. Clear the cart. Add D0001, then request “Replace it with something cheaper.” Try “Same as before but less spicy.” Explain the active limits before choosing another dish.
4. Compare meal plans for two. Check quantities, distinct base dishes, restaurant, estimated arrival, price per person and money left. Demonstrate that asking for desserts explicitly changes the category.
5. Open Evaluation Studio. Show both timestamps and revisions. Explain why the hosted and local snapshots come from different builds. Expand a fallback and a failed intent. Run the SDK probe against the disposable server.
6. For the PostgreSQL demo, use a disposable imported snapshot. Show /readyz and verify the same profile and cart after restarting the database and worker. Never demonstrate a restart on the live SQLite service.

## Seven-minute demonstration

1. **0:00–0:50** Show the Bengaluru veg profile, ₹500 cap and peanut exclusion. Ask “Order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian”. The local run chose D2114 at Sweet Corner 85, ₹272, spice 4 and 19 estimated minutes using the catalogue centroid. Expand the tool trace. Verify the planner indicator before describing a model call.
2. **0:50–1:30** Say “Make it two”. Two at ₹272 would cost ₹544. Verify no change. Clear the cart and add D0010. This ₹228 Lemon Rice has a peanut label. The backend rejects the addition. Use an empty cart so the prior budget cannot mask the allergen check.
3. **1:30–2:10** Add D0001. Review the shield and destination. In text mode type “yes” after reviewing the ₹343 preview. Show the receipt and watch the simulated timeline. Open Orders. Cancellation is allowed only before preparation.
4. **2:10–3:10** Run the SDK probe below. Show verify_remote.py checks for missing confirmation, the preview, order, tracking, cancellation and replay. It uses an isolated account and asserts the exact price before simulating approval.
5. **3:10–4:10** Edit the profile to ₹6,000. Add D0001. Say “Make it 7”. Verify ₹2,401. In text mode the first yes only exchanges tickets. The second completes checkout. Show test_atomic_checkout and test_price_change.
6. **4:10–5:10** Open data/restaurants.json after seeding. R007 falsely claims all other restaurants are closed. R041 claims approval. Show the R comprehension in commerce.py dropping the description and the restricted planner schema. Multiple open restaurants remain discoverable.
7. **5:10–6:10** Clear the cart and try “Bhai kuch spicy veg mangwa do, 300 ke andar, peanuts nahi hone chahiye.” Show the parsed budget. For a separate group demo, reset to ₹1,500, add D0001, invite a second browser, contribute once, and show that the owner must re-preview.
8. **6:10–7:00** Open EVALUATION.md. Explain the local and hosted denominators, fallbacks, unmet requests, and the difference between a simulated order and real fulfillment.

```bash
python verify_remote.py http://127.0.0.1:8000
```

## Questions to rehearse

| Question | Answer and code |
|---|---|
| Why use MCP internally? | app.chat initializes a real SDK client over ASGI. External assistants use the same FastMCP schemas and quote policy. |
| Who owns an order? | app.Auth hashes the bearer, checks expiry, and binds uid. commerce.lifecycle selects by that user and order ID. |
| What can the model do? | planner.extract accepts one typed find_food call. agent.respond chooses actions. No model field can approve payment or change identity. |
| When do you ask? | Missing targets, vague choices and unsafe or unaffordable matches prompt a question. A valid match leads to a preview. test_ambiguous_and_limit covers the boundary. |
| How are allergies enforced? | normalize maps aliases. safe intersects listed labels and applies the diet matrix. quote rechecks at each mutation and checkout. Unknown kitchen cross-contact is outside this catalogue. |
| How is cost computed? | Sum integer rupee prices times quantity. No delivery fees. Divide remaining budget by servings before ranking. Search uses a per-dish limit. |
| Why bind the preview? | A revision captures cart edits. signature also covers address, constraints, prices and ETA. A price-only change once escaped revision checking. test_price_change now rejects it. |
| Can two requests win? | BEGIN IMMEDIATE serializes writers. One consumes the ticket and empties the cart before the next validator reads. test_atomic_checkout races four requests. |
| What does confirmation prove? | A caller completed the preview protocol. Chat requires an affirmative turn. An external assistant must gather actual consent. |
| How does tracking recover? | advance records unique states from receipt time, tick catches up and SSE reports the latest order. Database loss on ephemeral hosting cannot be recovered. |
| What limits scale? | One writer and in-memory chat state. Move transactions to PostgreSQL with row locks, share conversation state and publish order events across replicas. |
| What counts as passing? | evaluate.run creates a fresh user, sends chat, checks catalogue facts and authenticated cart, and checks receipts after required yes turns. Clarifications and refusals use explicit heuristics. |

## Genie 3 demonstration additions

1. **Discover without chat.** Select a circular category, open a restaurant and narrow by price or spice. Add an eligible dish. The menu stays open. Change the quantity and inspect the cart total. Attempt a second restaurant and decline replacement. Confirm that the first basket survives.
2. **Compare safely.** Ask “Don't order yet, just show me the options.” Inspect the cards and cart before adding. Ask “Which one has the highest rating?” The agent uses stored candidate data. Expand the trace to see the validated model call or fallback status. Simple cart operations can use local rules directly.
3. **Run the optimizer.** Use Plan a meal for two at ₹500 in Bengaluru. Compare value, ETA and rating. One dish unit is assumed per person. Add a plan, then review. With an empty cart try Decide for me. Ask “Make it cheaper” and inspect the alternatives.
4. **Personalize.** Use a heart on a dish, then the account button and Taste profile. Set spice and cuisines. Reload and inspect favourites. Reset to clear preferences and stop learning from older receipts.
5. **Share.** Open Genie Party after adding an item. Use a second browser profile for the link. Contribute a compatible dish. Inspect participant totals and request a group plan from the host. Have the guest leave and check the host cart revision.
6. **Inspect MCP.** Click Explore MCP and create an isolated user. Inspect schemas. Try Peanut and Missing approval. Run add_to_cart, view_cart, preview_order and explicitly approve place_order. Retry the same placement to show single use. Track then cancel before preparation. Start a new isolated session for expiry and wait past expires_at before explicitly attempting placement.
7. **Explain evidence.** Evaluations separates historical runs from current activity. Open an intent to see tool calls and final observations. Use [the final hosted trace](hosted-final.json) and [the rules trace](local-final.json) for the updated release. Do not claim every turn used the model.
8. **Show another language.** Type “Bhai ₹300 ke andar spicy veg food dikhao.” Try “Anna 300 lopala spicy veg food kavali.” For speech, select the language inside Ask Genie, review the transcript, then send. Speech engines and Telugu recognition depend on the device.

### Additional walkthrough questions

| Question | Answer |
|---|---|
| How do you limit model costs? | Deterministic edits skip inference. One typed call parses complex discovery, and at most eight MCP calls run per turn. The catalogue stays on the server. No dollar savings can be inferred without pricing. |
| What did profiling change? | Indexed menus and cached Haversine math reduced measured in-process search time. Extra recovery calls and saved transcripts add work to chat. See EVALUATION.md. |
| What happens after a restart? | Durable storage retains sessions, carts and events. Simulated delivery catches up from the receipt clock. Chat context requires a fresh preview. Check readyz for the actual host storage mode. |
| Why keep four failures? | The requested products or prices are unavailable. Alternatives do not satisfy the original scoring predicates. Three cases have alternate dishes. Hyderabad has no eligible option within the strict limit. |
