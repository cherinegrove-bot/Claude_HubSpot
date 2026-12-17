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
  COMPANY_NOT_ACTIVE_BUT_TICKET_OPEN: 'Companies are Lost (or On Hold) but ticket is still open',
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
  'Not active': 'No Live, Offboarding or Onboarding companies (Lost, On Hold)',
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
// Workflows the checks below refer to
const wf = (id) => workflows.find((w) => w.id === id) || {};
const createWf = wf('1949527732'); const moveWf = wf('1949530218'); const contactWf = wf('1954264917');
// Contacts: every ticket needs a contact, and only contacts labelled
// "Primary Contact" or "Owner" on the company belong on it.
for (const o of organizations) {
  const tid = split(o.ticket_ids)[0];
  const tName = tid ? ticketById.get(tid)?.ticket_subject || tid : '';
  const company = split(o.company_names).slice(0, 3).join(', ') + (split(o.company_names).length > 3 ? ', …' : '');
  const base = { organization: o.organization, ticket: tName, ticket_url: HS('0-5', tid), company, company_url: HS('0-2', split(o.company_ids)[0]) };
  const whereOf = (i) => split(o.missing_contact_companies)[i] || '';
  const wfNote = (where) => (!contactWf.enabled ? ' The ticket-contact workflow is off, so nothing adds it automatically.'
    : where.includes('(ticket primary company)') ? ' The ticket-contact workflow should add it; if it has not, check the ticket is in its trigger list.'
      : ` The ticket-contact workflow only copies from the ticket's primary company${o.ticket_primary_company ? ` (${o.ticket_primary_company})` : ''}, so it will not add this one.`);
  if (o.contact_result === 'TICKET_HAS_NO_CONTACT') {
    const ids = split(o.missing_contact_ids); const names = split(o.missing_contacts);
    ids.forEach((cid, i) => addError({ ...base, category: 'Ticket has no contact',
      contact: names[i] || cid, contact_url: HS('0-1', cid),
      problem: `The ticket has no contact. ${names[i] || 'This contact'} is a Primary Contact or Owner on ${whereOf(i) || 'the company'}.`,
      fix: `Associate ${names[i] || 'this contact'} with the ticket.` + wfNote(whereOf(i)) }));
  }
  if (o.contact_result === 'OK' && o.missing_contact_ids) {
    const ids = split(o.missing_contact_ids); const names = split(o.missing_contacts);
    ids.forEach((cid, i) => addError({ ...base, category: 'Primary/Owner not on ticket',
      contact: names[i] || cid, contact_url: HS('0-1', cid),
      problem: `${names[i] || 'This contact'} is a Primary Contact or Owner on ${whereOf(i) || 'the company'} but is not on the ticket. The ticket has: ${o.ticket_contacts}.`,
      fix: `Associate ${names[i] || 'this contact'} with the ticket. The ticket-contact workflow only runs on tickets with no contact, so this has to be done by hand.` }));
  }
  if (o.contact_result === 'NO_PRIMARY_OR_OWNER_ON_COMPANY') {
    addError({ ...base, category: 'No Primary Contact or Owner',
      problem: 'The ticket has no contact, and ' + (o.type === 'Facility Group' ? 'no company in the group has' : 'the company has no') + ' contact labelled "Primary Contact" or "Owner". This stays flagged until one is set.',
      fix: 'Label the right contact "Primary Contact" or "Owner" on the company, then associate them with the ticket.' });
  }
  if (o.contact_result === 'WRONG_CONTACT_ON_TICKET') {
    const ids = split(o.wrong_contact_ids); const names = split(o.wrong_contacts);
    ids.forEach((cid, i) => addError({ ...base, category: 'Wrong contact on ticket',
      contact: names[i] || cid, contact_url: HS('0-1', cid),
      problem: `${names[i] || 'This contact'} is on the ticket but is not a Primary Contact or Owner on the company.`,
      fix: 'Remove this contact from the ticket.' + (o.allowed_contacts ? ` Keep ${o.allowed_contacts}.` : '') }));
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
      problem: 'All its companies are Lost or On Hold, but the ticket is still open.', fix: 'If they are Lost, the Lost Accounts workflow should move it; otherwise move it to Lost Accounts by hand.' });
  }
}
// Workflow problems
const LOST = '1510539871';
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
const STATUS = { Yes: 'Live', No: 'Onboarding', Offboarding: 'Offboarding' };
// Ticket Create is manual enrollment by choice, so that is not flagged.
if (createWf.link_after_wait === false) {
  addError({ severity: 'Workflow', category: 'Workflow logic', ticket: createWf.name, ticket_url: createWf.url,
    problem: 'The step that links a company to its group\'s existing ticket runs before the 7-day wait. A second company in the group enrolled before the first one\'s ticket exists is never linked, and creates a duplicate.',
    fix: 'Move the "link to the group\'s ticket" step to after the 7-day wait.' });
}
if (moveWf.enabled === false) addError({ severity: 'Workflow', category: 'Workflow off', ticket: moveWf.name, ticket_url: moveWf.url,
  problem: 'This workflow is off, so tickets do not move to the next stage as accounts age.', fix: 'Turn it on once it has been checked.' });
