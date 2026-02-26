# yandex-wiki-mcp

MCP-сервер для работы с [Yandex Wiki API](https://wiki.yandex.ru/). Позволяет ИИ-ассистентам (Cursor, Claude Desktop и др.) создавать, читать, редактировать страницы, управлять комментариями, файлами и динамическими таблицами.

## Инструменты — 23 штуки

### Чтение страниц

| Инструмент | Описание |
|---|---|
| `wiki_navigate` | Проверить существование страницы по slug, получить ID |
| `wiki_get_page` | Метаданные страницы по slug |
| `wiki_get_page_by_id` | Метаданные страницы по числовому ID |
| `wiki_get_page_content` | Markdown-содержимое страницы (только для legacy-страниц) |
| `wiki_list_subpages` | Список дочерних страниц по slug родителя |
| `wiki_search_pages` | Поиск страниц по тексту или заголовку |
| `wiki_get_page_history` | История правок страницы |

### Редактирование страниц

| Инструмент | Описание |
|---|---|
| `wiki_create_page` | Создать новую страницу (YFM/Markdown) |
| `wiki_update_page` | Заменить содержимое страницы |
| `wiki_append_content` | Дописать контент в начало или конец страницы |
| `wiki_move_page` | Переместить / переименовать страницу (новый slug) |
| `wiki_copy_page` | Скопировать страницу |
| `wiki_delete_page` | Удалить страницу |

### Комментарии

| Инструмент | Описание |
|---|---|
| `wiki_get_comments` | Список всех комментариев на странице |
| `wiki_add_comment` | Добавить комментарий к странице |

### Файлы и подписчики

| Инструмент | Описание |
|---|---|
| `wiki_get_files` | Список файлов, прикреплённых к странице |
| `wiki_upload_file` | Загрузить файл как вложение к странице |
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

## Известные ограничения

| Проблема | Пояснение |
|---|---|
| `wiki_get_page_content` не работает для wysiwyg-страниц | Ограничение Yandex API — используйте `wiki_update_page` для перезаписи |
| После изменения кода нужен перезапуск Cursor | Ограничение FastMCP stdio transport |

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
