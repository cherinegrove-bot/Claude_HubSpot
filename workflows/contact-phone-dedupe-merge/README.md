# Contact Phone Dedupe & Merge

Workflow custom code action that finds contacts sharing the enrolled contact's
phone number and merges Aircall-created placeholders ("Aircall new contact") into
the real contact, so all call activity sits on one record.

## How it decides

1. Normalizes the contact's phone (or mobile) to E.164.
2. Searches **Phone Number** and **Mobile Phone Number** for that number in all
   common formats (`+13477255930`, `(347) 725-5930`, `+1 347-725-5930`, ...), so
   duplicates are found even before they're reformatted.
3. Decides:

| Situation | Result |
|---|---|
| No other contact has the number | `NO_DUPLICATE` |
| One real contact + one or more Aircall placeholders | Placeholders merged into the real contact → `MERGED` |
| Only Aircall placeholders | Merged into the oldest one → `MERGED` |
| Two or more **real** contacts share the number (spouses, shared office line) | Nothing merged → `REVIEW_NEEDED` |
| More than 3 placeholders to merge | Nothing merged → `REVIEW_NEEDED` |
| A merge call fails (e.g. HubSpot's per-contact merge limit) | `MERGE_FAILED`, with the error in `note` |

Real contacts are never merged into each other automatically. Only records whose
last name is exactly "Aircall new contact" are merged away.

## Dry run first

`DRY_RUN = true` at the top of `src/index.js` is the default. In dry-run mode the
action returns `WOULD_MERGE` with the IDs it would merge, and changes nothing.
**HubSpot merges cannot be undone**, so leave it on for about a week, check the
`WOULD_MERGE` results, then set `DRY_RUN = false`.

## Output fields

| Field | Type | Values |
|---|---|---|
| `mergeResult` | String | `MERGED`, `WOULD_MERGE`, `NO_DUPLICATE`, `NO_PHONE`, `REVIEW_NEEDED`, `MERGE_FAILED` |
| `primaryContactId` | String | The record that was (or would be) kept |
| `mergedContactIds` | String | Comma-separated IDs merged (or that would be merged) |
| `matchCount` | Number | Contacts sharing the number, including the enrolled one |
| `note` | String | Reason for `REVIEW_NEEDED` / `MERGE_FAILED` |

## Setup in HubSpot

Put this in the **same workflow** as the phone format action, after it, so the
number is already formatted when the search runs:

1. Contact-based workflow, enrollment: **Create date is known** AND **Phone Number
   is known** (or Mobile Phone Number). Re-enroll when Phone Number changes.
2. Action 1: **contact-phone-format**.
3. Action 2: **Delay 2 minutes.** Aircall and forms often create the two records
   seconds apart; the delay lets both exist before the search.
4. Action 3: **Custom code**, Node.js 24.x, paste `src/index.js`.
5. Secret `PRIVATE_APP_ACCESS_TOKEN`, scopes `crm.objects.contacts.read` and
   `crm.objects.contacts.write`.
6. Add the output fields above.
7. Branch on `mergeResult`: `REVIEW_NEEDED` or `MERGE_FAILED` → create a review
   task for the call center lead with `note` in the task body.

## Notes

- After a merge the kept record keeps its name, email and owner. Calls, tickets
  and other associations from the placeholder move onto it.
- Existing duplicates are handled as contacts re-enroll. A one-time backfill of
  older records can be run separately once the dry run looks right.
