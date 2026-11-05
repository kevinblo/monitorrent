# rutracker.org — разработчику

Пользовательская статья: [rutracker-user.md](rutracker-user.md).

## Из чего состоит

- `monitorrent/plugins/trackers/rutracker.py` — `RutrackerTracker` (HTTP: вход, проверка сессии,
  разбор ссылки, URL скачивания) и `RutrackerPlugin` (учётка в БД, `ExecuteWithHashChangeMixin`).
- Таблицы `rutracker_credentials` (`username`, `password`, `uid`, `bb_data` — значение cookie
  `bb_session`, `cookies`/`headers` — JSON, что вернул обход Cloudflare) и `rutracker_topics`
  (`hash` последнего скачанного торрента).
- Общие части в `monitorrent/plugins/trackers/__init__.py`: `WithCredentialsMixin._execute_login`
  (verify → login → запись в журнал Execute), `ExecuteWithHashChangeMixin.execute` (скачать
  `dl.php`, сравнить info_hash), `is_cloudflare_challenge`, `extract_cloudflare_credentials_and_headers`.
- Тесты: `tests/plugins/trackers/rutracker/`, `tests/plugins/trackers/test_tracker_base.py`
  (`test_is_cloudflare_challenge`).

## Как проходит проверка

1. `verify()`: GET `privmsg.php?folder=inbox` с `bb_session`. Сессия жива, если ответ остался на том
   же URL (иначе rutracker редиректит на логин).
2. Если нет — `login()`: POST `login.php` в windows-1251, при успехе rutracker ставит `bb_session`,
   из него берётся `uid`.
3. Скачивание: POST `dl.php?t=<id>` с `bb_session`, сравнение info_hash с `rutracker_topics.hash`.

## Cloudflare

rutracker отдаёт часть страниц через Cloudflare managed challenge: 403 с телом «Just a moment...»
и заголовком `cf-mitigated: challenge`. Включено выборочно и по IP: главная `forum/index.php`
отвечает 200, а `login.php`, `privmsg.php`, `viewtopic.php` — challenge (проверено и с dev-машины,
и с прода).

- Шаг 1 ломался тихо: challenge-ответ не редиректит, URL совпадает с `profile_page`, и `verify()`
  считал «Credentials valid». Поэтому `verify()` сначала проверяет `is_cloudflare_challenge` и
  возвращает `False`; `login()` на challenge кидает код 3 → `LoginResult.CloudflareChallenge`,
  который `_execute_login` пишет в журнал.
- `is_cloudflare_challenge` требует 403/503 **и** признак challenge (заголовок или маркер в теле):
  просто 403 — это другой отказ, его не надо выдавать за Cloudflare.
- `extract_cloudflare_credentials_and_headers` вызывается только для `index.php`, где challenge нет,
  и ждёт селектор `.left-side > .menu` — он из вёрстки lostfilm, у rutracker его нет. То есть для
  rutracker этот обход не работает в принципе. Чинить его (автоматическое или «ручное через
  окно на сервере» прохождение challenge) решено **не** делать: это обход антибот-защиты трекера.
- Официальный API (`api.rutracker.cc/v1/get_tor_hash`) мог бы заменить проверку изменений без
  входа, но на 05.11.2026 отвечает `{"error":{"code":1,"text":"Temporarily disabled"}}`.

## Грабли

- `login()` после `_update_headers_and_cookies` шлёт POST с исходными `headers/cookies`, а не с
  обновлёнными `self.headers/self.cookies`; `verify()` и скачивание их не передают вовсе.
  Пока Cloudflare-обход для rutracker не работает, это ни на что не влияет.
- `RutrackerPlugin.login` глушит любые неожиданные исключения в `LoginResult.Unknown` без лога.

## 05.11.2026 — распознавание Cloudflare challenge

`verify()` больше не принимает challenge за живую сессию; вход и скачивание при challenge пишут в
журнал понятную причину вместо «Credentials valid» / «Status: 403». Добавлены
`is_cloudflare_challenge` и `LoginResult.CloudflareChallenge`.
