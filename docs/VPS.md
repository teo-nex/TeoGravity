# Свой VPS и SSH

VPS выполняет обычный SSH dynamic forwarding, а вход в Google остаётся на вашем компьютере. Не устанавливайте на VPS общий Google-аккаунт, чужой unlocker, relay или TLS-перехватчик.

## Пользователь и доступ

На принадлежащем вам VPS с OpenSSH создайте отдельного пользователя, например `teogravity`, и добавьте **свой публичный** ключ в его `authorized_keys`. Если нужен новый ключ:

```sh
ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519_teogravity -C teogravity
```

Приватный файл остаётся на вашем компьютере. Публичный файл с суффиксом `.pub` добавьте через консоль своего провайдера/администратора. Пароль ключа вводится локально; для BatchMode загрузите ключ в ssh-agent.

Убедитесь у администратора, что пользователю разрешены `AllowTcpForwarding local` (или `yes`) и исходящий HTTPS/DNS. Нельзя просто отключать firewall или менять глобальную SSH-аутентификацию. Если хотите ограничить именно эту учётную запись, администратор может использовать `Match User teogravity` с `AllowTcpForwarding local`, `AllowAgentForwarding no`, `X11Forwarding no`, `PermitTTY no`. Перед применением — `sshd -t`, сохранённый root-сеанс и проверка фактических Match/Include; одна вставка не гарантирует совместимость со всеми ОС.

## Настройка SSH на компьютере

Добавьте вручную в `~/.ssh/config`, заменив адрес/пользователя на свои:

```sshconfig
Host teogravity-vps
    HostName YOUR_VPS_HOST
    User teogravity
    Port 22
    IdentityFile ~/.ssh/id_ed25519_teogravity
    IdentitiesOnly yes
    ForwardAgent no
    ServerAliveInterval 15
    ServerAliveCountMax 3
```

Сверьте fingerprint SSH host key через доверенную консоль сервера (например, результат `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`). Затем первый вход:

```sh
ssh teogravity-vps
```

После проверки fingerprint и подключения завершите сеанс. Если администратор запретил shell/TTY, для первого соединения используйте `ssh -N teogravity-vps`, после проверки прервите Ctrl+C.

Launcher использует `StrictHostKeyChecking=yes`, `BatchMode=yes`, `-N -D127.0.0.1:18935`. Не открывайте порт 18935 наружу и не ставьте `GatewayPorts yes`.

```sh
python3 teogravity.py configure --ssh-alias teogravity-vps
python3 teogravity.py cli-install
python3 teogravity.py cli
```

Для CLI с отдельным файлом OpenSSH используйте `python3 teogravity.py cli --ssh-config ~/.ssh/config`. Для desktop-копии на macOS маршрут можно проверить через `python3 teogravity.py doctor --network`.

Если порт занят, выберите свободный своим configure с `--port 18936 --replace`. Чужой процесс на занятом порту установщик не использует.

Страна определяется IP вашего VPS. На исходном Mac успешная проверка была через выход в Нидерландах; это не обещание, что любой сервер в этой стране даст такой же результат. Допуск аккаунта и квоты проверяет Google.

## Если Gemini возвращает ошибку локации через VPS

При рабочем SSH SOCKS запрос модели может завершиться ошибкой:

```text
FAILED_PRECONDITION (code 400): User location is not supported for the API use.
```

