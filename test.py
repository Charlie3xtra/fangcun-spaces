import unittest,tempfile,os,subprocess,json,sys
from pathlib import Path
class Test(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
 def call(self,op,**p):
  r=subprocess.run([sys.executable,'spaces.py',op],input=json.dumps(p),text=True,capture_output=True,env=dict(os.environ,OPENSPACE_HOME=self.t.name));self.assertEqual(r.returncode,0,r.stderr);return json.loads(r.stdout)
 def test_app(self):
  i=self.call('create',name='清单',kind='app',brief='记录服务')['id']; self.call('add',id=i,data={'名称':'A'}); self.assertEqual(self.call('get',id=i)['rows'][0]['data']['名称'],'A')
 def test_version(self):
  i=self.call('create',kind='app',name='A',brief='b')['id'];self.call('add',id=i,data={'名称':'one'}); self.call('edit',id=i,name='B');r=self.call('rollback',id=i,version=1);self.assertEqual((r['name'],len(r['rows']),r['version']),('A',1,3))
 def test_copy(self):
  i=self.call('create',kind='app',name='A')['id'];t=self.call('publish',id=i)['share']['token'];self.call('add',id=i,data={'名称':'private'});self.call('edit',id=i,name='B');self.assertEqual(self.call('view',token=t)['name'],'A');self.call('sync',id=i);s=self.call('view',token=t);self.assertEqual((s['name'],s['rows']),('B',[]));self.call('delete',id=i,confirm='B');self.assertEqual(self.call('list'),[])
 def test_queue(self):
  i=self.call('request',brief='做一个清单')['id'];self.call('ask',id=i,question='什么字段');q=self.call('answer',id=i,answer='名字');self.assertEqual(q['status'],'queued');s=self.call('finish',id=i,spec={'name':'清单','kind':'app','fields':['名字']});self.assertEqual(s['brief'],'做一个清单')
 def test_schedule(self):
  i=self.call('create',name='日报',kind='app')['id'];self.call('schedule',id=i,minutes=60,data={'名称':'复盘'});self.call('tick',now=2200000000);self.call('tick',now=2200000001);self.assertEqual(len(self.call('get',id=i)['rows']),1)
 def test_refresh(self):
  i=self.call('create',kind='app',name='A')['id'];q=self.call('request',brief='更新',target=i,needs=['refresh']);r=self.call('complete',id=q['id'],records=[{'名称':'新闻'}]);self.assertEqual(r['version'],1);self.assertEqual(r['rows'][0]['data']['名称'],'新闻');self.assertEqual(self.call('queue')[0]['status'],'done')

 def fail(self,op,**p):
  r=subprocess.run([sys.executable,'spaces.py',op],input=json.dumps(p),text=True,capture_output=True,env=dict(os.environ,OPENSPACE_HOME=self.t.name));self.assertNotEqual(r.returncode,0)
 def test_manifest_and_events(self):
  mf={'actions':[{'name':'add','params':{'名称':'string'},'desc':'添加'}],'events':[{'name':'process_photo','params':{'file':'string'},'desc':'识别'}],'permissions':{'agent_events':True}}
  i=self.call('create',kind='app',name='单词',fields=['单词'],manifest=mf)['id']
  self.assertEqual(self.call('get',id=i)['manifest']['events'][0]['name'],'process_photo')
  self.assertEqual(self.call('list')[0]['manifest']['permissions'],{'agent_events':True})
  self.fail('emit',id=i,type='undeclared',payload={})
  self.fail('emit',id=i,type='process_photo',payload={'x':'y'*70000})
  ev=self.call('emit',id=i,type='process_photo',payload={'file':'a.jpg'})
  self.assertEqual((ev['status'],ev['space']),('pending',i))
  self.assertEqual([e['id'] for e in self.call('events',status='pending')],[ev['id']])
  self.assertEqual(self.call('claim',id=ev['id'])['status'],'running')
  self.fail('claim',id=ev['id'])
  done=self.call('complete_event',id=ev['id'],result={'words':['cat']},record={'单词':'cat'})
  self.assertEqual(done['status'],'done');self.assertEqual(self.call('get',id=i)['rows'][0]['data']['单词'],'cat')
  ev2=self.call('emit',id=i,type='process_photo',payload={})
  self.assertEqual(self.call('fail_event',id=ev2['id'],error='无法识别')['status'],'failed')
 def test_manifest_invalid(self):
  self.fail('create',kind='app',name='X',manifest={'events':[{'name':'Bad Name'}]})
  self.fail('create',kind='app',name='X',manifest={'bogus':[]})
 def test_upsert_bulk(self):
  i=self.call('create',kind='app',name='收藏',fields=['aweme_id','标题'])['id']
  r=self.call('upsert',id=i,key_field='aweme_id',data={'aweme_id':'1','标题':'A'})
  self.assertEqual(r['action'],'created');k=r['key']
  r=self.call('upsert',id=i,key_field='aweme_id',data={'aweme_id':'1','标题':'B'})
  self.assertEqual((r['action'],r['key'],r['row']['data']['标题']),('updated',k,'B'))
  b=self.call('bulk_upsert',id=i,key_field='aweme_id',rows=[{'aweme_id':'1','标题':'C'},{'aweme_id':'2','标题':'D'},{'标题':'no-key'},{'aweme_id':'3','标题':123}])
  self.assertEqual((b['created'],b['updated'],b['failed']), (1,1,2))
  self.assertEqual([e['index'] for e in b['errors']],[2,3])
  self.assertEqual(len(self.call('get',id=i)['rows']),2)
  self.fail('upsert',id=i,key_field='不存在',data={'aweme_id':'9'})
  self.fail('bulk_upsert',id=i,key_field='aweme_id',rows=[{'aweme_id':str(n)} for n in range(1001)])
 def test_upsert_unauthorized_and_legacy(self):
  # legacy actions add+update auto-allow upsert
  i=self.call('create',kind='app',name='旧',fields=['k','v'],actions=['add','update','remove'])['id']
  self.assertEqual(self.call('upsert',id=i,key_field='k',data={'k':'1','v':'x'})['action'],'created')
  # add-only space rejects upsert
  j=self.call('create',kind='app',name='只读加',fields=['k'],actions=['add'])['id']
  self.fail('upsert',id=j,key_field='k',data={'k':'1'})
  self.fail('bulk_upsert',id=j,key_field='k',rows=[{'k':'1'}])
 def test_scoped_token_records(self):
  i=self.call('create',kind='app',name='A')['id']
  t=self.call('create_agent_token',name='小豆',spaces=[i],ops=['get','upsert'])
  self.assertTrue(t['token'].startswith('osp_'))
  listed=self.call('list_agent_tokens')
  self.assertEqual(listed[0]['name'],'小豆');self.assertNotIn('hash',listed[0]);self.assertNotIn('token',listed[0])
  raw=Path(self.t.name,'agent_tokens.json').read_text()
  self.assertNotIn(t['token'],raw)
  self.fail('create_agent_token',name='小豆',spaces=[i],ops=['get'])
  self.fail('create_agent_token',name='x',spaces=[i],ops=['delete'])
  self.assertEqual(self.call('revoke_agent_token',name='小豆'),{'revoked':'小豆'})
  self.assertEqual(self.call('list_agent_tokens'),[])
 def test_legacy_env_fallback(self):
  r=subprocess.run([sys.executable,'spaces.py','list'],input='{}',text=True,capture_output=True,env=dict(os.environ,SPACES_HOME=self.t.name));self.assertEqual(json.loads(r.stdout),[])
