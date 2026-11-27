# coding=utf-8
from urllib.parse import quote

import requests_mock
from phpserialize import dumps
from sqlalchemy import Column, String, MetaData, Table

from monitorrent.db import DBSession, init_db_engine, get_engine
from monitorrent.plugins.trackers import LoginResult, TrackerSettings
from monitorrent.plugins.trackers.nnmclub import NnmClubPlugin, NnmClubCredentials, NnmClubTracker, \
    NnmClubLoginFailedException, parse_data_cookie, upgrade, get_current_version, LOGIN_CAPTCHA_REQUIRED
from tests import DbTestCase, UpgradeTestCase

INDEX = NnmClubTracker._index_page
LOGIN = NnmClubTracker._login_url


def data_cookie(user_id=b'123', autologin_id=b'key'):
    return quote(dumps({b'autologinid': autologin_id, b'userid': user_id}).decode('utf-8'), safe='')


def profile(user_id='123'):
    return NnmClubTracker._profile_page.format(user_id)


class ParseDataCookieTest(DbTestCase):
    def test_logged_in(self):
        self.assertEqual(parse_data_cookie(data_cookie()), ('123', True))

    def test_integer_user_id(self):
        self.assertEqual(parse_data_cookie(data_cookie(user_id=7)), ('7', True))

    def test_anonymous_and_garbage(self):
        self.assertEqual(parse_data_cookie(data_cookie(user_id=-1, autologin_id=b'')), ('-1', False))
        self.assertIsNone(parse_data_cookie('not a cookie'))


class NnmClubSessionCookieTest(DbTestCase):
    def setUp(self):
        super(NnmClubSessionCookieTest, self).setUp()
        self.plugin = NnmClubPlugin()
        self.plugin.tracker = NnmClubTracker()
        self.plugin.init(TrackerSettings(10, None))

    def _mock_forum(self, mocker, sid='new-sid', profile_ok=True):
        # a real Set-Cookie header: that is what the forum sends and what Session stores
        mocker.get(INDEX, text='<html></html>',
                   headers={'Set-Cookie': 'phpbb2mysql_4_sid={0}; path=/; domain=nnmclub.to'.format(sid)} if sid else {})
        if profile_ok:
            mocker.get(profile(), text='<html>profile</html>')
        else:
            mocker.get(profile(), status_code=302, headers={'Location': LOGIN})
            mocker.get(LOGIN, text='<html>login</html>')

    def test_import_saves_session(self):
        with requests_mock.Mocker() as mocker:
            self._mock_forum(mocker)
            ok, error = self.plugin.import_session_cookie(' phpbb2mysql_4_data=' + data_cookie() + ' ')

        self.assertTrue(ok, error)
        self.assertEqual(mocker.request_history[0].headers['Cookie'], 'phpbb2mysql_4_data=' + data_cookie())
        with DBSession() as db:
            cred = db.query(NnmClubCredentials).first()
            self.assertEqual((cred.username, cred.user_id, cred.sid, cred.autologin),
                             (u'', '123', 'new-sid', data_cookie()))
        with requests_mock.Mocker() as mocker:
            mocker.get(profile(), text='<html>profile</html>')
            self.assertTrue(self.plugin.verify())

    def test_import_encodes_decoded_value(self):
        with requests_mock.Mocker() as mocker:
            self._mock_forum(mocker)
            raw = dumps({b'autologinid': b'key', b'userid': b'123'}).decode('utf-8')
            ok, error = self.plugin.import_session_cookie(raw)

        self.assertTrue(ok, error)
        self.assertEqual(mocker.request_history[0].headers['Cookie'], 'phpbb2mysql_4_data=' + data_cookie())

    def test_import_rejects_anonymous_cookie_without_request(self):
        with requests_mock.Mocker() as mocker:
            ok, error = self.plugin.import_session_cookie(data_cookie(user_id=-1, autologin_id=b''))
            self.assertEqual(mocker.call_count, 0)
        self.assertFalse(ok)
        self.assertIn('Log me on automatically', error)

    def test_import_rejects_when_forum_ignores_cookie(self):
        with requests_mock.Mocker() as mocker:
            self._mock_forum(mocker, sid=None)
            ok, error = self.plugin.import_session_cookie(data_cookie())
        self.assertFalse(ok)
        with DBSession() as db:
            self.assertIsNone(db.query(NnmClubCredentials).first())

    def test_import_rejects_expired_cookie(self):
        with requests_mock.Mocker() as mocker:
            self._mock_forum(mocker, profile_ok=False)
            ok, error = self.plugin.import_session_cookie(data_cookie())
        self.assertFalse(ok)
        self.assertIn('expired', error)

    def test_import_rejects_too_long(self):
        ok, error = self.plugin.import_session_cookie('a' * 5000)
        self.assertFalse(ok)

    def test_login_uses_stored_autologin(self):
        with DBSession() as db:
            db.add(NnmClubCredentials(username=u'', password=u'', autologin=data_cookie()))
        with requests_mock.Mocker() as mocker:
            self._mock_forum(mocker, sid='sid-2')
            self.assertEqual(self.plugin.login(), LoginResult.Ok)
        with DBSession() as db:
            self.assertEqual(db.query(NnmClubCredentials).first().sid, 'sid-2')

    def test_login_reports_captcha_when_autologin_dead_and_no_password(self):
        with DBSession() as db:
            db.add(NnmClubCredentials(username=u'', password=u'', autologin=data_cookie()))
        with requests_mock.Mocker() as mocker:
            self._mock_forum(mocker, sid=None)
            self.assertEqual(self.plugin.login(), LoginResult.CaptchaRequired)

    def test_password_login_detects_captcha(self):
        with DBSession() as db:
            db.add(NnmClubCredentials(username=u'user', password=u'pass'))
        with requests_mock.Mocker() as mocker:
            mocker.post(LOGIN, text=u'<span class="gen">Вы ввели неверный код подтверждения</span>')
            self.assertEqual(self.plugin.login(), LoginResult.CaptchaRequired)
            with self.assertRaises(NnmClubLoginFailedException) as ctx:
                self.plugin.tracker.login('user', 'pass')
        self.assertEqual(ctx.exception.code, LOGIN_CAPTCHA_REQUIRED)


