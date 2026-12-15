"""Simulated IG/FB testing lab — inject messages and run AI without Meta."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.api.deps import CurrentAdmin, DbSession
from app.db.brand_scope import get_brand_or_404
from app.db.models import (
    ActivityCategory,
    Brand,
    KnowledgeApproval,
    KnowledgeItem,
)
from app.services.activity import log_activity
from app.services.derien_seed import DERIEN_SLUG, ensure_derien_poc, get_derien_brand, reseed_derien_poc
from app.services.simulation import PRESET_SCENARIOS, inject_inbound, run_preset_suite, run_simulated_turn

router = APIRouter(prefix="/simulation", tags=["simulation"])


class InjectRequest(BaseModel):
    brand_id: UUID
    channel: str = Field(description="ig_dm | fb_messenger | ig_comment | fb_comment")
    body: str = Field(min_length=1, max_length=4000)
    customer_name: str | None = None
    customer_username: str | None = None
    customer_key: str | None = None
    prior_messages: list[str] = Field(default_factory=list)
    conversation_id: UUID | None = None
    run_ai: bool = True


class SuiteRequest(BaseModel):
    brand_id: UUID
    scenario_ids: list[str] | None = None


class PrepareDerienRequest(BaseModel):
    reseed: bool = False
    approve_pending_knowledge: bool = True


@router.get("/scenarios")
async def list_scenarios(_: CurrentAdmin) -> dict[str, Any]:
    return {
        "scenarios": PRESET_SCENARIOS,
        "note": "All scenarios are simulated locally. Meta is never called.",
    }


@router.post("/inject")
async def inject_message(body: InjectRequest, db: DbSession, admin: CurrentAdmin) -> dict[str, Any]:
    await get_brand_or_404(db, body.brand_id)
    try:
        if body.run_ai:
            result = await run_simulated_turn(
                db,
                brand_id=body.brand_id,
                channel=body.channel,
                body=body.body,
                customer_name=body.customer_name,
                customer_username=body.customer_username,
                customer_key=body.customer_key,
                prior_messages=body.prior_messages or None,
                conversation_id=body.conversation_id,
                run_ai=True,
            )
        else:
            result = await inject_inbound(
                db,
                brand_id=body.brand_id,
                channel=body.channel,
                body=body.body,
                customer_name=body.customer_name,
                customer_username=body.customer_username,
                customer_key=body.customer_key,
                prior_messages=body.prior_messages or None,
                conversation_id=body.conversation_id,
            )
            result = {**result, "ai": None, "simulated": True, "meta_called": False}
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    await log_activity(
        db,
        action="simulation_lab_run",
        message="Simulation lab inject/run",
        category=ActivityCategory.automation,
        brand_id=body.brand_id,
        admin_id=admin.id,
        meta={"channel": body.channel, "run_ai": body.run_ai, "simulated": True},
    )
    return result


@router.post("/run-suite")
async def run_suite(body: SuiteRequest, db: DbSession, admin: CurrentAdmin) -> dict[str, Any]:
    await get_brand_or_404(db, body.brand_id)
    try:
        result = await run_preset_suite(
            db, brand_id=body.brand_id, scenario_ids=body.scenario_ids
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    await log_activity(
        db,
        action="simulation_suite",
        message=f"Simulation suite: {result['passed']}/{result['total']} ran",
        category=ActivityCategory.automation,
        brand_id=body.brand_id,
        admin_id=admin.id,
        meta={"passed": result["passed"], "failed": result["failed"], "simulated": True},
    )
    return result


@router.post("/prepare-derien")
async def prepare_derien(
    body: PrepareDerienRequest, db: DbSession, admin: CurrentAdmin
) -> dict[str, Any]:
    """Ensure De Rien POC exists, optionally reseed, and approve pending website knowledge for testing."""
    if body.reseed:
        seed = await reseed_derien_poc(db, admin.id)
    else:
        seed = await ensure_derien_poc(db, admin.id)

    brand = await get_derien_brand(db)
    if brand is None:
        raise HTTPException(status_code=500, detail="De Rien brand missing after seed")

    approved = 0
    if body.approve_pending_knowledge:
        pending = (
            await db.execute(
                select(KnowledgeItem).where(
                    KnowledgeItem.brand_id == brand.id,
                    KnowledgeItem.approval_status.in_(
                        [KnowledgeApproval.unapproved, KnowledgeApproval.proposed]
                    ),
                )
            )
        ).scalars().all()
        for item in pending:
            item.approval_status = KnowledgeApproval.approved
            approved += 1
        await db.flush()

    total = await db.scalar(
        select(func.count())
        .select_from(KnowledgeItem)
        .where(KnowledgeItem.brand_id == brand.id)
    )
    approved_n = await db.scalar(
        select(func.count())
        .select_from(KnowledgeItem)
        .where(
            KnowledgeItem.brand_id == brand.id,
            KnowledgeItem.approval_status == KnowledgeApproval.approved,
        )
    )
    await log_activity(
        db,
        action="simulation_prepare_derien",
        message=f"Prepared De Rien for simulation lab (approved {approved} pending items)",
        category=ActivityCategory.settings,
        brand_id=brand.id,
        admin_id=admin.id,
        meta={"approved_now": approved, "simulated": True},
    )
    return {
        "brand_id": str(brand.id),
        "slug": DERIEN_SLUG,
        "name": brand.name,
        "seed": seed,
        "knowledge_total": int(total or 0),
        "knowledge_approved": int(approved_n or 0),
        "newly_approved": approved,
        "note": (
            "De Rien ready for Simulation Lab. All delivery remains simulated (poc_local). "
            "Meta is not connected and will not be called."
        ),
    }


@router.get("/brands")
async def simulatable_brands(db: DbSession, _: CurrentAdmin) -> dict[str, Any]:
    result = await db.execute(select(Brand).order_by(Brand.name.asc()))
    brands = []
    for b in result.scalars().all():
        settings = b.settings or {}
        if b.is_demo or settings.get("poc_simulated"):
            brands.append(
                {
                    "id": str(b.id),
                    "name": b.name,
                    "slug": b.slug,
                    "is_demo": b.is_demo,
                    "poc_simulated": bool(settings.get("poc_simulated")),
                }
            )
    return {"items": brands}
