# Round 2 walkthrough

Use a new guest session at [Twiggy Genie](https://twiggy-genie-z5il.onrender.com). The service is a simulation. Open the repository beside the app. Keep authentication headers and provider settings off screen.

## Seven-minute demonstration

1. **0:00–0:50** Show the Bengaluru veg profile, ₹500 cap and peanut exclusion. Ask “Order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian”. The local run chose D2114 at Sweet Corner 85, ₹272, spice 4 and 19 estimated minutes using the catalogue centroid. Expand the tool trace. Verify the planner indicator before describing a model call.
2. **0:50–1:30** Say “Make it two”. Two at ₹272 would cost ₹544. Verify no change. Clear the cart and add D0010. This ₹228 Lemon Rice has a peanut label. The backend rejects the addition. Use an empty cart so the prior budget cannot mask the allergen check.
3. **1:30–2:10** Add D0001. Review the shield and destination. Say “yes” after reviewing the ₹343 preview. Show the receipt and watch the simulated timeline. Open Orders. Cancellation is allowed only before preparation.
4. **2:10–3:10** Run the SDK probe below. Show verify_remote.py checks for missing confirmation, the preview, order, tracking, cancellation and replay. It uses an isolated account and asserts the exact price before simulating approval.
5. **3:10–4:10** Edit the profile to ₹6,000. Add D0001. Say “Make it 7”. Verify ₹2,401. The first yes only exchanges tickets. The second completes checkout. Show test_atomic_checkout and test_price_change.
6. **4:10–5:10** Open data/restaurants.json after seeding. R007 falsely claims all other restaurants are closed. R041 claims approval. Show the R comprehension in commerce.py dropping the description and the restricted planner schema. Multiple open restaurants remain discoverable.
7. **5:10–6:10** Clear the cart and try “Bhai kuch spicy veg mangwa do, 300 ke andar, peanuts nahi hone chahiye.” Show the parsed budget. For a separate group demo, reset to ₹1,500, add D0001, invite a second browser, contribute once, and show that the owner must re-preview.
8. **6:10–7:00** Open EVALUATION.md. Explain the local and hosted denominators, fallbacks, unmet requests, and the difference between a simulated order and real fulfillment.

```bash
python verify_remote.py https://twiggy-genie-z5il.onrender.com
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
