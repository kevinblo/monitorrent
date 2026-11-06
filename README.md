# monitorrent

![awesome](https://img.shields.io/badge/Awesome-Yes-brightgreen.svg)

Join discussion at:

[![Join the chat at https://gitter.im/werwolfby/monitorrent](https://badges.gitter.im/Join%20Chat.svg)](https://gitter.im/werwolfby/monitorrent?utm_source=badge&utm_medium=badge&utm_campaign=pr-badge&utm_content=badge)

## Support on Beerpay
Hey dude! Help me out for a couple of :beers:!

[![Yandex.Money](https://img.shields.io/badge/-%D0%BF%D0%BE%D0%B4%D0%B4%D0%B5%D1%80%D0%B6%D0%B0%D1%82%D1%8C-dfb317.svg?style=flat&colorA=ffffff&logo=data%3Aimage%2Fpng%3Bbase64%2CiVBORw0KGgoAAAANSUhEUgAAAA4AAAAOCAMAAAAolt3jAAAAnFBMVEUAAAD%2F%2FwD%2FzAD%2FvyD%2FzBr%2FyBL%2FxRf2wRL6wxb6wxT7xhXuuRHmtAvvvBD7xRPuuw%2FvvBD6xRX7xhT6xRT5xBT3wRL6xRT6xRT5wxP6xRT5xRP6xRRgTAl7YQukgQ6phQ7XqwXYqwbYrAbZrAbgsgniswrltQrotwzrug7sug7tuw%2FuvA%2FvvQ%2F2whL2wxL4wxP4xBP5xBP5xRP6xRQWtWWMAAAAHHRSTlMAAQUICg4WHS8zSElcb3eKlJWyytTd7e7v%2BPv8BVgXXQAAAGNJREFUeAFdx1USwyAYBkDqpe4uRIj7d%2F%2B75R%2BGDCT7tkybHJllcX5aW91gOtq9YTo7AabjC%2BX3eW3WfErdgnz%2FjQjBqQcog9a95r7d2BNO1LWQrkxKqO6RBlkFojq%2FPu7akrWLthGpa2oo%2BAAAAABJRU5ErkJggg%3D%3D)](https://money.yandex.ru/to/410012638435097)

This app can watch for torrent updates

### Supported trackers:
- support www.lostfilm.tv tracking over parse topic page with topic quality support (new design support)
- support www.rutor.org topic tracking
- support www.free-torrents.org topic tracking
- support www.rutracker.org topic tracking
- support www.tapochek.net topic tracking
- support www.unionpeer.org topic tracking
- support [nnmclub.to](http://nnmclub.to) topic tracking
- support [tr.anidub.com](http://tr.anidub.com) topic tracking with topic quality support
- support [kinozal.tv](http://kinozal.tv) topic tracking
- support [hdclub.org](http://hdclub.org) topic tracking
- support [anilibria.tv](https://www.anilibria.tv) topic tracking

### Supported torrent clients:
- support download torrent files to specified folder (downloader plugin)
- support **transmission** over transmission-rpc
- support **deluge** over deluge-rpc
- support **uTorrent** over uTorrent web api
- support **qbittorrent** over webui api

### Supported notification services:
- support notifications over [telegram.org](https://telegram.org/) ([Russian instructions](https://github.com/werwolfby/monitorrent/wiki/FAQ))
- support notifications over [pushover.net](https://pushover.net)
- support notifications over **email**
- support notifications over [pushbullet.com](https://www.pushbullet.com)
- support notifications over [pushall.ru](https://pushall.ru)

## Installation:

### Docker

Image is built by GitLab CI and published to the private registry
`gitlab.zanket.com:5050/kevin/monitorrent` (see [CI](#ci)). It is built for the runner architecture (amd64).

Base images: `python:3.15-slim-trixie` (runtime, with Playwright Firefox for Cloudflare challenges),
`node:26-trixie-slim` (frontend build stage), `debian:trixie-slim` (fonts download stage).
Ubuntu fonts are not packaged in Debian, so they are downloaded from the Ubuntu pool over https and checked
by sha256 in the Dockerfile; bump the checksums together with the file names.

The `export` stage only holds the release zip: `docker build --target export -o out .` puts
`monitorrent-<version>.zip` into `out/`.

#### How to run docker?

Monitorrent expose 6687 tcp port. And has database to store all current settings and info about monitorrent tracker topics.
To store this database outside of container it has to be mounted to file outside monitorrent:

```bash
docker login gitlab.zanket.com:5050
touch /path/to/monitorrent.db
docker run -d \
    --name monitorrent \
    -p 6687:6687 \
    -v /path/to/monitorrent.db:/var/www/monitorrent/monitorrent.db gitlab.zanket.com:5050/kevin/monitorrent:latest
```

Where `/path/to/monitorrent.db` is path to stored monitorrent database file (it has to be absolute or use `pwd` macros in docker command).

### Windows Installer:
Will back in `> 1.2.1` version.

### Manual Install

Requirements:
  - Python 3.10+ (the Docker image and CI use 3.15) and pip

Build the release zip (`monitorrent-1.5.0.zip`): `docker build --target export -o out .`
(upstream builds up to 1.2.0 are at https://github.com/werwolfby/monitorrent/releases).
Extract into **monitorent** folder
 * pip install -r requirements.txt
 * playwright --with-deps install firefox
 * python server.py

This will start webserver on port 6687

Open in browser 
http://localhost:6687

Default password is **monitorrent**. Don't forget to change in settings tab or disable authentication at all

### Manual Install from sources (development mode)

Requirements:
 - Python 3.10+ and pip
 - NodeJS 24+ (the Docker build uses 26)

Download this repo:
 * git clone https://github.com/werwolfby/monitorrent.git
 * cd monitorrent

To get monitorrent up and running execute following commands:

 * pip install -r requirements.txt
 * npm install
 * npx gulp
 * python server.py

`npx gulp watch` rebuilds `webapp/` on changes, `npx gulp release` builds `dist/` and `monitorrent-<version>.zip`.

> NOTE: gulpfile is written for gulp 5. gulp 5 reads files as utf-8 by default, so every task that copies
> binary files (png, ico, the release zip input) passes `encoding: false`; dropping it corrupts the images.
> Plugin versions are pinned exactly in `package.json` (there is no lock file); `gulp-zip` stays on 5.x
> because 6.x is ESM-only and cannot be `require`d.
> `gulp-angular-templatecache` 3 on gulp 5 names cached templates `/controllers/...` while the app asks for
> `controllers/...`; `transformUrl` strips the leading slash. Without it the bundle still builds, but every
> page fails with `$compile:tpload ... 404`. After touching the template build, check the keys:
> `grep -o 'put("[^"]*\.html"' webapp/scripts/monitorrent.js` must print paths without a leading `/`.

This will start webserver on port 6687

Open in browser 
http://localhost:6687

Default password is **monitorrent**. Don't forget to change in settings tab or disable authentication at all

### Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q tests
```

Notes for maintainers (non-obvious, cost time during the 1.5.0 upgrade):

- `tests/known_failures.txt` lists tests that were already broken before 1.5.0 (stale VCR cassettes and
  mocks for tracker pages that changed since recording; re-recording needs live tracker accounts).
  `tests/conftest.py` marks them `xfail(strict=False)`, so **any other failure is a regression** and fails CI.
  Remove a line once its test is fixed.
- The unit suite runs without deprecation warnings from our code (Python 3.15). The only one left is
  `utcfromtimestamp` inside SQLAlchemy 1.3 itself; it goes away only with an SQLAlchemy upgrade.
  `ReadContentMixin.read_content` opens fixtures with `newline=''` to keep the old `codecs.open`
  behaviour: without it `\r\n` in recorded pages would be translated and parsing tests could drift.
- `tests_functional/test_lostfilmtracker_parse_all_series.py` fails on purpose (`pytest.fail` on the
  first line, the page it crawled is gone); CI runs only `tests/`.
- Cassettes store raw gzip bodies. Under urllib3 2.x the vcrpy stub is not decoded and urllib3 enforces the
  recorded (compressed) `Content-Length`, so `tests/__init__.py` decodes bodies when the stub is built.
  It must stay at stub level: tracker test helpers (`*_helper.py`) unzip/re-zip bodies in cassette hooks.
- REST layer runs on falcon 4. `create_api()` restores falcon 1.4 request defaults
  (`strip_url_path_trailing_slash`, `auto_parse_qs_csv`, `keep_blank_qs_values=False`) that the frontend
  relies on; removing them silently changes URL and query-string parsing. `HTTPError` arguments are keyword-only.
- `falcon.testing.TestBase` no longer exists; `tests/__init__.py` has a port with the same
  `srmock` / `simulate_request` contract used by all REST tests.
- Pinned on purpose: `SQLAlchemy==1.3.24` (2.x is a rewrite of the data layer), `alembic==1.13.3` (last line
  supporting SQLAlchemy 1.3), `itsdangerous==1.1.0` (2.x removed `JSONWebSignatureSerializer` used for the
  auth cookie). `SQLAlchemy-Enum34` was dropped: built-in `sqlalchemy.Enum(Status)` stores by name, the same
  as `EnumType(by_name=True)`, so the DB schema and data are unchanged.

## CI

GitLab CI (`.gitlab-ci.yml`), modelled on the other zanket projects (extmoney, reg.zanket.com).
Travis and AppVeyor configs were removed; AppVeyor was the only builder of the Windows installer.

| Job | Stage | When | What |
|-----|-------|------|------|
| `version:check` | test | always | `package.json` version == `monitorrent.__version__`; on a tag both == tag |
| `python:test` | test | always | pytest + coverage + JUnit report; blocking (see known failures above) |
| `python:audit` | test | always | `pip-audit -r requirements.txt`, advisory (`allow_failure`) |
| `docker:build` | build | `develop`, `master`, tags | builds `Dockerfile`, pushes to `gitlab.zanket.com:5050/kevin/monitorrent` |

Image tags: always `:<short sha>` (for rollback); release tag `X.Y.Z` -> `:X.Y.Z`; `master` -> `:master` and
`:latest`; `develop` -> `:develop`. Branch names are explicit in the rules: the default branch is `develop`,
so a `$CI_DEFAULT_BRANCH` check would never match `master`.

Requirements on the GitLab side: the runner must expose the host Docker socket
(`DOCKER_HOST=unix:///var/run/docker.sock`, same runner as extmoney) and the project needs CI variables
`DOCKER_REGISTRY_USER` / `DOCKER_REGISTRY_PASS` (masked) with push access to the registry.
The project lives at `gitlab.zanket.com/kevin/monitorrent`; `IMAGE` in `.gitlab-ci.yml` is spelled out
(not `$CI_REGISTRY_IMAGE`, same as extmoney), so change it if the project moves.
`DOCKER_REGISTRY_USER` / `DOCKER_REGISTRY_PASS` are instance-level variables: the project settings page
does not list them, they show up only inside jobs.
Jobs upload no artifacts (no junit report): artifact upload on gitlab.zanket.com answers 404 and turns a
green job red. Coverage is still shown, GitLab parses it from the job log.

Release: bump the version in **both** `package.json` and `monitorrent/__init__.py`, merge to `master`,
tag `X.Y.Z` (no `v` prefix: the new-version checker and `version:check` compare it verbatim).

### Command Line Interface

|`config.py` |Argument    |Environment Variable    |Default            |Description                                     |
|------------|------------|------------------------|-------------------|------------------------------------------------|
|`debug`     |`--debug`   |`MONITORRENT_DEBUG`     |`False`            |Run in debug mode. Secret key is always the same|
|`ip`        |`--ip`      |`MONITORRENT_IP`        |`0.0.0.0`          |Bind interface                                  |
|`port`      |`--port`    |`MONITORRENT_PORT`      |`6687`             |Port for server                                 |
|`db-path`   |`--db-path` |`MONITORRENT_DB_PATH`   |`monitorrent.db`   |Path to SQL lite database                       |
|`cloudflare_timeout`|`--cloudflare-timeout`|`MONITORRENT_CLOUDFLARE_TIMEOUT`|`300000`|Timeout for the interactive Cloudflare check window, ms|
|            |`--config`  |                        |`config.py`        |Path to config file                             |

> NOTE: Environment Variables overrides config data, Command Line arguments overrides Environment Variables

> NOTE: config.py is regular python file with variables and values:
> `debug = True`, `ip = '127.0.0.1''`

## Security notes

Behaviour changes in 1.5.0 (from the code review):

- Email notifier verifies the SMTP server certificate (SSL and STARTTLS) using the system CA store.
  A server with a self-signed certificate now fails to send instead of silently accepting any certificate.
- `PUT /api/settings/execute` accepts only a positive integer `interval` (`0`, negatives and `true` used to
  turn the scheduler into a busy loop).
- Cloudflare challenge solving gives up after `playwright_timeout` instead of spinning forever and
  blocking all further checks.
- The interactive Cloudflare check is authenticated, opens a browser only for a tracker-declared
  URL, allows navigation only to the tracker and Cloudflare hosts, and closes after
  `cloudflare_timeout`.
- Passwords are compared in constant time; static files cannot be served from outside their folder.

Known and **not** fixed yet (need a behaviour or data migration decision):

- Default password `monitorrent` and the server listens on `0.0.0.0`: change the password or bind with
  `MONITORRENT_IP=127.0.0.1` behind a reverse proxy. There is no login rate limit.
- `--debug` / `MONITORRENT_DEBUG` uses a fixed cookie signing key: never enable it on a reachable instance.
- `GET /api/notifiers/{name}` returns notifier secrets (SMTP password, bot tokens) to any authenticated
  client; the settings UI depends on it.
- Admin, tracker, client and notifier passwords are stored in plain text in `monitorrent.db`: protect the file
  (and its backups) accordingly.
- Session cookie has no expiry, survives a password change until restart and has no `SameSite` attribute.
- The container runs as root; switching to a non-root user needs a migration note for existing bind-mounted
  `monitorrent.db` files owned by root.
- Frontend loads jQuery 1.11 / AngularJS 1.5 from CDNs without SRI.

## Screenshots:

### Main page
![Main Page](https://cloud.githubusercontent.com/assets/705754/16707713/059fad8a-45e1-11e6-926f-acd3cc42a613.png)

### Settings
![Settings](https://cloud.githubusercontent.com/assets/705754/16707717/200ba9b2-45e1-11e6-91a5-17392ee3d81a.png)

### lostfilm.tv quality settings
![Lostfilm Credentials](https://cloud.githubusercontent.com/assets/705754/16707721/4d03df34-45e1-11e6-8e54-8df4b24236e6.png)

### Torrent Clients
![Torrent Clients](https://cloud.githubusercontent.com/assets/705754/16707722/65da3d1e-45e1-11e6-849a-bf513ed22da1.png)

### Transmission connection settings
![Transmission Connection Settings](https://cloud.githubusercontent.com/assets/705754/16707729/978939c8-45e1-11e6-98b2-3608784e627b.png)

### Add new topic
![Add New Topic](https://cloud.githubusercontent.com/assets/705754/16707732/a4e0a868-45e1-11e6-99ed-5178a4d3e52a.png)
