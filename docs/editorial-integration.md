# Подключение editorial-skills к ITDOXY

## Текущее состояние

ITDOXY использует пакет версии `0.4.0`. Полный SHA установки указан в поле `source_commit` [lock-файла](../.agents/editorial-skills.lock.json) и доступен через [тег поставщика v0.4.0](https://github.com/ITDOXY/editorial-skills/tree/v0.4.0).

Подключены `research`, `article-review`, `article-update`, `article-from-sources`, `article-from-topic`, `discover-topics` и `content-audit`.

Во внешней копии ITDOXY проверено обновление с `0.3.0` по полному SHA. Все 34 файла совпали с манифестом. Проверена сохранность контента, ресурсов и отдельного тестового досье. Новый Local-чат Codex Desktop обнаружил все семь Skills.

При [проверке content-audit](editorial-testing.md#проверка-content-audit) сверены метаданные и локальные адреса 104 публикаций по сборке Hugo Extended `0.168.0`. Содержательно проверен 31 урок PostgreSQL. Отчёт ограничен локальными материалами. Сценарии поиска тем, создания и обновления статей проверялись ранее во внешних копиях.

## Установка и обновление

1. Выберите доступный полный SHA поставщика. Для повторной установки текущей версии возьмите его из `source_commit` в lock-файле.
2. Во внешней копии ITDOXY проверьте [профиль](../editorial.config.yaml) и установите пакет по полному SHA согласно [инструкции поставщика](https://github.com/ITDOXY/editorial-skills/blob/v0.4.0/docs/install.md). Выполните проверку установки, сверьте lock с манифестом и подтвердите сохранность статей, ресурсов и досье.
3. Проверьте обнаружение Skills в новом Local-чате и повторите затронутые сценарии по [методике ITDOXY](editorial-testing.md). Для адресов и коллизий используйте согласованный снимок `main` с публикациями.
4. Покажите редактору diff, точный SHA и результаты проверок. Коммит, отправка и выпуск выполняются по отдельным поручениям.

Общие Skills, их спецификации и выпуски ведутся в [editorial-skills](https://github.com/ITDOXY/editorial-skills). В этом репозитории находятся профиль, закреплённая копия пакета и [спецификация подключения ITDOXY](../openspec/specs/editorial-skills-integration/spec.md).
