from builtins import object
import unittest

from monitorrent.cloudflare import CloudflareChallengeManager, CloudflareChallengeSession, normalize_proxy


class FakeSession(object):
    def __init__(self, session_id, url, **kwargs):
        self.session_id = session_id
        self.url = url
        self.kwargs = kwargs
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def join(self, timeout=None):
        pass

    def snapshot(self):
        return {'session_id': self.session_id}

    def frame(self):
        return None


class CloudflareChallengeManagerTest(unittest.TestCase):
    def test_start_and_get(self):
        manager = CloudflareChallengeManager(session_factory=FakeSession)
        session = manager.start('tracker.org', 'https://tracker.org/login')

        self.assertTrue(session.started)
        self.assertIs(manager.get('tracker.org', session.session_id), session)
        self.assertIsNone(manager.get('tracker.org', 'unknown'))
        self.assertIsNone(manager.get('other.org', session.session_id))

    def test_start_replaces_previous_session(self):
        manager = CloudflareChallengeManager(session_factory=FakeSession)
        first = manager.start('tracker.org', 'https://tracker.org/login')
        second = manager.start('tracker.org', 'https://tracker.org/login')

        self.assertIsNot(first, second)
        self.assertTrue(first.stopped)
        self.assertIs(manager.get('tracker.org', second.session_id), second)
        self.assertIsNone(manager.get('tracker.org', first.session_id))

    def test_session_limit(self):
        manager = CloudflareChallengeManager(session_factory=FakeSession, max_sessions=1)
        manager.start('one.org', 'https://one.org/login')

        with self.assertRaises(RuntimeError):
            manager.start('two.org', 'https://two.org/login')

    def test_stop_stops_all_sessions(self):
        manager = CloudflareChallengeManager(session_factory=FakeSession)
        first = manager.start('one.org', 'https://one.org/login')
        second = manager.start('two.org', 'https://two.org/login')

        manager.stop()

        self.assertTrue(first.stopped)
        self.assertTrue(second.stopped)


class CloudflareSessionTest(unittest.TestCase):
    def test_allowed_hosts_include_subdomains(self):
        session = CloudflareChallengeSession('id', 'https://rutracker.org/forum/login.php',
                                             allowed_hosts=['rutracker.org', 'challenges.cloudflare.com'])
        self.assertTrue(session._is_allowed_url('https://rutracker.org/forum/index.php'))
        self.assertTrue(session._is_allowed_url('https://challenges.cloudflare.com/turnstile'))
        self.assertFalse(session._is_allowed_url('https://example.com/'))

    def test_push_rejects_input_after_terminal_status(self):
        session = CloudflareChallengeSession('id', 'https://rutracker.org/forum/login.php')
        self.assertTrue(session.push({'type': 'click', 'x': 1, 'y': 1}))
        session.status = 'solved'
        self.assertFalse(session.push({'type': 'click', 'x': 1, 'y': 1}))


class ProxyTest(unittest.TestCase):
    def test_normalize_proxy(self):
        self.assertEqual(normalize_proxy({'https': 'http://proxy.local:3128'}),
                         {'server': 'http://proxy.local:3128'})
        self.assertEqual(normalize_proxy({'http': 'http://user:pass@proxy.local:8080'}),
                         {'server': 'http://proxy.local:8080', 'username': 'user', 'password': 'pass'})
        self.assertIsNone(normalize_proxy(None))
        self.assertIsNone(normalize_proxy({}))
