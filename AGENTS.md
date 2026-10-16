# CookCircle — agent rules

Product: household pantry + private calorie/macro logging.
Project principles: .specify/memory/constitution.md
Delivery plan: docs/task-list.md · Decision log: docs/decisions.md

- Read docs/requirements.md and the relevant ADR before changing a domain.
- Use requirement IDs and acceptance criteria in plans and PR descriptions.
- Preserve private user scope and shared household scope separately.
- Never infer eating from cooking or pantry quantity from a receipt.
- Never let AI override restrictions, permissions, nutrition math or stock locks.
- Use Decimal quantities, reviewed conversions and versioned nutrition snapshots.
- All shared stock mutations require authorization, idempotency and a DB transaction.
- Generate the TypeScript client from OpenAPI; do not hand-edit generated types.
- Use synthetic fixtures; never put real food diaries, receipts or secrets in context.
- Add meaningful tests for authorization, inventory, nutrient and API behavior changes.
- Run the documented checks relevant to the touched module and report actual results.
- Do not claim a test passed if it did not run.
- Keep changes within the specified release cycle and avoid speculative infrastructure.
- Flag destructive migrations, new data uses, content-rights changes and production
  deployment to the accountable human owner under the repository release policy.
- Log every non-trivial product or architecture decision in docs/decisions.md (next free D-number);
  update the task's status in docs/task-list.md when it changes.
