#!/usr/bin/env node
/**
 * Customer Engagement Audit
 *
 * Checks that every Company with Status = Onboarding or Live is covered by
 * exactly ONE open ticket in the Customer Engagement Pipeline, and that the
 * ticket sits in the stage that matches the company's tenure (based on its
 * Actual Go Live Date).
 *
 * Companies that share a Facility Group Name are treated as one organization:
 * the whole group should have exactly one ticket between them.
 *
 * Usage:
 *   HUBSPOT_ACCESS_TOKEN=... node src/audit.js [--out <dir>] [--as-of YYYY-MM-DD]
 *
 * Needs a Private App token with crm.objects.companies.read and
 * crm.objects.tickets.read. No npm dependencies (Node 18+ for fetch).
 */

const fs = require('fs');
const path = require('path');

// ---- Portal-specific configuration -----------------------------------------
const CE_PIPELINE_ID = '975743847'; // Ticket pipeline "Customer Engagement Pipeline"
const STAGES = {
  ONBOARDING: { id: '1510219369', label: 'Onboarding Clients' },
  UNDER_6M: { id: '1510219370', label: 'Accounts below 6 months' },
  UNDER_1Y: { id: '1510219371', label: 'Accounts below 1 year' },
  OVER_1Y: { id: '1510219372', label: '1 Year Plus' },
  LOST: { id: '1510539871', label: 'Lost Accounts' },
};
const STAGE_LABEL_BY_ID = Object.fromEntries(Object.values(STAGES).map((s) => [s.id, s.label]));

const COMPANY_STATUS_PROP = 'live'; // "Status": Yes = Live, No = Onboarding
const STATUS_LABELS = { Yes: 'Live', No: 'Onboarding', Offboarding: 'Offboarding', Lost: 'Lost', 'On Hold': 'On Hold' };
// Offboarding still counts as Live: it needs a ticket in the stage for its
// days live. Only Lost (and On Hold) companies are out of scope; a ticket
// moves to "Lost Accounts" only when its companies are Lost.
const LIVE_STATUSES = ['Yes', 'Offboarding'];
const IN_SCOPE_STATUSES = ['Yes', 'No', 'Offboarding'];
const isLive = (c) => LIVE_STATUSES.includes(c.status);
const GO_LIVE_PROP = 'go_live_date'; // "Actual Go Live Date"
const GROUP_PROP = 'association'; // "Facility Group Name" (enumeration)
const PRIMARY_CONTACT_LABEL = { category: 'USER_DEFINED', typeId: 1 }; // company -> contact "Primary Contact"
const OWNER_CONTACT_LABEL = { category: 'USER_DEFINED', typeId: 3 }; // company -> contact "Owner"
// Only contacts with one of these labels on the company belong on the ticket.
const TICKET_CONTACT_LABELS = [PRIMARY_CONTACT_LABEL, OWNER_CONTACT_LABEL];
const TICKET_GROUP_PROP = 'facility_group_id'; // Ticket: copied from the company's Facility Group Name
const TICKET_GOLIVE_PROP = 'account_golive_date'; // Ticket: "Account go-live date"

// Stage cut-offs, in days since Actual Go Live Date.
// Day boundaries, as Move Live Stages applies them: a ticket moves to "Accounts
// below 1 year" 182 days after go-live and to "1 Year Plus" 365 days after.
const UNDER_6M_MAX_DAYS = 181;
const UNDER_1Y_MAX_DAYS = 364;

const API = 'https://api.hubapi.com';
const PORTAL_ID = process.env.HUBSPOT_PORTAL_ID || '';

// ---- Args -------------------------------------------------------------------
const args = process.argv.slice(2);
const argVal = (flag) => {
  const i = args.indexOf(flag);
  return i >= 0 ? args[i + 1] : undefined;
};
const OUT_DIR = path.resolve(argVal('--out') || 'audit-output');
const AS_OF = argVal('--as-of') || new Date().toISOString().slice(0, 10);

const TOKEN = process.env.HUBSPOT_ACCESS_TOKEN;
if (!TOKEN) {
  console.error('HUBSPOT_ACCESS_TOKEN is not set');
  process.exit(1);
}

