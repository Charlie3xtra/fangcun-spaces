"""OpenSpace core: single-user space library backed by one SQLite database.

Local agent interface: ``from spaces import call; call(op, params)``.
Zero dependencies (Python standard library only). See PROTOCOL.md.
"""
import json, os, sys, sqlite3, secrets, time, copy, threading, urllib.request, re, hashlib, hmac
from pathlib import Path
from contextlib import closing

BASE = Path(__file__).resolve().parent


def env(*names, default=None):
    """First set environment variable wins; old SPACES_* names are fallbacks."""
    for n in names:
        v = os.getenv(n)
        if v:
            return v
    return default


ROOT = Path(env('OPENSPACE_HOME', 'SPACES_HOME', default=str(BASE / 'private')))
os.umask(0o077)
ROOT.mkdir(exist_ok=True, parents=True)


def uid():
    return secrets.token_urlsafe(16)


def check(ok, msg='参数不正确'):
    if not ok:
        raise ValueError(msg)


def db():
    c = sqlite3.connect(ROOT / 'library.db', timeout=10)
    c.execute('pragma secure_delete=ON')
    c.execute('create table if not exists spaces(id text primary key,doc text)')
    c.execute('create table if not exists builds(id text primary key,doc text)')
    c.execute('create table if not exists events(id text primary key,doc text)')
    return c


def save(c, s):
    c.execute('insert or replace into spaces values(?,?)',
              (s['id'], json.dumps(s, ensure_ascii=False)))


def load(c, i):
    r = c.execute('select doc from spaces where id=?', (i,)).fetchone()
    check(r, '找不到空间')
    s = json.loads(r[0])
    # Backfill fields added after a space was created (data compatibility).
    s.setdefault('manifest', default_manifest(s.get('actions', [])))
    s.setdefault('rows', []); s.setdefault('history', []); s.setdefault('jobs', [])
    s.setdefault('runs', []); s.setdefault('share', None); s.setdefault('pin', False)
    return s


def call(op, p):
    with closing(db()) as c, c:
        c.execute('begin immediate')
        result = act(c, op, p)
    if op == 'emit':  # notify after commit; failure never blocks the emit
        notify_agent(result)
    return result


def notify_agent(task):
    url = env('OPENSPACE_AGENT_WEBHOOK')
    if not url:
        return

    def post():
        try:
            headers = {'Content-Type': 'application/json'}
            token = env('OPENSPACE_AGENT_WEBHOOK_TOKEN')
            if token:
                headers['Authorization'] = 'Bearer ' + token
            req = urllib.request.Request(
                url, json.dumps({'event': task}, ensure_ascii=False).encode(), headers)
            urllib.request.urlopen(req, timeout=5).read()
        except Exception:
            pass

    threading.Thread(target=post, daemon=True).start()


# ---------------------------------------------------------------- manifest
NAME_RE = re.compile(r'^[a-z][a-z0-9_-]{0,63}$')


def default_manifest(actions):
    return {'actions': [{'name': a, 'params': {}, 'desc': ''} for a in actions],
            'events': [], 'permissions': {}}


def _decl_list(value, what):
    check(isinstance(value, list) and len(value) <= 50, f'manifest.{what} 不合法')
    out = []
    for item in value:
        if isinstance(item, str):
            item = {'name': item}
        check(isinstance(item, dict), f'manifest.{what} 不合法')
        name = item.get('name') or item.get('type')
        check(isinstance(name, str) and NAME_RE.match(name), f'manifest.{what} 名称不合法')
        params = item.get('params', {})
        check(isinstance(params, dict) and len(params) <= 30 and
              all(isinstance(k, str) and isinstance(v, str) and len(v) <= 500
                  for k, v in params.items()), f'manifest.{what}.params 不合法')
        desc = item.get('desc', '')
        check(isinstance(desc, str) and len(desc) <= 1000, f'manifest.{what}.desc 不合法')
        out.append({'name': name, 'params': params, 'desc': desc})
    check(len({x['name'] for x in out}) == len(out), f'manifest.{what} 有重名')
    return out


