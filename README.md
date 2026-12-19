# ResolveAI · NovaCart support platform

Local portfolio project for Ayush Yadav. One React application serves customers, support agents and administrators. FastAPI, LangGraph, PostgreSQL with pgvector, Redis and Celery run locally. The default demo uses deterministic fixtures. Groq and Google Gemini are the only external AI options. No real payments, email delivery or order fulfilment.

## Start without Docker

Use a regular user account on x86-64 Linux with Python 3.12, its venv module, Node.js 24 and npm. For Windows 11, use an Ubuntu 24.04 WSL2 terminal in VS Code. Install Linux versions of Python and Node inside WSL. Keep the extracted project in the Linux home directory, such as ~/resolveai. Use the directory containing this README. Internet access is needed for dependency installation. No API key is needed.

~~~bash
cd ~/resolveai
python3.12 --version
node --version
bash run-local.sh
~~~

If Ubuntu is missing venv, install python3.12-venv using the Ubuntu package manager. The first run installs packages, creates a private .env, initializes a local PostgreSQL cluster, applies migrations, seeds fictional data and starts the services. Wait for the Ready message. Visit [NovaCart](http://localhost:5173) and [Swagger](http://127.0.0.1:8000/docs). Use localhost for the web app because the refresh cookie requires the configured origin.

**Sign in using the generated DEMO_PASSWORD in .env.** Open that file locally in VS Code. Keep it private. Select NovaCart and use a login below. Use separate browser profiles for customer and agent to keep their cookies separate.

| Role | Login | Starting point |
|---|---|---|
| Customer | customer1@example.com | Four orders, support chat and My tickets |
| Other customer | customer2@example.com | Different order references |
| Agent | agent1@example.com | Queue, human takeover and review |
| Admin | admin1@example.com | Policies, rules, users, audit and evaluation |

A second store named Sandbox has overlapping logins and order references. Registration creates only customers. Use synthetic data. The two stores have 44 orders in total. Two fictional support tickets are seeded for NovaCart.

Press Ctrl+C to stop. The launcher uses ports 5173, 8000, 55439 and 56380. Keep .local-demo and .env together. Re-running the launcher preserves the database. The launcher always selects mock mode. For a quick startup and shutdown check run `bash run-local.sh --smoke`. For subsequent starts without reinstalling packages use `source .venv/bin/activate && python local_services.py`. The launcher uses bundled Linux development servers. Windows-native execution and WSL integration have not been tested.

## Five-minute walkthrough

1. Sign in as customer1. Open NC-1001 and check its status. Start a new support chat. Ask “Mera order NC-1001 kaha hai?” then “What is your return policy?” Expand the source for the 14-day rule.
2. Send “Delivery note NC-1001: Leave at reception”. Review the proposed value and confirm it. Return to the order detail to see the saved note. A different example is “Contact preference: sms”.
3. Send “Refund NC-1003”. Open the ticket. No money moves. The refund amount comes from the order. NC-1002 is shipped and cannot be cancelled.
4. Sign in as agent1 in another browser profile. Claim that reference, take over, review the conversation, enter a reason and approve. Execution is a separate click. Send a reply, move to IN PROGRESS, then RESOLVED. Rate the case as the customer.
5. Sign in as admin1. Upload a short TXT document with the sentence “Gift wrapping uses cotton.” Publish the draft. Ask “What is your gift wrapping policy?” in an AI-owned chat. Open the audit and run the mock evaluation.
6. Try NC-1005 from customer1. The server checks ownership. An unsupported question can be escalated with Request a human. A human takeover suspends automated chat decisions.

[Orders](docs/orders.png) · [Mobile chat](docs/chat.png) · [Confirmation and escalation](docs/proposal.png) · [Agent console](docs/agent.png) · [Policy management](docs/admin.png)

## Developer guide

- [Architecture and lifecycle](docs/architecture.md)
- [Tests and acceptance checklist](docs/implementation-checklist.md)
- [Evaluation and limitations](docs/evaluation.md)
- [Provider configuration, operations and security](docs/operations.md)
- [OpenAPI export](docs/openapi.json) and [source manifest](MANIFEST.txt)
- [Original requirements](docs/specification.md) retained for traceability. The checklist records actual implementation coverage.

## Docker option · verification deferred

Use Docker Desktop with Linux containers. Run the following from the project directory in PowerShell. Skip the first command if .env already exists.

~~~powershell
py -3.12 setup_env.py
docker compose config -q
docker compose up -d --build --wait --wait-timeout 240
docker compose ps
Invoke-RestMethod http://localhost:8000/health/ready
docker compose exec -T backend pytest -q
docker compose logs --tail 60 backend worker
~~~

On Bash use python3.12 for the setup script and `curl -fsS http://localhost:8000/health/ready` for readiness. The Compose database and direct demo database are separate. Avoid running them simultaneously. Stop Compose with `docker compose down` and preserve named volumes. The automatic checker `python verify_compose.py` also installs Chromium and exercises synthetic mutations, so use it on a fresh disposable demo. The Docker daemon was unavailable during development. These commands and CI require separate container verification.
