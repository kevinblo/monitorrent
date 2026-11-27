# coding=utf-8
import requests_mock
from mock import patch
from monitorrent.db import DBSession
from monitorrent.plugins.trackers import LoginResult, TrackerSettings
from monitorrent.plugins.trackers.rutracker import RutrackerPlugin, RutrackerLoginFailedException, \
    RutrackerCredentials, RutrackerTopic
from tests import use_vcr, DbTestCase
from tests.plugins.trackers import TrackerSettingsMock
from tests.plugins.trackers.rutracker.rutracker_helper import RutrackerHelper


class RutrackerPluginTest(DbTestCase):
    def setUp(self):
        super(RutrackerPluginTest, self).setUp()
        self.tracker_settings = TrackerSettingsMock(10, None)
        self.plugin = RutrackerPlugin()
        self.plugin.init(self.tracker_settings)
        self.helper = RutrackerHelper()
        self.urls_to_check = [
            "http://rutracker.org/forum/viewtopic.php?t=5062041",
            "http://www.rutracker.org/forum/viewtopic.php?t=5062041"
        ]

    def test_can_parse_url(self):
        for url in self.urls_to_check:
            self.assertTrue(self.plugin.can_parse_url(url))

        bad_urls = [
            "http://rutracker.com/forum/viewtopic.php?t=5062041",
            "http://beltracker.org/forum/viewtopic.php?t=5062041"
        ]
        for url in bad_urls:
            self.assertFalse(self.plugin.can_parse_url(url))

    @use_vcr
    def test_parse_url(self):
        parsed_url = self.plugin.parse_url("http://rutracker.org/forum/viewtopic.php?t=5062041")
        self.assertEqual(
            parsed_url['original_name'], u'Безумный Макс: Дорога ярости в 3Д / Mad Max: Fury Road 3D '
                                         u'(Джордж Миллер / George Miller) [2015, Боевик, Фантастика, '
                                         u'Приключения, BDRip-AVC] Half OverUnder / Вертикальная анаморфная стереопара')

    @use_vcr
    def test_parse_not_found_url(self):
        parsed_url = self.plugin.parse_url(u'http://rutracker.org/forum/viewtopic.php?t=5018612')
        self.assertIsNone(parsed_url)

    @use_vcr
    def test_login_verify_fail(self):
        self.assertFalse(self.plugin.verify())
        self.assertEqual(self.plugin.login(), LoginResult.CredentialsNotSpecified)

        credentials = {'username': '', 'password': ''}
        self.assertEqual(self.plugin.update_credentials(credentials), LoginResult.CredentialsNotSpecified)
        self.assertFalse(self.plugin.verify())

        credentials = {'username': self.helper.fake_login, 'password': self.helper.fake_password}
        self.assertEqual(self.plugin.update_credentials(credentials), LoginResult.IncorrentLoginPassword)
        self.assertFalse(self.plugin.verify())

    @use_vcr
    def test_login_verify_success(self):
        credentials = {'username': self.helper.real_login, 'password': self.helper.real_password}
        self.assertEqual(self.plugin.update_credentials(credentials), LoginResult.Ok)
        self.assertTrue(self.plugin.verify())

    def test_login_failed_exceptions_1(self):
        # noinspection PyUnresolvedReferences
        with patch.object(self.plugin.tracker, 'login',
                          side_effect=RutrackerLoginFailedException(1, 'Invalid login or password')):
            credentials = {'username': self.helper.real_login, 'password': self.helper.real_password}
            self.assertEqual(self.plugin.update_credentials(credentials), LoginResult.IncorrentLoginPassword)

    def test_login_failed_exceptions_173(self):
        # noinspection PyUnresolvedReferences
        with patch.object(self.plugin.tracker, 'login',
                          side_effect=RutrackerLoginFailedException(173, 'Invalid login or password')):
            credentials = {'username': self.helper.real_login, 'password': self.helper.real_password}
            self.assertEqual(self.plugin.update_credentials(credentials), LoginResult.Unknown)

    def test_login_unexpected_exceptions(self):
        # noinspection PyUnresolvedReferences
        with patch.object(self.plugin.tracker, 'login', side_effect=Exception):
            credentials = {'username': self.helper.real_login, 'password': self.helper.real_password}
            self.assertEqual(self.plugin.update_credentials(credentials), LoginResult.Unknown)

    def test_prepare_request(self):
        cookies = {'bb_session': '1-4301487-ZdJuaHIfHpaJiVn8VPKU-0-1461694123-1461698647-4135149312-1'}
        # noinspection PyUnresolvedReferences
        with patch.object(self.plugin.tracker, 'get_cookies', return_value=cookies):
            url = 'http://rutracker.org/forum/viewtopic.php?t=5062041'
            request = self.plugin._prepare_request(RutrackerTopic(url=url))
            self.assertIsNotNone(request)
            self.assertEqual(request.headers['referer'], url)
            self.assertEqual(request.headers['host'], 'rutracker.org')
            self.assertEqual(request.url, 'https://rutracker.org/forum/dl.php?t=5062041')

    def test_prepare_request_uses_cloudflare_headers_and_cookies(self):
        self.plugin.tracker.setup('1', '0-1-hash', {'User-Agent': 'Monitorrent test agent'},
                                  {'cf_clearance': 'clearance-value'})
        url = 'http://rutracker.org/forum/viewtopic.php?t=5062041'
        request = self.plugin._prepare_request(RutrackerTopic(url=url))
        self.assertEqual(request.headers['User-Agent'], 'Monitorrent test agent')
        self.assertIn('cf_clearance=clearance-value', request.headers['Cookie'])
        self.assertIn('bb_session=0-1-hash', request.headers['Cookie'])

    def test_save_cloudflare_credentials(self):
        with DBSession() as db:
            db.add(RutrackerCredentials(username='login', password='password'))

        self.plugin.save_cloudflare_credentials({'User-Agent': 'Monitorrent test agent'},
                                                {'cf_clearance': 'clearance-value'})

        with DBSession() as db:
            credentials = db.query(RutrackerCredentials).first()
            self.assertEqual(credentials.headers, '{"User-Agent": "Monitorrent test agent"}')
            self.assertEqual(credentials.cookies, '{"cf_clearance": "clearance-value"}')

    def test_login_does_not_overwrite_cookies_saved_meanwhile(self):
        with DBSession() as db:
            db.add(RutrackerCredentials(username='login', password='password', cookies='{"cf_clearance": "old"}'))

        def login(username, password, headers=None, cookies=None):
            # the Cloudflare window saves a fresh pass while the login POST is in flight
            self.plugin.save_cloudflare_credentials({'User-Agent': 'UA'}, {'cf_clearance': 'new'})
            self.plugin.tracker.uid = '1'
            self.plugin.tracker.bb_data = '0-1-hash'

        with patch.object(self.plugin.tracker, 'login', side_effect=login):
            self.assertEqual(self.plugin.login(), LoginResult.Ok)

        with DBSession() as db:
            credentials = db.query(RutrackerCredentials).first()
            self.assertEqual(credentials.cookies, '{"cf_clearance": "new"}')
            self.assertEqual((credentials.uid, credentials.bb_data), ('1', '0-1-hash'))

    def test_validate_cloudflare_credentials_success(self):
        with requests_mock.Mocker() as mocker:
            mocker.get(RutrackerPlugin.cloudflare_verify_url, status_code=302, headers={'Location': '/login.php'})
            valid, error = self.plugin.validate_cloudflare_credentials(
                {'User-Agent': 'Monitorrent test agent'}, {'cf_clearance': 'clearance-value'})
        self.assertTrue(valid)
        self.assertIsNone(error)

    def test_validate_cloudflare_credentials_challenge(self):
        with requests_mock.Mocker() as mocker:
            mocker.get(RutrackerPlugin.cloudflare_verify_url, status_code=403,
                       headers={'cf-mitigated': 'challenge'}, text='Just a moment...')
            valid, error = self.plugin.validate_cloudflare_credentials(
                {'User-Agent': 'Monitorrent test agent'}, {'cf_clearance': 'clearance-value'})
        self.assertFalse(valid)
        self.assertIn('Cloudflare still returns the anti-bot check', error)
