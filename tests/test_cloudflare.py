from builtins import object
import unittest

from mock import Mock

from monitorrent.cloudflare import CloudflareChallengeManager, CloudflareChallengeSession, normalize_proxy


class FakeSession(object):
    def __init__(self, session_id, url, **kwargs):
        self.session_id = session_id
        self.url = url
        self.kwargs = kwargs
        self.started = False
        self.stopped = False
        self.finished = False

    def start(self):
        self.started = True

    def stop(self):
        self.stopped = True

    def join(self, timeout=None):
        if not self.started:
            raise RuntimeError('cannot join thread before it is started')

    def is_finished(self):
        return self.finished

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

    def test_finished_sessions_do_not_count_against_limit(self):
        manager = CloudflareChallengeManager(session_factory=FakeSession, max_sessions=1)
        first = manager.start('one.org', 'https://one.org/login')
        first.finished = True

        second = manager.start('two.org', 'https://two.org/login')

        self.assertIs(manager.get('two.org', second.session_id), second)
        self.assertIsNone(manager.get('one.org', first.session_id))

    def test_registered_session_is_already_started(self):
        # a concurrent start() joins the registered session; it must be a started thread by then
        manager = CloudflareChallengeManager(session_factory=FakeSession)
        first = manager.start('tracker.org', 'https://tracker.org/login')

        self.assertTrue(first.started)
        manager.start('tracker.org', 'https://tracker.org/login')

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

    def test_click_is_forwarded_as_mouse_events(self):
        session = CloudflareChallengeSession('id', 'https://rutracker.org/forum/login.php')
        page = Mock()

        session._execute_command(page, {'type': 'click', 'x': 10, 'y': 20})

        page.mouse.move.assert_called_once_with(10.0, 20.0, steps=10)
        page.mouse.down.assert_called_once_with()
        page.mouse.up.assert_called_once_with()
        page.wait_for_timeout.assert_called_once_with(50)

    def test_click_is_clamped_to_viewport(self):
        session = CloudflareChallengeSession('id', 'https://rutracker.org/forum/login.php')
        page = Mock()

        session._execute_command(page, {'type': 'click', 'x': -100, 'y': 10000})

        page.mouse.move.assert_called_once_with(0.0, float(session.height - 1), steps=10)
        page.mouse.down.assert_called_once_with()
        page.mouse.up.assert_called_once_with()

    def test_space_is_pressed_not_typed(self):
        session = CloudflareChallengeSession('id', 'https://rutracker.org/forum/login.php')
        page = Mock()

        session._execute_command(page, {'type': 'key', 'key': ' '})

        page.keyboard.press.assert_called_once_with('Space')
        page.keyboard.type.assert_not_called()


class ChallengePageTest(unittest.TestCase):
    def _page(self, title, content):
        page = Mock()
        page.title.return_value = title
        page.content.return_value = content
        return page

    def test_interstitial_is_challenge(self):
        session = CloudflareChallengeSession('id', 'https://tracker.org/login')
        page = self._page('Just a moment...', '<html></html>')

        self.assertTrue(session._is_challenge_page(page))

    def test_page_with_injected_cloudflare_script_is_not_challenge(self):
        session = CloudflareChallengeSession('id', 'https://tracker.org/login')
        page = self._page('Tracker', '<script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js"></script>')

        self.assertFalse(session._is_challenge_page(page))


class ProxyTest(unittest.TestCase):
    def test_normalize_proxy(self):
        self.assertEqual(normalize_proxy({'https': 'http://proxy.local:3128'}),
                         {'server': 'http://proxy.local:3128'})
        self.assertEqual(normalize_proxy({'http': 'http://user:pass@proxy.local:8080'}),
                         {'server': 'http://proxy.local:8080', 'username': 'user', 'password': 'pass'})
        self.assertIsNone(normalize_proxy(None))
        self.assertIsNone(normalize_proxy({}))