def validate_manifest(m, actions):
    """Normalize/validate an optional manifest; derive one when absent."""
    if m is None:
        return default_manifest(actions)
    check(isinstance(m, dict) and set(m) <= {'actions', 'events', 'permissions'},
          'manifest 不合法')
    perms = m.get('permissions', {})
    check(isinstance(perms, dict) and len(perms) <= 20 and
          all(isinstance(k, str) and len(k) < 60 and
              isinstance(v, (bool, str)) and len(str(v)) <= 200
              for k, v in perms.items()), 'manifest.permissions 不合法')
    return {'actions': _decl_list(m.get('actions', []), 'actions'),
            'events': _decl_list(m.get('events', []), 'events'),
            'permissions': perms}


ALL_ACTIONS = ['add', 'update', 'remove', 'upsert', 'bulk_upsert']
defaults = dict(name='', brief='', icon='◇', theme='#176b56',
                fields=['名称', '备注'], html='',
                actions=['add', 'update', 'remove', 'upsert', 'bulk_upsert'],
                manifest=None)


def version(s, p):
    spec = {k: p.get(k, s.get(k, v)) for k, v in defaults.items()}
    check(isinstance(spec['name'], str) and 0 < len(spec['name'].strip()) <= 80, '请填写名称')
    f = spec['fields']
    check(isinstance(f, list) and 1 <= len(f) <= 20 and
          all(isinstance(k, str) and 0 < len(k) < 60 for k in f) and
          len(set(f)) == len(f), '字段不合法')
    check(all(isinstance(spec[k], str) for k in ('html', 'icon', 'brief', 'theme'))
          and len(spec['html']) < 500000)
    check(isinstance(spec['actions'], list) and set(spec['actions']) <= set(defaults['actions']))
    if s['kind'] == 'static':
        spec['actions'] = []
    spec['manifest'] = validate_manifest(spec['manifest'], spec['actions'])
    s.update(spec)
    s['history'].append(dict(copy.deepcopy(spec), at=int(time.time())))
    s['version'] = len(s['history'])


def check_data(s, d):
    check(isinstance(d, dict) and d and set(d) <= set(s['fields']) and
          all(isinstance(x, str) and len(x) <= 16000 for x in d.values()),
          '数据与字段不匹配')


def rows(s, op, p):
    check(op in s['actions'] and s['kind'] == 'app', '操作未授权')
    if op != 'add':
        r = next((r for r in s['rows'] if r['key'] == p.get('key')), None)
        check(r, '记录不存在')
        if op == 'remove':
            s['rows'].remove(r)
            return
    else:
        r = dict(key=uid(), data={})
        s['rows'].insert(0, r)
    check_data(s, p['data'])
    r['data'].update(p['data'])
    r['at'] = int(time.time())


def upsert_allowed(s):
    """'upsert'/'bulk_upsert' declared, or legacy add+update spaces."""
    return s['kind'] == 'app' and (
        'upsert' in s['actions'] or 'bulk_upsert' in s['actions']
        or {'add', 'update'} <= set(s['actions']))


def upsert_one(s, key_field, data):
    check_data(s, data)
    kv = data.get(key_field)
    check(isinstance(kv, str) and kv != '', f'缺少键字段 {key_field}')
    r = next((r for r in s['rows'] if r['data'].get(key_field) == kv), None)
    if r is None:
        r = dict(key=uid(), data={})
        s['rows'].insert(0, r)
        action = 'created'
    else:
        action = 'updated'
    r['data'].update(data)
    r['at'] = int(time.time())
    return action, copy.deepcopy(r)