class NnmClubUpgradeTest(DbTestCase):
    def setUp(self):
        init_db_engine("sqlite:///:memory:", echo=False)
        self.engine = get_engine()

    def test_adds_autologin_column(self):
        m0 = MetaData()
        Table(NnmClubCredentials.__tablename__, m0,
              Column('username', String, primary_key=True), Column('password', String, primary_key=True),
              Column('user_id', String, nullable=True), Column('sid', String, nullable=True))
        m0.create_all(self.engine)
        self.assertEqual(get_current_version(self.engine), 0)

        upgrade(self.engine, UpgradeTestCase.operation_factory)

        self.assertEqual(get_current_version(self.engine), 1)

    def test_no_table(self):
        upgrade(self.engine, UpgradeTestCase.operation_factory)


class NnmClubParseUrlTest(DbTestCase):
    TOPIC = 'https://nnmclub.to/forum/viewtopic.php?t=1'

    def setUp(self):
        super(NnmClubParseUrlTest, self).setUp()
        self.plugin = NnmClubPlugin()
        self.plugin.tracker = NnmClubTracker()
        self.plugin.init(TrackerSettings(10, None))

    def test_http_link_is_fetched_over_https(self):
        with requests_mock.Mocker() as mocker:
            mocker.get(self.TOPIC, text=u'<title>Name :: NNM-Club</title>')
            result = self.plugin.parse_url('http://nnmclub.to/forum/viewtopic.php?t=1')
        self.assertEqual(result, {'original_name': u'Name'})

    def test_uses_saved_session(self):
        with DBSession() as db:
            db.add(NnmClubCredentials(username=u'', password=u'', user_id='1', sid='sid'))
        with requests_mock.Mocker() as mocker:
            mocker.get(self.TOPIC, text=u'<title>Name :: NNM-Club</title>')
            self.plugin.parse_url(self.TOPIC)
            self.assertEqual(mocker.request_history[0].headers['Cookie'], 'phpbb2mysql_4_sid=sid')

    def test_redirect_to_login_is_not_a_topic(self):
        with requests_mock.Mocker() as mocker:
            mocker.get(self.TOPIC, status_code=302, headers={'Location': LOGIN})
            mocker.get(LOGIN, text=u'<title>Вход :: NNM-Club</title>')
            self.assertIsNone(self.plugin.parse_url(self.TOPIC))
