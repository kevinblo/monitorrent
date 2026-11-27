from builtins import str
from builtins import object
import falcon
from monitorrent.plugin_managers import TrackersManager
from monitorrent.plugins.trackers import WithCredentialsMixin


# noinspection PyUnusedLocal
class TrackerCollection(object):
    def __init__(self, tracker_manager):
        """
        :type tracker_manager: TrackersManager
        """
        self.tracker_manager = tracker_manager

    def on_get(self, req, resp):
        resp.json = [{'name': name, 'form': tracker.credentials_form if hasattr(tracker, 'credentials_form') else None}
                     for name, tracker in list(self.tracker_manager.trackers.items())]


# noinspection PyUnusedLocal
class Tracker(object):
    def __init__(self, tracker_manager):
        """
        :type tracker_manager: TrackersManager
        """
        self.tracker_manager = tracker_manager

    def on_get(self, req, resp, tracker):
        try:
            tracker_plugin = self.tracker_manager.get_tracker(tracker)
            can_check = hasattr(tracker_plugin, 'verify')
            if hasattr(tracker_plugin, 'get_credentials'):
                settings = tracker_plugin.get_credentials()
            else:
                settings = {}
            if not settings:
                settings = {}
            result = {
                'can_check': can_check,
                'cloudflare': hasattr(type(tracker_plugin), 'cloudflare_challenge_url'),
                'cloudflare_cookie': hasattr(type(tracker_plugin), 'validate_cloudflare_credentials') and
                                     hasattr(type(tracker_plugin), 'save_cloudflare_credentials'),
                'session_cookie': getattr(type(tracker_plugin), 'session_cookie', None)
                                  if hasattr(type(tracker_plugin), 'import_session_cookie') else None,
                'settings': settings
            }
        except KeyError as e:
            raise falcon.HTTPNotFound(title='Tracker plugin \'{0}\' not found'.format(tracker), description=str(e))
        resp.json = result

    def on_put(self, req, resp, tracker):
        settings = req.json
        try:
            updated = self.tracker_manager.set_settings(tracker, settings)
        except KeyError as e:
            raise falcon.HTTPNotFound(title='Tracker plugin \'{0}\' not found'.format(tracker), description=str(e))
        if not updated:
            raise falcon.HTTPBadRequest(title='NotSettable', description='Tracker plugin \'{0}\' doesn\'t support settings'
                                        .format(tracker))
        resp.status = falcon.HTTP_NO_CONTENT


# noinspection PyUnusedLocal
class TrackerCheck(object):
    def __init__(self, tracker_manager):
        """
        :type tracker_manager: TrackersManager
        """
        self.tracker_manager = tracker_manager

    def on_get(self, req, resp, tracker):
        try:
            resp.json = {'status': True if self.tracker_manager.check_connection(tracker) else False}
        except KeyError as e:
            raise falcon.HTTPNotFound(title='Tracker plugin \'{0}\' not found'.format(tracker), description=str(e))
        resp.status = falcon.HTTP_OK


# noinspection PyUnusedLocal
class TrackerSessionCookie(object):
    """Import a login cookie copied from the user's browser, for trackers whose login form needs a captcha."""
    def __init__(self, tracker_manager):
        """
        :type tracker_manager: TrackersManager
        """
        self.tracker_manager = tracker_manager

    def on_post(self, req, resp, tracker):
        try:
            plugin = self.tracker_manager.get_tracker(tracker)
        except KeyError as e:
            raise falcon.HTTPNotFound(title='Tracker plugin \'{0}\' not found'.format(tracker), description=str(e))

        import_cookie = getattr(plugin, 'import_session_cookie', None)
        if not import_cookie:
            raise falcon.HTTPBadRequest(title='NotSupported',
                                        description='Tracker plugin \'{0}\' does not support session cookies'
                                        .format(tracker))
        body = req.json
        if not isinstance(body, dict) or not isinstance(body.get('cookie'), str):
            raise falcon.HTTPBadRequest(title='Invalid session cookie', description='JSON object with cookie is required')

        plugin.init(self.tracker_manager.settings_manager.tracker_settings)
        ok, error = import_cookie(body['cookie'])
        if not ok:
            raise falcon.HTTPBadRequest(title='Session cookie rejected', description=error)
        resp.json = {'status': 'ok'}
