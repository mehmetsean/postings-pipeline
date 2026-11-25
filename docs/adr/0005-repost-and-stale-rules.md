# ADR 5: Repost and stale rules

Status: accepted.

Context: a linked group needs one kept posting and one outcome for every other member. A posting that is old needs a flag, but must still be extracted and exported.

Options:

- Keep the first posting by id: the result depends on id order, not on time.
- Keep the earliest posting by posted_date, then by id.
- Make stale an outcome of its own: an old posting would leave the export, which loses a posting that is still a real record.

Decision: the second option for the kept posting. Any other member with a later posted_date is a repost, whether the match was exact or near. A member with the same posted_date is an exact duplicate when its hash matches the kept one, else a near duplicate. Stale is a flag on a kept posting: the as-of date minus posted_date is more than 60 days, so exactly 60 days is not stale. The as-of date and the limit are passed in; the code never reads a clock.

Consequence: outcomes do not depend on input order, which a property test checks. Because the tie on posted_date is broken by id, the kept posting of an exact or near pair can be the planted copy and not the planted original; counts match the plan and the scoring script compares links, not roles. The stale rule uses posted_date only and does not know whether a posting is still open. The stale count goes to `report.json`.
