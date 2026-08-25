#!/usr/bin/env python3
"""
MCP server for Red Hat Developer blog/article search.

Exposes two tools:
  - search_rhdp: query the Hydra/Solr search API
  - fetch_rhdp_page: retrieve full article text from a developers.redhat.com URL
"""

import json
import re
import urllib.error
import urllib.request

from mcp.server.mcpserver import MCPServer

from rhdp_blog_search import CONTENT_TYPES, SORT_OPTIONS, search

mcp = MCPServer(
    "rhdp-blog-search",
    instructions=(
        "Search and read Red Hat Developer blogs and articles. "
        "Use search_rhdp to find content, then fetch_rhdp_page to read specific articles."
    ),
)

USER_AGENT = "rhdp-blog-search/1.0"


def _extract_article_text(html: str) -> str:
    """Extract article body text from a developers.redhat.com page."""
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        return _extract_article_text_fallback(html)

    soup = BeautifulSoup(html, "html.parser")

    for tag in soup.find_all(["script", "style", "nav", "footer", "header",
                              "noscript", "iframe"]):
        tag.decompose()

    article = (
        soup.find("article")
        or soup.find("div", class_=re.compile(r"field--name-body|node__content|article-body"))
        or soup.find("main")
    )
    if not article:
        return ""

    lines = []
    for el in article.find_all(["h1", "h2", "h3", "h4", "p", "li", "pre", "blockquote", "td"]):
        text = el.get_text(separator=" ", strip=True)
        if not text:
            continue
        if el.name.startswith("h"):
            level = int(el.name[1])
            lines.append(f"{'#' * level} {text}")
        elif el.name == "li":
            lines.append(f"- {text}")
        elif el.name == "pre":
            lines.append(f"```\n{text}\n```")
        else:
            lines.append(text)

    return "\n\n".join(lines)


def _extract_article_text_fallback(html: str) -> str:
    """Regex fallback if beautifulsoup is unavailable."""
    html = re.sub(r"<(script|style|nav|footer|header)[^>]*>.*?</\1>", "", html, flags=re.S)
    html = re.sub(r"<[^>]+>", "\n", html)
    html = re.sub(r"\n{3,}", "\n\n", html)
    return html.strip()[:10000]


@mcp.tool()
def search_rhdp(
    query: str,
    content_type: str = "blog_post",
    product: str = "",
    topic: str = "",
    sort: str = "relevant",
    max_results: int = 10,
) -> str:
    """Search Red Hat Developer content (blogs, articles, docs).

    Args:
        query: Search terms (e.g. "openshift virtualization")
        content_type: Filter by type. Options: article, blog_post, books, cheat_sheet, events, learning_path, video_resource. Use comma-separated for multiple.
        product: Filter by product name (e.g. "Red Hat OpenShift"). Comma-separated for multiple.
        topic: Filter by topic (e.g. "Kubernetes"). Comma-separated for multiple.
        sort: Sort order: relevant, newest, oldest
        max_results: Number of results to return (max 50)
    """
    max_results = min(max_results, 50)

    ct = [t.strip() for t in content_type.split(",") if t.strip()] if content_type else None
    prod = [p.strip() for p in product.split(",") if p.strip()] if product else None
    top = [t.strip() for t in topic.split(",") if t.strip()] if topic else None

    if sort not in SORT_OPTIONS:
        sort = "relevant"

    try:
        data = search(
            query=query,
            content_type=ct,
            product=prod,
            topic=top,
            sort=sort,
            start=0,
            rows=max_results,
        )
    except urllib.error.HTTPError as e:
        return json.dumps({"error": f"HTTP {e.code}: {e.reason}"})
    except urllib.error.URLError as e:
        return json.dumps({"error": str(e.reason)})

    docs = data.get("response", {}).get("docs", [])
    num_found = data.get("response", {}).get("numFound", 0)

    results = []
    for doc in docs:
        entry = {
            "title": doc.get("title", ""),
            "url": doc.get("uri", doc.get("view_uri", "")),
            "type": doc.get("documentKind", ""),
            "created": doc.get("createdDate", ""),
            "product": doc.get("product", []),
            "topic": doc.get("topic", []),
            "abstract": doc.get("abstract", ""),
        }
        results.append(entry)

    return json.dumps({
        "total": num_found,
        "returned": len(results),
        "results": results,
    }, indent=2)


@mcp.tool()
def fetch_rhdp_page(url: str) -> str:
    """Fetch the full text of a Red Hat Developer blog post or article.

    Args:
        url: URL of a developers.redhat.com page (from search_rhdp results)
    """
    if "redhat.com" not in url:
        return json.dumps({"error": "Only redhat.com URLs are supported"})

    req = urllib.request.Request(url)
    req.remove_header("User-agent")

    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            html = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return json.dumps({"error": f"HTTP {e.code}: {e.reason}"})
    except urllib.error.URLError as e:
        return json.dumps({"error": str(e.reason)})

    text = _extract_article_text(html)
    if not text:
        return json.dumps({"error": "Could not extract article content"})

    if len(text) > 15000:
        text = text[:15000] + "\n\n[Content truncated at 15000 characters]"

    return json.dumps({
        "url": url,
        "content": text,
    })


if __name__ == "__main__":
    import asyncio
    asyncio.run(mcp.run_stdio_async())
