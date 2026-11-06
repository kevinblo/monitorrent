from builtins import object
import json

import falcon
from mock import Mock

from monitorrent.plugins.trackers import LoginResult, TrackerSettings
from monitorrent.rest.cloudflare import TrackerCloudflareSession, TrackerCloudflareSessionById, \
    TrackerCloudflareFrame, TrackerCloudflareInput, TrackerCloudflareCookie
from tests import RestTestBase


class FakeSession(object):
    def __init__(self, session_id='session-1'):
        self.session_id = session_id
        self.stopped = False
        self.joined = False
        self.pushed = []
        self._frame = b'jpeg-data'
        self.push_result = True

    def snapshot(self):
        return {'session_id': self.session_id, 'status': 'pending', 'error': None,
                'width': 1024, 'height': 768, 'has_frame': True}

    def frame(self):
        return self._frame

    def push(self, command):
        self.pushed.append(command)
        return self.push_result

    def stop(self):
        self.stopped = True

    def join(self, timeout=None):
        self.joined = True


class FakeCloudflareManager(object):
    def __init__(self):
        self.session = FakeSession()
        self.started = None

    def start(self, tracker, url, allowed_hosts=None, proxy=None, on_solved=None):
        self.started = {
            'tracker': tracker,
            'url': url,
            'allowed_hosts': allowed_hosts,
            'proxy': proxy,
            'on_solved': on_solved,
        }
        return self.session

    def get(self, tracker, session_id):
        if session_id == self.session.session_id:
            return self.session
        return None


class FakePlugin(object):
    cloudflare_challenge_url = 'https://tracker.org/login.php'
    cloudflare_allowed_hosts = ('tracker.org', 'challenges.cloudflare.com')
    tracker_settings = None

    def __init__(self):
        self.saved = None
        self.validated = None
        self.validate_result = (True, None)
        self.login_result = LoginResult.Ok
        self.login_called = False

    def init(self, tracker_settings):
        self.tracker_settings = tracker_settings

    def login(self):
        self.login_called = True
        return self.login_result

    def validate_cloudflare_credentials(self, headers, cookies):
        self.validated = (headers, cookies)
        return self.validate_result

    def save_cloudflare_credentials(self, headers, cookies):
        self.saved = (headers, cookies)


class FakeTrackerManager(object):
    def __init__(self, plugin):
        self.plugin = plugin
        self.settings_manager = Mock()
        self.settings_manager.tracker_settings = TrackerSettings(10, {'https': 'http://proxy.local:3128'})

    def get_tracker(self, tracker):
        if tracker == 'tracker.org':
            return self.plugin
        raise KeyError(tracker)


