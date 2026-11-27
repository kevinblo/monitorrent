# -*- coding: utf-8 -*-
from future import standard_library
standard_library.install_aliases()
from builtins import object
import sys
import structlog
from requests import Session
import requests
import urllib.request, urllib.parse, urllib.error
from sqlalchemy import Column, Integer, String, ForeignKey, MetaData, Table
from monitorrent.db import Base, DBSession
from monitorrent.plugins import Topic
from monitorrent.plugin_managers import register_plugin
from monitorrent.utils.soup import get_soup
from monitorrent.utils.bittorrent_ex import Torrent
from monitorrent.plugins.trackers import TrackerPluginBase, WithCredentialsMixin, ExecuteWithHashChangeMixin, \
    LoginResult, is_cloudflare_challenge
from urllib.parse import urlparse, unquote, quote
from phpserialize import loads

PLUGIN_NAME = 'nnmclub.to'

log = structlog.get_logger()


class NnmClubCredentials(Base):
    __tablename__ = "nnmclub_credentials"

    username = Column(String, primary_key=True)
    password = Column(String, primary_key=True)
    user_id = Column(String, nullable=True)
    sid = Column(String, nullable=True)
    # phpbb2mysql_4_data: phpBB autologin cookie, the only way in since login.php requires a captcha
    autologin = Column(String, nullable=True)


class NnmClubTopic(Topic):
    __tablename__ = "nnmclub_topics"

    id = Column(Integer, ForeignKey('topics.id'), primary_key=True)
    hash = Column(String, nullable=True)

    __mapper_args__ = {
        'polymorphic_identity': PLUGIN_NAME
    }


class NnmClubLoginFailedException(Exception):
    def __init__(self, code, message):
        super(NnmClubLoginFailedException, self).__init__(message)
        self.code = code
        self.message = message


LOGIN_INVALID_PASSWORD = 1
LOGIN_CAPTCHA_REQUIRED = 3
LOGIN_COOKIE_REJECTED = 4

SID_COOKIE = 'phpbb2mysql_4_sid'
DATA_COOKIE = 'phpbb2mysql_4_data'
MAX_COOKIE_LENGTH = 4096


def upgrade(engine, operations_factory):
    if not engine.dialect.has_table(engine.connect(), NnmClubCredentials.__tablename__):
        return
    if get_current_version(engine) == 0:
        with operations_factory() as operations:
            operations.add_column(NnmClubCredentials.__tablename__, Column('autologin', String, nullable=True))


def get_current_version(engine):
    credentials = Table(NnmClubCredentials.__tablename__, MetaData(engine), autoload=True)
    return 1 if 'autologin' in credentials.columns else 0


def parse_data_cookie(data):
    """Return (user_id, has_autologin_key) from a phpbb2mysql_4_data cookie value or None."""
    try:
        parsed = loads(unquote(data).encode('utf-8'))
    except Exception:
        return None
    if not isinstance(parsed, dict):
        return None
    user_id = parsed.get(b'userid')
    if isinstance(user_id, bytes):
        user_id = user_id.decode('utf-8', 'replace')
    user_id = str(user_id) if user_id is not None else ''
    autologin_id = parsed.get(b'autologinid')
    return user_id, bool(autologin_id)


