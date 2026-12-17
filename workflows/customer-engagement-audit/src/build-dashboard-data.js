#!/usr/bin/env node
/**
 * Turns the audit's results.json into the JSON files the Customer Engagement
 * dashboard reads: expected vs actual tickets per stage, a summary per
 * segment (Live / Onboarding), risk items, and the organization detail.
 *
 * Usage: node src/build-dashboard-data.js <audit-output-dir> <dashboard-out-dir>
 */
const fs = require('fs');
const path = require('path');

const [inDir, outDir] = process.argv.slice(2);
if (!inDir || !outDir) {
  console.error('Usage: node src/build-dashboard-data.js <audit-output-dir> <dashboard-out-dir>');
  process.exit(1);
}
const { summary, organizations, tickets } = JSON.parse(fs.readFileSync(path.join(inDir, 'results.json'), 'utf8'));
const code = fs.readFileSync(__filename, 'utf8');
const meta = [
  { label: 'build-dashboard-data.js', value: code, type: 'code', lang: 'javascript' },
  { label: 'Input', value: 'results.json from workflows/customer-engagement-audit/src/audit.js' },
  { label: 'Audit date', value: summary.as_of },
];
fs.mkdirSync(outDir, { recursive: true });
const write = (name, rows) => fs.writeFileSync(path.join(outDir, name), JSON.stringify({ rows, meta }, null, 1) + '\n');

const SEGMENT_STAGES = {
  Live: ['Accounts below 6 months', 'Accounts below 1 year', '1 Year Plus'],
  Onboarding: ['Onboarding Clients'],
};
const ALL_STAGES = ['Onboarding Clients', 'Accounts below 6 months', 'Accounts below 1 year', '1 Year Plus'];
const split = (v) => (v ? String(v).split('; ').filter(Boolean) : []);
const has = (r, code) => split(r.issues.replace(/, /g, '; ')).includes(code);

// Expected vs actual tickets per stage, for each segment. A stage that only
// shows up on the actual side (a ticket in the wrong stage) still gets a row.
const stageRows = [];
for (const seg of ['Live', 'Onboarding']) {
  const orgs = organizations.filter((o) => o.segment === seg);
  for (const stage of ALL_STAGES) {
    const expected = orgs.filter((o) => o.expected_stage === stage).length;
    const actual = orgs.reduce((n, o) => n + split(o.actual_stages).filter((s) => s === stage).length, 0);
    if (!SEGMENT_STAGES[seg].includes(stage) && expected === 0 && actual === 0) continue;
    stageRows.push({ key: `${seg}|${stage}`, segment: seg, stage, expected, actual, difference: actual - expected });
  }
  const unknown = orgs.filter((o) => o.expected_stage === '(unknown)').length;
  if (unknown) stageRows.push({ key: `${seg}|(no go-live date)`, segment: seg, stage: '(no go-live date)', expected: unknown, actual: 0, difference: -unknown });
}
write('expected_vs_actual.json', stageRows);

// One summary row per segment
const segRows = ['Live', 'Onboarding'].map((seg) => {
  const orgs = organizations.filter((o) => o.segment === seg);
  const sum = (f) => orgs.reduce((n, o) => n + Number(o[f] || 0), 0);
  return {
    segment: seg,
    companies: seg === 'Live' ? sum('live_companies') : organizations.reduce((n, o) => n + Number(o.onboarding_companies || 0), 0),
    // Onboarding companies that sit in a group with a Live company are covered by that group's ticket
    onboarding_in_live_groups: seg === 'Onboarding' ? organizations.filter((o) => o.segment === 'Live').reduce((n, o) => n + Number(o.onboarding_companies || 0), 0) : 0,
    groups: orgs.filter((o) => o.type === 'Facility Group').length,
    single_companies: orgs.filter((o) => o.type === 'Single Company').length,
    expected_tickets: orgs.length,
    actual_tickets: sum('open_ticket_count'),
    correct: orgs.filter((o) => o.result === 'PASS').length,
    missing: orgs.filter((o) => has(o, 'MISSING_TICKET')).length,
    duplicates: orgs.filter((o) => has(o, 'DUPLICATE_TICKETS')).length,
    wrong_stage: orgs.filter((o) => has(o, 'WRONG_STAGE')).length,
  };
});
write('segments.json', segRows);

