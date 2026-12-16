from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from urllib.parse import urlparse

import aiofiles
import httpx
from bs4 import BeautifulSoup
from fastapi import HTTPException, UploadFile, status
from pypdf import PdfReader
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import KnowledgeApproval, KnowledgeItem

settings = get_settings()

_UA = {"User-Agent": "AclanSocialAI/1.0"}


def _shopify_product_json_url(url: str) -> str | None:
    """Return .js product endpoint for Shopify product pages, else None."""
    parsed = urlparse(url)
    path = parsed.path.rstrip("/")
    if "/products/" not in path:
        return None
    if path.endswith(".js") or path.endswith(".json"):
        return url
    return f"{parsed.scheme}://{parsed.netloc}{path}.js"


def _format_shopify_product(data: dict, page_url: str) -> tuple[str, str]:
    title = (data.get("title") or "Product").strip()
    vendor = (data.get("vendor") or "").strip()
    product_type = (data.get("type") or data.get("product_type") or "").strip()
    tags = data.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    variants = data.get("variants") or []
    prices: list[str] = []
    for v in variants[:8]:
        price = v.get("price")
        if price is None:
            continue
        try:
            # Shopify Ajax product.js variant.price is in currency subunits (cents)
            amount = float(price) / 100.0
            prices.append(f"Rs. {amount:,.0f}" if amount == int(amount) else f"Rs. {amount:,.2f}")
        except (TypeError, ValueError):
            continue
    price_line = ", ".join(dict.fromkeys(prices)) if prices else "Price not listed in product JSON"

    body_html = data.get("description") or data.get("body_html") or ""
    body_text = ""
    if body_html:
        soup = BeautifulSoup(str(body_html), "html.parser")
        body_text = " ".join(soup.get_text(separator=" ").split())

    lines = [
        f"Name: {title}",
        f"URL: {page_url.split('?')[0].rstrip('/')}",
        f"Listed price: {price_line} (from storefront product JSON)",
    ]
    if vendor:
        lines.append(f"Brand/vendor: {vendor}")
    if product_type:
        lines.append(f"Type: {product_type}")
    if tags:
        lines.append(f"Tags: {', '.join(str(t) for t in tags[:20])}")
    if body_text:
        lines.append(f"Details: {body_text[:4000]}")
    else:
        lines.append(
            "Details: No long description published on this product page — "
            "do not invent ingredients, usage, or claims."
        )
    return "\n".join(lines), title


async def extract_url_content(url: str) -> tuple[str, str | None]:
    """Fetch a public URL and extract text for the Knowledge Centre.

    Shopify product pages prefer the storefront `.js` JSON endpoint so prices and
    titles stay structured; other pages fall back to HTML text extraction.
    """
    from app.core.redact import safe_client_error
    from app.core.ssrf import assert_public_http_url

    url = assert_public_http_url(url)
    try:
        # follow_redirects=False then re-check each hop against SSRF rules
        async with httpx.AsyncClient(timeout=20.0, follow_redirects=False) as client:
            product_js = _shopify_product_json_url(url)
            if product_js:
                assert_public_http_url(product_js)
                js_resp = await client.get(product_js, headers=_UA)
                if js_resp.is_redirect:
                    loc = js_resp.headers.get("location")
                    if loc:
                        assert_public_http_url(urlparse(loc).geturl() if "://" in loc else url)
                elif js_resp.status_code < 400:
                    try:
                        data = js_resp.json()
                        if isinstance(data, dict) and data.get("title"):
                            return _format_shopify_product(data, url)
                    except (json.JSONDecodeError, ValueError):
                        pass

            current = url
            resp = None
            for _ in range(5):
                assert_public_http_url(current)
                resp = await client.get(current, headers=_UA)
                if resp.is_redirect:
                    loc = resp.headers.get("location")
                    if not loc:
                        break
                    current = loc if "://" in loc else f"{urlparse(current).scheme}://{urlparse(current).netloc}{loc}"
                    continue
                resp.raise_for_status()
                break
            if resp is None or resp.is_redirect:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Too many redirects")
    except HTTPException:
        raise
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=safe_client_error(exc, fallback="Failed to fetch URL"),
        ) from exc

    soup = BeautifulSoup(resp.text, "html.parser")
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header"]):
        tag.decompose()
    title = soup.title.string.strip() if soup.title and soup.title.string else None
    text = " ".join(soup.get_text(separator=" ").split())
    if len(text) > 50_000:
        text = text[:50_000] + "…"
    if not text.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No text extracted from URL")
    return text, title


