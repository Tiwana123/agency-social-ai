import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_health(client: AsyncClient):
    resp = await client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_login_and_me(auth_client: AsyncClient):
    me = await auth_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["email"] == "admin@example.com"


@pytest.mark.asyncio
async def test_brand_crud(auth_client: AsyncClient):
    create = await auth_client.post(
        "/api/brands",
        json={"name": "Acme Coffee", "description": "Demo brand"},
    )
    assert create.status_code == 201, create.text
    brand = create.json()
    assert brand["slug"] == "acme-coffee"
    assert brand["status"] == "draft"

    listed = await auth_client.get("/api/brands")
    assert listed.status_code == 200
    assert listed.json()["total"] >= 1

    got = await auth_client.get(f"/api/brands/{brand['id']}")
    assert got.status_code == 200
    assert got.json()["name"] == "Acme Coffee"


@pytest.mark.asyncio
async def test_knowledge_brand_isolation(auth_client: AsyncClient):
    b1 = (await auth_client.post("/api/brands", json={"name": "Brand One"})).json()
    b2 = (await auth_client.post("/api/brands", json={"name": "Brand Two"})).json()

    k1 = await auth_client.post(
        f"/api/brands/{b1['id']}/knowledge",
        json={
            "title": "Secret FAQ B1",
            "content": "Brand one only shipping policy is free over 50",
            "approval_status": "approved",
        },
    )
    assert k1.status_code == 201, k1.text
    item1 = k1.json()

    # Brand 2 list must not include brand 1 knowledge
    list2 = await auth_client.get(f"/api/brands/{b2['id']}/knowledge")
    assert list2.status_code == 200
    ids = {i["id"] for i in list2.json()["items"]}
    assert item1["id"] not in ids

    # Cross-brand fetch must 404
    cross = await auth_client.get(f"/api/brands/{b2['id']}/knowledge/{item1['id']}")
    assert cross.status_code == 404


@pytest.mark.asyncio
async def test_personality_scoped(auth_client: AsyncClient):
    b1 = (await auth_client.post("/api/brands", json={"name": "Voice A"})).json()
    b2 = (await auth_client.post("/api/brands", json={"name": "Voice B"})).json()

    await auth_client.put(
        f"/api/brands/{b1['id']}/personality",
        json={"tone": "playful", "display_name": "A Bot"},
    )
    p2 = await auth_client.get(f"/api/brands/{b2['id']}/personality")
    assert p2.status_code == 200
    assert p2.json()["tone"] != "playful" or p2.json()["display_name"] != "A Bot"


@pytest.mark.asyncio
async def test_emergency_shutdown(auth_client: AsyncClient):
    resp = await auth_client.post(
        "/api/settings/emergency-shutdown",
        json={"enabled": True, "reason": "Incident drill"},
    )
    assert resp.status_code == 200
    assert resp.json()["emergency_shutdown"] is True
    cleared = await auth_client.post(
        "/api/settings/emergency-shutdown",
        json={"enabled": False, "reason": ""},
    )
    assert cleared.json()["emergency_shutdown"] is False


@pytest.mark.asyncio
async def test_webhook_verify():
    from httpx import ASGITransport, AsyncClient
    from app.main import app

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        bad = await client.get(
            "/api/meta/webhook",
            params={
                "hub.mode": "subscribe",
                "hub.verify_token": "wrong",
                "hub.challenge": "12345",
            },
        )
        assert bad.status_code == 403
