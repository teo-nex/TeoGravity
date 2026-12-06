# Происхождение

- Optional Linux CLI patch: Antigravity CLI **1.5.19, Linux x64**, from the official archive recorded in `supported-builds.json`. The original and resulting executable SHA-256, instruction offset and four replacement bytes are pinned. The replacement changes `cmp byte [rcx+8],0` to `test rcx,rcx; nop` in the local eligibility path. The repository contains the patch procedure and metadata only, with no Google executable or third-party manager source. This explicit `cli-patch` exception is separate from the unmodified managed CLI installed by `cli-install`.
- Основной клиент: **официальный Antigravity CLI 1.5.19, macOS arm64**. Архив и SHA-512 взяты из [официального manifest Google](https://antigravity-cli-auto-updater-974169037036.us-central1.run.app/manifests/darwin_arm64.json) 2026-11-28 и закреплены в `supported-builds.json`.
- CLI не модифицируется и не переподписывается. Проверяются SHA-512 архива, подпись Apple с Team ID Google `EQHXZ8M8AV` и локальный receipt. Официальный shell installer не выполняется; бинарник не включён в Git.
- Режимы и флаги CLI описаны в [официальном справочнике](https://antigravity.google/docs/cli/reference). В [issue #1890](https://github.com/google-antigravity/antigravity-cli/issues/1890#issuecomment-7228660501) команда подтвердила повышенную ставку custom agents, а автор обращения измерил ×4. Это не штраф за любой сторонний клиент или прокси. Наш launcher не подменяет квоты Google; локальное сравнение списаний ещё не проведено.
- Базовое приложение: **Google Antigravity App 2.35.2, macOS arm64**, подпись Google LLC, Team ID `EQHXZ8M8AV`.
- Официальная [страница выпусков](https://antigravity.google/releases), execution ID `4585983447007232`, проверена 2026-11-28.
- Pin language_server и URL закреплены в `supported-builds.json`. Репозиторий не предоставляет приложение Google под собственной лицензией.
- Рабочий локальный эксперимент использовал сторонний AI Unlocker для двух изменений language_server. Здесь это воспроизведено отдельным узким установщиком; исходники, бинарники, интерфейс, assets, updater и закрытый relay AI Unlocker не включены.
- Локальный аудит стороннего unlocker и успешный запуск не являются сертификатом безопасности Google, разрешением на распространение чужого приложения или обещанием отсутствия любых рисков.
- Тео/Nexcore — автор этого набора установки. Google Antigravity и его товарные знаки принадлежат правообладателю. Связи с Google или одобрения Google не заявляется.

Собственные исходники TeoGravity распространяются по LICENSE. Условия Google и условия используемых пользователем сервисов действуют отдельно.