_ALLOWED_UPLOAD_EXT = {".pdf", ".txt", ".md", ".csv"}
_ALLOWED_UPLOAD_MIME = {
    "application/pdf",
    "text/plain",
    "text/markdown",
    "text/csv",
    "application/csv",
    "application/octet-stream",  # browsers sometimes omit MIME for .txt/.md
}


async def save_upload(brand_id: uuid.UUID, file: UploadFile) -> tuple[str, str]:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await file.read()
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File exceeds {settings.max_upload_mb}MB limit",
        )

    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", file.filename or "upload.bin")
    # Path traversal / hidden absolute names
    safe_name = Path(safe_name).name
    lower = safe_name.lower()
    ext = Path(lower).suffix
    if ext not in _ALLOWED_UPLOAD_EXT:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File type not allowed (pdf, txt, md, csv only)",
        )
    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type and content_type not in _ALLOWED_UPLOAD_MIME:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content type not allowed",
        )
    # PDF magic header check
    if ext == ".pdf" and not data.startswith(b"%PDF"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid PDF content")

    from app.services.malware_scan import scan_bytes

    scan_bytes(data, filename=safe_name)

    upload_root = Path(settings.upload_dir).resolve() / str(brand_id)
    upload_root.mkdir(parents=True, exist_ok=True)
    dest = (upload_root / f"{uuid.uuid4().hex}_{safe_name}").resolve()
    try:
        dest.relative_to(upload_root)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid path") from exc
    async with aiofiles.open(dest, "wb") as f:
        await f.write(data)

    text = ""
    if lower.endswith(".pdf"):
        reader = PdfReader(str(dest))
        parts = []
        for page in reader.pages[:50]:  # cap pages to limit resource abuse
            parts.append(page.extract_text() or "")
        text = "\n".join(parts).strip()
    elif lower.endswith((".txt", ".md", ".csv")):
        text = data.decode("utf-8", errors="replace")
    else:
        text = data.decode("utf-8", errors="replace")

    if not text.strip():
        text = f"[Binary or empty document stored at {dest.name}]"
    # Return brand-relative path only (never absolute server path in API)
    return f"{brand_id}/{dest.name}", text[:100_000]


def _normalize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]{4,}", text.lower())
    return set(words)


async def flag_conflicts(db: AsyncSession, brand_id: uuid.UUID, item: KnowledgeItem) -> None:
    """Flag potential conflicts within the same brand only (never cross-brand)."""
    if not item.content or item.approval_status == KnowledgeApproval.historical:
        return
    result = await db.execute(
        select(KnowledgeItem).where(
            KnowledgeItem.brand_id == brand_id,
            KnowledgeItem.id != item.id,
            KnowledgeItem.approval_status == KnowledgeApproval.approved,
        )
    )
    others = list(result.scalars().all())
    item_words = _normalize(item.content)
    if len(item_words) < 5:
        return

    conflicts: list[str] = []
    for other in others:
        other_words = _normalize(other.content)
        if not other_words:
            continue
        overlap = item_words & other_words
        ratio = len(overlap) / max(len(item_words), 1)
        # Heuristic: high lexical overlap + contradictory negation patterns
        if ratio > 0.45:
            item_neg = " not " in f" {item.content.lower()} "
            other_neg = " not " in f" {other.content.lower()} "
            if item_neg != other_neg or ratio > 0.7:
                conflicts.append(str(other.id))

    if conflicts:
        item.conflict_flag = True
        item.conflict_notes = f"Possible conflict with knowledge items: {', '.join(conflicts[:5])}"
    else:
        # Don't clear manually set flags unless auto-cleared
        if item.conflict_notes and item.conflict_notes.startswith("Possible conflict"):
            item.conflict_flag = False
            item.conflict_notes = None
