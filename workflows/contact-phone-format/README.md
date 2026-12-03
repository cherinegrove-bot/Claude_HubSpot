# Contact Phone Format (E.164)

Workflow custom code action that rewrites a contact's **Phone Number**,
**Mobile Phone Number** and **Alt. Phone** in E.164 format (`+15551234567`).

## Why

Aircall matches callers to HubSpot contacts by phone number. When a number is
stored as `(347) 725-5930` or `+1 601-201-4942`, Aircall doesn't find the contact,
creates an "Aircall new contact" record and logs the call there. Storing every
number as E.164 lets Aircall find the real contact.

## Rules

| Stored value | Result |
|---|---|
| `(347) 725-5930`, `347.725.5930`, `3477255930` | `+13477255930` |
| `13477255930`, `+1 347-725-5930` | `+13477255930` |
| `+447911123456` (already international) | unchanged |
| Extensions, letters, wrong digit count (e.g. `555-1234`) | left as is, reported as `INVALID` |

Numbers without a `+` are treated as US/Canada (+1).

## Output fields

| Field | Type | Values |
|---|---|---|
| `formatResult` | String | `UPDATED`, `NO_CHANGE`, `INVALID` |
| `updatedFields` | String | Comma-separated properties that were rewritten |
| `invalidFields` | String | Comma-separated properties that couldn't be normalized |
| `phone` | String | The contact's phone after formatting |

## Setup in HubSpot

1. Contact-based workflow. Enrollment: **Phone Number is known** OR **Mobile Phone
   Number is known** OR **Alt. Phone is known**. Turn on re-enrollment for changes
   to each of those properties.
2. Add action → **Custom code**, Node.js 20.x, paste `src/index.js`.
3. Secret `PRIVATE_APP_ACCESS_TOKEN` with scopes `crm.objects.contacts.read` and
   `crm.objects.contacts.write`.
4. Add the output fields above.
5. Optional: branch on `formatResult = INVALID` to create a "Fix phone number" task.

Re-enrollment is safe: on the second pass the number is already in E.164, so the
action returns `NO_CHANGE` and writes nothing.
