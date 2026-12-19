"""Generate local secrets once. Never replace an existing environment."""

from pathlib import Path
from secrets import token_hex

root = Path(__file__).parent
with (root / ".env").open("x", encoding="utf8") as f:
    for line in (root / ".env.example").read_text().splitlines():
        if line in ("JWT_SECRET=", "DEMO_PASSWORD="):
            line += token_hex(32 if line.startswith("JWT") else 12)
        print(line, file=f)
