"""OpenSpace helper: open the dashboard (login page), or list pending work."""
import json
import shutil
import subprocess
import sys

from spaces import call, env

if __name__ == '__main__':
    if sys.argv[1:] == ['pending']:
        print(json.dumps([q['id'] for q in call('queue', {}) if q['status'] == 'queued']))
    elif sys.argv[1:] == ['events']:
        print(json.dumps([t['id'] for t in call('events', {'status': 'pending'})]))
    elif sys.argv[1:] == ['open']:
        # Login replaced the old local-key launcher: just open the page and
        # let the user sign in with their password.
        port = env('OPENSPACE_PORT', 'PORT', default='18473')
        url = f'http://127.0.0.1:{port}/'
        exe = next((shutil.which(name) for name in
                    ('chromium', 'chromium-browser', 'google-chrome', 'xdg-open')
                    if shutil.which(name)), None)
        if not exe:
            sys.exit(f'请手动打开 {url} 并登录')
        subprocess.Popen([exe, url], start_new_session=True)
    else:
        sys.exit('python3 worker.py open | pending | events')
