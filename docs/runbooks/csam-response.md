# CSAM response runbook

> **DRAFT. Counsel must complete this before Cycle 3.** It is a placeholder that describes what
> the software does today. It is not legal advice and it is not an approved procedure. Nobody may
> enable public user media (`social.posting.enabled`, published avatars or recipes) until counsel
> has signed off this runbook and a CSAM provider adapter is live (D-064, D-132).

## What the system does automatically

When a configured `CsamScanner` reports a match (`services/api/src/cookcircle_api/media/jobs.py`):

1. **No exposure.** No variant is written, and the quarantine copy is deleted. The asset is set to `scan_state = 'blocked'` and stays `private`. No endpoint can serve it.
2. **Evidence preserved.** The original bytes and a `manifest.json` (asset id, owner id, purpose, sha256, upload and detection times, provider and provider reference) are copied to the restricted bucket (`storage_restricted_bucket`, under `evidence/{asset_id}/`). Routine purge jobs never touch this path.
3. **Account suspended.** `profiles.status` is set to `suspended`, so every authenticated request returns 403. Media the account had already published is withdrawn from the public bucket.
4. **Audit.** `audit_events` rows record `media.csam_match` and `account.suspend`. Only admin and trust & safety staff can read them.
5. **Report obligation recorded.** The `trust_safety.csam_report_required` job writes an audit row with status `awaiting_manual_report`. **It does not file a report.**

## What a person must do (TO COMPLETE WITH COUNSEL)

- [ ] Who is on call for trust & safety, and how the error log `trust_safety.csam_report_required` pages them.
- [ ] Reporting obligations and deadlines. Canada: Cybertip.ca under the Act respecting the mandatory reporting of Internet child pornography by persons who provide an Internet service. United States: NCMEC CyberTipline (18 U.S.C. § 2258A) if serving the US. Confirm which apply, what content each report needs, and the deadlines.
- [ ] Who may access the restricted bucket. Use a named-person access list, MFA and an access log. Staff must never view the content unless counsel says the law requires it.
- [ ] How long evidence is kept and how it is preserved after a report, and when deletion is allowed.
- [ ] Rules on telling the user: whether the account holder may be informed, and when.
- [ ] Handling a false positive: who may lift a suspension, and the audit trail required.
- [ ] Requests from law enforcement: the contact point and the verification steps.
- [ ] Staff wellbeing and support.

## Related

- `specs/009-media-pipeline/spec.md`, D-064, D-091, D-132.
- Requirements appendix, gap 12.
