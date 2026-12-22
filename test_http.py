import unittest,tempfile,subprocess,os,sys,time,json,urllib.request as u
from pathlib import Path
class Web(unittest.TestCase):
 def test_private(self):
  with tempfile.TemporaryDirectory() as d:
   p=subprocess.Popen([sys.executable,'server.py'],env=dict(os.environ,SPACES_HOME=d,PORT='19874'))
   try:
    time.sleep(.7);url='http://127.0.0.1:19874/api/list'
    with self.assertRaises(u.HTTPError) as e:u.urlopen(url,b'{}')
    self.assertEqual(e.exception.code,403);e.exception.close();key=Path(d,'key').read_text();self.assertEqual(json.load(u.urlopen(u.Request(url,b'{}',{'Authorization':'Bearer '+key}))),[])
   finally:p.terminate();p.wait()
