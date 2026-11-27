# monitorrent

Следит за обновлениями раздач на торрент-трекерах: когда в теме появляется новый торрент, скачивает
его, передаёт в торрент-клиент и присылает уведомление.

Это форк [werwolfby/monitorrent](https://github.com/werwolfby/monitorrent), переведённый на
Python 3.15 и актуальные зависимости. Основной репозиторий —
[gitlab.zanket.com/kevin/monitorrent](https://gitlab.zanket.com/kevin/monitorrent), зеркало —
[github.com/kevinblo/monitorrent](https://github.com/kevinblo/monitorrent). Версия 1.5.0.

## Возможности

**Трекеры:** lostfilm.tv (с выбором качества), rutor, rutracker.org, nnmclub.to, kinozal.tv,
free-torrents.org, tapochek.net, unionpeer.org, tr.anidub.com (с выбором качества), anilibria.tv,
hdclub.org.

Особенности входа описаны в [docs/features](docs/features/README.md):

- **rutracker.org** закрыт проверкой Cloudflare. Её проходит человек: в окне браузера на сервере
  или переносом cookie `cf_clearance`. Подробнее: [rutracker](docs/features/rutracker-user.md),
  [Cloudflare](docs/features/cloudflare-user.md).
- **nnmclub.to** требует капчу в форме входа. Вход выполняется по cookie `phpbb2mysql_4_data`
  из вашего браузера, пошаговая инструкция есть в настройках трекера. Подробнее:
  [nnmclub](docs/features/nnmclub-user.md).

**Торрент-клиенты:** Transmission, Deluge, qBittorrent, uTorrent или просто папка для `.torrent`.

**Уведомления:** Telegram, e-mail, Pushover, Pushbullet, PushAll.

## Запуск в Docker

Образ собирает GitLab CI и публикует в приватный реестр `gitlab.zanket.com:5050/kevin/monitorrent`
(только amd64). Все настройки и раздачи хранятся в одном файле SQLite, его нужно вынести из контейнера.

```bash
docker login gitlab.zanket.com:5050
mkdir -p monitorrent && touch monitorrent/monitorrent.db
```

`docker-compose.yaml`:

```yaml
services:
  monitorrent:
    container_name: monitorrent
    image: gitlab.zanket.com:5050/kevin/monitorrent:develop   # или :latest — последний релиз
    pull_policy: always
    ports:
      - 127.0.0.1:6687:6687   # наружу — только через reverse proxy
    volumes:
      - ./monitorrent/monitorrent.db:/var/www/monitorrent/monitorrent.db
    restart: always
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:6687/login', timeout=5).status == 200 else 1)"]
      interval: 30s
      timeout: 10s
      retries: 3
      start_period: 30s
```

```bash
docker compose up -d
```

Интерфейс откроется на `http://localhost:6687`. Пароль по умолчанию — **monitorrent**, смените его
сразу в настройках.

### Обновление

```bash
cp -p monitorrent/monitorrent.db monitorrent/monitorrent.db.bak-$(date +%Y%m%d)
docker compose pull && docker compose up -d
```

Миграции схемы базы выполняются сами при старте. Копия базы нужна для отката: старый образ
(`:<short sha>`) может не понять обновлённую схему.

## Настройки запуска

| `config.py` | Аргумент | Переменная окружения | По умолчанию | Что задаёт |
|---|---|---|---|---|
| `debug` | `--debug` | `MONITORRENT_DEBUG` | `False` | Режим отладки, ключ подписи cookie постоянный |
| `ip` | `--ip` | `MONITORRENT_IP` | `0.0.0.0` | Интерфейс |
| `port` | `--port` | `MONITORRENT_PORT` | `6687` | Порт |
| `db_path` | `--db-path` | `MONITORRENT_DB_PATH` | `monitorrent.db` | Путь к базе SQLite |
| `playwright_timeout` | `--playwright-timeout` | `MONITORRENT_PLAYWRIGHT_TIMEOUT` | `60000` | Таймаут Playwright для lostfilm, мс |
| `cloudflare_timeout` | `--cloudflare-timeout` | `MONITORRENT_CLOUDFLARE_TIMEOUT` | `300000` | Сколько живёт окно проверки Cloudflare, мс |
| | `--config` | | `config.py` | Путь к файлу настроек |

Приоритет: аргументы командной строки, затем переменные окружения, затем `config.py`. `config.py` —
обычный Python-файл с переменными: `debug = True`, `ip = '127.0.0.1'`.

## Установка без Docker

Нужен Python 3.10+ (образ и CI используют 3.15).

```bash
docker build --target export -o out .   # кладёт out/monitorrent-<версия>.zip
# распаковать zip в папку monitorrent, затем в ней:
pip install -r requirements.txt
playwright install --with-deps firefox
python server.py
```

Установщика для Windows нет: его собирал AppVeyor, а он удалён вместе с остальным старым CI.

## Разработка

Нужны Python 3.10+ и Node.js 24+ (сборка в Docker использует 26).

```bash
git clone https://gitlab.zanket.com/kevin/monitorrent.git && cd monitorrent
pip install -r requirements-dev.txt
npm install
npx gulp            # собирает webapp/
python server.py
```

`npx gulp watch` пересобирает фронтенд при изменениях, `npx gulp release` собирает `dist/` и zip.

### Фронтенд (gulp 5): грабли

- gulp 5 по умолчанию читает файлы как utf-8. Задачи, копирующие бинарные файлы (png, ico, вход
  для zip), передают `encoding: false`; без этого картинки бьются.
- Версии плагинов закреплены точно в `package.json`, lock-файла нет. `gulp-zip` остаётся на 5.x:
  6.x — только ESM, его не подключить через `require`.
- `gulp-angular-templatecache` 3 на gulp 5 кладёт шаблоны с ключом `/controllers/...`, а приложение
  запрашивает `controllers/...`. Ведущий слэш убирает `transformUrl`. Без него сборка проходит, но
  каждая страница падает с `$compile:tpload ... 404`. После правок сборки шаблонов проверьте ключи:
  `grep -o 'put("[^"]*\.html"' webapp/scripts/monitorrent.js` — пути без `/` в начале.

### Тесты

```bash
python -m pytest -q tests
```

- `tests/known_failures.txt` — тесты, сломанные ещё до 1.5.0: устаревшие VCR-кассеты и моки страниц
  трекеров, которые с тех пор изменились (перезапись требует живых аккаунтов). `tests/conftest.py`
  помечает их `xfail(strict=False)`, поэтому **любое другое падение — регрессия**, и CI красный.
  Починили тест — уберите строку.
- `tests_functional/test_lostfilmtracker_parse_all_series.py` падает намеренно (`pytest.fail` в первой
  строке, страницы, которую он обходил, больше нет). CI запускает только `tests/`.
- Кассеты хранят тела ответов в gzip. В urllib3 2.x заглушка vcrpy не распаковывается, а urllib3
  сверяет записанный (сжатый) `Content-Length`, поэтому `tests/__init__.py` распаковывает тела при
  создании заглушки. Это должно остаться на уровне заглушки: хелперы трекеров (`*_helper.py`)
  распаковывают и запаковывают тела в хуках кассет.
- `ReadContentMixin.read_content` открывает фикстуры с `newline=''`, как раньше `codecs.open`: иначе
  `\r\n` в записанных страницах превратится в `\n`, и тесты парсинга начнут расходиться.
- requests_mock не кладёт cookie из ответа в банку `Session`; код, который читает cookie после
  запроса, берёт их и из `response.cookies`.
- Предупреждений об устаревании из нашего кода нет. Осталось одно, внутри SQLAlchemy 1.3
  (`utcfromtimestamp`), оно уйдёт только с обновлением SQLAlchemy.

### Зависимости и REST

- REST работает на falcon 4. `create_api()` возвращает умолчания falcon 1.4
  (`strip_url_path_trailing_slash`, `auto_parse_qs_csv`, `keep_blank_qs_values=False`), на которые
  опирается фронтенд: без них молча меняется разбор URL и query string. Аргументы `HTTPError` —
  только именованные.
- `falcon.testing.TestBase` больше нет; в `tests/__init__.py` лежит его порт с тем же контрактом
  `srmock` / `simulate_request`, на нём все REST-тесты.
- Закреплены намеренно: `SQLAlchemy==1.3.24` (2.x — переписывание слоя данных), `alembic==1.13.3`
  (последняя ветка с поддержкой SQLAlchemy 1.3), `itsdangerous==1.1.0` (в 2.x удалён
  `JSONWebSignatureSerializer`, которым подписана cookie авторизации). `SQLAlchemy-Enum34` убран:
  встроенный `sqlalchemy.Enum(Status)` хранит значения по имени, как `EnumType(by_name=True)`, так что
  схема и данные не изменились.
- API описан в `swagger.yaml`.

### Образ

Базовые образы: `python:3.15-slim-trixie` (runtime, с Playwright Firefox), `node:26-trixie-slim`
(сборка фронтенда), `debian:trixie-slim` (загрузка шрифтов). Шрифтов Ubuntu нет в пакетах Debian:
Dockerfile скачивает их из пула Ubuntu по https и сверяет sha256. Меняете имена файлов — меняйте и
суммы. Стадия `export` содержит только релизный zip.

## Репозитории

`origin` при push отправляет в оба репозитория сразу: GitLab (по https) и GitHub
(`git@github.com:kevinblo/monitorrent.git`, по SSH-ключу). Для чтения используется GitLab. Если на
машине нет ключа для GitHub, `git push` дойдёт до GitLab и упадёт на втором адресе.

```bash
git remote set-url --add --push origin https://gitlab.zanket.com/kevin/monitorrent.git
git remote set-url --add --push origin git@github.com:kevinblo/monitorrent.git
```

## CI и релиз

GitLab CI (`.gitlab-ci.yml`) устроен по образцу других проектов zanket (extmoney, reg.zanket.com).
Travis и AppVeyor удалены.

| Задача | Стадия | Когда | Что делает |
|---|---|---|---|
| `version:check` | test | всегда | версия в `package.json` равна `monitorrent.__version__`; на теге обе равны тегу |
| `python:test` | test | всегда | pytest с покрытием, блокирующая |
| `python:audit` | test | всегда | `pip-audit -r requirements.txt`, только информирует (`allow_failure`) |
| `docker:build` | build | `develop`, `master`, теги | собирает `Dockerfile` и публикует в реестр |

Теги образа: всегда `:<short sha>` для отката; тег релиза `X.Y.Z` → `:X.Y.Z`; `master` → `:master` и
`:latest`; `develop` → `:develop`. Ветки в правилах названы явно: ветка по умолчанию — `develop`,
поэтому проверка `$CI_DEFAULT_BRANCH` никогда не совпала бы с `master`.

Что нужно на стороне GitLab:

- Раннер с доступом к Docker хоста (`DOCKER_HOST=unix:///var/run/docker.sock`), тот же, что у extmoney.
- Переменные `DOCKER_REGISTRY_USER` / `DOCKER_REGISTRY_PASS` с правом push в реестр. Они заданы на
  уровне инстанса: в настройках проекта их не видно, но в задачи они приходят.
- `IMAGE` в `.gitlab-ci.yml` прописан явно, не через `$CI_REGISTRY_IMAGE`; при переезде проекта
  поменяйте его.
- Задачи не загружают артефакты (в том числе отчёт junit): загрузка артефактов на gitlab.zanket.com
  отвечает 404 и делает зелёную задачу красной. Покрытие GitLab всё равно берёт из лога.

Релиз: поднять версию **в двух местах** (`package.json` и `monitorrent/__init__.py`), влить в
`master`, поставить тег `X.Y.Z` без префикса `v`: проверка новых версий и `version:check` сравнивают
его буквально.

## Безопасность

Изменено в 1.5.0:

- Уведомления по e-mail проверяют сертификат SMTP-сервера (SSL и STARTTLS) по системному хранилищу.
  Сервер с самоподписанным сертификатом теперь не принимает письма, а не принимается молча.
- `PUT /api/settings/execute` принимает только положительный целый `interval`: `0`, отрицательные
  числа и `true` раньше превращали планировщик в бесконечный цикл.
- Обход Cloudflare для lostfilm сдаётся через `playwright_timeout`, а не крутится вечно, блокируя
  остальные проверки.
- Окно проверки Cloudflare доступно только после входа, открывает только адрес, заданный плагином,
  пускает лишь на хосты трекера и Cloudflare и закрывается через `cloudflare_timeout`.
- Пароли сравниваются за постоянное время; статические файлы нельзя отдать из-за пределов их папки.

Известно, но **не исправлено** (нужно решение о поведении или миграции данных):

- Пароль по умолчанию `monitorrent`, сервер слушает `0.0.0.0`. Смените пароль или привяжите к
  `127.0.0.1` за reverse proxy. Ограничения числа попыток входа нет.
- `--debug` / `MONITORRENT_DEBUG` использует постоянный ключ подписи cookie: не включайте его на
  доступном из сети экземпляре.
- `GET /api/notifiers/{name}` отдаёт секреты уведомлений (пароль SMTP, токены ботов) любому вошедшему
  клиенту; на этом построен интерфейс настроек.
- Пароли администратора, трекеров, клиентов и уведомлений, а также cookie трекеров хранятся в
  `monitorrent.db` открытым текстом. Защищайте файл и его копии.
- Cookie сессии не истекает, переживает смену пароля до перезапуска и не имеет атрибута `SameSite`.
- Контейнер работает от root. Переход на обычного пользователя требует инструкции по миграции для
  уже смонтированных `monitorrent.db`, принадлежащих root.
- Фронтенд загружает jQuery 1.11 и AngularJS 1.5 с CDN без SRI.

## Скриншоты

Скриншоты из исходного проекта, текущий интерфейс может немного отличаться.

### Главная
![Главная](https://cloud.githubusercontent.com/assets/705754/16707713/059fad8a-45e1-11e6-926f-acd3cc42a613.png)

### Настройки
![Настройки](https://cloud.githubusercontent.com/assets/705754/16707717/200ba9b2-45e1-11e6-91a5-17392ee3d81a.png)

### Качество для lostfilm.tv
![Качество lostfilm](https://cloud.githubusercontent.com/assets/705754/16707721/4d03df34-45e1-11e6-8e54-8df4b24236e6.png)

### Торрент-клиенты
![Торрент-клиенты](https://cloud.githubusercontent.com/assets/705754/16707722/65da3d1e-45e1-11e6-849a-bf513ed22da1.png)

### Подключение к Transmission
![Transmission](https://cloud.githubusercontent.com/assets/705754/16707729/978939c8-45e1-11e6-98b2-3608784e627b.png)

### Добавление раздачи
![Добавление раздачи](https://cloud.githubusercontent.com/assets/705754/16707732/a4e0a868-45e1-11e6-99ed-5178a4d3e52a.png)
