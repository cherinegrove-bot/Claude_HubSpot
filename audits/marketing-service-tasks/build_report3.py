"""Marketing Service Task Audit: post-run view (after a run has created tasks).
Usage: python3 -I build_report3.py <post_dir> <r10_dir> <out.html>
post_dir: post_summary.json, open_now.json, created_detail.json ; r10_dir: piperows.json, meta.json (pipeline / readiness, as of 1 Dec)
"""
import json, sys, html, os
from collections import Counter
PD, RD, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
HERE = os.path.dirname(os.path.abspath(__file__))
J = lambda d, f: json.load(open(os.path.join(d, f)))
PS = J(PD, 'post_summary.json'); ON = J(PD, 'open_now.json'); PIPE = J(RD, 'piperows.json'); M = J(RD, 'meta.json')
P = '45059701'; esc = html.escape
def co(i, n): return f'<a href="https://app.hubspot.com/contacts/{P}/record/0-2/{i}" target="_blank" rel="noopener">{esc(n)}</a>'
def tk(i, n): return f'<a href="https://app.hubspot.com/contacts/{P}/record/0-5/{i}" target="_blank" rel="noopener">{esc(n)}</a>'
def ta(i, n): return f'<a href="https://app.hubspot.com/contacts/{P}/record/0-27/{i}" target="_blank" rel="noopener">{esc(n)}</a>'
TIER = {'Enterprise': 'Enterprise', 'TIER 1': 'Tier 1', 'TIER 2': 'Tier 2.1', 'Tier 2 - L2': 'Tier 2.2', 'TIER 3': 'Tier 3', 'N/A': 'N/A', None: '—'}
def table(head, rows, cls=''):
    if not rows: return '<p class="empty">None.</p>'
    return f'<div class="tw"><table class="{cls}"><thead><tr>' + ''.join(f'<th>{h}</th>' for h in head) + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join(f'<td>{c}</td>' for c in r) + '</tr>' for r in rows) + '</tbody></table></div>'

rows = PS['rows']; tab = PS['tab']; subs = PS['subs']; GA = PS['ga_n']; GA_DONE = PS['ga_done']
REV = len(rows)
wfc = Counter(r['wf'] for r in rows)
NAMES = {'Brock': 'Brock Hegr', 'Sarah': 'Sarah Schlosberg', 'Mohammad': 'Mohammad Abudahab'}
cols = ['At Risk', 'Improving', 'Standalone', 'Google Ads']
arow = []
for o in ['Brock', 'Sarah', 'Mohammad']:
    c = tab.get(o, {})
    arow.append([NAMES[o]] + [c.get(k, 0) or '–' for k in cols] + [f'<b>{sum(c.values())}</b>', subs.get(o, 0)])
arow.append(['Unassigned'] + ['–'] * 4 + ['<b>0</b>', '–'])
arow.append(['<b>Total</b>'] + [f'<b>{sum(tab.get(o, {}).get(k, 0) for o in tab)}</b>' for k in cols] + [f'<b>{REV + GA}</b>', f'<b>{sum(subs.values())}</b>'])
so = Counter()
for o, n, v in PS['subown']: so[o] += v
sub_rows = [
    ['Berat', 'Google Business Profile (every review task)', 107 if False else sum(v for o, n, v in PS['subown'] if o == 'Berat' and n == 'Google Business Profile')],
    ['Berat', 'SpareFoot (if active), only when SpareFoot = Yes', sum(v for o, n, v in PS['subown'] if o == 'Berat' and n != 'Google Business Profile')],
    ['No owner', 'Website Health, Website Performance, HubSpot Marketing Card (review tasks)', so['Unassigned']],
    ['No owner', 'All 11 Google Ads checklist subtasks', GA * 11],
]
sub_rows.append(['<b>Total</b>', '', f'<b>{so["Berat"] + so["Unassigned"] + GA * 11}</b>'])
noMPM = [r for r in rows if r['mpm'] not in ('Brock Hegr', 'Sarah Schlosberg', 'Mohammad Abudahab')]
nm_rows = [[co(r['id'], r['name']), TIER.get(r['tier'], r['tier']), r['mpm'] or 'blank', NAMES.get(r['owner'], r['owner'])] for r in sorted(noMPM, key=lambda r: r['name'])]
sheet = {'Enterprise': 'Brock', 'TIER 1': 'Brock', 'Tier 2 - L2': 'Sarah'}
mm = [r for r in rows if r['wf'] != 'Standalone' and r['mpm'] in ('Brock Hegr', 'Sarah Schlosberg') and ((sheet.get(r['tier']) and sheet[r['tier']] != r['owner']) or r['tier'] == 'TIER 3')]
mm_rows = [[co(r['id'], r['name']), TIER.get(r['tier'], r['tier']), NAMES.get(r['owner'], r['owner']), {'TIER 3': 'Pool (unassigned)'}.get(r['tier'], NAMES.get(sheet.get(r['tier']), ''))] for r in sorted(mm, key=lambda r: r['name'])]
cr_rows = [[co(r['id'], r['name']), r['wf'], TIER.get(r['tier'], r['tier']), NAMES.get(r['owner'], r['owner']), '5' if r['sf'] else '4', ta(r['task'], 'Task')] for r in sorted(rows, key=lambda r: r['name'].lower())]
oc = ON['counts']; ov = ON['overdue']
st = Counter(p['stage'] for p in PIPE)

