# Privacy & Security Requirements Checklist: Social Circle release 1

**Purpose**: Test whether the privacy and security requirements for Share, Circles and Gatherings are complete, clear and consistent before implementation and privacy review.
**Created**: 2026-12-21
**Feature**: [spec.md](../spec.md) · [plan.md](../plan.md) · [data-model.md](../data-model.md)

> Ownership: these items are for the reviewer. `[x]` means the reviewer judged the *requirement* well written. It does not mean the code is done. `/speckit-implement` reads these markers and never changes them.

## Requirement Completeness

- [ ] CHK001 - Are the data fields that may appear on each new post kind (photo, cooking tonight, cooking this week) explicitly listed, with everything else excluded? [Completeness, Spec §FR-006, Data model §public_activities]
- [ ] CHK002 - Is it specified who can see a circle's member list, and whether blocked people are hidden from it? [Completeness, Contract §Circles]
- [ ] CHK003 - Are requirements defined for what a link guest sees before and after host approval (title, time, neighbourhood, guest list, slots)? [Completeness, Spec §FR-014a, §FR-018]
- [ ] CHK004 - Is the visibility of the gathering guest list (who sees whom) specified for host, accepted, pending and waitlisted guests? [Gap, Data model §gathering_guests]
- [ ] CHK005 - Are notification payload contents for circle and gathering events specified so that addresses and dietary notes are never included? [Completeness, Research §R9]
- [ ] CHK006 - Are rate-limit requirements defined for invite-link creation and redemption, separately from general social writes? [Gap, Constitution §Security]

## Requirement Clarity

- [ ] CHK007 - Is "neighbourhood" defined precisely enough (free text versus a controlled coarse area) to prevent a host from entering an exact address there? [Ambiguity, Spec §Assumptions, §FR-018]
- [ ] CHK008 - Is the address purge trigger unambiguous for gatherings without an end time? [Clarity, Research §R7]
- [ ] CHK009 - Is "Friends" defined consistently as approved followers for both the post audience and the invite pickers? [Clarity, Research §R1]
- [ ] CHK010 - Is the invite link lifetime (default 7 days) and the neutral error wording specified? [Clarity, Research §R5]

## Requirement Consistency

- [ ] CHK011 - Are the expiry rules for cooking cards consistent across feed, profile, direct link, comments and reactions? [Consistency, Spec §FR-003a, Research §R3]
- [ ] CHK012 - Do the food-update rules from D-241 (followers only) stay consistent with the new audience picker that offers Public? [Conflict, Spec §FR-005, D-241]
- [ ] CHK013 - Are block semantics consistent between circles (content hidden both ways) and gathering chats (messages filtered between blocked guests)? [Consistency, Spec §FR-011, Research §R8]

## Scenario & Edge Case Coverage

- [ ] CHK014 - Are requirements defined for what happens to a member's past circle posts when they leave or are removed? [Gap, Spec §FR-010]
- [ ] CHK015 - Are requirements defined for a circle being deleted while gatherings linked to it are upcoming? [Gap, Data model §gatherings]
- [ ] CHK016 - Is the behaviour specified when a host blocks an accepted guest (address access, chat membership, slot claims)? [Coverage, Spec §Edge Cases]
- [ ] CHK017 - Is the behaviour specified when a gathering is cancelled (address retention, chat state, notifications)? [Gap, Contract §Gatherings]
- [ ] CHK018 - Are requirements defined for account deletion of a host or guest (tombstones, address and note removal)? [Gap, PRD gap 15]
- [ ] CHK019 - Are requirements defined for redeeming an invite link for a circle that is already full or deleted? [Coverage, Spec §User Story 2]

## Non-Functional & Compliance

- [ ] CHK020 - Is the data retention for dietary notes after a gathering specified (for example, deleted with the address)? [Gap, Constitution §II]
- [ ] CHK021 - Are moderation requirements (watch list, report, hold) specified for circle names, gathering titles and details? [Completeness, Data model §circles, §gatherings]
- [ ] CHK022 - Is it specified that analytics and logs exclude addresses, dietary notes and invite tokens? [Gap, Constitution §II]
- [ ] CHK023 - Are attestation requirements (enforced or log-only) stated for circle and gathering writes, consistent with posting? [Consistency, PRD FR-13]

## Notes

- Items CHK004, CHK014, CHK015, CHK017, CHK018, CHK020 and CHK022 point to gaps. The planned defaults are recorded in tasks.md, then in decisions D-248 onward when implemented.