// Whole pipeline reconciliation
const onOrgs = organizations.reduce((n, o) => n + Number(o.open_ticket_count || 0), 0);
write('pipeline.json', [
  { key: 'total', label: 'Tickets in the Customer Engagement Pipeline', tickets: summary.tickets_total },
  { key: 'on_live', label: 'On Live organizations', tickets: segRows[0].actual_tickets },
  { key: 'on_onboarding', label: 'On Onboarding organizations', tickets: segRows[1].actual_tickets },
  { key: 'other', label: 'Not on any Live or Onboarding organization', tickets: summary.tickets_total - onOrgs },
]);

// Risk items
const ISSUE_TEXT = {
  MISSING_TICKET: 'No Customer Engagement ticket',
  DUPLICATE_TICKETS: 'More than one ticket for this organization',
  WRONG_STAGE: 'Ticket is in the wrong stage',
  MISSING_GO_LIVE_DATE: 'Live, but no Actual Go Live Date',
  GO_LIVE_DATE_IN_FUTURE: 'Live, but Actual Go Live Date is in the future',
  TICKET_GROUP_ID_MISMATCH: "Ticket's Facility Group ID doesn't match the group",
  TICKET_GOLIVE_DATE_MISMATCH: "Ticket's Account go-live date doesn't match the company",
  NO_COMPANY_ASSOCIATED: 'Ticket has no company associated',
  SPANS_MULTIPLE_ORGANIZATIONS: 'Ticket is on companies in more than one organization',
  COMPANY_NOT_ACTIVE_BUT_TICKET_OPEN: 'Companies are Lost/Offboarding but ticket is still open',
};
const risks = [];
let n = 0;
for (const o of organizations) {
  for (const code of o.issues ? o.issues.split(', ') : []) {
    risks.push({
      id: `r${++n}`, severity: 'High', kind: 'Organization', name: o.organization, segment: o.segment,
      issue: ISSUE_TEXT[code] || code,
      detail: code === 'WRONG_STAGE' ? `Expected ${o.expected_stage}, ticket is in ${o.actual_stages}` : `Expected ${o.expected_stage}. ${o.companies}`,
      link: (o.ticket_urls || o.company_urls).split(' ')[0] || '',
    });
  }
  for (const note of o.notes ? o.notes.split('; ') : []) {
    const unlinked = note.includes('not associated');
    risks.push({
      id: `r${++n}`, severity: unlinked ? 'Medium' : 'Low', kind: 'Organization', name: o.organization, segment: o.segment,
      issue: unlinked ? 'Group company not on the group ticket' : note,
      detail: unlinked ? note.replace(/^\d+ group company\(ies\) not associated to the ticket: /, '') + ' is not associated to ticket ' + o.ticket_ids : o.companies,
      link: (o.ticket_urls || o.company_urls).split(' ')[0] || '',
    });
  }
}
for (const t of tickets) {
  for (const code of t.issues ? t.issues.split(', ') : []) {
    risks.push({
      id: `r${++n}`, severity: 'Medium', kind: 'Ticket', name: t.ticket_subject, segment: '',
      issue: ISSUE_TEXT[code] || code,
      detail: `Ticket ${t.ticket_id}, stage ${t.ticket_stage}, created ${t.ticket_created}`,
      link: t.ticket_url,
    });
  }
}
const order = { High: 0, Medium: 1, Low: 2 };
risks.sort((a, b) => order[a.severity] - order[b.severity] || a.name.localeCompare(b.name));
write('risks.json', risks);

// Organization detail
write('organizations.json', organizations.map((o) => ({
  organization: o.organization, segment: o.segment, type: o.type, result: o.result,
  expected_stage: o.expected_stage, actual_stage: o.actual_stages || '(none)', tickets: o.open_ticket_count,
  companies: Number(o.live_companies) + Number(o.onboarding_companies), go_live_basis: o.expected_basis,
  days_live: o.days_since_go_live === '' ? null : o.days_since_go_live, link: (o.ticket_urls || o.company_urls).split(' ')[0] || '',
})));
// Every Facility Group defined in HubSpot
const groups = (JSON.parse(fs.readFileSync(path.join(inDir, 'results.json'), 'utf8')).groups || []).map((g) => ({
  ...g,
  created_window_seconds: g.first_created ? Math.round((Date.parse(g.last_created) - Date.parse(g.first_created)) / 1000) : null,
  first_created: g.first_created ? g.first_created.slice(0, 19).replace('T', ' ') + ' UTC' : '',
}));
write('groups.json', groups);

