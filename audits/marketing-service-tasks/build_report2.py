"""Marketing Service Task Audit, organised by workflow.
Usage: python3 -I build_report2.py <data_dir> <out.html>
data_dir holds: rows2.json (step2b + fix_tickets), ppc_cmp.json, piperows.json, openinfo.json, meta.json
"""
import json, sys, html, os
from collections import Counter, defaultdict

D = sys.argv[1]; OUT = sys.argv[2]
HERE = os.path.dirname(os.path.abspath(__file__))
J = lambda f: json.load(open(os.path.join(D, f)))
R = J('rows2.json'); PC = J('ppc_cmp.json'); PIPE = J('piperows.json'); OI = J('openinfo.json'); M = J('meta.json')
RI = {r['id']: r for r in R}
P = '45059701'
esc = html.escape
def co(i, n): return f'<a href="https://app.hubspot.com/contacts/{P}/record/0-2/{i}" target="_blank" rel="noopener">{esc(n)}</a>'
def tk(i, n): return f'<a href="https://app.hubspot.com/contacts/{P}/record/0-5/{i}" target="_blank" rel="noopener">{esc(n)}</a>'
def ta(i, n): return f'<a href="https://app.hubspot.com/contacts/{P}/record/0-27/{i}" target="_blank" rel="noopener">{esc(n)}</a>'
TIER = {'Enterprise': 'Enterprise', 'TIER 1': 'Tier 1', 'TIER 2': 'Tier 2.1', 'Tier 2 - L2': 'Tier 2.2', 'TIER 3': 'Tier 3', 'N/A': 'N/A', None: '—'}
NAMED = ('Brock Hegr', 'Sarah Schlosberg', 'Mohammad Abudahab')
def wf_owner(r): return r['mpm'] if r['mpm'] in NAMED else 'Unassigned (queue)'
def table(head, rows, cls=''):
    if not rows: return '<p class="empty">None.</p>'
    return f'<div class="tw"><table class="{cls}"><thead><tr>' + ''.join(f'<th>{h}</th>' for h in head) + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in row) + '</tr>' for row in rows) + '</tbody></table></div>'

AR = [r for r in R if r['L5523']]; IM = [r for r in R if r['L5525']]; SA = [r for r in R if r['L5527']]; GA = [r for r in R if r['L5529']]
REV = AR + IM + SA
by = lambda L: sorted(L, key=lambda r: r['name'].lower())
def owners(L):
    c = Counter(wf_owner(r) for r in L)
    return ', '.join(f'{k.split()[0] if k in NAMED else "unassigned"} {v}' for k, v in sorted(c.items(), key=lambda x: -x[1]))
mismatch = by([r for r in REV if (r['tier'] in ('Enterprise', 'TIER 1') and r['mpm'] != 'Brock Hegr') or (r['tier'] == 'TIER 3' and not r['L5527'] and r['mpm'] in NAMED) or (r['tier'] == 'Tier 2 - L2' and r['mpm'] != 'Sarah Schlosberg')])
unknown = by([r for r in REV if r['mpm'] not in NAMED])
def sheet_owner(r):
    if r['L5527']: return r['mpm'] or 'Brock (default)'
    return {'Enterprise': 'Brock Hegr', 'TIER 1': 'Brock Hegr', 'Tier 2 - L2': 'Sarah Schlosberg', 'TIER 3': 'Pool (unassigned)'}.get(r['tier'], r['mpm'])
openrev = OI['openrev']; revids = {r['id'] for r in REV}
dup = by([RI[c] for c in openrev if c in revids])
ppc_open = PC['open']; ppc_done = PC['counts'].get('COMPLETED', 0)
other = OI['other']; other_over = [o for o in other if o[3] < M['today']]
open_main = M['open_main']

# ---------- workflow sections ----------
def wfcard(name, big, unit, pill, pcls, rows):
    dl = ''.join(f'<dt>{k}</dt><dd>{v}</dd>' for k, v in rows)
    return f'<article class="wf"><header><h3>{name}</h3><span class="pill {pcls}">{pill}</span></header><div class="wfnum"><b>{big}</b> <span>{unit}</span></div><dl>{dl}</dl></article>'
