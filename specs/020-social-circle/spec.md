# Feature Specification: Social Circle

**Feature Branch**: `020-social-circle`

**Created**: 2026-12-21

**Status**: Draft

**Input**: User description: "Social Circle (PRD Appendix Part 2, FR-14 to FR-19, tests T53–T64, decisions D-242 to D-247, task-list E19). One Share button (Snap what I made / What I'm cooking tonight or this week, suggested from plan but user-confirmed or manual / Plan a gathering / Import a reel); audience picker Circle / Friends / Public with Friends default and preview; private invite-only circles; gatherings (potluck, lunch, dinner) with date/time/place, RSVP + waitlist, who-brings-what, host-only dietary notes, address only to accepted guests, event chat via E18; home pop-ups and supper clubs (free, suggested contribution text, public near-me list for verified hosts at neighbourhood level, request-to-join); reel-style full-screen discovery feed of photos, recipes and reel links ranked by taste and pantry match with button alternatives; Instagram reel import storing only the link and the user's typed text, private credited recipe card, optional oEmbed metadata. Must be intuitive for older and younger users. Everything behind default-off switches."

**Sources**: [PRD Appendix Part 2](../../docs/requirements.md) (FR-14 to FR-19, T53–T64) · [Decisions D-242 to D-247](../../docs/decisions.md) · [Task list E19](../../docs/task-list.md). Builds on specs 012, 013, 014, 015 and 018.

## Clarifications

### Session 2026-12-21

- Q: When a guest taps Going on a regular gathering, are they auto-accepted or does the host approve? → A: Directly invited guests (from Friends or a circle) are accepted when they tap Going; guests who arrive through an invite link wait for host approval; pop-up guests always need approval.
- Q: Do "Cooking tonight" and "My week" posts expire? → A: Yes. Tonight cards leave feeds after 24 hours and week cards after 7 days, unless the author taps "Keep on my profile". Photo posts do not expire.
- Q: What does this release build? → A: User Stories 1–3 (Share and audience, Circles, Gatherings). Stories 4–6 (Discovery feed, Reel import, Home pop-ups) are specified here but built in a later release.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Share what I made or what I'm cooking, with the right people (Priority: P1)

A home cook taps one big **Share** button and chooses **Snap what I made** (photo plus a short caption, as on Instagram) or **What I'm cooking** (tonight or this week). For "What I'm cooking", the app offers a ready-made card from their meal plan or today's pick. The cook can edit it, remove dishes or type their own instead. Each step asks one plain question. The last step asks "Who should see this?" with three large choices: one of my **Circles**, **Friends** (pre-selected) or **Public**. A preview shows exactly what others will see before the cook confirms.

**Why this priority**: sharing is the core habit the rest of the social circle depends on. Without an easy, safe way to post, circles, gatherings and the discovery feed have no content.

**Independent Test**: one account shares a photo and a "cooking tonight" card to Friends. A follower sees both, a non-follower sees neither, and nothing was visible before the author confirmed.

**Acceptance Scenarios**:

1. **Given** a user with a meal plan for tonight, **When** they open What I'm cooking, **Then** a suggested card appears, editable, and nothing is visible to anyone until they tap Share (T53).
2. **Given** the user removes one dish from the suggestion, **When** they share, **Then** the removed dish never appears in the post (T53).
3. **Given** any new post, **When** the audience step opens, **Then** Friends is pre-selected and Public is never pre-selected (T54).
4. **Given** a post shared to a circle, **When** a non-member requests it, **Then** it is not found (T54).
5. **Given** any shared post, **When** its content is inspected, **Then** it contains no calorie intake, targets, pantry quantities or household name (T55).
6. **Given** a cooking-tonight card, **When** it is shown, **Then** it never states or implies that anyone ate the meal.
7. **Given** a tonight card shared 25 hours ago without "Keep on my profile", **When** anyone loads a feed or the profile, **Then** it is not shown.

---

### User Story 2 - Circles for my potluck crew and lunch club (Priority: P1)

A user creates a private circle such as "Sunday Potluck Crew". They invite friends from their Friends list, or send a private invite link through messages to someone not yet on CookCircle. Members see the circle's own feed of posts, recipes and gatherings. Anyone can leave at any time, and the owner or an admin can remove a member.

