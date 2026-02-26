#!/usr/bin/env python3
"""MCP server for Yandex Wiki API."""

import os
import json
import time
import requests
from mcp.server.fastmcp import FastMCP
from dotenv import load_dotenv

load_dotenv()

WIKI_API = "https://api.wiki.yandex.net/v1"
TOKEN = os.getenv("YANDEX_WIKI_TOKEN")
ORG_ID = os.getenv("YANDEX_WIKI_ORG_ID")
ORG_TYPE = os.getenv("YANDEX_WIKI_ORG_TYPE", "cloud")  # "cloud" or "360"

mcp = FastMCP("yandex-wiki")

HINTS = {
    "page_type": "Hint: use page_type='wysiwyg' for new pages",
    "mutually exclusive": "Hint: append-content requires body={'location': 'bottom'}",
    "NOT_FOUND": "Hint: wysiwyg pages do not expose markdown content via API — use wiki_update_page to overwrite",
}


def _headers() -> dict:
    h = {"Authorization": f"OAuth {TOKEN}"}
    if ORG_TYPE == "cloud":
        h["X-Cloud-Org-Id"] = ORG_ID
    else:
        h["X-Org-Id"] = ORG_ID
    return h


def _req(method: str, path: str, retries: int = 3, **kwargs) -> dict:
    url = f"{WIKI_API}{path}"
    for attempt in range(retries):
        try:
            resp = requests.request(method, url, headers=_headers(), timeout=20, **kwargs)
            try:
                data = resp.json()
            except Exception:
                data = resp.text
            return {"status": resp.status_code, "data": data}
        except requests.exceptions.Timeout:
            if attempt == retries - 1:
                return {"status": 0, "data": {"error": "Request timed out after retries"}}
            time.sleep(2 ** attempt)
        except requests.exceptions.ConnectionError as e:
            if attempt == retries - 1:
                return {"status": 0, "data": {"error": f"Connection error: {e}"}}
            time.sleep(2 ** attempt)


def _err(result: dict, context: str = "") -> str:
    data = result.get("data", {})
    msg = data.get("message", str(data)) if isinstance(data, dict) else str(data)
    hint = next((v for k, v in HINTS.items() if k in str(msg)), "")
    return json.dumps({
        "error": msg,
        "status": result.get("status"),
        "hint": hint,
        "context": context,
    }, ensure_ascii=False, indent=2)


def _page_meta(d: dict) -> dict:
    return {
        "id": d.get("id"),
        "slug": d.get("slug"),
        "title": d.get("title"),
        "page_type": d.get("page_type"),
        "created_at": d.get("created_at") or d.get("createdAt"),
        "updated_at": d.get("updated_at") or d.get("updatedAt"),
        "author": d.get("author"),
        "parent_id": d.get("parent_id") or d.get("parentId"),
        "url": f"https://wiki.yandex.ru/{d.get('slug', '')}",
    }


# ─── Page read ────────────────────────────────────────────────────────────────

