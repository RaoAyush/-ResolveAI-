import os
import secrets
import subprocess
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, make_url, text


@pytest.fixture(scope="session")
def api(tmp_path_factory):
    import sys

    assert "app.db" not in sys.modules, (
        "Import database modules only after test isolation"
    )
    url = make_url(os.environ["DATABASE_URL"])
    name = "test_" + uuid.uuid4().hex
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text("CREATE DATABASE " + name))
        try:
            os.environ.update(
                DATABASE_URL=url.set(database=name).render_as_string(
                    hide_password=False
                ),
                APP_ENV="test",
                UPLOAD_DIR=str(tmp_path_factory.mktemp("files")),
                CORS_ORIGINS="http://localhost:5173",
                AI_MODE="mock",
                DEMO_PASSWORD=secrets.token_hex(16),
                JWT_SECRET=secrets.token_hex(32),
            )
            subprocess.run(["alembic", "upgrade", "head"], check=True)
            from app.db import engine
            from app.main import app
            from scripts.seed_demo import seed

            seed()
            seed()
            with TestClient(
                app, client=(name, 1234), headers={"origin": "http://localhost:5173"}
            ) as c:
                yield c
            engine.dispose()
        finally:
            conn.execute(text("DROP DATABASE " + name + " WITH (FORCE)"))
