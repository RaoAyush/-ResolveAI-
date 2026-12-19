# Evaluation report

The fixed development set contains 91 synthetic English, Hindi and Hinglish requests. It tests the planning graph in mock mode on seeded records. It is a regression suite designed alongside the routing rules. It is not independent evidence of production accuracy or live model quality.

| Metric | Initial | Final |
|---|---:|---:|
| Combined routing, source and fact checks | 84 / 91 | 91 / 91 |
| First intent agreement | 91 / 91 | 91 / 91 |
| Top policy source category | 17 / 20 | 20 / 20 |
| Retrieval Recall@5 by expected category | unmeasured | 20 / 20 |
| MRR@5 by expected category | unmeasured | 1.00 |

The initial scorer compared upper-case PACKING against a normalized lower-case answer. Four correct order results failed that check. The privacy document mentioned human support and sometimes outranked the support document. Title matching now breaks that ambiguity. These changes used the same development set. [Initial results](baseline.json) and [final results](evaluation.json) include the failure IDs, confusion counts and measured latency. The initial run also used hybrid scoring, so this comparison does not isolate the effect of embeddings. Mock vectors use deterministic token hashing. Timing excludes browser rendering, external APIs and business mutations.

The runner checks the first intent, planned route, expected source category and specified facts. Proposed operations are not executed in the evaluation loop. The disposition of a proposal, ticket creation and exact-once execution are tested separately by integration and browser tests. Run from the admin Evaluation page in mock mode or use `python -m app.evaluation.runner` against a seeded development database. The CLI evaluates NovaCart. The queue worker evaluates the requesting admin's tenant.

Further work should use a new held-out set with paraphrases, multiple simultaneous intents, unseen policies and deliberately contradictory evidence. Review Hindi and Hinglish translations manually. Measure action outcomes, valid citations and end-to-end latency independently from routing. No measured customer satisfaction or live-provider accuracy is claimed.
