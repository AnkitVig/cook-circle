#!/usr/bin/env bash
file=$(jq -r '.tool_input.file_path // empty')
case "$file" in
  *.py) [ -d services/api ] && uv run --directory services/api ruff format "$file" && uv run --directory services/api ruff check --fix "$file" ;;
  *.ts|*.tsx|*.json) [ -d node_modules ] && pnpm exec prettier --write "$file" ;;
esac
exit 0
