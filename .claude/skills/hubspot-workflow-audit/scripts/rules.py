"""Shared helpers for fetch.py, weekly.py and build.py: team settings, a filter evaluator for
HubSpot enrollment criteria, and the team-rule checks. Read-only; nothing here calls HubSpot."""
import datetime as dt, json, os, re

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(SKILL)))   # repository root (.claude/skills/<skill> -> repo)


def team_slug(name):
    return re.sub(r'[^a-z0-9]+', '-', (name or '').lower()).strip('-')


def team_dir(name):
    return os.path.join(ROOT, 'audits', f'{team_slug(name)}-workflow-audit')


def load_team(name):
    """(team name, settings) from the ```json block in audits/<team>-workflow-audit/team-rules.md.
    Returns (name, None) when the team has no team-rules.md yet. Nothing team-specific lives in the scripts."""
    if not name:
        return None, None
    path = os.path.join(team_dir(name), 'team-rules.md')
    if not os.path.exists(path):
        return name, None
    m = re.search(r'```json\s*\n(.*?)\n```', open(path).read(), re.S)
    if not m:
        raise SystemExit(f'STOP: no ```json settings block in {path}.')
    t = json.loads(m.group(1))
    t['_dir'] = team_dir(name)
    # derived settings used by the full-map checks in build.py
    excl = t.get('exclusion') or {}
    excl_wfs = sorted({w for tt in t.get('task_types', []) if tt['name'] in excl.get('only_in_task_types', []) for w in tt['workflows']})
    t.setdefault('rules', {
        'subtasks_not_on_ticket': (t.get('links') or {}).get('subtask_ticket_forbidden', False),
        'owner_property': t.get('owner_property'),
        'exclusion_list': excl.get('list_id'),
        'exclusion_only_in_workflows': excl_wfs if excl else None,
        'flag_tasks_from_off_or_removed_actions': True,
        'every_task_action_in_queue': True,
    })
    return t.get('team_name', name), t


def task_type_of(team, flow_id, title):
    """Name of the team task type a task belongs to (by workflow and title), or None."""
    for tt in (team or {}).get('task_types', []):
        if str(flow_id) in tt['workflows'] and re.search(tt['title'], norm(title), re.I):
            return tt['name']
    return None


# ------------------------------------------------------------------ filter evaluation
def _vals(op):
    v = op.get('values')
    if v is None and 'value' in op:
        v = [op['value']]
    return [str(x) for x in (v or [])]


def eval_filter(f, props, lists=None):
    """True / False / None (None = cannot be evaluated from the data we have)."""
    lists = lists or {}
    ft = f.get('filterType')
    if ft == 'IN_LIST' or 'listId' in f:
        lid = str(f.get('listId'))
        if lid not in lists:
            return None
        inside = props.get('hs_object_id') in lists[lid]
        return inside if f.get('operator', 'IN_LIST') == 'IN_LIST' else not inside
    if ft not in (None, 'PROPERTY'):
        return None
    op = f.get('operation', {})
    o = op.get('operator')
    raw = props.get(f.get('property'))
    have = raw not in (None, '')
    vals = _vals(op)
    cur = [x.strip() for x in str(raw).split(';')] if have else []
    if o == 'IS_KNOWN':
        return have
    if o == 'IS_UNKNOWN':
        return not have
    if o in ('IS_ANY_OF', 'IS_EQUAL_TO'):
        return have and any(c in vals for c in cur) if vals else None
    if o in ('IS_NONE_OF', 'IS_NOT_EQUAL_TO'):
        if not have:
            return bool(op.get('includeObjectsWithNoValueSet', True))
        return not any(c in vals for c in cur)
    txt = str(raw).strip().lower() if have else ''
    vals_t = [v.strip().lower() for v in vals]   # HubSpot ignores case and the value's outer spaces ("SOA - " matches "SOA -L002 ...")
    if o in ('CONTAINS', 'CONTAINS_EXACTLY'):
        return have and any(v in txt for v in vals_t)
    if o in ('DOES_NOT_CONTAIN', 'DOES_NOT_CONTAIN_EXACTLY'):
        return (not have) or not any(v in txt for v in vals_t)
    if o == 'STARTS_WITH':
        return have and any(txt.startswith(v) for v in vals_t)
    if o == 'ENDS_WITH':
        return have and any(txt.endswith(v) for v in vals_t)
    if o in ('IS_BETWEEN', 'IS_NOT_BETWEEN', 'IS_AFTER', 'IS_BEFORE') and op.get('operationType') in ('TIME_RANGED', 'TIME_POINT'):
        if not have:
            return False
        tp0 = op.get('lowerBoundTimePoint') or op.get('timePoint') or {}
        zone = tp0.get('zoneId') or 'UTC'
        val = _to_dt(raw, zone)
        asof = _to_dt(props.get('_as_of')) if props.get('_as_of') else None
        lo, hi = _time_point(tp0, asof), _time_point(op.get('upperBoundTimePoint'), asof)
        if val is None or (o in ('IS_BETWEEN', 'IS_NOT_BETWEEN') and (lo is None or hi is None)):
            return None
        if o == 'IS_AFTER':
            return val > lo if lo else None
        if o == 'IS_BEFORE':
            return val < lo if lo else None
        inside = lo <= val <= hi
        return inside if o == 'IS_BETWEEN' else not inside
    if o in ('IS_GREATER_THAN', 'IS_GREATER_THAN_OR_EQUAL_TO', 'IS_LESS_THAN', 'IS_LESS_THAN_OR_EQUAL_TO'):
        try:
            a, b = float(raw), float(vals[0])
        except (TypeError, ValueError, IndexError):
            return None
        return {'IS_GREATER_THAN': a > b, 'IS_GREATER_THAN_OR_EQUAL_TO': a >= b, 'IS_LESS_THAN': a < b, 'IS_LESS_THAN_OR_EQUAL_TO': a <= b}[o]
    return None  # dates, rolling windows, associations, etc.


