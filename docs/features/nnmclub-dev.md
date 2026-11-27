Пользовательская статья: [nnmclub-user.md](nnmclub-user.md)

# nnmclub.to — для разработчика

## Из чего состоит

- `monitorrent/plugins/trackers/nnmclub.py` — трекер и плагин; `NnmClubCredentials.autologin`
  хранит cookie `phpbb2mysql_4_data`; `upgrade()` добавляет колонку в старые базы.
- `NnmClubTracker.login_with_autologin` — открывает сессию по cookie; `NnmClubPlugin.import_session_cookie`
  проверяет и сохраняет cookie из UI.
- `monitorrent/rest/trackers.py` — `TrackerSessionCookie`, `POST /api/trackers/{tracker}/session-cookie`
  (`{"cookie": "..."}`); `GET /api/trackers/{tracker}` отдаёт `session_cookie` (имя cookie, URL входа,
  домен) для текста диалога. Эндпоинт общий: подходит любому плагину с `import_session_cookie` и
  атрибутом `session_cookie`.
- `src/directives/mtSessionCookie/` — диалог; кнопка **Session cookie** в `mtTrackerSettings`.
- Описание эндпоинта — `swagger.yaml`.
- Тесты: `tests/plugins/trackers/tests_nnmclub/test_nnmclub_session_cookie.py`,
  `tests/rest/test_api_session_cookie.py`.

## Почему так

- С 11.2026 форма `login.php` содержит Cloudflare Turnstile. Без токена капчи сайт на любой
  POST отвечает «Вы ввели неверный код подтверждения», cookie не выдаёт. Скрытое поле `code`
  в форме — не токен капчи, его отправка ничего не меняет (проверено). Решать капчу автоматически
  не стали: это обход защиты от ботов.
- Переносится именно `phpbb2mysql_4_data`, а не `phpbb2mysql_4_sid`. phpBB2 привязывает сессию к
  IP клиента, поэтому sid из браузера с сервера не работает. Ключ автовхода (`autologinid` внутри
  data) к IP не привязан: по нему форум сам заводит новую сессию для нашего IP. Поэтому этот путь
  годится и для удалённого сервера, в отличие от переноса `cf_clearance` у rutracker.
- Cookie хранится постоянно, и `login()` сначала пробует его, потом пароль. Так истёкший sid
  восстанавливается без участия пользователя, пока жив ключ автовхода.
- `verify()` больше не требует логина и пароля: у сессии, импортированной из cookie, их нет.
  Строка учётки создаётся с пустыми `username/password` (они — первичный ключ); обычное сохранение
  настроек заполнит их в той же строке.
- Значение без `%` (некоторые просмотрщики показывают раскодированное `a:2:{...}`) кодируется
  перед отправкой: форум ждёт url-encoded строку, а `;` и `"` сломали бы заголовок Cookie.

## Грабли

- requests_mock не кладёт cookie из ответа в банку `Session`, поэтому sid читается и из
  `response.cookies`, и из `session.cookies`. Если убрать первое, тесты упадут; если второе —
  потеряются cookie, выставленные на редиректе.
- `LoginResult.CaptchaRequired` выводится в журнал с `login_hint` плагина, чтобы пользователь
  знал, где нажать **Session cookie**.
- Старые VCR-кассеты `test_nnmclub*` записаны до капчи; живой вход по паролю они не проверяют.

## Ограничения

- Капча не проходится; без cookie трекер не работает. Если nnmclub начнёт ротировать ключ
  автовхода, обновлённое значение сохраняется после каждого входа по cookie.
- Длина cookie — до 4096 символов (лимит браузеров на одну cookie).

## 27.11.2026 — проверка ссылок и инструкция

`parse_url` не принимал ссылки `http://`: сайт отвечает 302 на https, а код ждал ровно 200
(`allow_redirects=False`). Теперь `get_url` сразу ставит https, редиректы разрешены, но ответ,
ушедший с `/forum/viewtopic.php` (закрытая тема → `login.php`), считается отказом. Запрос идёт с
сохранённой сессией, чтобы открывались закрытые темы. Каждая причина отказа пишется в stdout
(`nnmclub: …`), а `TrackersManager.prepare_add_topic` логирует ссылку, которую не разобрал ни один
плагин. Кассеты `test_parse_url*` переведены на https (ответы те же). В настройках трекера
под кнопками — пошаговая инструкция по cookie (по-русски, как и остальной текст для этого
пользователя).

## 27.11.2026 — вход по cookie сессии

Вход по паролю перестал работать из-за Turnstile в форме входа. Добавлены импорт
`phpbb2mysql_4_data`, хранение ключа автовхода, вход по нему, распознавание капчи
(`LoginResult.CaptchaRequired`) вместо «неверный пароль», общий эндпоинт `session-cookie` и диалог.
