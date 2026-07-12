#!/usr/bin/env bash
# Meridian's focused Optimization A/B/C runner.
set -euo pipefail

cd "$(dirname "$0")"
source .venv/bin/activate

mode="${1:-main}"
shift || true

if [[ "$mode" == "main" ]]; then
  python -m pytest -q
  python -m src.optimization smoke
fi

python -m src.optimization "$mode" "$@"

echo "Results: eval_results/optimization-v1/summary.md"
echo "Raw logs: logs/optimization-v1/"
