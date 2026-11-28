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
