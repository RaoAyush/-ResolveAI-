# Operations and security

## Local settings

Use the supplied launcher for offline AI development. A native install can also use PostgreSQL 16 with pgvector, Redis, Python 3.12 and Node 24. From the repository root run python setup_env.py once. Edit the database URL, Redis URL and upload path for your own isolated services. Export the server variables to the backend processes only. Do not source an untrusted file as shell code.

From backend, install requirements.lock in a virtual environment. With the environment loaded, run the following.

~~~bash
python -m pip install -r requirements.lock
alembic upgrade head
python -m scripts.seed_demo
python -m scripts.check_providers
uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
~~~

A second backend terminal runs `celery -A app.worker worker -P solo -l INFO`. In a frontend terminal use `npm ci` and `npm run dev`. The Vite proxy forwards /api to 127.0.0.1 port 8000 by default. No provider key belongs in a frontend variable. Live deployments need private server environment variables.

## Optional live checks

Live requests can incur charges. Start with a dedicated development environment and synthetic inputs. Set AI_MODE=live, GROQ_API_KEY and GEMINI_API_KEY on the server. Keep the model fields blank until discovery. Set AI_FALLBACK_ENABLED=false during capability checks to test each provider independently.

1. Run `python -m scripts.check_providers --list` in backend. Choose available Groq and Gemini chat models and a Gemini embedding model supporting query and document tasks.
2. Set GROQ_CHAT_MODEL, GEMINI_CHAT_MODEL, GEMINI_EMBED_MODEL and EMBEDDING_DIM. Run `python -m scripts.check_providers` to check classification, text and both vector paths. Address capability errors before starting the app.
3. For previously seeded mock data use `python -m scripts.reindex novacart` and `python -m scripts.reindex sandbox` with the new settings. The utility embeds before switching vectors in a transaction. If the database started in live mode without seeded documents, upload the five files in backend/sample_data/policies using admin and publish them. Reindex when changing the embedding configuration. A mismatch removes a version from the search candidates.
4. Restart the backend and worker after configuration changes. The optional fallback applies to text generation only. Embeddings use Gemini exclusively. The mock evaluation UI does not run expensive live evaluations.

The Groq SDK handles ambiguous language classification after deterministic routing. Gemini selects a supporting passage for the policy answer. The exact cited text is validated against server-side chunks. Bounded retry and circuit logic handles selected transient errors. AI_HOURLY_CALL_LIMIT limits live calls across the Redis instance. It does not guarantee a currency spending cap. Set limits in both provider accounts. Logs include timing, model, request ID and token counts where supplied. No external monitoring service is required.

## Storage and hosting

The local demo uses a database owner account, loopback ports, development HTTP and synthetic records. Never expose the Vite server publicly. For hosting, use a separate restricted application database role, a migration owner, a dedicated test cluster, HTTPS and same-origin routing for the compiled frontend and API. Restrict admin registration, secrets, worker access and upload storage. Configure exact CORS origins and Secure cookies. Keep development seeds disabled. The Compose file is for local use only.

Maintain encrypted database backups and a synchronized copy of private upload storage. For a managed deployment use a PostgreSQL service profile rather than credentials in command history. Example recovery rehearsal for an empty, isolated target with pgvector available:

~~~bash
pg_dump --format=custom --file=resolveai.dump "service=resolveai_source"
pg_restore --exit-on-error --no-owner --dbname="service=resolveai_restore" resolveai.dump
~~~

Restore matching uploads and verify tenant counts, version configuration, readiness and access isolation before switching traffic. The development build retains conversations and documents until the operator removes them. Retiring a version preserves citation history. No automatic retention expiry or compliance certification is provided. Never use actual customer or payment data.

## Testing

Set DATABASE_URL and REDIS_URL to isolated test services. The backend fixture creates and drops a random test database, uses temporary uploads and runs with mock AI. The PostgreSQL user must be able to create databases and the vector extension. Run `pytest -q`, `ruff check .` and `ruff format --check .` in backend. Export OpenAPI with `python -m scripts.export_schema > ../docs/openapi.json` in a UTF-8 shell. From frontend, use `npx openapi-typescript ../docs/openapi.json -o src/types.ts`, `npm test` and `npm run build`.

Browser tests require a fresh disposable seeded instance with the application and worker running. Set DEMO_PASSWORD in the test process only. From frontend use `npx playwright install chromium` then `npm run e2e`. Set CHROMIUM_PATH if Chromium is installed separately. Tests approve a simulated refund and publish a draft, so use a fresh instance for each full run. Stop ordinary development traffic during testing.
