# yandex-wiki-mcp

MCP-сервер для работы с [Yandex Wiki API](https://wiki.yandex.ru/). Позволяет ИИ-ассистентам (Cursor, Claude Desktop и др.) создавать, читать и обновлять страницы Яндекс Вики.

## Возможности

| Инструмент | Описание |
|---|---|
| `wiki_get_page` | Получить метаданные страницы по slug |
| `wiki_get_page_by_id` | Получить метаданные страницы по ID |
| `wiki_get_page_content` | Получить Markdown-содержимое страницы |
| `wiki_navigate` | Проверить существование страницы |
| `wiki_list_subpages` | Список дочерних страниц |
| `wiki_create_page` | Создать новую страницу (YFM/Markdown) |
| `wiki_update_page` | Обновить содержимое страницы |
| `wiki_append_content` | Дописать контент в начало или конец страницы |
| `wiki_move_page` | Переместить/переименовать страницу |
| `wiki_copy_page` | Скопировать страницу |
| `wiki_delete_page` | Удалить страницу |
| `wiki_get_page_grids` | Получить динамические таблицы страницы |
| `wiki_get_grid_data` | Получить содержимое таблицы |

## Установка

```bash
git clone https://github.com/YOUR_USERNAME/yandex-wiki-mcp.git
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

| Проблема | Статус |
|---|---|
| `wiki_get_page_content` не работает для `wysiwyg`-страниц | Ограничение Yandex API |
| `wiki_list_subpages` требует корректного `parentId` | Используйте `wiki_navigate` для проверки slug |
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
```

## Лицензия

MIT
