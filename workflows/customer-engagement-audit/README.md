# Customer Engagement Audit

Checks that every company with **Status = Onboarding or Live** is covered by
**exactly one** open ticket in the **Customer Engagement Pipeline**, and that
the ticket is in the stage that matches how long the account has been live.

Companies that share a **Facility Group Name** count as one organization:
the whole group should have one ticket between them.

## Rules

| Organization | Expected stage |
|---|---|
| Every company is Onboarding | Onboarding Clients |
| Live, ≤ 182 days since Actual Go Live Date | Accounts below 6 months |
| Live, 183–365 days | Accounts below 1 year |
| Live, > 365 days | 1 Year Plus |

The 182 and 365 day cut-offs match the **Customer Engagement Ticket Create**
workflow (flow 1949527732). For a facility group, the clock starts at the
**earliest** Actual Go Live Date among its Live companies. If any company in a
group is Live, the group is treated as Live.

## Issues reported

Per organization (`organizations.csv` / `findings.csv`):

| Code | Meaning |
|---|---|
| `MISSING_TICKET` | No open Customer Engagement ticket on any company in the organization |
| `DUPLICATE_TICKETS` | More than one open ticket for the organization or group |
| `WRONG_STAGE` | The ticket's stage doesn't match the expected stage |
| `MISSING_GO_LIVE_DATE` | Live, but no Actual Go Live Date, so the stage can't be worked out |
| `GO_LIVE_DATE_IN_FUTURE` | Live, but the Actual Go Live Date is after today |
| `TICKET_GROUP_ID_MISMATCH` | The ticket's Facility Group ID doesn't match the group |
| `TICKET_GOLIVE_DATE_MISMATCH` | The ticket's Account go-live date doesn't match the expected go-live date (the stage-moving workflows read this field) |

The `notes` column also flags, without failing the row: groups with both Live
and Onboarding companies; group companies that aren't associated to the
group's ticket; and parent companies (with child companies but no Facility
Group Name), which the Create workflow skips.

Per ticket (`tickets.csv`):

| Code | Meaning |
|---|---|
| `NO_COMPANY_ASSOCIATED` | Ticket isn't associated to any company |
| `SPANS_MULTIPLE_ORGANIZATIONS` | Ticket is associated to companies in more than one organization |
| `COMPANY_NOT_ACTIVE_BUT_TICKET_OPEN` | All associated companies are Lost/Offboarding/On Hold, but the ticket isn't in Lost Accounts |

## Running it

Requires Node 18+ and no npm packages. You need a Private App token with
`crm.objects.companies.read`, `crm.objects.tickets.read` and
`crm.schemas.companies.read`.

```bash
HUBSPOT_ACCESS_TOKEN=... HUBSPOT_PORTAL_ID=45059701 node src/audit.js --out audit-output
```

Options:
- `--out <dir>`: output folder (default `audit-output`)
- `--as-of YYYY-MM-DD`: date to measure tenure against (default today)

Outputs: `summary.json`, `organizations.csv` (every organization, PASS/FAIL),
`findings.csv` (FAIL rows only), `tickets.csv` (every Customer Engagement
ticket), and `results.json`.

## Portal configuration

Constants are at the top of `src/audit.js`:

- Pipeline `975743847` (Customer Engagement Pipeline), with stages Onboarding
  Clients `1510219369`, Accounts below 6 months `1510219370`, Accounts below
  1 year `1510219371`, 1 Year Plus `1510219372`, Lost Accounts `1510539871`
- Company: `live` (Status: Yes = Live, No = Onboarding), `go_live_date`
  (Actual Go Live Date), `association` (Facility Group Name)
- Ticket: `facility_group_id`, `account_golive_date`

## Dashboard

`src/build-dashboard-data.js` turns `results.json` into the JSON files the
"Customer Engagement ticket audit" dashboard reads: expected vs actual tickets
per stage for Live and Onboarding, risk items, and every organization.

```bash
node src/build-dashboard-data.js audit-output dashboard-data
```

Upload the new files to the dashboard's sources to refresh it.
