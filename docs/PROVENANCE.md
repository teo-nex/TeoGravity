# Происхождение

- Optional Linux CLI patch: Antigravity CLI **1.5.19 and 1.6.2, Linux x64**, from the official archives recorded in `supported-builds.json`. The original and resulting executable SHA-256 and every patch offset/four replacement bytes are pinned. Each replacement changes `cmp byte [rcx+8],0` to `test rcx,rcx; nop` in a local eligibility path (one site in 1.5.19, two in 1.6.2). The repository contains the patch procedure and metadata only, with no Google executable or third-party manager source. This explicit `cli-patch` exception is separate from the unmodified managed CLI installed by `cli-install`.
- Основной клиент: **официальный Antigravity CLI 1.5.19, macOS arm64**. Архив и SHA-512 взяты из [официального manifest Google](https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/darwin_arm64.json) 2026-11-28 и закреплены в `supported-builds.json`.
- CLI не модифицируется и не переподписывается. Проверяются SHA-512 архива, подпись Apple с Team ID Google `EQHXZ8M8AV` и локальный receipt. Официальный shell installer не выполняется; бинарник не включён в Git.
- Режимы и флаги CLI описаны в [официальном справочнике](https://antigravity.google/docs/cli/reference). 30 ноября 2026 года [команда Antigravity](https://github.com/google-antigravity/antigravity-cli/issues/1890#issuecomment-7270213103) отменила повышенную ставку для custom agents.
- Базовое приложение: **Google Antigravity App 2.41.2, macOS arm64**, подпись Google LLC, Team ID `EQHXZ8M8AV`.
- Официальная [страница выпусков](https://antigravity.google/releases), execution ID `6477684595884032`, проверена 2026-12-17.
- Pin language_server и URL закреплены в `supported-builds.json`. Репозиторий не предоставляет приложение Google под собственной лицензией.
- Рабочий локальный эксперимент использовал сторонний AI Unlocker от confeden для двух изменений language_server (переименование полей `ineligible` → `inexigible` и переменной `https_proxy` → `AG_LS_PROXY`). Для 2.41.2 закреплено 25 вхождений `ineligible` и 1 вхождение `https_proxy`. Здесь это воспроизведено отдельным узким установщиком; исходники, бинарники, интерфейс, assets, updater и закрытый relay AI Unlocker не включены.
- Локальный аудит стороннего unlocker и успешный запуск не являются сертификатом безопасности Google, разрешением на распространение чужого приложения или обещанием отсутствия любых рисков.
- Тео/Nexcore — автор этого набора установки. Google Antigravity и его товарные знаки принадлежат правообладателю. Связи с Google или одобрения Google не заявляется.

Собственные исходники TeoGravity распространяются по LICENSE. Условия Google и условия используемых пользователем сервисов действуют отдельно.