Это повторяющийся симптом. Есть отчёты об ошибке при исходящем IP США, в том числе при запуске CLI прямо на американском VPS и после успешного входа в Google. Публичные отчёты не позволяют оценить частоту или установить общую причину. [Issue Antigravity CLI #1155](https://github.com/google-antigravity/antigravity-cli/issues/1155) · [Обсуждение на форуме Google](https://discuss.ai.google.dev/t/antigravity-2-24-0-http-400-location-error-persists-with-verified-jp-us-egress-while-gemini-web-works/190459)

Страна из Cloudflare Trace или IPinfo описывает выход тестового запроса по данным конкретного сервиса. Она не показывает, как Google классифицирует запрос к Gemini. Для допуска также имеет значение страна, связанная с личным аккаунтом. Если она указана неверно, Google предлагает исправить её через официальную форму. [FAQ Antigravity](https://antigravity.google/docs/faq#what-is-google-antigravitys-geographical-availability)

### Что изменил WARP в проверенном случае

Обычный SSH SOCKS открывал соединение с Google от имени VPS, поэтому входящим для Google был публичный IP VPS. В режиме Local Proxy соединение с Google проходит из VPS через Cloudflare WARP, и Google получает запрос с выходного IP Cloudflare. На нашем VPS оба маршрута показывали `loc=US`, но только через WARP завершился запрос к Gemini. Из этого следует, что смена сетевого выхода помогла в данном случае. Какой именно сигнал Google использовал при отказе, неизвестно. WARP не меняет страну аккаунта, а результат зависит от комбинации аккаунта и сети. [Режим Local Proxy](https://developers.cloudflare.com/warp-client/warp-modes/#local-proxy) · [Какой IP показывает WARP](https://developers.cloudflare.com/warp-client/known-issues-and-faq/#does-warp-reveal-my-ip-address-to-websites-i-visit)

### Настройка локального WARP на VPS

1. Установите `cloudflare-warp` из [официального репозитория пакетов](https://pkg.cloudflareclient.com/) для вашего дистрибутива. Для новой установки зарегистрируйте клиент. Перед подключением выберите режим `proxy`. Пример для версии `2026.8.2115.0`, на которой проверен этот сценарий. [Инструкция Cloudflare для Linux](https://developers.cloudflare.com/warp-client/get-started/linux/)

   ```sh
   warp-cli registration new
   warp-cli mode proxy
   warp-cli proxy port 40000
   warp-cli connect
   warp-cli status
   ```

2. Убедитесь, что WARP слушает только на `127.0.0.1:40000`. Проверьте выход через SOCKS и сравните его с прямым выходом VPS. В наблюдавшемся случае прокси показал `warp=on`, прямое соединение показало `warp=off`, а системные маршруты VPS остались прежними.

   ```sh
   ss -lnt '( sport = :40000 )'
   curl -fsS --noproxy '' --proxy socks5h://127.0.0.1:40000 https://www.cloudflare.com/cdn-cgi/trace | grep -E '^(loc|warp)='
   curl -fsS --noproxy '*' https://www.cloudflare.com/cdn-cgi/trace | grep -E '^(loc|warp)='
   ```

3. На клиенте пробросьте порт WARP. Если выделенный SSH-ключ ограничен через `permitopen`, разрешите ему именно `127.0.0.1:40000`. Оставьте SSH-процесс запущенным. [Локальная переадресация OpenSSH](https://man.openbsd.org/ssh#L)

   ```sh
   ssh -N -o BatchMode=yes -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes \
       -L 127.0.0.1:18936:127.0.0.1:40000 teogravity-vps
   ```

4. Проверьте, что с клиента получаете `warp=on`. В отдельном терминале запустите свой интерактивный Linux CLI с прокси только в окружении процесса. Замените путь на путь к выбранной установке CLI.

   ```sh
   curl -fsS --noproxy '' --proxy socks5h://127.0.0.1:18936 https://www.cloudflare.com/cdn-cgi/trace | grep -E '^(loc|warp)='
   proxy=socks5h://127.0.0.1:18936
   env -u GEMINI_API_KEY -u GOOGLE_API_KEY -u GOOGLE_APPLICATION_CREDENTIALS \
     -u GOOGLE_GENAI_USE_VERTEXAI -u GOOGLE_GEMINI_BASE_URL \
     HTTP_PROXY="$proxy" HTTPS_PROXY="$proxy" ALL_PROXY="$proxy" \
     http_proxy="$proxy" https_proxy="$proxy" all_proxy="$proxy" \
     NO_PROXY=127.0.0.1,localhost,::1 no_proxy=127.0.0.1,localhost,::1 \
     AGY_CLI_DISABLE_AUTO_UPDATE=true \
     /path/to/agy
   ```

   Штатный `teogravity.py cli` запускает свой SSH SOCKS через `ssh -D`. Чтобы проверить именно WARP, запустите `agy` через порт, проброшенный командой `ssh -L`. Переменные прокси задают маршрут для клиента, который их поддерживает. Если нужен гарантированный запрет прямого выхода, требуется отдельная сетевая изоляция процесса. В проверенном запуске на Linux изолированный процесс имел только loopback, а доступ к локальному SOCKS был через Unix-сокет, проброшенный SSH на WARP. [Отчёт о запросах модели, которые обходили настройки прокси](https://github.com/google-antigravity/antigravity-cli/issues/875)

5. Для проверки используйте короткий запрос в новой сессии. `warp=on` подтверждает маршрут тестового запроса Cloudflare, а законченный ответ модели подтверждает генерацию. Если ошибка остаётся, проверьте страну аккаунта и сравните с результатом на прямом подключении в поддерживаемой стране. Для обращения в [поддержку Antigravity](https://antigravity.google/support) сохраните версию CLI, время и Error ID.

Если ошибка воспроизводится только на одном провайдере или одном VPS, полезно сравнить обычное домашнее или мобильное подключение с серверным выходом. IPv4 и IPv6 стоит проверять раздельно, если доступны оба. Для ошибочной привязки IP у Google есть [форма Report IP problems](https://support.google.com/websearch/workflow/9308722), которая не гарантирует пересмотр допуска для Gemini. Ошибку страны аккаунта исправляйте отдельно по ссылке из FAQ. Сравнение маршрутов не требует покупать VPS или менять подписку.

### Псевдотерминалы в изолированном Linux-запускателе

Если отдельный WARP-запускатель на Linux использует Bubblewrap, проверьте доступ к PTY внутри его песочницы. При сочетании `--unshare-net` и `--bind / /` в тестовом запуске `/dev/ptmx` и `/dev/pts/ptmx` возвращали `EACCES`. Запросы к Gemini при этом проходили, а инструмент `run_command` не мог открыть псевдотерминал.

Добавьте `--dev /dev` **после** `--bind / /` в аргументы `bwrap`, чтобы создать частный `/dev` с рабочим `devpts`. Оставьте `--unshare-net` и существующий SOCKS-маршрут. Перезапустите CLI, чтобы он получил новые монтирования. Привязка устройств хоста для этого исправления не требуется. [Параметр `--dev` в документации Bubblewrap](https://manpages.debian.org/unstable/bubblewrap/bwrap.1.en.html)

Затем выполните пробу внутри нового окружения:

```sh
python3 -c 'import os, pty; master, slave = pty.openpty(); os.close(master); os.close(slave); print("PTY OK")'
```

В проверенном запуске `pty.openpty()` прошёл, `warp=on` сохранился, а прямая попытка подключения по TCP оставалась заблокирована. Повторная проверка из новой сессии `agy` через `run_command` вывела `PTY_OK` и завершилась с кодом 0. Этот сбой относится к отдельной обёртке с `bwrap`. Штатная команда `teogravity.py cli` запускается без `bwrap`.
