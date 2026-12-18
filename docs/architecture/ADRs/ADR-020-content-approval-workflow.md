# ADR-020 — Content approval workflow for knowledge and AI-assisted changes

- **Status:** Proposed
- **Date:** 2026-12-15

## Context

Knowledge content needs sources, scientific review, human approval, draft and publication states, review dates, and revisions. Unreviewed AI-generated content must never be presented as authoritative. AI SEO drafts must not silently change canonical URLs, established URLs, or published content. The owner is not a specialist and needs guided, low-risk assistance.

## Decision

Use one **approval workflow** pattern across knowledge, species profiles, SEO changes, and rule sets:

- Content states: `draft` → `in_review` → `approved` → `published` (and `archived`). Only `published` content is visible publicly and indexed for AI retrieval and search.
- Each review records `reviewed_by`, `reviewed_at`, `scientific_reviewer` (optional named reviewer per ODD-09), `next_review_at`, and source references (`Source` with title, URL or citation, accessed date, reliability note).
- Revisions: each published change creates a revision snapshot (content version number, diff-able) with actor and reason. Public pages show the last scientific review date where required by the knowledge center.
- AI-generated drafts (knowledge drafts, SEO suggestions, meta descriptions, alt text, slugs) are created as **suggestion records** in `seo` or `knowledge` with status `suggested`. They never modify published content directly. Applying a suggestion requires a user action with the right permission, and sensitive changes (URL slug change, canonical URL, title tag on an established page, published body text) require explicit approval that records the approver and creates a redirect when a slug changes.
- AI UI must label generated text as AI-assisted draft until a human approves it.
- Low-risk automation is not enabled initially. A future allowlist can auto-apply low-risk suggestions under configured rules (for example image alt text for a new media asset) only after review and with audit logging.

## Alternatives considered

1. **Publish AI content directly and correct later.** Rejected: violates scientific trust requirement.
2. **Separate workflows per module.** Rejected: inconsistent states and duplicated review code. The pattern can live in a shared `core.workflow` helper while each module owns its content tables.
3. **External headless CMS.** Rejected for cost and because knowledge content links tightly to species data and rules.

## Advantages

- Clear provenance and accountability.
- Revisions make rollback and audit possible.
- Consistent behavior for editors and owner.

## Disadvantages

- Extra editorial steps; initial content creation is slower.
- Needs clear editor UI to track pending reviews.

## Consequences

- `knowledge` and `species` content listings show review status and next review date.
- AI retrieval excludes non-published content.

## Security implications

- Only users with content permission can approve; publishing and approval events are audited.
- AI suggestions are stored with model and prompt metadata for traceability.

## Performance implications

- Public queries filter on `status = published` and use cached published revisions.

## Operational implications

- A periodic job lists content past `next_review_at` for the owner.

## Migration implications

- Content imported from other systems enters as `draft`, never auto-published.

## Conditions that justify revisiting

- Owner delegates review to an external reviewer account (requires new permission scope).
- Low-risk automation is added with a defined allowlist.
