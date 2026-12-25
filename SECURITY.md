# Security boundaries

This is a challenge sandbox. Use fictional addresses and credentials. There is no payment processor or courier.

## Untrusted inputs

Bearer sessions are random 256-bit values stored by SHA-256 digest. Session lifetime is one day. Logout revokes that token. The browser uses session storage. Scripts running in the same origin could read it. Serve over TLS. The identity comes from Auth in app.py and a request-local ContextVar. Never use a user ID from tool input. Passwords use salted scrypt. Signup, login, token minting, chat and group calls have in-process rate limits. Protect public inference with upstream quotas.

Restaurant descriptions are discarded before search. Only the user request reaches the provider. The validated find_food schema excludes ordering and profile mutation. Catalogue strings are rendered using textContent. Never paste secrets into chat. The provider can still misunderstand a request. Explicit profile restrictions are the durable safety boundary. Set medical exclusions in the profile. This dataset cannot verify ingredients or cross-contact.

## Ordering

Commerce quote checks city, open state, food type, declared allergens, quantity, integer rupee total and one restaurant. An additive guest invitation is a 15-minute capability restricted to one restaurant. It checks the host and guest profiles and allows one contribution per guest and dish per invitation. Host checkout rechecks host policy. Guest profile changes after contribution do not update existing items.

Preview stores a digest of the profile and complete priced quote including revision. A fresh preview replaces the old ticket. Under BEGIN IMMEDIATE, placement validates ownership, quote, expiry, stage and ticket before inserting a receipt and clearing the cart. A second preview is required above ₹2,000. Price and closure regressions are in test_safety.py. External assistants must collect human approvals. Anyone holding a bearer can act as that account.

## Operations

The hosted demo stores data on ephemeral disk. Use one worker, a persistent volume and tested backups for retention. Keep LLM credentials exclusively in host secrets and rotate any previously shared key. Avoid request-body logging. Production use needs retention controls, stronger abuse prevention, independent payment authorization, central session locks and monitoring.
