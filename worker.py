"""Open the local owner dashboard, or list pending build IDs."""
import json
import os
import shutil
import subprocess
import sys
from spaces import ROOT, call

if __name__ == '__main__':
    if sys.argv[1:] == ['pending']:
        print(json.dumps([q['id'] for q in call('queue', {}) if q['status'] == 'queued']))
    elif sys.argv[1:] == ['open']:
        exe = next((shutil.which(name) for name in ('chromium','chromium-browser','google-chrome') if shutil.which(name)), None)
        if not exe or not (ROOT/'key').is_file():
            sys.exit('请先安装 Chromium 并启动 server.py')
        port = int(os.getenv('PORT','18473'))
        page = (ROOT/'open.html').resolve()
        page.write_text('<!doctype html><meta name="referrer" content="no-referrer"><script>location.replace("http://127.0.0.1:'+str(port)+'/#key='+(ROOT/'key').read_text()+'")</script>')
        page.chmod(0o600)
        subprocess.Popen([exe, '--no-first-run', '--user-data-dir='+str((ROOT/'browser').resolve()), '--app='+page.as_uri()], start_new_session=True)
    else:
        sys.exit('python3 worker.py open | pending')
