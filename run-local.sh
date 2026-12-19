#!/usr/bin/env bash
# Local development only, x86-64 Linux or Ubuntu on WSL2. Keep the project in ~/.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
[[ $EUID -ne 0 ]] || { echo "Run as a normal Linux user."; exit 1; }
[[ -x .venv/bin/python ]] || python3.12 -m venv .venv
source .venv/bin/activate
if [[ ! -e .env ]]; then python setup_env.py; fi
python -m pip install -q -r backend/requirements.lock pgserver==0.1.4 redislite==6.2.912183
python -m pip check
(cd frontend && npm ci)
exec python local_services.py "$@"