def upsert_op(s, op, p):
    check(upsert_allowed(s), '操作未授权')
    key_field = p.get('key_field')
    check(key_field in s['fields'], 'key_field 必须是已声明字段')
    if op == 'upsert':
        action, row = upsert_one(s, key_field, p.get('data'))
        return {'action': action, 'key': row['key'], 'row': row}
    batch = p.get('rows')
    check(isinstance(batch, list) and len(batch) <= 1000,
          'rows 必须是数组且单批不超过 1000 条')
    out = {'created': 0, 'updated': 0, 'failed': 0, 'errors': []}
    for i, data in enumerate(batch):
        try:
            action, _ = upsert_one(s, key_field, data)
            out[action] += 1
        except (ValueError, TypeError, KeyError) as e:
            out['failed'] += 1
            out['errors'].append({'index': i, 'error': str(e)[:200]})
    return out


def snapshot(s):
    return {k: s[k] for k in (*defaults, 'kind', 'version') if k != 'brief'}


# ------------------------------------------------------- scoped agent tokens
# Records live in <home>/agent_tokens.json (0600), hashes only, never plain
# text. Management ops are local-call only; server.py blocks them over HTTP.
TOKEN_FILE = ROOT / 'agent_tokens.json'
SCOPABLE_OPS = {'list', 'get', 'add', 'update', 'remove', 'upsert',
                'bulk_upsert', 'emit', 'events', 'claim', 'complete_event',
                'fail_event', 'pin', 'schedule', 'unschedule', 'request',
                'queue', 'answer', 'analyze'}


def _tokens():
    try:
        data = json.loads(TOKEN_FILE.read_text())
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_tokens(records):
    TOKEN_FILE.write_text(json.dumps(records, ensure_ascii=False))
    TOKEN_FILE.chmod(0o600)


def token_op(op, p):
    records = _tokens()
    if op == 'list_agent_tokens':
        return [{k: r[k] for k in ('name', 'spaces', 'ops', 'created_at')}
                for r in records]
    if op == 'revoke_agent_token':
        kept = [r for r in records if r['name'] != p.get('name')]
        check(len(kept) < len(records), '找不到该 token')
        _save_tokens(kept)
        return {'revoked': p['name']}
    # create_agent_token
    name, spaces, ops = p.get('name'), p.get('spaces'), p.get('ops')
    check(isinstance(name, str) and 0 < len(name) <= 60, 'name 不合法')
    check(all(r['name'] != name for r in records), '同名 token 已存在，先 revoke')
    check(isinstance(spaces, list) and spaces and
          all(isinstance(x, str) and x for x in spaces), 'spaces 不合法')
    check(isinstance(ops, list) and ops and set(ops) <= SCOPABLE_OPS,
          'ops 不合法')
    token = 'osp_' + secrets.token_urlsafe(32)
    rec = {'name': name,
           'hash': hashlib.sha256(token.encode()).hexdigest(),
           'spaces': list(dict.fromkeys(spaces)),
           'ops': list(dict.fromkeys(ops)),
           'created_at': int(time.time())}
    records.append(rec)
    _save_tokens(records)
    return {'name': name, 'token': token, 'spaces': rec['spaces'],
            'ops': rec['ops']}


def verify_scoped_token(token):
    """Return the token record (without hash use) or None."""
    if not token:
        return None
    digest = hashlib.sha256(token.encode()).hexdigest()
    for r in _tokens():
        if hmac.compare_digest(digest, r.get('hash', '')):
            return r
    return None


def event_space(event_id):
    """Space id an event task belongs to, or None (for scoped auth)."""
    with closing(db()) as c:
        r = c.execute('select doc from events where id=?', (event_id,)).fetchone()
    return json.loads(r[0])['space'] if r else None


