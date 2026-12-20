# A7 DOA and Support Intake Report

## Status

Implemented in `apps/l3/support` with migration `support.0001_initial`. Verified by `tests/test_a7_business_os.py` on disposable PostgreSQL 18.7.

## Scope

Support owns customer support tickets, ticket messages, DOA claims, claim evidence, and neutral human review decisions. Intake and review only (ODD-03 open).

## Models and rules

- `SupportTicket`, `TicketMessage`: customer-scoped; staff view all.
- `DoaClaim`: claim number, customer ref (identity user UUID; no customers module exists), optional ticket/order/order-line refs, opaque optional `shipment_item_ref`, condition, reported issue date, description, status, internal notes.
- `DoaEvidence`: links claim to private media asset via `media.services.store_upload`; filenames/mime/size stored; evidence streaming requires customer ownership or support staff capability and sets `Cache-Control: private, no-store` and `X-Content-Type-Options: nosniff`.
- `ClaimDecision`: human decision (`review_noted`, `request_more_info`, `close_no_action`, `close_withdrawn`) with note and actor; status mapped to `reviewed`, `info_requested`, `closed`, `withdrawn`. `compensation_applied` is always false.

## Compensation automation refusal

- `ODD03_COMPENSATION_AUTOMATION_ENABLED = False`.
- `request_compensation` always raises a refusal error; no refund, credit, replacement, inventory loss, deadline, or compensation record is created.
- `doa.claim.decided` payload includes `compensation_applied: False` and an explicit ODD-03 note; accounting handler raises if a payload ever claims compensation was applied and otherwise records only an audit receipt.

## Dependency blocker

No `shipping` module or `ShipmentItem` model exists. DOA intake rejects a non-empty `shipment_item_ref` with `ConflictError` instead of storing a fake reference.

## Tests and evidence

- Ticket open, DOA claim with PNG evidence stored privately, fake shipment reference rejection, compensation request refusal, neutral review decision resulting in status `reviewed`, and absence of any accounting entry for `doa.claim.decided`.
- Reporting `support_summary` exposes counts by status only and is accessible to `support` role users without accounting access.
- Event types `doa.claim.opened` and `support.ticket.updated` have registered reporting receipt handlers.

## Limitations

- ODD-03 remains open: no deadline, refund, replacement, credit, inventory loss, or compensation automation.
- Browser E2E not run for support flows (see browser report).
