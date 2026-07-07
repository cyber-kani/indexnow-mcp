#!/usr/bin/env python3
"""IndexNow MCP server.

Lets any MCP-aware AI agent (Claude Code, Claude Desktop, Cursor, ...) submit
URLs to search engines instantly via the IndexNow protocol — Bing, Yandex,
Seznam and Naver pick up submissions within minutes instead of waiting for a
recrawl.

Built by Cloudcoder — https://cloudcoder.dev
"""
from __future__ import annotations

import json
import os
import secrets
import urllib.request
from urllib.parse import urlparse

from mcp.server.fastmcp import FastMCP

INDEXNOW_ENDPOINT = "https://api.indexnow.org/indexnow"

mcp = FastMCP(
    "indexnow",
    instructions=(
        "Submit URLs to search engines (Bing, Yandex, Seznam, Naver) instantly "
        "via the IndexNow protocol. Typical flow for a new site: "
        "generate_key -> host the key file at the site root -> verify_key -> "
        "submit_urls after every content change."
    ),
)


USER_AGENT = "indexnow-mcp/1.0 (+https://github.com/cyber-kani/indexnow-mcp)"


def _http(url: str, data: bytes | None = None, headers: dict | None = None) -> tuple[int, str]:
    hdrs = {"User-Agent": USER_AGENT}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")[:500]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:500]


def _host_of(url_or_host: str) -> str:
    if "://" in url_or_host:
        return urlparse(url_or_host).netloc
    return url_or_host.strip("/")


@mcp.tool()
def generate_key() -> str:
    """Generate a new 32-character IndexNow key.

    Host the returned key as a text file at https://<your-site>/<key>.txt
    (file content = the key itself), then call verify_key.
    """
    key = secrets.token_hex(16)
    return json.dumps({
        "key": key,
        "next_steps": [
            f"Create a file named {key}.txt at your site root",
            f"File content must be exactly: {key}",
            "Then call verify_key(host, key) to confirm",
        ],
    })


@mcp.tool()
def verify_key(host: str, key: str) -> str:
    """Check that the IndexNow key file is reachable at https://<host>/<key>.txt.

    Args:
        host: site hostname, e.g. example.com (a full URL also works)
        key: the IndexNow key
    """
    host = _host_of(host)
    key_url = f"https://{host}/{key}.txt"
    status, body = _http(key_url)
    ok = status == 200 and key in body
    return json.dumps({
        "ok": ok,
        "key_url": key_url,
        "http_status": status,
        "detail": "key file valid" if ok else f"expected file containing the key, got: {body[:100]!r}",
    })


@mcp.tool()
def submit_urls(host: str, key: str, urls: list[str], key_location: str = "") -> str:
    """Submit up to 10,000 URLs to all IndexNow search engines in one call.

    Args:
        host: site hostname the URLs belong to, e.g. example.com
        key: your IndexNow key (see generate_key / verify_key)
        urls: absolute URLs to submit, all on the same host
        key_location: optional explicit key file URL, defaults to https://<host>/<key>.txt
    """
    host = _host_of(host)
    if not urls:
        return json.dumps({"ok": False, "error": "urls list is empty"})
    if len(urls) > 10000:
        return json.dumps({"ok": False, "error": "IndexNow allows max 10,000 URLs per call"})
    bad = [u for u in urls if _host_of(u) not in (host, "www." + host)]
    if bad:
        return json.dumps({"ok": False, "error": f"URLs not on host {host}", "offending": bad[:5]})

    payload = {
        "host": host,
        "key": key,
        "keyLocation": key_location or f"https://{host}/{key}.txt",
        "urlList": urls,
    }
    status, body = _http(
        INDEXNOW_ENDPOINT,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json; charset=utf-8"},
    )
    return json.dumps({
        "ok": status in (200, 202),
        "http_status": status,
        "submitted": len(urls),
        "engines": ["Bing", "Yandex", "Seznam", "Naver"],
        "response": body,
        "note": "200/202 = accepted. Engines typically process within minutes.",
    })


@mcp.tool()
def submit_sitemap(host: str, key: str, sitemap_url: str, key_location: str = "") -> str:
    """Fetch a sitemap.xml and submit every <loc> URL it contains via IndexNow.

    Args:
        host: site hostname, e.g. example.com
        key: your IndexNow key
        sitemap_url: full URL of the sitemap, e.g. https://example.com/sitemap.xml
        key_location: optional explicit key file URL
    """
    import re as _re
    try:
        with urllib.request.urlopen(urllib.request.Request(sitemap_url, headers={"User-Agent": USER_AGENT}), timeout=30) as resp:
            full = resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return json.dumps({"ok": False, "error": f"sitemap fetch returned HTTP {e.code}"})
    urls = _re.findall(r"<loc>\s*(.*?)\s*</loc>", full)
    if not urls:
        return json.dumps({"ok": False, "error": "no <loc> entries found in sitemap"})
    return submit_urls(host, key, urls, key_location)


if __name__ == "__main__":
    mcp.run()