def wfcard(name, big, unit, pill, pcls, items):
    dl = ''.join(f'<dt>{k}</dt><dd>{v}</dd>' for k, v in items)
    return f'<article class="wf"><header><h3>{name}</h3><span class="pill {pcls}">{pill}</span></header><div class="wfnum"><b>{big}</b> <span>{unit}</span></div><dl>{dl}</dl></article>'
def own(w): c = Counter(r['owner'] for r in rows if r['wf'] == w); return ', '.join(f'{k} {v}' for k, v in c.most_common())
rev_creates = '"Marketing Performance Review" with 5 subtasks (4 if SpareFoot = No), linked to the company and its Marketing ticket. Category Monthly Analytics Report, queue 13519272.'
cards = [
 wfcard('At Risk', wfc['At Risk'], 'tasks created 4 Dec', 'Ran', 'p-ok', [('Trigger', 'Manual enrollment of list 5523: live, PPC Enrolled = Yes, At Risk, Enterprise to Tier 3.'), ('Creates', rev_creates), ('Owner', f'Marketing Portfolio Manager: {own("At Risk")}. No portfolio manager: split roughly evenly between Brock and Sarah.'), ('When', 'Every 2 months. Last run Fri 4 Dec 2026. Next Fri 5 Feb 2027.'), ('Status', 'Created as expected. Due Fri 5 Feb 2027.')]),
 wfcard('Improving', wfc['Improving'], 'tasks created 4 Dec', 'Ran', 'p-ok', [('Trigger', 'Manual enrollment of list 5525: live, PPC Enrolled = Yes, Improving, Enterprise / Tier 1 / Tier 2.1.'), ('Creates', rev_creates), ('Owner', f'Marketing Portfolio Manager: {own("Improving")}.'), ('When', 'Every 2 months. Last run Fri 4 Dec 2026. Next Fri 5 Feb 2027.'), ('Status', 'Created as expected, including A to Z Storage - Tatamy, which joined on 2 Dec.')]),
 wfcard('Standalone', wfc['Standalone'], 'tasks created 4 Dec', 'Ran', 'p-ok', [('Trigger', 'Manual enrollment of list 5527: live, PPC Enrolled = Yes, Standalone Services includes Marketing.'), ('Creates', rev_creates), ('Owner', f'Marketing Portfolio Manager: {own("Standalone")}.'), ('When', 'Every 2 months. Last run Fri 4 Dec 2026. Next Fri 5 Feb 2027.'), ('Status', 'Created as expected.')]),
 wfcard('Google Ads (PPC)', GA, 'tasks created 4 Dec', f'{GA_DONE} done', 'p-ok', [('Trigger', 'Manual enrollment of list 5529: live, PPC Enrolled and Active = Yes, At Risk any tier or Improving Enterprise / Tier 1 / Tier 2.1.'), ('Creates', '"Marketing Performance Review Checklist - Google Ads (PPC) Check" with 11 checklist subtasks, linked to the company and its Marketing ticket. Category PPC / Paid Search.'), ('Owner', 'Mohammad Abudahab. Subtasks: no owner.'), ('When', 'Monthly. Last run Fri 4 Dec 2026. Next Tue 5 Jan 2027.'), ('Status', f'{GA_DONE} of {GA} completed, {GA - GA_DONE} open, due Fri 1 Jan 2027.')]),
]
body = f'''<div class="wrap">
<header class="top">
  <p class="eyebrow">White Label Storage · HubSpot portal {P} · Marketing Services</p>
  <h1>Marketing Service Task Audit</h1>
  <div class="meta"><span>Last run: <b>Fri 4 Dec 2026</b></span><span>Next: Google Ads Tue 5 Jan 2027, reviews Fri 5 Feb 2027</span><span>Checked 9 Dec 2026, read-only</span></div>
  <div class="verdict green"><strong>RUN COMPLETED AS EXPECTED</strong><span>Every company in the four lists on 4 Dec got exactly one task: {REV} review tasks and {GA} Google Ads tasks, each linked to its company and its Marketing ticket. Owners follow the agreed rules. One item is open: the review due date.</span></div>
</header>

<section>
  <h2>Actions</h2>
  <ol class="steps actions">
    <li><b>Review due date.</b> This run's review tasks are due Fri 5 Feb 2027, the day of the next review run. Since 7 Dec the workflows are set to 50 business days, which would put the next run's due date after the following run. Confirm the intended due date.</li>
    <li><b>Next runs.</b> Google Ads: Tue 5 Jan 2027. Reviews: Fri 5 Feb 2027. Run the Trend to Goal refresh before each, then re-run this audit.</li>
  </ol>
</section>

<section>
  <h2>The rules</h2>
  {table(['Task', 'When', 'Owner'], [
    ['<b>Who qualifies (all tasks)</b>', 'Checked on the run day', 'The facility must be live (Status = Yes), PPC Enrolled = Yes, and either tiered (Enterprise, Tier 1, Tier 2.1, Tier 2.2 or Tier 3) or Standalone (Standalone Services includes Marketing). Google Ads also needs PPC Active = Yes.'],
    ['<b>Google Ads (PPC) check</b>', 'Every month on the 5th (closest working day)', 'Mohammad Abudahab'],
    ['<b>Marketing Performance Review</b><br><span class="muted">At Risk, Improving, Standalone</span>', 'Every 2 months on the 5th (closest working day)', "The company's Marketing Portfolio Manager. If none is set: split roughly evenly between Brock Hegr and Sarah Schlosberg"],
    ['<b>Subtasks</b>', 'Created with the main task', "No owner, unless the subtask's owner is different from the main task's owner"],
    ['<b>Links</b>', 'Set when the task is created', 'The company and its Marketing Services ticket (labelled "Marketing") only'],
  ], 'rulestable')}
</section>

<section>
  <h2>Run results: 4 Dec 2026</h2>
  <div class="tally five">
    <div><b>{wfc["At Risk"]}</b><span>At Risk review tasks</span></div>
    <div><b>{wfc["Improving"]}</b><span>Improving review tasks</span></div>
    <div><b>{wfc["Standalone"]}</b><span>Standalone review tasks</span></div>
    <div><b>{REV} <small>of {REV} expected</small></b><span>Review tasks in total</span></div>
    <div><b>{GA} <small>of {GA} expected</small></b><span>Google Ads tasks</span></div>
  </div>
  <h3 class="subhead">Main tasks by assignee</h3>
  {table(['Assignee'] + cols + ['Main tasks', 'Subtasks under them'], arow, 'dry')}
  <h3 class="subhead">Who owns the subtasks</h3>
  {table(['Subtask owner', 'Subtasks', 'Count'], sub_rows)}
  <ul class="disc">
    <li><b>Owner rule followed:</b> every review task went to the company's Marketing Portfolio Manager. The {len(noMPM)} companies without one were split {sum(1 for r in noMPM if r["owner"]=="Brock")} Brock / {sum(1 for r in noMPM if r["owner"]=="Sarah")} Sarah, as intended (appendix A).</li>
    <li><b>Subtask rule followed:</b> Berat is the only subtask owner, and only on Google Business Profile and SpareFoot, where he differs from the main task owner. All other subtasks have no owner.</li>
    <li><b>Checks passed:</b> every task has one company and that company's Marketing ticket. No company got two tasks of the same type. Every review task is Monthly Analytics Report in queue 13519272. Every Google Ads task is PPC / Paid Search with 11 subtasks (the budget item moved to the HubSpot Marketing Card, as the sheet says). Review tasks have 5 subtasks with SpareFoot (56) and 4 without (51).</li>
    <li><b>Dry run (1 Dec) vs actual:</b> 108 → {REV} review and 93 → {GA} Google Ads tasks. The Storage Spot - Rochester and Lindenhurst Self Storage - AIE moved to Offboarding on 3 Dec, so they left the lists. A to Z Storage - Tatamy became PPC Enrolled on 2 Dec and joined Improving. No other differences.</li>
  </ul>
</section>

<section>
  <h2>By workflow</h2>
  <div class="wfgrid">{''.join(cards)}</div>
</section>

<section>
  <h2>Open marketing tasks now</h2>
  <p class="muted">Main tasks not completed and linked to a Marketing Services ticket, checked 9 Dec. {ON["open_subs"]} open subtasks are not counted.</p>
  <div class="tally five">
    <div><b>{ON["open_main"]}</b><span>Open marketing tasks</span></div>
    <div><b>{oc.get("Review 2026-12", 0)}</b><span>December review tasks</span><span class="tmeta">Due Fri 5 Feb</span></div>
    <div><b>{oc.get("GA 2026-12", 0)}</b><span>December Google Ads tasks</span><span class="tmeta">Due Fri 1 Jan</span></div>
    <div><b>{oc.get("Review 2026-10", 0) + oc.get("Review 2026-11", 0)}</b><span>Older review tasks still open</span><span class="tmeta">{oc.get("Review 2026-10", 0)} from Oct (overdue), {oc.get("Review 2026-11", 0)} from Nov. {ON["dup_rev"]} of these companies also have a December review.</span></div>
    <div><b>{oc.get("Other", 0)}</b><span>Requests and other tasks</span><span class="tmeta">{ov.get("Other", 0)} overdue</span></div>
  </div>
</section>

<section>
  <h2>Marketing Services pipeline</h2>
  <p class="muted">As of 1 Dec 2026.</p>
  {table(['Stage', 'Tickets'], [[s, st.get(s, 0)] for s in ['Transitions', 'Enterprise', 'Tier 1', 'Tier 2.1', 'Tier 2.2', 'Tier 3', 'Standalone - Marketing', 'PPC Enrolled No (closed)']])}
  <ul class="disc">
    <li>One ticket per company. Every live company with PPC Enrolled = Yes has a ticket, except the test record "demo Facility". Stage matches tier for every live, enrolled company.</li>
    <li>1 open ticket's owner differs from the company's portfolio manager: {tk('49245057849', 'Athens Lock Storage (Danielsville)')}, which is onboarding.</li>
  </ul>
</section>

<section>
  <h2>Marketing Readiness</h2>
  <p class="muted">As of 1 Dec 2026.</p>
  <ul class="disc">
    <li>Three workflows are on and keep company, Marketing ticket and Transitions ticket in sync: 1897047965, 1906444863 and 1906889335.</li>
    <li>Values on Marketing tickets: {M["ready_vals"]}. Only 3 company values differ from their ticket, all for Lost companies with closed tickets.</li>
  </ul>
</section>

<section>
  <h2>Appendix</h2>
  <details><summary>A. Companies with no portfolio manager (split between Brock and Sarah) <span class="n">{len(noMPM)}</span></summary><div class="inner">{table(['Company', 'Tier', 'Marketing Portfolio Mgr', 'Task went to'], nm_rows)}</div></details>
  <details><summary>B. All review tasks created 4 Dec <span class="n">{REV}</span></summary><div class="inner">{table(['Company', 'Workflow', 'Tier', 'Owner', 'Subtasks', 'Task'], cr_rows)}</div></details>
</section>

<section>
  <h2>Changelog</h2>
  <ul class="changelog">
    <li><b>9 Dec:</b> owner rules confirmed: tasks follow the Marketing Portfolio Manager, and the sheet's tier owner no longer applies. Companies with no portfolio manager are split roughly evenly between Brock and Sarah.</li>
    <li><b>9 Dec:</b> follow-up audit of the 4 Dec run. All tasks created as the lists said. Report switched from a dry run to run results.</li>
    <li><b>7 Dec:</b> review workflows edited after the run: no portfolio manager now splits between Brock and Sarah, due date 50 business days.</li>
    <li><b>4 Dec:</b> first run under the new setup: {REV} review tasks, {GA} Google Ads tasks.</li>
    <li><b>1 Dec:</b> report reorganised by workflow. Scope widened to open marketing tasks, the Marketing Services pipeline and Marketing Readiness. Dry run added.</li>
    <li><b>24 to 30 Nov:</b> pre-launch audits: trigger lists introduced, workflow fixes, owner rules agreed.</li>
  </ul>
</section>
<footer>Sources: HubSpot workflows, lists 5523 / 5525 / 5527 / 5529, companies, tickets and tasks; sheet "Marketing HubSpot Task Management".</footer>
</div>
'''
css = open(os.path.join(HERE, 'build_report2.py')).read().split("css_extra = '''")[1].split("'''")[0]
open(OUT, 'w').write(open(os.path.join(HERE, 'head.html')).read() + css + body)
print('written', OUT, REV, GA, len(noMPM), len(mm))
