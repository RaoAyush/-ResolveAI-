# ResolveAI implementation and acceptance

Single integrated local build. Tests ran directly on Linux with Python 3.12, PostgreSQL 16.2 and pgvector, Redis, Celery, Node 24 and Chromium. A clean extraction also completed the Docker-free startup smoke test. Docker execution is deferred by request. Live credentials were not supplied. No public deployment was attempted.

| Verification | Evidence |
|---|---|
| 20 pytest checks, Ruff formatting and lint, dependency and mock provider checks | [Backend](logs/backend.txt) |
| 1 Vitest check, TypeScript and production bundle | [Frontend](logs/frontend.txt) |
| 5 Playwright flows | [Chromium](logs/browser.txt) |
| Fresh development service startup | [Launcher](logs/local-startup.txt) |
| Queued evaluation completed | [Celery](logs/worker.txt) |
| Prior Docker socket failure | [Compose](logs/compose.txt) |

## Original acceptance matrix

| # | State | Coverage |
|---|---|---|
| 1 | DONE | JWT authentication, customer-only registration, expiry, credential replay and logout |
| 2 | DONE | Tenant and customer restrictions for orders, tickets, conversations and review actions |
| 3 | DONE | Active version retrieval, 14-day return policy, draft and retired exclusion, tenant filters |
| 4 | DONE | No matching source produces an abstention and a human case |
| 5 | DONE | Seeded order status, ownership and follow-up reads |
| 6 | DONE | Delivery note confirmation, receipt replay and rejection |
| 7 | DONE | Expired, mismatched and stale confirmations, rule changes and concurrent requests |
| 8 | DONE | Separate agent approval and simulated execution, extra amount field denied, repeated execution returns receipt |
| 9 | DONE | Shipped cancellation denied and review confined to an assigned agent in the tenant |
| 10 | DONE | Human requests, takeover, messages with automated replies suspended and release |
| 11 | PARTIAL | User and document injection fixtures, extra-field validation and deterministic operation checks. Broader adversarial testing pending |
| 12 | PARTIAL | Mock timeout, retry, malformed JSON, invalid vector and failed ingestion tests. No live outage testing |
| 13 | DONE | Draft upload, parsing, publication, replacement, retirement, reindex, corrupt and oversized rejection |
| 14 | PARTIAL | Invalid cursors, rate limits, forbidden access, SQL-like strings and origin checks. React escapes text. Exhaustive stored-XSS checks pending. REST polling replaces WebSockets |
| 15 | PARTIAL | Role login, mobile width, citations, confirmation, takeover, simulated approval and execution, admin publish and evaluation. Wider responsive and accessibility checks pending |
| 16 | PARTIAL | Clean Linux direct startup verified. Docker startup, hosted CI and live provider checks unverified |

## Scope and known limits

- The application is a local portfolio MVP. Business operations are simulated. The worker runs evaluation jobs. Ingestion is synchronous with bounded file parsing. No OCR, payments, real commerce or email integrations.
- The graph selects one route per turn. Mixed sensitive requests escalate. It does not execute a multi-step chain of independent business tasks. Message receipts and domain rows provide persistence. Context carryover is intentionally narrow.
- Rule checks cover the return window and selected business toggles. Semantic consistency checks for arbitrary policy prose remain limited. Generic uploaded policies return source extracts. The seeded translations cover common topics only.
- The UI uses bounded lists and polling. Some older items require API pagination. The agent draft is an editable template. No autonomous message sending occurs during takeover.
- Provider token usage is logged when available. The admin dashboard aggregates workflow performance. It does not compute exact spend by provider. No universal provider cost guarantee or full production security review.
- The Vite build printed ignored dependency use-client directives. It completed successfully. Native Windows, WSL2, Docker, hosted CI and live API behavior require separate checks.