@mcp.tool()
def wiki_navigate(base_slug: str) -> str:
    """
    Check if a Wiki page exists by its slug. Use before creating a page to avoid
    duplicates, or to get a page_id for further operations.

    Args:
        base_slug: Page path, e.g. "homepage/roznichnyjj-magazin/tsd"

    Returns:
        Existence status, page_id and URL if found
    """
    result = _req("GET", "/pages", params={"slug": base_slug})
    if result["status"] == 200:
        d = result["data"]
        return json.dumps({
            "exists": True,
            "id": d.get("id"),
            "title": d.get("title"),
            "slug": d.get("slug"),
            "page_type": d.get("page_type"),
            "url": f"https://wiki.yandex.ru/{d.get('slug', '')}",
        }, ensure_ascii=False, indent=2)
    return json.dumps({
        "exists": False,
        "slug": base_slug,
        "note": "Page not found. Check the slug or create it with wiki_create_page.",
    }, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_get_page(slug: str) -> str:
    """
    Get Yandex Wiki page metadata by slug (URL path).

    Args:
        slug: Page path, e.g. "homepage" or "homepage/roznichnyjj-magazin"

    Returns:
        Page metadata: id, slug, title, page_type, created_at, updated_at
    """
    result = _req("GET", "/pages", params={"slug": slug})
    if result["status"] == 200:
        return json.dumps(_page_meta(result["data"]), ensure_ascii=False, indent=2)
    return _err(result, f"wiki_get_page slug={slug}")


@mcp.tool()
def wiki_get_page_by_id(page_id: int) -> str:
    """
    Get Yandex Wiki page metadata by numeric page ID.

    Args:
        page_id: Numeric page ID (obtained from wiki_get_page)

    Returns:
        Page metadata: id, slug, title, page_type, created_at, updated_at
    """
    result = _req("GET", f"/pages/{page_id}")
    if result["status"] == 200:
        return json.dumps(_page_meta(result["data"]), ensure_ascii=False, indent=2)
    return _err(result, f"wiki_get_page_by_id id={page_id}")


@mcp.tool()
def wiki_get_page_content(page_id: int) -> str:
    """
    Get the Markdown source content of a Yandex Wiki page.
    NOTE: Works only for legacy wiki-markup pages. WYSIWYG pages return NOT_FOUND —
    their content can only be replaced via wiki_update_page, not read via API.

    Args:
        page_id: Numeric page ID (obtained from wiki_get_page)

    Returns:
        Markdown content of the page, or hint if wysiwyg page
    """
    result = _req("GET", f"/pages/{page_id}/content")
    if result["status"] == 200:
        d = result["data"]
        content = d.get("content") if isinstance(d, dict) else d
        return json.dumps({"page_id": page_id, "content": content}, ensure_ascii=False, indent=2)
    if result["status"] == 404:
        return json.dumps({
            "page_id": page_id,
            "content": None,
            "note": "WYSIWYG page — markdown content not available via API. Use wiki_update_page to overwrite content.",
        }, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_get_page_content id={page_id}")


@mcp.tool()
def wiki_list_subpages(parent_slug: str) -> str:
    """
    List direct subpages (children) of a Yandex Wiki page by parent slug.

    Args:
        parent_slug: Slug of the parent page, e.g. "homepage/roznichnyjj-magazin"

    Returns:
        List of child pages with id, slug, title, url
    """
    parent = _req("GET", "/pages", params={"slug": parent_slug})
    if parent["status"] != 200:
        return _err(parent, f"wiki_list_subpages parent_slug={parent_slug}")
    parent_id = parent["data"].get("id")
    result = _req("GET", "/pages", params={"parentId": parent_id})
    if result["status"] == 200:
        d = result["data"]
        pages = d if isinstance(d, list) else d.get("pages", d.get("items", [d] if isinstance(d, dict) and d.get("id") else []))
        items = [
            {
                "id": p.get("id"),
                "slug": p.get("slug"),
                "title": p.get("title"),
                "page_type": p.get("page_type"),
                "url": f"https://wiki.yandex.ru/{p.get('slug', '')}",
            }
            for p in (pages if isinstance(pages, list) else [])
        ]
        return json.dumps({"parent_slug": parent_slug, "parent_id": parent_id, "count": len(items), "pages": items}, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_list_subpages parent_id={parent_id}")


@mcp.tool()
def wiki_search_pages(query: str, limit: int = 20) -> str:
    """
    Search Yandex Wiki pages by title or content text.

    Args:
        query: Search query string
        limit: Maximum number of results (default 20)

    Returns:
        List of matching pages with id, slug, title, url
    """
    result = _req("GET", "/pages", params={"search": query, "limit": limit})
    if result["status"] == 200:
        d = result["data"]
        if isinstance(d, dict) and d.get("id"):
            pages = [d]
        elif isinstance(d, list):
            pages = d
        else:
            pages = d.get("pages", d.get("items", []))
        items = [
            {
                "id": p.get("id"),
                "slug": p.get("slug"),
                "title": p.get("title"),
                "url": f"https://wiki.yandex.ru/{p.get('slug', '')}",
            }
            for p in pages
        ]
        return json.dumps({"query": query, "count": len(items), "pages": items}, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_search_pages query={query}")


@mcp.tool()
def wiki_get_page_history(page_id: int) -> str:
    """
    Get revision history of a Yandex Wiki page.

    Args:
        page_id: Numeric page ID

    Returns:
        List of revisions with revision ID, author, date, comment
    """
    result = _req("GET", f"/pages/{page_id}/revisions")
    if result["status"] == 200:
        d = result["data"]
        revisions = d if isinstance(d, list) else d.get("revisions", d.get("items", []))
        items = [
            {
                "id": r.get("id") or r.get("revisionId"),
                "author": r.get("author") or r.get("createdBy"),
                "date": r.get("date") or r.get("createdAt"),
                "comment": r.get("comment"),
            }
            for r in (revisions if isinstance(revisions, list) else [])
        ]
        return json.dumps({"page_id": page_id, "count": len(items), "revisions": items}, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_get_page_history id={page_id}")


# ─── Page write ───────────────────────────────────────────────────────────────

@mcp.tool()
def wiki_create_page(slug: str, title: str, content: str) -> str:
    """
    Create a new page in Yandex Wiki. Supports YFM syntax:
    {% note info %}, {% cut "title" %}, {% list tabs %}, code blocks, tables.

    Args:
        slug: Page path (URL), e.g. "homepage/new-page"
        title: Page title
        content: Page content in Markdown/YFM format

    Returns:
        Created page metadata with ID and URL
    """
    body = {
        "page_type": "wysiwyg",
        "slug": slug,
        "title": title,
        "content": content,
    }
    result = _req("POST", "/pages", json=body)
    if result["status"] == 200:
        d = result["data"]
        return json.dumps({
            "success": True,
            "id": d.get("id"),
            "slug": d.get("slug"),
            "title": d.get("title"),
            "url": f"https://wiki.yandex.ru/{d.get('slug', '')}",
        }, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_create_page slug={slug}")


@mcp.tool()
def wiki_update_page(page_id: int, title: str = None, content: str = None) -> str:
    """
    Update an existing Yandex Wiki page (replaces current content).
    Works for both wysiwyg and legacy pages.

    Args:
        page_id: Numeric page ID
        title: New title (optional)
        content: New content in Markdown/YFM format — REPLACES existing content (optional)

    Returns:
        Success status
    """
    body: dict = {"page_type": "wysiwyg"}
    if title:
        body["title"] = title
    if content:
        body["content"] = content
    result = _req("POST", f"/pages/{page_id}", json=body)
    if result["status"] == 200:
        return json.dumps({"success": True, "message": "Page updated"}, ensure_ascii=False)
    return _err(result, f"wiki_update_page id={page_id}")


@mcp.tool()
def wiki_append_content(page_id: int, content: str, location: str = "bottom") -> str:
    """
    Append content to an existing Yandex Wiki page without replacing it.

    Args:
        page_id: Numeric page ID
        content: Content to append (Markdown/YFM format)
        location: Where to insert — "top" (top of page) or "bottom" (end of page)

    Returns:
        Success status
    """
    loc = location if location in ("top", "bottom") else "bottom"
    body = {
        "content": content,
        "body": {"location": loc},
    }
    result = _req("POST", f"/pages/{page_id}/append-content", json=body)
    if result["status"] == 200:
        return json.dumps({"success": True, "message": f"Content appended to {loc}"}, ensure_ascii=False)
    return _err(result, f"wiki_append_content id={page_id}")


@mcp.tool()
def wiki_move_page(page_id: int, new_slug: str) -> str:
    """
    Move or rename a Yandex Wiki page by changing its slug.

    Args:
        page_id: Numeric page ID to move
        new_slug: New path for the page, e.g. "homepage/new-section/page-name"

    Returns:
        Updated page metadata
    """
    body = {"slug": new_slug}
    result = _req("POST", f"/pages/{page_id}", json=body)
    if result["status"] == 200:
        d = result["data"]
        return json.dumps({
            "success": True,
            "id": d.get("id"),
            "slug": d.get("slug"),
            "url": f"https://wiki.yandex.ru/{d.get('slug', '')}",
        }, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_move_page id={page_id}")


@mcp.tool()
def wiki_copy_page(page_id: int, new_slug: str) -> str:
    """
    Copy a Yandex Wiki page to a new location.

    Args:
        page_id: Numeric ID of the source page
        new_slug: Target path for the copy, e.g. "homepage/copy-of-page"

    Returns:
        New page metadata with ID
    """
    body = {"slug": new_slug}
    result = _req("POST", f"/pages/{page_id}/clone", json=body)
    if result["status"] == 200:
        d = result["data"]
        return json.dumps({
            "success": True,
            "id": d.get("id"),
            "slug": d.get("slug"),
            "url": f"https://wiki.yandex.ru/{d.get('slug', '')}",
        }, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_copy_page id={page_id}")


@mcp.tool()
def wiki_delete_page(page_id: int) -> str:
    """
    Delete a Yandex Wiki page.

    Args:
        page_id: Numeric page ID to delete

    Returns:
        Success status
    """
    result = _req("DELETE", f"/pages/{page_id}")
    if result["status"] in (200, 204):
        return json.dumps({"success": True, "message": "Page deleted"}, ensure_ascii=False)
    return _err(result, f"wiki_delete_page id={page_id}")


# ─── Comments ─────────────────────────────────────────────────────────────────

@mcp.tool()
def wiki_get_comments(page_id: int) -> str:
    """
    Get all comments on a Yandex Wiki page.

    Args:
        page_id: Numeric page ID

    Returns:
        List of comments with author, text, date
    """
    result = _req("GET", f"/pages/{page_id}/comments")
    if result["status"] == 200:
        d = result["data"]
        comments = d if isinstance(d, list) else d.get("comments", d.get("items", []))
        items = [
            {
                "id": c.get("id"),
                "text": c.get("text"),
                "author": c.get("author") or c.get("createdBy"),
                "created_at": c.get("createdAt") or c.get("created_at"),
            }
            for c in (comments if isinstance(comments, list) else [])
        ]
        return json.dumps({"page_id": page_id, "count": len(items), "comments": items}, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_get_comments id={page_id}")


@mcp.tool()
def wiki_add_comment(page_id: int, text: str) -> str:
    """
    Add a comment to a Yandex Wiki page.

    Args:
        page_id: Numeric page ID
        text: Comment text (Markdown supported)

    Returns:
        Created comment data
    """
    result = _req("POST", f"/pages/{page_id}/comments", json={"text": text})
    if result["status"] == 200:
        d = result["data"]
        return json.dumps({
            "success": True,
            "id": d.get("id"),
            "text": d.get("text", text),
            "author": d.get("author") or d.get("createdBy"),
        }, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_add_comment id={page_id}")


# ─── Files / Attachments ──────────────────────────────────────────────────────

@mcp.tool()
def wiki_get_files(page_id: int) -> str:
    """
    List files attached to a Yandex Wiki page.

    Args:
        page_id: Numeric page ID

    Returns:
        List of files with name, url, size
    """
    result = _req("GET", f"/pages/{page_id}/files")
    if result["status"] == 200:
        d = result["data"]
        files = d if isinstance(d, list) else d.get("files", d.get("items", []))
        items = [
            {
                "name": f.get("name"),
                "url": f.get("url") or f.get("downloadUrl"),
                "size": f.get("size"),
                "created_at": f.get("createdAt"),
            }
            for f in (files if isinstance(files, list) else [])
        ]
        return json.dumps({"page_id": page_id, "count": len(items), "files": items}, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_get_files id={page_id}")


@mcp.tool()
def wiki_upload_file(page_id: int, file_path: str) -> str:
    """
    Upload a file attachment to a Yandex Wiki page.

    Args:
        page_id: Numeric page ID
        file_path: Absolute path to the local file to upload

    Returns:
        Uploaded file metadata with download URL
    """
    try:
        with open(file_path, "rb") as f:
            file_name = os.path.basename(file_path)
            result = _req("POST", f"/pages/{page_id}/files", files={"file": (file_name, f)})
        if result["status"] == 200:
            d = result["data"]
            return json.dumps({
                "success": True,
                "name": d.get("name", file_name),
                "url": d.get("url") or d.get("downloadUrl"),
            }, ensure_ascii=False, indent=2)
        return _err(result, f"wiki_upload_file id={page_id}")
    except FileNotFoundError:
        return json.dumps({"error": f"File not found: {file_path}"}, ensure_ascii=False)


# ─── Watchers ─────────────────────────────────────────────────────────────────

@mcp.tool()
def wiki_get_watchers(page_id: int) -> str:
    """
    Get list of users watching (subscribed to) a Yandex Wiki page.

    Args:
        page_id: Numeric page ID

    Returns:
        List of watchers with display name and login
    """
    result = _req("GET", f"/pages/{page_id}/watchers")
    if result["status"] == 200:
        d = result["data"]
        watchers = d if isinstance(d, list) else d.get("watchers", d.get("items", []))
        items = [
            {
                "login": w.get("login") or w.get("uid"),
                "display": w.get("display") or w.get("name"),
            }
            for w in (watchers if isinstance(watchers, list) else [])
        ]
        return json.dumps({"page_id": page_id, "count": len(items), "watchers": items}, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_get_watchers id={page_id}")


# ─── Grids (dynamic tables) ───────────────────────────────────────────────────

@mcp.tool()
def wiki_get_page_grids(page_id: int) -> str:
    """
    Get all dynamic tables (grids) associated with a page.

    Args:
        page_id: Numeric page ID

    Returns:
        List of grids with their IDs and titles
    """
    result = _req("GET", f"/pages/{page_id}/grids")
    if result["status"] == 200:
        return json.dumps(result["data"], ensure_ascii=False, indent=2)
    return _err(result, f"wiki_get_page_grids id={page_id}")


@mcp.tool()
def wiki_get_grid_data(grid_id: str) -> str:
    """
    Get contents of a dynamic table (grid) from Yandex Wiki.

    Args:
        grid_id: Grid UUID (obtained from wiki_get_page_grids)

    Returns:
        Table structure: columns and rows with data
    """
    result = _req("GET", f"/grids/{grid_id}")
    if result["status"] == 200:
        return json.dumps(result["data"], ensure_ascii=False, indent=2)
    return _err(result, f"wiki_get_grid_data id={grid_id}")


@mcp.tool()
def wiki_create_grid(page_id: int, title: str, columns: list) -> str:
    """
    Create a new dynamic table (grid) on a Yandex Wiki page.

    Args:
        page_id: Numeric page ID to attach the grid to
        title: Grid title
        columns: List of column definitions, each with 'id', 'title', 'type'
                 type can be: 'string', 'number', 'checkbox', 'date', 'employee', 'issue'
                 Example: [{"id": "col1", "title": "Name", "type": "string"}]

    Returns:
        Created grid metadata with ID
    """
    body = {"title": title, "columns": columns}
    result = _req("POST", f"/pages/{page_id}/grids", json=body)
    if result["status"] == 200:
        d = result["data"]
        return json.dumps({
            "success": True,
            "id": d.get("id"),
            "title": d.get("title"),
        }, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_create_grid page_id={page_id}")


@mcp.tool()
def wiki_add_grid_row(grid_id: str, row_data: dict) -> str:
    """
    Add a row to a dynamic table (grid) in Yandex Wiki.

    Args:
        grid_id: Grid UUID (from wiki_get_page_grids)
        row_data: Dictionary mapping column IDs to cell values
                  Example: {"col1": "John", "col2": 42}

    Returns:
        Created row data
    """
    result = _req("POST", f"/grids/{grid_id}/rows", json={"fields": row_data})
    if result["status"] == 200:
        return json.dumps({"success": True, "row": result["data"]}, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_add_grid_row grid_id={grid_id}")


@mcp.tool()
def wiki_update_grid_row(grid_id: str, row_id: str, row_data: dict) -> str:
    """
    Update a row in a dynamic table (grid) in Yandex Wiki.

    Args:
        grid_id: Grid UUID
        row_id: Row ID to update
        row_data: Dictionary mapping column IDs to new values

    Returns:
        Updated row data
    """
    result = _req("POST", f"/grids/{grid_id}/rows/{row_id}", json={"fields": row_data})
    if result["status"] == 200:
        return json.dumps({"success": True, "row": result["data"]}, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_update_grid_row grid_id={grid_id} row_id={row_id}")


if __name__ == "__main__":
    mcp.run(transport="stdio")
