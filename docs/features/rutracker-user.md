# Трекер rutracker.org

monitorrent следит за раздачами rutracker.org: периодически скачивает торрент-файл раздачи и, если
он изменился (добавили серии, перезалили), передаёт новый торрент в торрент-клиент.

## Что настроить

1. **Настройки → Трекеры → rutracker.org**: логин и пароль от rutracker. Без них раздачи не
   проверяются — rutracker отдаёт торрент-файлы только вошедшим пользователям.
2. **Добавить раздачу**: вставьте ссылку вида `https://rutracker.org/forum/viewtopic.php?t=<номер>`.
   monitorrent подставит название раздачи из её заголовка.

## Что видно в журнале проверки

- «Credentials/Settings are valid» — вход в порядке, дальше идёт проверка раздач.
- «Can't login: Incorrent login/password» — неверный логин или пароль.
- «Can't login: Tracker answers with a Cloudflare anti-bot check, automatic access is blocked» —
  rutracker закрыл вход проверкой «Я не робот» от Cloudflare. monitorrent её не проходит; пока
  проверка включена для вашего сервера, раздачи rutracker не обновляются.
- «Can't download url: tracker answers with a Cloudflare anti-bot check» — то же самое, но на
  этапе скачивания торрент-файла.

## Чего система не умеет

- Проходить проверку Cloudflare «Just a moment...». Включает её сам rutracker, и решает он по
  адресу сервера: с одного сервера проверки может не быть, с другого — есть всегда.
- Добавлять раздачу, если страница раздачи закрыта такой проверкой: название не определится.
