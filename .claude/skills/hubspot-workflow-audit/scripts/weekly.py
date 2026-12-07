#!/usr/bin/env python3
"""Weekly audit for one team: answers the three questions from data fetch.py --weekly saved.

  1. Were the tasks created?          per task type: should have / did get / missing (with reason) / shouldn't have,
                                       plus new facilities (became live this week)
  2. Are they linked to the right company?   main task -> company; subtask -> no ticket (per team settings)
  3. Did anyone change the workflows?        live settings vs the team's master rules file

Usage:
  python3 weekly.py --team cs-ops --work DIR            # writes DIR/results.json and prints the chat summary

Who "should have" a task is worked out from the MASTER RULES FILE settings (not the live workflows) and the team
rules in team-rules.md, using each company's property values at the time of the scheduled run (from property
history). Everything the team decides lives in team-rules.md; nothing team-specific is in this script.
"""
import argparse, collections, datetime as dt, json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rules, describe, master

ap = argparse.ArgumentParser()
ap.add_argument('--team', required=True)
ap.add_argument('--work', required=True)
A = ap.parse_args()
W = lambda n, d=None: json.load(open(os.path.join(A.work, n))) if os.path.exists(os.path.join(A.work, n)) else d
if not os.path.exists(os.path.join(A.work, 'COMPLETE')):
    sys.exit(f'STOP: {A.work} is incomplete (fetch.py --weekly did not finish). Re-run the fetch - no report was produced.')
SCOPE = W('scope.json', {})
if SCOPE.get('mode') != 'weekly':
    sys.exit(f'STOP: {A.work} was not made by fetch.py --weekly.')
TEAM_NAME, TEAM = rules.load_team(A.team)
if not TEAM:
    sys.exit(f'STOP: no team-rules.md for "{A.team}".')
describe.init(A.work)
M, _ = master.read_master(os.path.join(TEAM['_dir'], TEAM['master_rules_file']))
LIVE = W('configs.json', {})
DENIED = W('denied.json', [])
TASKS = W('tasks.json', [])
TASSOC = W('task_assoc.json', {})
# Companies the team excludes from every audit (e.g. demo records): dropped here, so they are in no scope, count, search or calendar.
EXCLUDED = {str(x['id']): x for x in (TEAM.get('excluded_companies') or [])}
# Workflows whose own trigger decides who should get them, instead of the team's company scope (team-rules.md).
SCOPE_EXEMPT = {str(x) for x in ((TEAM.get('scope_exempt_workflows') or {}).get('workflows') or [])}
COMP = {c['id']: c for c in W('companies.json', []) if c['id'] not in EXCLUDED}
EXCLUDED_TASKS = 0
for _tid, _a in TASSOC.items():
    _cs = _a.get('companies') or []
    if any(x['id'] in EXCLUDED for x in _cs):
        _a['companies'] = [x for x in _cs if x['id'] not in EXCLUDED]
        if not _a['companies']:
            _a['_only_excluded'] = True
LISTS = W('lists.json', {})
LIST_NAMES = W('list_names.json', {})
ACCT = W('account.json', {})
QHIST = W('queue_history.json', {})
MOVERS = W('queue_movers.json', [])
from zoneinfo import ZoneInfo
TZ = ZoneInfo(ACCT.get('timeZone') or 'UTC')
P = rules.parse_date
FIRST, LAST = [dt.date.fromisoformat(x) for x in SCOPE['window']]
T0, T1 = [P(x) for x in SCOPE['window_utc']]
NOW = P(SCOPE['fetched_at'])
QIDS = set(SCOPE.get('queue_ids') or [])
# A test run may look back past the start date. Runs and tasks before it go to their own section ("before_start" in team-rules.md).
BEFORE = TEAM.get('before_start') or {}
CUTOFF = dt.date.fromisoformat(TEAM['start_date']) if SCOPE.get('ignore_start_date') and TEAM.get('start_date') else None
if CUTOFF and CUTOFF <= FIRST:
    CUTOFF = None
SECTION = 'main'
OWNER = TEAM.get('decision_owner', 'the team lead')
PERIOD = 'month' if (TEAM.get('window') or {}).get('monthly_on') else 'week'      # wording only; the window comes from rules.week_window
TYPES = TEAM.get('task_types', [])
TYPE_NAMES = [t['name'] for t in TYPES]
EXPECTED_OFF = set(TEAM.get('expected_off', []))
WAIT = {w['id']: w for w in TEAM.get('waiting_on', [])}
GOLIVE = TEAM.get('went_live') or {}
local = lambda x: x.astimezone(TZ)
fmt_dt = lambda x: local(x).strftime('%Y-%m-%d %H:%M')
cname = lambda cid: (COMP.get(cid, {}).get('properties', {}).get('name') or f'company {cid}')
_af = os.path.join(A.work, 'all_flows.json')
ALLF = {str(f['id']): f for f in (json.load(open(_af)) if os.path.exists(_af) else [])}     # every workflow in the portal (id, name, on/off)
wfname = lambda w: (M.get(w, {}).get('row', {}).get('Workflow Name') or LIVE.get(w, {}).get('name') or ALLF.get(str(w), {}).get('name') or str(w))
PROBLEMS = []


PRE_PROBLEMS = []


def problem(q, kind, text, label, cls='Confirmed', type_=None, cid=None, task=None, workflow=None, reason=None, group=None, source=None, extra=None):
    (PRE_PROBLEMS if SECTION == 'before_start' else PROBLEMS).append({**(extra or {}), 'section': SECTION, 'q': q, 'kind': kind, 'text': text, 'label': label, 'class': cls, 'type': type_, 'company_id': cid,
                     'company': cname(cid) if cid else None, 'task_id': task, 'workflow': workflow, 'reason': reason, 'group': group or kind,
                     'source': source or (wfname(workflow) if workflow else None)})


# ------------------------------------------------------------------ tasks in the window
def task_row(t):
    p = t['properties']
    comps = [x['id'] for x in TASSOC.get(t['id'], {}).get('companies', [])]
    tix = [x['id'] for x in TASSOC.get(t['id'], {}).get('tickets', [])]
    flow = t.get('_flow')
    return {'id': t['id'], 'title': (p.get('hs_task_subject') or '').strip(), 'flow': flow, 'source': p.get('hs_object_source_detail_1') or p.get('hs_object_source'),
            'created': P(p['hs_createdate']), 'due': P(p.get('hs_timestamp')), 'sub': p.get('hs_task_is_sub_task') == 'true',
            'parent': p.get('hs_task_parent_task_id'), 'companies': comps, 'tickets': tix,
            'queues': [q for q in (p.get('hs_queue_membership_ids') or '').split(';') if q],
            'in_queue': bool(set((p.get('hs_queue_membership_ids') or '').split(';')) & QIDS),
            'type': rules.task_type_of(TEAM, flow, p.get('hs_task_subject')) if flow in M else None, 'owner': p.get('hubspot_owner_id') or None, 'problems': []}


def resolve_alias(r):
    """A task made under an old workflow name that several current workflows used to share."""
    old = r['flow'][len('alias:'):]
    cands = [w for w in (TEAM.get('old_workflow_names') or {}).get(old, []) if w in M]
    by_title = [w for w in cands if rules.task_type_of(TEAM, w, r['title'])] or cands
    pick = by_title[0] if by_title else None
    if len(by_title) > 1 and r['companies'] and r['companies'][0] in COMP:
        props = rules.props_at(COMP[r['companies'][0]], r['created'])
        fit = [w for w in by_title if rules.eval_branch(M[w]['cfg'].get('enrollmentCriteria', {}).get('listFilterBranch'), props, LISTS)]
        pick = (fit or by_title)[0]
    r['flow'], r['old_name'] = pick, old
    r['type'] = rules.task_type_of(TEAM, pick, r['title']) if pick else None
    return r


ROWS = [task_row(t) for t in TASKS if T0 <= P(t['properties']['hs_createdate']) < T1]
ROWS = [resolve_alias(r) if isinstance(r['flow'], str) and r['flow'].startswith('alias:') else r for r in ROWS]
# Tasks people made by hand in the team queue (no workflow): left out when the team says so (team-rules.md "manual_tasks_not_checked").
MANUAL_TASKS = [r for r in ROWS if TEAM.get('manual_tasks_not_checked') and r['flow'] is None and (r['source'] or '') in ('CRM_UI', 'MOBILE_IOS', 'MOBILE_ANDROID', 'IMPORT', 'API', '')]
ROWS = [r for r in ROWS if r not in MANUAL_TASKS]
EXCLUDED_TASKS = sum(1 for r in ROWS if TASSOC.get(r['id'], {}).get('_only_excluded'))
ROWS = [r for r in ROWS if not TASSOC.get(r['id'], {}).get('_only_excluded')]      # tasks linked only to an excluded company are not checked
# Planned one-off make-up workflows (team-rules.md "makeup_workflows"): their tasks make up a missed run of a task type.
# They are listed on their own, not checked as scheduled tasks and not reported as tasks from an unknown workflow.
MAKEUP = {m['name']: m for m in TEAM.get('makeup_workflows', [])}
MAKEUP_ROWS = [r for r in ROWS if r['flow'] not in M and r['source'] in MAKEUP]
ROWS = [r for r in ROWS if r not in MAKEUP_ROWS]
MADE_UP = {}                                   # (task type, company, run date) -> (make-up date, workflow name)
for r in MAKEUP_ROWS:
    m = MAKEUP[r['source']]
    r['type'] = m['type']
    for cid in r['companies']:
        MADE_UP[(m['type'], cid, m['makes_up_run'])] = (local(r['created']).date().isoformat(), m['name'])
for r in ROWS:
    r['before_start'] = bool(CUTOFF and local(r['created']).date() < CUTOFF)
PRE_MAIN = [r for r in ROWS if not r['sub'] and r['before_start']]
MAIN = [r for r in ROWS if not r['sub'] and not r['before_start']]
SUBS = [r for r in ROWS if r['sub'] and not r['before_start']]


def moved_by(r):
    """If a task was created in the team queue and later put in another queue by automation, say so,
    and name the task workflow whose action sets that queue (when exactly one does)."""
    hist = sorted(QHIST.get(r['id'], []), key=lambda h: h['timestamp'])
    if not hist:
        return None
    first, last = hist[0], hist[-1]
    if first.get('value') not in QIDS or last.get('value') in QIDS:
        return None
    m = [x for x in MOVERS if x['queue'] == last.get('value')]
    who = f'workflow "{m[0]["name"]}" ({m[0]["id"]}, {"ON" if m[0]["enabled"] else "off"}) sets queue {last["value"]} in action {m[0]["actionId"]}' if len(m) == 1 else \
          (f'{len(m)} task workflows set queue {last["value"]}' if m else 'no task workflow found that sets this queue')
    secs = (P(last['timestamp']) - P(first['timestamp'])).total_seconds()
    qn = (TEAM.get('queue_names') or {}).get(last.get('value'))
    if qn:
        who += f'; queue {last["value"]} is "{qn["name"]}" ({qn.get("label", "VERIFIED (screenshot)")})'
    return {'text': f'It was created in {TEAM.get("queue_name")}, then moved to queue {last["value"]} by automation ({last.get("sourceType")}) {secs:.0f} s later; {who}.',
            'workflow': m[0]['id'] if len(m) == 1 else None, 'workflow_name': m[0]['name'] if len(m) == 1 else None, 'queue': last['value']}


