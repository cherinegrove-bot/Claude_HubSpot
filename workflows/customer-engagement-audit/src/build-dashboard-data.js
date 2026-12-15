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

console.log('Wrote dashboard data to', outDir);
