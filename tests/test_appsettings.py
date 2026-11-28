import os, sqlite3, tempfile, threading, unittest
from contextlib import contextmanager
from flask import Flask


class FakeCore:
    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()

    @contextmanager
    def db(self, write=False):
        with self.lock:
            conn = sqlite3.connect(self.path)
            conn.row_factory = sqlite3.Row
            try:
                yield conn
                if write:
                    conn.commit()
            finally:
                conn.close()


class AppSettingsTest(unittest.TestCase):
    def setUp(self):
        import appsettings
        self.m = appsettings
        self.tmp = tempfile.mkdtemp()
        self.core = FakeCore(os.path.join(self.tmp, 't.sqlite'))
        self.app = Flask(__name__)
        self.store = appsettings.install(self.app, self.core)
        self.client = self.app.test_client()
        os.environ.pop('PORTAL_PORT', None)

    def test_defaults(self):
        self.assertEqual(self.store.get('portal.mode'), 'public')
        self.assertFalse(self.store.get('schedule.enabled'))

    def test_env_default_and_override(self):
        os.environ['PORTAL_PORT'] = '9099'
        self.assertEqual(self.store.get('portal.port'), 9099)
        self.store.set_many({'portal.port': 9100}, 'admin')
        self.assertEqual(self.store.get('portal.port'), 9100)
        self.store.reset(['portal.port'], 'admin')
        self.assertEqual(self.store.get('portal.port'), 9099)
        os.environ.pop('PORTAL_PORT')

    def test_validation(self):
        for k, v in [('portal.mode', 'x'), ('portal.port', 80), ('schedule.enabled', 'maybe'), ('nope', 1), ('portal.live_refresh', True)]:
            with self.assertRaises(ValueError):
                self.store.set_many({k: v}, 'admin')

    def test_atomic_invalid_batch(self):
        with self.assertRaises(ValueError):
            self.store.set_many({'portal.mode': 'password', 'portal.port': 1}, 'admin')
        self.assertEqual(self.store.get('portal.mode'), 'public')

    def test_audit(self):
        self.store.set_many({'portal.mode': 'password'}, 'admin')
        self.store.set_many({'portal.mode': 'password'}, 'admin')
        rows = self.store.audit()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['key'], 'portal.mode')

    def test_api_and_no_secret_leak(self):
        os.environ['SECRET_KEY'] = 'topsecret-value-123456789012345'
        os.environ['TELEGRAM_ADMIN_IDS'] = '1,2'
        r = self.client.get('/api/admin/settings')
        body = r.get_data(as_text=True)
        self.assertNotIn('topsecret', body)
        env = {e['name']: e for e in r.get_json()['env']}
        self.assertTrue(env['SECRET_KEY']['set'])
        self.assertNotIn('value', env['SECRET_KEY'])
        self.assertEqual(env['TELEGRAM_ADMIN_IDS']['count'], 2)
        r = self.client.post('/api/admin/settings', json={'values': {'portal.mode': 'admin_only'}})
        self.assertEqual(r.status_code, 200)
        r = self.client.post('/api/admin/settings', json={'values': {'portal.mode': 'bad'}})
        self.assertEqual(r.status_code, 400)
        self.assertEqual(len(self.client.get('/api/admin/audit').get_json()), 1)


if __name__ == '__main__':
    unittest.main()
