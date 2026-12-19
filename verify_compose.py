"""Local Compose acceptance check. Run from Windows or Linux with Python 3.12."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "verification.txt"


def run():
    os.chdir(ROOT)
    checks = []

    def check(*args, cwd=ROOT, env=None):
        display = " ".join(args)
        print(display, flush=True)
        checks.append("RUNNING " + display)
        subprocess.run(args, cwd=cwd, env=env, check=True)
        checks[-1] = "PASS " + display

    try:
        if not (ROOT / ".env").exists():
            check(sys.executable, "setup_env.py")
        config = dict(
            line.split("=", 1)
            for line in Path(".env").read_text().splitlines()
            if "=" in line and not line.startswith("#")
        )
        if config.get("AI_MODE") != "mock" or config.get("APP_ENV") != "development":
            raise ValueError("Use the local development mock configuration.")
        if not config.get("DEMO_PASSWORD"):
            raise ValueError("DEMO_PASSWORD is missing.")
        dc = ["docker", "compose"] if shutil.which("docker") else ["docker-compose"]
        check(*dc, "config", "-q")
        check(*dc, "up", "-d", "--build", "--wait", "--wait-timeout", "240")
        check(*dc, "ps")
        with urlopen("http://localhost:8000/health/ready", timeout=10) as res:
            if json.load(res).get("status") != "ready":
                raise RuntimeError("API readiness failed")
        checks.append("PASS API readiness")
        api = [*dc, "exec", "-T", "backend"]
        check(*api, "ruff", "check", ".")
        check(*api, "pytest", "-q")
        check(*api, "python", "-m", "scripts.check_providers")
        check(
            *dc, "exec", "-T", "worker", "celery", "-A", "app.worker", "inspect", "ping"
        )
        web = ROOT / "frontend"
        suffix = ".cmd" if os.name == "nt" else ""
        npm = "npm" + suffix
        check(npm, "ci", cwd=web)
        check(npm, "test", cwd=web)
        check(npm, "run", "build", cwd=web)
        check("npx" + suffix, "playwright", "install", "chromium", cwd=web)
        check(
            npm,
            "run",
            "e2e",
            cwd=web,
            env=dict(os.environ, DEMO_PASSWORD=config["DEMO_PASSWORD"]),
        )
        checks.append("PASS ResolveAI mock gate")
    except (OSError, subprocess.CalledProcessError, ValueError, RuntimeError) as exc:
        checks.append("INCOMPLETE " + type(exc).__name__)
        print(exc, file=sys.stderr)
        return 1
    finally:
        REPORT.write_text("\n".join(checks) + "\n", encoding="utf8")
        print(REPORT)
    return 0


if __name__ == "__main__":
    sys.exit(run())
