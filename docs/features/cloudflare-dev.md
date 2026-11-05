# Ручная проверка Cloudflare — разработчику

Пользовательская статья: [cloudflare-user.md](cloudflare-user.md).

## Из чего состоит

- `monitorrent/cloudflare.py` — `CloudflareChallengeSession` (поток с Playwright Firefox,
  скриншоты, очередь ввода, сбор cookies/заголовков) и `CloudflareChallengeManager`
  (не больше одной сессии на трекер, лимит сессий, остановка).
- `monitorrent/rest/cloudflare.py` — REST-ресурсы старта, статуса, кадра, ввода и отмены.
- `server.py` — создаёт менеджер, регистрирует маршруты, останавливает сессии при завершении.
- `src/services/CloudflareService.js`, `src/directives/mtCloudflareChallenge/` — диалог с
  кадром, форма переноса cookie и кнопки в настройках трекера.
- `monitorrent/plugins/trackers/rutracker.py` — `cloudflare_challenge_url`,
  `save_cloudflare_credentials`, использование сохранённых `headers/cookies`.
- Тесты: `tests/test_cloudflare.py`, `tests/rest/test_api_cloudflare.py`,
  `tests/plugins/trackers/rutracker/`.

## Зачем серверный браузер

`cf_clearance`, который выдаёт Cloudflare, привязан к IP и User-Agent. Если открыть проверку в
браузере пользователя, а запросы делать с сервера, пропуск не подойдёт (другой IP и часто другой
User-Agent). Поэтому браузер запускается на сервере: он видит rutracker с того же IP, что и
`requests`, а мы сохраняем его User-Agent и куки.

Отвергнутые варианты:

- **Вставка cookie вручную.** Проще, но требует DevTools и совпадения IP; на удалённом сервере не
  работает.
- **Обычное окно браузера на десктопе сервера.** В Docker нет X11, а сервер часто без графической
  сессии.
- **Автоматическое решение challenge.** Cloudflare для того и сделан, чтобы его решал человек;
  автоматический обход здесь сознательно не делается.

## Поток

1. `POST /api/trackers/{tracker}/cloudflare` проверяет, что плагин объявил
   `cloudflare_challenge_url`, и запускает сессию.
2. Браузер идёт на `https://rutracker.org/forum/login.php`; навигация разрешена только на
   `rutracker.org`, `www.rutracker.org` и `challenges.cloudflare.com`.
3. UI опрашивает `GET .../{session_id}`, забирает кадры из `GET .../frame`, отправляет
   `POST .../input` (`click`, `key`, `text`, `scroll`).
4. Когда в контексте появляется `cf_clearance`, сессия читает куки домена и заголовки, вызывает
   `RutrackerPlugin.save_cloudflare_credentials`, ставит статус `solved` и закрывает браузер.
5. `DELETE .../{session_id}` отменяет сессию. Сессия также завершается по
   `cloudflare_timeout` (по умолчанию 300000 мс).

Статусы: `starting`, `pending`, `solved`, `not_needed`, `expired`, `failed`, `cancelled`.
`not_needed` — страница открылась без challenge и без нового `cf_clearance`.

## Rutracker

- `verify()`, `parse_url()` и скачивание теперь передают сохранённые `headers` и объединённые куки
  (`cf_clearance` + `bb_session`).
- `login()` больше не вызывает старый `extract_cloudflare_credentials_and_headers`: тот ждал
  селектор lostfilm и для rutracker висел до таймаута. Вместо него используется пропуск из
  диалога.
- `save_cloudflare_credentials` пишет `headers/cookies` в `rutracker_credentials`. Если строки
  учётки ещё нет, создаётся строка с пустыми логином/паролем — позже её заполнит обычное
  сохранение настроек.

## Ручной перенос cookie

Резервный путь, когда серверный браузер показывает challenge, но не реагирует на ввод:
`POST /api/trackers/{tracker}/cloudflare-cookie` принимает `cf_clearance`, необязательный
`__cf_bm`, `user_agent` и необязательный `accept_language`.

