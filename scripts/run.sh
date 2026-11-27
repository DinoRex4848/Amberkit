#!/usr/bin/env bash
# Starts Amberkit from the development environment. Extra arguments are passed on,
# for example: scripts/run.sh serve --token dev
set -euo pipefail
cd "$(dirname "$0")/.."
exec .venv/bin/amberkit "$@"
