import asyncio
from uuid import uuid4

from kodor_bridge.channel import Channel, invoke_from_worker
from kodor_bridge.store import Store


def test_correlated_tool_and_cross_device_denial(tmp_path):
    async def run():
        store = Store(tmp_path)
        a, b = str(uuid4()), str(uuid4())
        ta, tb = (store.pair(store.issue(d), d) for d in (a, b))
        assert store.complete(ta) and store.complete(tb)
        ga, gb = store.authenticate(ta), store.authenticate(tb)
        channel = Channel(store)
        channel.catalog(ga, [{"name": "timers.list", "description": "List timers",
                              "inputSchema": {"type": "object"}}])
        channel.begin(ga, ta)
        key = ga["session"]
        try:
            assert (await channel.invoke(key, "owner.settings", {}))["error"] == "tool_not_granted"
            assert (await channel.invoke(key, None, {}))["tools"][0]["name"] == "timers.list"
            task = asyncio.create_task(asyncio.to_thread(invoke_from_worker, key, "timers.list", {}))
            request = None
            for _ in range(100):
                request = channel.poll(ga)
                if request:
                    break
                await asyncio.sleep(0.01)
            assert request
            assert channel.poll(ga) is None
            assert channel.poll(gb) is None
            result = {"turn_id": request["turn_id"], "request_id": request["request_id"],
                      "result": {"timers": []}}
            assert not channel.result(gb, result)
            assert channel.result(ga, result)
            assert not channel.result(ga, result)
            assert await task == {"result": {"timers": []}}
        finally:
            channel.end(key)
        assert await asyncio.to_thread(invoke_from_worker, key, None, {}) == {
            "error": "no_active_kodor_turn"}

    asyncio.run(run())