# ------------------------------------------------------------------ who should get what
def scope_reason(props):
    """Why a company is outside the team scope, in words built from the team's scope filters."""
    out = []
    for f in (TEAM.get('company_scope') or {}).get('filters', []):
        ok = rules.eval_filter({'filterType': 'PROPERTY', 'property': f['property'], 'operation': {'operator': f['operator'], 'values': f.get('values')}}, props)
        if ok is False:
            lbl = describe.plabel(f['property'])
            out.append(f'{lbl} is {describe.pval(f["property"], props.get(f["property"])) or "empty"}')
    return '; '.join(out) or 'outside the team scope'


def _when_ok(conds, props):
    """All conditions of a branch reason hold for these company values, e.g. {"property": "site_manager", "is": "known"}."""
    for c in conds or []:
        v = props.get(c['property'])
        has = v not in (None, '')
        if c.get('is') == 'known' and not has:
            return False
        if c.get('is') == 'unknown' and has:
            return False
        if 'starts_with' in c and not str(v or '').strip().lower().startswith(c['starts_with'].strip().lower()):
            return False
    return True


def branch_reason(path, props=None, wid=None):
    """First team branch reason whose branch pattern, workflows and conditions all match."""
    for b in TEAM.get('branch_reasons', []):
        if b.get('workflows') and str(wid) not in b['workflows']:
            continue
        if re.search(b['branch'], path or '') and _when_ok(b.get('when'), props or {}):
            return b
    return None


def evaluate(cid, wid, when, type_name, pre=False, _no_hold=False):
    """Would this company get this task type from this workflow at `when`, by the master settings?
    Returns dict(state, reason, label, path). state: expected | missing_reason | not_expected | out_of_scope | unknown."""
    c = COMP.get(cid)
    cfg = M.get(wid, {}).get('cfg')
    if not c or not cfg:
        return {'state': 'unknown', 'reason': 'no data', 'label': 'NEEDS VERIFICATION'}
    props = rules.props_at(c, when)
    sc = None if str(wid) in SCOPE_EXEMPT else rules.in_scope(props, TEAM)     # exempt workflows: their own trigger decides
    if sc is False:
        return {'state': 'out_of_scope', 'reason': scope_reason(props), 'label': 'VERIFIED (records)'}
    trig = cfg.get('enrollmentCriteria', {}).get('listFilterBranch')
    if trig:
        ok = rules.eval_branch(trig, props, LISTS)
        if ok is None:
            return {'state': 'unknown', 'reason': "the workflow's trigger could not be checked from the data", 'label': 'NEEDS VERIFICATION'}
        if not ok:
            return {'state': 'not_expected', 'reason': "doesn't meet the workflow trigger", 'label': 'VERIFIED (config)'}
    elif cfg.get('enrollmentCriteria', {}).get('type') not in ('LIST_BASED', 'MANUAL'):    # manual: enrolled by hand, so only scope and branches are checked
        return {'state': 'unknown', 'reason': 'event trigger', 'label': 'NEEDS VERIFICATION'}
    sup = rules.suppression(cfg)
    if sup:
        s = rules.eval_branch(sup, props, LISTS)
        if s:
            lst = ', '.join(f'list {l} "{LIST_NAMES.get(l, "")}"' for l in rules.referenced_lists({'s': sup}))
            return {'state': 'not_expected', 'reason': f'excluded by rule: on {lst or "the suppression"}', 'label': 'VERIFIED (config)', 'excluded': True}
    outcome, action, path = rules.task_path(cfg, props, LISTS)
    if outcome is None and path.endswith('random split'):          # A/B branch: fine if any of its branches gives this task type
        opts = [(a_, p_) for o_, a_, p_ in rules.task_options(cfg, props, LISTS) if o_ == 'task']
        hit = next(((a_, p_) for a_, p_ in opts if rules.task_type_of(TEAM, wid, a_.get('fields', {}).get('subject')) == type_name), None)
        if hit:
            outcome, action, path = 'task', hit[0], hit[1]
    if outcome is None:
        return {'state': 'unknown', 'reason': f'branch could not be checked ({path})', 'label': 'NEEDS VERIFICATION'}
    if outcome == 'task':
        t = rules.task_type_of(TEAM, wid, action.get('fields', {}).get('subject'))
        if t == type_name:
            hold = rules.delay_after(cfg, action)
            if hold and not _no_hold:
                prev = rules.schedule_runs(cfg, (when - dt.timedelta(minutes=hold)).astimezone(TZ).date(), (when - dt.timedelta(minutes=1)).astimezone(TZ).date(), TZ)
                prev = [p for p in (prev or []) if when - dt.timedelta(minutes=hold) < p < when]
                if prev and evaluate(cid, wid, prev[-1].astimezone(dt.timezone.utc), type_name, pre, _no_hold=True)['state'] == 'expected':
                    free = prev[-1] + dt.timedelta(minutes=hold)
                    return {'state': 'not_expected', 'label': 'VERIFIED (config)', 'path': path, 'hold': True,
                            'reason': f'still in the workflow from the {fmt_dt(prev[-1])} run: a {round(hold / 1440)}-day delay follows the task, '
                                      f'so it can\'t be enrolled again until {fmt_dt(free)}'}
            return {'state': 'expected', 'path': path, 'label': 'INFERENCE'}
        return {'state': 'not_expected', 'reason': f'gets "{t or action.get("fields", {}).get("subject")}" instead ({path})', 'label': 'VERIFIED (config)'}
    b = branch_reason(path, props, wid)
    if b and b.get('kind') == 'missing':
        return {'state': 'missing_reason', 'reason': b['reason'], 'label': b.get('label', 'VERIFIED (config)'), 'path': path, 'waiting_on': b.get('waiting_on')}
    if b:
        return {'state': 'not_expected', 'reason': b['reason'], 'label': b.get('label', 'VERIFIED (config)'), 'path': path, 'excluded': True}
    where = 'no branch matched at the first check' if path in ('', 'None met') else f'branch {path} has no task'
    return {'state': 'not_expected', 'reason': f'by the workflow settings: {where}', 'label': 'VERIFIED (config)', 'path': path}


def trigger_props(cfg):
    return set(rules.referenced_props(cfg))


def changed_in_window(c, props, first=None, last=None):
    """When one of these properties changed between two dates (default: the whole window)."""
    t0 = dt.datetime(first.year, first.month, first.day, tzinfo=TZ) if first else T0
    t1 = dt.datetime(last.year, last.month, last.day, tzinfo=TZ) + dt.timedelta(days=1) if last else T1
    for k in props:
        for h in (c.get('propertiesWithHistory') or {}).get(k, []) or []:
            ts = P(h.get('timestamp'))
            if ts and t0 <= ts < t1:
                return ts
    return None


def went_live(c):
    """(moment Status changed to the live value inside the window, or None)."""
    sp, lv = GOLIVE.get('status_property', 'live'), GOLIVE.get('live_value', 'Yes')
    hist = sorted((c.get('propertiesWithHistory') or {}).get(sp, []) or [], key=lambda h: h['timestamp'])
    prev = None
    for h in hist:
        ts = P(h['timestamp'])
        if h.get('value') == lv and prev != lv and T0 <= ts < T1:
            return ts
        prev = h.get('value')
    return None


# ------------------------------------------------------------------ Question 1
LIVE_NOW = {cid for cid, c in COMP.items() if rules.in_scope(c.get('properties', {}), TEAM)}


def type_results(first, last, rows, pre=False):
    """Question 1 per task type, for the runs between two dates and the tasks made in that period."""
    out = []
    by_co = collections.defaultdict(list)
    for r in rows:
        if r['type']:
            for cid in r['companies'] or [None]:
                by_co[(r['type'], cid)].append(r)
    for tt in TYPES:
        name = tt['name']
        runs, notes = [], []
        should, missing, shouldnt, not_exp = {}, {}, {}, collections.Counter()
        for wid in tt['workflows']:
            mc = M.get(wid, {}).get('cfg')
            if not mc:
                notes.append(f'{wfname(wid)} is not in the master rules file.')
                continue
            live = LIVE.get(wid)
            sched = rules.schedule_runs(mc, first, last, TZ, NOW)
            off_now = live is not None and not live.get('isEnabled') and mc.get('isEnabled')
            if not mc.get('isEnabled'):
                continue
            if mc.get('enrollmentCriteria', {}).get('type') == 'MANUAL':     # enrolled by hand: nobody "should have" it; only created tasks are checked
                runs.append({'workflow': wid, 'name': wfname(wid), 'when': 'when someone enrolls a company by hand', 'off': off_now})
                continue
            if sched is None:          # no schedule: enrolls when a company newly meets the trigger
                tp = trigger_props(mc)
                for cid, c in COMP.items():
                    ts = changed_in_window(c, tp, first, last)
                    if not ts:
                        continue
                    e = evaluate(cid, wid, NOW, name, pre)
                    if e['state'] in ('expected', 'missing_reason'):
                        should.setdefault(cid, {'wf': wid, 'run': ts, 'eval': e})
                runs.append({'workflow': wid, 'name': wfname(wid), 'when': 'when a company newly meets the trigger', 'off': off_now})
                continue
            for run in sched:
                runs.append({'workflow': wid, 'name': wfname(wid), 'when': fmt_dt(run), 'at': run.isoformat(), 'off': off_now})
                for cid in COMP:
                    e = evaluate(cid, wid, run, name, pre)
                    if e['state'] in ('expected', 'missing_reason'):
                        should.setdefault(cid, {'wf': wid, 'run': run, 'eval': e, 'off': off_now})
                    elif e['state'] == 'not_expected' and cid in LIVE_NOW:
                        not_exp[e['reason']] += 1
        got = {cid for (n, cid) in by_co if n == name and cid}
        pre_lists = {c for lid in BEFORE.get('excluded_lists', []) for c in LISTS.get(str(lid), [])} if pre else set()
        for cid, s in should.items():
            if cid in got:
                continue
            e = s['eval']
            cov = next((c for c in BEFORE.get('covered_by', []) if pre and c['type'] == name and cid in COVERED.get(c['covered_by_type'], set())), None)
            if cov:                              # got the task type that replaced it under the old settings: shown, not flagged
                missing[cid] = {'reason': cov['reason'], 'label': 'VERIFIED (records)', 'workflow': s['wf'], 'run': fmt_dt(s['run']), 'not_flagged': True}
                continue
            mu = MADE_UP.get((name, cid, local(s['run']).date().isoformat()))
            if mu:                               # made up later by a planned one-off workflow: shown, not flagged
                missing[cid] = {'reason': f'made up on {mu[0]} by "{mu[1]}" (planned)', 'label': 'VERIFIED (records)',
                                'workflow': s['wf'], 'run': fmt_dt(s['run']), 'not_flagged': True}
                continue
            gap = next((g for g in BEFORE.get('old_settings_gaps', []) if pre and g['type'] == name and
                        rules.props_at(COMP[cid], s['run']).get(TEAM.get('tier_property')) in g.get('tiers', [])), None)
            if gap:                              # the old settings didn't give this tier the task (decided by the user): shown, not flagged
                missing[cid] = {'reason': gap['reason'], 'label': gap.get('label', 'VERIFIED (records)'), 'workflow': s['wf'], 'run': fmt_dt(s['run']), 'not_flagged': True}
                continue
            if cid in pre_lists:                 # the old settings excluded the list: a missed task (flag_excluded) or shown, not flagged
                if BEFORE.get('flag_excluded'):
                    missing[cid] = {'reason': BEFORE.get('flagged_reason', 'missed: excluded by the old list exclusion'), 'label': 'INFERENCE',
                                    'workflow': s['wf'], 'run': fmt_dt(s['run'])}
                else:
                    missing[cid] = {'reason': 'probably excluded at the time: ' + BEFORE.get('excluded_reason', 'on an excluded list'), 'label': 'INFERENCE',
                                    'workflow': s['wf'], 'run': fmt_dt(s['run']), 'not_flagged': True}
                continue
            if e['state'] == 'missing_reason':
                missing[cid] = {'reason': e['reason'], 'label': e['label'], 'waiting_on': e.get('waiting_on'), 'workflow': s['wf'], 'run': fmt_dt(s['run'])}
            elif s.get('off'):
                missing[cid] = {'reason': 'workflow off', 'label': 'VERIFIED (config)', 'workflow': s['wf'], 'run': fmt_dt(s['run'])}
            else:
                missing[cid] = {'reason': 'unknown', 'label': 'INFERENCE', 'workflow': s['wf'], 'run': fmt_dt(s['run'])}
        # companies that qualify now but did not at the run (became live / full management after it)
        if any(x.get('at') for x in runs) and not pre:
            for cid in LIVE_NOW - set(should) - got:
                wid = next((w for w in tt['workflows'] if M.get(w, {}).get('cfg', {}).get('isEnabled')
                            and any(x.get('workflow') == w and x.get('at') for x in runs)), None)   # only a workflow that ran in the window
                if not wid:
                    continue
                e = evaluate(cid, wid, NOW, name, pre)
                if e['state'] in ('expected', 'missing_reason'):
                    gl = went_live(COMP[cid])
                    first_run = next((P(x['at']) for x in runs if x.get('at')), NOW)
                    then = rules.props_at(COMP[cid], first_run)
                    if not gl and rules.in_scope(then, TEAM) is not False:
                        # in scope at the run but didn't meet the workflow's own conditions then; it does now: due at the next run
                        cfg = M[wid]['cfg']
                        changed = [describe.plabel(k) for k in sorted(rules.referenced_props_all(cfg)) if str(then.get(k) or '') != str((COMP[cid].get('properties') or {}).get(k) or '')]
                        missing[cid] = {'reason': 'met the workflow conditions only after the run' + (f' ({", ".join(changed)} changed)' if changed else '') + '; due at the next run',
                                        'label': 'VERIFIED (records)', 'workflow': wid, 'run': 'after the run', 'not_flagged': True}
                        continue
                    missing[cid] = {'reason': 'went live this week' if gl else f'outside the team scope at the run ({scope_reason(then)})', 'label': 'VERIFIED (records)',
                                    'workflow': wid, 'run': 'after the run' + (f' (live since {fmt_dt(gl)})' if gl else '')}
        for cid in got:
            for r in by_co[(name, cid)]:
                if cid in should:
                    continue
                e = evaluate(cid, r['flow'], r['created'], name, pre)
                if e['state'] in ('expected', 'missing_reason'):
                    continue
                shouldnt[cid] = {'reason': e.get('reason'), 'label': e.get('label'), 'task': r['id'], 'workflow': r['flow'], 'created': fmt_dt(r['created'])}
        # problems
        for cid, m in missing.items():
            if m['reason'] == 'went live this week' or m.get('not_flagged'):
                continue                                                # shown under New facilities
            problem(1, 'missing', f'{cname(cid)} did not get "{name}" ({m["reason"]}).', m['label'], 'Potential Issue' if m['reason'] == 'unknown' else 'Confirmed',
                    name, cid, None, m['workflow'], m['reason'], group=f'missing:{name}:{m["reason"]}')
        for cid, s in shouldnt.items():
            if pre:
                continue                                                # made under the old settings: shown, not flagged
            problem(1, 'shouldnt', f'{cname(cid)} got "{name}" but should not have ({s["reason"]}).', s['label'], 'Potential Issue', name, cid, s['task'], s['workflow'], s['reason'],
                    group=f'shouldnt:{name}:{s["reason"]}')
        out.append({'name': name, 'workflows': [{'id': w, 'name': wfname(w), 'on_master': M.get(w, {}).get('cfg', {}).get('isEnabled'),
                                                           'on_live': (LIVE.get(w) or {}).get('isEnabled')} for w in tt['workflows']],
                             'runs': runs, 'notes': notes,
                             'should': sorted(should, key=cname), 'got': sorted(got, key=cname),
                             'missing': {cid: missing[cid] for cid in sorted(missing, key=cname)},
                             'shouldnt': {cid: shouldnt[cid] for cid in sorted(shouldnt, key=cname)},
                             'not_expected': dict(not_exp.most_common()),
                             'tasks': [r['id'] for r in rows if r['type'] == name]})
    return out