class TrackerCloudflareSessionTest(RestTestBase):
    def setUp(self, disable_auth=True):
        super(TrackerCloudflareSessionTest, self).setUp(disable_auth)
        self.plugin = FakePlugin()
        self.tracker_manager = FakeTrackerManager(self.plugin)
        self.cloudflare_manager = FakeCloudflareManager()

    def test_start_session(self):
        resource = TrackerCloudflareSession(self.tracker_manager, self.cloudflare_manager)
        self.api.add_route('/api/trackers/{tracker}/cloudflare', resource)

        body = self.simulate_request('/api/trackers/tracker.org/cloudflare', method='POST', decode='utf-8')

        self.assertEqual(self.srmock.status, falcon.HTTP_CREATED)
        self.assertEqual(json.loads(body)['session_id'], 'session-1')
        self.assertEqual(self.cloudflare_manager.started['url'], FakePlugin.cloudflare_challenge_url)
        self.assertEqual(self.cloudflare_manager.started['allowed_hosts'], FakePlugin.cloudflare_allowed_hosts)
        self.assertEqual(self.cloudflare_manager.started['proxy'], {'server': 'http://proxy.local:3128'})

    def test_start_should_save_credentials_when_solved(self):
        resource = TrackerCloudflareSession(self.tracker_manager, self.cloudflare_manager)
        self.api.add_route('/api/trackers/{tracker}/cloudflare', resource)
        self.simulate_request('/api/trackers/tracker.org/cloudflare', method='POST')

        self.cloudflare_manager.started['on_solved']({'User-Agent': 'UA'}, {'cf_clearance': 'cf'})

        self.assertEqual(self.plugin.saved, ({'User-Agent': 'UA'}, {'cf_clearance': 'cf'}))
        self.assertEqual(self.plugin.validated, ({'User-Agent': 'UA'}, {'cf_clearance': 'cf'}))

    def test_start_should_not_save_rejected_credentials(self):
        resource = TrackerCloudflareSession(self.tracker_manager, self.cloudflare_manager)
        self.api.add_route('/api/trackers/{tracker}/cloudflare', resource)
        self.simulate_request('/api/trackers/tracker.org/cloudflare', method='POST')
        self.plugin.validate_result = (False, 'still challenged')

        with self.assertRaises(Exception) as ctx:
            self.cloudflare_manager.started['on_solved']({'User-Agent': 'UA'}, {'cf_clearance': 'cf'})

        self.assertEqual(str(ctx.exception), 'still challenged')
        self.assertIsNone(self.plugin.saved)

    def test_start_unknown_tracker(self):
        resource = TrackerCloudflareSession(self.tracker_manager, self.cloudflare_manager)
        self.api.add_route('/api/trackers/{tracker}/cloudflare', resource)

        self.simulate_request('/api/trackers/unknown.org/cloudflare', method='POST')

        self.assertEqual(self.srmock.status, falcon.HTTP_NOT_FOUND)

    def test_start_unsupported_tracker(self):
        self.plugin.cloudflare_challenge_url = None
        resource = TrackerCloudflareSession(self.tracker_manager, self.cloudflare_manager)
        self.api.add_route('/api/trackers/{tracker}/cloudflare', resource)

        self.simulate_request('/api/trackers/tracker.org/cloudflare', method='POST')

        self.assertEqual(self.srmock.status, falcon.HTTP_BAD_REQUEST)


class TrackerCloudflareCookieTest(RestTestBase):
    def setUp(self, disable_auth=True):
        super(TrackerCloudflareCookieTest, self).setUp(disable_auth)
        self.plugin = FakePlugin()
        self.tracker_manager = FakeTrackerManager(self.plugin)
        resource = TrackerCloudflareCookie(self.tracker_manager)
        self.api.add_route('/api/trackers/{tracker}/cloudflare-cookie', resource)

    def test_save_cookie(self):
        body = self.simulate_request('/api/trackers/tracker.org/cloudflare-cookie', method='POST', body=json.dumps({
            'cf_clearance': 'cf_clearance=clearance-value',
            'cf_bm': '__cf_bm=bm-value',
            'user_agent': 'Monitorrent test agent',
            'accept_language': 'en-US',
        }), decode='utf-8')

        self.assertEqual(self.srmock.status, falcon.HTTP_OK)
        self.assertTrue(json.loads(body)['login_ok'])
        self.assertTrue(self.plugin.login_called)
        self.assertEqual(self.plugin.validated, (
            {'User-Agent': 'Monitorrent test agent', 'Accept-Language': 'en-US'},
            {'cf_clearance': 'clearance-value', '__cf_bm': 'bm-value'},
        ))
        self.assertEqual(self.plugin.saved, self.plugin.validated)

    def test_cookie_saved_but_login_failed(self):
        self.plugin.login_result = LoginResult.CloudflareChallenge

        body = self.simulate_request('/api/trackers/tracker.org/cloudflare-cookie', method='POST', body=json.dumps({
            'cf_clearance': 'clearance-value',
            'user_agent': 'Monitorrent test agent',
        }), decode='utf-8')

        self.assertEqual(self.srmock.status, falcon.HTTP_OK)
        self.assertFalse(json.loads(body)['login_ok'])
        self.assertEqual(json.loads(body)['login'], 'Tracker answers with a Cloudflare anti-bot check, '
                                                   'automatic access is blocked')
        self.assertIsNotNone(self.plugin.saved)

    def test_rejected_cookie(self):
        self.plugin.validate_result = (False, 'Cloudflare still returns the anti-bot check.')

        self.simulate_request('/api/trackers/tracker.org/cloudflare-cookie', method='POST', body=json.dumps({
            'cf_clearance': 'clearance-value',
            'user_agent': 'Monitorrent test agent',
        }))

        self.assertEqual(self.srmock.status, falcon.HTTP_BAD_REQUEST)
        self.assertIsNone(self.plugin.saved)

    def test_missing_cf_clearance(self):
        self.simulate_request('/api/trackers/tracker.org/cloudflare-cookie', method='POST', body=json.dumps({
            'user_agent': 'Monitorrent test agent',
        }))

        self.assertEqual(self.srmock.status, falcon.HTTP_BAD_REQUEST)
        self.assertIsNone(self.plugin.validated)

    def test_missing_user_agent(self):
        self.simulate_request('/api/trackers/tracker.org/cloudflare-cookie', method='POST', body=json.dumps({
            'cf_clearance': 'clearance-value',
        }))

        self.assertEqual(self.srmock.status, falcon.HTTP_BAD_REQUEST)
        self.assertIsNone(self.plugin.validated)


