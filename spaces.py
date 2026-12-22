import json,os,sys,sqlite3,secrets,time,copy,threading,urllib.request
from pathlib import Path
from contextlib import closing
BASE=Path(__file__).resolve().parent
ROOT=Path(os.getenv('SPACES_HOME',BASE/'private'))
os.umask(0o077);ROOT.mkdir(exist_ok=True,parents=True)
def uid():return secrets.token_urlsafe(16)
def check(ok,msg='参数不正确'):
 if not ok:raise ValueError(msg)
def db():
 c=sqlite3.connect(ROOT/'library.db',timeout=10);c.execute('pragma secure_delete=ON');c.execute('create table if not exists spaces(id text primary key,doc text)');return c
def save(c,s):c.execute('insert or replace into spaces values(?,?)',(s['id'],json.dumps(s,ensure_ascii=False)))
def load(c,i):
 r=c.execute('select doc from spaces where id=?',(i,)).fetchone();check(r,'找不到空间');return json.loads(r[0])
def call(op,p):
 with closing(db()) as c,c:
  c.execute('begin immediate');return act(c,op,p)
defaults=dict(name='',brief='',icon='◇',theme='#176b56',fields=['名称','备注'],html='',actions=['add','update','remove'])
def version(s,p):
 spec={k:p.get(k,s.get(k,v)) for k,v in defaults.items()}
 check(isinstance(spec['name'],str) and 0<len(spec['name'].strip())<=80,'请填写名称')
 f=spec['fields'];check(isinstance(f,list) and 1<=len(f)<=20 and all(isinstance(k,str) and 0<len(k)<60 for k in f) and len(set(f))==len(f),'字段不合法')
 check(all(isinstance(spec[k],str) for k in ('html','icon','brief','theme')) and len(spec['html'])<500000)
 check(isinstance(spec['actions'],list) and set(spec['actions'])<=set(defaults['actions']))
 if s['kind']=='static':spec['actions']=[]
 s.update(spec);s['history'].append(dict(spec,at=int(time.time())));s['version']=len(s['history'])
def rows(s,op,p):
 check(op in s['actions'] and s['kind']=='app','操作未授权')
 if op!='add':
  r=next((r for r in s['rows'] if r['key']==p.get('key')),None);check(r,'记录不存在')
  if op=='remove':s['rows'].remove(r);return
 else:r=dict(key=uid(),data={});s['rows'].insert(0,r)
 d=p['data'];check(isinstance(d,dict) and d and set(d)<=set(s['fields']) and all(isinstance(x,str) and len(x)<=16000 for x in d.values()),'数据与字段不匹配');r['data'].update(d);r['at']=int(time.time())
def snapshot(s):return {k:s[k] for k in (*defaults,'kind','version') if k!='brief'}
def build(c,op,p):
 if op=='queue':return [json.loads(x[0]) for x in c.execute('select doc from builds order by rowid desc')]
 if op=='request':
  target=p.get('target'); check(isinstance(p['brief'],str) and 0<len(p['brief'])<12000)
  q=dict(id=uid(),brief=p['brief'],target=target,base=load(c,target)['version'] if target else 0,status='queued',dialog=[],needs=p.get('needs',[]))
 else:
  r=c.execute('select doc from builds where id=?',(p['id'],)).fetchone();check(r);q=json.loads(r[0]);check(q['status']!='done')
  if op=='ask':check(q['status']=='queued');q['status']='waiting';q['dialog'].append({'question':p['question']})
  if op=='answer':check(q['status']=='waiting');q['status']='queued';q['dialog'][-1]['answer']=p['answer']
  if op=='complete':
   check(q['status']=='queued' and 'refresh' in q['needs']);s=load(c,q['target']);check(s['version']==q['base']);check(isinstance(p['records'],list) and len(p['records'])<=100)
   for d in p['records']:rows(s,'add',{'data':d})
   save(c,s);q['status']='done'
  if op=='finish':
   check(q['status']=='queued');spec={**p['spec'],'brief':q['brief']};target=q['target']
   if target:check(load(c,target)['version']==q['base'],'版本已改变，请重新审阅');spec['id']=target
   s=act(c,'edit' if target else 'create',spec);q.update(status='done',target=s['id'])
 c.execute('insert or replace into builds values(?,?)',(q['id'],json.dumps(q)));return s if op in ('finish','complete') else q
def act(c,op,p):
 c.execute('create table if not exists builds(id text primary key,doc text)')
 if op in ('request','queue','ask','answer','finish','complete'):return build(c,op,p)
 if op=='tick':
  now=int(p.get('now',time.time()));count=0
  for (doc,) in c.execute('select doc from spaces').fetchall():
   s=json.loads(doc)
   for j in s['jobs']:
    if j['next']>now:continue
    j['next']=now+60*j['minutes'];count+=1
    try:
     if j.get('instruction'):
      pending=any(q['status']!='done' and q['target']==s['id'] and q['brief']==j['instruction'] for q in build(c,'queue',{}))
      if not pending:build(c,'request',dict(target=s['id'],brief=j['instruction'],needs=['refresh']))
     else:rows(s,'add',dict(data=j['data']))
     status='ok'
    except ValueError as e:status=str(e)
    s['runs']=[dict(at=now,status=status)]+s['runs'][:49];save(c,s)
  return {'ran':count}
 if op=='view':
  for (doc,) in c.execute('select doc from spaces'):
   sh=json.loads(doc)['share']
   if sh and secrets.compare_digest(sh['token'],p['token']):return sh
  raise ValueError('副本不存在')
 if op=='list':return [{k:s[k] for k in ('id','name','kind','icon','pin','version','theme')} for (v,) in c.execute('select doc from spaces order by rowid desc') for s in [json.loads(v)]]
 if op=='create':
  check(p['kind'] in ('app','static'));s=dict(id=uid(),kind=p['kind'],rows=[],history=[],pin=bool(p.get('pin')),share=None,jobs=[],runs=[]);version(s,p)
 else:
  s=load(c,p['id'])
  if op=='get':return s
  if op=='edit':version(s,p)
  elif op=='rollback':
   n=int(p['version']);check(1<=n<=s['version']);version(s,s['history'][n-1])
  elif op=='note':s['analysis']=p['answer']
  elif op=='schedule':
   m=int(p['minutes']);check(1<=m<=525600);j=dict(minutes=m,next=int(time.time())+m*60,key=uid())
   if p.get('instruction'):j['instruction']=p['instruction']
   else:rows(copy.deepcopy(s),'add',p);j['data']=p['data']
   s['jobs'].append(j)
  elif op=='unschedule':s['jobs']=[j for j in s['jobs'] if j['key']!=p['key']]
  elif op=='publish':
   check(not s['share'],'已经发布');s['share']=dict(snapshot(s),token=uid(),rows=copy.deepcopy(s['rows']))
  elif op=='sync':check(s['share']);s['share'].update(snapshot(s))
  elif op=='revoke':s['share']=None
  elif op=='delete':
   check(p.get('confirm')==s['name'],'需输入完整空间名');c.execute("delete from builds where json_extract(doc,'$.target')=?",(s['id'],));c.execute('delete from spaces where id=?',(s['id'],));return {'deleted':True}
  elif op=='pin':s['pin']=not s['pin']
  elif op in defaults['actions']:rows(s,op,p)
  else:raise ValueError('未知操作')
 save(c,s);return s
if __name__=='__main__':print(json.dumps(call(sys.argv[1],json.load(sys.stdin)),ensure_ascii=False))