**Why this priority**: circles are where small, trusted groups come back every week, and they are the natural home for gatherings.

**Independent Test**: create a circle, invite one friend and one link guest, post to the circle, then remove a member. Removed members lose access immediately.

**Acceptance Scenarios**:

1. **Given** a member leaves or is removed, **When** they open the circle, its posts or its gatherings, **Then** access is refused immediately (T56).
2. **Given** an invite link, **When** it is redeemed once, expires, or is opened by someone the inviter has blocked, **Then** a second or blocked redemption fails (T57).
3. **Given** a circle reaches its member cap, **When** another person tries to join, **Then** they are told the circle is full.
4. **Given** any circle post, comment or member, **When** a member opens its menu, **Then** Report, Mute and Block are available.

---

### User Story 3 - Plan a potluck, lunch or dinner (Priority: P2)

A host picks **Plan a gathering**, chooses potluck, lunch or dinner, and sets date, time, place and an optional guest limit. They invite friends, a circle, or anyone by private link; link guests sign up to reply. Guests answer Going, Maybe or Can't go; when full, new Going replies join a waitlist. The host lists dish slots (main, side, dessert, drinks) and guests claim one and can attach a recipe. Guests can choose to tell the host about dietary needs for this gathering only. Accepted guests see the exact address; everyone else sees only the neighbourhood. Each gathering has its own group chat.

**Why this priority**: gatherings turn online sharing into real meals together, which is CookCircle's main difference from Instagram, and private invite links are the main growth loop.

**Independent Test**: host a potluck with three slots and a limit of 2 guests; three guests reply Going. Two are accepted, one is waitlisted, and only the accepted guests can see the address.

**Acceptance Scenarios**:

1. **Given** a guest who joined through a forwarded invite link and replied Going, **When** the host has not yet approved them, **Then** they see the neighbourhood only; a directly invited guest who replies Going sees the address straight away (T58).
2. **Given** a guest who has not been accepted, **When** they view the gathering, **Then** they see the neighbourhood but not the exact address (T58).
3. **Given** a gathering that ended more than 7 days ago, **When** anyone views it, **Then** the exact address is no longer stored or shown (T58).
4. **Given** a guest shares a dietary note, **When** another guest views the gathering, **Then** the note is not visible; only the host sees it (T59).
5. **Given** a full gathering, **When** a Going guest cancels, **Then** the first waitlisted guest is offered the place and notified.
6. **Given** a dish slot already claimed, **When** another guest tries to claim it, **Then** they are told it is taken and can choose another.

---

### User Story 4 - Discover what to cook in a full-screen feed (Priority: P2)

A user opens **Discover** and swipes up through full-screen photo posts, recipe cards and imported reel links. Each card shows why it is there, for example "You have 6 of 8 ingredients" or "Popular in your circle". Large **Next** and **Previous** buttons do the same as swiping. Nothing that conflicts with the user's allergies or exclusions is ever shown.

**Why this priority**: the discovery feed is the reel-style, Instagram-like hook the owner asked for. Because it knows the user's pantry, it turns browsing into cooking.

**Independent Test**: a user with a peanut exclusion and rice in their pantry opens Discover. No item contains peanuts, rice dishes rank higher, and every swipe action works with buttons.

**Acceptance Scenarios**:

1. **Given** a viewer's exclusions, **When** the feed loads, **Then** no item violates them (T62).
2. **Given** a screen-reader or switch user, **When** they use the feed, **Then** every swipe action has a labelled button equivalent (T62).
3. **Given** any feed ordering, **When** items are ranked, **Then** calories are never used as a sort, and paid or affiliate status never affects the order.

---

### User Story 5 - Import an Instagram reel as a recipe (Priority: P3)

A user sees a cooking reel on Instagram and shares the link to CookCircle, or pastes it. CookCircle asks them to paste or type the caption, ingredients and steps. It turns the ingredients into a private recipe card in **My recipes**, with nutrition estimates where possible and a credit line "Original reel by @handle" linking back. If the user shares it, the post carries the link and their own notes, never a copy of the video.

**Why this priority**: it is a strong acquisition and save-to-cook loop, but it depends on a platform terms review and is not needed for the social core.

