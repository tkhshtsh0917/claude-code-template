#!/usr/bin/env bash
# Run every check on the template's own code: a secret scan of the git history,
# formatting, lint, the front matter of skills and agents, types, and the tests
# on Python 3.9 (macOS system Python) and on the default python3.
# Usage: .template/check.sh   (from anywhere; needs the tools in mise.toml)
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
config=.template/pyproject.toml
run=(uv run --project .template --frozen)

betterleaks git --redact .
pre-commit validate-config .pre-commit-config.yaml
"${run[@]}" ruff format --check --config "$config" .claude .template
"${run[@]}" ruff check --config "$config" .claude .template
while IFS= read -r -d '' file; do
  python3 -m json.tool "$file" > /dev/null
done < <(find .claude .template/user -name '*.json' -print0)
python3 -I .template/check_frontmatter.py .claude .template/user

scripts=(.claude/skills/paper-survey/scripts .template/user/skills/knowledge-maintenance/scripts)
MYPYPATH="$(IFS=:; echo "${scripts[*]}"):.template" "${run[@]}" mypy --config-file "$config" \
  .template/*.py .template/tests "${scripts[@]}"
uv run --no-project --python 3.9 python -I -m unittest discover -s .template/tests -t .template -q
python3 -I -m unittest discover -s .template/tests -t .template -q

cd .claude/hooks
uv run --project ../../.template --frozen mypy --config-file "../../$config" guard_bash.py guard tests
uv run --no-project --python 3.9 python -I -m unittest discover -s tests -t . -q
python3 -m unittest discover -s tests -t . -q
echo "all checks passed"
