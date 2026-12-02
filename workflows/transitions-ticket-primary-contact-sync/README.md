# Transitions Ticket ⇄ Primary Contact Sync

Workflow custom code action that keeps the Company's **Primary Contact** on
every Ticket associated to that Company with the **Transitions** label. When
the Primary Contact changes, the old contact is removed from the ticket and
the new one is added.

## What it does

1. Finds the Company's contacts with the **Primary Contact** association label.
2. Finds the Company's tickets with the **Transitions** association label.
3. For each of those tickets, compares the contacts that have the ticket's
   **Transition** contact label with the Company's Primary Contact(s):
   - Primary Contact not on the ticket → associate them with the **Transition** label.
   - Contact with the **Transition** label who is no longer the Primary Contact → remove them from the ticket.
4. If the Company has **no** Primary Contact at the moment, it changes nothing
   and returns `NO_PRIMARY_CONTACT`. This way a ticket isn't left with no
   contact while someone is reassigning the label.

The action only changes what differs, so re-running it is harmless.

## Association labels used (this portal)

| From → To | Label | Type ID |
|---|---|---|
| Company → Contact | Primary Contact | 1 (USER_DEFINED) |
| Company → Ticket | Transitions | 69 (USER_DEFINED) |
| Ticket → Company | Transitions | 70 (USER_DEFINED) |
| Ticket → Contact | Transition | 72 (USER_DEFINED) |

## Output fields

| Field | Type | Values |
|---|---|---|
| `syncStatus` | String | `UPDATED`, `IN_SYNC`, `NO_PRIMARY_CONTACT`, `NO_TRANSITIONS_TICKET`, `NO_TRANSITIONS_COMPANY` |
| `primaryContactIds` | String | `;`-separated contact IDs |
| `transitionsTicketIds` | String | `;`-separated ticket IDs |
| `contactsAdded` | String | `ticketId:contactId` pairs, `;`-separated |
| `contactsRemoved` | String | `ticketId:contactId` pairs, `;`-separated |

## Setup in HubSpot

### Workflow 1 – Company-based (main)

1. **Automation → Workflows → Create → From scratch → Company-based.**
2. **Enrollment trigger:** "Associated with Contact" filtered by association
   label **Primary Contact**, with a Transitions ticket also associated.
   Turn on **re-enrollment**.
   - Association-label changes don't reliably re-enroll records, so add a
     second **schedule-based trigger** as a safety net, e.g. daily. Because the
     action is idempotent, a daily run only touches companies that are out of sync.
3. **Add action → Custom code**, Node.js 20.x. Paste in `src/index.js`.
4. **Secret:** `PRIVATE_APP_ACCESS_TOKEN`. Use a Private App with these scopes:
   `crm.objects.companies.read`, `crm.objects.contacts.read`,
   `crm.objects.contacts.write`, `tickets`.
5. **Output fields:** add the five fields above (all String).
6. Optional: add an IF/THEN branch on `syncStatus` = `NO_PRIMARY_CONTACT`
   to notify the onboarding owner.

### Workflow 2 – Ticket-based (optional, for new tickets)

If you want a new Transitions ticket to get its contact right away, without
waiting for the Company workflow, create a **Ticket-based** workflow (e.g.
trigger: Pipeline = Onboarding Pipeline, created) with the same custom code
action. When a Ticket enrolls, the code finds its Transitions company and
syncs only that ticket.

## Options

- `INCLUDE_CLOSED_TICKETS` (top of `src/index.js`, default `true`): set to
  `false` to leave closed tickets (e.g. "Transition Completed") untouched.
- A replaced Primary Contact is removed from the ticket **entirely**. To only
  drop the "Transition" label and keep the contact associated, swap the
  `basicApi.archive` call for `batchApi.archiveLabels`.