rev_creates = '"Marketing Performance Review" with 5 subtasks (4 if SpareFoot = No), linked to the company and its Marketing ticket. Due in 40 business days. Then adds the company to suppression list 5466.'
sub_line = 'Subtasks: no owner (same person as the main task).'
nxt = M['next_run']
sf = lambda L: f"{sum(1 for r in L if r['sf']=='true')} with SpareFoot, {sum(1 for r in L if r['sf']!='true')} without"
cards = [
 wfcard('At Risk', len(AR), 'tasks next run', 'Ready to run', 'p-ok', [
   ('Trigger', 'Manual enrollment of list 5523: live, PPC Enrolled = Yes, Trend to Goal = At Risk, Enterprise to Tier 3.'),
   ('Creates', rev_creates), ('Owner', f'Marketing Portfolio Manager: {owners(AR)}. {sub_line}'),
   ('When', f'Every 2 months. Next run {nxt}. Workflow 1892165928 is switched off until then.'),
   ('How many', f'{len(AR)} companies ({sf(AR)}).'),
   ('Status', 'List checked: every member meets the rule. 13 tasks would go unassigned (see action 1).')]),
 wfcard('Improving', len(IM), 'tasks next run', 'Ready to run', 'p-ok', [
   ('Trigger', 'Manual enrollment of list 5525: live, PPC Enrolled = Yes, Trend to Goal = Improving, Enterprise / Tier 1 / Tier 2.1.'),
   ('Creates', rev_creates), ('Owner', f'Marketing Portfolio Manager: {owners(IM)}. {sub_line}'),
   ('When', f'Every 2 months. Next run {nxt}. Workflow 1892196753 is switched off until then.'),
   ('How many', f'{len(IM)} companies ({sf(IM)}).'),
   ('Status', 'List checked: every member meets the rule.')]),
 wfcard('Standalone', len(SA), 'tasks next run', 'Ready to run', 'p-ok', [
   ('Trigger', 'Manual enrollment of list 5527: live, PPC Enrolled = Yes, Standalone Services includes Marketing. Any Trend to Goal.'),
   ('Creates', rev_creates), ('Owner', f'Marketing Portfolio Manager: {owners(SA)}. {sub_line}'),
   ('When', f'Every 2 months. Next run {nxt}. Workflow 1892197644 is switched off until then.'),
   ('How many', f'{len(SA)} companies ({sf(SA)}).'),
   ('Status', 'List checked: every member meets the rule. No overlap with At Risk or Improving.')]),
 wfcard('Google Ads (PPC)', len(GA), 'tasks next run', 'Ready to run', 'p-ok', [
   ('Trigger', 'Manual enrollment of list 5529: live, PPC Enrolled and PPC Active = Yes, At Risk (any tier) or Improving (Enterprise / Tier 1 / Tier 2.1).'),
   ('Creates', '"Marketing Performance Review Checklist - Google Ads (PPC) Check" with its checklist subtasks, linked to the company and its Marketing ticket. Due in 20 business days. No suppression.'),
   ('Owner', f'Mohammad Abudahab: {len(GA)}. {sub_line}'),
   ('When', f'Monthly. Last run 5 Nov 2026. Next run {nxt}. Workflow 1892197744 is switched off until then.'),
   ('How many', f'{len(GA)} companies. All {len(GA)} also get a review task.'),
   ('Status', f'Last run created {PC["total"]}: {ppc_done} completed, {len(ppc_open)} still open (due Thu 3 Dec).')]),
 wfcard('Suppression', M['supp_size'], 'companies held now', 'On', 'p-ok', [
   ('Trigger', 'A company joins list 5466. Each review workflow adds the company right after creating its task.'),
   ('Creates', 'No tasks. Holds the company out of all three review workflows for 45 days, then removes it from 5466.'),
   ('Owner', 'Automatic (workflow 1934717342).'),
   ('When', 'Always on. A 4 Dec run releases on 18 Jan 2027, before the 5 Feb run.'),
   ('How many', f'{M["supp_size"]} in the list, 0 enrolled (reset 30 Nov, confirmed by you).'),
   ('Status', 'Working. The 25-day path is removed.')]),
 wfcard('Last Performance Review stamp', M['stamp_count'], 'tickets stamped', 'On', 'p-ok', [
   ('Trigger', 'A task changes to Completed and its title is "Marketing Performance Review" (or one of the two older titles).'),
   ('Creates', 'Sets Last Performance Review on the task\'s ticket. Next Performance Review due = Last Performance Review + 2 months (calculated property).'),
   ('Owner', 'Automatic (workflow 1855066380).'),
   ('When', 'On every completion.'),
   ('How many', f'{M["stamp_tasks"]} review tasks completed since the 26 Nov fix. All {M["stamp_count"]} of their tickets are stamped (some tasks link to two tickets). Latest {M["stamp_last"]}, next due {M["stamp_next"]}.'),
   ('Status', 'Working.')]),
]