const moveWaits = moveWf.wait_days || [];
if (moveWaits.length && (moveWaits[0] !== 182 || moveWaits[moveWaits.length - 1] !== 365)) {
  addError({ severity: 'Workflow', category: 'Workflow logic', ticket: moveWf.name || 'Customer Engagement Ticket | Move Live Stages', ticket_url: moveWf.url,
    problem: `It moves tickets ${moveWaits.join(' / ')} days after go-live. It should be 182 days (to "Accounts below 1 year") and then 365 days (to "1 Year Plus").`,
    fix: 'Set the first wait to 182 days and the second to 365 days.' });
}
const copies = createWf.contact_copy_types || [];
if (contactWf.id && contactWf.enabled === false) {
  addError({ severity: 'Workflow', category: 'Workflow off', ticket: contactWf.name, ticket_url: contactWf.url,
    problem: 'The ticket-contact workflow is off, so tickets created without a contact are not fixed.', fix: 'Turn it on.' });
}
// The ticket-contact workflow adds Primary Contact > Contact with Primary Company > any contact
// after creation, so the Create workflow's own contact copying only matters without it.
const badCopies = copies.filter((c) => !['USER_DEFINED:1', 'USER_DEFINED:3'].includes(c));
if (createWf.id && badCopies.length) {
  addError({ severity: 'Workflow', category: 'Workflow logic', ticket: createWf.name, ticket_url: createWf.url,
    problem: `When it creates a ticket, it also copies contacts with association ${badCopies.join(', ')}. Only "Primary Contact" and "Owner" contacts belong on the ticket.`,
    fix: 'Copy only the "Primary Contact" and "Owner" associations.' });
}
if (!lostWf.id) {
  addError({ severity: 'Workflow', category: 'Workflow gap', ticket: 'No workflow',
    problem: 'Nothing moves a ticket to "Lost Accounts" when its companies become Lost.',
    fix: 'Add a step, or a workflow, for Status changes to Lost.' });
} else {
  const active = statusFilter(lostWf).filter((v) => STATUS[v]);
  if (active.length) addError({ severity: 'Workflow', category: 'Workflow logic', ticket: lostWf.name, ticket_url: lostWf.url,
    problem: `It moves tickets to "Lost Accounts" when the company's Status is ${active.map((v) => STATUS[v]).join(' or ')}, which is the wrong way round.`,
    fix: 'Change the trigger to company Status is Lost.' });
  if (lostWf.enabled === false) addError({ severity: 'Workflow', category: 'Workflow off', ticket: lostWf.name, ticket_url: lostWf.url,
    problem: 'This workflow is off, so tickets stay open when their companies are lost.', fix: 'Turn it on once it has been checked.' });
}
// Stage changes due in the next 30 days (own section, not errors)
const asOf = Date.parse(summary.as_of);
const day = (n) => new Date(asOf + n * 86400000).toISOString().slice(0, 10);
const stageChanges = [];
for (const o of organizations.filter((x) => x.segment === 'Live' && x.days_since_go_live !== '' && x.result === 'PASS')) {
  const d = Number(o.days_since_go_live);
  let next = null;
  if (d >= 152 && d <= 181) next = ['Accounts below 1 year', 182 - d];
  if (d >= 335 && d <= 364) next = ['1 Year Plus', 365 - d];
  if (!next) continue;
  const tid = split(o.ticket_ids)[0];
  stageChanges.push({
    organization: o.organization, ticket: ticketById.get(tid)?.ticket_subject || tid, ticket_url: HS('0-5', tid),
    company: split(o.company_names).slice(0, 3).join(', ') + (split(o.company_names).length > 3 ? ', …' : ''), company_url: HS('0-2', split(o.company_ids)[0]),
    current_stage: o.actual_stages, next_stage: next[0], due_date: day(next[1]), days_until: next[1], days_live: d, go_live_basis: o.expected_basis,
    note: moveWf.enabled ? 'Move Live Stages moves it on this date.' : 'Move Live Stages is off: move it by hand on this date.',
  });
}
stageChanges.sort((x, y) => x.days_until - y.days_until || x.organization.localeCompare(y.organization));
stageChanges.forEach((r, i) => { r.id = `s${String(i + 1).padStart(3, '0')}`; });
write('stage_changes.json', stageChanges);
const SEV = { Error: 0, Workflow: 1 };
errors.sort((a, b) => SEV[a.severity] - SEV[b.severity] || a.category.localeCompare(b.category) || a.organization.localeCompare(b.organization) || a.ticket.localeCompare(b.ticket));
errors.forEach((r, i) => { r.id = `e${String(i + 1).padStart(3, '0')}`; });
write('errors.json', errors);
const CAT_ORDER = [...new Set(errors.map((r) => r.category))];
write('error_categories.json', CAT_ORDER.map((c) => ({ category: c, severity: errors.find((r) => r.category === c).severity, items: errors.filter((r) => r.category === c).length })));
write('contact_summary.json', [
  { key: 'ok', label: 'Ticket has every Primary/Owner contact', organizations: organizations.filter((o) => o.contact_result === 'OK' && !o.missing_contact_ids).length },
  { key: 'partial', label: 'Ticket has a contact, but a Primary/Owner is missing', organizations: organizations.filter((o) => o.contact_result === 'OK' && o.missing_contact_ids).length },
  { key: 'missing', label: 'Ticket has no contact', organizations: organizations.filter((o) => ['TICKET_HAS_NO_CONTACT', 'NO_PRIMARY_OR_OWNER_ON_COMPANY'].includes(o.contact_result)).length },
  { key: 'none', label: 'No Primary Contact or Owner on the company', organizations: organizations.filter((o) => o.contact_result === 'NO_PRIMARY_OR_OWNER_ON_COMPANY').length },
  { key: 'wrong', label: 'Ticket has a contact that is not Primary or Owner', organizations: organizations.filter((o) => o.contact_result === 'WRONG_CONTACT_ON_TICKET').length },
  { key: 'noticket', label: 'No ticket to check', organizations: organizations.filter((o) => o.contact_result === 'NO_TICKET').length },
]);
write('error_summary.json', ['Error', 'Workflow'].map((sev) => ({ severity: sev, items: errors.filter((r) => r.severity === sev).length })));
write('workflows.json', workflows.map(({ enrollment_criteria, lists, contact_copy_types, ...w }) => ({ ...w, status: w.enabled === true ? 'On' : w.enabled === false ? 'Off' : 'Unknown' })));

// Links for the detail tables
write('organizations.json', organizations.map((o) => ({
  organization: o.organization, segment: o.segment, type: o.type, result: o.result,
  expected_stage: o.expected_stage, actual_stage: o.actual_stages || '(none)', tickets: o.open_ticket_count,
  companies: Number(o.live_companies) + Number(o.onboarding_companies), go_live_basis: o.expected_basis,
  days_live: o.days_since_go_live === '' ? null : o.days_since_go_live,
  group_mix: o.group_mix || '', ticket_ids: o.ticket_ids, company_ids: o.company_ids,
  contact_result: o.contact_result === 'OK' && o.missing_contact_ids ? 'Primary/Owner missing' : { OK: 'OK', TICKET_HAS_NO_CONTACT: 'No contact on ticket', NO_PRIMARY_OR_OWNER_ON_COMPANY: 'No Primary/Owner on company', WRONG_CONTACT_ON_TICKET: 'Wrong contact on ticket', NO_TICKET: 'No ticket' }[o.contact_result] || '',
  primary_contacts: o.primary_contacts || '',
  ticket_contacts: o.ticket_contacts || '',
  link: HS('0-2', split(o.company_ids)[0]),
})));

console.log('Wrote dashboard data to', outDir);
