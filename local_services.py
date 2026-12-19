"""Run a private mock demo on Linux or WSL. No Docker or platform credentials needed."""

import os
import secrets
import signal
import socket
import subprocess as sp
import sys
import time
from importlib.util import find_spec
from pathlib import Path
from urllib.request import urlopen

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent
WORK = ROOT / ".local-demo"
BACK = ROOT / "backend"
WEB = ROOT / "frontend"


def binary(package, path):
    return str(Path(find_spec(package).origin).parent / path)


def launch():
    os.chdir(ROOT)
    os.umask(0o077)
    WORK.mkdir(exist_ok=True)
    for port in (55439, 56380, 8000, 5173):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                sys.exit(f"Port {port} is already in use.")
    config = dotenv_values(".env")
    if not config.get("DEMO_PASSWORD") or not config.get("JWT_SECRET"):
        sys.exit("Generate local settings using setup_env.py first.")
    pwd = WORK / "pgpassword"
    if not pwd.exists():
        pwd.write_text(secrets.token_hex(24))
    password = pwd.read_text().strip()
    redispass = secrets.token_hex(20)
    env = {
        **os.environ,
        "JWT_SECRET": config["JWT_SECRET"],
        "DEMO_PASSWORD": config["DEMO_PASSWORD"],
        "AI_MODE": "mock",
        "APP_ENV": "development",
        "DATABASE_URL": f"postgresql+psycopg://demo:{password}@127.0.0.1:55439/postgres",
        "REDIS_URL": f"redis://:{redispass}@127.0.0.1:56380/0",
        "UPLOAD_DIR": str(WORK / "uploads"),
        "CORS_ORIGINS": "http://localhost:5173",
    }
    pg = Path(binary("pgserver", "pginstall/bin"))
    data = WORK / "database"
    if not data.exists():
        sp.run(
            [
                pg / "initdb",
                "-D",
                data,
                "-U",
                "demo",
                "--auth=scram-sha-256",
                "--pwfile=" + str(pwd),
                "--encoding=UTF8",
                "--locale=C",
            ],
            check=True,
        )
    conf = WORK / "redis.conf"
    conf.write_text(f'bind 127.0.0.1\nport 56380\nrequirepass {redispass}\nsave ""\n')
    children = []

    def start(args, cwd=BACK, settings=env):
        children.append(sp.Popen(args, cwd=cwd, env=settings, start_new_session=True))

    try:
        start(
            [pg / "postgres", "-D", data, "-h", "127.0.0.1", "-p", "55439", "-k", ""],
            WORK,
        )
        start([binary("redislite", "bin/redis-server"), conf], WORK)
        for _ in range(60):
            if any(p.poll() is not None for p in children):
                sys.exit("Database or Redis startup failed.")
            if (
                sp.run(
                    [
                        pg / "pg_isready",
                        "-h",
                        "127.0.0.1",
                        "-p",
                        "55439",
                        "-U",
                        "demo",
                        "-d",
                        "postgres",
                    ],
                    check=False,
                    stdout=sp.DEVNULL,
                ).returncode
                == 0
            ):
                break
            time.sleep(0.25)
        for cmd in [
            ["alembic", "upgrade", "head"],
            [sys.executable, "-m", "scripts.seed_demo"],
        ]:
            sp.run(cmd, env=env, cwd=BACK, check=True)
        start(["uvicorn", "app.main:app", "--host", "127.0.0.1", "--no-access-log"])
        start(["celery", "-A", "app.worker", "worker", "-P", "solo", "-l", "WARNING"])
        start(
            [WEB / "node_modules/.bin/vite", "--strictPort", "--host", "localhost"],
            WEB,
            os.environ.copy(),
        )
        for _ in range(90):
            try:
                for url in [
                    "http://127.0.0.1:8000/health/ready",
                    "http://localhost:5173/",
                ]:
                    with urlopen(url, timeout=2) as response:
                        response.read()
                print(
                    "Ready at http://localhost:5173 · customer1@example.com · DEMO_PASSWORD in .env",
                    flush=True,
                )
                break
            except OSError:
                time.sleep(0.4)
        else:
            sys.exit("Readiness failed")
        if "--smoke" in sys.argv:
            sp.run(
                ["celery", "-A", "app.worker", "inspect", "ping", "--timeout", "5"],
                cwd=BACK,
                env=env,
                check=True,
            )
            return
        while all(p.poll() is None for p in children):
            time.sleep(1)
        sys.exit("A local service stopped.")
    except KeyboardInterrupt:
        pass
    finally:
        for p in reversed(children):
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)
                try:
                    p.wait(timeout=10)
                except sp.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)


if __name__ == "__main__":
    launch()
