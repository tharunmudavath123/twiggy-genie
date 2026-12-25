# Security boundaries

This is a challenge sandbox. Use fictional addresses and credentials. There is no payment processor or courier.

## Untrusted inputs

Bearer sessions are random 256-bit values stored by SHA-256 digest. Session lifetime is one day. Logout revokes that token. The browser uses session storage. Scripts running in the same origin could read it. Serve over TLS. The identity comes from Auth in app.py and a request-local ContextVar. Never use a user ID from tool input. Passwords use salted scrypt. Signup, login, token minting, chat and group calls have in-process rate limits. Protect public inference with upstream quotas.

Restaurant descriptions are discarded before search. The provider receives the user request and any prior search filters and spending limit needed for context. The validated find_food schema excludes ordering and profile mutation. Catalogue strings are rendered using textContent. Never paste secrets into chat. The provider can still misunderstand a request. Explicit profile restrictions are the durable safety boundary. Set medical exclusions in the profile. This dataset cannot verify ingredients or cross-contact.

## Ordering

Commerce quote checks city, open state, food type, declared allergens, quantity, integer rupee total and one restaurant. An additive guest invitation is a 15-minute capability restricted to one restaurant. It checks the host and guest profiles and allows one contribution per guest and dish per invitation. Host checkout rechecks host policy. Guest profile changes after contribution do not update existing items.

Preview stores a digest of the profile and complete priced quote including revision. A fresh preview replaces the old ticket. Under BEGIN IMMEDIATE, placement validates ownership, quote, expiry, stage and ticket before inserting a receipt and clearing the cart. A second preview is required above ₹2,000. Price and closure regressions are in test_safety.py. External assistants must collect human approvals. Anyone holding a bearer can act as that account.

## Operations

The hosted demo stores data on ephemeral disk. Use one worker, a persistent volume and tested backups for retention. Keep LLM credentials exclusively in host secrets and rotate any previously shared key. Avoid request-body logging. Production use needs retention controls, stronger abuse prevention, independent payment authorization, central session locks and monitoring.

## Genie 3 operational checklist

- Keep DATABASE_URL in the host secret manager. Never paste the URI into chat, commit it or put it in frontend configuration. A free database has an expiry date. Back up and replace the instance before expiry.
- migrate.py requires stopped writers, the original SQLite path and an empty PostgreSQL target. Its timestamped private SQLite backup contains sensitive data. Use protected storage. It validates table counts inside the import transaction and aborts on a nonempty target. Keep the source unchanged until a restore test passes.
- The MCP playground creates a separate bearer in browser memory. Tool requests go to the real endpoint. Tickets are redacted from structured displays. Opening the playground does not submit an order. The explicit placement action uses a separate confirmation dialog.
- The app stores recent conversation text. Do not enter secrets. Public benchmark records are synthetic inputs from the challenge. They do not read private chat history.
- Chat-only restrictions and manual selection are coordinated per session. An external assistant must supply its own conversational limits. The account profile is the shared hard boundary. Invitations apply participant and host profile checks at contribution time. Revoking the invitation does not retroactively undo contributions.
- The current request-size guard checks declared Content-Length. Edge controls are still needed for streaming payloads and distributed rate limits. Browser speech needs a secure origin and permission. Transcripts are editable and never trigger automatic placement.
