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

CHUNK_SIZE = 5 * 1024 * 1024  # 5 MB — minimum chunk for upload sessions

mcp = FastMCP("yandex-wiki")

HINTS = {
    "page_type": "Hint: use page_type='wysiwyg' for new pages",
    "mutually exclusive": "Hint: append-content requires body={'location': 'bottom'}",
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


def _req_raw(method: str, path: str, retries: int = 3, **kwargs) -> requests.Response | dict:
    """Like _req but returns the raw Response object for binary downloads."""
    url = f"{WIKI_API}{path}"
    for attempt in range(retries):
        try:
            resp = requests.request(method, url, headers=_headers(), timeout=60, stream=True, **kwargs)
            return resp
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
    Get the content of a Yandex Wiki page.
    Works for both wysiwyg and legacy pages via the fields=content query parameter.

    Args:
        page_id: Numeric page ID (obtained from wiki_get_page)

    Returns:
        Page content as a string (may be None if the page has no content)
    """
    result = _req("GET", f"/pages/{page_id}", params={"fields": "content"})
    if result["status"] == 200:
        d = result["data"]
        return json.dumps({"page_id": page_id, "content": d.get("content")}, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_get_page_content id={page_id}")


@mcp.tool()
def wiki_get_descendants(page_id: int, include_self: bool = False, page_size: int = 50) -> str:
    """
    Get all descendant pages (all levels, not just direct children) of a Wiki page by ID.
    Uses cursor-based pagination. Returns pages accessible to the current user.

    Args:
        page_id: Numeric page ID of the parent page
        include_self: Include the parent page itself in results (default False)
        page_size: Number of results per page (1-100, default 50)

    Returns:
        List of descendant pages with id, slug, and pagination cursors
    """
    params = {"include_self": str(include_self).lower(), "page_size": page_size}
    all_results = []
    cursor = None

    while True:
        if cursor:
            params["cursor"] = cursor
        result = _req("GET", f"/pages/{page_id}/descendants", params=params)
        if result["status"] != 200:
            return _err(result, f"wiki_get_descendants id={page_id}")
        d = result["data"]
        pages = d.get("results", [])
        all_results.extend(pages)
        cursor = d.get("next_cursor")
        if not cursor or len(all_results) >= 500:
            break

    return json.dumps({
        "page_id": page_id,
        "count": len(all_results),
        "pages": all_results,
    }, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_get_descendants_by_slug(slug: str, include_self: bool = False, page_size: int = 50) -> str:
    """
    Get all descendant pages (all levels) of a Wiki page by its slug.
    Convenient alternative to wiki_get_descendants when you don't know the page ID.

    Args:
        slug: Page path of the parent, e.g. "homepage/roznichnyjj-magazin"
        include_self: Include the parent page itself in results (default False)
        page_size: Number of results per page (1-100, default 50)

    Returns:
        List of descendant pages with id, slug, and pagination cursors
    """
    params = {"slug": slug, "include_self": str(include_self).lower(), "page_size": page_size}
    all_results = []
    cursor = None

    while True:
        if cursor:
            params["cursor"] = cursor
        result = _req("GET", "/pages/descendants", params=params)
        if result["status"] != 200:
            return _err(result, f"wiki_get_descendants_by_slug slug={slug}")
        d = result["data"]
        pages = d.get("results", [])
        all_results.extend(pages)
        cursor = d.get("next_cursor")
        if not cursor or len(all_results) >= 500:
            break

    return json.dumps({
        "slug": slug,
        "count": len(all_results),
        "pages": all_results,
    }, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_search_pages(query: str, limit: int = 20) -> str:
    """
    Look up a Yandex Wiki page by its exact slug.
    Note: Yandex Wiki API does not support full-text search.
    For browsing a section use wiki_get_descendants_by_slug; for exact slug lookup use wiki_navigate.

    Args:
        query: Exact page slug, e.g. "homepage/section/page-name"
        limit: Ignored (kept for compatibility)

    Returns:
        Page metadata if found, or empty result with a note
    """
    result = _req("GET", "/pages", params={"slug": query})
    if result["status"] == 200:
        d = result["data"]
        return json.dumps({
            "query": query,
            "count": 1,
            "pages": [{
                "id": d.get("id"),
                "slug": d.get("slug"),
                "title": d.get("title"),
                "url": f"https://wiki.yandex.ru/{d.get('slug', '')}",
            }],
            "note": "Yandex Wiki API does not support full-text search. Exact slug match only.",
        }, ensure_ascii=False, indent=2)
    return json.dumps({
        "query": query,
        "count": 0,
        "pages": [],
        "note": "Page not found. Yandex Wiki API does not support full-text search — only exact slug lookups.",
    }, ensure_ascii=False, indent=2)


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


def _clone_page_sync(page_id: int, target_slug: str, title: str = None,
                      poll_timeout: float = 25.0, poll_interval: float = 1.0) -> dict:
    """
    Clone a page via the real Yandex Wiki API (POST /pages/{id}/clone + poll
    /operations/clone/{task_id}) and wait for the async operation to finish.

    IMPORTANT: the API field is "target", not "slug" — using "slug" is silently
    ignored by the API (no validation error, no effect), which is exactly the
    bug this rewrite fixes.

    Returns a dict: {"ok": bool, "id": int|None, "slug": str|None, "error": str|None}
    """
    body: dict = {"target": target_slug}
    if title:
        body["title"] = title
    result = _req("POST", f"/pages/{page_id}/clone", json=body)
    if result["status"] != 200:
        return {"ok": False, "id": None, "slug": None, "error": _err(result, f"clone id={page_id}")}

    data = result["data"] if isinstance(result["data"], dict) else {}
    task_id = (data.get("operation") or {}).get("id")
    if not task_id:
        return {"ok": False, "id": None, "slug": None,
                "error": f"No operation id in clone response for page {page_id}: {data}"}

    deadline = time.time() + poll_timeout
    while time.time() < deadline:
        op = _req("GET", f"/operations/clone/{task_id}")
        if op["status"] != 200:
            return {"ok": False, "id": None, "slug": None,
                    "error": _err(op, f"clone status task_id={task_id}")}
        op_data = op["data"] if isinstance(op["data"], dict) else {}
        status = op_data.get("status")
        if status == "success":
            page = (op_data.get("result") or {}).get("page") or {}
            return {"ok": True, "id": page.get("id"), "slug": page.get("slug"), "error": None}
        if status == "failed":
            return {"ok": False, "id": None, "slug": None,
                    "error": f"Clone operation failed for page {page_id} -> {target_slug}: {op_data}"}
        time.sleep(poll_interval)

    return {"ok": False, "id": None, "slug": None,
            "error": f"Clone operation timed out after {poll_timeout}s for page {page_id} -> {target_slug}"}


@mcp.tool()
def wiki_copy_page(page_id: int, new_slug: str, title: str = None) -> str:
    """
    Copy a Yandex Wiki page to a new location (real async clone, polled to completion).

    The copy gets a NEW page_id. Comments and edit history are NOT carried over —
    only current title/content. Fails with an error if new_slug is already taken
    (SLUG_OCCUPIED) instead of silently doing nothing.

    Args:
        page_id: Numeric ID of the source page
        new_slug: Target path for the copy, e.g. "homepage/copy-of-page"
        title: Optional new title for the copy (default: keep source title)

    Returns:
        New page metadata with ID, or an error if cloning failed/timed out
    """
    r = _clone_page_sync(page_id, new_slug, title=title)
    if r["ok"]:
        return json.dumps({
            "success": True,
            "source_id": page_id,
            "id": r["id"],
            "slug": r["slug"],
            "url": f"https://wiki.yandex.ru/{r['slug']}",
        }, ensure_ascii=False, indent=2)
    return json.dumps({"success": False, "error": r["error"], "context": f"wiki_copy_page id={page_id}"},
                       ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_move_page(page_id: int, new_slug: str) -> str:
    """
    Move or rename a single Yandex Wiki page (no children) to a new slug.

    LIMITATION (Yandex Wiki public API, verified 2026-07-24): the API has no
    real "move"/"rename" endpoint — POST /pages/{id} only accepts
    title/content/redirect, "slug" in that body is silently ignored. The only
    way to relocate content via API is clone (copy to new address, new page_id)
    + delete the original. This function does exactly that, honestly:

      1. Clone the page to new_slug and poll until the clone actually succeeds.
      2. Only if the clone succeeded, delete the original page_id.
      3. If cloning fails for any reason, the original is left untouched and
         an error is returned — nothing is ever deleted on a failed clone.

    Consequences you must know: the page gets a NEW page_id (old links/bookmarks
    to the numeric id break), and comments + edit history are NOT preserved
    (only current title/content transfer). If you need the real Wiki id/history
    preserved, use the "Move page" action in the Wiki web UI instead.

    Refuses to run if the page currently has descendants (children would be
    orphaned) — use wiki_move_subtree for pages with children.

    Args:
        page_id: Numeric page ID to move
        new_slug: New path for the page, e.g. "homepage/new-section/page-name"

    Returns:
        New page metadata (new id + slug) on success, or a clear error — never
        a false-positive success.
    """
    desc = _req("GET", f"/pages/{page_id}/descendants", params={"page_size": 1})
    if desc["status"] == 200 and isinstance(desc["data"], dict) and desc["data"].get("results"):
        return json.dumps({
            "success": False,
            "error": "Page has descendants; moving it alone would orphan them.",
            "hint": "Use wiki_move_subtree(old_prefix=<current slug>, new_prefix=new_slug) instead.",
        }, ensure_ascii=False, indent=2)

    r = _clone_page_sync(page_id, new_slug)
    if not r["ok"]:
        return json.dumps({"success": False, "error": r["error"], "context": f"wiki_move_page id={page_id}"},
                           ensure_ascii=False, indent=2)

    del_result = _req("DELETE", f"/pages/{page_id}")
    if del_result["status"] not in (200, 204):
        return json.dumps({
            "success": False,
            "error": "Clone succeeded but deleting the original failed — you now have BOTH pages, please clean up manually.",
            "new_id": r["id"],
            "new_slug": r["slug"],
            "old_id_not_deleted": page_id,
            "delete_error": _err(del_result, f"delete id={page_id}"),
        }, ensure_ascii=False, indent=2)

    return json.dumps({
        "success": True,
        "old_id": page_id,
        "new_id": r["id"],
        "slug": r["slug"],
        "url": f"https://wiki.yandex.ru/{r['slug']}",
        "note": "Moved via clone+delete: page_id changed, comments/history were not carried over.",
    }, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_move_subtree(old_prefix: str, new_prefix: str, dry_run: bool = True) -> str:
    """
    Move a page AND ALL of its descendants from one slug prefix to another.
    This is the real building block for reorganizing a Wiki section, since the
    API has no true move (see wiki_move_page docstring for why).

    Safety model (all-or-nothing on the destructive part):
      1. Resolve old_prefix to a page_id, fetch it plus every descendant
         (include_self=True).
      2. Compute new_slug for each page by replacing the old_prefix with
         new_prefix (preserving the relative sub-path).
      3. Clone EVERY page to its new_slug first. If ANY clone fails, STOP:
         nothing is deleted, and any already-created clones are rolled back
         (deleted) automatically so you are left exactly where you started.
      4. Only if ALL clones succeeded, delete ALL original pages.
      5. Returns the full old_id -> new_id/new_slug mapping.

    Consequences: every moved page gets a NEW page_id; comments and edit
    history are not preserved (current title/content only). Run with
    dry_run=True first (default) to preview the exact mapping with zero writes.

    Args:
        old_prefix: Current slug of the subtree root, e.g. "homepage/a/old-name"
        new_prefix: Target slug for the subtree root, e.g. "homepage/b/new-name"
        dry_run: If True (default), only compute and return the planned mapping —
                 no clone/delete calls are made at all.

    Returns:
        Planned or executed old->new mapping, and a summary of what happened.
    """
    root = _req("GET", "/pages", params={"slug": old_prefix})
    if root["status"] != 200:
        return _err(root, f"wiki_move_subtree old_prefix={old_prefix}")
    root_id = root["data"].get("id")

    all_pages = []
    cursor = None
    params = {"include_self": "true", "page_size": 100}
    while True:
        if cursor:
            params["cursor"] = cursor
        d_result = _req("GET", f"/pages/{root_id}/descendants", params=params)
        if d_result["status"] != 200:
            return _err(d_result, f"wiki_move_subtree descendants of {old_prefix}")
        d = d_result["data"]
        all_pages.extend(d.get("results", []))
        cursor = d.get("next_cursor")
        if not cursor or len(all_pages) >= 1000:
            break

    plan = []
    for p in all_pages:
        slug = p["slug"]
        if not (slug == old_prefix or slug.startswith(old_prefix + "/")):
            continue
        suffix = slug[len(old_prefix):]
        plan.append({"old_id": p["id"], "old_slug": slug, "new_slug": new_prefix + suffix})

    if dry_run:
        return json.dumps({
            "dry_run": True,
            "old_prefix": old_prefix,
            "new_prefix": new_prefix,
            "page_count": len(plan),
            "plan": plan,
        }, ensure_ascii=False, indent=2)

    done = []
    for item in plan:
        r = _clone_page_sync(item["old_id"], item["new_slug"])
        if not r["ok"]:
            rollback_errors = []
            for created in done:
                rb = _req("DELETE", f"/pages/{created['new_id']}")
                if rb["status"] not in (200, 204):
                    rollback_errors.append({"new_id": created["new_id"], "error": rb["data"]})
            return json.dumps({
                "success": False,
                "error": f"Clone failed for {item['old_slug']} -> {item['new_slug']}: {r['error']}",
                "rolled_back_clones": len(done) - len(rollback_errors),
                "rollback_errors": rollback_errors,
                "note": "No original pages were touched — safe to retry.",
            }, ensure_ascii=False, indent=2)
        done.append({"old_id": item["old_id"], "old_slug": item["old_slug"],
                     "new_id": r["id"], "new_slug": r["slug"]})

    delete_errors = []
    for item in done:
        del_result = _req("DELETE", f"/pages/{item['old_id']}")
        if del_result["status"] not in (200, 204):
            delete_errors.append({"old_id": item["old_id"], "old_slug": item["old_slug"],
                                   "error": del_result["data"]})

    return json.dumps({
        "success": len(delete_errors) == 0,
        "old_prefix": old_prefix,
        "new_prefix": new_prefix,
        "page_count": len(done),
        "mapping": done,
        "delete_errors": delete_errors or None,
        "note": "Moved via clone+delete: page_ids changed, comments/history were not carried over.",
    }, ensure_ascii=False, indent=2)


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


# ─── Attachments (files) ─────────────────────────────────────────────────────

def _attachment_item(a: dict) -> dict:
    user = a.get("user", {})
    return {
        "id": a.get("id"),
        "name": a.get("name"),
        "download_url": a.get("download_url"),
        "size": a.get("size"),
        "mimetype": a.get("mimetype"),
        "description": a.get("description"),
        "has_preview": a.get("has_preview"),
        "check_status": a.get("check_status"),
        "created_at": a.get("created_at"),
        "author": user.get("display_name") or user.get("username"),
    }


@mcp.tool()
def wiki_get_attachments(page_id: int, order_by: str = "created_at", order_direction: str = "desc") -> str:
    """
    List files attached to a Yandex Wiki page with full metadata.

    Args:
        page_id: Numeric page ID
        order_by: Sort field — "name", "size", or "created_at" (default)
        order_direction: Sort direction — "asc" or "desc" (default)

    Returns:
        List of attachments with id, name, download_url, size, mimetype
    """
    params = {"order_by": order_by, "order_direction": order_direction, "page_size": 100}
    all_results = []
    cursor = None

    while True:
        if cursor:
            params["cursor"] = cursor
        result = _req("GET", f"/pages/{page_id}/attachments", params=params)
        if result["status"] != 200:
            return _err(result, f"wiki_get_attachments id={page_id}")
        d = result["data"]
        attachments = d.get("results", [])
        all_results.extend([_attachment_item(a) for a in attachments])
        cursor = d.get("next_cursor")
        if not cursor or len(all_results) >= 500:
            break

    return json.dumps({
        "page_id": page_id,
        "count": len(all_results),
        "attachments": all_results,
    }, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_upload_file(page_id: int, file_path: str) -> str:
    """
    Upload a local file to a Yandex Wiki page as an attachment.
    Handles the full upload session flow: create session → upload parts → finish → attach.

    Args:
        page_id: Numeric page ID to attach the file to
        file_path: Absolute path to the local file to upload

    Returns:
        Uploaded attachment metadata with download URL
    """
    try:
        file_size = os.path.getsize(file_path)
        file_name = os.path.basename(file_path)
    except FileNotFoundError:
        return json.dumps({"error": f"File not found: {file_path}"}, ensure_ascii=False)

    # Step 1: Create upload session
    session_result = _req("POST", "/upload_sessions", json={"file_name": file_name, "file_size": file_size})
    if session_result["status"] != 200:
        return _err(session_result, "Failed to create upload session")
    session_id = session_result["data"].get("session_id")
    if not session_id:
        return json.dumps({"error": "No session_id returned", "data": session_result["data"]}, ensure_ascii=False)

    # Step 2: Upload file in chunks
    try:
        with open(file_path, "rb") as f:
            part_number = 1
            while True:
                chunk = f.read(CHUNK_SIZE)
                if not chunk:
                    break
                url = f"{WIKI_API}/upload_sessions/{session_id}/upload_part"
                resp = requests.put(
                    url,
                    headers={**_headers(), "Content-Type": "application/octet-stream"},
                    params={"part_number": part_number},
                    data=chunk,
                    timeout=120,
                )
                if resp.status_code != 200:
                    return json.dumps({
                        "error": f"Upload part {part_number} failed",
                        "status": resp.status_code,
                        "detail": resp.text[:500],
                    }, ensure_ascii=False)
                part_number += 1
    except Exception as e:
        return json.dumps({"error": f"File read/upload error: {e}"}, ensure_ascii=False)

    # Step 3: Finish upload session
    finish_result = _req("POST", f"/upload_sessions/{session_id}/finish")
    if finish_result["status"] != 200:
        return _err(finish_result, "Failed to finish upload session")

    # Step 4: Attach file to page
    attach_result = _req("POST", f"/pages/{page_id}/attachments", json={"upload_sessions": [session_id]})
    if attach_result["status"] != 200:
        return _err(attach_result, f"Failed to attach file to page {page_id}")

    results = attach_result["data"].get("results", [])
    if results:
        a = results[0]
        return json.dumps({
            "success": True,
            "id": a.get("id"),
            "name": a.get("name"),
            "download_url": a.get("download_url"),
            "size": a.get("size"),
            "mimetype": a.get("mimetype"),
        }, ensure_ascii=False, indent=2)
    return json.dumps({"success": True, "message": "File attached", "session_id": session_id}, ensure_ascii=False)


@mcp.tool()
def wiki_download_file(page_id: int, file_id: int, save_path: str) -> str:
    """
    Download an attached file from a Yandex Wiki page and save it locally.

    Args:
        page_id: Numeric page ID where the file is attached
        file_id: Numeric file ID (from wiki_get_attachments)
        save_path: Absolute local path where the file should be saved

    Returns:
        Success status with saved file path and size
    """
    resp = _req_raw("GET", f"/pages/{page_id}/attachments/{file_id}/download")
    if isinstance(resp, dict):
        return _err(resp, f"wiki_download_file page={page_id} file={file_id}")
    if resp.status_code != 200:
        return json.dumps({
            "error": f"Download failed with status {resp.status_code}",
            "detail": resp.text[:500] if hasattr(resp, "text") else "",
        }, ensure_ascii=False)

    try:
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        total = 0
        with open(save_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
                total += len(chunk)
        return json.dumps({
            "success": True,
            "saved_to": save_path,
            "size_bytes": total,
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Failed to save file: {e}"}, ensure_ascii=False)


@mcp.tool()
def wiki_download_file_by_url(slug: str, filename: str, save_path: str) -> str:
    """
    Download an attached file by page slug and filename, and save it locally.
    Works even if the page was moved (follows redirects).

    Args:
        slug: Page slug, e.g. "homepage/section/page-name"
        filename: Name of the attached file, e.g. "document.pdf"
        save_path: Absolute local path where the file should be saved

    Returns:
        Success status with saved file path and size
    """
    url_param = f"{slug}/.files/{filename}"
    resp = _req_raw("GET", "/pages/attachments/download_by_url", params={"url": url_param, "download": "true"})
    if isinstance(resp, dict):
        return _err(resp, f"wiki_download_file_by_url slug={slug} file={filename}")
    if resp.status_code != 200:
        return json.dumps({
            "error": f"Download failed with status {resp.status_code}",
            "detail": resp.text[:500] if hasattr(resp, "text") else "",
        }, ensure_ascii=False)

    try:
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        total = 0
        with open(save_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=8192):
                f.write(chunk)
                total += len(chunk)
        return json.dumps({
            "success": True,
            "saved_to": save_path,
            "size_bytes": total,
        }, ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"Failed to save file: {e}"}, ensure_ascii=False)


@mcp.tool()
def wiki_delete_file(page_id: int, file_id: int) -> str:
    """
    Delete an attached file from a Yandex Wiki page.

    Args:
        page_id: Numeric page ID
        file_id: Numeric file ID to delete (from wiki_get_attachments)

    Returns:
        Success status
    """
    result = _req("DELETE", f"/pages/{page_id}/attachments/{file_id}")
    if result["status"] in (200, 204):
        return json.dumps({"success": True, "message": f"File {file_id} deleted from page {page_id}"}, ensure_ascii=False)
    return _err(result, f"wiki_delete_file page={page_id} file={file_id}")


# ─── Comments ─────────────────────────────────────────────────────────────────

def _comment_item(c: dict) -> dict:
    author = c.get("author", {})
    return {
        "id": c.get("id"),
        "body": c.get("body"),
        "inline_text": c.get("inline_text"),
        "parent_id": c.get("parent_id"),
        "thread_id": c.get("thread_id"),
        "author": author.get("display_name") or author.get("username"),
        "created_at": c.get("created_at"),
        "is_deleted": c.get("is_deleted"),
        "resolve_status": c.get("resolve_status"),
    }


@mcp.tool()
def wiki_get_comments(page_id: int, status_filter: str = None, order_direction: str = "desc") -> str:
    """
    Get all comments on a Yandex Wiki page with threading info.

    Args:
        page_id: Numeric page ID
        status_filter: Filter by status — "resolved", "unresolved", or None for all
        order_direction: Sort direction — "asc" or "desc" (default, newest first)

    Returns:
        List of comments with body, author, thread info, reactions
    """
    params = {"order_by": "created_at", "order_direction": order_direction, "page_size": 100}
    if status_filter in ("resolved", "unresolved"):
        params["status_filter"] = status_filter

    all_results = []
    cursor = None

    while True:
        if cursor:
            params["cursor"] = cursor
        result = _req("GET", f"/pages/{page_id}/comments", params=params)
        if result["status"] != 200:
            return _err(result, f"wiki_get_comments id={page_id}")
        d = result["data"]
        comments = d.get("results", [])
        for c in comments:
            item = _comment_item(c)
            thread_info = c.get("thread_info")
            if thread_info:
                item["thread_replies"] = thread_info.get("total_posts", 0)
            all_results.append(item)
        cursor = d.get("next_cursor")
        if not cursor or len(all_results) >= 500:
            break

    return json.dumps({
        "page_id": page_id,
        "count": len(all_results),
        "comments": all_results,
    }, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_add_comment(page_id: int, body: str, parent_id: int = None, thread_id: int = None) -> str:
    """
    Add a comment to a Yandex Wiki page. Can also reply to an existing comment thread.

    Args:
        page_id: Numeric page ID
        body: Comment text (Markdown supported)
        parent_id: ID of the parent comment to reply to (optional)
        thread_id: Thread ID to add a reply to (optional)

    Returns:
        Created comment data with ID
    """
    payload: dict = {"body": body}
    if parent_id is not None:
        payload["parent_id"] = parent_id
    if thread_id is not None:
        payload["thread_id"] = thread_id

    result = _req("POST", f"/pages/{page_id}/comments", json=payload)
    if result["status"] == 200:
        d = result["data"]
        return json.dumps({
            "success": True,
            **_comment_item(d),
        }, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_add_comment id={page_id}")


@mcp.tool()
def wiki_get_comment_thread(page_id: int, comment_id: int) -> str:
    """
    Get all replies in a comment thread on a Yandex Wiki page.

    Args:
        page_id: Numeric page ID
        comment_id: ID of the root comment of the thread

    Returns:
        List of comments in the thread
    """
    params = {"page_size": 50}
    all_results = []
    cursor = None

    while True:
        if cursor:
            params["cursor"] = cursor
        result = _req("GET", f"/pages/{page_id}/comments/{comment_id}/thread", params=params)
        if result["status"] != 200:
            return _err(result, f"wiki_get_comment_thread page={page_id} comment={comment_id}")
        d = result["data"]
        comments = d.get("results", [])
        all_results.extend([_comment_item(c) for c in comments])
        cursor = d.get("next_cursor")
        if not cursor or len(all_results) >= 200:
            break

    return json.dumps({
        "page_id": page_id,
        "comment_id": comment_id,
        "count": len(all_results),
        "thread": all_results,
    }, ensure_ascii=False, indent=2)


@mcp.tool()
def wiki_delete_comment(page_id: int, comment_id: int) -> str:
    """
    Delete a comment from a Yandex Wiki page.

    Args:
        page_id: Numeric page ID
        comment_id: Numeric comment ID to delete

    Returns:
        Success status with remaining comments count
    """
    result = _req("DELETE", f"/pages/{page_id}/comments/{comment_id}")
    if result["status"] == 200:
        d = result["data"]
        return json.dumps({
            "success": True,
            "message": f"Comment {comment_id} deleted",
            "comments_count": d.get("comments_count") if isinstance(d, dict) else None,
        }, ensure_ascii=False, indent=2)
    return _err(result, f"wiki_delete_comment page={page_id} comment={comment_id}")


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
