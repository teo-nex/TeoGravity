# Проверка и границы

## Linux и Windows x64 CLI · 2026-12-18

- На Linux (Ubuntu 24.04, pc-xeon, NetBird) `configure → cli-install → doctor --network → cli -- --version` прошли: установлен официальный CLI 1.6.0, VPS-выход NL/TLS 1.3, версия ответила `1.6.0`.
- На Windows 10 x64 (pc-forge, NetBird) те же шаги прошли: установлен `%LOCALAPPDATA%\teogravity\cli\agy.exe` 1.6.0 (receipt SHA-256 `74f83a9d…98a054`, archive SHA-512 `46ee993d…881d130`), `doctor --network` дал NL/TLS 1.2, `cli -- --version` через VPS ответил `1.6.0`, `--help` показал штатные команды голосового CLI. GUI/вход и генерация модели не проверялись; это CLI-маршрут.
- Windows использует Git for Windows `ssh.exe` (или системный OpenSSH), если он есть; для VPS-алиаса нужен рабочий ключ в `~/.ssh/config` и `known_hosts`.

Дата: 2026-11-28. Этот файл описывает конкретный исходный Mac, а не результат для всех пользователей.

## Optional Linux x64 eligibility patch

- On 2026-11-28, the installed Linux x64 CLI 1.5.19 was patched locally: four bytes at file offset `0x0a2340b2`, from `80 79 08 00` to `48 85 c9 90`. The backup SHA-256 matches `original_sha256` in `supported-builds.json`; the changed executable matches `patched_sha256`. Every byte outside that range was compared and remained unchanged; executable permissions remained present.
- The patched CLI process started through the existing SSH SOCKS launcher in a separate terminal. A completed model response and server eligibility after this change have not been verified.
- These observations concern the local executable patch. The `cli-patch` / `--restore` implementation was additionally exercised locally with synthetic pinned files (apply, backup integrity, permissions, restore, idempotence, refusal of unknown hashes); the real pinned binary path is covered by the recorded hash checks above. Its checks reject unknown hashes and verify both the backup and staged replacement before replacing the target.
- On 2026-12-22, the official Linux x64 CLI **1.6.2** archive from `supported-builds.json` was downloaded and its SHA-512 verified; the extracted executable matched the pinned `original_sha256` `d44ab3fb5911bb0d5cf11ec64b53c6bb5f53d2958b01431c99ab3c3750052fab`. Two local eligibility branches were patched: `0x0e0109f2` and `0x0e026fb4`, each from `80 79 08 00` to `48 85 c9 90`, producing `patched_sha256` `eed9791630c4ff95fcfe51226ded39d62988e250f2f4e292a48e76a2bd191bdd`. The staged copy reported `--version` 1.6.2, answered ACP `initialize` as 1.6.2, and returned `OK162` to a `--print` prompt using the existing logged-in profile without an eligibility screen or re-login. A fresh OAuth flow and server-side eligibility change were not verified.

## Основной официальный CLI

- Закреплённый CLI 1.5.19 скачан из официального архива. SHA-512 и оригинальная подпись Google проверены; бинарник не изменялся.
- Через новый launcher команда `--version` завершилась с `1.5.19`; SSH-выход показал NL и TLS 1.3. Штатный `--help` прочитан отдельно.
- Обычный интерактивный запуск в PTY показал штатное приветствие и выбор цветовой схемы. CLI сообщил, что вход ещё не выполнен. После SIGTERM launcher закрыл свой CLI и SOCKS-порт; модельный запрос не отправлялся.
- Основной запускатель вызывает сам CLI без `--agent` и headless-режима; соответствующие флаги отклоняются. Переменные API-ключей и сторонних API endpoints не передаются дочернему процессу.
- 26 offline-тестов проходят: дополнительно проверяются аргументы CLI, отсутствие API fallback в окружении, отказ при изменении бинарника, запрет непроверенного resume и контракт quota hook.
- Завершённая генерация через новый CLI и изменение квоты до/после пока не проверены. Устранение множителя ×4 не заявляется; старый успешный desktop-эксперимент не заменяет проверку CLI.
- После чтения issue #1890 добавлен проектный PreToolUse hook против custom-субагентов. Прямой запуск его зарегистрированного обработчика проверен на builtin/custom/mixed/malformed payload. Загрузка hook в TUI и событие настоящего tool call требуют отдельной проверки после входа; unit-тесты её не заменяют.

## Исходный эксперимент

- Официальный App 2.41.2 arm64 (execution ID `6477684595884032`, SHA-256 DMG `60356ef7…382ae4`, SHA-256 language_server `1967ddff…91a28f4`) сохранён без изменений, строгая проверка подписи Google прошла.
- Подготовлена отдельная копия `~/Applications/TeoGravity-2.41.2.app`: изменены 25 локальных eligibility-полей и 1 имя переменной прокси (SHA-256 language_server `42ad327b…bb07d62`); language_server и внешняя копия подписаны ad hoc, `codesign --verify --deep --strict` прошёл.
- `doctor --network` подтвердил подпись копии, совпадение receipt и сетевой выход через собственный VPS (NL, TLS 1.3). Реальный вход и генерация с новым профилем требуют действий владельца аккаунта.
- Добавление disable-library-validation только у внешней копии позволило прямой запуск executable. Нормальный Finder-запуск оставался с ошибкой -10810, поэтому используется launcher.
- Через прежний VPN Google возвращал unsupported location. Через отдельный SSH SOCKS с выходом NL приложение прошло вход.
- Пользователь прислал скриншот двух законченных ответов при выборе **Gemini 4 Hydrogen High** в интерфейсе. Это подтверждает работу выбранного маршрута приложения, но самоописание модели не устанавливает независимую backend-идентичность.
- OmniRoute проверен отдельно: Gemini 3.8 Flash завершил SSE с DONE и usage. Это другой клиент и другой маршрут; TeoGravity его не меняет.

## Приёмка установщика

- Установщик создал новую `~/Applications/TeoGravity.app`; строгая проверка подписи и receipt прошли.
- Doctor поднял отдельный SSH-туннель, подтвердил выход NL и TLS 1.3, затем закрыл свой туннель.
- Новый launcher запустил отдельную копию и профиль; через 12 секунд процесс был жив. При SIGTERM launcher корректно остановил свою копию и туннель. Существующие процессы не завершались.
- Offline-тесты проверяют pin/signature guards, точность патча, конфигурацию, защиту от symlink, SSH-политику и очистку своих процессов.
- Реальный вход и генерация с новым отдельным профилем требуют действий владельца аккаунта. Исходный успешный эксперимент не выдаётся за такую новую проверку.
- Полный официальный DMG скачан заново: read-only mount, проверка подписи Google, создание второй временной копии и строгая проверка её подписи прошли. Временные тестовые файлы удалены после проверки.
