import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_demo_seed_and_isolation(auth_client: AsyncClient):
    # Seed (idempotent)
    seed = await auth_client.post("/api/settings/demo/seed")
    assert seed.status_code == 200, seed.text
    # Force reseed so we know demos exist even if previous tests left none
    reseed = await auth_client.post("/api/settings/demo/reseed")
    assert reseed.status_code == 200, reseed.text
    assert reseed.json()["seeded"]["demo_brands"] == 3

    brands = await auth_client.get("/api/brands")
    assert brands.status_code == 200
    items = brands.json()["items"]
    demos = [b for b in items if b.get("is_demo")]
    assert len(demos) == 3
    assert all(b["name"].startswith("[DEMO]") for b in demos)

    # Real brand create is never demo
    real = await auth_client.post(
        "/api/brands",
        json={"name": "Real Client Brand"},
    )
    assert real.status_code == 201
    assert real.json()["is_demo"] is False

    inbox = await auth_client.get("/api/inbox")
    assert inbox.status_code == 200
    assert inbox.json()["total"] >= 1

    meta_setup = await auth_client.get("/api/settings/meta-setup")
    assert meta_setup.status_code == 200
    body = meta_setup.json()
    assert body["configured"] is False
    assert len(body["steps"]) >= 5

    # OAuth blocked on demo brand
    demo_id = demos[0]["id"]
    oauth = await auth_client.post(f"/api/meta/brands/{demo_id}/oauth/start")
    assert oauth.status_code == 400

    # Remove demos only
    removed = await auth_client.delete("/api/settings/demo")
    assert removed.status_code == 200
    after = await auth_client.get("/api/brands")
    remaining = after.json()["items"]
    assert all(not b.get("is_demo") for b in remaining)
    assert any(b["name"] == "Real Client Brand" for b in remaining)


@pytest.mark.asyncio
async def test_demo_ai_adapter_no_key():
    from app.services.ai.demo_adapter import DemoAIAdapter

    adapter = DemoAIAdapter()
    result = await adapter.generate_reply(
        system_prompt="test",
        user_messages=["Do you offer free shipping?"],
        knowledge_snippets=[
            "Shipping policy: Free shipping over $45 in the US.",
            "Hours: Open 9-5.",
        ],
        customer_memory="",
    )
    assert result.should_escalate is False
    assert result.reply
    assert "shipping" in result.reply.lower() or "45" in result.reply