COVERED = collections.defaultdict(set)     # task type -> facilities that got it anywhere in the window (for "covered_by")
for r in MAIN + PRE_MAIN:
    if r['type']:
        COVERED[r['type']] |= set(r['companies'])
MAIN_FIRST = CUTOFF or FIRST
TYPE_RESULTS = type_results(MAIN_FIRST, LAST, MAIN)
PRE_TYPES = []
if CUTOFF:
    SECTION = 'before_start'
    PRE_TYPES = type_results(FIRST, CUTOFF - dt.timedelta(days=1), PRE_MAIN, pre=True)
    for r in PRE_MAIN:                       # a real problem even under the old settings: a task with no company
        if isinstance(r['flow'], str) and r['flow'].startswith('not_readable'):
            continue                         # counted under its known issue instead
        if not r['companies']:
            problem(2, 'link', f'Task "{r["title"]}" ({r["id"]}): no company.', 'VERIFIED (records)', 'Confirmed', r['type'], None, r['id'], r['flow'] if r['flow'] in M else None,
                    'no company', group=f'link:no company:{r["source"]}', source=wfname(r['flow']) if r['flow'] in M else r['source'])
    SECTION = 'main'

# other task-level checks (Question 1)
DUPES, W3 = [], []
by_day = collections.defaultdict(list)
for r in MAIN:
    if r['type']:
        for cid in r['companies']:
            by_day[(r['type'], cid, local(r['created']).date())].append(r)
dup_type = {w.get('duplicate_task_type'): wid for wid, w in WAIT.items() if w.get('duplicate_task_type')}
for (tname, cid, day), rs in by_day.items():
    if len(rs) < 2:
        continue
    flows = sorted({r['flow'] for r in rs})
    entry = {'type': tname, 'company_id': cid, 'company': cname(cid), 'day': day.isoformat(), 'tasks': [r['id'] for r in rs], 'workflows': [wfname(f) for f in flows]}
    if tname in dup_type and len(flows) > 1:
        entry['waiting_on'] = dup_type[tname]
        DUPES.append(entry)
    else:
        problem(1, 'duplicate', f'{cname(cid)} got "{tname}" {len(rs)} times on {day} (rule 4: duplicates should not be created).', 'VERIFIED (records)', 'Potential Issue', tname, cid, rs[0]['id'],
                flows[0], group=f'duplicate:{tname}')
w3 = next((w for w in WAIT.values() if w.get('task_types')), None)
for r in MAIN:
    if w3 and r['type'] in w3['task_types']:
        for cid in r['companies']:
            if cid in COMP and rules.in_scope(rules.props_at(COMP[cid], r['created']), TEAM) is False:
                W3.append({'type': r['type'], 'company_id': cid, 'company': cname(cid), 'task': r['id'], 'reason': scope_reason(rules.props_at(COMP[cid], r['created']))})
                problem(1, 'not_live_90', f'{cname(cid)} got "{r["type"]}" while {scope_reason(rules.props_at(COMP[cid], r["created"]))} (rule 1; {w3["id"]}).', 'VERIFIED (records)', 'Potential Issue',
                        r['type'], cid, r['id'], r['flow'], group=f'not_live_90:{r["type"]}')
for r in MAIN:
    if r['flow'] in EXPECTED_OFF:
        problem(1, 'off_task', f'Task "{r["title"]}" was created by {wfname(r["flow"])}, which is switched off as a duplicate (rule 4).', 'VERIFIED (records)', 'Confirmed',
                None, (r['companies'] or [None])[0], r['id'], r['flow'], group=f'off_task:{r["flow"]}')
    elif r['flow'] is None:
        problem(1, 'unknown_source', f'Task "{r["title"]}" in the queue comes from "{r["source"]}", which is not in the master rules file.', 'NEEDS VERIFICATION', 'Needs Verification',
                None, (r['companies'] or [None])[0], r['id'], None, group=f'unknown_source:{r["source"]}', source=r['source'])
    elif r['flow'] in M and QIDS and not r['in_queue']:
        cq = sorted({str(a.get('fields', {}).get('queue_id')) for a in M[r['flow']]['cfg'].get('actions', []) if describe.akind(a) == '0-3'})
        mv = moved_by(r)
        problem(1, 'not_in_queue', f'Task "{r["title"]}" from {wfname(r["flow"])} is in queue {", ".join(r["queues"]) or "none"}, not {TEAM.get("queue_name")} '
                f'({", ".join(sorted(QIDS))}); the workflow settings say queue {", ".join(cq)}.' + (f' {mv["text"]}' if mv else ''),
                'VERIFIED (records)' + (' + VERIFIED (config)' if mv and mv.get('workflow') else ''), 'Confirmed',
                r['type'], (r['companies'] or [None])[0], r['id'], r['flow'], reason=f'in queue {", ".join(r["queues"]) or "none"}',
                group=f'not_in_queue:{r["flow"]}:{",".join(r["queues"])}', extra={'moved_by': mv})
    elif r['flow'] in M and not r['type'] and M[r['flow']]['cfg'].get('isEnabled'):
        problem(1, 'unknown_type', f'Task "{r["title"]}" from {wfname(r["flow"])} does not match any task type in team-rules.md.', 'VERIFIED (records)', 'Needs Verification',
                None, (r['companies'] or [None])[0], r['id'], r['flow'], group=f'unknown_type:{r["flow"]}')
KNOWN_NR = collections.Counter(r['source'] for r in MAIN if isinstance(r['flow'], str) and r['flow'].startswith('not_readable'))

# new facilities
NEW = []
for cid, c in COMP.items():
    gl = went_live(c)
    if not gl or cid not in LIVE_NOW:
        continue
    gld = c['properties'].get(GOLIVE.get('go_live_date_property', 'go_live_date'))
    gap = None
    if gld:
        gap = abs((local(gl).date() - dt.date.fromisoformat(gld[:10])).days)
    types = []
    for tr in TYPE_RESULTS:
        if cid in tr['got']:
            st = 'got it'
        elif cid in tr['missing']:
            st = 'missing: ' + tr['missing'][cid]['reason']
        else:
            wid = next((w for w in next(t for t in TYPES if t['name'] == tr['name'])['workflows'] if M.get(w, {}).get('cfg', {}).get('isEnabled')), None)
            e = evaluate(cid, wid, NOW, tr['name']) if wid else {'state': 'not_expected', 'reason': 'workflow switched off'}
            if e['state'] in ('expected', 'missing_reason'):
                nxt = None
                for w in next(t for t in TYPES if t['name'] == tr['name'])['workflows']:
                    mc = M.get(w, {}).get('cfg') or {}
                    if mc.get('isEnabled') and mc.get('enrollmentSchedule'):
                        rs = rules.schedule_runs(mc, LAST + dt.timedelta(days=1), LAST + dt.timedelta(days=62), TZ)
                        if rs:
                            nxt = min(nxt or rs[0], rs[0])
                manual = (M.get(wid, {}).get('cfg') or {}).get('enrollmentCriteria', {}).get('type') == 'MANUAL'
                st = 'not yet' + (f': next run {fmt_dt(nxt)}' if nxt else ' (enrolled by hand)' if manual else ' (no schedule: when the trigger is met)')
            else:
                st = 'not for this facility: ' + e.get('reason', '')
        types.append({'type': tr['name'], 'status': st})
    NEW.append({'company_id': cid, 'company': cname(cid), 'went_live': fmt_dt(gl), 'go_live_date': gld, 'days_apart': gap,
                'flag': gap is not None and gap > int(GOLIVE.get('max_days_apart', 7)), 'types': types})
    if gap is not None and gap > int(GOLIVE.get('max_days_apart', 7)):
        problem(1, 'golive_gap', f'{cname(cid)}: Status changed to Live on {local(gl).date()} but the go-live date is {gld} ({gap} days apart).', 'VERIFIED (records)', 'Potential Issue',
                None, cid, group='golive_gap')