- Плагин объявляет `validate_cloudflare_credentials` и `cloudflare_verify_url`
  (`privmsg.php?folder=inbox`).
- Перед сохранением выполняется GET с этими заголовками и куками; если
  `is_cloudflare_challenge` всё ещё true, возвращается 400. Так отсекаются истёкшие cookie и
  cookie, выданные для другого IP/User-Agent.
- После сохранения эндпоинт сразу вызывает `plugin.login()`. Иначе `Check` падал бы, потому что
  `verify()` требует `uid` и `bb_session`, а они появляются только после входа. Ответ содержит
  `login_ok` и текст `login`; UI показывает причину, если вход не удался.
- Сохраняются только `cf_clearance` и `__cf_bm`; произвольные cookie и заголовки клиент передать
  не может. Значения ограничены по длине.
- Метод требует, чтобы браузер пользователя и сервер имели один внешний IP. Для удалённого
  сервера он не подходит — это сказано в UI и в пользовательской статье.

## Безопасность

- Все маршруты под существующей авторизацией; URL challenge задаёт плагин, клиент его не
  передаёт.
- Навигация ограничена списком доменов, поэтому браузер нельзя использовать как открытый прокси
  во внутреннюю сеть.
- Не больше одной сессии на трекер и общего лимита сессий; ввод ограничен по длине и количеству,
  координаты зажимаются в размер окна.
- Таймаут закрывает браузер, если пользователь закрыл вкладку и не отменил сессию.

## Грабли

- `cf_clearance` может быть привязан не только к IP и User-Agent, но и к TLS-отпечатку браузера.
  Если после успешной проверки `requests` всё равно получает challenge, придётся выполнять
  login/download через сетевой стек того же Playwright-контекста или `curl_cffi`; текущая
  реализация на это не рассчитана.
- Headless Firefox Cloudflare может не пропустить. Тогда окно дойдёт до `expired`; это
  ограничение браузера, а не логики сессии.
- Playwright sync API нельзя трогать из разных потоков: все обращения к `page/context` идут
  только внутри потока сессии, наружу отдаются снимок статуса и последний кадр под локом.
- Куки фильтруются по домену трекера, чтобы не сохранять `cf_clearance` для
  `challenges.cloudflare.com`.
- Если указан прокси, Playwright получает его через `normalize_proxy`; без этого пропуск был бы
  привязан к другому IP.
- Пробел (`event.key === ' '`) раньше уходил в `keyboard.type(' ')` и не переключал чекбокс.
  Теперь он отправляется как `keyboard.press('Space')`.
- В контекст Playwright добавлен init-script, убирающий `navigator.webdriver`: Cloudflare может
  показывать форму, но игнорировать ввод в браузере, который представляется автоматизированным.
  Это совместимость с ручным прохождением, а не автоматическое решение challenge; если Cloudflare
  всё равно не принимает браузер, остаётся перенос cookie.
- `input_count` в статусе сессии показывает, сколько событий ввода дошло до сервера. Если он
  растёт, а страница не реагирует — проблема на стороне Cloudflare/браузера, а не UI.

## 05.11.2026 — форма переноса cookie

Добавлен `POST /api/trackers/{tracker}/cloudflare-cookie` с проверкой cookie реальным запросом к
`privmsg.php`. После сохранения сразу выполняется `login()`, чтобы `Check` не падал на пустых
`uid`/`bb_session`. UI получил кнопку **Cloudflare cookie** и инструкцию; пробел в серверном
браузере теперь нажимается, а не печатается. В браузер добавлен обход `navigator.webdriver` и
счётчик дошедших событий ввода.

## 05.11.2026 — окно ручной проверки

Добавлены серверный Playwright-браузер, REST-эндпоинты, диалог в настройках трекера и сохранение
`cf_clearance`/User-Agent. Rutracker начал использовать сохранённые headers/cookies в verify,
parse и download; старый автоматический обход для rutracker отключён. Сообщения о challenge
теперь пишутся в stdout (`log.warning`) и содержат подсказку открыть **Cloudflare check**.