# ---------- dry run assignee table ----------
tab = defaultdict(Counter)
for r in AR: tab[wf_owner(r)]['At Risk'] += 1
for r in IM: tab[wf_owner(r)]['Improving'] += 1
for r in SA: tab[wf_owner(r)]['Standalone'] += 1
for r in GA: tab['Mohammad Abudahab']['Google Ads'] += 1
cols = ['At Risk', 'Improving', 'Standalone', 'Google Ads']
PPC_SUBS = M.get('ppc_subs', 12)
subs = Counter()
for r in REV: subs[wf_owner(r)] += 5 if r['sf'] == 'true' else 4
subs['Mohammad Abudahab'] += PPC_SUBS * len(GA)
dry_rows = []
for o in ['Brock Hegr', 'Sarah Schlosberg', 'Mohammad Abudahab', 'Unassigned (queue)']:
    c = tab.get(o, Counter())
    lab = o + (' <span class="pill p-high">rule says Brock</span>' if o.startswith('Unassigned') and sum(c.values()) else '')
    dry_rows.append([lab] + [c.get(k, 0) or '–' for k in cols] + [f'<b>{sum(c.values())}</b>', subs.get(o, 0) or '–'])
dry_rows.append(['<b>Total</b>'] + [f'<b>{sum(tab[o][k] for o in tab)}</b>' for k in cols] + [f'<b>{len(REV) + len(GA)}</b>', f'<b>{sum(subs.values())}</b>'])
n5 = sum(1 for r in REV if r['sf'] == 'true'); n4 = len(REV) - n5

# ---------- open tasks ----------
open_tiles = f'''<div class="tally five">
  <div><b>{open_main}</b><span>Open marketing tasks (main tasks on Marketing tickets)</span></div>
  <div><b>{M["open_rev"]}</b><span>Open review tasks</span><span class="tmeta">{M["open_rev_oct"]} from 5 Oct (due Mon 7 Dec), {M["open_rev_nov"]} from 5 Nov (due 7 Jan)</span></div>
  <div><b>{len(ppc_open)}</b><span>Open Google Ads tasks</span><span class="tmeta">From 5 Nov, due Thu 3 Dec</span></div>
  <div><b>{len(other)}</b><span>Open requests and other tasks</span><span class="tmeta">{len(other_over)} overdue, 5 are July test tasks</span></div>
  <div><b>{len(dup)}</b><span>Next-run review companies that already have an open review task</span></div>
</div>'''
other_rows = [[ta(i, s), esc(', '.join(n)), {'81293600': 'Cherine Grove', '84019718': 'Ruth Kruger', '87608809': 'Mandy Sloan Meador', '80927432': 'James Statham', '81311893': 'Mohammad Abudahab', '88093745': 'Sarah Schlosberg', '87928198': 'Brock Hegr'}.get(o, o or 'Unassigned'), d + (' <span class="pill p-med">overdue</span>' if d < M['today'] else '')] for i, s, o, d, n in sorted(other, key=lambda x: x[3])]
ppc_open_rows = [[co(c, n), ta(t, 'Task ' + t), 'Thu 3 Dec', 'Yes' if inl else 'No'] for c, t, n, inl in sorted(ppc_open, key=lambda x: x[2])]
dup_rows = [[co(r['id'], r['name']), TIER.get(r['tier'], r['tier']), r['trend'] or '—', ', '.join(f'{x[1]} (due {x[2]})' for x in openrev[r['id']]), wf_owner(r)] for r in dup]