**Independent Test**: import a reel link with typed ingredients, with the optional metadata service switched off. A private card is created, credits the link, and no media from the reel is stored.

**Acceptance Scenarios**:

1. **Given** any reel import, **When** it completes, **Then** no video, image or audio from the reel has been downloaded or stored (T63).
2. **Given** the optional metadata service is not configured, **When** a user imports a reel, **Then** the import still works with only the user's text (T63).
3. **Given** a new imported card, **When** it is created, **Then** it is private and shows the original creator link (T64).
4. **Given** an ingredient line the app is unsure about, **When** the card is built, **Then** the user is asked to confirm it, and unmatched lines mark nutrition as incomplete.

---

### User Story 6 - Host a home pop-up or supper club (Priority: P3)

A home cook runs a small pop-up dinner, nook or speakeasy-style supper club from home. They create a gathering of type **pop-up** with a menu, an allergen and ingredients note, a seat count and, optionally, a suggested contribution shown as text. No payment happens in the app. Pop-ups are invite-only by default. Verified hosts who confirm they follow local rules can list a pop-up publicly. It then appears in a **Near me** list with neighbourhood-level location only. Guests request a seat, and the host approves before the address is revealed.

**Why this priority**: it opens a distinctive community and creator category, but it carries legal and safety exposure and needs counsel review before launch.

**Independent Test**: an unverified host cannot list publicly. A verified host's public pop-up shows only the neighbourhood, and the address is released only to approved guests.

**Acceptance Scenarios**:

1. **Given** a public pop-up, **When** anyone views the listing, **Then** no coordinates or exact address are exposed (T60).
2. **Given** a host who is not verified or has not attested, **When** they try to list publicly, **Then** they are refused with a plain explanation (T60).
3. **Given** a pop-up that reaches the report threshold or receives a safety report, **When** that happens, **Then** it is removed from public listing until staff review it (T61).
4. **Given** any pop-up page, **When** a guest views it, **Then** it states that CookCircle does not certify food safety.

---

### Edge Cases

- A meal-plan item is removed or the plan changes after a "cooking tonight" card is shared. The post keeps only what the author confirmed and never updates itself.
- A user tries to share to a circle they have just left, or that was deleted. The share is refused, and the audience step asks again.
- An invite link is forwarded to someone else. It is single-use, so only the first redeemer joins, and blocked users are refused.
- Two guests claim the last dish slot or the last seat at the same moment. Exactly one succeeds, and the other is told what happened.
- A host cancels or changes the date or address of a gathering. Accepted guests are notified, and a changed address goes only to accepted guests.
- A host blocks a guest who has already been accepted. The guest loses access to the address and the gathering chat.
- A user with no pantry, no preferences and no friends opens Discover. The feed still shows broadly popular, eligible items and a prompt to add pantry items or find friends.
- A reel link is not an Instagram link, is malformed, or points to a deleted reel. The user gets a plain message and can still save their typed recipe.
- Text with the largest system font size, a screen reader, reduced motion, and French (fr-CA) on a small screen: nothing clips, and every action is reachable.
- Any of the five switches is turned off while users are mid-flow. The feature disappears gracefully with a plain message, and saved drafts are kept.

## Requirements *(mandatory)*

### Functional Requirements

**Share flow and audience (PRD FR-14, D-242)**

- **FR-001**: The app MUST offer one Share entry point listing four labelled choices: Snap what I made, What I'm cooking, Plan a gathering, Import a reel.
- **FR-002**: Users MUST be able to share a photo with a caption, using only images that have passed the existing image safety checks.
- **FR-003**: The app MUST be able to suggest a "What I'm cooking" card (tonight or this week) from the household meal plan or today's pick. Users MUST be able to edit, remove items from, or replace the suggestion, or enter dishes manually.
- **FR-003a**: Tonight cards MUST leave all feeds and profiles 24 hours after sharing and week cards 7 days after sharing, unless the author chose "Keep on my profile". Photo posts MUST NOT expire.
- **FR-004**: Nothing MUST become visible to others until the author explicitly confirms, and the author MUST see a preview of exactly what will be shown.
- **FR-005**: Every post MUST have an audience of one circle, Friends or Public. Friends MUST be pre-selected and Public MUST never be pre-selected.
- **FR-006**: Posts, circles, gatherings and pop-ups MUST NOT contain or reveal intake, targets, weight, pantry quantities or household name.
- **FR-007**: Cooking-plan posts MUST NOT state or imply that a meal was cooked or eaten.

