import unittest,tempfile,os,subprocess,json,sys
from pathlib import Path
class Test(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup)
 def call(self,op,**p):
  r=subprocess.run([sys.executable,'spaces.py',op],input=json.dumps(p),text=True,capture_output=True,env=dict(os.environ,SPACES_HOME=self.t.name));self.assertEqual(r.returncode,0,r.stderr);return json.loads(r.stdout)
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