# ---------- pipeline ----------
st = Counter(p['stage'] for p in PIPE)
stage_rows = [[s, st.get(s, 0), d] for s, d in [('Transitions', 'Onboarding companies (Status = No)'), ('Enterprise', ''), ('Tier 1', ''), ('Tier 2.1', ''), ('Tier 2.2', ''), ('Tier 3', ''), ('Standalone - Marketing', ''), ('PPC Enrolled No (closed)', 'PPC Enrolled = No / Paused, or company Lost / Offboarding')]]

# ---------- findings ----------
mm_rows = [[co(r['id'], r['name']), TIER.get(r['tier'], r['tier']), r['mpm'], sheet_owner(r)] for r in mismatch]
un_rows = [[co(r['id'], r['name']), TIER.get(r['tier'], r['tier']), r['trend'], 'Brock Hegr'] for r in unknown]
exp_rows = [[co(r['id'], r['name']), 'At Risk' if r['L5523'] else 'Improving' if r['L5525'] else 'Standalone', TIER.get(r['tier'], r['tier']), wf_owner(r), 'Yes' if r['sf'] == 'true' else 'No', 'Yes' if r['L5529'] else '—'] for r in by(REV)]

head = open(os.path.join(HERE, 'head.html')).read()
body = f'''<div class="wrap">
<header class="top">
  <p class="eyebrow">White Label Storage · HubSpot portal {P} · Marketing Services</p>
  <h1>Marketing Service Task Audit</h1>
  <div class="meta"><span>Next run: <b>{nxt}</b></span><span>Data as of {M["asof"]} (after the Trend to Goal refresh)</span><span>Read-only: nothing was changed in HubSpot or the sheet</span></div>
  <div class="verdict amber"><strong>ON HOLD: OWNER DECISION OPEN</strong><span>The four lists, workflows, ticket links, suppression and stamping are set up correctly for the {nxt} run. It can't be called ready until the owner decision below is made.</span></div>
</header>

<section>
  <h2>Actions</h2>
  <ol class="steps actions">
    <li><b>Owner decision (open).</b> {len(mismatch)} companies get a different owner from Marketing Portfolio Mgr than the sheet gives: Sarah vs Brock, or Sarah vs the Tier 3 pool. Choose workflow or sheet, then fix the field on those companies (appendix A). Separately, {len(unknown)} Tier 3 At Risk companies have Marketing Portfolio Mgr = Not Assigned. Their tasks would go to the queue unassigned, but the rule says Brock. Set Brock as owner on the "Not Assigned / no match" task actions, 2 per review workflow, or update the rule (appendix B). <span class="pill p-high">Not done yet</span></li>
    <li><b>Open review tasks from 5 Oct.</b> {len(dup)} of the {len(REV)} companies in the next run still have an open review task, due Mon 7 Dec. The run will give them a second one. Close or complete the old ones before the run, or accept two (appendix C).</li>
    <li><b>Trend to Goal refresh.</b> Done 1 Dec: 87 companies changed trend, and every count in this report is from after the refresh. <span class="pill p-ok">Done</span></li>
    <li><b>Re-run schedule.</b> Final re-check on the morning of {nxt}, before enrollment. Follow-up audit the same day, after enrollment: tasks created vs this dry run, owners, subtasks, links and suppression.</li>
    <li><b>Run steps on {nxt}.</b> (1) Export lists 5523, 5525, 5527 and 5529. (2) Switch the four workflows on. (3) Enroll 5523 → At Risk, 5525 → Improving, 5527 → Standalone and 5529 → Google Ads. (4) Check that the review companies joined 5466.</li>
  </ol>
</section>

<section>
  <h2>The rules</h2>
  {table(['Task', 'When', 'Owner'], [
    ['<b>Google Ads (PPC) check</b>', 'Every month on the 5th (closest working day)', 'Mohammad Abudahab'],
    ['<b>Marketing Performance Review</b><br><span class="muted">At Risk, Improving, Standalone</span>', 'Every 2 months on the 5th (closest working day), starting Dec 2026', "The company's Marketing Portfolio Manager. If none is set: Brock Hegr"],
    ['<b>Subtasks</b>', 'Created with the main task', "No owner, unless the subtask's owner is different from the main task's owner"],
    ['<b>Links</b>', 'Set when the task is created', 'The company and its Marketing Services ticket (labelled "Marketing") only'],
  ], 'rulestable')}
</section>

<section>
  <h2>By workflow</h2>
  <div class="wfgrid">{''.join(cards)}</div>
</section>

<section>
  <h2>Next run dry run: tasks and subtasks by assignee</h2>
  {table(['Assignee'] + cols + ['Main tasks', 'Subtasks (no owner, sit with main task)'], dry_rows, 'dry')}
  <ul class="disc">
    <li><b>Lists:</b> all four are accurate. Every member meets its list's rule, and no live company that meets a rule is missing. No company is in more than one review list.</li>
    <li><b>Ticket check:</b> all {len(REV)} review companies have exactly one Marketing ticket, in an open stage. Every Google Ads company is one of those {len(REV)}.</li>
    <li><b>Subtasks:</b> {len(REV)} review tasks create {n5*5 + n4*4} subtasks ({n5} × 5 with SpareFoot, {n4} × 4 without). {len(GA)} Google Ads tasks create {PPC_SUBS*len(GA)} ({PPC_SUBS} each, the number on the 5 Nov tasks). The subtasks column shows whose main task each one sits under. None gets an owner, so each stays with its main task's owner. This matches the rule and your confirmation. The API can't show subtask settings, so the follow-up audit checks this on the real tasks.</li>
  </ul>
</section>

<section>
  <h2>Open marketing tasks now</h2>
  <p class="muted">Every task that is not completed and is linked to a Marketing Services ticket, checked {M["asof"]}. Subtasks are excluded ({M["open_subs"]} open).</p>
  {open_tiles}
  <details><summary>Open Google Ads tasks from 5 Nov <span class="n">{len(ppc_open)}</span></summary><div class="inner">{table(['Company', 'Task', 'Due', 'In next Google Ads list'], ppc_open_rows)}</div></details>
  <details><summary>Open marketing requests and other tasks <span class="n">{len(other)}</span></summary><div class="inner">{table(['Task', 'Ticket company', 'Owner', 'Due'], other_rows)}</div></details>
</section>

<section>
  <h2>Marketing Services pipeline (now in scope)</h2>
  {table(['Stage', 'Tickets', 'Meaning'], stage_rows)}
  <ul class="disc">
    <li><b>{len(PIPE)} tickets, one per company.</b> Every live company with PPC Enrolled = Yes has exactly one ticket. The one exception is the test record "demo Facility".</li>
    <li><b>Stage matches tier</b> for every live, enrolled company. Every company with PPC Enrolled = No or Paused, or that is Lost or Offboarding, has a closed ticket. The 44 Transitions tickets belong to onboarding companies.</li>
    <li><b>Ticket owner vs Marketing Portfolio Mgr:</b> 1 open ticket differs. {tk('49245057849', 'Athens Lock Storage (Danielsville)')} is owned by Sarah, but its MPM is Brock. It is onboarding, so it isn't in this run.</li>
    <li><b>Workflows covered:</b> Create marketing ticket (1849244990, on), Update marketing ticket stage (1849636961, on), Update ticket owner (1851081073, on), Associate Transitions and Marketing ticket (1851635589, on), Associated tasks to marketing ticket (1851635994, on). "Close marketing ticket on Offboarding / Lost / On Hold" (1849608246) is off, but no Lost or Offboarding company has an open ticket.</li>
  </ul>
</section>

<section>
  <h2>Marketing Readiness (now in scope)</h2>
  <ul class="disc">
    <li><b>Workflows on:</b> (1) Set Marketing Readiness (1897047965, company), (2) Marketing Readiness field update from Marketing ticket (1906444863, ticket) and (3) Update Marketing Readiness on associated tickets (1906889335, company). Together they keep company, Marketing ticket and Transitions ticket in sync. Five older versions are off.</li>
    <li><b>Values on Marketing tickets:</b> {M["ready_vals"]}.</li>
    <li><b>Company vs ticket:</b> 3 differ, all for Lost companies with closed tickets ({tk('47290111094', 'Extra Storage LLC (Auburn)')}, {tk('48117319071', 'Cedar Ridge Storage')}, {tk('48394903412', 'Greenville Easy Storage')}). No effect on the run.</li>
  </ul>
</section>

<section>
  <h2>Appendix</h2>
  <details><summary>A. Owner from Marketing Portfolio Mgr differs from the sheet <span class="n">{len(mismatch)}</span></summary><div class="inner">{table(['Company', 'Tier', 'Workflow will assign', 'Sheet says'], mm_rows)}</div></details>
  <details><summary>B. No Marketing Portfolio Manager: would go unassigned <span class="n">{len(unknown)}</span></summary><div class="inner">{table(['Company', 'Tier', 'Trend', 'Rule says'], un_rows)}</div></details>
  <details><summary>C. Next-run review companies with an open review task <span class="n">{len(dup)}</span></summary><div class="inner">{table(['Company', 'Tier', 'Trend', 'Open review task (created)', 'New task owner'], dup_rows)}</div></details>
  <details><summary>D. Expected review tasks, next run <span class="n">{len(REV)}</span></summary><div class="inner">{table(['Company', 'Workflow', 'Tier', 'Owner', 'SpareFoot', 'Google Ads task too'], exp_rows)}</div></details>
</section>

<section>
  <h2>Changelog</h2>
  <ul class="changelog">
    <li><b>1 Dec:</b> report reorganised by workflow, with actions first. One run date ({nxt}). Status set to On hold until the owner decision is made. Scope widened to open marketing tasks, the Marketing Services pipeline and Marketing Readiness. Dry run added. Counts refreshed after the Trend to Goal update.</li>
    <li><b>1 Dec, 97 vs 94:</b> no companies were missing. "94" was a fixed number left over from 26 Nov, when the review lists (56) and the Google Ads list (83) together covered 94 companies. It wasn't updated when the lists grew to 97. Ticket checks now cover every list company: {len(REV)} of {len(REV)}.</li>
    <li><b>30 Nov:</b> suppression reset (25-day path removed, list emptied). The December run is the start date. "Unknown owner goes to Brock" rule added.</li>
    <li><b>26 Nov:</b> Last Performance Review stamp fixed (fires on completion). Next Performance Review due property added (+2 months). Review due date set to 40 business days. Ticket check now runs from the ticket side.</li>
    <li><b>25 Nov:</b> trigger lists 5523 / 5525 / 5527 / 5529 introduced. Google Ads no longer uses the suppression list. Fixed-date delay removed.</li>
    <li><b>24 Nov:</b> first audit.</li>
  </ul>
</section>

<footer>Sources: HubSpot workflows (automation v4), lists 5523 / 5525 / 5527 / 5529 / 5466, companies, tickets and tasks; sheet "Marketing HubSpot Task Management".</footer>
</div>
'''
css_extra = '''<style>
.actions li{line-height:1.55}
.wfgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
@media (max-width:760px){.wfgrid{grid-template-columns:1fr}}
.wf{background:var(--surface);border:1px solid var(--line);border-radius:6px;padding:14px 16px;display:grid;gap:8px;align-content:start;min-width:0}
.wf header{display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap}
.wfnum b{font-family:var(--f-display);font-size:1.8rem;line-height:1}
.wfnum span{color:var(--muted);font-size:.85rem}
.wf dl{display:grid;grid-template-columns:80px 1fr;gap:5px 12px;margin:0;font-size:.9rem}
.wf dt{grid-column:1;font-size:.72rem;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);padding-top:2px}
.wf dd{grid-column:2;margin:0;min-width:0}
</style>
'''
open(OUT, 'w').write(head + css_extra + body)
print('written', OUT, len(REV), len(GA), len(mismatch), len(unknown), len(dup))
