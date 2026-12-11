#!/usr/bin/env bash
set -euo pipefail
project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
if [ ! -x .venv/bin/python ]; then
  printf '%s\n' 'Python virtual environment not found. See the README setup steps.' >&2
  exit 1
fi
if [ "$#" -eq 0 ]; then set -- new; fi
exec .venv/bin/python -m backend.demo "$@"
