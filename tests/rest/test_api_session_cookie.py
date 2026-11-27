import json

import falcon
from mock import Mock

from monitorrent.plugins.trackers import TrackerSettings
from monitorrent.rest.trackers import TrackerSessionCookie
from tests import RestTestBase


class FakePlugin(object):
    tracker_settings = None

    def __init__(self, result=(True, None)):
        self.result = result
        self.imported = None

    def init(self, tracker_settings):
        self.tracker_settings = tracker_settings

    def import_session_cookie(self, value):
        self.imported = value
        return self.result


class FakeTrackerManager(object):
    def __init__(self, plugins):
        self.plugins = plugins
        self.settings_manager = Mock()
        self.settings_manager.tracker_settings = TrackerSettings(10, None)

    def get_tracker(self, tracker):
        return self.plugins[tracker]


class TrackerSessionCookieTest(RestTestBase):
    def _post(self, plugins, body, tracker='tracker.org'):
        self.api.add_route('/api/trackers/{tracker}/session-cookie', TrackerSessionCookie(FakeTrackerManager(plugins)))
        return self.simulate_request('/api/trackers/{0}/session-cookie'.format(tracker), method='POST',
                                     body=json.dumps(body), decode='utf-8')

    def test_import(self):
        plugin = FakePlugin()
        body = self._post({'tracker.org': plugin}, {'cookie': 'value'})
        self.assertEqual(self.srmock.status, falcon.HTTP_OK)
        self.assertEqual(json.loads(body), {'status': 'ok'})
        self.assertEqual(plugin.imported, 'value')
        self.assertIsNotNone(plugin.tracker_settings)

    def test_rejected(self):
        body = self._post({'tracker.org': FakePlugin((False, 'expired'))}, {'cookie': 'value'})
        self.assertEqual(self.srmock.status, falcon.HTTP_BAD_REQUEST)
        self.assertEqual(json.loads(body)['description'], 'expired')

    def test_invalid_body(self):
        self._post({'tracker.org': FakePlugin()}, {'cookie': 5})
        self.assertEqual(self.srmock.status, falcon.HTTP_BAD_REQUEST)

    def test_not_supported(self):
        self._post({'tracker.org': object()}, {'cookie': 'value'})
        self.assertEqual(self.srmock.status, falcon.HTTP_BAD_REQUEST)

    def test_unknown_tracker(self):
        self._post({}, {'cookie': 'value'}, tracker='unknown.org')
        self.assertEqual(self.srmock.status, falcon.HTTP_NOT_FOUND)