NEW.sort(key=lambda x: x['company'])

# ------------------------------------------------------------------ Question 2
links = TEAM.get('links') or {}
ROW_BY_ID_ALL = {r['id']: r for r in ROWS}
LINK_ROWS = []
for r in MAIN:
    st, label = 'ok', 'VERIFIED (records)'
    if links.get('main_task_company', True):
        if not r['companies']:
            st = 'no company'
        elif len(r['companies']) > 1:
            st = f'{len(r["companies"])} companies'
        elif r['type']:
            cid = r['companies'][0]
            tr = next(t for t in TYPE_RESULTS if t['name'] == r['type'])
            if cid in tr['shouldnt']:
                st, label = "company doesn't qualify", 'INFERENCE'
    if st == 'ok' and links.get('main_task_ticket') and not r['tickets']:
        st = 'no ticket'
    r['link'] = st
    if st != 'ok':
        note = ' (from known issue ' + next((n.get('known_issue', '') for n in TEAM.get('not_readable', []) if n['name'] == r['source']), '') + ')' if isinstance(r['flow'], str) and r['flow'].startswith('not_readable') else ''
        problem(2, 'link', f'Task "{r["title"]}" ({r["id"]}): {st}{note}.', label, 'Confirmed' if label.startswith('VERIFIED') else 'Potential Issue', r['type'],
                (r['companies'] or [None])[0], r['id'], r['flow'] if r['flow'] in M else None, st, group=f'link:{st}:{r["source"]}',
                source=(wfname(r['flow']) if r['flow'] in M else r['source']) + note,
                extra={'nr_issue': r['flow'].split(':', 1)[1], 'known_issue': r['flow'].split(':', 1)[1]} if isinstance(r['flow'], str) and r['flow'].startswith('not_readable:') else None)
    r['known'] = r['flow'].split(':', 1)[1] if isinstance(r['flow'], str) and r['flow'].startswith('not_readable:') and st != 'ok' else None
    LINK_ROWS.append({'task': r['id'], 'title': r['title'], 'type': r['type'], 'workflow': wfname(r['flow']) if r['flow'] in M else r['source'],
                      'workflow_id': r['flow'] if r['flow'] in M else None,
                      'companies': [{'id': c, 'name': cname(c)} for c in r['companies']], 'status': st, 'label': label, 'known': r.get('known')})
SUB_ROWS = []
_TP = {t['id']: (t.get('properties') or {}).get('hs_pipeline') for t in W('tickets.json', [])}
_need = links.get('subtask_ticket_pipeline')                  # e.g. the Marketing Services pipeline
for r in SUBS:
    bad = links.get('subtask_ticket_forbidden') and r['tickets']
    missing = links.get('subtask_ticket_required') and not [t for t in r['tickets'] if not _need or _TP.get(t) == str(_need)]
    st = 'linked to a ticket' if bad else ('no ' + (links.get('subtask_ticket_label') or 'ticket') if missing else 'ok')
    SUB_ROWS.append({'task': r['id'], 'title': r['title'], 'parent': r['parent'], 'tickets': r['tickets'], 'status': st})
    if bad:
        problem(2, 'subtask_ticket', f'Subtask "{r["title"]}" ({r["id"]}) is associated with ticket {", ".join(r["tickets"])}.', 'VERIFIED (records)', 'Confirmed',
                None, None, r['id'], r['flow'], group='subtask_ticket')
    if missing:
        par = ROW_BY_ID_ALL.get(r['parent']) or {}
        problem(2, 'subtask_no_ticket', f'Subtask "{r["title"]}" ({r["id"]}) is not associated with the {links.get("subtask_ticket_label") or "ticket"}.', 'VERIFIED (records)', 'Confirmed',
                par.get('type'), (par.get('companies') or [None])[0], r['id'], r['flow'], f'"{r["title"]}" has no {links.get("subtask_ticket_label") or "ticket"}',
                group=f'subtask_no_ticket:{r["title"]}')

