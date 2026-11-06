from builtins import object
import falcon

from monitorrent.cloudflare import normalize_proxy
from monitorrent.plugins.trackers import LoginResult


class TrackerCloudflareSession(object):
    def __init__(self, tracker_manager, cloudflare_manager):
        """
        :type tracker_manager: monitorrent.plugin_managers.TrackersManager
        :type cloudflare_manager: monitorrent.cloudflare.CloudflareChallengeManager
        """
        self.tracker_manager = tracker_manager
        self.cloudflare_manager = cloudflare_manager

    def on_post(self, req, resp, tracker):
        try:
            plugin = self.tracker_manager.get_tracker(tracker)
        except KeyError as e:
            raise falcon.HTTPNotFound(title='Tracker plugin \'{0}\' not found'.format(tracker), description=str(e))

        challenge_url = getattr(plugin, 'cloudflare_challenge_url', None)
        save_credentials = getattr(plugin, 'save_cloudflare_credentials', None)
        if not challenge_url or not save_credentials:
            raise falcon.HTTPBadRequest(title='NotSupported',
                                        description='Tracker plugin \'{0}\' does not support Cloudflare check'
                                        .format(tracker))

        plugin.init(self.tracker_manager.settings_manager.tracker_settings)
        proxy = normalize_proxy(plugin.tracker_settings.proxies) if plugin.tracker_settings else None

        validate_credentials = getattr(plugin, 'validate_cloudflare_credentials', None)

        def on_solved(headers, cookies):
            # cf_clearance in the browser does not mean plain requests will pass: check them the same
            # way as an imported cookie, otherwise the window reports success and the next check fails
            if validate_credentials:
                valid, error = validate_credentials(headers, cookies)
                if not valid:
                    raise Exception(error)
            save_credentials(headers, cookies)

        try:
            session = self.cloudflare_manager.start(
                tracker,
                challenge_url,
                allowed_hosts=getattr(plugin, 'cloudflare_allowed_hosts', None),
                proxy=proxy,
                on_solved=on_solved,
            )
        except RuntimeError as e:
            raise falcon.HTTPServiceUnavailable(title='Cloudflare session limit', description=str(e))

        resp.status = falcon.HTTP_CREATED
        resp.json = session.snapshot()


class TrackerCloudflareSessionById(object):
    def __init__(self, cloudflare_manager):
        """
        :type cloudflare_manager: monitorrent.cloudflare.CloudflareChallengeManager
        """
        self.cloudflare_manager = cloudflare_manager

    def _get_session(self, tracker, session_id):
        session = self.cloudflare_manager.get(tracker, session_id)
        if session is None:
            raise falcon.HTTPNotFound(title='Cloudflare session not found',
                                       description='No active Cloudflare session {0} for {1}'
                                       .format(session_id, tracker))
        return session

    def on_get(self, req, resp, tracker, session_id):
        session = self._get_session(tracker, session_id)
        resp.json = session.snapshot()

    def on_delete(self, req, resp, tracker, session_id):
        session = self._get_session(tracker, session_id)
        session.stop()
        session.join(timeout=5)
        resp.status = falcon.HTTP_NO_CONTENT


class TrackerCloudflareFrame(object):
    def __init__(self, cloudflare_manager):
        """
        :type cloudflare_manager: monitorrent.cloudflare.CloudflareChallengeManager
        """
        self.cloudflare_manager = cloudflare_manager

    def on_get(self, req, resp, tracker, session_id):
        session = self.cloudflare_manager.get(tracker, session_id)
        if session is None:
            raise falcon.HTTPNotFound(title='Cloudflare session not found')
        frame = session.frame()
        if frame is None:
            raise falcon.HTTPNotFound(title='Cloudflare frame is not ready')
        resp.content_type = 'image/jpeg'
        resp.set_header('Cache-Control', 'no-store')
        resp.data = frame


