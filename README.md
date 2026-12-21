# twiggy-genie
AI-powered food ordering platform using Model Context Protocol (MCP), featuring conversational ordering, personalized recommendations, dietary and allergen guardrails, secure checkout, and real-time order tracking.

## Run the prototype

Use Python 3.12 in the repository root. In GitHub Codespaces run these commands in the terminal.

```bash
python -m pip install -r requirements.txt
python seed.py
python -m uvicorn app:app --host 0.0.0.0 --port 8000
```

Open port 8000 in the Ports tab. For local use open http://127.0.0.1:8000. The seed script downloads and verifies the three JSON files from the challenge archive. No model key is needed. A temporary Bengaluru vegetarian profile starts with a ₹500 budget and peanut exclusion. Use Account to sign up or log in.

Try “Order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian”, then “yes” and “track order”. Orders are simulated. The status advances every 12 seconds. Only listed allergens are checked. If coordinates are absent, the ETA approximates the delivery location using the average restaurant coordinates in the selected city.

## MCP access

In a second terminal, create an isolated evaluation user.

```bash
curl -X POST http://127.0.0.1:8000/api/eval/token -H 'Content-Type: application/json' -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Set the Streamable HTTP URL to http://127.0.0.1:8000/mcp and the Authorization header to Bearer followed by a space and the returned token. Tokens expire after 24 hours. Keep them private. For a remote client, serve over HTTPS and set MCP_HOSTS to a comma-separated list including localhost:*,127.0.0.1:* and the exact public hostname.

Use search_restaurants and get_menu to find a dish. Use add_to_cart and view_cart to edit and review. Call preview_order and display the result. Only after approval pass confirmation_id to place_order. Above ₹2,000 pass the first ID to preview_order as previous_confirmation_id after the first approval, then request a second approval. Track with track_order and cancel before preparation with cancel_order.

## Verification and limitations

Run `python smoke.py` with the local server running. It creates test accounts and simulated orders. It checks MCP discovery through the official client, chat ordering, user isolation, high-value checkout, stale confirmations and replay.

This is an early build. Chat uses a rule-based planner with limited phrasing. The full challenge evaluation, model integration and public deployment are pending. Run a single worker because chat context is in memory. SQLite needs persistent storage. Before public deployment add abuse limits, session cleanup and deployment-specific origin controls.
