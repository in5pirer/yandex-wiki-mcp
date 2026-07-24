# yandex-wiki-mcp

MCP-сервер для работы с [Yandex Wiki API](https://yandex.ru/support/wiki/api-ref/). Позволяет ИИ-ассистентам (Cursor, Claude Desktop и др.) создавать, читать, редактировать страницы, управлять комментариями, файлами и динамическими таблицами.

## Инструменты — 30 штук

### Чтение страниц

| Инструмент | Описание |
|---|---|
| `wiki_navigate` | Проверить существование страницы по slug, получить ID |
| `wiki_get_page` | Метаданные страницы по slug |
| `wiki_get_page_by_id` | Метаданные страницы по числовому ID |
| `wiki_get_page_content` | Содержимое страницы через `?fields=content` — работает для wysiwyg и legacy |
| `wiki_get_descendants` | Список всех подстраниц (потомков) по ID страницы |
| `wiki_get_descendants_by_slug` | Список всех подстраниц по slug страницы |
| `wiki_search_pages` | Поиск страницы по точному slug (full-text поиск API не поддерживает) |
| `wiki_get_page_history` | История правок страницы |

### Редактирование страниц

| Инструмент | Описание |
|---|---|
| `wiki_create_page` | Создать новую страницу (YFM/Markdown) |
| `wiki_update_page` | Заменить содержимое страницы |
| `wiki_append_content` | Дописать контент в начало или конец страницы |
| `wiki_move_page` | Переместить/переименовать одну страницу без потомков (реализовано как clone+delete, см. «Известные ограничения») |
| `wiki_move_subtree` | Переместить страницу со всеми потомками сразу (родительский слайс). Поддерживает `dry_run` |
| `wiki_copy_page` | Скопировать страницу (реальный асинхронный clone с ожиданием результата) |
| `wiki_delete_page` | Удалить страницу (возвращает `recovery_token` — Wiki хранит удалённые страницы восстанавливаемыми) |

### Файлы (вложения)

| Инструмент | Описание |
|---|---|
| `wiki_get_attachments` | Список файлов, прикреплённых к странице (с метаданными) |
| `wiki_upload_file` | Загрузить файл как вложение (через Upload Sessions API) |
| `wiki_download_file` | Скачать прикреплённый файл по ID |
| `wiki_download_file_by_url` | Скачать файл по slug страницы и имени файла |
| `wiki_delete_file` | Удалить прикреплённый файл |

### Комментарии

| Инструмент | Описание |
|---|---|
| `wiki_get_comments` | Список комментариев с фильтрацией и сортировкой |
| `wiki_add_comment` | Добавить комментарий (с поддержкой ответов в треды) |
| `wiki_get_comment_thread` | Получить ветку (тред) комментариев |
| `wiki_delete_comment` | Удалить комментарий |

### Подписчики

| Инструмент | Описание |
|---|---|
| `wiki_get_watchers` | Список пользователей, подписанных на страницу |

### Динамические таблицы (Грид)

| Инструмент | Описание |
|---|---|
| `wiki_get_page_grids` | Список динамических таблиц на странице |
| `wiki_get_grid_data` | Содержимое таблицы (столбцы и строки) |
| `wiki_create_grid` | Создать новую динамическую таблицу |
| `wiki_add_grid_row` | Добавить строку в таблицу |
| `wiki_update_grid_row` | Изменить строку в таблице |

## Установка

```bash
git clone https://github.com/in5pirer/yandex-wiki-mcp.git
cd yandex-wiki-mcp
pip install -r requirements.txt
cp .env.example .env
# Заполните .env своими данными
```

## Настройка

Скопируйте `.env.example` в `.env` и заполните:

```ini
YANDEX_WIKI_TOKEN=your_oauth_token_here
YANDEX_WIKI_ORG_ID=your_org_id_here
YANDEX_WIKI_ORG_TYPE=cloud   # cloud или 360
```

**Где взять токен:** [OAuth-приложение Яндекса](https://oauth.yandex.ru/) → создать приложение с правами на Wiki.

**Org ID** — найдите в URL вашей организации на [Yandex Cloud Console](https://console.cloud.yandex.ru/).

## Подключение к Cursor

В файл `~/.cursor/mcp.json` добавьте:

```json
{
  "mcpServers": {
    "yandex-wiki": {
      "command": "python3",
      "args": ["/path/to/yandex-wiki-mcp/src/server.py"],
      "env": {
        "YANDEX_WIKI_TOKEN": "your_token",
        "YANDEX_WIKI_ORG_ID": "your_org_id",
        "YANDEX_WIKI_ORG_TYPE": "cloud"
      }
    }
  }
}
```

> После изменения `server.py` необходимо перезапустить Cursor.

## Что нового (v0.4.0)

### wiki_move_page / wiki_copy_page — исправлена ложноположительная ошибка

Раньше `wiki_move_page` отправлял `{"slug": new_slug}` в `POST /pages/{id}` и
рапортовал `success: true`, хотя страница физически не переезжала — потому
что этот эндпоинт **не принимает поле `slug` вообще** (только `title`,
`content`, `redirect`; см. официальную схему `pages__update_page_details`).
Любой `POST /pages/{id}` возвращает 200 и бампает `modified_at`, даже если
ни одно значимое поле не изменилось, — отсюда ложный успех. Аналогично
`wiki_copy_page` слал `{"slug": ...}` в `/clone`, хотя правильное поле —
`target`, и не дожидался завершения асинхронной clone-операции.

**Официальный вывод: у Yandex Wiki API нет настоящего move/rename.**
Перемещение страницы — функция только веб-интерфейса (см. release notes
2508, раздел «Moving a page»). Единственный API-путь — `POST
/pages/{id}/clone` (асинхронно, с polling `/operations/clone/{task_id}`) +
удаление оригинала.

Начиная с этой версии:
- `wiki_copy_page` использует правильное поле `target`, дожидается
  завершения clone-операции (poll до `success`/`failed`/timeout) и
  возвращает реальные `id`/`slug` результата, либо честную ошибку.
- `wiki_move_page` реализован как **clone → проверка успеха → delete
  оригинала**. Если клонирование не удалось — оригинал не трогается.
  Отказывается работать, если у страницы есть потомки (см.
  `wiki_move_subtree`). Page_id меняется, комментарии и история правок не
  переносятся — это явно указано в docstring и в ответе инструмента.
- Новый `wiki_move_subtree(old_prefix, new_prefix, dry_run=True)` — перенос
  страницы со всеми потомками одним вызовом. Сначала клонирует **все**
  страницы поддерева; если хоть один clone не удался — автоматически
  откатывает (удаляет) уже созданные клоны и не трогает ни одного
  оригинала. Удаляет оригиналы только после того, как все клоны подтверждены
  успешными. `dry_run=True` (по умолчанию) считает и показывает план без
  единой записи.

## Что нового (v0.3.0)

### Чтение контента WYSIWYG-страниц
- `wiki_get_page_content` теперь использует `GET /pages/{id}?fields=content` вместо `/pages/{id}/content`
- Работает для обоих типов страниц: wysiwyg и legacy

### wiki_search_pages — честное поведение
- Ранее функция падала с ошибкой 400 (API требует `slug`, параметр `search` не существует)
- Теперь явно документировано: Yandex Wiki API не предоставляет full-text поиск
- Функция выполняет поиск по точному slug; для просмотра раздела используйте `wiki_get_descendants_by_slug`


### Дочерние страницы (потомки)
- `wiki_get_descendants` — получение всех подстраниц по ID (официальный API `/pages/{id}/descendants`)
- `wiki_get_descendants_by_slug` — то же самое по slug (`/pages/descendants?slug=...`)
- Автоматическая пагинация до 500 результатов
- Заменяет старый `wiki_list_subpages` (использовавший обходной путь)

### Файлы (вложения) — полное управление
- `wiki_get_attachments` — расширенные метаданные (mimetype, preview, check_status, автор)
- `wiki_upload_file` — загрузка через Upload Sessions API (создание сессии → загрузка чанками → финализация → прикрепление)
- `wiki_download_file` — скачивание по file_id и сохранение на диск
- `wiki_download_file_by_url` — скачивание по slug + имя файла (работает даже после перемещения страницы)
- `wiki_delete_file` — удаление прикреплённого файла

### Комментарии — расширенное управление
- `wiki_get_comments` — сортировка, фильтрация по статусу (resolved/unresolved), информация о тредах
- `wiki_add_comment` — поддержка ответов (`parent_id`, `thread_id`)
- `wiki_get_comment_thread` — получение ветки ответов
- `wiki_delete_comment` — удаление комментария

## Известные ограничения

| Проблема | Пояснение |
|---|---|
| `wiki_search_pages` не поддерживает full-text поиск | Yandex Wiki API не предоставляет эндпоинт поиска по тексту. Используйте `wiki_get_descendants_by_slug` + ручную фильтрацию |
| Редактирование комментариев | API Яндекс Вики не предоставляет эндпоинт для редактирования комментариев |
| После изменения кода нужен перезапуск Cursor | Ограничение FastMCP stdio transport |
| Настоящего move/rename страницы в API нет | `wiki_move_page`/`wiki_move_subtree` эмулируют перенос через clone+delete: page_id меняется, комментарии и история правок не переносятся. Для переноса с сохранением id/истории — только веб-интерфейс Wiki («Переместить страницу») |

## YFM (Yandex Flavored Markdown)

Страницы поддерживают расширенный синтаксис:

```markdown
{% note info "Заголовок" %}
Информационный блок
{% endnote %}

{% cut "Скрытый раздел" %}
Содержимое
{% endcut %}

{% list tabs %}

- Вкладка 1

  Содержимое вкладки 1

- Вкладка 2

  Содержимое вкладки 2

{% endlist %}
```

## Лицензия

MIT
