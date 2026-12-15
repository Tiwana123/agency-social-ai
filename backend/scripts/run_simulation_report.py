"""Run De Rien simulation suite against a live DB and print a JSON report.

Usage (from backend/, with app DB up and ADMIN creds in env):
  python -m scripts.run_simulation_report
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

# Ensure app importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import hash_password, verify_password
from app.db.models import Admin, KnowledgeApproval, KnowledgeItem
from app.db.session import async_session_factory, init_db
from app.services.derien_seed import get_derien_brand, reseed_derien_poc
from app.services.ai.usage import usage_tracker
from app.services.simulation import PRESET_SCENARIOS, run_preset_suite


async def main() -> None:
    get_settings.cache_clear()
    usage_tracker.reset()
    settings = get_settings()
    await init_db()
    async with async_session_factory() as db:
        admin = (await db.execute(select(Admin).limit(1))).scalar_one_or_none()
        if admin is None:
            admin = Admin(
                email=settings.admin_email,
                password_hash=hash_password(settings.admin_password),
                display_name="Admin",
            )
            db.add(admin)
            await db.flush()

        # Fresh dynamic extract + approve for a clean report
        await reseed_derien_poc(db, admin.id)
        brand = await get_derien_brand(db)
        assert brand is not None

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
        await db.commit()

        suite = await run_preset_suite(db, brand_id=brand.id, pace_seconds=6.0)
        await db.commit()

        report = {
            "brand": {"id": str(brand.id), "name": brand.name, "slug": brand.slug},
            "ai_provider": settings.ai_provider,
            "ai_model": settings.ai_model,
            "meta_called": False,
            "scenario_catalog": [
                {"id": s["id"], "label": s["label"], "expect": s["expect"]} for s in PRESET_SCENARIOS
            ],
            "suite": {
                "total": suite["total"],
                "passed": suite["passed"],
                "failed": suite["failed"],
                "results": [],
            },
        }
        for r in suite["results"]:
            turn = r.get("result") or {}
            ai = turn.get("ai") or {}
            report["suite"]["results"].append(
                {
                    "scenario_id": r["scenario_id"],
                    "label": r["label"],
                    "expect": r["expect"],
                    "ok": r.get("ok"),
                    "error": r.get("error"),
                    "inbound": (turn.get("inbound") or {}).get("body"),
                    "status": ai.get("status"),
                    "classification": ai.get("classification"),
                    "delivery_intent": ai.get("delivery_intent"),
                    "delivery_status": ai.get("delivery_status"),
                    "delivery_label": ai.get("delivery_label"),
                    "knowledge_titles": [k.get("title") for k in (ai.get("knowledge_used") or [])],
                    "response": (ai.get("generated_response") or ai.get("reason") or "")[:500],
                    "decision_summary": turn.get("decision_summary"),
                    "comment_to_dm": turn.get("comment_to_dm"),
                    "moderation": turn.get("moderation"),
                }
            )

        out_path = os.environ.get(
            "SIM_REPORT_PATH",
            "/cursor/stores/bc-394bb052-7546-4afd-9575-518c7e168187/internal/simulation-lab-run.json",
        )
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
        print(json.dumps({"wrote": out_path, "passed": suite["passed"], "total": suite["total"]}))


if __name__ == "__main__":
    asyncio.run(main())
