import httpx
from aiagenthub_console.app import create_app


async def test_only_health_is_open() -> None:
    transport = httpx.ASGITransport(app=create_app())
    async with httpx.AsyncClient(transport=transport, base_url="http://console") as client:
        healthy = await client.get("/healthz")
        assert (healthy.status_code, healthy.content) == (200, b"")
        assert healthy.headers["cache-control"] == "no-store"
        assert (await client.post("/healthz")).status_code == 405
        assert (await client.get("/")).status_code == 404