class NnmClubTracker(object):
    tracker_settings = None
    tracker_domains = [u'nnmclub.to']
    title_headers = [u'torrent :: nnm-club', ' :: nnm-club']
    _login_url = u'https://nnmclub.to/forum/login.php'
    _profile_page = u"https://nnmclub.to/forum/profile.php?mode=viewprofile&u={}"
    _index_page = u'https://nnmclub.to/forum/index.php'

    def __init__(self, user_id=None, sid=None):
        self.user_id = user_id
        self.sid = sid
        self.autologin = None

    def setup(self, user_id=None, sid=None):
        self.user_id = user_id
        self.sid = sid

    def can_parse_url(self, url):
        parsed_url = urlparse(url)
        return any([parsed_url.netloc == tracker_domain for tracker_domain in self.tracker_domains])

    def parse_url(self, url):
        url = self.get_url(url)
        if not url or not self.can_parse_url(url):
            # every tracker is asked about every url, so a foreign url is not worth a log line
            return None
        parsed_url = urlparse(url)
        if not parsed_url.path == '/forum/viewtopic.php':
            log.warning("nnmclub: not a topic url, expected /forum/viewtopic.php?t=...", url=url)
            return None

        log.info("nnmclub: parse url", url=url, logged_in=bool(self.sid))
        try:
            r = requests.get(url, cookies=self.get_cookies() or None, **self.tracker_settings.get_requests_kwargs())
        except Exception as e:
            log.warning("nnmclub: request failed", url=url, exception=str(e))
            raise
        if is_cloudflare_challenge(r):
            log.warning("nnmclub: Cloudflare challenge on topic page", url=url, status=r.status_code)
            return None
        if r.status_code != 200:
            log.warning("nnmclub: unexpected status", url=url, status=r.status_code, final_url=r.url)
            return None
        final_path = urlparse(r.url).path
        if final_path != '/forum/viewtopic.php':
            # closed topics redirect guests to login.php
            log.warning("nnmclub: redirected away from the topic (login required?)", url=url, final_url=r.url)
            return None
        soup = get_soup(r.text)
        if soup.title is None or not soup.title.string:
            log.warning("nnmclub: page has no title", url=url, length=len(r.text))
            return None
        title = soup.title.string.strip()
        for title_header in self.title_headers:
            if title.lower().endswith(title_header):
                title = title[:-len(title_header)].strip()
                break
        else:
            log.warning("nnmclub: title has no ':: NNM-Club' suffix, using it as is", url=url, title=title[:200])

        log.info("nnmclub: parsed", url=url, title=title)
        return self._get_title(title)

    def login(self, username, password):
        s = Session()
        data = {"username": username, "password": password, "autologin": "on", "login": "%C2%F5%EE%E4"}
        login_result = s.post(self._login_url, data, **self.tracker_settings.get_requests_kwargs())
        if login_result.url.startswith(self._login_url):
            # since 11.2026 the form carries a Cloudflare Turnstile captcha; without it the site answers
            # "Вы ввели неверный код подтверждения" whatever the password is
            if u'код подтверждения' in login_result.text:
                raise NnmClubLoginFailedException(LOGIN_CAPTCHA_REQUIRED, "Login form requires a captcha")
            raise NnmClubLoginFailedException(LOGIN_INVALID_PASSWORD, "Invalid login or password")
        else:
            sid = s.cookies[SID_COOKIE]
            data = s.cookies[DATA_COOKIE]
            parsed = parse_data_cookie(data)
            self.user_id = parsed[0] if parsed else None
            self.sid = sid
            self.autologin = data

    def login_with_autologin(self, data):
        """Open a new session from the autologin cookie the user copied from a browser.

        The browser's own sid is useless here: phpBB binds a session to the client IP, while the
        autologin key is not bound and makes the forum start a fresh session for our IP.
        """
        parsed = parse_data_cookie(data)
        if not parsed or not parsed[1] or parsed[0] in ('', '-1'):
            raise NnmClubLoginFailedException(LOGIN_COOKIE_REJECTED,
                                              "The cookie is not a logged in phpbb2mysql_4_data value "
                                              "(was 'Log me on automatically' checked?)")
        s = Session()
        r = s.get(self._index_page, cookies={DATA_COOKIE: data}, **self.tracker_settings.get_requests_kwargs())
        # the session jar also holds cookies set on redirects, the response one covers mocked transports
        sid = r.cookies.get(SID_COOKIE) or s.cookies.get(SID_COOKIE)
        if not sid:
            raise NnmClubLoginFailedException(LOGIN_COOKIE_REJECTED, "nnmclub did not start a session")
        self.user_id = parsed[0]
        self.sid = sid
        # the forum may hand out a refreshed autologin cookie; keep the newest one
        self.autologin = r.cookies.get(DATA_COOKIE) or s.cookies.get(DATA_COOKIE) or data
        if not self.verify():
            raise NnmClubLoginFailedException(LOGIN_COOKIE_REJECTED,
                                              "nnmclub ignored the cookie: it expired or you logged out")

    def verify(self):
        cookies = self.get_cookies()
        if not cookies:
            return False
        profile_page_url = self._profile_page.format(self.user_id)
        profile_page_result = requests.get(profile_page_url, cookies=cookies,
                                           **self.tracker_settings.get_requests_kwargs())
        return profile_page_result.url == profile_page_url

    def get_cookies(self):
        if not self.sid:
            return False
        return {'phpbb2mysql_4_sid': self.sid}

    def get_download_url(self, url):
        cookies = self.get_cookies()
        page = requests.get(url, cookies=cookies, **self.tracker_settings.get_requests_kwargs())
        page_soup = get_soup(page.text, 'html5lib' if sys.platform == 'win32' else None)
        anchors = page_soup.find_all("a")
        da = list(filter(lambda tag: tag.has_attr('href') and tag.attrs['href'].startswith("download.php?id="),
                         anchors))
        # not a free torrent
        if len(da) == 0:
            return None
        download_url = 'https://' + self.tracker_domains[0] + '/forum/' + da[0].attrs['href']
        return download_url

    def get_url(self, url):
        if not self.can_parse_url(url):
            return False
        parsed_url = urlparse(url)
        # http:// links get a 302 to https; force https so the topic page is fetched directly
        parsed_url = parsed_url._replace(scheme='https', netloc=self.tracker_domains[0])
        return parsed_url.geturl()

    @staticmethod
    def _get_title(title):
        return {'original_name': title}


