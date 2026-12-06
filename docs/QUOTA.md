# Квота custom agents

30 ноября 2026 года команда Antigravity отменила повышенное списание для custom agents на сервере. 2 декабря поддержка Google подтвердила обычную ставку в App и CLI. Коэффициент ×4 ранее измерил автор issue #1890. [Объявление команды](https://github.com/google-antigravity/antigravity-cli/issues/1890#issuecomment-7270213103) · [Подтверждение поддержки](https://discuss.ai.google.dev/t/antigravity-cli-custom-agents-agent-use-4x-the-gemini-quota-of-the-default-agent-reproduced-on-1-5-18/206231/8)

Флаги продолжения беседы снова передаются официальному CLI. В интерактивной сессии проектный hook больше не блокирует custom agents. Текущие показатели аккаунта доступны через `/usage` и `/credits`.

## Архив прежнего ограничения

В `.agents/hooks.json` у `teogravity-default-agents` установлено `"enabled": false`. Обработчик `scripts/default_agent_guard.py` сохранён на случай изменения условий. Его список встроенных агентов относится к CLI 1.5.19. Перед повторным включением сверьте условия Google и список агентов текущей сборки.
