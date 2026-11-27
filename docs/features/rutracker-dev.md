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
  `dl.php`, сравнить info_hash), `is_cloudflare_challenge`.
- Окно проверки Cloudflare: `monitorrent/cloudflare.py`, `monitorrent/rest/cloudflare.py`,
  `src/directives/mtCloudflareChallenge/`; описание — [cloudflare-dev.md](cloudflare-dev.md).
- Тесты: `tests/plugins/trackers/rutracker/`, `tests/plugins/trackers/test_tracker_base.py`
  (`test_is_cloudflare_challenge`), `tests/test_cloudflare.py`, `tests/rest/test_api_cloudflare.py`.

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
- Проверку проходит человек в окне **Cloudflare check**: серверный Playwright Firefox открывает
  `login.php`, UI показывает его кадры и передаёт клики/клавиши, затем monitorrent забирает
  `cf_clearance` и User-Agent. Устройство и ограничения — [cloudflare-dev.md](cloudflare-dev.md).
  Автоматического обхода нет: challenge решает пользователь.
- Резервный путь — **Cloudflare cookie**: пользователь проходит проверку в своём браузере и
  переносит `cf_clearance`. `validate_cloudflare_credentials` проверяет его запросом к
  `privmsg.php` через `cloudflare_verify_url` и сохраняет только при успехе. Работает лишь при
  совпадении внешнего IP браузера и сервера.
- `extract_cloudflare_credentials_and_headers` (общий с lostfilm) для rutracker больше не
  вызывается. Он ждал селектор `.left-side > .menu` из вёрстки lostfilm и на rutracker висел до
  таймаута.
- Официальный API (`api.rutracker.cc/v1/get_tor_hash`) мог бы заменить проверку изменений без
  входа, но на 05.11.2026 отвечает `{"error":{"code":1,"text":"Temporarily disabled"}}`.

## Грабли

- `cf_clearance` привязан к IP и User-Agent, а иногда и к TLS-отпечатку. Поэтому `verify()`,
  `parse_url()` и `_prepare_request()` обязаны передавать сохранённые `headers` и объединённые
  куки (`cf_clearance` + `bb_session`). Если убрать это, после успешной проверки запросы снова
  получат challenge.
- `RutrackerPlugin.login` глушит любые неожиданные исключения в `LoginResult.Unknown` без лога;
  challenge при этом логируется отдельно.
- `RutrackerPlugin.save_cloudflare_credentials` может создать строку учётки с пустыми
  логином/паролем, если пользователь сначала прошёл проверку, а потом сохранил настройки. Это
  нормально: `login()` вернёт `CredentialsNotSpecified` до заполнения.

## 05.11.2026 — окно ручной проверки Cloudflare

Добавлено окно **Cloudflare check** с серверным браузером и сохранение `cf_clearance`/User-Agent.
Rutracker теперь использует сохранённые headers/cookies в verify, parse и download; старый
автоматический обход для rutracker отключён, а сообщения о challenge пишутся в stdout
(`log.warning`) и содержат подсказку открыть проверку.

## 05.11.2026 — распознавание Cloudflare challenge

`verify()` больше не принимает challenge за живую сессию; вход и скачивание при challenge пишут в
журнал понятную причину вместо «Credentials valid» / «Status: 403». Добавлены
`is_cloudflare_challenge` и `LoginResult.CloudflareChallenge`.

## 27.11.2026 — вход не перезаписывает пропуск Cloudflare

`RutrackerPlugin.login` после успешного входа больше не пишет `headers/cookies` в учётку. Он сам их
только читал из этой строки, а запись копии, взятой до POST, затирала `cf_clearance`, который окно
проверки или импорт cookie успели сохранить за время входа. Пишутся только `uid` и `bb_data`.