class NnmClubPlugin(WithCredentialsMixin, ExecuteWithHashChangeMixin, TrackerPluginBase):
    tracker = NnmClubTracker()
    topic_class = NnmClubTopic
    credentials_class = NnmClubCredentials
    session_cookie = {
        'name': DATA_COOKIE,
        'login_url': u'https://nnmclub.to/forum/login.php',
        'domain': u'nnmclub.to',
    }
    login_hint = u"Open Settings → Trackers → nnmclub.to and press 'Session cookie'"
    topic_form = [{
        'type': 'row',
        'content': [{
            'type': 'text',
            'model': 'display_name',
            'label': 'Name',
            'flex': 100
        }]
    }]

    def login(self):
        with DBSession() as db:
            cred = db.query(self.credentials_class).first()
            if not cred:
                return LoginResult.CredentialsNotSpecified
            username = cred.username
            password = cred.password
            autologin = cred.autologin
        if autologin:
            try:
                self.tracker.login_with_autologin(autologin)
                self._save_session()
                return LoginResult.Ok
            except Exception as e:
                log.warning("nnmclub autologin cookie failed, trying password", exception=str(e))
        if not username or not password:
            return LoginResult.CaptchaRequired if autologin else LoginResult.CredentialsNotSpecified
        try:
            self.tracker.login(username, password)
            self._save_session()
            return LoginResult.Ok
        except NnmClubLoginFailedException as e:
            if e.code == LOGIN_INVALID_PASSWORD:
                return LoginResult.IncorrentLoginPassword
            if e.code == LOGIN_CAPTCHA_REQUIRED:
                return LoginResult.CaptchaRequired
            return LoginResult.Unknown
        except Exception as e:
            log.warning("nnmclub login failed", exception=str(e))
            return LoginResult.Unknown

    def _save_session(self):
        with DBSession() as db:
            cred = db.query(self.credentials_class).first()
            cred.user_id = self.tracker.user_id
            cred.sid = self.tracker.sid
            if self.tracker.autologin:
                cred.autologin = self.tracker.autologin

    def import_session_cookie(self, value):
        """Check a phpbb2mysql_4_data value copied from the browser and keep it. Returns (ok, error)."""
        if not isinstance(value, str):
            return False, u'Cookie value is required'
        value = value.strip()
        prefix = DATA_COOKIE + '='
        if value.startswith(prefix):
            value = value[len(prefix):]
        if not value or len(value) > MAX_COOKIE_LENGTH:
            return False, u'Cookie value is required and must be at most {0} characters'.format(MAX_COOKIE_LENGTH)
        if '%' not in value:
            # some cookie viewers show the decoded a:2:{...} form; the forum expects it url-encoded
            value = quote(value, safe='')
        try:
            self.tracker.login_with_autologin(value)
        except NnmClubLoginFailedException as e:
            return False, e.message
        except Exception as e:
            return False, u'Request failed: {0}'.format(e)
        with DBSession() as db:
            cred = db.query(self.credentials_class).first()
            if cred is None:
                # the row is keyed by username/password; the regular credentials form fills them later
                cred = self.credentials_class(username=u'', password=u'')
                db.add(cred)
            cred.user_id = self.tracker.user_id
            cred.sid = self.tracker.sid
            cred.autologin = self.tracker.autologin
        return True, None

    def verify(self):
        with DBSession() as db:
            cred = db.query(self.credentials_class).first()
            if not cred:
                return False
            # a session imported from a cookie has no username/password, so only the session matters
            if not cred.user_id or not cred.sid:
                return False
            self.tracker.setup(cred.user_id, cred.sid)
        return self.tracker.verify()

    def can_parse_url(self, url):
        return self.tracker.can_parse_url(url)

    def parse_url(self, url):
        # closed topics are visible only to members: use the saved session if there is one
        with DBSession() as db:
            cred = db.query(self.credentials_class).first()
            if cred is not None and cred.user_id and cred.sid:
                self.tracker.setup(cred.user_id, cred.sid)
        return self.tracker.parse_url(url)

    def _prepare_request(self, topic):
        cookies = self.tracker.get_cookies()
        request = requests.Request('GET', self.tracker.get_download_url(topic.url), cookies=cookies)
        return request.prepare()


register_plugin('tracker', PLUGIN_NAME, NnmClubPlugin(), upgrade=upgrade)
