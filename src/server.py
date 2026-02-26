#!/usr/bin/env python3
"""MCP server for Yandex Wiki API."""

import os
import json
import requests
from mcp.server.fastmcp import FastMCP
from dotenv import load_dotenv

load_dotenv()

WIKI_API = "https://api.wiki.yandex.net/v1"
TOKEN = os.getenv("YANDEX_WIKI_TOKEN")
ORG_ID = os.getenv("YANDEX_WIKI_ORG_ID")
ORG_TYPE = os.getenv("YANDEX_WIKI_ORG_TYPE", "cloud")  # "cloud" or "360"

mcp = FastMCP("yandex-wiki")


def _headers() -> dict:
    h = {"Authorization": f"OAuth {TOKEN}"}
    if ORG_TYPE == "cloud":
        h["X-Cloud-Org-Id"] = ORG_ID
    else:
        h["X-Org-Id"] = ORG_ID
    return h


def _req(method: str, path: str, **kwargs) -> dict:
    url = f"{WIKI_API}{path}"
    resp = requests.request(method, url, headers=_headers(), timeout=15, **kwargs)
    try:
        return {"status": resp.status_code, "data": resp.json()}
    except Exception:
        return {"status": resp.status_code, "data": resp.text}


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
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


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
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_get_page_content(page_id: int) -> str:
    """
    Get the Markdown source content of a Yandex Wiki page.
    Works only for pages created in Markdown mode (page_type = "markdown").
    WYSIWYG pages cannot be read via API — their content will be empty or unavailable.

    Args:
        page_id: Numeric page ID (obtained from wiki_get_page)

    Returns:
        Markdown content of the page
    """
    result = _req("GET", f"/pages/{page_id}/content")
    if result["status"] == 200:
        d = result["data"]
        content = d.get("content") if isinstance(d, dict) else d
        return json.dumps({"page_id": page_id, "content": content}, ensure_ascii=False, indent=2)
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_list_subpages(parent_id: int) -> str:
    """
    List direct subpages (children) of a Yandex Wiki page.

    Args:
        parent_id: Numeric ID of the parent page

    Returns:
        List of child pages with id, slug, title
    """
    result = _req("GET", "/pages", params={"parentId": parent_id})
    if result["status"] == 200:
        d = result["data"]
        pages = d if isinstance(d, list) else d.get("pages", d.get("items", []))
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
        return json.dumps({"parent_id": parent_id, "count": len(items), "pages": items}, ensure_ascii=False, indent=2)
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_create_page(slug: str, title: str, content: str) -> str:
    """
    Create a new page in Yandex Wiki in Markdown mode.
    Use YFM (Yandex Flavored Markdown) syntax: {% note %}, {% cut %}, tables, etc.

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
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_update_page(page_id: int, title: str = None, content: str = None) -> str:
    """
    Update an existing Yandex Wiki page (replaces current content).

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
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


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
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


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
    body = {
        "content": content,
        "body": {"location": location if location in ("top", "bottom") else "bottom"},
    }
    result = _req("POST", f"/pages/{page_id}/append-content", json=body)
    if result["status"] == 200:
        return json.dumps({"success": True, "message": f"Content appended to {location}"}, ensure_ascii=False)
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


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
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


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
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_get_page_grids(page_id: int) -> str:
    """
    Get all dynamic tables (grids) associated with a page.

    Args:
        page_id: Numeric page ID

    Returns:
        List of grids (tables) on this page with their IDs and titles
    """
    result = _req("GET", f"/pages/{page_id}/grids")
    if result["status"] == 200:
        return json.dumps(result["data"], ensure_ascii=False, indent=2)
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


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
    return json.dumps({"error": result["data"]}, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_navigate(base_slug: str) -> str:
    """
    Check if a Wiki page exists by its slug. Use before creating a page to avoid duplicates,
    or to get a page_id for further operations.

    Args:
        base_slug: Page path to check, e.g. "homepage/roznichnyjj-magazin/tsd"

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


if __name__ == "__main__":
    mcp.run(transport="stdio")
