from __future__ import annotations

import html
from typing import Any
import httpx
from bs4 import BeautifulSoup

from .config import settings

def clean_html(value: str | None) -> str:
    if not value:
        return ""
    soup = BeautifulSoup(html.unescape(value), "html.parser")
    return " ".join(soup.get_text(" ", strip=True).split())

def _graphql_url() -> str:
    domain = settings.shopify_store_domain.replace("https://", "").rstrip("/")
    return f"https://{domain}/admin/api/{settings.shopify_api_version}/graphql.json"

_token_cache: dict[str, Any] = {"access_token": None, "expires_at": 0.0}

async def get_access_token() -> str:
    import time

    if not settings.shopify_store_domain or not settings.shopify_client_id or not settings.shopify_client_secret:
        raise RuntimeError("SHOPIFY_STORE_DOMAIN / SHOPIFY_CLIENT_ID / SHOPIFY_CLIENT_SECRET are not configured.")

    now = time.time()
    cached = _token_cache.get("access_token")
    if cached and now < float(_token_cache.get("expires_at", 0)) - 300:
        return str(cached)

    domain = settings.shopify_store_domain.replace("https://", "").rstrip("/")
    token_url = f"https://{domain}/admin/oauth/access_token"

    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            token_url,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            data={
                "grant_type": "client_credentials",
                "client_id": settings.shopify_client_id,
                "client_secret": settings.shopify_client_secret,
            },
        )
        response.raise_for_status()
        payload = response.json()

    access_token = payload.get("access_token")
    expires_in = int(payload.get("expires_in", 86399))
    if not access_token:
        raise RuntimeError(f"Shopify token response did not include access_token: {payload}")

    _token_cache["access_token"] = access_token
    _token_cache["expires_at"] = now + expires_in
    return str(access_token)

async def graphql(query: str, variables: dict | None = None) -> dict[str, Any]:
    access_token = await get_access_token()

    async with httpx.AsyncClient(timeout=45.0) as client:
        response = await client.post(
            _graphql_url(),
            headers={
                "Content-Type": "application/json",
                "X-Shopify-Access-Token": access_token,
            },
            json={"query": query, "variables": variables or {}},
        )
        response.raise_for_status()
        payload = response.json()

    if payload.get("errors"):
        raise RuntimeError(f"Shopify GraphQL error: {payload['errors']}")
    return payload["data"]

PRODUCTS_QUERY = """
query LuneProducts($after: String) {
  products(first: 100, after: $after) {
    nodes {
      id
      title
      handle
      descriptionHtml
      vendor
      productType
      tags
      status
      featuredMedia {
        preview {
          image {
            url
            altText
          }
        }
      }
      variants(first: 50) {
        nodes {
          id
          title
          price
          availableForSale
          selectedOptions {
            name
            value
          }
        }
      }
    }
    pageInfo {
      hasNextPage
      endCursor
    }
  }
}
"""

COLLECTIONS_QUERY = """
query LuneCollections($after: String) {
  collections(first: 100, after: $after) {
    nodes {
      id
      title
      handle
      descriptionHtml
      image {
        url
        altText
      }
      products(first: 30) {
        nodes {
          title
          handle
        }
      }
    }
    pageInfo {
      hasNextPage
      endCursor
    }
  }
}
"""

POLICIES_QUERY = """
query LunePolicies {
  shop {
    shopPolicies {
      id
      title
      type
      body
      url
    }
  }
}
"""

def product_url(handle: str) -> str:
    base = settings.shopify_public_store_url.rstrip("/")
    if not base:
        base = f"https://{settings.shopify_store_domain.rstrip('/')}"
    return f"{base}/products/{handle}"

def collection_url(handle: str) -> str:
    base = settings.shopify_public_store_url.rstrip("/")
    if not base:
        base = f"https://{settings.shopify_store_domain.rstrip('/')}"
    return f"{base}/collections/{handle}"

