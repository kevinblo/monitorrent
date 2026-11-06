import queue
import secrets
import threading
import time
from urllib.parse import urlparse

import structlog
from playwright.sync_api import sync_playwright

log = structlog.get_logger()

STATUS_STARTING = 'starting'
STATUS_PENDING = 'pending'
STATUS_SOLVED = 'solved'
STATUS_NOT_NEEDED = 'not_needed'
STATUS_EXPIRED = 'expired'
STATUS_FAILED = 'failed'
STATUS_CANCELLED = 'cancelled'

TERMINAL_STATUSES = (STATUS_SOLVED, STATUS_NOT_NEEDED, STATUS_EXPIRED, STATUS_FAILED, STATUS_CANCELLED)

VIEWPORT_WIDTH = 1024
VIEWPORT_HEIGHT = 768
FRAME_INTERVAL = 0.5
# only texts of the interstitial page itself: Cloudflare also injects
# /cdn-cgi/challenge-platform/scripts/jsd/main.js into ordinary pages, so matching that path would
# keep the window waiting for cf_clearance on a page that has no check at all
CHALLENGE_MARKERS = (
    'Just a moment...',
    'Verifying you are human',
    'Checking your browser',
)
CF_CLEARANCE = 'cf_clearance'


def normalize_proxy(proxies):
    """Convert the requests-style proxies dict into Playwright's proxy options."""
    if not proxies:
        return None

    value = proxies.get('https') or proxies.get('http')
    if not value:
        return None

    if '://' not in value:
        value = 'http://' + value

    parsed = urlparse(value)
    if not parsed.hostname:
        return None
    server = '{0}://{1}'.format(parsed.scheme, parsed.hostname)
    if parsed.port:
        server += ':{0}'.format(parsed.port)

    proxy = {'server': server}
    if parsed.username:
        proxy['username'] = parsed.username
    if parsed.password:
        proxy['password'] = parsed.password
    return proxy


def _cookie_domain_matches(domain, hosts):
    domain = (domain or '').lstrip('.')
    return any(domain == host or domain.endswith('.' + host) for host in hosts)