def _zone(name):
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name or 'UTC')
    except Exception:
        return dt.timezone.utc


def _to_dt(v, zone=None):
    """A date-only value ("2026-07-13") is that day at midnight in the filter's time zone, as HubSpot reads it."""
    try:
        if isinstance(v, dt.datetime):
            return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)
        if str(v).isdigit():
            return dt.datetime.fromtimestamp(int(v) / 1000, dt.timezone.utc)
        s = str(v)
        if len(s) == 10:
            return dt.datetime.fromisoformat(s).replace(tzinfo=_zone(zone))
        d = dt.datetime.fromisoformat(s.replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def _time_point(tp, asof=None):
    """Resolve a HubSpot time point (INDEXED: TODAY/NOW + offset; DATE/STATIC: fixed). None if unsupported.
    `asof` is when the workflow ran (default: now); TODAY is that day's midnight in the time point's zone."""
    if not tp:
        return None
    now = (asof or dt.datetime.now(dt.timezone.utc)).astimezone(_zone(tp.get('zoneId')))
    if tp.get('timeType') == 'INDEXED':
        ref = tp.get('indexReference', {}).get('referenceType')
        base = now if ref == 'NOW' else (now.replace(hour=0, minute=0, second=0, microsecond=0) if ref == 'TODAY' else None)
        if base is None:
            return None
        off = tp.get('offset', {}) or {}
        return base + dt.timedelta(days=off.get('days', 0) + 7 * off.get('weeks', 0), hours=off.get('hours', 0), minutes=off.get('minutes', 0))
    if tp.get('timeType') in ('DATE', 'STATIC') and ('year' in tp or 'timestamp' in tp):
        if 'timestamp' in tp:
            return dt.datetime.fromtimestamp(int(tp['timestamp']) / 1000, dt.timezone.utc)
        return dt.datetime(tp['year'], tp['month'], tp['day'], tzinfo=dt.timezone.utc)
    return None


def eval_branch(fb, props, lists=None):
    """Evaluate a filterBranch tree (OR of ANDs). Tri-state."""
    if not fb:
        return True
    typ = fb.get('filterBranchType')
    if typ == 'ASSOCIATION':
        return None
    parts = [eval_filter(f, props, lists) for f in fb.get('filters', [])] + [eval_branch(b, props, lists) for b in fb.get('filterBranches', [])]
    if not parts:
        return True
    if typ == 'OR':
        if any(p is True for p in parts):
            return True
        return None if any(p is None for p in parts) else False
    if any(p is False for p in parts):
        return False
    return None if any(p is None for p in parts) else True


def scope_props(team_cfg):
    return [f['property'] for f in ((team_cfg or {}).get('company_scope') or {}).get('filters', [])]


def in_scope(company_props, team_cfg):
    sc = (team_cfg or {}).get('company_scope')
    if not sc:
        return True
    fb = {'filterBranchType': 'AND', 'filters': [{'filterType': 'PROPERTY', 'property': f['property'],
                                                    'operation': {'operator': f['operator'], 'values': f.get('values')}} for f in sc['filters']]}
    return eval_branch(fb, company_props)


def simple_filters(filters):
    """Team-rules filters ({"property", "operator", "values"}, all must hold) as a HubSpot filter branch."""
    return {'filterBranchType': 'AND', 'filters': [{'filterType': 'PROPERTY', 'property': f['property'],
                                                     'operation': {'operator': f['operator'], 'values': f.get('values')}} for f in filters or []]}


def manual_check_props(team_cfg):
    """Company properties the team's manual_checks read (fit filters, coverage filters, conditional subtasks)."""
    mc = (team_cfg or {}).get('manual_checks') or {}
    fs = [f for v in (mc.get('fit') or {}).values() for f in v.get('filters', [])] + list((mc.get('coverage') or {}).get('filters', []))
    return sorted({f['property'] for f in fs} | {c['property'] for c in (mc.get('subtasks') or {}).get('conditional', [])})


def referenced_props(cfg):
    return sorted(set(re.findall(r'"property": "(\w+)"', json.dumps(cfg.get('enrollmentCriteria', {})))) - {'hs_name', 'hs_value'})


def referenced_lists(cfg):
    return sorted(set(re.findall(r'"listId": "?(\d+)', json.dumps(cfg))))


def referenced_props_all(cfg):
    return sorted(set(re.findall(r'"property": "(\w+)"', json.dumps({'e': cfg.get('enrollmentCriteria', {}), 's': suppression(cfg)}))) - {'hs_name', 'hs_value'})


def suppression(cfg):
    """HubSpot stores 'Unenroll / suppress if ...' at the TOP LEVEL of the flow as suppressionFilterBranch."""
    return cfg.get('suppressionFilterBranch') or cfg.get('enrollmentCriteria', {}).get('suppressionFilterBranch')


def suppressed(cfg, props, lists=None):
    sb = suppression(cfg)
    return eval_branch(sb, props, lists) if sb else False


def schedule_text(cfg):
    sc = cfg.get('enrollmentSchedule')
    if not sc:
        return None
    t = sc.get('timeOfDay', {})
    at = f"{t.get('hour', 0):02d}:{t.get('minute', 0):02d}"
    if sc.get('type') == 'WEEKLY':
        return f"re-checked every week on {', '.join(d.title() for d in sc.get('daysOfWeek', []))} at {at}"
    if sc.get('type') == 'MONTHLY_SPECIFIC_DAYS':
        return f"re-checked every month on day(s) {', '.join(str(d) for d in sc.get('daysOfMonth', []))} at {at}"
    if sc.get('type') == 'DAILY':
        return f"re-checked every day at {at}"
    return 'schedule ' + json.dumps(sc)


def list_filters(cfg):
    """[(listId, operator, where)] for every list filter in the suppression, trigger or branches."""
    out = []
    for m in re.finditer(r'\{[^{}]*"listId": "?(\d+)"?[^{}]*\}', json.dumps(suppression(cfg) or {})):
        out.append((m.group(1), 'SUPPRESS', 'suppression'))
    for m in re.finditer(r'\{[^{}]*"listId": "?(\d+)"?[^{}]*\}', json.dumps(cfg.get('enrollmentCriteria', {}))):
        op = re.search(r'"operator": "(\w+)"', m.group(0))
        out.append((m.group(1), op.group(1) if op else 'IN_LIST', 'trigger'))
    for a in cfg.get('actions', []):
        for m in re.finditer(r'\{[^{}]*"listId": "?(\d+)"?[^{}]*\}', json.dumps(a)):
            op = re.search(r'"operator": "(\w+)"', m.group(0))
            out.append((m.group(1), op.group(1) if op else 'IN_LIST', f'action {a["actionId"]}'))
    return out


def linear_task_actions(cfg):
    """Create task actions that run for every enrolled record (before the first branch)."""
    acts = {a['actionId']: a for a in cfg.get('actions', [])}
    aid, out, delay_first = cfg.get('startActionId'), [], False
    while aid and aid in acts:
        a = acts[aid]
        k = a.get('actionTypeId') or a.get('type')
        if k in ('LIST_BRANCH', 'STATIC_BRANCH', 'AB_TEST_BRANCH'):
            break
        if k in ('0-1', '0-35', '0-29') and not out:
            delay_first = True
        if k == '0-3':
            out.append(a)
        aid = a.get('connection', {}).get('nextActionId')
    return out, delay_first


def owner_spec(fields):
    v = fields.get('owner_assignment', {}).get('value', {})
    if v.get('type') == 'STATIC_VALUE':
        return ('static', str(v['staticValue']))
    if v.get('type') == 'OBJECT_PROPERTY':
        return ('property', v.get('propertyName'))
    return ('none', None)


def norm(s):
    return re.sub(r'\s+', ' ', (s or '').strip()).lower()


def add_business_days(d, n):
    """The date n working days (Monday to Friday) after d, as HubSpot counts a task due date set in business days."""
    while n > 0:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def parse_date(s):
    return dt.datetime.fromisoformat(s.replace('Z', '+00:00')) if s else None


def expected_task(cfg, props, lists=None):
    """Follow the workflow for one record using its current property values.
    Returns (expect, delayed): expect True = its path reaches a Create task, False = path ends with no task,
    None = a branch could not be evaluated. delayed = a delay/wait sits before that task."""
    acts = {a['actionId']: a for a in cfg.get('actions', [])}
    aid, delayed, seen = cfg.get('startActionId'), False, set()
    while aid and aid in acts and aid not in seen:
        seen.add(aid)
        a = acts[aid]
        k = a.get('actionTypeId') or a.get('type')
        if k == '0-3':
            return True, delayed
        if k in ('0-1', '0-35', '0-29'):
            delayed = True
        if k == 'LIST_BRANCH':
            nxt = None
            for b in a.get('listBranches', []):
                r = eval_branch(b.get('filterBranch'), props, lists)
                if r is None:
                    return None, delayed
                if r:
                    nxt = b.get('connection', {}).get('nextActionId')
                    break
            if nxt is None:
                nxt = (a.get('defaultBranch') or {}).get('nextActionId')
            aid = nxt
            continue
        if k == 'STATIC_BRANCH':
            iv = a.get('inputValue', {})
            prop = iv.get('propertyName')
            if not prop:
                return None, delayed
            cur = str(props.get(prop) or '')
            nxt = next((b.get('connection', {}).get('nextActionId') for b in a.get('staticBranches', []) if str(b.get('branchValue')) == cur), None)
            aid = nxt or (a.get('defaultBranch') or {}).get('nextActionId')
            continue
        aid = a.get('connection', {}).get('nextActionId')
    return False, delayed


def branch_props(cfg):
    """Properties read by branches (so fetch.py can download them)."""
    out = set()
    for a in cfg.get('actions', []):
        s = json.dumps(a)
        out |= set(re.findall(r'"property": "(\w+)"', s))
        if a.get('type') == 'STATIC_BRANCH' and a.get('inputValue', {}).get('propertyName'):
            out.add(a['inputValue']['propertyName'])
    return out


# ------------------------------------------------------------------ weekly audit helpers
DAYS = ['MONDAY', 'TUESDAY', 'WEDNESDAY', 'THURSDAY', 'FRIDAY', 'SATURDAY', 'SUNDAY']


def week_window(team, today, start=None, end=None, ignore_start=False):
    """(first day, last day) of the audit window, as dates in the portal's time zone.
    Default: the 7 days ending on the team's window end day (e.g. Thursday) before today; on other days,
    the window that contains today (up to today). Never earlier than the team's start date."""
    w = (team or {}).get('window') or {'ends_on': 'Thursday', 'days': 7}
    if w.get('monthly_on'):                               # monthly: from day N of last month to day N-1 of this month
        n = int(w['monthly_on'])
        if end is None:
            ref = today if today.day >= n else (today.replace(day=1) - dt.timedelta(days=1))
            this_n = ref.replace(day=n)                   # the last report day on or before today
            if today == this_n:                           # report day: the month just finished
                last = today - dt.timedelta(days=1)
                first = (this_n.replace(day=1) - dt.timedelta(days=1)).replace(day=n)
            else:                                         # any other day: the month that contains today (up to today)
                first, last = this_n, today
            end = min(last, today)
        else:
            first = (end.replace(day=1) - dt.timedelta(days=1)).replace(day=n) if end.day < n else end.replace(day=n)
        if start is not None:
            first = start
        sd = (team or {}).get('start_date')
        if sd and not ignore_start:
            first = max(first, dt.date.fromisoformat(sd))
        return first, end
    days = int(w.get('days', 7))
    end_wd = DAYS.index(w.get('ends_on', 'Thursday').upper())
    if end is None:
        if (today.weekday() - end_wd) % 7 == 1:          # report day (e.g. Friday): the 7 days just finished
            last = today - dt.timedelta(days=1)
        else:                                             # any other day: the window that contains today
            last = today + dt.timedelta(days=(end_wd - today.weekday()) % 7)
        end = min(last, today)
        first = last - dt.timedelta(days=days - 1)
    else:
        first = end - dt.timedelta(days=days - 1)
    if start is not None:
        first = start
    sd = (team or {}).get('start_date')
    if sd and not ignore_start:          # test runs may look back past the start date on purpose
        first = max(first, dt.date.fromisoformat(sd))
    return first, end


def report_day(team, window_end):
    """The day the report is for: the day after the window's planned end (e.g. Friday)."""
    w = (team or {}).get('window') or {'ends_on': 'Thursday'}
    if w.get('monthly_on'):                               # monthly: the next day N after the window
        n = int(w['monthly_on'])
        nxt = window_end + dt.timedelta(days=1)
        while nxt.day != n:
            nxt += dt.timedelta(days=1)
        return nxt
    end_wd = DAYS.index(w.get('ends_on', 'Thursday').upper())
    return window_end + dt.timedelta(days=(end_wd - window_end.weekday()) % 7 + 1)


def delay_after(cfg, action):
    """Minutes of fixed delays (Delay actions) that follow a Create task action on its path. A record stays enrolled
    in the workflow until they run out, and HubSpot does not re-enroll a record that is still in the workflow."""
    acts = {a['actionId']: a for a in cfg.get('actions', [])}
    total, aid, seen = 0, (action or {}).get('connection', {}).get('nextActionId'), set()
    while aid and aid in acts and aid not in seen:
        seen.add(aid)
        a = acts[aid]
        k = a.get('actionTypeId') or a.get('type')
        if k == '0-1':
            f = a.get('fields', {})
            n = float(f.get('delta') or 0)
            total += n * {'MINUTES': 1, 'HOURS': 60, 'DAYS': 1440, 'WEEKS': 10080}.get(f.get('time_unit', 'MINUTES'), 1)
        elif k in ('LIST_BRANCH', 'STATIC_BRANCH', 'AB_TEST_BRANCH', '0-35', '0-29'):
            break                                   # branch or wait-until: can't tell how long from the settings alone
        aid = a.get('connection', {}).get('nextActionId')
    return total


def schedule_runs(cfg, first, last, tz, now=None):
    """Scheduled re-check times of a workflow that fall in [first, last] (dates in tz) and are not in the future."""
    sc = cfg.get('enrollmentSchedule')
    if not sc:
        return None
    t = sc.get('timeOfDay', {})
    out, d = [], first
    while d <= last:
        hit = (sc.get('type') == 'DAILY' or
               (sc.get('type') == 'WEEKLY' and DAYS[d.weekday()] in [x.upper() for x in sc.get('daysOfWeek', [])]) or
               (sc.get('type') == 'MONTHLY_SPECIFIC_DAYS' and d.day in sc.get('daysOfMonth', [])))
        if hit:
            r = dt.datetime(d.year, d.month, d.day, t.get('hour', 0), t.get('minute', 0), tzinfo=tz)
            if now is None or r <= now:
                out.append(r)
        d += dt.timedelta(days=1)
    return out


def value_at(history, when):
    """Value of a property at a moment, from HubSpot property history (newest first or any order). None if unknown."""
    best = None
    for h in history or []:
        ts = parse_date(h.get('timestamp'))
        if ts and ts <= when and (best is None or ts > best[0]):
            best = (ts, h.get('value'))
    return best[1] if best else None


def props_at(company, when):
    """Company properties as they were at `when`, for every property we have history for; others as now."""
    p = dict(company.get('properties', {}))
    for k, hist in (company.get('propertiesWithHistory') or {}).items():
        if hist:
            p[k] = value_at(hist, when)
    p['_as_of'] = when          # date filters like "today - 91 days" count from the run, not from now
    return p


def task_path(cfg, props, lists=None):
    """Follow a workflow for one record. Returns (outcome, action, path):
    outcome 'task' (reached a Create task action), 'end' (path ends with no task) or None (could not evaluate);
    action = the Create task action reached; path = branch names taken, like '"Tier 1" > "T1 SM"' or '... > None met'."""
    acts = {a['actionId']: a for a in cfg.get('actions', [])}
    aid, seen, path = cfg.get('startActionId'), set(), []
    while aid and aid in acts and aid not in seen:
        seen.add(aid)
        a = acts[aid]
        k = a.get('actionTypeId') or a.get('type')
        if k == '0-3':
            return 'task', a, ' > '.join(path)
        if k == 'LIST_BRANCH':
            nxt, taken = None, None
            for b in a.get('listBranches', []):
                r = eval_branch(b.get('filterBranch'), props, lists)
                if r is None:
                    return None, None, ' > '.join(path + [f'"{b.get("branchName")}"?'])
                if r:
                    nxt, taken = b.get('connection', {}).get('nextActionId'), f'"{b.get("branchName")}"'
                    break
            if taken is None:
                nxt = (a.get('defaultBranch') or {}).get('nextActionId')
                taken = f'"{a.get("defaultBranchName")}"' if a.get('defaultBranch') else 'None met'
            path.append(taken)
            aid = nxt
            continue
        if k == 'STATIC_BRANCH':
            prop = a.get('inputValue', {}).get('propertyName')
            if not prop:
                return None, None, ' > '.join(path)
            cur = str(props.get(prop) or '')
            nxt = next((b.get('connection', {}).get('nextActionId') for b in a.get('staticBranches', []) if str(b.get('branchValue')) == cur), None)
            path.append(f'= {cur}' if nxt else 'any other value')
            aid = nxt or (a.get('defaultBranch') or {}).get('nextActionId')
            continue
        if k == 'AB_TEST_BRANCH':                       # random split: no single path; see task_options
            return None, None, ' > '.join(path + ['random split'])
        aid = a.get('connection', {}).get('nextActionId')
    return 'end', None, ' > '.join(path)


def task_options(cfg, props, lists=None):
    """Like task_path, but a random split (A/B branch) is followed down every one of its branches.
    Returns a list of (outcome, action, path): one entry when there is no random split on the record's path."""
    o, act, path = task_path(cfg, props, lists)
    if o is not None or not path.endswith('random split'):
        return [(o, act, path)]
    acts = {a['actionId']: a for a in cfg.get('actions', [])}
    seen, aid = set(), cfg.get('startActionId')
    while aid and aid in acts and aid not in seen:          # walk the record's path again to reach the split
        seen.add(aid)
        a = acts[aid]
        k = a.get('actionTypeId') or a.get('type')
        if k == 'AB_TEST_BRANCH':
            out, base = [], path[:-len('random split')]
            for i, br in enumerate(a.get('testBranches', []), 1):
                o2, act2, p2 = task_path(dict(cfg, startActionId=br.get('connection', {}).get('nextActionId')), props, lists)
                out.append((o2, act2, f'{base}random split {i}' + (f' > {p2}' if p2 else '')))
            return out
        if k == 'STATIC_BRANCH':
            cur = str(props.get(a.get('inputValue', {}).get('propertyName')) or '')
            aid = next((b.get('connection', {}).get('nextActionId') for b in a.get('staticBranches', []) if str(b.get('branchValue')) == cur), None) \
                or (a.get('defaultBranch') or {}).get('nextActionId')
        elif k == 'LIST_BRANCH':
            aid = next((b.get('connection', {}).get('nextActionId') for b in a.get('listBranches', []) if eval_branch(b.get('filterBranch'), props, lists)), None) \
                or (a.get('defaultBranch') or {}).get('nextActionId')
        else:
            aid = a.get('connection', {}).get('nextActionId')
    return [(None, None, path)]
