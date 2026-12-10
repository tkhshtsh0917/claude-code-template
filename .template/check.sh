#!/usr/bin/env bash
# Run every check on the template's own code: formatting, lint, types, and the
# hook tests on Python 3.9 (macOS system Python) and on the default python3.
# Usage: .template/check.sh   (from anywhere; needs uv)
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
config=.template/pyproject.toml
run=(uv run --project .template --frozen)

"${run[@]}" ruff format --check --config "$config" .claude/hooks
"${run[@]}" ruff check --config "$config" .claude/hooks
while IFS= read -r -d '' file; do
  python3 -m json.tool "$file" > /dev/null
done < <(find .claude -name '*.json' -print0)

cd .claude/hooks
uv run --project ../../.template --frozen mypy --config-file "../../$config" guard_bash.py guard tests
uv run --no-project --python 3.9 python -I -m unittest discover -s tests -t . -q
python3 -m unittest discover -s tests -t . -q
echo "all checks passed"