# ------------------------------------------------------------------ manual-enrollment checks (team-rules.md "manual_checks")
# For workflows that are enrolled by hand nobody "should have" a task, so instead each enrollment is checked:
# right workflow for the company, right owner, right subtasks, not enrolled twice, tasks deleted, and companies not reviewed lately.
MC = TEAM.get('manual_checks') or {}
_own = W('owners.json', [])
OWNERS = {str(o['id']): f'{o.get("firstName") or ""} {o.get("lastName") or ""}'.strip() or o.get('email', '') for o in (_own if isinstance(_own, list) else _own.values())}
oname = lambda i: OWNERS.get(str(i), f'user {i}') if i else 'no owner'
MANUAL = {'deleted': [], 'coverage': []}
TASK_STATUS = {t['id']: t['properties'].get('hs_task_status') for t in TASKS + W('lookback_tasks.json', [])}
if MC:
    LOOK = [task_row(t) for t in W('lookback_tasks.json', [])]
    for r in LOOK:
        r['companies'] = [x['id'] for x in TASSOC.get(r['id'], {}).get('companies', [])]
    MC_TYPES = set(MC.get('task_types') or TYPE_NAMES)
    fit = MC.get('fit') or {}
    for r in MAIN:
        if r['type'] not in MC_TYPES or len(r['companies']) != 1 or r['companies'][0] not in COMP:
            continue
        cid = r['companies'][0]
        props = rules.props_at(COMP[cid], r['created'])
        f = fit.get(str(r['flow']))
        if f:
            bad = [x for x in f['filters'] if rules.eval_branch(rules.simple_filters([x]), props) is False]
            if bad:
                why = '; '.join(f'{describe.plabel(x["property"])} was {describe.pval(x["property"], props.get(x["property"])) or "empty"}' for x in bad)
                problem(1, 'wrong_workflow', f'{cname(cid)} was enrolled in {wfname(r["flow"])} but doesn\'t fit it: {why}.', 'VERIFIED (records)', 'Potential Issue',
                        r['type'], cid, r['id'], r['flow'], why + f' (needs: {f.get("description", "")})', group=f'wrong_workflow:{r["type"]}')
        cfg = M.get(r['flow'], {}).get('cfg') or {}
        if MC.get('owner') and cfg:
            opts = [(a_, p_) for o_, a_, p_ in rules.task_options(cfg, props, LISTS) if o_ == 'task']
            wants = []
            for a_, p_ in opts:                               # a random split (A/B branch) allows each of its owners
                kind, v = rules.owner_spec(a_.get('fields', {}))
                wants.append(str((v if kind == 'static' else (props.get(v) if kind == 'property' else None)) or ''))
            if opts and str(r['owner'] or '') not in wants:
                want_txt = ' or '.join(dict.fromkeys(oname(w) for w in wants)) + (' (random split)' if len(wants) > 1 else '')
                problem(1, 'owner', f'Task "{r["title"]}" for {cname(cid)} went to {oname(r["owner"])}; the workflow settings give {want_txt} ({opts[0][1]}).',
                        'VERIFIED (config) + VERIFIED (records)', 'Potential Issue', r['type'], cid, r['id'], r['flow'],
                        f'owner {oname(r["owner"])}, settings give {want_txt}', group=f'owner:{r["type"]}')
        sub = ((MC.get('subtasks') or {}).get('by_type') or {}).get(r['type']) or ((MC.get('subtasks') or {}) if 'required' in (MC.get('subtasks') or {}) else None)
        if sub:
            want = [rules.norm(t) for t in sub.get('required', [])] + [rules.norm(c['title']) for c in sub.get('conditional', [])
                                                                         if str(props.get(c['property']) or '') in [str(v) for v in c.get('values', [])]]
            kids = [x for x in SUBS if x['parent'] == r['id']]
            have = [rules.norm(x['title']) for x in kids]
            # due dates: the main task is due after all its subtasks; subtasks due N business days after creation
            if sub.get('main_due_after_subtasks') and r['due']:
                late = [x for x in kids if x['due'] and local(x['due']).date() > local(r['due']).date()]
                if late:
                    problem(1, 'due_order', f'Task "{r["title"]}" for {cname(cid)} is due {fmt_dt(r["due"])[:10]}, before {len(late)} of its subtasks (latest {fmt_dt(max(x["due"] for x in late))[:10]}).',
                            'VERIFIED (records)', 'Potential Issue', r['type'], cid, r['id'], r['flow'],
                            f'main task due {fmt_dt(r["due"])[:10]}, {len(late)} subtask(s) due later', group=f'due_order:{r["type"]}')
            if sub.get('subtask_due_business_days'):
                n_ = int(sub['subtask_due_business_days'])
                off = [x for x in kids if x['due'] and local(x['due']).date() != rules.add_business_days(local(x['created']).date(), n_)]
                if off:
                    x = off[0]
                    problem(1, 'subtask_due', f'{len(off)} subtask(s) of "{r["title"]}" for {cname(cid)} are not due {n_} business days after creation (e.g. "{x["title"]}" due {fmt_dt(x["due"])[:10]}, expected {rules.add_business_days(local(x["created"]).date(), n_)}).',
                            'VERIFIED (records)', 'Potential Issue', r['type'], cid, r['id'], r['flow'],
                            f'{len(off)} subtask(s) not due {n_} business days after creation', group=f'subtask_due:{r["type"]}')
            miss = [t for t in want if t not in have]
            extra = [t for t in have if t not in want]
            if miss or extra:
                why = '; '.join((['missing: ' + ', '.join(miss)] if miss else []) + (['not expected: ' + ', '.join(extra)] if extra else []))
                problem(1, 'subtasks', f'Task "{r["title"]}" for {cname(cid)} has the wrong subtasks ({why}).', 'VERIFIED (records)', 'Potential Issue',
                        r['type'], cid, r['id'], r['flow'], why, group=f'subtasks:{r["type"]}')
    days = int(MC.get('duplicate_days') or 0)
    if days:
        DUP_TYPES = set(MC.get('duplicate_types') or MC_TYPES)
        pool = [x for x in MAIN + LOOK if x['type'] in DUP_TYPES]
        for r in MAIN:
            if r['type'] not in DUP_TYPES:
                continue
            for cid in r['companies']:
                prev = [x for x in pool if x['id'] != r['id'] and cid in x['companies'] and dt.timedelta(0) <= r['created'] - x['created'] <= dt.timedelta(days=days)
                        and (x['created'], x['id']) < (r['created'], r['id'])]
                if prev:
                    x = max(prev, key=lambda x: x['created'])
                    problem(1, 'dup_window', f'{cname(cid)} got "{r["type"]}" on {fmt_dt(r["created"])[:10]}, {(r["created"] - x["created"]).days} day(s) after "{x["type"] or x["title"]}" ({fmt_dt(x["created"])[:10]}).',
                            'VERIFIED (records)', 'Potential Issue', r['type'], cid, r['id'], r['flow'],
                            f'{(r["created"] - x["created"]).days} day(s) after {x["type"] or x["title"]} (task {x["id"]})', group='dup_window')
    DELETED_ALL = W('deleted_tasks.json', [])
    if MC.get('deleted'):
        for t in DELETED_ALL:
            pr = t['properties']
            sub_ = pr.get('hs_task_is_sub_task') == 'true'
            at = P(t.get('archivedAt'))
            if not (at and T0 <= at < T1):
                continue                                  # deleted before the window: only used for "in the wait" below
            MANUAL['deleted'].append({'task': t['id'], 'title': pr.get('hs_task_subject'), 'subtask': sub_, 'workflow': wfname(t.get('_flow')) if t.get('_flow') else pr.get('hs_object_source_detail_1'),
                                      'workflow_id': t.get('_flow'), 'owner': oname(pr.get('hubspot_owner_id')), 'created': fmt_dt(P(pr['hs_createdate'])), 'deleted': fmt_dt(at) if at else ''})
            if not sub_:
                problem(1, 'deleted', f'Task "{pr.get("hs_task_subject")}" ({t["id"]}) from {wfname(t.get("_flow"))} was deleted on {fmt_dt(at) if at else "?"}.', 'VERIFIED (records)', 'Needs Verification',
                        rules.task_type_of(TEAM, t.get('_flow'), pr.get('hs_task_subject')), None, t['id'], t.get('_flow'),
                        f'made {fmt_dt(P(pr["hs_createdate"]))} for {oname(pr.get("hubspot_owner_id"))}, deleted {fmt_dt(at) if at else "?"}',
                        group='deleted', extra={'deleted_on': local(at).date().isoformat() if at else None})
    # Who is in a workflow's wait now: a company stays enrolled until the delay after its task runs out, and HubSpot
    # won't enroll it again until then. The task date is when it got the action above the delay. Enrollments aren't
    # in the API, so this is worked out from the tasks (INFERENCE). For a deleted task (no company any more), the
    # company is worked out only when it's unambiguous: same run, same owner, and exactly as many companies that
    # fitted the workflow then, weren't already in its wait and got no other task from that run.
    WAITING = {}                                     # (company, workflow) -> entry
    by_id = {}
    for x in MAIN + LOOK:
        if x['type'] in MC_TYPES and x['flow'] in M:
            by_id[x['id']] = x
    def _hold(w, props):
        cfg = M.get(w, {}).get('cfg') or {}
        o, act, _p = rules.task_path(cfg, props, LISTS)
        return rules.delay_after(cfg, act) if o == 'task' else 0
    for x in sorted(by_id.values(), key=lambda x: x['created']):
        for cid in x['companies'][:1]:
            if cid not in COMP:
                continue
            hold = _hold(x['flow'], rules.props_at(COMP[cid], x['created']))
            end = x['created'] + dt.timedelta(minutes=hold)
            if hold and end > NOW:
                st = (TASK_STATUS.get(x['id']) or '').upper()
                WAITING[(cid, x['flow'])] = {'company_id': cid, 'company': cname(cid), 'workflow': wfname(x['flow']), 'workflow_id': x['flow'], 'task': x['id'],
                                'short': (fit.get(str(x['flow'])) or {}).get('short') or wfname(x['flow']),
                                'got_task': fmt_dt(x['created'])[:10], 'wait_ends': fmt_dt(end)[:10],
                                'task_status': 'completed' if st == 'COMPLETED' else 'open', 'label': 'INFERENCE', 'before_start': local(x['created']).date().isoformat() < (TEAM.get('start_date') or '')}
    UNMATCHED = []
    dgroups = collections.defaultdict(list)
    for t in DELETED_ALL:
        pr = t['properties']
        if pr.get('hs_task_is_sub_task') == 'true' or t.get('_flow') not in M or rules.task_type_of(TEAM, t.get('_flow'), pr.get('hs_task_subject')) not in MC_TYPES:
            continue
        if TEAM.get('start_date') and local(P(pr['hs_createdate'])).date().isoformat() < TEAM['start_date']:
            continue                                      # made before the start date: never audited
        dgroups[(t['_flow'], pr['hs_createdate'][:13], pr.get('hubspot_owner_id') or '')].append(t)
    _has_delay = {w: any(rules.delay_after(M[w]['cfg'], a_) for a_ in M[w]['cfg'].get('actions', []) if (a_.get('actionTypeId') or a_.get('type')) == '0-3')
                  for w in M if M[w].get('cfg')}
    for (w, hour, owner), ts in dgroups.items():
        if not _has_delay.get(w):
            continue                                  # no delay after the task (any more): nothing to wait in
        when = min(P(t['properties']['hs_createdate']) for t in ts)
        same_run = {c for x in by_id.values() if x['flow'] == w and abs((x['created'] - when).total_seconds()) < 3 * 3600 for c in x['companies']}
        in_wait_then = {c for x in by_id.values() if x['flow'] == w and x['created'] < when - dt.timedelta(hours=3) for c in x['companies'][:1]
                        if c in COMP and x['created'] + dt.timedelta(minutes=_hold(w, rules.props_at(COMP[c], x['created']))) > when}
        cands = []
        for cid, c in COMP.items():
            if cid in same_run or cid in in_wait_then:
                continue
            props = rules.props_at(c, when)
            f = fit.get(str(w))
            if not f or rules.eval_branch(rules.simple_filters(f['filters']), props) is not True:
                continue
            o, act, _p = rules.task_path(M[w]['cfg'], props, LISTS)
            if o != 'task':
                continue
            kind, v = rules.owner_spec(act.get('fields', {}))
            want = v if kind == 'static' else (props.get(v) if kind == 'property' else None)
            if str(want or '') == owner:
                cands.append((cid, rules.delay_after(M[w]['cfg'], act)))
        if len(cands) == len(ts):
            for (cid, hold), t in zip(sorted(cands), sorted(ts, key=lambda t: t['id'])):
                end = when + dt.timedelta(minutes=hold)
                if hold and end > NOW and (cid, w) not in WAITING:
                    WAITING[(cid, w)] = {'company_id': cid, 'company': cname(cid), 'workflow': wfname(w), 'workflow_id': w, 'task': None,
                                    'short': (fit.get(str(w)) or {}).get('short') or wfname(w),
                                    'got_task': fmt_dt(when)[:10], 'wait_ends': fmt_dt(end)[:10], 'task_status': 'deleted', 'label': 'INFERENCE',
                                    'deleted': fmt_dt(P(t.get('archivedAt')))[:10] if t.get('archivedAt') else ''}
        else:
            UNMATCHED.append({'workflow': wfname(w), 'created': fmt_dt(when)[:10], 'owner': oname(owner), 'tasks': len(ts), 'candidates': len(cands)})
    MANUAL['waiting'] = sorted(WAITING.values(), key=lambda e: (e['workflow'], e['wait_ends'], e['company']))
    MANUAL['deleted_unmatched'] = UNMATCHED

    # The workflows' suppression list (team-rules.md "manual_checks.suppression_list"): companies the workflows add
    # after the task. Listed with when they were added and their latest review task; left out of the coverage list.
    SUPP = {}
    sl = MC.get('suppression_list') or {}
    if sl:
        latest = {}
        for x in sorted(MAIN + LOOK, key=lambda x: x['created']):
            if x['type'] in set(sl.get('task_types') or MC_TYPES):
                for c_ in x['companies']:
                    latest[c_] = x
        for m_ in W('suppression_list.json', []):
            cid = str(m_.get('recordId'))
            x = latest.get(cid)
            SUPP[cid] = {'company_id': cid, 'company': cname(cid), 'added': fmt_dt(P(m_['membershipTimestamp'])) if m_.get('membershipTimestamp') else '',
                         'workflow': wfname(x['flow']) if x else None, 'workflow_id': x['flow'] if x else None, 'task': x['id'] if x else None,
                         'task_type': x['type'] if x else None, 'task_date': fmt_dt(x['created'])[:10] if x else None}
        MANUAL['suppression'] = {'list_id': str(sl.get('list_id')), 'name': sl.get('name') or LIST_NAMES.get(str(sl.get('list_id'))),
                                 'members': sorted(SUPP.values(), key=lambda e: (e['workflow'] or '~', e['company']))}

    cov = MC.get('coverage') or {}
    if cov.get('days'):
        since = NOW - dt.timedelta(days=int(cov['days']))
        last = {}
        COV_TYPES = set(cov.get('task_types') or MC_TYPES)
        for x in MAIN + LOOK:
            if x['type'] in COV_TYPES:
                for cid in x['companies']:
                    last[cid] = max(last.get(cid, x['created']), x['created'])
        for cid, c in COMP.items():
            props = c.get('properties') or {}
            if rules.in_scope(props, TEAM) is False or rules.eval_branch(rules.simple_filters(cov.get('filters')), props) is not True:
                continue
            if (last.get(cid) and last[cid] >= since) or any(k[0] == cid for k in WAITING) or cid in SUPP:
                continue                                  # had a review task lately, is still in a workflow's wait, or is on the suppression list
            fits = [f.get('short') or wfname(w) for w, f in fit.items() if rules.eval_branch(rules.simple_filters(f['filters']), props) is True]
            fitw = ', '.join(fits) or 'none of the review workflows'
            when = f'last review task {fmt_dt(last[cid])[:10]}' if last.get(cid) else f'no review task in the last {cov["days"]} days'
            MANUAL['coverage'].append({'company_id': cid, 'company': cname(cid), 'last': fmt_dt(last[cid])[:10] if last.get(cid) else None, 'fits': fitw, 'fits_any': bool(fits)})
            problem(1, 'coverage', f'{cname(cid)} has had no review task for {cov["days"]} days ({when}); fits {fitw} today.', 'VERIFIED (records)', 'Potential Issue',
                    None, cid, None, None, f'{when}; fits {fitw} today', group='coverage:fits' if fits else 'coverage:none', extra={'fits_any': bool(fits)})

# ------------------------------------------------------------------ Question 3
CHANGES = []
excl = TEAM.get('exclusion') or {}
excl_wfs = set(rules.load_team(A.team)[1]['rules'].get('exclusion_only_in_workflows') or [])
for wid, e in sorted(M.items(), key=lambda x: wfname(x[0]).lower()):
    live = LIVE.get(wid)
    if not live:
        err = next((d['error'] for d in DENIED if d['id'] == wid), 'not returned')
        CHANGES.append({'workflow': wid, 'name': wfname(wid), 'status': 'not returned by the API', 'diffs': [], 'label': 'NEEDS VERIFICATION', 'error': err[:200]})
        problem(3, 'not_returned', f'{wfname(wid)} ({wid}) was not returned by the API.', 'NEEDS VERIFICATION', 'Needs Verification', workflow=wid, group='not_returned')
        continue
    diffs = master.compare(e['cfg'], live, TEAM) if e.get('cfg') else []
    only_rev = diffs and all(d['column'] == 'Revision' for d in diffs)
    rule2 = None
    if excl.get('list_id'):
        has = excl['list_id'] in json.dumps(rules.suppression(live) or {}) or any(l[0] == excl['list_id'] and l[1] == 'NOT_IN_LIST' for l in rules.list_filters(live))
        if live.get('isEnabled') and has and wid not in excl_wfs:
            rule2 = f'now excludes list {excl["list_id"]}, which only {", ".join(excl.get("only_in_task_types", []))} workflows should (rule 2)'
        if live.get('isEnabled') and not has and wid in excl_wfs:
            rule2 = f'no longer excludes list {excl["list_id"]} (rule 2 says it should)'
    pend = next((c for c in TEAM.get('changes_not_confirmed', []) if c['workflow'] == wid), None)
    CHANGES.append({'workflow': wid, 'name': wfname(wid), 'status': 'change, not yet confirmed' if diffs else 'same', 'diffs': diffs, 'label': 'VERIFIED (config)',
                    'pending': pend,
                    'revision': [e['row'].get('Revision'), str(live.get('revisionId'))], 'updated': (live.get('updatedAt') or '')[:16].replace('T', ' ') + ' UTC',
                    'only_revision': bool(only_rev), 'rule2': rule2})
    if diffs:
        what = 'only the revision number changed (no change found in the compared settings)' if only_rev else ', '.join(d['column'] for d in diffs) + ' changed'
        known = f' Change, not yet confirmed (first seen {pend["first_seen"]}; {pend["status"]}).' if pend else ' Change, not yet confirmed.'
        problem(3, 'changed', f'{wfname(wid)}: {what}.{known}', 'VERIFIED (config)', 'Needs Verification', workflow=wid, group=f'changed:{wid}',
                extra={'pending': bool(pend)})
    if rule2:
        problem(3, 'rule2', f'{wfname(wid)} {rule2}.', 'VERIFIED (config)', 'Confirmed', workflow=wid, group=f'rule2:{wid}')

