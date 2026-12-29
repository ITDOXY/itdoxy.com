---
title: Как восстановить базу PostgreSQL из архива с помощью pg_restore
description: Создайте TAR-архив с помощью pg_dump, восстановите базу PostgreSQL через pg_restore или pgAdmin и проверьте данные на примере двух связанных таблиц.
slug: загрузка-базы-данных-postgresql
date: 2019-07-10T03:00:00+03:00
cover:
  image: "cover.jpg"
  relative: true
categories:
  - Базы данных
  - PostgreSQL
tags:
  - Курс молодого бойца PostgreSQL
draft: false
ShowToc: true
TocOpen: false
---

Создадим небольшую базу фильмов в PostgreSQL, сделаем дамп с помощью `pg_dump` и восстановим базу из TAR-архива через `pg_restore` или pgAdmin. Затем проверим, что оба фильма на месте и у каждого указан правильный язык. Скачивать чужой архив не нужно.

Для практики возьмём идею из [учебной базы DVD Rental](https://itdoxy.com/пример-базы-данных-postgresql/). Свяжем каждый фильм с языком. **Это упрощённый пример.** В нём нет клиентов, платежей и других данных полной базы.

## Как подготовить учебные базы PostgreSQL {#prepare}

Для работы понадобятся Linux, сервер PostgreSQL и клиентские утилиты той же версии, что и сервер. Примеры проверены на PostgreSQL 18.7. Работайте на отдельном учебном сервере без рабочих данных. При [установке PostgreSQL](https://itdoxy.com/установка-postgresql/) выберите [поддерживаемую версию](https://www.postgresql.org/support/versioning/) для своего дистрибутива.

| Где работать | Что вводить |
|---|---|
| Терминал Linux | Команды `psql`, `pg_dump`, `pg_restore` и `sha256sum` |
| Внутри клиента `psql` | SQL и команды с обратной косой чертой, например `\q` для выхода |
| В окне Query Tool в pgAdmin | Только SQL из этого урока |

В базе `film_src` создадим таблицы и добавим фильмы. Сохраним базу в `films.tar` и восстановим данные в пустую базу `film_copy`. Третья база `film_gui` нужна только для сравнения обоих способов восстановления.

[![Дамп film_src сохраняют в films.tar и восстанавливают через pg_restore в film_copy или через pgAdmin в film_gui](images/postgresql-backup-restore.png)](images/postgresql-backup-restore.png)

*Для сравнения двух способов восстановите один архив в две разные базы. Нажмите на схему или снимок, чтобы открыть оригинал.*

Если `film_src` и `film_copy` уже подготовлены для роли `learner` и пусты, [переходите к таблицам](#data).

### Если вы сами готовите стенд

Если учебный сервер работает на этом компьютере и у вас есть пароль администратора `postgres`, подключитесь из терминала к служебной базе `postgres`. Параметры `-h`, `-p`, `-U` и `-d` задают адрес, порт, роль и базу. Пароль вводите по запросу.

```bash
psql -X -h 127.0.0.1 -p 5432 -U postgres -d postgres
```

Если подключиться не удалось, уточните параметры у администратора. После входа создайте роль `learner` без прав администратора. Это учётная запись PostgreSQL, отдельная от пользователя Linux.

```sql
CREATE ROLE learner LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
```

Если имя занято, остановитесь. Не меняйте чужой пароль. Для новой роли введите в том же сеансе строку без точки с запятой и дважды укажите пароль по запросу.

```text
\password learner
```

Выполните каждую команду отдельно, вне транзакции.

```sql
CREATE DATABASE film_src OWNER learner TEMPLATE template0;
CREATE DATABASE film_copy OWNER learner TEMPLATE template0;
```

Для проверки обоих способов повторите вторую команду, заменив `film_copy` на `film_gui`. Завершите сеанс администратора командой `\q`.

## Как создать две связанные таблицы {#data}

В терминале подключитесь к исходной базе под ролью `learner`.

```bash
psql -X -h 127.0.0.1 -p 5432 -U learner -d film_src
```

### Проверка подключения в psql {#connection}

Проверьте подключение и наличие таблиц.

```sql
SELECT current_database(), current_user, current_setting('is_superuser'),
       inet_server_addr(), inet_server_port(), version();

SELECT schemaname, tablename FROM pg_tables
WHERE schemaname NOT IN ('pg_catalog', 'information_schema');
```

Сверьте адрес, порт и версию. При первом подключении ожидаются `film_src`, `learner`, значение `off` и ноль строк во втором результате. Пустой список таблиц не исключает других объектов. Если это не новая учебная база, остановитесь.

### Данные для примера

Только в `film_src` создайте справочник языков и таблицу фильмов. Внешний ключ `REFERENCES` не позволит указать для фильма язык, которого нет в справочнике.

```sql
CREATE TABLE public.language (
    language_id integer PRIMARY KEY,
    name text NOT NULL
);

CREATE TABLE public.film (
    film_id integer PRIMARY KEY,
    title text NOT NULL,
    language_id integer NOT NULL REFERENCES public.language(language_id)
);

INSERT INTO public.language VALUES (1, 'Русский'), (2, 'English');
INSERT INTO public.film VALUES (1, 'Маяк', 1), (2, 'Orbit', 2);
```

Ожидайте два сообщения `CREATE TABLE` и два `INSERT 0 2`. При ошибке не продолжайте. Введите `\q`, чтобы вернуться в терминал.

## Как создать дамп PostgreSQL через pg_dump {#archive}

Дамп — это копия структуры и данных базы. Откройте новую пустую папку в терминале, чтобы случайно не перезаписать существующий файл. В Bash знак `\` продолжает команду на следующей строке. После него не должно быть пробелов.

```bash
pg_dump -h 127.0.0.1 -p 5432 -U learner -d film_src \
  --format=tar --file=films.tar
```

[Утилита pg_dump](https://www.postgresql.org/docs/18/app-pgdump.html) запишет архив в текущую папку. Сразу выполните `echo $?`. Продолжайте только при коде `0` и отсутствии предупреждений. Распаковывать TAR не нужно.

```bash
pg_restore --version
pg_restore --list films.tar
sha256sum films.tar > films.tar.sha256
```

Сверьте версию утилиты. В списке архива найдите `TABLE` и `TABLE DATA` для `language` и `film`, а также `FK CONSTRAINT` для внешнего ключа. Полученная контрольная сумма поможет заметить повреждение файла.

### Перед восстановлением

В той же папке проверьте архив и подключитесь к **целевой** базе.

```bash
sha256sum --check films.tar.sha256
```

Продолжайте только при сообщении `films.tar: OK` или его эквиваленте на вашем языке.

```bash
psql -X -h 127.0.0.1 -p 5432 -U learner -d film_copy
```

Выполните только [два запроса SELECT](#connection) и вернитесь сюда кнопкой «Назад» в браузере. Ожидаются `film_copy`, `learner`, `off` и пустой список таблиц. Выйдите через `\q`. Если пробуете оба способа, так же проверьте `film_gui`.

**Выберите один способ для каждой пустой базы.** Не восстанавливайте архив поверх `film_src` или уже загруженной копии.

## Как восстановить базу PostgreSQL через pg_restore {#cli}

Выполните команду из папки с проверенным TAR в **системном терминале**. Если видите приглашение `film_copy=>`, выйдите из `psql` через `\q`. Скопируйте все три строки целиком.

```bash
pg_restore -h 127.0.0.1 -p 5432 -U learner -d film_copy \
  --no-owner --no-privileges --single-transaction --exit-on-error \
  films.tar
```

- `--no-owner` пропускает перенос владельцев. Владельцем созданных объектов станет `learner`.
- `--no-privileges` пропускает выдачу и отзыв прав из архива. Действуют права по умолчанию. Для точного переноса прав рабочей базы этот вариант не подходит.
- `--single-transaction` объединяет операции в одну транзакцию с откатом при ошибке. Режим уже подразумевает остановку при первой ошибке (`--exit-on-error`).

Утилита может завершиться молча. Сразу выполните в Bash `echo $?`. Если получили ноль, [проверьте данные](#verify). Иначе [разберите ошибку](#errors).

## Как восстановить базу PostgreSQL в pgAdmin {#gui}

В pgAdmin 4 версии 9.20 подключитесь к серверу как `learner`. У веб-интерфейса свой логин. Если pgAdmin работает в отдельном контейнере, укажите имя сервиса PostgreSQL в общей закрытой сети, например `db`.

Выберите `film_copy`, если она ещё пуста. Если уже выполнили восстановление в терминале, используйте `film_gui`.

1. В дереве **Servers → ваш сервер → Databases** щёлкните правой кнопкой по пустой базе и выберите **Restore…**. Сверьте её имя в заголовке окна.
2. На вкладке **General** выберите **Custom or tar** и укажите `films.tar` в поле **Filename**. В серверном режиме файл должен быть доступен самому pgAdmin. При необходимости загрузите проверенную копию в своё хранилище через диалог выбора файла.

   [![В окне Restore для film_gui выбраны формат Custom or tar и файл /films.tar](images/pgadmin-restore-general.png)](images/pgadmin-restore-general.png)

   *Путь `/films.tar` на снимке отсчитывается от корня хранилища pgAdmin.*

3. В **Data Options → Do not save** включите **Owner** и **Privileges**. Эти переключатели исключают перенос владельцев и прав.

   [![В группе Do not save включены переключатели Owner и Privileges](images/pgadmin-restore-data-options.png)](images/pgadmin-restore-data-options.png)

   *После восстановления владельцем созданных таблиц станет `learner`.*

4. В **Query Options** включите **Single transaction**. Оставьте **Clean before restore** и **Include CREATE DATABASE statement** выключенными. Не задавайте параллельные задания.

   [![Включён Single transaction, выключены Clean before restore и Include CREATE DATABASE statement](images/pgadmin-restore-query-options.png)](images/pgadmin-restore-query-options.png)

   *При ошибке изменения откатятся. Создание базы и очистка существующих объектов отключены.*

5. В **Options** включите **Exit on error**. Нажмите **Restore** и откройте **Processes**. Найдите задание по имени базы, проверьте статус **Finished** и сообщения процесса.

   [![В таблице Processes у базы film_gui указан статус Finished](images/pgadmin-restore-finished.png)](images/pgadmin-restore-finished.png)

   *Задание завершено. Теперь проверьте, что в копии есть оба фильма и их языки.*

## Как проверить таблицы и данные {#verify}

В pgAdmin откройте **Query Tool** в восстановленной базе. Если работаете в терминале, снова подключитесь к копии. Для второй копии замените `film_copy` на `film_gui`.

```bash
psql -X -h 127.0.0.1 -p 5432 -U learner -d film_copy
```

Проверьте имя базы и владельцев таблиц в схеме `public`.

```sql
SELECT current_database(), current_user;

SELECT tablename, tableowner
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY tablename;
```

Убедитесь, что вы в `film_copy` или `film_gui`. У таблиц `film` и `language` должен быть владелец `learner`. Проверьте число фильмов.

```sql
SELECT count(*) AS films FROM public.film;
```

Ожидается `2`. Теперь сверим языки фильмов. `LEFT JOIN` оставляет в результате оба фильма и для каждого ищет язык по `language_id`. Если совпадения нет, вместо названия языка вы получите `NULL`.

```sql
SELECT f.title, l.name
FROM public.film AS f
LEFT JOIN public.language AS l ON l.language_id = f.language_id
ORDER BY f.film_id;
```

```text
 title |  name
-------+---------
 Маяк  | Русский
 Orbit | English
```

Если обе пары совпали, вы восстановили фильмы вместе со справочником языков. Когда закончите, выйдите из `psql` через `\q` или закройте Query Tool.

## Ошибки pg_restore и способы их исправления {#errors}

Сообщение `pg_restore: error: could not execute query` означает, что сервер не выполнил команду. Найдите первое пояснение после `ERROR:`. Например, `permission denied for schema public` указывает на проблему с правами в схеме, а `relation "film" already exists` — на конфликт имени.

| Признак | Что проверить |
|---|---|
| Терминал не находит `pg_restore` | Установлены ли клиентские утилиты и доступна ли их папка через `PATH` |
| `input file appears to be a text format dump` | Передан текстовый SQL. Вернитесь к выбору формата |
| `unsupported version … in file header` | Сверьте версию утилиты с версией создавшего архив `pg_dump`. Проверьте также путь к утилитам в pgAdmin |
| `permission denied` | Проверьте, кто читает файл и кому принадлежат база и схема. Не переключайтесь автоматически на суперпользователя |
| `already exists` | Возможно, выбрана занятая база. Сверьте адрес и имя, не включайте очистку существующих объектов |

При ошибке сохраните первое сообщение, выясните причину и повторите восстановление в новой пустой учебной базе. Не удаляйте существующую базу ради повторного запуска.

## Чем отличается архив DVD Rental {#dvd}

В [примере издателя](https://neon.com/postgresql/getting-started/load-postgresql-sample-database) показано 15 таблиц. Наша база из двух таблиц не заменяет полную DVD Rental. Для запросов к таблицам клиентов и платежей архив `films.tar` не подойдёт.

Не скачивайте архивы по HTTP. Для [образца Neon](https://neon.com/postgresql/getting-started/sample-database) независимая контрольная сумма SHA-256 не подтверждена. Распаковывайте ZIP, только если доверяете источнику и сверили SHA-256 с независимо полученной контрольной суммой именно этой версии архива. Собственный хеш чужого файла не подтверждает его происхождение.

[Восстановление может выполнить чужой код](https://www.postgresql.org/docs/18/app-pgrestore.html) даже при выборе одной таблицы. Для стороннего архива администратору следует проверить состав ZIP, извлечь только ожидаемый обычный TAR и изучить команды, выгруженные через `pg_restore --file` в новый текстовый файл без подключения к базе. При сомнениях остановитесь. Текстовый SQL требует [отдельной процедуры](https://www.postgresql.org/docs/18/backup-dump.html).

По теме — [объекты сервера и базы данных PostgreSQL](https://itdoxy.com/объекты-postgresql-сервера-и-базы-данных/).

Источник: [PostgreSQL Tutorial from Scratch](http://www.postgresqltutorial.com/)