class TrackerCloudflareCookie(object):
    def __init__(self, tracker_manager):
        """
        :type tracker_manager: monitorrent.plugin_managers.TrackersManager
        """
        self.tracker_manager = tracker_manager

    def on_post(self, req, resp, tracker):
        try:
            plugin = self.tracker_manager.get_tracker(tracker)
        except KeyError as e:
            raise falcon.HTTPNotFound(title='Tracker plugin \'{0}\' not found'.format(tracker), description=str(e))

        validate_credentials = getattr(plugin, 'validate_cloudflare_credentials', None)
        save_credentials = getattr(plugin, 'save_cloudflare_credentials', None)
        if not validate_credentials or not save_credentials:
            raise falcon.HTTPBadRequest(title='NotSupported',
                                        description='Tracker plugin \'{0}\' does not support Cloudflare cookies'
                                        .format(tracker))

        body = req.json
        if not isinstance(body, dict):
            raise falcon.HTTPBadRequest(title='Invalid Cloudflare cookies',
                                        description='JSON object with cf_clearance and user_agent is required')

        cf_clearance = self._cookie_value(body.get('cf_clearance'), 'cf_clearance')
        cf_bm = self._cookie_value(body.get('cf_bm') or body.get('__cf_bm'), '__cf_bm')
        user_agent = body.get('user_agent')
        accept_language = body.get('accept_language')

        if not cf_clearance or len(cf_clearance) > 4096:
            raise falcon.HTTPBadRequest(title='Invalid Cloudflare cookies',
                                        description='cf_clearance is required and must be at most 4096 characters')
        if cf_bm and len(cf_bm) > 4096:
            raise falcon.HTTPBadRequest(title='Invalid Cloudflare cookies',
                                        description='__cf_bm must be at most 4096 characters')
        if not isinstance(user_agent, str) or not user_agent or len(user_agent) > 512:
            raise falcon.HTTPBadRequest(title='Invalid Cloudflare cookies',
                                        description='user_agent is required and must be at most 512 characters')
        if accept_language is not None and (not isinstance(accept_language, str) or len(accept_language) > 128):
            raise falcon.HTTPBadRequest(title='Invalid Cloudflare cookies',
                                        description='accept_language must be at most 128 characters')

        cookies = {'cf_clearance': cf_clearance}
        if cf_bm:
            cookies['__cf_bm'] = cf_bm
        headers = {'User-Agent': user_agent}
        if accept_language:
            headers['Accept-Language'] = accept_language

        plugin.init(self.tracker_manager.settings_manager.tracker_settings)
        valid, error = validate_credentials(headers, cookies)
        if not valid:
            raise falcon.HTTPBadRequest(title='Cloudflare cookies rejected', description=error)

        save_credentials(headers, cookies)

        login = getattr(plugin, 'login', None)
        login_result = login() if login else None
        login_ok = login_result is None or login_result == LoginResult.Ok
        resp.status = falcon.HTTP_OK
        resp.json = {
            'status': 'ok',
            'login_ok': login_ok,
            'login': str(login_result) if login_result is not None else None,
        }

    @staticmethod
    def _cookie_value(value, name):
        if not isinstance(value, str):
            return None
        value = value.strip()
        prefix = name + '='
        if value.startswith(prefix):
            value = value[len(prefix):]
        return value


class TrackerCloudflareInput(object):
    VALID_TYPES = ('click', 'key', 'text', 'scroll')

    def __init__(self, cloudflare_manager):
        """
        :type cloudflare_manager: monitorrent.cloudflare.CloudflareChallengeManager
        """
        self.cloudflare_manager = cloudflare_manager

    def on_post(self, req, resp, tracker, session_id):
        session = self.cloudflare_manager.get(tracker, session_id)
        if session is None:
            raise falcon.HTTPNotFound(title='Cloudflare session not found')

        body = req.json
        if not isinstance(body, dict) or body.get('type') not in self.VALID_TYPES:
            raise falcon.HTTPBadRequest(title='Invalid input event',
                                        description='Expected type to be one of: {0}'
                                        .format(', '.join(self.VALID_TYPES)))

        command = self._sanitize(body)
        if command is None:
            raise falcon.HTTPBadRequest(title='Invalid input event')

        if not session.push(command):
            raise falcon.HTTPServiceUnavailable(title='Cloudflare session is not accepting input')
        resp.status = falcon.HTTP_NO_CONTENT

    @staticmethod
    def _number(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    def _sanitize(self, body):
        command_type = body['type']
        if command_type == 'click':
            x = self._number(body.get('x'))
            y = self._number(body.get('y'))
            if x is None or y is None:
                return None
            return {'type': 'click', 'x': x, 'y': y}
        if command_type == 'key':
            key = body.get('key')
            if not isinstance(key, str) or not key or len(key) > 50:
                return None
            return {'type': 'key', 'key': key}
        if command_type == 'text':
            text = body.get('text')
            if not isinstance(text, str) or len(text) > 1000:
                return None
            return {'type': 'text', 'text': text}
        if command_type == 'scroll':
            delta_y = self._number(body.get('delta_y'))
            if delta_y is None:
                return None
            return {'type': 'scroll', 'delta_y': max(-5000.0, min(5000.0, delta_y))}
        return None
