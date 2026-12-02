#!/usr/bin/env bash
# Sets up a development environment on Linux: Python env, frontend, build.
# Safe to run again at any time.
set -euo pipefail
cd "$(dirname "$0")/.."

# Always use this project's own .venv, even if UV_PROJECT_ENVIRONMENT is set
# globally for another project.
export UV_PROJECT_ENVIRONMENT="$PWD/.venv"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Amberkit needs $1. $2" >&2; exit 1; }; }
need uv "Install it from https://docs.astral.sh/uv/getting-started/installation/"
need npm "Install Node.js 20 or newer from https://nodejs.org/"

echo "--- Python environment"
uv sync --extra desktop --extra runtime --extra convert --extra vsjetpack

echo "--- Frontend packages"
(cd frontend && npm ci)

echo "--- Building the interface"
(cd frontend && npm run build)

echo
echo "Ready. Start Amberkit with: scripts/run.sh"
