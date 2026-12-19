# Local modular monolith

Keep transactions in FastAPI services. SQLAlchemy sessions run parameterized SQL against PostgreSQL so composite foreign keys and row locks can be tested directly. Redis holds short rate windows and brokers Celery tasks. Vite proxies same-origin requests to avoid exposing browser credentials to additional origins. Access tokens stay in memory. Refresh replay invalidates the family, including access through the corresponding session. Concurrent browser tabs can consequently require a fresh login.

Compose targets disposable local demos. The database owner currently also runs the API and creates temporary databases for integration tests. Separate migration, test and restricted application roles are necessary before hosting. Celery runs the evaluation jobs. Policy ingestion is synchronous for the local deployment.
