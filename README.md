# TeoGravity

Основной режим: **неизменённый официальный Antigravity CLI `agy`** через **свой VPS**. Каждый входит в собственный Google-аккаунт. Общих аккаунтов, токенов, платного прокси и доступа к серверу автора здесь нет.

TeoGravity — небольшой установщик и запускатель, не официальный продукт Google. Запросы основной сессии отправляет сам официальный CLI: здесь нет собственного model API-клиента, OmniRoute, подмены User-Agent или API-моста для стороннего агента.

## Установка через агента

Передайте этот текст своему агенту с доступом к терминалу, например Codex или OpenCode. У вас должен быть доступ к приватному репозиторию TeoGravity и к своему VPS.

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

Сначала создайте **свой** SSH alias `teogravity-vps` по [инструкции VPS](docs/VPS.md). Доступ к приватному репозиторию должен быть выдан владельцем. Установщик проверяет закреплённый SHA-512 официального архива Google и на macOS дополнительно проверяет подпись Google. Перед каждым запуском сверяется хеш бинарника из receipt, а на macOS также подпись. Версия закреплена в `supported-builds.json`. Автообновление CLI отключено только для запущенного процесса.

Команда `python3 teogravity.py cli` запускает **одну обычную интерактивную TUI-сессию** без `--agent`, `--remote-agent` и `-p/--print`. На macOS также доступен `./start.command`. Эти режимы основной запускатель отклоняет. Модель выбирается внутри CLI через `/model`, квота смотрится через `/usage` и `/credits`. Можно передать обычный флаг, например `python3 teogravity.py cli -- --effort medium`. Для отдельного SSH-конфига передайте `--ssh-config ~/.ssh/config` перед `--`. Для продолжения беседы можно использовать `--continue` или `--resume`. Войти в Google и подтвердить доверие рабочей папке нужно самостоятельно; токены агенту не передаются. Окно терминала нужно оставить открытым.

