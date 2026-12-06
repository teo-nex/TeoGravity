# TeoGravity

Основной режим: **неизменённый официальный Antigravity CLI `agy`** через **свой VPS**. Каждый входит в собственный Google-аккаунт. Общих аккаунтов, токенов, платного прокси и доступа к серверу автора здесь нет.

TeoGravity — небольшой установщик и запускатель, не официальный продукт Google. Запросы основной сессии отправляет сам официальный CLI: здесь нет собственного model API-клиента, OmniRoute, подмены User-Agent или API-моста для стороннего агента.

## Установка через агента

Передайте этот текст своему агенту с доступом к терминалу, например Codex или OpenCode. Для установки нужен доступ по SSH к своему VPS.

> Установи TeoGravity по инструкции из [AGENTS.md](AGENTS.md). Проверь Python, OpenSSH и curl. Помоги настроить SSH-алиас для **моего VPS** по [инструкции VPS](docs/VPS.md), сверить отпечаток SSH-сервера и проверить, что SSH-перенаправление работает. Если доступов пока нет, попроси адрес, имя SSH-пользователя и алиас. Приватный ключ и данные входа я использую локально.
>
> Выполни `python3 teogravity.py configure --ssh-alias teogravity-vps` (подставь мой алиас), затем `python3 teogravity.py cli-install` и `python3 teogravity.py cli`. Открой CLI в интерактивном терминале и проверь, что запускатель подтвердил сетевой выход через VPS. В Google я войду сам. После входа проверь короткий ответ модели и сообщи отдельно, что прошло: установка, проверка прокси, вход и ответ модели.

**Что идёт через прокси.** Запускатель открывает локальный SOCKS-прокси на `127.0.0.1` через SSH на ваш VPS и задаёт этот прокси для запущенного процесса `agy`. Браузер для входа использует собственные сетевые настройки. `cli-install` отдельно скачивает официальный архив Google по HTTPS через сетевые настройки терминала. Если скачиванию нужен прокси, настройте в терминале свой HTTPS-прокси перед установкой.

## Быстрый старт: официальный CLI

```sh
git clone https://github.com/teo-nex/TeoGravity.git
cd TeoGravity
python3 teogravity.py configure --ssh-alias teogravity-vps
python3 teogravity.py cli-install
python3 teogravity.py cli
```

Сначала создайте **свой** SSH alias `teogravity-vps` по [инструкции VPS](docs/VPS.md). Установщик проверяет закреплённый SHA-512 официального архива Google и на macOS дополнительно проверяет подпись Google. Перед каждым запуском сверяется хеш бинарника из receipt, а на macOS также подпись. Версия закреплена в `supported-builds.json`. Автообновление CLI отключено только для запущенного процесса.

Команда `python3 teogravity.py cli` открывает интерактивную сессию. На macOS можно открыть `./start.command`. Для выбора своего агента передайте `python3 teogravity.py cli -- --agent ИМЯ`, для продолжения беседы — `python3 teogravity.py cli -- --continue`. Окно терминала держит SSH-туннель. Отдельный файл OpenSSH можно указать через `--ssh-config` перед разделителем `--`. Вход в Google и подтверждение доверия рабочей папке выполняет владелец аккаунта.