class CloudflareChallengeSession(threading.Thread):
    """A server-side browser whose screen is streamed to the monitorrent UI.

    The user solves the challenge manually; we only collect the resulting
    cookies and request headers and hand them back through ``on_solved``.
    """

    def __init__(self, session_id, url, allowed_hosts=None, proxy=None, timeout=300.0, on_solved=None):
        super(CloudflareChallengeSession, self).__init__(daemon=True)
        self.session_id = session_id
        self.url = url
        self.proxy = proxy
        self.timeout = timeout
        self.on_solved = on_solved
        self.width = VIEWPORT_WIDTH
        self.height = VIEWPORT_HEIGHT

        host = urlparse(url).hostname or ''
        inferred_hosts = [host]
        if host.startswith('www.'):
            inferred_hosts.append(host[4:])
        self.allowed_hosts = set(allowed_hosts or inferred_hosts)
        self.cookie_hosts = set(inferred_hosts)

        self.status = STATUS_STARTING
        self.error = None
        self.headers = {}
        self.cookies = {}
        self.input_count = 0

        self._frame = None
        self._lock = threading.Lock()
        self._commands = queue.Queue(maxsize=100)
        self._stop_event = threading.Event()

    def snapshot(self):
        with self._lock:
            return {
                'session_id': self.session_id,
                'status': self.status,
                'error': self.error,
                'width': self.width,
                'height': self.height,
                'has_frame': self._frame is not None,
                'input_count': self.input_count,
            }

    def frame(self):
        with self._lock:
            return self._frame

    def push(self, command):
        if self._stop_event.is_set() or self.status in TERMINAL_STATUSES:
            return False
        try:
            self._commands.put_nowait(command)
            self.input_count += 1
            return True
        except queue.Full:
            return False

    def stop(self):
        self._stop_event.set()
        self._set_status(STATUS_CANCELLED)

    def _set_status(self, status, error=None):
        with self._lock:
            if self.status in TERMINAL_STATUSES:
                return
            self.status = status
            self.error = error

    def _is_terminal(self):
        with self._lock:
            return self.status in TERMINAL_STATUSES

    def is_finished(self):
        return self._is_terminal() and not self.is_alive()

    def run(self):
        try:
            with sync_playwright() as playwright:
                launch_kwargs = {'headless': True}
                if self.proxy:
                    launch_kwargs['proxy'] = self.proxy
                browser = playwright.firefox.launch(**launch_kwargs)
                try:
                    self._run_browser(browser)
                finally:
                    # must happen inside sync_playwright(): after its exit the driver is gone and close() fails
                    try:
                        browser.close()
                    except Exception:
                        pass
        except Exception as e:
            log.error('Cloudflare browser failed', url=self.url, exception=str(e))
            self._set_status(STATUS_FAILED, str(e))

    def _run_browser(self, browser):
        context = browser.new_context(viewport={'width': self.width, 'height': self.height})
        context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined});")
        page = context.new_page()

        if self.allowed_hosts:
            page.route('**/*', self._route_request)

        self._set_status(STATUS_PENDING)
        started_at = time.monotonic()
        deadline = started_at + self.timeout
        navigation_error = None
        try:
            page.goto(self.url, wait_until='domcontentloaded',
                      timeout=min(int(self.timeout * 1000), 60000))
        except Exception as e:
            navigation_error = str(e)
            log.warning('Cloudflare browser navigation failed', url=self.url, exception=navigation_error)

        challenge_seen = False
        last_frame_at = 0.0

        while not self._stop_event.is_set() and time.monotonic() < deadline:
            self._process_commands(page)

            now = time.monotonic()
            if now - last_frame_at >= FRAME_INTERVAL:
                self._capture_frame(page)
                last_frame_at = now

            cookies = self._read_cookies(context)
            if CF_CLEARANCE in cookies:
                self.cookies = cookies
                self._capture_headers(page)
                self._finish_solved()
                return

            if not challenge_seen and now - started_at >= 1.0:
                challenge_seen = self._is_challenge_page(page)
                if not challenge_seen and now - started_at >= 5.0:
                    if navigation_error and page.url in ('', 'about:blank'):
                        self._set_status(STATUS_FAILED, navigation_error)
                    else:
                        self.cookies = cookies
                        self._set_status(STATUS_NOT_NEEDED)
                    return

            time.sleep(0.1)

        if not self._is_terminal():
            self._set_status(STATUS_EXPIRED)

    def _finish_solved(self):
        try:
            if self.on_solved:
                self.on_solved(self.headers, self.cookies)
        except Exception as e:
            log.error('Cloudflare credentials rejected or not saved', exception=str(e))
            self._set_status(STATUS_FAILED, str(e))
            return
        self._set_status(STATUS_SOLVED)

    def _route_request(self, route):
        if self._is_allowed_url(route.request.url):
            route.continue_()
        else:
            route.abort()

    def _is_allowed_url(self, url):
        parsed = urlparse(url)
        if parsed.scheme in ('data', 'blob', 'about'):
            return True
        host = parsed.hostname or ''
        return any(host == allowed or host.endswith('.' + allowed) for allowed in self.allowed_hosts)

    def _read_cookies(self, context):
        result = {}
        for cookie in context.cookies():
            if _cookie_domain_matches(cookie.get('domain'), self.cookie_hosts):
                result[cookie['name']] = cookie['value']
        return result

    def _capture_headers(self, page):
        headers = {}
        try:
            headers['User-Agent'] = page.evaluate('navigator.userAgent')
        except Exception:
            pass
        try:
            headers['Accept-Language'] = page.evaluate('navigator.language')
        except Exception:
            pass
        if headers:
            self.headers = headers

    def _is_challenge_page(self, page):
        try:
            title = page.title()
            content = page.content()
        except Exception:
            return False
        text = (title or '') + (content or '')
        return any(marker in text for marker in CHALLENGE_MARKERS)

    def _capture_frame(self, page):
        try:
            frame = page.screenshot(type='jpeg', quality=70, animations='disabled')
        except Exception:
            return
        with self._lock:
            self._frame = frame

    def _process_commands(self, page):
        while True:
            try:
                command = self._commands.get_nowait()
            except queue.Empty:
                return
            try:
                self._execute_command(page, command)
            except Exception as e:
                log.warning('Cloudflare browser input failed', exception=str(e))

    def _execute_command(self, page, command):
        command_type = command.get('type')
        if command_type == 'click':
            x = max(0.0, min(float(self.width - 1), float(command.get('x', 0))))
            y = max(0.0, min(float(self.height - 1), float(command.get('y', 0))))
            page.mouse.move(x, y, steps=10)
            page.mouse.down()
            page.wait_for_timeout(50)
            page.mouse.up()
        elif command_type == 'key':
            key = str(command.get('key', ''))
            if not key or key in ('Shift', 'Control', 'Alt', 'Meta'):
                return
            if key in (' ', 'Space', 'Spacebar'):
                page.keyboard.press('Space')
            elif len(key) == 1:
                page.keyboard.type(key)
            else:
                page.keyboard.press(key)
        elif command_type == 'text':
            text = str(command.get('text', ''))[:1000]
            if text:
                page.keyboard.type(text)
        elif command_type == 'scroll':
            page.mouse.wheel(0, float(command.get('delta_y', 0)))


class CloudflareChallengeManager(object):
    """Keeps at most one interactive Cloudflare browser per tracker."""

    def __init__(self, session_factory=CloudflareChallengeSession, timeout=300.0, max_sessions=2):
        self._session_factory = session_factory
        self._timeout = timeout
        self._max_sessions = max_sessions
        self._sessions = {}
        self._lock = threading.Lock()

    def start(self, tracker, url, allowed_hosts=None, proxy=None, on_solved=None):
        with self._lock:
            # finished sessions only hold their last frame and would count against the limit forever
            self._sessions = {name: s for name, s in self._sessions.items()
                              if name == tracker or not s.is_finished()}
            old_session = self._sessions.get(tracker)
            if old_session is not None:
                old_session.stop()
            elif len(self._sessions) >= self._max_sessions:
                raise RuntimeError('Too many active Cloudflare sessions')

            session_id = secrets.token_urlsafe(16)
            session = self._session_factory(
                session_id,
                url,
                allowed_hosts=allowed_hosts,
                proxy=proxy,
                timeout=self._timeout,
                on_solved=on_solved,
            )
            # started under the lock: a concurrent start() may join any registered session, and
            # join() on a thread that was never started raises RuntimeError
            session.start()
            self._sessions[tracker] = session

        if old_session is not None:
            old_session.join(timeout=5)
        return session

    def get(self, tracker, session_id):
        with self._lock:
            session = self._sessions.get(tracker)
            if session is None or session.session_id != session_id:
                return None
            return session

    def stop(self):
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
        for session in sessions:
            session.stop()
        for session in sessions:
            session.join(timeout=5)