**Квота custom agents.** 30 ноября 2026 года Google отменил повышенное списание для custom agents. Изменение применилось на сервере. Старый проектный hook выключен. Проверить использование квоты можно через `/usage` и `/credits`. [Ответ команды Antigravity](https://github.com/google-antigravity/antigravity-cli/issues/1890#issuecomment-7270213103) · [История изменения](docs/QUOTA.md)

Старая копия desktop App сохранена как отдельный дополнительный режим: `./start-desktop.command`. Она **не** перенаправляется через CLI, и её не следует считать проверкой нового CLI-маршрута. Ниже описана её установка; для основного CLI она не нужна.

## Optional Linux x64 CLI eligibility patch

For an already installed **Linux x64 Antigravity CLI 1.5.19**, an explicit patch command disables the local eligibility screen shown after OAuth, including a regional denial:

```sh
python3 teogravity.py cli-patch --path "$HOME/.local/bin/agy"
# Restore the original executable:
python3 teogravity.py cli-patch --path "$HOME/.local/bin/agy" --restore
```

Close CLI sessions before patching. The command accepts only the exact original or patched SHA-256 pinned in `supported-builds.json`, checks the instruction bytes, retains a verified `agy.agybak`, and stages an atomic replacement with the executable permissions preserved. Unknown builds, symlinks and mismatched backups are refused. Existing backups are never overwritten. No executable, account data or credentials are included in the repository.

This changes the shared client eligibility branch, not only a country-specific check. OAuth and Google's server checks remain in place. The local four-byte change and CLI process startup were observed; a completed model response after patching has **not** been verified. Updates can replace the patch and require a newly verified build pin.

This standalone command does not install Linux CLI support or change the managed `cli-install` / `cli` verification path described above. It applies to an executable that you installed yourself on Linux, including one installed by the Linux `cli-install` from this repository; run it through your existing proxy launcher.

## Что нужно

- Linux x86_64 с glibc или Mac с Apple Silicon и macOS 13+. На обеих платформах нужны Python 3.10+, OpenSSH и curl. Проверка подписи на macOS использует штатный codesign.
- Личный VPS с SSH и разрешённым TCP forwarding. Интернет-выход сервера должен подходить для вашего доступа к Google.
- Свой Google-аккаунт с доступом к Antigravity; подписка и её квоты остаются вашими.
- SSH-вход по ключу без интерактивного пароля. Ключ с passphrase можно предварительно загрузить в системный ssh-agent.

Основной CLI сейчас **1.5.19**. Дополнительная desktop-копия — **App 2.41.2 arm64** для macOS Apple Silicon.

## Дополнительно: прежняя desktop-копия

Отправной точкой для desktop-режима TeoGravity стал AI Unlocker от confeden. Я взял за основу решения из [релизов confeden/Antigravity](https://github.com/confeden/Antigravity/releases) и доработал их под TeoGravity, написав свой установщик и запуск через личный VPS. Подробности — в [PROVENANCE.md](docs/PROVENANCE.md).

```sh
git clone https://github.com/teo-nex/TeoGravity.git
cd TeoGravity
python3 --version
```

Доступ к приватному репозиторию должен быть выдан владельцем. Для HTTPS-клонирования при необходимости сначала выполните `gh auth login` и `gh auth setup-git` либо используйте SSH URL GitHub.

1. Подготовьте VPS и alias `teogravity-vps` по [инструкции](docs/VPS.md). Проверьте fingerprint сервера и один раз войдите обычным SSH.
2. Запишите только имя своего SSH alias:

```sh
python3 teogravity.py configure --ssh-alias teogravity-vps
```

3. Если официальный **App 2.41.2 arm64** уже установлен:

```sh
python3 teogravity.py prepare --source /Applications/Antigravity.app
```

Иначе скачайте и подготовьте закреплённую сборку прямо с Google:

```sh
python3 teogravity.py fetch
```

`fetch` загружает официальный DMG с `storage.googleapis.com`, проверяет его структуру и размер, монтирует read-only, проверяет подпись Google и точный SHA-256 language_server. Новую текущую версию вместо закреплённой он не подставляет.

4. Проверьте установку и выход через свой VPS:

```sh
python3 teogravity.py doctor --network
```

5. Запустите:

```sh
./start-desktop.command
```

Можно дважды щёлкнуть `start-desktop.command` в Finder. Терминал остаётся открытым, пока работает launcher. Он поднимает SSH SOCKS только на `127.0.0.1`, проверяет выход и запускает `~/Applications/TeoGravity.app` напрямую. Просто открывать эту `.app` без launcher не нужно: так не задаётся её маршрут.

Войдите **своим аккаунтом** в открывшемся Antigravity и попросите «Ответь OK». Установка использует отдельный Electron-профиль; системный Keychain и вспомогательные каталоги Google управляются самим Google и не обещают полной изоляции от других установок. Пароли и OAuth-коды агенту передавать не нужно.

## Что меняется в дополнительной desktop-копии

- Исходный `/Applications/Antigravity.app` остаётся без изменений.
- В новой локальной копии для закреплённого language_server выполняются две замены одинаковой длины: локального поля eligibility и имени переменной прокси. Перед записью проверяются SHA-256 и число совпадений.
- Изменённый language_server и внешняя копия подписываются ad hoc. У внешней копии сохраняются исходные entitlements и добавляется `disable-library-validation`. Это ослабляет проверку библиотек **у этой копии**, не у всей macOS.
- Только с новой копии снимается quarantine. Gatekeeper, SIP и настройки безопасности системы глобально не отключаются.
- Только запущенному процессу передаются SOCKS-переменные; системный VPN/прокси и другие приложения не перенастраиваются.
- При завершении SSH launcher останавливает запущенную им копию. Он не убивает чужие процессы и не перезапускает OmniRoute.

## Где лежат локальные данные

TeoGravity хранит конфигурацию, CLI, receipts и журнал SSH в `~/.local/state/teogravity/` на Linux и в `~/Library/Application Support/TeoGravity/` на macOS. Каталог на macOS также содержит данные desktop-копии. Конфигурация и логи имеют права 0600. Приватный SSH-ключ остаётся в `~/.ssh` или ssh-agent. Официальный CLI хранит свой вход и настройки штатным способом Google.

Ничего из этих каталогов не нужно коммитить, прикладывать к issue или пересылать другому человеку. В локальных логах Google могут быть личные данные — перед передачей диагностики нужен просмотр и редактирование.

## Перенос истории desktop и откат на macOS

Если у вас работает 2.35.2, **сначала подготовьте Next**. Обычная команда `fetch` без флага меняет запись установки Stable. Сохраните её до проверки перехода. Можно также объединить две раздельные истории 2.41.2.

### Установка Next

Нужны настроенная Stable, Apple Silicon и собственный [SSH alias](docs/VPS.md). Next использует тот же desktop-релиз, что и текущий манифест, но устанавливает его в отдельный каталог. Флаг `--next` указывается перед командой.

```sh
python3 teogravity.py --next configure --ssh-alias teogravity-vps
python3 teogravity.py --next fetch
python3 teogravity.py --next cli-install
python3 teogravity.py --next doctor
python3 teogravity.py --next launch
```

По умолчанию у Next порт 18936, отдельный профиль и отдельные каталоги HOME для desktop и CLI. Системная связка ключей и браузер могут быть общими. В Next используется официальный CLI 1.5.32 для macOS arm64 или Linux x64. Команда `cli-patch` в этом режиме недоступна. Основной CLI остаётся на 1.5.19.

### Переключение

1. Убедитесь, что в Stable и Next есть локальные беседы. Закройте обе копии через ⌘Q. До окончания переноса не запускайте другие приложения, пишущие в эту историю.
2. Выполните `./update.command`. Скрипт создаст резервные копии приложений и истории, объединит беседы и проверит результат. Текущая версия останется активной. При конфликте идентификаторов или файлов, незавершённой записи SQLite либо несоответствии индексов скрипт остановится.
3. Выполните `./promote.command`. Если история успела измениться, повторите шаг 2. Проверьте версию через `python3 teogravity.py doctor` и откройте `./start-desktop.command` из этого каталога. Может потребоваться вход. Для группировки бесед выберите **Customize Sidebar → Group By → Project**.
4. Для возврата закройте приложение и выполните `./rollback.command`. Если исходная установка или история изменились, скрипт восстановит снимок в отдельном каталоге. Беседы, созданные после переключения, останутся в папке новой версии. Они не переносятся в старую автоматически.

### Уведомления macOS

Копии Antigravity используют один идентификатор приложения. Из-за этого macOS иногда открывает Next при доставке уведомления основной версии. После переключения запускайте основную копию через `./start-desktop.command`. При её запуске и при выходе из `--next` launcher снимает с регистрации в Launch Services неактивные тестовые копии Next и Trial. Файлы приложений и профили сохраняются.

Launcher пропускает копии с занятой блокировкой запуска. Если открыть тестовое приложение напрямую, macOS может зарегистрировать его снова. Закройте тестовую копию и перезапустите основную через launcher.

### Что хранится на диске

Каждый запуск `update.command` создаёт отдельную папку в `~/Library/Application Support/TeoGravity Updates/`. В ней находятся снимки Stable и Next, копии приложений и объединённая история в `desktop-home/`. Файл `channels.json` выбирает версию запуска. Заранее предусмотрите место для снимков, рабочей копии и временной проверки через CLI. Автоматического удаления нет.

Переносятся базы бесед, индексы SQLite и Hub, каталоги `brain`, `annotations`, `scratch` и описания `config/projects`. Проверяются идентификаторы сессий, привязки к проектам и рабочим папкам. Симлинки хранятся только в резервной копии. Рабочие папки проектов, файлы авторизации браузера и связка ключей не архивируются. Снимки содержат личные данные, храните их локально.

## Обновления и ограничения

- При каждом запуске Next и активированной копии отключается фоновая проверка обновлений. Исходная настройка Stable сохраняется. Обновления и исправления безопасности нужно устанавливать вручную.
- Автоматическое обновление модифицированной копии пока не поддерживается. Не нажимайте **Restart to Update**: старая тестовая копия отклоняла обновление из-за изменённой подписи. Все обновления требуют нового hash pin и повторной приёмки. Проверка receipt перед запуском откажет, если language_server поменялся.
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
