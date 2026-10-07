#!/usr/bin/env bash
file=$(jq -r '.tool_input.file_path // empty')
case "$file" in
  *packages/api-client/src/generated/*)
    echo "Generated client: run make generate-client instead of editing." >&2; exit 2 ;;
  *services/api/migrations/versions/*)
    if git ls-files --error-unmatch "$file" >/dev/null 2>&1 && git log origin/main --oneline -- "$file" 2>/dev/null | grep -q .; then
      echo "Merged migration: write a new forward migration." >&2; exit 2
    fi ;;
esac
exit 0
