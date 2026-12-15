from __future__ import annotations

import re
import uuid
from pathlib import Path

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


async def extract_url_content(url: str) -> tuple[str, str | None]:
    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "AgencySocialAI/1.0"})
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to fetch URL: {exc}",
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


async def save_upload(brand_id: uuid.UUID, file: UploadFile) -> tuple[str, str]:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await file.read()
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File exceeds {settings.max_upload_mb}MB limit",
        )

    upload_root = Path(settings.upload_dir) / str(brand_id)
    upload_root.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9._-]", "_", file.filename or "upload.bin")
    dest = upload_root / f"{uuid.uuid4().hex}_{safe_name}"
    async with aiofiles.open(dest, "wb") as f:
        await f.write(data)

    text = ""
    lower = safe_name.lower()
    if lower.endswith(".pdf"):
        reader = PdfReader(str(dest))
        parts = []
        for page in reader.pages:
            parts.append(page.extract_text() or "")
        text = "\n".join(parts).strip()
    elif lower.endswith((".txt", ".md", ".csv")):
        text = data.decode("utf-8", errors="replace")
    else:
        text = data.decode("utf-8", errors="replace")

    if not text.strip():
        text = f"[Binary or empty document stored at {dest.name}]"
    return str(dest), text[:100_000]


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
