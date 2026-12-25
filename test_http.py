import unittest, tempfile, subprocess, os, sys, time, json, urllib.request as u
from pathlib import Path


def post(url, body, headers=None):
    req = u.Request(url, json.dumps(body).encode(), headers or {})
    with u.urlopen(req) as r:
        return r.status, r.headers, json.load(r)


class Web(unittest.TestCase):
    def test_login_and_agent_token(self):
        with tempfile.TemporaryDirectory() as d:
            p = subprocess.Popen([sys.executable, 'server.py'],
                                 env=dict(os.environ, OPENSPACE_HOME=d, PORT='19874'))
            try:
                time.sleep(.7)
                base = 'http://127.0.0.1:19874'
                # unauthenticated is rejected
                with self.assertRaises(u.HTTPError) as e:
                    u.urlopen(base + '/api/list', b'{}')
                self.assertEqual(e.exception.code, 403)
                e.exception.close()
                # first-run setup creates a session cookie; password hashed
                _, headers, _ = post(base + '/api/setup', {'password': 'test-password'})
                cookie = headers['Set-Cookie']
                self.assertIn('HttpOnly', cookie)
                self.assertIn('SameSite=Lax', cookie)
                self.assertNotIn('test-password', Path(d, 'password.json').read_text())
                _, _, data = post(base + '/api/list', {},
                                  {'Cookie': cookie.split(';')[0]})
                self.assertEqual(data, [])
                # setup is one-time; wrong password rejected
                with self.assertRaises(u.HTTPError):
                    post(base + '/api/setup', {'password': 'another-password'})
                with self.assertRaises(u.HTTPError) as e:
                    post(base + '/api/login', {'password': 'wrong-password'})
                self.assertEqual(e.exception.code, 403)
                e.exception.close()
                # correct login works
                _, headers, _ = post(base + '/api/login', {'password': 'test-password'})
                self.assertIn('openspace_session=', headers['Set-Cookie'])
                # agent token (auto-generated) also authorizes /api
                token = Path(d, 'agent_token').read_text().strip()
                _, _, data = post(base + '/api/list', {},
                                  {'Authorization': 'Bearer ' + token})
                self.assertEqual(data, [])
                # foreign Host is rejected (strict localhost by default)
                with self.assertRaises(u.HTTPError) as e:
                    post(base + '/api/list', {},
                         {'Authorization': 'Bearer ' + token, 'Host': 'evil.example'})
                self.assertEqual(e.exception.code, 403)
                e.exception.close()
            finally:
                p.terminate(); p.wait()

    def test_scoped_token(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, OPENSPACE_HOME=d, OPENSPACE_PORT='19877',
                       OPENSPACE_PASSWORD='scoped-password')
            # create two spaces + scoped token via local call before serving
            def local(op, **p):
                r = subprocess.run([sys.executable, 'spaces.py', op],
                                   input=json.dumps(p), text=True,
                                   capture_output=True, env=env)
                assert r.returncode == 0, r.stderr
                return json.loads(r.stdout)
            a = local('create', kind='app', name='抖音收藏',
                      fields=['aweme_id', '标题'],
                      manifest={'events': [{'name': 'sync_douyin'}]})['id']
            b = local('create', kind='app', name='别的空间')['id']
            tok = local('create_agent_token', name='小豆', spaces=[a],
                        ops=['get', 'add', 'update', 'upsert', 'bulk_upsert',
                             'events', 'claim', 'complete_event'])['token']
            ev = local('emit', id=a, type='sync_douyin', payload={})
            p = subprocess.Popen([sys.executable, 'server.py'], env=env)
            try:
                time.sleep(.7)
                base = 'http://127.0.0.1:19877'
                h = {'Authorization': 'Bearer ' + tok}
                # can read + bulk_upsert target space
                _, _, data = post(base + '/api/get', {'id': a}, h)
                self.assertEqual(data['name'], '抖音收藏')
                _, _, data = post(base + '/api/bulk_upsert',
                                  {'id': a, 'key_field': 'aweme_id',
                                   'rows': [{'aweme_id': '1', '标题': 'x'}]}, h)
                self.assertEqual(data['created'], 1)
                # events filtered to allowed space; claim+complete works
                _, _, data = post(base + '/api/events', {}, h)
                self.assertEqual([e['id'] for e in data], [ev['id']])
                post(base + '/api/claim', {'id': ev['id']}, h)
                _, _, data = post(base + '/api/complete_event',
                                  {'id': ev['id'], 'result': {'ok': True}}, h)
                self.assertEqual(data['status'], 'done')
                # cannot touch other space / delete / create / edit / list
                for op, body in [('get', {'id': b}), ('add', {'id': b, 'data': {'名称': 'x'}}),
                                 ('delete', {'id': a, 'confirm': '抖音收藏'}),
                                 ('create', {'kind': 'app', 'name': 'x'}),
                                 ('edit', {'id': a, 'name': 'y'}),
                                 ('list', {}),
                                 ('create_agent_token', {'name': 'z', 'spaces': [a], 'ops': ['get']})]:
                    with self.assertRaises(u.HTTPError) as e:
                        post(base + '/api/' + op, body, h)
                    self.assertEqual(e.exception.code, 403, op)
                    e.exception.close()
            finally:
                p.terminate(); p.wait()

    def test_env_password_and_allowed_hosts(self):
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, OPENSPACE_HOME=d, OPENSPACE_PORT='19875',
                       OPENSPACE_PASSWORD='env-password',
                       OPENSPACE_ALLOWED_HOSTS='spaces.example.com')
            p = subprocess.Popen([sys.executable, 'server.py'], env=env)
            try:
                time.sleep(.7)
                base = 'http://127.0.0.1:19875'
                # env password was hashed on first start; login via proxy host
                _, headers, _ = post(base + '/api/login', {'password': 'env-password'},
                                     {'Host': 'spaces.example.com',
                                      'Origin': 'https://spaces.example.com',
                                      'X-Forwarded-Proto': 'https'})
                self.assertIn('Secure', headers['Set-Cookie'])
                self.assertNotIn('env-password', Path(d, 'password.json').read_text())
            finally:
                p.terminate(); p.wait()

    def test_pwa_assets_and_change_password(self):
        import urllib.request as u
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, OPENSPACE_HOME=d, OPENSPACE_PORT='19876',
                       OPENSPACE_PASSWORD='first-password')
            p = subprocess.Popen([sys.executable, 'server.py'], env=env)
            try:
                time.sleep(.7)
                base = 'http://127.0.0.1:19876'
                # PWA assets load without login, with right types
                for path, ctype in [('/manifest.webmanifest', 'manifest'),
                                    ('/sw.js', 'javascript'),
                                    ('/icon.svg', 'svg'), ('/icon-192.png', 'png')]:
                    with u.urlopen(base + path) as r:
                        self.assertEqual(r.status, 200)
                        self.assertIn(ctype, r.headers['Content-Type'])
                        body = r.read()
                    if path.endswith('webmanifest'):
                        m = json.loads(body)
                        self.assertEqual(m['name'], 'OpenSpace')
                        self.assertEqual(m['display'], 'standalone')
                    if path == '/sw.js':
                        self.assertIn(b'/api/', body)  # API excluded from cache
                # shell references manifest + tab bar
                with u.urlopen(base + '/') as r:
                    shell = r.read().decode()
                self.assertIn('manifest.webmanifest', shell)
                self.assertIn('tabbar', shell)
                # change password: wrong old rejected, right old works
                _, headers, _ = post(base + '/api/login',
                                     {'password': 'first-password'})
                cookie = headers['Set-Cookie'].split(';')[0]
                with self.assertRaises(u.HTTPError) as e:
                    post(base + '/api/change_password',
                         {'old': 'wrong-password', 'new': 'second-password'},
                         {'Cookie': cookie})
                self.assertEqual(e.exception.code, 403)
                e.exception.close()
                _, headers, _ = post(base + '/api/change_password',
                                     {'old': 'first-password',
                                      'new': 'second-password'},
                                     {'Cookie': cookie})
                new_cookie = headers['Set-Cookie'].split(';')[0]
                _, _, data = post(base + '/api/list', {}, {'Cookie': new_cookie})
                self.assertEqual(data, [])
                with self.assertRaises(u.HTTPError):
                    post(base + '/api/login', {'password': 'first-password'})
                post(base + '/api/login', {'password': 'second-password'})
            finally:
                p.terminate(); p.wait()