// Groups rolled up by status
const STATUS_ORDER = ['All Live', 'Live and Onboarding', 'All Onboarding', 'Not active', 'No companies'];
const STATUS_TEXT = {
  'All Live': 'Every company Live',
  'Live and Onboarding': 'Some Live, some Onboarding',
  'All Onboarding': 'Every company Onboarding',
  'Not active': 'No Live or Onboarding companies (Lost, Offboarding, On Hold)',
  'No companies': 'No companies use this group name',
};
write('group_status.json', STATUS_ORDER.map((st) => {
  const gs = groups.filter((g) => g.status === st);
  const sum = (f) => gs.reduce((n, g) => n + Number(g[f] || 0), 0);
  return {
    status: st, meaning: STATUS_TEXT[st], groups: gs.length, companies: sum('companies'),
    expected_tickets: sum('expected_tickets'), actual_tickets: sum('open_tickets'), extra_tickets: sum('extra_tickets'),
    groups_with_duplicates: gs.filter((g) => g.result === 'Duplicates').length,
    tickets_on_several_companies: sum('tickets_on_several_companies'), tickets_on_one_company: sum('tickets_on_one_company'),
  };
}));

// Where the duplicates are: every kind of organization
const kinds = [
  ['Single company, Live', (o) => o.type === 'Single Company' && o.segment === 'Live'],
  ['Single company, Onboarding', (o) => o.type === 'Single Company' && o.segment === 'Onboarding'],
  ['Group, every company Live', (o) => o.group_mix === 'All Live'],
  ['Group, Live and Onboarding', (o) => o.group_mix === 'Live and Onboarding'],
  ['Group, every company Onboarding', (o) => o.group_mix === 'All Onboarding'],
];
write('duplicates_by_kind.json', kinds.map(([kind, f]) => {
  const os = organizations.filter(f);
  const actual = os.reduce((n, o) => n + Number(o.open_ticket_count), 0);
  const dup = os.filter((o) => Number(o.open_ticket_count) > 1);
  return {
    kind, organizations: os.length, expected_tickets: os.length, actual_tickets: actual,
    with_duplicates: dup.length, extra_tickets: dup.reduce((n, o) => n + Number(o.open_ticket_count) - 1, 0),
  };
}));

// ---- Errors: one row per thing to fix, each with the records to click ----
const all = JSON.parse(fs.readFileSync(path.join(inDir, 'results.json'), 'utf8'));
const workflows = all.workflows || [];
const ticketById = new Map(tickets.map((t) => [t.ticket_id, t]));
const HS = (type, id) => (id ? `https://app.hubspot.com/contacts/45059701/record/${type}/${id}` : '');
const errors = [];
let e = 0;
const addError = (row) => errors.push({
  id: `e${String(++e).padStart(3, '0')}`, severity: 'Error', organization: '', ticket: '', ticket_url: '', company: '', company_url: '',
  keep_ticket: '', keep_ticket_url: '', contact: '', contact_url: '', problem: '', fix: '', ...row,
});