# ------------------------------------------------------------------- builds
def build(c, op, p):
    if op == 'queue':
        return [json.loads(x[0]) for x in c.execute('select doc from builds order by rowid desc')]
    if op == 'request':
        target = p.get('target')
        check(isinstance(p['brief'], str) and 0 < len(p['brief']) < 12000)
        q = dict(id=uid(), brief=p['brief'], target=target,
                 base=load(c, target)['version'] if target else 0,
                 status='queued', dialog=[], needs=p.get('needs', []))
    else:
        r = c.execute('select doc from builds where id=?', (p['id'],)).fetchone()
        check(r)
        q = json.loads(r[0])
        check(q['status'] != 'done')
        if op == 'ask':
            check(q['status'] == 'queued')
            q['status'] = 'waiting'
            q['dialog'].append({'question': p['question']})
        if op == 'answer':
            check(q['status'] == 'waiting')
            q['status'] = 'queued'
            q['dialog'][-1]['answer'] = p['answer']
        if op == 'complete':
            check(q['status'] == 'queued' and 'refresh' in q['needs'])
            s = load(c, q['target'])
            check(s['version'] == q['base'])
            check(isinstance(p['records'], list) and len(p['records']) <= 100)
            for d in p['records']:
                rows(s, 'add', {'data': d})
            save(c, s)
            q['status'] = 'done'
        if op == 'finish':
            check(q['status'] == 'queued')
            spec = {**p['spec'], 'brief': q['brief']}
            target = q['target']
            if target:
                check(load(c, target)['version'] == q['base'], '版本已改变，请重新审阅')
                spec['id'] = target
            s = act(c, 'edit' if target else 'create', spec)
            q.update(status='done', target=s['id'])
    c.execute('insert or replace into builds values(?,?)', (q['id'], json.dumps(q)))
    return s if op in ('finish', 'complete') else q


# ------------------------------------------------------------------- events
def _json_size(v, limit=65536):
    try:
        return len(json.dumps(v, ensure_ascii=False).encode())
    except (TypeError, ValueError):
        raise ValueError('内容不是合法 JSON')


def save_event(c, t):
    c.execute('insert or replace into events values(?,?)',
              (t['id'], json.dumps(t, ensure_ascii=False)))


def load_event(c, i):
    r = c.execute('select doc from events where id=?', (i,)).fetchone()
    check(r, '找不到任务')
    return json.loads(r[0])


def event_op(c, op, p):
    if op == 'emit':
        s = load(c, p['id'])
        declared = {e['name'] for e in s['manifest']['events']}
        check(p.get('type') in declared, '事件类型未在 manifest 中声明')
        payload = p.get('payload', {})
        check(isinstance(payload, dict) and _json_size(payload) <= 65536,
              'payload 必须是对象且不超过 64KB')
        t = dict(id=uid(), space=s['id'], type=p['type'], payload=payload,
                 status='pending', result=None, created_at=int(time.time()))
        save_event(c, t)
        return t
    if op == 'events':
        out = [json.loads(x[0]) for x in
               c.execute('select doc from events order by rowid desc')]
        if p.get('status'):
            check(p['status'] in ('pending', 'running', 'done', 'failed'))
            out = [t for t in out if t['status'] == p['status']]
        if p.get('space'):
            out = [t for t in out if t['space'] == p['space']]
        return out[:int(p.get('limit', 200))]
    t = load_event(c, p['id'])
    if op == 'claim':
        check(t['status'] == 'pending', '任务已被领取或已结束')
        t['status'] = 'running'
        t['claimed_at'] = int(time.time())
    elif op == 'complete_event':
        check(t['status'] == 'running', '请先 claim 领取任务')
        result = p.get('result')
        check(_json_size(result) <= 65536, 'result 不超过 64KB')
        if p.get('record') is not None:  # optionally write a record back
            s = load(c, t['space'])
            rows(s, 'add', {'data': p['record']})
            save(c, s)
        t.update(status='done', result=result, finished_at=int(time.time()))
    elif op == 'fail_event':
        check(t['status'] in ('pending', 'running'), '任务已结束')
        err = p.get('error', '')
        check(isinstance(err, str) and len(err) <= 2000)
        t.update(status='failed', result={'error': err}, finished_at=int(time.time()))
    save_event(c, t)
    return t


