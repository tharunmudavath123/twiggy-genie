# Acceptance plan

| Rubric | Change or retain | Evidence gate |
|---|---|---|
| Auth and model 10 | Retain scrypt and expiring sessions, validate original IDs, normalize aliases and locations | Signup, logout, profile and ownership tests |
| Commerce 15 | Replace approximate distance with Haversine, persist simulated transitions, expose filters and receipts | Clock, cancellation and price tests |
| MCP 20 | Preserve the eight typed FastMCP tools, extend the external SDK probe | Check auth, discovery, menu and complete checkout |
| Agent 20 | Retain the bounded tool planner, enforce explicit edit limits and show evidence | Test ambiguity and multistep chat, separate model and local runs |
| Guardrails 15 | Bind previews to fresh quote and profile, prevent stale approvals, filter injected descriptions | Race, tamper and policy regression tests |
| Evaluations 10 | Replay every original text through chat, compare server receipts and violations | Archive baseline, traces, CSV and percentiles |
| Engineering 10 | Single worker, Docker, browser tests, CI, deployment checks and walkthrough | Run local release suite, then remote probe |
| Bonus | Keep speech, group invitations, Hinglish and meal-time picks | Exercise browser and group flow, document limitations |