// Duplicate tickets: keep the oldest ticket in each organization, the rest are extra
for (const o of organizations.filter((x) => Number(x.open_ticket_count) > 1)) {
  const ts = split(o.ticket_ids).map((id) => ticketById.get(id)).filter(Boolean).sort((a, b) => a.created_at.localeCompare(b.created_at));
  const keep = ts[0];
  for (const t of ts.slice(1)) {
    const compIds = split(t.company_ids);
    const compNames = split(t.company_names);
    addError({
      category: 'Duplicate ticket', organization: o.organization,
      ticket: t.ticket_subject, ticket_url: HS('0-5', t.ticket_id),
      company: compNames.join(', '), company_url: HS('0-2', compIds[0]),
      keep_ticket: keep.ticket_subject, keep_ticket_url: HS('0-5', keep.ticket_id),
      problem: `${o.organization} is one Facility Group but has ${ts.length} tickets. This one is extra.`,
      fix: `Link ${compNames.join(', ')} to the kept ticket, then delete this ticket.`,
    });
  }
}
// Organizations with other problems
const ORG_PROBLEMS = {
  MISSING_TICKET: ['Missing ticket', 'Has no open Customer Engagement ticket.', 'Enroll one of its companies in the Create workflow.'],
  WRONG_STAGE: ['Wrong stage', null, 'Move the ticket to the expected stage.'],
  MISSING_GO_LIVE_DATE: ['Missing go-live date', 'Live, but no Actual Go Live Date, so the stage cannot be worked out.', 'Fill in Actual Go Live Date on the company.'],
  GO_LIVE_DATE_IN_FUTURE: ['Go-live date in the future', 'Live, but Actual Go Live Date is after today.', 'Correct the Actual Go Live Date.'],
  TICKET_GROUP_ID_MISMATCH: ['Ticket group ID wrong', "The ticket's Facility Group ID doesn't match the group.", 'Set Facility Group ID on the ticket to the group.'],
  TICKET_GOLIVE_DATE_MISMATCH: ['Ticket go-live date wrong', "The ticket's Account go-live date doesn't match the company, so the stage workflows will move it at the wrong time.", "Copy the company's Actual Go Live Date to the ticket."],
};
for (const o of organizations) {
  for (const code of o.issues ? o.issues.split(', ') : []) {
    if (code === 'DUPLICATE_TICKETS' || !ORG_PROBLEMS[code]) continue;
    const [category, problem, fix] = ORG_PROBLEMS[code];
    const tid = split(o.ticket_ids)[0];
    addError({
      category, organization: o.organization,
      ticket: tid ? ticketById.get(tid)?.ticket_subject || tid : '', ticket_url: HS('0-5', tid),
      company: split(o.company_names).join(', '), company_url: HS('0-2', split(o.company_ids)[0]),
      problem: problem || `Expected ${o.expected_stage}, ticket is in ${o.actual_stages}.`, fix,
    });
  }
}
// Contacts: every ticket needs at least one contact (Primary Contact preferred)
for (const o of organizations) {
  const tid = split(o.ticket_ids)[0];
  const tName = tid ? ticketById.get(tid)?.ticket_subject || tid : '';
  const company = split(o.company_names).slice(0, 3).join(', ') + (split(o.company_names).length > 3 ? ', …' : '');
  if (o.contact_result === 'TICKET_HAS_NO_CONTACT') {
    const ids = split(o.suggested_contact_ids); const names = [...new Set(split(o.suggested_contacts))];
    const primary = o.suggested_is_primary === 'Yes';
    addError({
      category: 'Ticket has no contact', organization: o.organization,
      ticket: tName, ticket_url: HS('0-5', tid), company, company_url: HS('0-2', split(o.company_ids)[0]),
      contact: names[0] || '', contact_url: HS('0-1', ids[0]),
      problem: 'The ticket has no contact associated.',
      fix: primary ? `Associate ${names.join(' / ')} (the company's Primary Contact).` : `Associate a contact from the company, e.g. ${names.join(' or ')}. No contact is labelled "Primary Contact" on the company.`,
    });
  }
  if (o.contact_result === 'NO_CONTACT_ON_COMPANY') {
    addError({
      category: 'Ticket has no contact', organization: o.organization,
      ticket: tName, ticket_url: HS('0-5', tid), company, company_url: HS('0-2', split(o.company_ids)[0]),
      problem: 'The ticket has no contact, and ' + (o.type === 'Facility Group' ? 'no company in the group has' : 'the company has') + (o.type === 'Facility Group' ? ' any contacts either.' : ' no contacts either.'),
      fix: 'Add the right contact to the company (ideally labelled "Primary Contact"), then to the ticket.',
    });
  }
}

