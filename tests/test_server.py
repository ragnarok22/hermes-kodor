import asyncio
from uuid import uuid4

from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer

from kodor_bridge.config import Settings
from kodor_bridge.server import Bridge


def test_http_contract(tmp_path):
    async def run():
        seen = []

        async def upstream(request):
            assert request.headers["Authorization"] == "Bearer upstream-secret"
            session = request.headers["X-Hermes-Session-Id"]
            seen.append(session)
            data = await request.json()
            assert set(data) == {"model", "messages", "stream"}
            return web.json_response({
                "choices": [{"finish_reason": "stop",
                             "message": {"role": "assistant", "content": "Hello"}}],
            }, headers={"X-Hermes-Session-Id": session,
                        "X-Hermes-Session-Key": request.headers["X-Hermes-Session-Key"]})

        app = web.Application()
        app.router.add_post("/v1/chat/completions", upstream)
        async with TestServer(app) as backend, ClientSession() as session:
            settings = Settings(tmp_path, 8643, str(backend.make_url("/v1")),
                                "hermes", "https://example.org/v1", "upstream-secret")
            bridge = Bridge(settings, session=session)
            async with TestClient(TestServer(bridge.app)) as client:
                for _ in range(2):
                    device = str(uuid4())
                    code = bridge.store.issue("Display", device)
                    result = await client.post("/v1/kodor/pair", json={"device_id": device},
                                               headers={"Authorization": "Bearer " + code})
                    assert result.status == 200
                    token = (await result.json())["api_key"]
                    headers = {"Authorization": "Bearer " + token}
                    assert (await client.get("/v1/models", headers=headers)).status == 200
                    turn = {"model": "hermes", "messages": [{"role": "user", "content": "Hi"}],
                            "stream": False}
                    assert (await client.post("/v1/chat/completions", json=turn | {"tools": []},
                                              headers=headers)).status == 400
                    reply = await client.post("/v1/chat/completions", json=turn, headers=headers)
                    assert reply.status == 200
                    assert (await reply.json())["choices"][0]["message"]["content"] == "Hello"
                    assert (await client.get("/api/sessions", headers=headers)).status == 404
                    assert (await client.post("/v1/kodor/revoke", headers=headers)).status == 200
                    assert (await client.get("/v1/models", headers=headers)).status == 401
                assert len(set(seen)) == 2

    asyncio.run(run())