# ------------------------------------------------------------------ rules judged as they were when the task was made
# team-rules.md "rule_dates": {"<problem kind>" or "<problem kind>:<task type>": "YYYY-MM-DD"}: a problem of that kind
# about a task made before the date is shown under "Made under earlier settings", not as a problem.
EARLIER = collections.Counter()
_rd = TEAM.get('rule_dates') or {}
if _rd:
    _made = {r['id']: local(r['created']).date().isoformat() for r in ROWS}
    keep_ = []
    for p in PROBLEMS:
        since_ = _rd.get(f"{p['kind']}:{p.get('type')}") or _rd.get(p['kind'])
        made_ = _made.get(p.get('task_id'))
        if since_ and made_ and made_ < since_:
            EARLIER[(p['kind'], p.get('type') or '', since_, made_, re.sub(r'^"(.*)" has no .*$', r'\1', p.get('reason') or '') if p['kind'] == 'subtask_no_ticket' else (p.get('reason') or ''))] += 1
        else:
            keep_.append(p)
    PROBLEMS[:] = keep_
EARLIER_ROWS = [{'kind': k, 'type': t, 'rule_from': f, 'made': m, 'detail': d, 'count': n} for (k, t, f, m, d), n in sorted(EARLIER.items())]

# ------------------------------------------------------------------ known issues and open decisions: one line each, not one problem per task
FOLDED = collections.defaultdict(list)
known_moves = {m['queue']: m for m in TEAM.get('known_queue_moves', [])}
ROW_BY_ID = {r['id']: r for r in ROWS}


def known_move(p):
    """The team's known queue move that covers this problem (same queue, and created on or before the cut-off date if one is set)."""
    m = known_moves.get((p.get('moved_by') or {}).get('queue'))
    if not m:
        return None
    r = ROW_BY_ID.get(p.get('task_id'))
    if m.get('created_on_or_before') and (not r or local(r['created']).date().isoformat() > m['created_on_or_before']):
        return None
    return m
wait_cos = {cid: wid for wid, w in WAIT.items() for cid in w.get('company_ids', [])}
wait_del = {d: wid for wid, w in WAIT.items() for d in w.get('deleted_on', [])}
wait_kind = {(k, str(x)): wid for wid, w in WAIT.items() for k in w.get('fold_kinds', []) for x in w.get('workflows', [])}   # e.g. queue question      # tasks deleted on these days are with an open question
# tasks from a workflow outside the master rules file that an open question is about: listed with the question, not as new problems
wait_src = {ALLF[str(x)]['name']: wid for wid, w in WAIT.items() for x in w.get('workflows', []) if str(x) in ALLF and str(x) not in M}
keep = []
for p in PROBLEMS:
    km = known_move(p) if p['kind'] == 'not_in_queue' else None
    if km:
        FOLDED[('known', km['known_issue'])].append(p)
        if km.get('waiting_on'):
            FOLDED[('wait', km['waiting_on'])].append(p)
    elif p['kind'] == 'link' and p.get('nr_issue'):
        FOLDED[('known', p['nr_issue'])].append(p)
    elif p['kind'] == 'unknown_source' and p.get('source') in wait_src:
        FOLDED[('wait', wait_src[p['source']])].append(p)
    elif (p['kind'], str(p.get('workflow'))) in wait_kind:
        FOLDED[('wait', wait_kind[(p['kind'], str(p.get('workflow')))])].append(p)
    elif p['kind'] == 'deleted' and p.get('deleted_on') in wait_del:
        FOLDED[('wait', wait_del[p['deleted_on']])].append(p)
    elif p.get('company_id') in wait_cos:
        FOLDED[('wait', wait_cos[p['company_id']])].append(p)
    else:
        keep.append(p)
PROBLEMS[:] = keep
for tr in TYPE_RESULTS:                       # same facilities in the task-type view: mark them as waiting, not as new problems
    for cid, m in tr['missing'].items():
        if cid in wait_cos:
            m['reason'] += f' (Waiting on {OWNER}: {wait_cos[cid]})'
            m['waiting_on'] = wait_cos[cid]


KNOWN_DAYS = collections.defaultdict(int)          # (local date, task type, known issue) -> tasks, for the Overview calendar
for (kind, kid), ps in FOLDED.items():
    if kind == 'known':
        for p in ps:
            r = ROW_BY_ID.get(p.get('task_id'))
            if r and r.get('type'):
                KNOWN_DAYS[(local(r['created']).date().isoformat(), r['type'], kid)] += 1


def folded_text(ps):
    by = collections.Counter(re.sub(r' \(from known issue [^)]*\)', '', p.get('source') or wfname(p.get('workflow'))) for p in ps)
    kinds = {p['kind'] for p in ps}
    what = 'moved out of the ' + TEAM.get('queue_name', 'team') + ' queue' if kinds == {'not_in_queue'} else 'not linked to any company' if kinds == {'link'} else 'affected'
    return f'{len(ps)} task(s) {what} (' + '; '.join(f'{k}: {v}' for k, v in by.most_common()) + ').'


# ------------------------------------------------------------------ summary
q_counts = {q: len([p for p in PROBLEMS if p['q'] == q]) for q in (1, 2, 3)}
groups = collections.OrderedDict()
for p in PROBLEMS:
    groups.setdefault(p['group'], []).append(p)
WEIGHT = {'wrong_workflow': 4, 'owner': 4, 'subtasks': 3, 'dup_window': 3, 'deleted': 3, 'coverage': 2, 'missing': 4, 'link': 5, 'subtask_ticket': 5, 'rule2': 5, 'off_task': 5, 'changed': 4, 'not_in_queue': 5, 'shouldnt': 3, 'duplicate': 3,
          'not_returned': 3, 'unknown_source': 2, 'unknown_type': 2, 'not_live_90': 2, 'golive_gap': 1}


def headline(g, ps):
    p = ps[0]
    n = len(ps)
    k = p['kind']
    if k == 'missing':
        r = p['reason']
        return f'{n} facilit{"y" if n == 1 else "ies"} did not get "{p["type"]}" — reason: {r}.'
    if k == 'shouldnt':
        return f'{n} facilit{"y" if n == 1 else "ies"} got "{p["type"]}" but should not have ({p["reason"]}).'
    if k == 'link':
        return f'{n} main task{"s" if n > 1 else ""} from {p["source"]}: {p["reason"]}.'
    if k == 'due_order':
        return f'{n} "{p["type"]}" task{"s" if n > 1 else ""} due before some of their subtasks (the main task should be due last).'
    if k == 'subtask_due':
        return f'{n} "{p["type"]}" task{"s" if n > 1 else ""} with subtasks not due on the expected day.'
    if k == 'subtask_no_ticket':
        t_ = re.sub(r'^"(.*)" has no .*$', r'\1', p.get('reason') or '')
        return f'{n} "{t_}" subtask{"s" if n > 1 else ""} not associated with the {(TEAM.get("links") or {}).get("subtask_ticket_label") or "ticket"} ({p.get("source")}{" and others" if len({x.get("source") for x in ps}) > 1 else ""}).'
    if k == 'coverage':
        d = (MC.get('coverage') or {}).get('days')
        if p.get('fits_any'):
            fw = collections.Counter(re.sub(r'^.*fits (.*) today$', r'\1', x['reason']) for x in ps)
            return f'{n} facilit{"y" if n == 1 else "ies"} fit a review workflow but didn\'t get the task: no review task in the last {d} days and not in any workflow\'s wait (' + ', '.join(f'{v} {k_}' for k_, v in fw.most_common()) + ').'
        return f'{n} facilit{"y" if n == 1 else "ies"} that fit none of the review workflows had no review task in the last {d} days (for information).'
    if k == 'deleted':
        return f'{n} review task{"s" if n > 1 else ""} deleted in the window (' + ', '.join(f'{v} from {k_}' for k_, v in collections.Counter(x['source'] for x in ps).most_common()) + ').'
    if k in ('wrong_workflow', 'owner', 'subtasks', 'dup_window') and n > 1:
        return f'{n} × ' + {'wrong_workflow': 'company enrolled in a workflow it doesn\'t fit', 'owner': 'task with a different owner than the settings give',
                           'subtasks': 'review task with the wrong subtasks', 'dup_window': 'company enrolled again within ' + str(MC.get('duplicate_days')) + ' days'}[k] + f' ({p["type"] or p["source"]}).'
    if k == 'not_in_queue':
        mv = p.get('moved_by') or {}
        return (f'{n} task{"s" if n > 1 else ""} from {p["source"]} {"are" if n > 1 else "is"} {p["reason"]}, not the {TEAM.get("queue_name")} queue'
                + (f': created in {TEAM.get("queue_name")}, then moved by the workflow "{mv["workflow_name"]}" ({mv["workflow"]}).' if mv.get('workflow') else
                   f': created in {TEAM.get("queue_name")}, then moved by automation; no current task workflow sets that queue (the one that did may have been deleted).' if mv else
                   ', although the workflow settings say ' + TEAM.get('queue_name', '') + '.'))
    if n == 1:
        return p['text']
    return f'{n} × {p["text"]}'


def score(ps):
    p = ps[0]
    s = WEIGHT.get(p['kind'], 1) + min(len(ps), 50) / 25
    if p['kind'] == 'missing' and p.get('reason') in ('unknown', 'workflow off'):
        s += 3                                        # tasks nobody can explain go first
    if p['kind'] == 'coverage' and not p.get('fits_any'):
        s -= 3                                        # for information only
    if p.get('pending'):
        s -= 2                                        # already seen, waiting on confirmation
    if 'Waiting on' in (p.get('reason') or ''):
        s -= 3                                        # already with the decision owner
    return s


ranked = sorted(groups.items(), key=lambda kv: -score(kv[1]))
TOP = [{'text': headline(g, ps), 'label': ps[0]['label'], 'q': ps[0]['q'], 'count': len(ps)} for g, ps in ranked[:5]]