async def fetch_all_products() -> list[dict]:
    out, after = [], None
    while True:
        data = await graphql(PRODUCTS_QUERY, {"after": after})
        conn = data["products"]
        out.extend(conn["nodes"])
        if not conn["pageInfo"]["hasNextPage"]:
            break
        after = conn["pageInfo"]["endCursor"]
    return out

async def fetch_all_collections() -> list[dict]:
    out, after = [], None
    while True:
        data = await graphql(COLLECTIONS_QUERY, {"after": after})
        conn = data["collections"]
        out.extend(conn["nodes"])
        if not conn["pageInfo"]["hasNextPage"]:
            break
        after = conn["pageInfo"]["endCursor"]
    return out

async def fetch_policies() -> list[dict]:
    data = await graphql(POLICIES_QUERY)
    return data["shop"]["shopPolicies"]

async def build_source_documents() -> list[dict]:
    products = await fetch_all_products()
    collections = await fetch_all_collections()

    try:
        policies = await fetch_policies()
    except Exception:
        # Allows the rest of the RAG sync to work before read_legal_policies is granted.
        policies = []

    docs: list[dict] = []

    for p in products:
        variants = p.get("variants", {}).get("nodes", [])
        prices = [str(v.get("price")) for v in variants if v.get("price") is not None]
        options = []
        for v in variants:
            opts = ", ".join(f"{x['name']}: {x['value']}" for x in v.get("selectedOptions", []))
            if opts:
                options.append(f"{v.get('title', '')} ({opts}) - {v.get('price', '')}")

        image = (
            ((p.get("featuredMedia") or {}).get("preview") or {}).get("image") or {}
        ).get("url")

        text = "\n".join(
            x for x in [
                f"Product: {p['title']}",
                f"Description: {clean_html(p.get('descriptionHtml'))}",
                f"Vendor: {p.get('vendor') or ''}",
                f"Type: {p.get('productType') or ''}",
                f"Tags: {', '.join(p.get('tags') or [])}",
                f"Prices: {', '.join(dict.fromkeys(prices))}",
                f"Variants: {'; '.join(options)}",
                f"URL: {product_url(p['handle'])}",
            ] if x.strip()
        )

        docs.append({
            "source_type": "product",
            "source_id": p["id"],
            "title": p["title"],
            "url": product_url(p["handle"]),
            "text": text,
            "metadata": {
                "handle": p["handle"],
                "image": image,
                "price": prices[0] if prices else None,
                "available": any(v.get("availableForSale") for v in variants),
                "product_type": p.get("productType"),
            },
        })

    for c in collections:
        included = ", ".join(x["title"] for x in c.get("products", {}).get("nodes", []))
        text = "\n".join([
            f"Collection: {c['title']}",
            f"Description: {clean_html(c.get('descriptionHtml'))}",
            f"Products: {included}",
            f"URL: {collection_url(c['handle'])}",
        ])
        docs.append({
            "source_type": "collection",
            "source_id": c["id"],
            "title": c["title"],
            "url": collection_url(c["handle"]),
            "text": text,
            "metadata": {
                "handle": c["handle"],
                "image": (c.get("image") or {}).get("url"),
            },
        })

    for policy in policies:
        body = clean_html(policy.get("body"))
        for idx, chunk in enumerate(chunk_text(body, 1300, 180), start=1):
            docs.append({
                "source_type": "policy",
                "source_id": policy["id"],
                "title": f"{policy['title']} — part {idx}",
                "url": str(policy.get("url") or ""),
                "text": f"{policy['title']}\n{chunk}",
                "metadata": {"policy_type": policy.get("type")},
            })

    return docs

def chunk_text(text: str, size: int = 1300, overlap: int = 180) -> list[str]:
    text = " ".join((text or "").split())
    if not text:
        return []
    chunks = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            boundary = text.rfind(" ", start, end)
            if boundary > start + size // 2:
                end = boundary
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks
