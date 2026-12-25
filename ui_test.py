import tempfile,subprocess,os,sys,time,shutil
from pathlib import Path
with tempfile.TemporaryDirectory() as d:
 d=Path(d); env=dict(os.environ,OPENSPACE_HOME=str(d/'data'),PORT='19477',OPENSPACE_PASSWORD='ui-test-password');
 for f in ['server.py','spaces.py','seed.py','builder.py']:shutil.copy(f,d)
 subprocess.run([sys.executable,'seed.py'],cwd=d,env=env,check=True)
 p=subprocess.Popen([sys.executable,'server.py'],cwd=d,env=env)
 try:
  time.sleep(.6);t=Path('index.html').read_text().replace('start();setInterval(async()=>', '''(async()=>{try{await fetch('/api/login',{method:'POST',body:JSON.stringify({password:'ui-test-password'})});await start();let id=lib.find(x=>x.kind==='app').id;await start(id);row();if(!dlg.open)throw Error('no form');dlg.close();await mutate('add',{data:{'服务名称':'test-entry'}});if(!document.querySelector('#rows').innerText.includes('test-entry'))throw Error('row');await start(lib.find(x=>x.kind==='static').id);if(!$('iframe'))throw Error('no frame');document.title='TEST-PASS'}catch(e){document.title='ERROR '+e.message}})();setInterval(async()=>''');(d/'index.html').write_text(t.replace('start();setInterval',"fetch('/api/login',{method:'POST',body:JSON.stringify({password:'ui-test-password'})}).then(()=>start());setInterval"));r=subprocess.run(['chromium','--user-data-dir='+str(d/'browser'),'--headless','--disable-gpu','--no-first-run','--virtual-time-budget=6000','--dump-dom','http://127.0.0.1:19477/'],capture_output=True,text=True,timeout=30);print(r.stdout.partition('<title>')[2].partition('</title>')[0][:100]);assert '<title>TEST-PASS</title>' in r.stdout,r.stderr[-360:]
 finally:p.terminate();p.wait()