in_scope_count = len(LIVE_NOW)
waiting = []
for wid_, w in WAIT.items():
    item = dict(w)
    # the workflows a question is about, by name, with whether each is switched on now (live, else master rules file)
    item['workflow_list'] = [{'id': x, 'name': wfname(x),
                              'on': bool((LIVE.get(x) or (M.get(x) or {}).get('cfg') or ALLF.get(str(x)) or {}).get('isEnabled'))} for x in w.get('workflows', [])]
    if w.get('duplicate_task_type'):
        item['found'] = [d for d in DUPES if d.get('waiting_on') == wid_]
    elif w.get('task_types'):
        item['found'] = W3
    else:
        item['found'] = [{'type': tr['name'], 'company_id': cid, 'company': cname(cid), 'reason': m['reason']} for tr in TYPE_RESULTS for cid, m in tr['missing'].items()
                         if m.get('waiting_on') == wid_ and cid not in wait_cos]
    fp = FOLDED.get(('wait', wid_), [])
    if w.get('queue_move') and fp:
        qn = ((TEAM.get('queue_names') or {}).get(w['queue_move']) or {}).get('name')
        item['found'] = item.get('found', []) + [{'type': p.get('type'), 'company_id': p.get('company_id'), 'company': p.get('company'), 'task': p.get('task_id'),
                                                  'reason': f'moved to queue {w["queue_move"]}' + (f' "{qn}"' if qn else '') + f' by {(p.get("moved_by") or {}).get("workflow_name", "another workflow")}'}
                                                 for p in fp]
        item['summary'] = '; '.join(f'{n} task(s) from {src} moved to queue {w["queue_move"]}' + (f' "{qn}"' if qn else '')
                                    for src, n in collections.Counter(p.get('source') for p in fp).most_common())
    elif fp and all(p['kind'] == 'unknown_source' for p in fp):
        item['found'] = item.get('found', []) + [{'type': (ROW_BY_ID.get(p.get('task_id')) or {}).get('title') or p.get('type'), 'company_id': p.get('company_id'), 'company': p.get('company'),
                                                  'task': p.get('task_id'), 'reason': f'made by {p.get("source")}'} for p in fp]
        item['summary'] = '; '.join(f'{n} task(s) from {src}' for src, n in collections.Counter(p.get('source') for p in fp).most_common())
    elif fp and all(p['kind'] in w.get('fold_kinds', []) for p in fp):
        item['found'] = item.get('found', []) + [{'type': p.get('type'), 'company_id': p.get('company_id'), 'company': p.get('company'), 'task': p.get('task_id'), 'reason': p.get('reason') or p['kind']} for p in fp]
        item['summary'] = '; '.join(f'{n} task(s) from {src}' for src, n in collections.Counter(p.get('source') for p in fp).most_common()) + ' (' + ', '.join(sorted({p['kind'].replace('_', ' ') for p in fp})) + ')'
    elif fp and all(p['kind'] == 'deleted' for p in fp):
        item['found'] = item.get('found', []) + [{'type': p.get('type'), 'company_id': None, 'company': None, 'task': p.get('task_id'), 'reason': p['reason']} for p in fp]
        item['summary'] = f'{len(fp)} review task(s) deleted: ' + '; '.join(f'{n} from {src}' for src, n in collections.Counter(p.get('source') for p in fp).most_common()) \
            + (f' (plus {sum(1 for d in MANUAL["deleted"] if d["subtask"] and d["deleted"][:10] in w.get("deleted_on", []))} subtasks)' if MANUAL.get('deleted') else '')
    elif fp:
        item['found'] = item.get('found', []) + [{'type': p.get('type'), 'company_id': p.get('company_id'), 'company': p.get('company'), 'reason': p['text']} for p in fp]
    waiting.append(item)
known = list(TEAM.get('known_issues', []))
if KNOWN_NR:
    for k in known:
        for n in TEAM.get('not_readable', []):
            if n.get('known_issue') == k['id'] and n['name'] in KNOWN_NR:
                k = dict(k)
                k['this_week'] = f'{KNOWN_NR[n["name"]]} task(s) from it were created.'
                known[known.index(next(x for x in known if x['id'] == n['known_issue']))] = k
for i, k in enumerate(known):
    fp = FOLDED.get(('known', k['id']))
    if fp:
        k = dict(k)
        k['this_week'] = ((k.get('this_week') or '') + ' ' + folded_text(fp)).strip()
        known[i] = k
off_state = [{'id': w, 'name': wfname(w), 'live': 'ON' if (LIVE.get(w) or {}).get('isEnabled') else 'OFF'} for w in EXPECTED_OFF]

# Schedules for the Overview calendar: when each task type's workflows are set to run, from the MASTER RULES FILE.
SCHEDULES = []
for tt in TYPES:
    for wid in tt['workflows']:
        mc = (M.get(wid) or {}).get('cfg') or {}
        if not mc.get('isEnabled'):
            continue
        sc = mc.get('enrollmentSchedule') or {}
        t = sc.get('timeOfDay', {})
        live = LIVE.get(wid)
        SCHEDULES.append({'type': tt['name'], 'workflow': wid, 'workflow_name': wfname(wid),
                          'kind': {'MONTHLY_SPECIFIC_DAYS': 'monthly', 'WEEKLY': 'weekly', 'DAILY': 'daily'}.get(sc.get('type')) or ('manual' if mc.get('enrollmentCriteria', {}).get('type') == 'MANUAL' else 'trigger'),
                          'days': sc.get('daysOfMonth') or [d.upper() for d in sc.get('daysOfWeek', [])],
                          'time': f'{t.get("hour", 0):02d}:{t.get("minute", 0):02d}' if sc else '',
                          'off_now': bool(live is not None and not live.get('isEnabled'))})

# Task list for the Overview (under the calendar): one entry per task type, from the MASTER RULES FILE, so it matches the calendar.
# For each workflow that makes the type: how often, which tiers reach a Create task action for it, and who it's assigned to.
TIER_PROP = TEAM.get('tier_property')
TIER_ALL = TEAM.get('tiers') or list(((describe.PROPS.get('companies') or {}).get(TIER_PROP) or {}).get('options', {}))
OWNER_SHORT = TEAM.get('owner_short') or {}
ORD = lambda n: f'{n}{"th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")}'


def _and_list(xs):
    xs = list(xs)
    return ', '.join(xs[:-1]) + ' and ' + xs[-1] if len(xs) > 1 else (xs[0] if xs else '')


def _freq(cfg):
    sc = cfg.get('enrollmentSchedule') or {}
    t = sc.get('timeOfDay', {})
    at = f', {t.get("hour", 0):02d}:{t.get("minute", 0):02d}' if sc else ''
    if sc.get('type') == 'MONTHLY_SPECIFIC_DAYS':
        return f'Monthly on the {_and_list(ORD(d) for d in sorted(sc.get("daysOfMonth", [])))}{at}'
    if sc.get('type') == 'WEEKLY':
        return f'Weekly on {_and_list(d.capitalize() for d in sc.get("daysOfWeek", []))}{at}'
    if sc.get('type') == 'DAILY':
        return f'Daily{at}'
    if cfg.get('enrollmentCriteria', {}).get('type') == 'MANUAL':
        return 'Enrolled by hand'
    return 'When triggered'


def _kind(cfg):
    k = {'MONTHLY_SPECIFIC_DAYS': 'monthly', 'WEEKLY': 'weekly', 'DAILY': 'daily'}.get((cfg.get('enrollmentSchedule') or {}).get('type'))
    return k or ('manual' if cfg.get('enrollmentCriteria', {}).get('type') == 'MANUAL' else 'trigger')


def _conds(fb, tiers, notes):
    """Narrow the tier set by a filter branch (AND of filters, OR of sub-branches) and note name and list conditions."""
    if not fb:
        return tiers
    subs = [f for f in fb.get('filters', [])]
    for f in subs:
        op = f.get('operation', {})
        o, vals = op.get('operator'), [str(v) for v in (op.get('values') or ([op['value']] if 'value' in op else []))]
        if TIER_PROP and f.get('property') == TIER_PROP:
            if o in ('IS_ANY_OF', 'IS_EQUAL_TO'):
                tiers = [x for x in tiers if x in vals]
            elif o in ('IS_NONE_OF', 'IS_NOT_EQUAL_TO'):
                tiers = [x for x in tiers if x not in vals]
        elif f.get('property') == 'name' and vals:
            v = re.sub(r'[\s\-]+$', '', vals[0])
            notes.add(f'not {v}' if o in ('DOES_NOT_CONTAIN', 'DOES_NOT_CONTAIN_EXACTLY', 'IS_NOT_EQUAL_TO') else f'{v} only')
        elif f.get('filterType') == 'IN_LIST' and f.get('operator') == 'NOT_IN_LIST':
            notes.add(f'not on list "{describe.LIST_NAMES.get(str(f.get("listId")), f.get("listId"))}"')
    kids = fb.get('filterBranches', [])
    if kids and fb.get('filterBranchType') == 'OR':
        got = []
        for b in kids:
            n2 = set()
            got += [x for x in _conds(b, tiers, n2) if x not in got]
            notes |= n2 if len(kids) == 1 else set()
        tiers = [x for x in tiers if x in got]
    else:
        for b in kids:
            tiers = _conds(b, tiers, notes)
    return tiers


def _who(f):
    kind, v = rules.owner_spec(f)
    if kind == 'property':
        return OWNER_SHORT.get(v) or describe.plabel(v)
    if kind == 'static':
        return describe.OWN.get(str(v), f'user {v}')
    return 'No owner'


def task_list_entry(tt):
    groups = []
    for wid in tt['workflows']:
        mc = (M.get(wid) or {}).get('cfg')
        if not mc:
            continue
        notes = set()
        base = _conds(mc.get('enrollmentCriteria', {}).get('listFilterBranch'), list(TIER_ALL), notes)
        acts = {a['actionId']: a for a in mc.get('actions', [])}
        per = {}                                       # (tier, conditions on the path) -> owners in branch order
        def visit(aid, tiers, nts, seen):
            while aid and aid in acts and aid not in seen:
                seen = seen | {aid}
                a = acts[aid]
                k = describe.akind(a)
                if k == 'LIST_BRANCH':
                    for b in a.get('listBranches', []):
                        n2 = set(nts)
                        t2 = _conds(b.get('filterBranch'), tiers, n2)
                        visit(b.get('connection', {}).get('nextActionId'), t2, frozenset(n2), seen)
                    if a.get('defaultBranch'):
                        visit(a['defaultBranch'].get('nextActionId'), tiers, nts, seen)
                    return
                if k in ('STATIC_BRANCH', 'AB_TEST_BRANCH'):
                    for b in a.get('staticBranches', []) + ([a['defaultBranch']] if a.get('defaultBranch') else []):
                        visit((b.get('connection') or b).get('nextActionId'), tiers, nts, seen)
                    return
                if k == '0-3' and re.search(tt['title'], rules.norm(a.get('fields', {}).get('subject')), re.I):
                    w = _who(a.get('fields', {}))
                    for x in (tiers if TIER_ALL else ['*']):
                        lst = per.setdefault((x, tuple(sorted(nts))), [])
                        if w not in lst:
                            lst.append(w)
                aid = a.get('connection', {}).get('nextActionId')
        visit(mc.get('startActionId'), base, frozenset(notes), frozenset())
        by = {}
        for (x, nts), ws in per.items():
            by.setdefault((', else '.join(ws), nts), []).append(x)
        opts = ((describe.PROPS.get('companies') or {}).get(TIER_PROP) or {}).get('options', {})
        order = {x: i for i, x in enumerate(TIER_ALL or ['*'])}
        for (who, nts), ts in sorted(by.items(), key=lambda kv: (min(order.get(x, 99) for x in kv[1]), kv[0][1])):
            ts = sorted(set(ts), key=lambda x: order.get(x, 99))
            tiers = 'All tiers' if (not TIER_ALL or set(ts) == set(TIER_ALL)) else ', '.join(opts.get(x, x) for x in ts)
            groups.append({'workflow': wid, 'workflow_name': wfname(wid), 'frequency': _freq(mc), 'kind': _kind(mc), 'trigger': describe.trigger_text(mc) if not mc.get('enrollmentSchedule') else '',
                           'tiers': tiers, 'tier_list': [opts.get(x, x) for x in ts] if TIER_ALL else [], 'notes': list(nts), 'who': who, 'off': not mc.get('isEnabled')})
        if not by:
            groups.append({'workflow': wid, 'workflow_name': wfname(wid), 'frequency': _freq(mc), 'kind': _kind(mc), 'trigger': '', 'tiers': 'No task action found', 'tier_list': [], 'notes': [], 'who': '', 'off': not mc.get('isEnabled')})
    return {'type': tt['name'], 'groups': groups}