// Tickets with no company, or on companies that are no longer active
const nameIndex = new Map();
for (const o of organizations) split(o.company_ids).forEach((id, i) => nameIndex.set(split(o.company_names)[i].toLowerCase(), { id, org: o }));
for (const t of tickets) {
  if (t.issues.includes('NO_COMPANY_ASSOCIATED')) {
    const guess = nameIndex.get(t.ticket_subject.replace(/\s*\(CE\)\s*$/, '').toLowerCase());
    const groupOrg = organizations.find((o) => o.organization.toLowerCase() === t.ticket_subject.replace(/\s*\(CE\)\s*$/, '').toLowerCase() && o.type === 'Facility Group');
    let fix = 'Link it to the right company, or delete it if it is not needed.';
    let company = '';
    let companyUrl = '';
    if (guess && Number(guess.org.open_ticket_count) === 0) { fix = `Link it to ${t.ticket_subject.replace(/\s*\(CE\)\s*$/, '')}.`; company = t.ticket_subject.replace(/\s*\(CE\)\s*$/, ''); companyUrl = HS('0-2', guess.id); }
    else if (guess || groupOrg) {
      const org = groupOrg || guess.org;
      fix = `${org.organization} already has its ticket, so this one looks like a stray: delete it.`;
      company = org.organization; companyUrl = HS('0-2', split(org.company_ids)[0]);
    }
    addError({ category: 'Ticket with no company', ticket: t.ticket_subject, ticket_url: HS('0-5', t.ticket_id), company, company_url: companyUrl,
      problem: `Not linked to any company (stage ${t.ticket_stage}, created ${t.ticket_created}), so it counts for no one.`, fix });
  }
  if (t.issues.includes('COMPANY_NOT_ACTIVE_BUT_TICKET_OPEN')) {
    addError({ category: 'Ticket on inactive company', ticket: t.ticket_subject, ticket_url: HS('0-5', t.ticket_id), company: t.company_names, company_url: HS('0-2', split(t.company_ids)[0]),
      problem: 'All its companies are Lost, Offboarding or On Hold, but the ticket is still open.', fix: 'Move it to Lost Accounts.' });
  }
}
// Workflow problems
const LOST = '1510539871';
const wf = (id) => workflows.find((w) => w.id === id) || {};
const createWf = wf('1949527732'); const moveWf = wf('1949530218');
const lostWf = workflows.find((w) => (w.sets_stages || []).includes(LOST)) || {};
// Company Status values a workflow's trigger requires on the associated company
const statusFilter = (w) => {
  const out = [];
  const walk = (x) => {
    if (!x || typeof x !== 'object') return;
    if (Array.isArray(x)) return x.forEach(walk);
    if (x.property === 'live' && x.operation?.values) out.push(...x.operation.values);
    Object.values(x).forEach(walk);
  };
  walk(w.enrollment_criteria);
  (w.lists || []).forEach((l) => walk(l.filter_branch));
  return out;
};
const STATUS = { Yes: 'Live', No: 'Onboarding' };
if (createWf.enrollment === 'MANUAL') {
  addError({ severity: 'Workflow', category: 'Workflow set-up', ticket: createWf.name, ticket_url: createWf.url,
    problem: 'Companies only get a ticket when someone enrolls them by hand, so a new Onboarding company gets no ticket on its own.',
    fix: 'Add an enrollment trigger, e.g. Status is Onboarding or Live, with re-enrollment on Status.' });
  addError({ severity: 'Workflow', category: 'Workflow logic', ticket: createWf.name, ticket_url: createWf.url,
    problem: 'The step that links a company to its group\'s existing ticket runs first, before the 7-day wait. If a second company in the group is enrolled before the first one\'s ticket exists (up to 7 days later), it is never linked, so after its own 7-day wait "Has CE ticket" says no and it creates a duplicate.',
    fix: 'Move the "link to the group\'s ticket" step to after the 7-day wait, just before "Has CE ticket".' });
}
if (moveWf.enabled === false) addError({ severity: 'Workflow', category: 'Workflow off', ticket: moveWf.name, ticket_url: moveWf.url,
  problem: 'This workflow is off, so tickets do not move to the next stage as accounts age.', fix: 'Turn it on once it has been checked.' });
if (moveWf.enabled && moveWf.enrollment === 'EVENT_BASED') addError({ severity: 'Workflow', category: 'Workflow set-up', ticket: moveWf.name, ticket_url: moveWf.url,
  problem: 'It is on, but it only enrolls a ticket when its trigger event happens. Tickets that already existed when it was turned on are not in it, so they will not move as they age.',
  fix: 'Enroll the existing Customer Engagement tickets in it once (e.g. from a ticket view: select all, "Enroll in workflow").' });