// ---- HubSpot helpers --------------------------------------------------------
async function hs(method, urlPath, body, attempt = 0) {
  const res = await fetch(API + urlPath, {
    method,
    headers: { Authorization: `Bearer ${TOKEN}`, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  });
  if ((res.status === 429 || res.status >= 500) && attempt < 5) {
    await new Promise((r) => setTimeout(r, 1000 * 2 ** attempt));
    return hs(method, urlPath, body, attempt + 1);
  }
  if (!res.ok) throw new Error(`${method} ${urlPath} -> ${res.status}: ${await res.text()}`);
  return res.json();
}

async function searchAll(objectType, filterGroups, properties) {
  const out = [];
  let after;
  do {
    if (out.length) await new Promise((r) => setTimeout(r, 250)); // search API: ~4 req/s
    const page = await hs('POST', `/crm/v3/objects/${objectType}/search`, {
      filterGroups,
      properties,
      limit: 200,
      after,
      sorts: [{ propertyName: 'hs_object_id', direction: 'ASCENDING' }],
    });
    out.push(...page.results);
    after = page.paging?.next?.after;
  } while (after);
  return out;
}

async function batchRead(objectType, ids, properties) {
  const out = [];
  for (let i = 0; i < ids.length; i += 100) {
    const page = await hs('POST', `/crm/v3/objects/${objectType}/batch/read`, {
      inputs: ids.slice(i, i + 100).map((id) => ({ id })),
      properties,
    });
    out.push(...page.results);
  }
  return out;
}

async function batchAssociations(from, to, ids) {
  const map = new Map(ids.map((id) => [id, []]));
  for (let i = 0; i < ids.length; i += 1000) {
    const page = await hs('POST', `/crm/v4/associations/${from}/${to}/batch/read`, {
      inputs: ids.slice(i, i + 1000).map((id) => ({ id })),
    });
    for (const r of page.results) {
      map.set(String(r.from.id), [...new Set(r.to.map((t) => String(t.toObjectId)))]);
    }
  }
  return map;
}

async function batchAssociationsTyped(from, to, ids) {
  const map = new Map(ids.map((id) => [id, []]));
  for (let i = 0; i < ids.length; i += 1000) {
    const page = await hs('POST', `/crm/v4/associations/${from}/${to}/batch/read`, {
      inputs: ids.slice(i, i + 1000).map((id) => ({ id })),
    });
    for (const r of page.results) {
      map.set(String(r.from.id), r.to.map((t) => ({ id: String(t.toObjectId), types: t.associationTypes })));
    }
  }
  return map;
}

// ---- Date helpers -----------------------------------------------------------
const toDate = (v) => (v ? new Date(isNaN(v) ? v : Number(v)).toISOString().slice(0, 10) : null);
const daysBetween = (fromYmd, toYmd) => Math.round((Date.parse(toYmd) - Date.parse(fromYmd)) / 86400000);

/** Expected stage for an organization (single company or whole group). */
// `members` are the Onboarding/Live companies (they decide Live vs Onboarding);
// `allMembers` is every company in the organization, any status. The go-live
// date that drives the stage is the earliest of ALL of them, so a group that
// started with a facility that has since gone Offboarding/Lost keeps its
// original start date.
function expectedStage(members, allMembers = members) {
  const live = members.filter(isLive);
  if (live.length === 0) {
    return { stage: STAGES.ONBOARDING, basis: 'All companies Onboarding' };
  }
  const dated = allMembers.filter((c) => c.goLive).sort((a, b) => a.goLive.localeCompare(b.goLive));
  if (dated.length === 0) {
    return { stage: null, basis: 'Live but no Actual Go Live Date' };
  }
  const goLive = dated[0].goLive; // earliest go-live in the group = start of the relationship
  const basis = `Go-live ${goLive}${allMembers.length > 1 ? ` (earliest in group: ${dated[0].name}${dated[0].status !== 'Yes' ? `, ${STATUS_LABELS[dated[0].status] || dated[0].status}` : ''})` : ''}`;
  const days = daysBetween(goLive, AS_OF);
  if (days <= UNDER_6M_MAX_DAYS) return { stage: STAGES.UNDER_6M, basis, goLive };
  if (days <= UNDER_1Y_MAX_DAYS) return { stage: STAGES.UNDER_1Y, basis, goLive };
  return { stage: STAGES.OVER_1Y, basis, goLive };
}

// ---- Output helpers ---------------------------------------------------------
const csvCell = (v) => {
  const s = v === null || v === undefined ? '' : String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
};
function writeCsv(file, rows, columns) {
  const lines = [columns.join(','), ...rows.map((r) => columns.map((c) => csvCell(r[c])).join(','))];
  fs.writeFileSync(file, lines.join('\n') + '\n');
}
const companyUrl = (id) => (PORTAL_ID ? `https://app.hubspot.com/contacts/${PORTAL_ID}/record/0-2/${id}` : '');
const ticketUrl = (id) => (PORTAL_ID ? `https://app.hubspot.com/contacts/${PORTAL_ID}/record/0-5/${id}` : '');

// ---- Main -------------------------------------------------------------------
async function main() {
  const companyProps = ['name', COMPANY_STATUS_PROP, GO_LIVE_PROP, GROUP_PROP, 'hs_num_child_companies', 'hs_parent_company_id'];

  // 1. In-scope companies
  const inScopeRaw = await searchAll(
    'companies',
    [{ filters: [{ propertyName: COMPANY_STATUS_PROP, operator: 'IN', values: IN_SCOPE_STATUSES }] }],
    companyProps
  );

  // 2. All Customer Engagement tickets and their companies
  const tickets = await searchAll(
    'tickets',
    [{ filters: [{ propertyName: 'hs_pipeline', operator: 'EQ', value: CE_PIPELINE_ID }] }],
    ['subject', 'hs_pipeline_stage', 'createdate', TICKET_GROUP_PROP, TICKET_GOLIVE_PROP]
  );
  const ticketCompanies = await batchAssociations('tickets', 'companies', tickets.map((t) => t.id));
  // The ticket's Primary company (ticket -> company HUBSPOT_DEFINED 26): the
  // ticket-contact workflow copies Primary/Owner contacts from this company only.
  const ticketPrimaryCompany = new Map([...(await batchAssociationsTyped('tickets', 'companies', tickets.map((t) => t.id))).entries()]
    .map(([tid, list]) => [tid, (list.find((a) => a.types.some((t) => t.category === 'HUBSPOT_DEFINED' && t.typeId === 26)) || {}).id || '']));

  // Companies on tickets that are not in scope (Lost/On Hold)
  const companies = new Map();
  const addCompany = (c) =>
    companies.set(String(c.id), {
      id: String(c.id),
      name: c.properties.name || '(no name)',
      status: c.properties[COMPANY_STATUS_PROP] || null,
      goLive: toDate(c.properties[GO_LIVE_PROP]),
      group: c.properties[GROUP_PROP] || null,
      childCount: Number(c.properties.hs_num_child_companies || 0),
      parentId: c.properties.hs_parent_company_id || null,
    });
  inScopeRaw.forEach(addCompany);
  const extraIds = [...new Set([...ticketCompanies.values()].flat())].filter((id) => !companies.has(id));
  (await batchRead('companies', extraIds, companyProps)).forEach(addCompany);

  // Group label lookup
  const groupProp = await hs('GET', `/crm/v3/properties/companies/${GROUP_PROP}`);
  const groupLabel = Object.fromEntries((groupProp.options || []).map((o) => [o.value, o.label]));

  // 3. Build organizations ("units"): one per facility group, else one per company.
  //    Units include every company in a group that has an in-scope member, so a
  //    ticket sitting on a Lost sibling still counts for the group.
  const unitKey = (c) => (c.group ? `group:${c.group}` : `company:${c.id}`);
  const units = new Map();
  for (const c of companies.values()) {
    const key = unitKey(c);
    if (!units.has(key)) {
      units.set(key, {
        key,
        isGroup: !!c.group,
        name: c.group ? groupLabel[c.group] || c.group : c.name,
        members: [],
        tickets: new Map(),
      });
    }
    units.get(key).members.push(c);
  }
  // Pull in every company that has a Facility Group Name, whatever its status,
  // so each group is complete (a ticket on a Lost sibling still counts) and the
  // group inventory covers groups with no active companies too.
  const grouped = await searchAll('companies', [{ filters: [{ propertyName: GROUP_PROP, operator: 'HAS_PROPERTY' }] }], companyProps);
  for (const g of grouped) {
    if (companies.has(String(g.id))) continue;
    addCompany(g);
    const c = companies.get(String(g.id));
    const key = unitKey(c);
    if (!units.has(key)) units.set(key, { key, isGroup: true, name: groupLabel[c.group] || c.group, members: [], tickets: new Map() });
    units.get(key).members.push(c);
  }

  // 4. Attach tickets to units
  const ticketRows = [];
  for (const t of tickets) {
    const compIds = ticketCompanies.get(t.id) || [];
    const unitKeys = [...new Set(compIds.map((id) => unitKey(companies.get(id))))];
    for (const k of unitKeys) units.get(k).tickets.set(t.id, t);
    const comps = compIds.map((id) => companies.get(id));
    const stageId = t.properties.hs_pipeline_stage;
    const issues = [];
    if (compIds.length === 0) issues.push('NO_COMPANY_ASSOCIATED');
    if (unitKeys.length > 1) issues.push('SPANS_MULTIPLE_ORGANIZATIONS');
    const anyInScope = unitKeys.some((k) => units.get(k).members.some((m) => IN_SCOPE_STATUSES.includes(m.status)));
    if (compIds.length > 0 && !anyInScope && stageId !== STAGES.LOST.id) issues.push('COMPANY_NOT_ACTIVE_BUT_TICKET_OPEN');
    ticketRows.push({
      ticket_id: t.id,
      ticket_subject: t.properties.subject,
      ticket_stage: STAGE_LABEL_BY_ID[stageId] || stageId,
      ticket_created: toDate(t.properties.createdate),
      created_at: t.properties.createdate,
      company_ids: compIds.join('; '),
      company_names: comps.map((c) => c.name).join('; '),
      associated_companies: comps.map((c) => `${c.name} [${STATUS_LABELS[c.status] || c.status || 'no status'}]`).join('; '),
      organizations: unitKeys.map((k) => units.get(k).name).join('; '),
      issues: issues.join(', '),
      ticket_url: ticketUrl(t.id),
    });
  }

  // 4b. Contacts: each ticket must have at least one contact. The company's
  //     "Primary Contact" (company -> contact label USER_DEFINED 1) is preferred.
  const activeCompanyIds = [...units.values()].flatMap((u) => u.members.filter((m) => IN_SCOPE_STATUSES.includes(m.status)).map((m) => m.id));
  // Contacts of every company in each organization (any status), so a group's
  // Primary/Owner on an Offboarding or Lost sibling still counts.
  const allMemberIds = [...new Set([...units.values()].flatMap((u) => u.members.map((m) => m.id)))];
  const companyContacts = await batchAssociationsTyped('companies', 'contacts', allMemberIds);
  const ticketContacts = await batchAssociations('tickets', 'contacts', tickets.map((t) => t.id));
  const primaryContactsOf = (companyId) => (companyContacts.get(companyId) || [])
    .filter((a) => a.types.some((t) => t.category === PRIMARY_CONTACT_LABEL.category && t.typeId === PRIMARY_CONTACT_LABEL.typeId))
    .map((a) => a.id);
  const anyContactsOf = (companyId) => (companyContacts.get(companyId) || []).map((a) => a.id);
  const allowedContactsOf = (companyId) => (companyContacts.get(companyId) || [])
    .filter((a) => a.types.some((t) => TICKET_CONTACT_LABELS.some((l) => t.category === l.category && t.typeId === l.typeId)))
    .map((a) => a.id);
  const contactIds = [...new Set([...allMemberIds.flatMap(allowedContactsOf), ...activeCompanyIds.flatMap(anyContactsOf), ...[...ticketContacts.values()].flat()])];
  const contactName = new Map((await batchRead('contacts', contactIds, ['firstname', 'lastname', 'email']))
    .map((c) => [String(c.id), [c.properties.firstname, c.properties.lastname].filter(Boolean).join(' ') || c.properties.email || `Contact ${c.id}`]));

  // 5. Evaluate each in-scope organization
  const orgRows = [];
  const findingRows = [];
  for (const u of units.values()) {
    const active = u.members.filter((m) => IN_SCOPE_STATUSES.includes(m.status));
    if (active.length === 0) continue;
    const exp = expectedStage(active, u.members);
    const open = [...u.tickets.values()].filter((t) => t.properties.hs_pipeline_stage !== STAGES.LOST.id);
    const issues = [];
    if (open.length === 0) issues.push('MISSING_TICKET');
    if (open.length > 1) issues.push('DUPLICATE_TICKETS');
    if (!exp.stage) issues.push('MISSING_GO_LIVE_DATE');
    if (exp.goLive && exp.goLive > AS_OF) issues.push('GO_LIVE_DATE_IN_FUTURE');
    const wrongStage = exp.stage && open.length > 0 && open.some((t) => t.properties.hs_pipeline_stage !== exp.stage.id);
    if (wrongStage) issues.push('WRONG_STAGE');
    // Ticket data the stage-moving workflows rely on
    if (u.isGroup && open.some((t) => (t.properties[TICKET_GROUP_PROP] || '') !== active[0].group)) {
      issues.push('TICKET_GROUP_ID_MISMATCH');
    }
    if (exp.goLive && open.some((t) => toDate(t.properties[TICKET_GOLIVE_PROP]) !== exp.goLive)) {
      issues.push('TICKET_GOLIVE_DATE_MISMATCH');
    }
    const notes = [];
    if (!u.isGroup && active.some((m) => m.childCount > 0)) {
      notes.push('Parent company with child companies and no Facility Group Name: skipped by the Create workflow');
    }
    if (u.isGroup && new Set(active.map((m) => m.status)).size > 1) notes.push('Group has both Live and Onboarding companies');
    if (u.isGroup && open.length > 0) {
      const onTicket = new Set(open.flatMap((t) => ticketCompanies.get(t.id) || []));
      const unlinked = active.filter((m) => !onTicket.has(m.id));
      if (unlinked.length) notes.push(`${unlinked.length} group company(ies) not associated to the ticket: ${unlinked.map((m) => m.name).join(', ')}`);
    }

    // Contact check (kept apart from the ticket/stage result): the ticket must
    // have at least one contact, and only contacts labelled "Primary Contact"
    // or "Owner" on one of the organization's companies belong on it.
    const primaryIds = [...new Set(active.flatMap((m) => primaryContactsOf(m.id)))];
    const allowedIds = [...new Set(u.members.flatMap((m) => allowedContactsOf(m.id)))];
    const companyContactIds = [...new Set(active.flatMap((m) => anyContactsOf(m.id)))];
    const onTicket = new Set(open.flatMap((t) => ticketContacts.get(t.id) || []));
    const missingContacts = allowedIds.filter((id) => !onTicket.has(id));
    const wrongContacts = [...onTicket].filter((id) => !allowedIds.includes(id));
    // Which company in the organization holds each missing Primary/Owner contact,
    // and whether it is the ticket's Primary company (the one the workflow copies from).
    const primaryCo = open.length ? ticketPrimaryCompany.get(open[0].id) || '' : '';
    const linkedCos = new Set(open.flatMap((t) => ticketCompanies.get(t.id) || []));
    const missingWhere = missingContacts.map((cid) => {
      const holders = u.members.filter((m) => allowedContactsOf(m.id).includes(cid));
      return holders.map((m) => `${m.name}${m.id === primaryCo ? ' (ticket primary company)' : linkedCos.has(m.id) ? '' : ' (not linked to the ticket)'}`).join(' / ');
    });
    const suggested = allowedIds;
    let contactResult = 'OK';
    if (open.length === 0) contactResult = 'NO_TICKET';
    else if (wrongContacts.length) contactResult = 'WRONG_CONTACT_ON_TICKET';
    else if (onTicket.size === 0) contactResult = allowedIds.length ? 'TICKET_HAS_NO_CONTACT' : 'NO_PRIMARY_OR_OWNER_ON_COMPANY';
    const row = {
      organization: u.name,
      type: u.isGroup ? 'Facility Group' : 'Single Company',
      segment: active.some(isLive) ? 'Live' : 'Onboarding',
      group_mix: !u.isGroup ? '' : active.every(isLive) ? 'All Live' : active.every((m) => m.status === 'No') ? 'All Onboarding' : 'Live and Onboarding',
      live_companies: active.filter(isLive).length,
      offboarding_companies: active.filter((m) => m.status === 'Offboarding').length,
      onboarding_companies: active.filter((m) => m.status === 'No').length,
      active_companies: active.length,
      companies: active.map((m) => `${m.name} [${STATUS_LABELS[m.status]}${m.goLive ? ` ${m.goLive}` : ''}]`).join('; '),
      expected_stage: exp.stage ? exp.stage.label : '(unknown)',
      expected_basis: exp.basis,
      days_since_go_live: exp.goLive ? daysBetween(exp.goLive, AS_OF) : '',
      ticket_golive_dates: open.map((t) => toDate(t.properties[TICKET_GOLIVE_PROP]) || '(blank)').join('; '),
      ticket_group_ids: open.map((t) => t.properties[TICKET_GROUP_PROP] || '(blank)').join('; '),
      notes: notes.join('; '),
      contact_result: contactResult,
      primary_contact_ids: primaryIds.join('; '),
      primary_contacts: primaryIds.map((id) => contactName.get(id) || id).join('; '),
      missing_contact_ids: missingContacts.join('; '),
      missing_contacts: missingContacts.map((id) => contactName.get(id) || id).join('; '),
      ticket_contacts: [...onTicket].map((id) => contactName.get(id) || id).join('; '),
      ticket_contact_count: onTicket.size,
      primary_on_ticket: primaryIds.length ? (missingContacts.length ? 'No' : 'Yes') : 'No Primary Contact set',
      suggested_contact_ids: suggested.join('; '),
      suggested_contacts: suggested.map((id) => contactName.get(id) || id).join('; '),
      suggested_is_primary: primaryIds.length ? 'Yes' : 'No',
      wrong_contact_ids: wrongContacts.join('; '),
      missing_contact_companies: missingWhere.join('; '),
      ticket_primary_company: primaryCo ? (u.members.find((m) => m.id === primaryCo) || {}).name || primaryCo : '',
      wrong_contacts: wrongContacts.map((id) => contactName.get(id) || id).join('; '),
      allowed_contacts: allowedIds.map((id) => contactName.get(id) || id).join('; '),
      companies_without_primary_contact: active.filter((m) => primaryContactsOf(m.id).length === 0).map((m) => m.name).join('; '),
      open_ticket_count: open.length,
      actual_stages: open.map((t) => STAGE_LABEL_BY_ID[t.properties.hs_pipeline_stage] || t.properties.hs_pipeline_stage).join('; '),
      ticket_ids: open.map((t) => t.id).join('; '),
      company_ids: active.map((m) => m.id).join('; '),
      company_names: active.map((m) => m.name).join('; '),
      result: issues.length ? 'FAIL' : 'PASS',
      issues: issues.join(', '),
      company_urls: active.map((m) => companyUrl(m.id)).filter(Boolean).join(' '),
      ticket_urls: open.map((t) => ticketUrl(t.id)).filter(Boolean).join(' '),
    };
    orgRows.push(row);
    if (issues.length) findingRows.push(row);
  }

  const sortRows = (a, b) => a.organization.localeCompare(b.organization);
  orgRows.sort(sortRows);
  findingRows.sort(sortRows);

  // 5b. Inventory of every Facility Group defined in HubSpot
  const groupRows = [];
  const unitByGroup = new Map([...units.values()].filter((u) => u.isGroup).map((u) => [u.members[0].group, u]));
  for (const opt of groupProp.options || []) {
    const u = unitByGroup.get(opt.value);
    const members = u ? u.members : [];
    const by = (st) => members.filter((m) => m.status === st).length;
    const live = by('Yes') + by('Offboarding');
    const onb = by('No');
    const openT = u ? [...u.tickets.values()].filter((t) => t.properties.hs_pipeline_stage !== STAGES.LOST.id) : [];
    const ticketsPerCompany = openT.map((t) => (ticketCompanies.get(t.id) || []).filter((id) => members.some((m) => m.id === id)).length);
    const status = members.length === 0 ? 'No companies' : live && onb ? 'Live and Onboarding' : live ? 'All Live' : onb ? 'All Onboarding' : 'Not active';
    const expected = live || onb ? 1 : 0;
    groupRows.push({
      group_id: opt.value,
      group: opt.label,
      status,
      companies: members.length,
      live_companies: live,
      onboarding_companies: onb,
      other_companies: members.length - live - onb,
      expected_tickets: expected,
      open_tickets: openT.length,
      extra_tickets: Math.max(0, openT.length - expected),
      tickets_on_one_company: ticketsPerCompany.filter((n) => n === 1).length,
      tickets_on_several_companies: ticketsPerCompany.filter((n) => n > 1).length,
      result: openT.length === expected ? 'OK' : openT.length > expected ? 'Duplicates' : 'Missing',
      ticket_ids: openT.map((t) => t.id).join('; '),
      first_created: openT.length ? openT.map((t) => t.properties.createdate).sort()[0] : '',
      last_created: openT.length ? openT.map((t) => t.properties.createdate).sort().slice(-1)[0] : '',
    });
  }
  groupRows.sort((a, b) => a.group.localeCompare(b.group));

  // 5c. The workflows that run this process
  // Does every path from the start reach the "link to group ticket" step only
  // after a wait of at least a day? (null when the flow has no such step)
  const LINK_ACTION = '0-63189541'; const DELAY_ACTION = '0-1';
  const linkAfterWait = (f) => {
    const A = new Map((f.actions || []).map((a) => [a.actionId, a]));
    const nexts = (a) => [a.connection?.nextActionId, a.defaultBranch?.nextActionId,
      ...(a.listBranches || []).map((b) => b.connection?.nextActionId), ...(a.staticBranches || []).map((b) => b.connection?.nextActionId)].filter(Boolean);
    let found = false; let ok = true; const seen = new Set();
    const walk = (id, waited) => {
      const a = A.get(id); if (!a || seen.has(id + waited)) return; seen.add(id + waited);
      if (a.actionTypeId === LINK_ACTION) { found = true; if (!waited) ok = false; }
      const minutes = a.actionTypeId === DELAY_ACTION ? Number(a.fields?.delta || 0) * ({ MINUTES: 1, HOURS: 60, DAYS: 1440 }[a.fields?.time_unit] || 1) : 0;
      nexts(a).forEach((n) => walk(n, waited || minutes >= 1440));
    };
    walk(f.startActionId, false);
    return found ? ok : null;
  };
  // Company->contact association types the "create ticket" steps copy onto the ticket
  const contactCopyTypes = (f) => [...new Set((f.actions || []).filter((a) => a.actionTypeId === '0-14')
    .flatMap((a) => a.fields?.associations || [])
    .filter((x) => x.value?.type === 'COPY_ASSOCIATION' && x.target?.associationTypeId === 16)
    .map((x) => `${x.value.sourceSpec?.associationCategory}:${x.value.sourceSpec?.associationTypeId}`))];
  // Ticket stages a workflow's "set property" steps move tickets to
  const setStages = (f) => (f.actions || [])
    .filter((a) => a.fields?.property_name === 'hs_pipeline_stage')
    .map((a) => a.fields.value?.staticValue).filter(Boolean);
  // Days in each "go-live date is before N days ago" wait, in step order
  // Days after go-live in each stage wait, in step order. Handles both
  // "wait until go-live is before N days ago" (event wait) and "delay until
  // N minutes after the account go-live date" (date delay).
  const UNIT_MIN = { MINUTES: 1, HOURS: 60, DAYS: 1440 };
  const waitDays = (f) => (f.actions || [])
    .slice().sort((a, b) => Number(a.actionId) - Number(b.actionId))
    .flatMap((a) => {
      if (a.fields?.event_filter_branches) {
        return a.fields.event_filter_branches.flatMap((b) => b.filters || [])
          .map((x) => x.operation?.timePoint?.offset?.days).filter((d) => typeof d === 'number').map((d) => Math.abs(d));
      }
      if (a.fields?.date?.propertyName === TICKET_GOLIVE_PROP && a.fields.delta !== undefined) {
        const tod = a.fields.time_of_day ? a.fields.time_of_day.hour * 60 + (a.fields.time_of_day.minute || 0) : 0;
        return [Math.ceil((Number(a.fields.delta) * (UNIT_MIN[a.fields.time_unit] || 1) + tod) / 1440)];
      }
      return [];
    });
  const WORKFLOW_IDS = ['1949527732', '1949531024', '1949530218', '1954264917'];
  const workflows = [];
  for (const id of WORKFLOW_IDS) {
    try {
      const f = await hs('GET', `/automation/v4/flows/${id}`);
      // Lists the trigger depends on, with their filters
      const listIds = [...new Set(JSON.stringify(f.enrollmentCriteria || {}).match(/"listId":"?\d+/g) || [])].map((m) => m.replace(/\D/g, ''));
      const lists = [];
      for (const listId of listIds) {
        try {
          const l = await hs('GET', `/crm/v3/lists/${listId}?includeFilters=true`);
          lists.push({ id: listId, name: l.list?.name || '', filter_branch: l.list?.filterBranch || null });
        } catch (e) { lists.push({ id: listId, name: '(could not read)', filter_branch: null }); }
      }
      workflows.push({ id, name: f.name, enabled: f.isEnabled, updated_at: f.updatedAt, enrollment: f.enrollmentCriteria?.type || '', wait_days: waitDays(f), enrollment_criteria: f.enrollmentCriteria || null, lists, sets_stages: setStages(f), link_after_wait: linkAfterWait(f), contact_copy_types: contactCopyTypes(f), url: PORTAL_ID ? `https://app.hubspot.com/workflows/${PORTAL_ID}/platform/flow/${id}/edit` : '' });
    } catch (e) {
      workflows.push({ id, name: '(could not read)', enabled: null, updated_at: '', enrollment: '', url: '' });
    }
  }

  // 6. Write outputs
  fs.mkdirSync(OUT_DIR, { recursive: true });
  const orgCols = [
    'organization', 'type', 'segment', 'group_mix', 'result', 'issues', 'expected_stage', 'actual_stages', 'open_ticket_count',
    'expected_basis', 'days_since_go_live', 'ticket_golive_dates', 'ticket_group_ids', 'notes',
    'active_companies', 'companies', 'ticket_ids', 'company_urls', 'ticket_urls',
  ];
  writeCsv(path.join(OUT_DIR, 'organizations.csv'), orgRows, orgCols);
  writeCsv(path.join(OUT_DIR, 'findings.csv'), findingRows, orgCols);
  writeCsv(path.join(OUT_DIR, 'tickets.csv'), ticketRows, [
    'ticket_id', 'ticket_subject', 'ticket_stage', 'ticket_created', 'issues', 'organizations', 'associated_companies', 'ticket_url',
  ]);

  const count = (code) => orgRows.filter((r) => r.issues.split(', ').includes(code)).length;
  const summary = {
    as_of: AS_OF,
    in_scope_companies: inScopeRaw.length,
    organizations: orgRows.length,
    facility_groups: orgRows.filter((r) => r.type === 'Facility Group').length,
    passing: orgRows.filter((r) => r.result === 'PASS').length,
    failing: findingRows.length,
    missing_ticket: count('MISSING_TICKET'),
    duplicate_tickets: count('DUPLICATE_TICKETS'),
    wrong_stage: count('WRONG_STAGE'),
    missing_go_live_date: count('MISSING_GO_LIVE_DATE'),
    go_live_in_future: count('GO_LIVE_DATE_IN_FUTURE'),
    ticket_group_id_mismatch: count('TICKET_GROUP_ID_MISMATCH'),
    ticket_golive_date_mismatch: count('TICKET_GOLIVE_DATE_MISMATCH'),
    tickets_with_contact: orgRows.filter((r) => r.contact_result === 'OK').length,
    tickets_with_primary_contact: orgRows.filter((r) => r.contact_result === 'OK' && r.primary_on_ticket === 'Yes').length,
    ticket_has_no_contact: orgRows.filter((r) => r.contact_result === 'TICKET_HAS_NO_CONTACT').length,
    no_primary_or_owner_on_company: orgRows.filter((r) => r.contact_result === 'NO_PRIMARY_OR_OWNER_ON_COMPANY').length,
    wrong_contact_on_ticket: orgRows.filter((r) => r.contact_result === 'WRONG_CONTACT_ON_TICKET').length,
    primary_owner_not_on_ticket: orgRows.filter((r) => r.contact_result === 'OK' && r.missing_contact_ids).length,
    tickets_total: tickets.length,
    tickets_no_company: ticketRows.filter((r) => r.issues.includes('NO_COMPANY_ASSOCIATED')).length,
    tickets_spanning_orgs: ticketRows.filter((r) => r.issues.includes('SPANS_MULTIPLE_ORGANIZATIONS')).length,
    tickets_on_inactive_companies: ticketRows.filter((r) => r.issues.includes('COMPANY_NOT_ACTIVE_BUT_TICKET_OPEN')).length,
  };
  fs.writeFileSync(path.join(OUT_DIR, 'summary.json'), JSON.stringify(summary, null, 2) + '\n');
  fs.writeFileSync(path.join(OUT_DIR, 'results.json'), JSON.stringify({ summary, organizations: orgRows, tickets: ticketRows, groups: groupRows, workflows }, null, 2) + '\n');
  console.log(JSON.stringify(summary, null, 2));
  console.log(`\nWrote results to ${OUT_DIR}`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
