from spaces import call,BASE,check,os,urllib,json,time,snapshot,env,validate_manifest
import re,subprocess

def verify(spec):
 validate_manifest(spec.get('manifest'),spec.get('actions',[]))
 html=spec.get('html','');check(isinstance(html,str) and len(html)<500000)
 check(not re.search(r'https?://|\b(?:eval|fetch|importScripts|WebSocket|XMLHttpRequest)\s*\(|<iframe|<object|<embed|<base|http-equiv|\b(?:location|window.open)\b',html,re.I),'需要人工审核')
 for script in re.findall(r'<script[^>]*>(.*?)</script\s*>',html,re.S|re.I):
  check(subprocess.run(['/usr/bin/node','--check'],input=script,text=True,timeout=8,capture_output=True).returncode==0,'脚本语法不正确')

def generate(q):
 data={'request':q}
 if q['target']:data['current']=snapshot(call('get',{'id':q['target']}))
 req=urllib.request.Request('https://api.deepseek.com/chat/completions',json.dumps(dict(model=env('OPENSPACE_MODEL','SPACES_MODEL'),messages=[dict(role='system',content=(BASE/'BUILDER.md').read_text()),dict(role='user',content=json.dumps(data,ensure_ascii=False))],response_format={'type':'json_object'},max_tokens=6500)).encode(),{'Content-Type':'application/json','Authorization':'Bearer '+os.environ['DEEPSEEK_API_KEY']})
 with urllib.request.urlopen(req,timeout=120) as r:out=json.loads(json.load(r)['choices'][0]['message']['content'])
 i=q['id']
 if out.get('question'):return call('ask',dict(id=i,question=str(out['question'])[:500]))
 if 'refresh' in q['needs']:return call('complete',dict(id=i,records=out['records']))
 spec=out['spec'];verify(spec);return call('finish',dict(id=i,spec=spec))

def loop():
 if not (os.getenv('DEEPSEEK_API_KEY') and env('OPENSPACE_MODEL','SPACES_MODEL')) or env('OPENSPACE_AUTOBUILD','SPACES_AUTOBUILD')!='1':return
 while True:
  for q in reversed(call('queue',{})):
   if q['status']!='queued' or set(q['needs'])-{'refresh'}:continue
   try:generate(q)
   except Exception:
    try:call('ask',dict(id=q['id'],question='构建未通过，原空间未改变。请检查模型配置与需求，或交给 Hermes 人工处理。'))
    except ValueError:pass
   break
  time.sleep(12)
