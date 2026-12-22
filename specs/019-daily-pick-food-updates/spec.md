# Daily meal pick and food updates

## Scope and constraints

Cook Circle’s Today screen should reduce the work of choosing a meal. Lead with one eligible recommendation, expose **Swap meal**, and keep filters and alternatives available. A swap changes the current selection only. It is separate from persistent skip/hide feedback. The existing recommendation and allergy filters remain authoritative. Preserve the existing recipe, cooking, and explicit portion-logging paths. Nutrition totals come from the private food diary and remain neutral and approximate where data is incomplete.

Eligible adult pilot accounts with an opted-in profile can share a food update from Community or Today’s diary. Updates can describe a meal cooked elsewhere or an ordinary food moment. Users type the text themselves. Sharing never loads diary data, targets, household names, or calorie totals. Food updates are visible to followers subject to the existing block and moderation controls, and can use a photo only after the existing scan pipeline approves it. Keep recipe nutrition sharing for existing cook posts separate.

Community and posting switches remain default-off. Do not enable them in production until the project’s moderation, rights, privacy, and operational gates are met. [Cook Circle requirements](../../docs/requirements.md) · [Decisions D-090, D-200, D-205, D-241](../../docs/decisions.md)

## Acceptance and evidence

| ID | Behavior | Evidence |
| --- | --- | --- |
| CC-UX-1 | The first eligible ranked meal appears first. Swap rotates among eligible results without hiding or logging a meal. New filters cannot retain an ineligible selection. | `today-meal-pick.test.ts`, recommendation integration tests, native verification on a device |
| CC-UX-2 | A user can find the private diary from Today and read logged calories without presenting missing nutrition as zero. | Existing diary and nutrition tests, localized screen, device accessibility pass |
| CC-COM-1 | An eligible follower-only post can be created without a cook or diary identifier. An outsider cannot read it, and no private diary data is serialized. | `test_social_posts.py::test_food_update_is_opt_in_and_does_not_project_private_intake`, focused database suite |
| CC-COM-2 | Creation and editing reject empty captions, public visibility, and recipe-macro sharing for food updates. Existing cook posts remain compatible. | API unit and integration tests, migration 0016 constraint |
| CC-COM-3 | Users can find people from an empty Following feed, preview the food-update audience, and use the existing report, block, mute, and delete controls. | Existing community tests and two-account device walkthrough for release |
