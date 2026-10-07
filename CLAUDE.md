@AGENTS.md

## Feature workflow (Spec Kit)
- Every feature goes through: /speckit-specify → /speckit-clarify → /speckit-plan → /speckit-checklist
  → /speckit-tasks → /speckit-analyze → /speckit-implement → /speckit-converge.
- Specs cite PRD IDs (FR-xx, Txx) from docs/requirements.md. Never invent requirements the PRD lacks; ask.
- The constitution in .specify/memory/ outranks everything except the human owner.
- Implement in stages; run `make verify` after each stage and report the actual results.
- Ask the privacy-reviewer agent to review any diff touching auth, pantry, intake, analytics or logging.
- Never edit packages/api-client/src/generated/**, merged migrations, or Spec Kit-managed files.
- Never read .env files or connect MCP tools to production.

## Commands
make setup | make dev | make test-api | make test-mobile | make generate-client | make verify