**Квота custom agents.** 30 ноября 2026 года Google отменил повышенное списание для custom agents. Изменение применилось на сервере. Старый проектный hook выключен. Проверить использование квоты можно через `/usage` и `/credits`. [Ответ команды Antigravity](https://github.com/google-antigravity/antigravity-cli/issues/1890#issuecomment-7270213103) · [История изменения](docs/QUOTA.md)

## Обновление существующей установки

В каталоге TeoGravity выполните:

```sh
git pull --ff-only
python3 teogravity.py cli-install
python3 teogravity.py cli -- --version
```

Команда установки помещает CLI **1.5.25** в отдельный каталог версии. Запускатель читает прежний SSH-алиас и порт. На macOS для установки desktop-клиента выполните `python3 teogravity.py fetch`, затем откройте `./start-desktop.command`.

## Optional Linux x64 CLI eligibility patch

For an already installed **Linux x64 Antigravity CLI 1.5.19**, an explicit patch command disables the local eligibility screen shown after OAuth, including a regional denial:

```sh
python3 teogravity.py cli-patch --path "$HOME/.local/bin/agy"
# Restore the original executable:
python3 teogravity.py cli-patch --path "$HOME/.local/bin/agy" --restore
```

Close CLI sessions before patching. The command accepts only the exact original or patched SHA-256 pinned in `supported-builds.json`, checks the instruction bytes, retains a verified `agy.agybak`, and stages an atomic replacement with the executable permissions preserved. Unknown builds, symlinks and mismatched backups are refused. Existing backups are never overwritten. No executable, account data or credentials are included in the repository.

This changes the shared client eligibility branch, not only a country-specific check. OAuth and Google's server checks remain in place. The local four-byte change and CLI process startup were observed; a completed model response after patching has **not** been verified. Updates can replace the patch and require a newly verified build pin.

The optional legacy command supports only 1.5.19. The managed CLI in this release is 1.5.25.

## Что нужно

- Linux x86_64 с glibc или Mac с Apple Silicon и macOS 13+. На обеих платформах нужны Python 3.10+, OpenSSH и curl. Проверка подписи на macOS использует штатный codesign.
- Личный VPS с SSH и разрешённым TCP forwarding. Интернет-выход сервера должен подходить для вашего доступа к Google.
- Свой Google-аккаунт с доступом к Antigravity; подписка и её квоты остаются вашими.
- SSH-вход по ключу без интерактивного пароля. Ключ с passphrase можно предварительно загрузить в системный ssh-agent.

## Antigravity App на macOS

Desktop-режим TeoGravity вырос из [AI Unlocker от confeden](https://github.com/confeden/Antigravity/releases/tag/v2.38.0.2). Прямой форк — [teo-nex/Antigravity](https://github.com/teo-nex/Antigravity). TeoGravity использует собственный запускатель и личный VPS. В релизе confeden v2.38.0.2 исправлены локальные соединения для голосового ввода и опрос отключённого группового прокси. Здесь loopback доступен напрямую, а внешние запросы приложения получают адрес локального SSH SOCKS. [Происхождение](docs/PROVENANCE.md)

После настройки SSH установите официальный **Antigravity App 2.38.0** для Apple Silicon:

```sh
python3 teogravity.py fetch
python3 teogravity.py doctor --network
./start-desktop.command
```

Если официальный App 2.38.0 уже есть, вместо скачивания используйте `python3 teogravity.py prepare --source /Applications/Antigravity.app`. TeoGravity сверяет SHA-256 образа при скачивании, версию приложения, подпись Google и хеш language_server. Копия устанавливается в `~/Applications/TeoGravity-2.38.0.app` рядом с прежней версией. Открывайте её через запускатель, чтобы активировать VPS. Сборка сохраняет оригинальную подпись Google и штатную проверку допуска аккаунта.

## Где лежат локальные данные

TeoGravity хранит конфигурацию, CLI, receipts и журнал SSH в `~/.local/state/teogravity/` на Linux и в `~/Library/Application Support/TeoGravity/` на macOS. Каталог на macOS также содержит данные desktop-копии. Конфигурация и логи имеют права 0600. Приватный SSH-ключ остаётся в `~/.ssh` или ssh-agent. Официальный CLI хранит свой вход и настройки штатным способом Google.

Ничего из этих каталогов не нужно коммитить, прикладывать к issue или пересылать другому человеку. В локальных логах Google могут быть личные данные — перед передачей диагностики нужен просмотр и редактирование.

## Обновления и ограничения

- Для обновления используйте сборку, закреплённую в `supported-builds.json`. Запускатель проверяет подпись и хеш перед запуском.
- Прокси не увеличивает квоты и не снимает бан/ограничение подписки. Не обещается доступ для любого аккаунта или страны.
- Приложение и сервис остаются предметом [условий Google Antigravity](https://antigravity.google/terms). Локальная работоспособность не означает одобрение такой модификации Google или гарантию сохранности аккаунта.
- Подтверждённый сценарий и отдельные границы тестов описаны в [VERIFICATION.md](docs/VERIFICATION.md).
- Инструкции для агента: [AGENTS.md](AGENTS.md); диагностика: [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

## Разработка

```sh
python3 -m unittest discover -s tests -v
python3 scripts/check_repository.py
```

В репозитории нет бинарников AI Unlocker, его исходников или закрытого relay. Реализация установщика отдельная, основана на зафиксированном локальном поведении проверенной сборки. Происхождение и границы распространения — [PROVENANCE.md](docs/PROVENANCE.md).