**Circles (PRD FR-15, D-243)**

- **FR-008**: Users MUST be able to create private, invite-only circles with owner, admin and member roles and a member cap (150 proposed).
- **FR-009**: Owners and admins MUST be able to invite people from their Friends list or with a single-use, expiring private link that requires sign-up.
- **FR-010**: Circle content MUST be visible to current members only. Leaving or removal MUST revoke access immediately.
- **FR-011**: Report, mute and block MUST be available on every circle surface, and a block MUST hide each person's content from the other within shared circles.
- **FR-012**: There MUST be no public directory or search of circles in this release.

**Gatherings (PRD FR-16, D-244)**

- **FR-013**: Hosts MUST be able to create a potluck, lunch or dinner with title, date and time, place, optional guest limit and optional dish slots.
- **FR-014**: Hosts MUST be able to invite from Friends, from a circle, or with a private link. Link guests MUST sign up before replying.
- **FR-014a**: A guest invited directly (from Friends or a circle) MUST be accepted when they reply Going, up to the guest limit. A guest who arrived through an invite link MUST wait for host approval. Pop-up guests MUST always wait for host approval.
- **FR-015**: Guests MUST be able to reply Going, Maybe or Can't go. Going replies beyond the guest limit MUST join a waitlist in order, and a freed place MUST go to the first waitlisted guest.
- **FR-016**: Guests MUST be able to claim one open dish slot at a time and optionally attach a recipe. A slot MUST have at most one claimant.
- **FR-017**: Guests MAY share a dietary note for a single gathering. It MUST be visible only to that gathering's host and MUST NOT be drawn from private nutrition goals.
- **FR-018**: The exact address MUST be shown only to accepted guests and the host, and MUST be deleted 7 days after the gathering ends. Everyone else sees the neighbourhood only.
- **FR-019**: Each gathering MUST have a group conversation for the host and accepted guests, with the same safety controls as existing friend chat.
- **FR-020**: Guests MUST be notified when a gathering's time, place or status changes, within the existing notification limits.

**Home pop-ups (PRD FR-17, D-245)**

- **FR-021**: Hosts MUST be able to mark a gathering as a pop-up with a menu, seat count, allergen and ingredients note, and optional suggested contribution text. The app MUST NOT take or process payment.
- **FR-022**: Pop-ups MUST default to invite-only. Public listing MUST require staff verification of the host and the host's attestation that they follow local food and home-business rules.
- **FR-023**: The public Near me list MUST show neighbourhood-level location only. Guests MUST request a seat, and the address MUST be released only after host approval.
- **FR-024**: A safety report, or reports reaching a set threshold, MUST pause the public listing until staff review.
- **FR-025**: Every pop-up page MUST state that CookCircle does not certify food safety.

**Discovery feed (PRD FR-18, D-246)**

- **FR-026**: The app MUST provide a full-screen, vertical discovery feed of photo posts, recipe cards and imported reel links, with Next and Previous buttons equivalent to swiping.
- **FR-027**: Items that violate the viewer's allergies or exclusions, or come from blocked or muted people, MUST be removed before any ranking.
- **FR-028**: Ranking MUST reflect taste, pantry match and social closeness. It MUST show a short reason on each card and MUST NOT use calories, paid placement or affiliate signals.
- **FR-029**: User video uploads MUST NOT be offered in this release.

**Reel import (PRD FR-19, D-247)**

- **FR-030**: Users MUST be able to import an Instagram reel by sharing or pasting its link, and supply the caption, ingredients and steps as their own typed or pasted text.
- **FR-031**: The system MUST store only the link and the user's text. It MUST NOT download, store, rehost or scrape any video, image or audio from the reel.
- **FR-032**: Imported ingredients MUST go through the existing community-recipe ingredient review: uncertain lines need confirmation, and unmatched lines mark nutrition incomplete.
- **FR-033**: The imported recipe card MUST be private by default and MUST credit and link the original reel. Sharing MUST post the link and the user's own notes only.
- **FR-034**: Creator name, title and thumbnail MAY be shown when an approved official metadata service is configured, within that service's display terms. The import MUST work fully without it.