TASK_LIST = [task_list_entry(tt) for tt in TYPES]
TIER_COLUMNS = [(((describe.PROPS.get('companies') or {}).get(TIER_PROP) or {}).get('options', {})).get(x, x) for x in TIER_ALL]

# "Switched off" tab: every master-file workflow that is off in the master rules file or in HubSpot now.
# Summaries come from team-rules.md (written from the master rules file); a summary written for an older revision is flagged.
SUMS = TEAM.get('workflow_summaries') or {}
SWITCHED_OFF = []
for wid, e in M.items():
    mon = bool((e.get('cfg') or {}).get('isEnabled'))
    live = LIVE.get(wid)
    lon = None if live is None else bool(live.get('isEnabled'))
    if mon and lon is not False:
        continue
    if not mon and lon is False:
        status = 'off_expected'
    elif not mon and lon:
        status = 'on_now'          # off in the master rules file, switched on in HubSpot
    elif not mon:
        status = 'not_returned'
    else:
        status = 'off_now'         # on in the master rules file, switched off in HubSpot
    sm = SUMS.get(wid) or {}
    rev = str((e.get('cfg') or {}).get('revisionId') or e['row'].get('Revision') or '')
    SWITCHED_OFF.append({'workflow': wid, 'name': wfname(wid), 'status': status, 'summary': sm.get('summary'),
                         'summary_stale': bool(sm) and str(sm.get('written_for_revision')) != rev, 'summary_revision': sm.get('written_for_revision'),
                         'master_revision': rev, 'live_revision': str((live or {}).get('revisionId') or ''),
                         'last_edited': ((live or {}).get('updatedAt') or (e.get('cfg') or {}).get('updatedAt') or '')[:16].replace('T', ' ') + ' UTC'})
SWITCHED_OFF.sort(key=lambda x: (x['status'] == 'off_expected', x['name'].lower()))

PRE_KNOWN = collections.Counter(r['source'] for r in PRE_MAIN if isinstance(r['flow'], str) and r['flow'].startswith('not_readable'))
BEFORE_START = None
if CUTOFF:
    BEFORE_START = {
        'title': BEFORE.get('title') or f'Made before {CUTOFF.isoformat()}', 'note': BEFORE.get('note', ''),
        'window': [FIRST.isoformat(), (CUTOFF - dt.timedelta(days=1)).isoformat()], 'cutoff': CUTOFF.isoformat(),
        'main_tasks': len(PRE_MAIN), 'types': PRE_TYPES, 'problems': PRE_PROBLEMS,
        'not_flagged': sum(len(t['shouldnt']) for t in PRE_TYPES),
        'known': [f'{n} task(s) from "{src}" (known issue {next((x.get("known_issue", "") for x in TEAM.get("not_readable", []) if x["name"] == src), "")})' for src, n in PRE_KNOWN.items()],
        'tasks_by_workflow': dict(collections.Counter(wfname(r['flow']) if r['flow'] in M else r['source'] for r in PRE_MAIN)),
        'old_names': dict(collections.Counter(r['old_name'] for r in PRE_MAIN + MAIN if r.get('old_name'))),
    }

RESULT = {
    'team': TEAM_NAME, 'team_slug': rules.team_slug(A.team), 'decision_owner': OWNER, 'portal': str(ACCT.get('portalId', '')), 'queue': TEAM.get('queue_name'), 'queue_ids': sorted(QIDS),
    'period': PERIOD, 'window': [FIRST.isoformat(), LAST.isoformat()], 'report_day': rules.report_day(TEAM, LAST).isoformat(), 'time_zone': ACCT.get('timeZone'),
    'fetched_at': fmt_dt(NOW), 'start_date': TEAM.get('start_date'),
    'excluded_companies': [{'id': k, 'name': v.get('name'), 'reason': v.get('reason')} for k, v in EXCLUDED.items()],
    'excluded_tasks': EXCLUDED_TASKS, 'earlier_settings': EARLIER_ROWS, 'manual_tasks_not_checked': len(MANUAL_TASKS),
    'counts': {'facilities_in_scope': in_scope_count, 'main_tasks': len(MAIN), 'subtasks': len(SUBS), 'workflows': len(M),
               'q1': q_counts[1], 'q2': q_counts[2], 'q3': q_counts[3]},
    'top': TOP, 'types': TYPE_RESULTS, 'new_facilities': NEW, 'links': LINK_ROWS, 'subtasks': SUB_ROWS, 'changes': CHANGES,
    'schedules': SCHEDULES, 'task_list': TASK_LIST, 'tier_columns': TIER_COLUMNS, 'switched_off': SWITCHED_OFF, 'before_start': BEFORE_START, 'known_days': [{'date': d, 'type': t, 'known_issue': k, 'tasks': n} for (d, t, k), n in sorted(KNOWN_DAYS.items())],
    'makeup': [{'workflow': n, 'type': MAKEUP[n]['type'], 'makes_up_run': MAKEUP[n]['makes_up_run'], 'tasks': c}
               for n, c in collections.Counter(r['source'] for r in MAKEUP_ROWS).items()],
    'manual': {**MANUAL, 'duplicate_days': MC.get('duplicate_days'), 'coverage_days': (MC.get('coverage') or {}).get('days')} if MC else None, 'waiting_on': waiting, 'known_issues': known, 'expected_off': off_state, 'problems': PROBLEMS,
    'companies': {cid: cname(cid) for cid in {x for tr in TYPE_RESULTS + PRE_TYPES for x in tr['should'] + tr['got'] + list(tr['missing']) + list(tr['shouldnt'])} | {c for r in MAIN + PRE_MAIN for c in r['companies']} | LIVE_NOW},
    'tasks': [{'id': r['id'], 'title': r['title'], 'type': r['type'], 'workflow': wfname(r['flow']) if r['flow'] in M else r['source'],
               'workflow_id': r['flow'] if r['flow'] in M else None, 'created': fmt_dt(r['created']),
               'due': fmt_dt(r['due']) if r['due'] else '', 'companies': r['companies'], 'link': r.get('link'), 'in_queue': r['in_queue'],
               'before_start': r['before_start']} for r in MAIN + PRE_MAIN],
}
json.dump(RESULT, open(os.path.join(A.work, 'results.json'), 'w'), indent=1, default=str)

line = lambda n, what: 'all good' if n == 0 else f'{n} problem{"s" if n > 1 else ""} found'
print(f'## {TEAM_NAME} {PERIOD}ly audit — {FIRST} to {LAST}' + (' (window shortened by the start date)' if FIRST.isoformat() == TEAM.get('start_date') else ''))
if EXCLUDED:
    print(f'Excluded from the audit: ' + '; '.join(f'{v.get("name") or k} ({k}): {v.get("reason")}' for k, v in EXCLUDED.items()) + (f' ({EXCLUDED_TASKS} task(s) linked only to them not checked)' if EXCLUDED_TASKS else ''))
print(f'Checked {in_scope_count} companies in scope ({(TEAM.get("company_scope") or {}).get("description", "all companies")}), {len(MAIN)} main tasks and {len(SUBS)} subtasks created in the window, and {len(M)} workflows.\n')
print(f'1. **Were the tasks created?** {line(q_counts[1], "")}' + (f' ({len(NEW)} new facilit{"y" if len(NEW) == 1 else "ies"} this {PERIOD})' if NEW else ''))
print(f'2. **Are they linked to the right company?** {line(q_counts[2], "")}')
print(f'3. **Did anyone change the workflows?** ' + ('no changes' if not q_counts[3] else f'{sum(1 for c in CHANGES if c["status"] != "same")} workflow(s) differ from the master rules file'))
if TOP:
    print('\n**Top problems**')
    for i, t in enumerate(TOP, 1):
        print(f'{i}. {t["text"]} [{t["label"]}]')
if MC and MANUAL.get('waiting'):
    wc = collections.Counter((e['workflow'], e['task_status'] == 'deleted') for e in MANUAL['waiting'])
    nf = len({e['company_id'] for e in MANUAL['waiting']})
    print(f'\n**In the 45-day wait** ({nf} facilities, {len(MANUAL["waiting"])} enrollments, worked out from the tasks): ' + '; '.join(
        f'{wf}: {n}' + (' (task deleted)' if dl else '') for (wf, dl), n in sorted(wc.items())) +
        f'. Fit a review workflow but didn\'t get the task: {sum(1 for c in MANUAL["coverage"] if c.get("fits_any"))}' +
        (f'. Not matched: {sum(u["tasks"] for u in MANUAL["deleted_unmatched"])} deleted task(s).' if MANUAL.get('deleted_unmatched') else '.'))
if EARLIER_ROWS:
    _g = collections.Counter()
    for e in EARLIER_ROWS:
        _g[(e['kind'], e['type'], e['made'], e['rule_from'])] += e['count']
    _kn = {'subtask_no_ticket': 'subtasks not linked to the ticket', 'subtasks': 'tasks with a different subtask set'}
    print('\n**Made under earlier settings** (judged by the rules in force when the task was made, not counted): ' + '; '.join(
        f'{n} {_kn.get(k, k.replace("_", " "))}' + (f' ({t})' if t else '') + f', made {m}, rule from {f}' for (k, t, m, f), n in sorted(_g.items())))
print('\n**Known issues** (reported once)')
for k in known:
    print(f'- {k["id"]}: {k["text"]}' + (f' This week: {k["this_week"]}' if k.get('this_week') else ''))
if BEFORE_START:
    pm = [p for p in PRE_PROBLEMS]
    print(f'\n**{BEFORE_START["title"]}** ({BEFORE_START["window"][0]} to {BEFORE_START["window"][1]}): {len(PRE_MAIN)} main tasks found through their workflows; '
          + (f'{len(pm)} real problem(s).' if pm else 'no real problems.') + (f' {BEFORE_START["not_flagged"]} task(s) made under the old settings shown but not flagged.' if BEFORE_START['not_flagged'] else ''))
    for t in PRE_TYPES:
        if t['runs']:
            fl = [m for m in t['missing'].values() if not m.get('not_flagged')]
            nf = collections.Counter(m['reason'] for m in t['missing'].values() if m.get('not_flagged'))
            print(f'- {t["name"]}: {len(t["got"])} of {len(t["should"])} got it' + (f'; {len(fl)} real problem(s)' if fl else '; no real problems')
                  + ''.join(f'; {n} {r}' for r, n in nf.items()))
if MAKEUP_ROWS:
    print('\n**Planned make-up tasks** (not checked as scheduled tasks)')
    for n, c in collections.Counter(r['source'] for r in MAKEUP_ROWS).items():
        print(f'- {c} "{MAKEUP[n]["type"]}" task(s) from "{n}", making up the {MAKEUP[n]["makes_up_run"]} run')
print(f'\n**Waiting on {OWNER}**')
if not waiting:
    print('- None')
for w in waiting:
    print(f'- {w["id"]} {w["title"]}' + (f' — this {PERIOD}: ' + (w.get('summary') or '; '.join(f.get('reason') or f.get('company') or '' for f in w['found'][:3])) if w.get('found') else ''))
print(f'\nresults: {os.path.join(A.work, "results.json")}')