const moveWaits = moveWf.wait_days || [];
if (moveWaits.length && (moveWaits[0] !== 182 || moveWaits[moveWaits.length - 1] !== 365)) {
  addError({ severity: 'Workflow', category: 'Workflow logic', ticket: moveWf.name || 'Customer Engagement Ticket | Move Live Stages', ticket_url: moveWf.url,
    problem: `Its waits are "go-live more than ${moveWaits.join(' / ')} days ago". They should be 182 days (to "Accounts below 1 year") and then 365 days (to "1 Year Plus").`,
    fix: 'Set the first wait to 182 days and the second to 365 days.' });
}
addError({ severity: 'Workflow', category: 'Workflow logic', ticket: createWf.name || 'Customer Engagement Ticket Create', ticket_url: createWf.url,
  problem: 'When it creates a ticket, it only copies contacts with the "Contact with Primary Company" association. A company without one gets a ticket with no contact, and the preferred "Primary Contact" is not used.',
  fix: 'Copy the company\'s "Primary Contact" if set, otherwise any company contact.' });
if (!lostWf.id) {
  addError({ severity: 'Workflow', category: 'Workflow gap', ticket: 'No workflow',
    problem: 'Nothing moves a ticket to "Lost Accounts" when its companies become Lost or Offboarding.',
    fix: 'Add a step, or a workflow, for Status changes to Lost or Offboarding.' });
} else {
  const st = statusFilter(lostWf);
  const active = st.filter((v) => STATUS[v]);
  if (active.length) addError({ severity: 'Workflow', category: 'Workflow logic', ticket: lostWf.name, ticket_url: lostWf.url,
    problem: `${lostWf.enabled ? 'It is ON and ' : 'It '}moves tickets to "Lost Accounts" when the company's Status is ${active.map((v) => STATUS[v]).join(' or ')}. That is the wrong way round: any ticket newly linked to a ${active.map((v) => STATUS[v]).join('/')} company would be sent to Lost Accounts.`,
    fix: `Change the trigger to company Status is Lost or Offboarding${lostWf.enabled ? ', or turn it off until then' : ''}.` });
  else if (!st.length && lostWf.enrollment === 'MANUAL') addError({ severity: 'Workflow', category: 'Workflow set-up', ticket: lostWf.name, ticket_url: lostWf.url,
    problem: 'It is manual enrollment, so a ticket only goes to Lost Accounts when someone enrolls it.',
    fix: 'Trigger it from company Status changing to Lost (or Offboarding).' });
  else if (st.length) {
    const names = { Lost: 'Lost', Offboarding: 'Offboarding', 'On Hold': 'On Hold' };
    const missing = ['Offboarding'].filter((v) => !st.includes(v));
    const list = (lostWf.lists || [])[0];
    addError({ severity: 'Workflow', category: 'Workflow logic', ticket: lostWf.name, ticket_url: lostWf.url,
      problem: `It closes a ticket when ANY company on it has Status ${st.map((v) => names[v] || v).join(' or ')}${list ? ` (list "${list.name}")` : ''}. For a Facility Group, one company being lost would close the whole group's ticket, even while the others are still Live.${missing.length ? ` ${missing.join(' and ')} companies are not included, so their tickets stay open.` : ''}`,
      fix: `Only close the ticket when none of its companies is Onboarding or Live (add "no associated company with Status Onboarding or Live" to the list)${missing.length ? `, and decide whether ${missing.join('/')} should count` : ''}.` });
  }
  if (lostWf.enabled === false) addError({ severity: 'Workflow', category: 'Workflow off', ticket: lostWf.name, ticket_url: lostWf.url,
    problem: 'This workflow is off, so tickets stay open when their companies are lost.', fix: 'Turn it on once it has been checked.' });
}
// Tickets that will be in the wrong stage within 30 days because nothing moves them
const asOf = Date.parse(summary.as_of);
const day = (n) => new Date(asOf + n * 86400000).toISOString().slice(0, 10);
for (const o of organizations.filter((x) => x.segment === 'Live' && x.days_since_go_live !== '' && x.result === 'PASS')) {
  const d = Number(o.days_since_go_live);
  let next = null;
  if (d >= 153 && d <= 182) next = ['Accounts below 1 year', 183 - d];
  if (d >= 336 && d <= 365) next = ['1 Year Plus', 366 - d];
  if (!next) continue;
  const tid = split(o.ticket_ids)[0];
  addError({ severity: 'Due soon', category: 'Stage change due', organization: o.organization,
    ticket: ticketById.get(tid)?.ticket_subject || tid, ticket_url: HS('0-5', tid),
    company: split(o.company_names).slice(0, 3).join(', ') + (split(o.company_names).length > 3 ? ', …' : ''), company_url: HS('0-2', split(o.company_ids)[0]),
    problem: `Due to move to "${next[0]}" on ${day(next[1])}.${moveWf.enabled ? ' Move Live Stages is on, but only moves tickets enrolled in it.' : ' Move Live Stages is off, so nothing will move it.'}`,
    fix: moveWf.enabled ? 'Check the ticket is enrolled in Move Live Stages, or move it by hand on that date.' : 'Turn Move Live Stages on, or move it by hand on that date.' });
}
const SEV = { Error: 0, Workflow: 1, 'Due soon': 2 };
errors.sort((a, b) => SEV[a.severity] - SEV[b.severity] || a.category.localeCompare(b.category) || a.organization.localeCompare(b.organization) || a.ticket.localeCompare(b.ticket));
errors.forEach((r, i) => { r.id = `e${String(i + 1).padStart(3, '0')}`; });
write('errors.json', errors);
const CAT_ORDER = [...new Set(errors.map((r) => r.category))];
write('error_categories.json', CAT_ORDER.map((c) => ({ category: c, severity: errors.find((r) => r.category === c).severity, items: errors.filter((r) => r.category === c).length })));
write('contact_summary.json', [
  { key: 'ok', label: 'Ticket has a contact', organizations: organizations.filter((o) => o.contact_result === 'OK').length },
  { key: 'primary', label: '… of which the Primary Contact', organizations: organizations.filter((o) => o.contact_result === 'OK' && o.primary_on_ticket === 'Yes').length },
  { key: 'missing', label: 'Ticket has no contact', organizations: organizations.filter((o) => ['TICKET_HAS_NO_CONTACT', 'NO_CONTACT_ON_COMPANY'].includes(o.contact_result)).length },
  { key: 'none', label: 'No contact on the company either', organizations: organizations.filter((o) => o.contact_result === 'NO_CONTACT_ON_COMPANY').length },
  { key: 'noticket', label: 'No ticket to check', organizations: organizations.filter((o) => o.contact_result === 'NO_TICKET').length },
]);
write('error_summary.json', ['Error', 'Workflow', 'Due soon'].map((sev) => ({ severity: sev, items: errors.filter((r) => r.severity === sev).length })));
write('workflows.json', workflows.map(({ enrollment_criteria, lists, ...w }) => ({ ...w, status: w.enabled === true ? 'On' : w.enabled === false ? 'Off' : 'Unknown' })));

// Links for the detail tables
write('organizations.json', organizations.map((o) => ({
  organization: o.organization, segment: o.segment, type: o.type, result: o.result,
  expected_stage: o.expected_stage, actual_stage: o.actual_stages || '(none)', tickets: o.open_ticket_count,
  companies: Number(o.live_companies) + Number(o.onboarding_companies), go_live_basis: o.expected_basis,
  days_live: o.days_since_go_live === '' ? null : o.days_since_go_live,
  group_mix: o.group_mix || '', ticket_ids: o.ticket_ids, company_ids: o.company_ids,
  contact_result: { OK: 'OK', TICKET_HAS_NO_CONTACT: 'No contact on ticket', NO_CONTACT_ON_COMPANY: 'No contact on ticket or company', NO_TICKET: 'No ticket' }[o.contact_result] || '',
  primary_contacts: o.primary_contacts || '',
  ticket_contacts: o.ticket_contacts || '',
  link: HS('0-2', split(o.company_ids)[0]),
})));

console.log('Wrote dashboard data to', outDir);
