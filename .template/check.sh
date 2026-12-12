#!/usr/bin/env bash
# Run every check on the template's own code: a secret scan of the git history,
# the names of tracked files, formatting, lint, the front matter of skills,
# agents and rules, types, and the tests on Python 3.9 (macOS system Python)
# and on the default python3.
# The tool environment is synced from the lockfile once, up front (failing if
# the lockfile no longer matches pyproject.toml); the checks then run with
# --no-sync, so no check changes it along the way.
# Usage: .template/check.sh   (from anywhere; needs the tools in mise.toml)
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
config=.template/pyproject.toml
uv sync --project .template --locked --quiet
run=(uv run --project .template --frozen --no-sync)

# The tools come from PATH; say so when they are not the versions mise.toml pins
# (a Homebrew copy earlier on PATH, for example), since scan results can differ.
pinned() { sed -n "s/^$1 = \"\(.*\)\"$/\1/p" mise.toml; }
for tool in betterleaks pre-commit uv; do
  found="$("$tool" --version 2>&1 | head -1 || true)"
  case "$found" in *"$(pinned "$tool")"*) ;; *) echo "warning: $tool on PATH reports '$found'; mise.toml pins $(pinned "$tool")" ;; esac
done

betterleaks git --redact .
pre-commit validate-config .pre-commit-config.yaml
# File names that must never be committed, checked on every tracked file (CI runs no git hook).
pre-commit run personal-or-secret-files --all-files
"${run[@]}" ruff format --check --config "$config" .claude .template
"${run[@]}" ruff check --config "$config" .claude .template
while IFS= read -r -d '' file; do
  python3 -m json.tool "$file" > /dev/null
done < <(find .claude .template/user -name '*.json' -print0)
python3 -I .template/check_frontmatter.py .claude

MYPYPATH=.template "${run[@]}" mypy --config-file "$config" .template/*.py .template/tests
uv run --no-project --python 3.9 python -I -m unittest discover -s .template/tests -t .template -q
python3 -I -m unittest discover -s .template/tests -t .template -q

cd .claude/hooks
uv run --project ../../.template --frozen --no-sync mypy --config-file "../../$config" guard_bash.py guard tests
uv run --no-project --python 3.9 python -I -m unittest discover -s tests -t . -q
python3 -m unittest discover -s tests -t . -q
echo "all checks passed"
