"""Brand knowledge sources: register URLs, extract pages, refresh with approval gating."""

from __future__ import annotations

import hashlib
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import (
    BrandKnowledgeSource,
    KnowledgeApproval,
    KnowledgeItem,
    KnowledgeSourceKind,
    KnowledgeSourceStatus,
    KnowledgeType,
)
from app.services.knowledge import extract_url_content, flag_conflicts

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def content_hash(text: str) -> str:
    normalized = " ".join((text or "").split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _guess_type(url: str) -> KnowledgeType:
    low = url.lower()
    if "/products/" in low:
        return KnowledgeType.product
    if "/policies/" in low or "shipping" in low or "refund" in low or "return" in low:
        return KnowledgeType.policy
    if "/pages/" in low:
        return KnowledgeType.website
    return KnowledgeType.url


async def upsert_source(
    db: AsyncSession,
    *,
    brand_id: uuid.UUID,
    url: str,
    kind: KnowledgeSourceKind,
    label: str,
    status: KnowledgeSourceStatus,
    refresh_daily: bool = True,
    meta: dict[str, Any] | None = None,
) -> BrandKnowledgeSource:
    url = url.strip()
    result = await db.execute(
        select(BrandKnowledgeSource).where(
            BrandKnowledgeSource.brand_id == brand_id,
            BrandKnowledgeSource.url == url,
        )
    )
    source = result.scalar_one_or_none()
    if source is None:
        source = BrandKnowledgeSource(
            brand_id=brand_id,
            url=url,
            kind=kind,
            label=label,
            status=status,
            refresh_daily=refresh_daily,
            meta=meta or {},
        )
        db.add(source)
        await db.flush()
    else:
        source.kind = kind
        source.label = label
        source.status = status
        source.refresh_daily = refresh_daily
        source.meta = {**(source.meta or {}), **(meta or {})}
        await db.flush()
    return source


async def discover_website_page_urls(root_url: str, *, max_products: int = 40) -> list[str]:
    """Discover policy + product URLs from a Shopify-style storefront."""
    from app.core.ssrf import assert_public_http_url

    root_url = assert_public_http_url(root_url)
    root = root_url.rstrip("/") + "/"
    parsed = urlparse(root)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    urls: list[str] = [root.rstrip("/") or root]

    static_paths = [
        "/policies/shipping-policy",
        "/policies/refund-policy",
        "/policies/privacy-policy",
        "/policies/terms-of-service",
        "/pages/about",
        "/pages/contact",
        "/collections/all",
    ]
    for path in static_paths:
        urls.append(urljoin(origin + "/", path.lstrip("/")))

    try:
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
            robots = await client.get(
                f"{origin}/robots.txt", headers={"User-Agent": "AclanSocialAI/1.0"}
            )
            sitemap = await client.get(
                f"{origin}/sitemap.xml", headers={"User-Agent": "AclanSocialAI/1.0"}
            )
            product_sitemaps: list[str] = []
            if sitemap.status_code < 400:
                product_sitemaps = [
                    u.replace("&amp;", "&")
                    for u in re.findall(
                        r"<loc>([^<]*sitemap_products[^<]*)</loc>", sitemap.text, flags=re.I
                    )
                ]
            product_urls: list[str] = []
            for sm_url in product_sitemaps[:2]:
                resp = await client.get(sm_url, headers={"User-Agent": "AclanSocialAI/1.0"})
                if resp.status_code >= 400:
                    continue
                found = re.findall(r"<loc>(https?://[^<]+/products/[^<]+)</loc>", resp.text)
                product_urls.extend(found)
            # de-dupe preserve order
            seen: set[str] = set()
            for u in product_urls:
                if u not in seen:
                    seen.add(u)
                    urls.append(u)
                if len([x for x in urls if "/products/" in x]) >= max_products:
                    break
    except Exception:  # noqa: BLE001
        logger.exception("Website URL discovery failed for %s", root_url)

    # unique
    out: list[str] = []
    seen2: set[str] = set()
    for u in urls:
        key = u.rstrip("/")
        if key not in seen2:
            seen2.add(key)
            out.append(u)
    return out


async def import_url_as_knowledge(
    db: AsyncSession,
    *,
    brand_id: uuid.UUID,
    url: str,
    source: BrandKnowledgeSource | None = None,
    refresh_daily: bool = True,
    title: str | None = None,
) -> tuple[KnowledgeItem, str]:
    """Extract URL into a knowledge item. New items are unapproved; changes reopen approval."""
    content, resolved_title = await extract_url_content(url)
    digest = content_hash(content)
    result = await db.execute(
        select(KnowledgeItem).where(
            KnowledgeItem.brand_id == brand_id,
            KnowledgeItem.source_url == url,
        )
    )
    item = result.scalar_one_or_none()
    action = "created"

    if item is None:
        item = KnowledgeItem(
            brand_id=brand_id,
            source_id=source.id if source else None,
            title=(title or resolved_title or url)[:300],
            content=content,
            knowledge_type=_guess_type(url),
            approval_status=KnowledgeApproval.unapproved,
            source_url=url,
            refresh_daily=refresh_daily,
            last_refreshed_at=_now(),
            tags=["url_import"],
            meta={"content_hash": digest, "extracted_from": url},
        )
        db.add(item)
        action = "created"
    else:
        item.source_id = source.id if source else item.source_id
        item.refresh_daily = refresh_daily
        item.last_refreshed_at = _now()
        prev_hash = (item.meta or {}).get("content_hash")
        if prev_hash == digest and item.content.strip() == content.strip():
            action = "unchanged"
        else:
            # Changed content must leave the approved set until re-approved
            previous = {
                "title": item.title,
                "content": item.content,
                "approval_status": item.approval_status.value,
                "content_hash": prev_hash,
            }
            item.title = (title or resolved_title or item.title or url)[:300]
            item.content = content
            item.knowledge_type = _guess_type(url)
            if item.approval_status == KnowledgeApproval.approved:
                item.approval_status = KnowledgeApproval.proposed
            elif item.approval_status == KnowledgeApproval.historical:
                item.approval_status = KnowledgeApproval.proposed
            else:
                item.approval_status = KnowledgeApproval.unapproved
            item.meta = {
                **(item.meta or {}),
                "content_hash": digest,
                "previous": previous,
                "pending_reason": "Content changed on refresh — awaiting approval",
            }
            action = "changed_needs_approval"

    await db.flush()
    await flag_conflicts(db, brand_id, item)
    return item, action


async def refresh_knowledge_item_from_url(db: AsyncSession, item: KnowledgeItem) -> dict[str, Any]:
    if not item.source_url:
        return {"status": "skip", "reason": "no source_url"}
    source = None
    if item.source_id:
        source = await db.get(BrandKnowledgeSource, item.source_id)
    _, action = await import_url_as_knowledge(
        db,
        brand_id=item.brand_id,
        url=item.source_url,
        source=source,
        refresh_daily=item.refresh_daily,
        title=None,
    )
    return {"status": action, "item_id": str(item.id), "approval_status": item.approval_status.value}


async def sync_website_source(
    db: AsyncSession,
    source: BrandKnowledgeSource,
    *,
    max_products: int = 40,
) -> dict[str, Any]:
    if source.kind != KnowledgeSourceKind.website:
        return {
            "status": "skipped",
            "reason": f"Source kind {source.kind.value} is not extractable without Meta/official APIs",
        }
    if source.status != KnowledgeSourceStatus.active:
        return {"status": "skipped", "reason": f"Source status is {source.status.value}"}

    try:
        page_urls = await discover_website_page_urls(source.url, max_products=max_products)
        created = changed = unchanged = errors = 0
        error_samples: list[str] = []
        for page_url in page_urls:
            try:
                _, action = await import_url_as_knowledge(
                    db,
                    brand_id=source.brand_id,
                    url=page_url,
                    source=source,
                    refresh_daily=source.refresh_daily,
                )
                if action == "created":
                    created += 1
                elif action == "changed_needs_approval":
                    changed += 1
                else:
                    unchanged += 1
            except Exception as exc:  # noqa: BLE001
                errors += 1
                if len(error_samples) < 5:
                    error_samples.append(f"{page_url}: {exc}")
                logger.warning("Failed extracting %s: %s", page_url, exc)

        source.last_refreshed_at = _now()
        source.last_error = "; ".join(error_samples) if error_samples else None
        source.meta = {
            **(source.meta or {}),
            "last_sync": {
                "created": created,
                "changed_needs_approval": changed,
                "unchanged": unchanged,
                "errors": errors,
                "pages_considered": len(page_urls),
            },
        }
        await db.flush()
        return {
            "status": "ok",
            "source_id": str(source.id),
            "created": created,
            "changed_needs_approval": changed,
            "unchanged": unchanged,
            "errors": errors,
            "pages_considered": len(page_urls),
            "error_samples": error_samples,
        }
    except Exception as exc:  # noqa: BLE001
        source.last_error = str(exc)[:1000]
        await db.flush()
        logger.exception("Website source sync failed")
        return {"status": "error", "reason": str(exc)}
