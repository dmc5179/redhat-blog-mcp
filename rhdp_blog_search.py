#!/usr/bin/env python3
"""
Red Hat Developer Blog Search

Query the Red Hat Developers search API (Hydra/Solr) for blog posts
and other content types.

API base: https://access.redhat.com/hydra/rest/search/platform/developers
"""

import argparse
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime

API_BASE = "https://access.redhat.com/hydra/rest/search/platform/developers"
CLIENT = "developers-search"

CONTENT_TYPES = [
    "article", "blog_post", "books", "cheat_sheet", "events",
    "learning_path", "page", "resource", "video_resource",
]

SORT_OPTIONS = {
    "relevant": None,
    "newest": "createdDate desc",
    "oldest": "createdDate asc",
}


def search(query, content_type=None, product=None, topic=None,
           sort="relevant", start=0, rows=10, fields=None):
    params = {
        "redhat_client": CLIENT,
        "q": query,
        "start": str(start),
        "rows": str(rows),
        "facet": "true",
        "facet.mincount": "1",
        "facet.field": ["documentKind", "product", "topic"],
    }

    fq_parts = []
    if content_type:
        kinds = content_type if isinstance(content_type, list) else [content_type]
        fq_parts.append("documentKind:({})".format(" OR ".join(kinds)))
    if product:
        products = product if isinstance(product, list) else [product]
        quoted = [f'"{p}"' for p in products]
        fq_parts.append("product:({})".format(" OR ".join(quoted)))
    if topic:
        topics = topic if isinstance(topic, list) else [topic]
        quoted = [f'"{t}"' for t in topics]
        fq_parts.append("topic:({})".format(" OR ".join(quoted)))

    sort_val = SORT_OPTIONS.get(sort)
    if sort_val:
        params["sort"] = sort_val

    if fields:
        params["fl"] = ",".join(fields)

    query_parts = []
    for key, val in params.items():
        if isinstance(val, list):
            for v in val:
                query_parts.append(f"{urllib.parse.quote(key)}={urllib.parse.quote(str(v))}")
        else:
            query_parts.append(f"{urllib.parse.quote(key)}={urllib.parse.quote(str(val))}")

    for fq in fq_parts:
        query_parts.append(f"fq={urllib.parse.quote(fq)}")

    url = f"{API_BASE}?{'&'.join(query_parts)}"

    req = urllib.request.Request(url)
    req.add_header("User-Agent", "rhdp-blog-search/1.0")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def format_doc(doc, verbose=False):
    lines = []
    lines.append(f"  Title:   {doc.get('title', 'N/A')}")
    lines.append(f"  URL:     {doc.get('uri', doc.get('view_uri', 'N/A'))}")
    lines.append(f"  Type:    {doc.get('documentKind', 'N/A')}")
    lines.append(f"  Created: {doc.get('createdDate', 'N/A')}")

    if doc.get("product"):
        lines.append(f"  Product: {', '.join(doc['product'])}")
    if doc.get("topic"):
        lines.append(f"  Topics:  {', '.join(doc['topic'])}")

    if verbose and doc.get("abstract"):
        abstract = doc["abstract"]
        if len(abstract) > 300:
            abstract = abstract[:300] + "..."
        lines.append(f"  Summary: {abstract}")

    return "\n".join(lines)


def format_facets(facet_fields, facet_name, limit=10):
    values = facet_fields.get(facet_name, [])
    pairs = list(zip(values[::2], values[1::2]))
    pairs.sort(key=lambda x: -x[1])
    lines = []
    for name, count in pairs[:limit]:
        lines.append(f"  {name}: {count}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Search Red Hat Developer blogs and content",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s openshift
  %(prog)s openshift --type blog_post
  %(prog)s openshift --type blog_post --sort newest --rows 20
  %(prog)s "kubernetes security" --type blog_post --topic Security
  %(prog)s openshift --type blog_post --product "Red Hat OpenShift AI"
  %(prog)s openshift --facets-only
  %(prog)s openshift --json
""",
    )

    parser.add_argument("query", help="Search query string")
    parser.add_argument(
        "--type", "-t", dest="content_type", action="append",
        choices=CONTENT_TYPES, metavar="TYPE",
        help=f"Filter by content type (repeatable). Choices: {', '.join(CONTENT_TYPES)}",
    )
    parser.add_argument(
        "--product", "-p", action="append",
        help='Filter by product name, e.g. "Red Hat OpenShift" (repeatable)',
    )
    parser.add_argument(
        "--topic", action="append",
        help='Filter by topic, e.g. "Kubernetes" (repeatable)',
    )
    parser.add_argument(
        "--sort", "-s", choices=list(SORT_OPTIONS.keys()),
        default="relevant",
        help="Sort order (default: relevant)",
    )
    parser.add_argument(
        "--rows", "-n", type=int, default=10,
        help="Number of results per page (default: 10)",
    )
    parser.add_argument(
        "--page", type=int, default=1,
        help="Page number (default: 1)",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true",
        help="Show abstracts in results",
    )
    parser.add_argument(
        "--json", "-j", dest="output_json", action="store_true",
        help="Output raw JSON response",
    )
    parser.add_argument(
        "--facets-only", action="store_true",
        help="Show only facet counts (content types, products, topics)",
    )

    args = parser.parse_args()

    start = (args.page - 1) * args.rows

    try:
        data = search(
            query=args.query,
            content_type=args.content_type,
            product=args.product,
            topic=args.topic,
            sort=args.sort,
            start=start,
            rows=args.rows,
        )
    except urllib.error.HTTPError as e:
        print(f"Error: HTTP {e.code} - {e.reason}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"Error: {e.reason}", file=sys.stderr)
        sys.exit(1)

    if args.output_json:
        json.dump(data, sys.stdout, indent=2)
        print()
        return

    num_found = data["response"]["numFound"]
    docs = data["response"]["docs"]
    facet_fields = data.get("facet_counts", {}).get("facet_fields", {})

    if args.facets_only:
        print(f"Query: {args.query}  |  Total results: {num_found}\n")
        for facet_name, label in [
            ("documentKind", "Content Types"),
            ("product", "Products"),
            ("topic", "Topics"),
        ]:
            if facet_name in facet_fields:
                print(f"{label}:")
                print(format_facets(facet_fields, facet_name, limit=20))
                print()
        return

    page_end = min(start + args.rows, num_found)
    print(f"Query: {args.query}  |  Results {start + 1}-{page_end} of {num_found}")
    if args.content_type:
        print(f"Filter: type={','.join(args.content_type)}")
    if args.product:
        print(f"Filter: product={','.join(args.product)}")
    if args.topic:
        print(f"Filter: topic={','.join(args.topic)}")
    print()

    for i, doc in enumerate(docs, start + 1):
        print(f"[{i}]")
        print(format_doc(doc, verbose=args.verbose))
        print()


if __name__ == "__main__":
    main()