# ---------------------------------------------------------------------- act
def act(c, op, p):
    if op in ('create_agent_token', 'list_agent_tokens', 'revoke_agent_token'):
        return token_op(op, p)
    if op in ('upsert', 'bulk_upsert'):
        s = load(c, p['id'])
        result = upsert_op(s, op, p)
        save(c, s)
        return result
    if op in ('request', 'queue', 'ask', 'answer', 'finish', 'complete'):
        return build(c, op, p)
    if op in ('emit', 'events', 'claim', 'complete_event', 'fail_event'):
        return event_op(c, op, p)
    if op == 'tick':
        now = int(p.get('now', time.time()))
        count = 0
        for (doc,) in c.execute('select doc from spaces').fetchall():
            s = load(c, json.loads(doc)['id'])
            for j in s['jobs']:
                if j['next'] > now:
                    continue
                j['next'] = now + 60 * j['minutes']
                count += 1
                try:
                    if j.get('instruction'):
                        pending = any(q['status'] != 'done' and q['target'] == s['id']
                                      and q['brief'] == j['instruction']
                                      for q in build(c, 'queue', {}))
                        if not pending:
                            build(c, 'request', dict(target=s['id'],
                                                     brief=j['instruction'],
                                                     needs=['refresh']))
                    else:
                        rows(s, 'add', dict(data=j['data']))
                    status = 'ok'
                except ValueError as e:
                    status = str(e)
                s['runs'] = [dict(at=now, status=status)] + s['runs'][:49]
                save(c, s)
        return {'ran': count}
    if op == 'view':
        for (doc,) in c.execute('select doc from spaces'):
            sh = json.loads(doc).get('share')
            if sh and secrets.compare_digest(sh['token'], p['token']):
                return sh
        raise ValueError('副本不存在')
    if op == 'list':
        return [{k: s[k] for k in ('id', 'name', 'kind', 'icon', 'pin', 'version',
                                   'theme', 'manifest')}
                for (v,) in c.execute('select doc from spaces order by rowid desc')
                for s in [load(c, json.loads(v)['id'])]]
    if op == 'create':
        check(p['kind'] in ('app', 'static'))
        s = dict(id=uid(), kind=p['kind'], rows=[], history=[],
                 pin=bool(p.get('pin')), share=None, jobs=[], runs=[])
        version(s, p)
    else:
        s = load(c, p['id'])
        if op == 'get':
            return s
        if op == 'edit':
            version(s, p)
        elif op == 'rollback':
            n = int(p['version'])
            check(1 <= n <= s['version'])
            version(s, s['history'][n - 1])
        elif op == 'note':
            s['analysis'] = p['answer']
        elif op == 'schedule':
            m = int(p['minutes'])
            check(1 <= m <= 525600)
            j = dict(minutes=m, next=int(time.time()) + m * 60, key=uid())
            if p.get('instruction'):
                j['instruction'] = p['instruction']
            else:
                rows(copy.deepcopy(s), 'add', p)
                j['data'] = p['data']
            s['jobs'].append(j)
        elif op == 'unschedule':
            s['jobs'] = [j for j in s['jobs'] if j['key'] != p['key']]
        elif op == 'publish':
            check(not s['share'], '已经发布')
            s['share'] = dict(snapshot(s), token=uid() + uid(),
                              rows=copy.deepcopy(s['rows']))
        elif op == 'sync':
            check(s['share'])
            s['share'].update(snapshot(s))
        elif op == 'revoke':
            s['share'] = None
        elif op == 'delete':
            check(p.get('confirm') == s['name'], '需输入完整空间名')
            c.execute("delete from builds where json_extract(doc,'$.target')=?", (s['id'],))
            c.execute("delete from events where json_extract(doc,'$.space')=?", (s['id'],))
            c.execute('delete from spaces where id=?', (s['id'],))
            return {'deleted': True}
        elif op == 'pin':
            s['pin'] = not s['pin']
        elif op in defaults['actions']:
            rows(s, op, p)
        else:
            raise ValueError('未知操作')
    save(c, s)
    return s


if __name__ == '__main__':
    print(json.dumps(call(sys.argv[1], json.load(sys.stdin)), ensure_ascii=False))