**For everyone (PRD Part 2 usability, constitution VIII)**

- **FR-035**: Every step of every flow MUST ask one plain-language question, use word labels on buttons, and offer a button for every gesture.
- **FR-036**: Tap targets MUST be at least 48 pt with high contrast, and screens MUST work at the largest system text size, with a screen reader, with reduced motion and in fr-CA.
- **FR-037**: Each area (circles, gatherings, pop-ups, discovery, reel import) MUST be behind its own server switch, off by default, and MUST disappear gracefully when switched off.

### Key Entities *(include if feature involves data)*

- **Post (extended)**: an existing community post gaining a *kind* (photo, cooking-now, cooking-this-week, gathering link, reel link) and an *audience* (a circle, Friends or Public). It holds only what the author confirmed.
- **Circle**: a private group with name, description, owner and member cap. It owns its posts and gatherings.
- **Circle membership**: a person's role in a circle (owner, admin or member) and when they joined. It is removed on leave or removal.
- **Invite link**: a single-use, expiring token tied to a circle or gathering and to its creator.
- **Gathering**: a potluck, lunch, dinner or pop-up with host, title, time, neighbourhood, exact address (deleted 7 days after the end), guest limit and status.
- **Reply (RSVP)**: a guest's Going, Maybe or Can't go, with acceptance and waitlist position.
- **Dish slot**: a named course (main, side, dessert, drinks) with at most one claimant and an optional linked recipe.
- **Dietary note**: a guest's optional, gathering-specific note, readable by the host only.
- **Pop-up details**: the menu, allergen note, seat count, suggested contribution text, listing mode (invite-only or public), host verification and attestation.
- **Imported recipe card**: a private recipe built from the user's text, with the source reel link and credit, plus optional display-only metadata.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In usability testing, at least 9 of 10 participants aged 60 or over and 9 of 10 aged 18–25 share a photo, join a circle and reply to a gathering without help.
- **SC-002**: A first-time user can share a photo to Friends in under 60 seconds and create a gathering with dish slots in under 3 minutes.
- **SC-003**: Zero posts, circle, gathering or pop-up views expose intake, targets, weight, pantry quantities or household name across the full privacy test set.
- **SC-004**: Zero discovery feed items violate the viewer's exclusions across the full safety test set.
- **SC-005**: Zero reel imports store any media from the source platform.
- **SC-006**: In the pilot, shared meals per weekly active user (cooks shared plus gatherings held plus pop-up seats filled) reach the target set at the Cycle 3 gate. Proposed: at least 1 per week.
- **SC-007**: In the pilot, at least 30% of gatherings include at least one guest who joined through a private invite link (proposed target, to validate).
- **SC-008**: The address of a gathering or pop-up is never available to a non-accepted guest, and it is gone from storage 7 days after the gathering in 100% of cases checked.

## Assumptions

- Friends means approved followers, reusing the existing follow and follow-request model; no separate friends list is introduced.
- Photos reuse the existing image upload and safety scan pipeline. Gathering chat reuses existing friend chat and its switches.
- The circle member cap of 150, the waitlist behaviour and the pop-up report threshold are starting values the owner can tune.
- "Neighbourhood" means a coarse area (such as the first three characters of a Canadian postal code or a named district), never coordinates.
- Hosts are verified by staff through the existing verification process. A host attestation is a recorded statement, not a legal check by CookCircle.
- Recurring gatherings, paid tickets, video upload, maps with pins, public circle directories, cheat or flex meals, snap-to-pantry recognition, store ordering, price comparison and budgets are out of scope for this feature (PRD Part 2 "parked").
- **This release builds User Stories 1–3** (FR-001 to FR-020, FR-035 to FR-037). User Stories 4–6 (FR-021 to FR-034) stay specified for a later release.
- All areas launch only after the revised Cycle 3 gate, a privacy review, and counsel review of pop-ups (FR-17) and reel import (FR-19).