class TrackerCloudflareSessionByIdTest(RestTestBase):
    def setUp(self, disable_auth=True):
        super(TrackerCloudflareSessionByIdTest, self).setUp(disable_auth)
        self.cloudflare_manager = FakeCloudflareManager()
        self.session_resource = TrackerCloudflareSessionById(self.cloudflare_manager)
        self.frame_resource = TrackerCloudflareFrame(self.cloudflare_manager)
        self.input_resource = TrackerCloudflareInput(self.cloudflare_manager)
        self.api.add_route('/api/trackers/{tracker}/cloudflare/{session_id}', self.session_resource)
        self.api.add_route('/api/trackers/{tracker}/cloudflare/{session_id}/frame', self.frame_resource)
        self.api.add_route('/api/trackers/{tracker}/cloudflare/{session_id}/input', self.input_resource)

    def test_get_status(self):
        body = self.simulate_request('/api/trackers/tracker.org/cloudflare/session-1', decode='utf-8')

        self.assertEqual(self.srmock.status, falcon.HTTP_OK)
        self.assertEqual(json.loads(body)['status'], 'pending')

    def test_get_unknown_status(self):
        self.simulate_request('/api/trackers/tracker.org/cloudflare/unknown')

        self.assertEqual(self.srmock.status, falcon.HTTP_NOT_FOUND)

    def test_get_frame(self):
        body = self.simulate_request('/api/trackers/tracker.org/cloudflare/session-1/frame')

        self.assertEqual(self.srmock.status, falcon.HTTP_OK)
        self.assertEqual(self.srmock.headers_dict['Content-Type'], 'image/jpeg')
        self.assertEqual(body[0], b'jpeg-data')

    def test_post_input(self):
        self.simulate_request('/api/trackers/tracker.org/cloudflare/session-1/input', method='POST',
                              body=json.dumps({'type': 'click', 'x': 10, 'y': 20}))

        self.assertEqual(self.srmock.status, falcon.HTTP_NO_CONTENT)
        self.assertEqual(self.cloudflare_manager.session.pushed, [{'type': 'click', 'x': 10.0, 'y': 20.0}])

    def test_post_invalid_input(self):
        self.simulate_request('/api/trackers/tracker.org/cloudflare/session-1/input', method='POST',
                              body=json.dumps({'type': 'unknown'}))

        self.assertEqual(self.srmock.status, falcon.HTTP_BAD_REQUEST)

    def test_delete_session(self):
        self.simulate_request('/api/trackers/tracker.org/cloudflare/session-1', method='DELETE')

        self.assertEqual(self.srmock.status, falcon.HTTP_NO_CONTENT)
        self.assertTrue(self.cloudflare_manager.session.stopped)
        self.assertTrue(self.cloudflare_manager.session.joined)
