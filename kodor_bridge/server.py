"""Allowlisted OpenAI-compatible bridge and versioned notification polling."""

import asyncio
import json
from uuid import UUID

from aiohttp import ClientError, ClientSession, ClientTimeout, web

from .channel import Channel, checked_json
from .store import Store

MAX_BODY = 64 * 1024
MAX_RESPONSE = 1024 * 1024


def error(status, code):
    return web.json_response({"error": {"code": code, "message": code}}, status=status)


def bearer(request):
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    return token if scheme.lower() == "bearer" else ""


@web.middleware
async def boundary(request, handler):
    try:
        if request.headers.get("Origin") is not None:
            response = error(403, "origin_denied")
        else:
            response = await handler(request)
    except web.HTTPException as exc:
        response = error(exc.status, "request_rejected")
    except (ValueError, TypeError, RecursionError):
        response = error(400, "invalid_request")
    except (TimeoutError, ClientError):
        response = error(502, "upstream_unavailable")
    except Exception:  # noqa: BLE001 - redact unexpected failures at the HTTP boundary
        response = error(503, "service_unavailable")
    response.headers["Cache-Control"] = "no-store"
    return response


async def body(request):
    if request.content_type != "application/json":
        raise web.HTTPUnsupportedMediaType()
    async with asyncio.timeout(10):
        data = await request.json()
    if not isinstance(data, dict):
        raise TypeError("Expected object")
    return data


class Bridge:
    def __init__(self, settings, *, store=None, session=None):
        self.settings = settings
        self.store = store or Store(settings.home)
        self.session = session
        self.owns_session = session is None
        self.runner = None
        self.busy = set()
        self.channel = Channel(self.store)
        self.app = web.Application(middlewares=[boundary], client_max_size=MAX_BODY)
        self.app.add_routes([
            web.post("/v1/kodor/pair", self.pair),
            web.get("/v1/models", self.models, allow_head=False),
            web.post("/v1/chat/completions", self.chat),
            web.post("/v1/kodor/revoke", self.revoke),
            web.get("/v1/kodor/channel/notifications", self.poll, allow_head=False),
            web.post("/v1/kodor/channel/ack", self.ack),
            web.post("/v1/kodor/channel/catalog", self.catalog),
            web.get("/v1/kodor/channel/tools", self.tool_poll, allow_head=False),
            web.post("/v1/kodor/channel/result", self.tool_result),
        ])

    async def start(self):
        self.session = self.session or ClientSession(
            timeout=ClientTimeout(total=110, connect=5), trust_env=False)
        self.runner = web.AppRunner(self.app, access_log=None, shutdown_timeout=5)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", self.settings.port).start()

    async def close(self):
        self.channel.close()
        if self.runner:
            await self.runner.cleanup()
            self.runner = None
        if self.owns_session and self.session:
            await self.session.close()
            self.session = None

    async def pair(self, request):
        data = await body(request)
        if set(data) != {"device_id"}:
            return error(400, "invalid_request")
        token = self.store.pair(bearer(request), data["device_id"])
        if not token:
            return error(401, "pairing_rejected")
        return web.json_response({"device_id": data["device_id"], "api_key": token,
                                  "model": self.settings.model})

    async def models(self, request):
        if not self.store.authenticate(bearer(request)):
            return error(401, "unauthorized")
        return web.json_response({"object": "list", "data": [
            {"id": self.settings.model, "object": "model", "owned_by": "hermes"}]})

    async def chat(self, request):
        token = bearer(request)
        grant = self.store.authenticate(token)
        if not grant:
            return error(401, "unauthorized")
        data = await body(request)
        if (set(data) - {"model", "messages", "stream"}
                or data.get("model") != self.settings.model
                or data.get("stream", False) is not False):
            return error(400, "unsupported_request")
        messages = data.get("messages")
        if not isinstance(messages, list) or len(messages) != 1:
            return error(400, "unsupported_messages")
        message = messages[0]
        if (not isinstance(message, dict) or set(message) != {"role", "content"}
                or message["role"] != "user" or not isinstance(message["content"], str)
                or not message["content"].strip() or len(message["content"]) > 16000):
            return error(400, "unsupported_messages")
        device = grant["device"]
        if device in self.busy or len(self.busy) >= 8:
            return error(429, "busy")
        self.busy.add(device)
        key = grant["session"]
        try:
            if not self.store.authenticate(token):
                return error(401, "unauthorized")
            if grant["active"]:
                self.channel.begin(grant, token)
            headers = {
                "Authorization": "Bearer " + self.settings.upstream_key,
                "X-Hermes-Session-Id": key,
                "X-Hermes-Session-Key": key,
            }
            async with self.session.post(
                self.settings.upstream + "/chat/completions",
                json={"model": self.settings.model, "messages": messages, "stream": False},
                headers=headers, allow_redirects=False,
            ) as reply:
                if (reply.status != 200
                        or reply.headers.get("X-Hermes-Session-Id") != key
                        or reply.headers.get("X-Hermes-Session-Key") != key):
                    return error(502, "upstream_rejected")
                payload = bytearray()
                async for chunk in reply.content.iter_chunked(16384):
                    payload.extend(chunk)
                    if len(payload) > MAX_RESPONSE:
                        return error(502, "upstream_response_too_large")
            result = json.loads(payload)
            if not isinstance(result, dict):
                return error(502, "incomplete_reply")
            choices = result.get("choices")
            flags = result.get("hermes", {})
            if (not isinstance(choices, list) or len(choices) != 1
                    or not isinstance(choices[0], dict) or not isinstance(flags, dict)
                    or result.get("error") or flags.get("partial") or flags.get("failed")
                    or flags.get("completed") is False or flags.get("error_code")):
                return error(502, "incomplete_reply")
            choice = choices[0]
            answer = choice.get("message")
            if (choice.get("finish_reason") != "stop" or not isinstance(answer, dict)
                    or answer.get("role") != "assistant"
                    or not isinstance(answer.get("content"), str) or not answer["content"].strip()):
                return error(502, "incomplete_reply")
            if not self.store.complete(token):
                return error(401, "unauthorized")
            return web.json_response({"object": "chat.completion", "model": self.settings.model,
                                      "choices": [{"index": 0, "finish_reason": "stop",
                                      "message": {"role": "assistant", "content": answer["content"]}}]})
        finally:
            self.channel.end(key)
            self.busy.discard(device)

    async def revoke(self, request):
        # Revoke only the authenticated grant's device. Pending grants cannot revoke.
        grant = self.store.authenticate(bearer(request), active_only=True)
        if not grant:
            return error(401, "unauthorized")
        if not self.store.revoke(grant["device"], token=bearer(request)):
            return error(401, "unauthorized")
        return web.json_response({"revoked": True})

    async def poll(self, request):
        try:
            items = self.store.notifications(bearer(request))
        except (LookupError, ValueError):
            return error(401, "unauthorized")
        return web.json_response({"protocol": 1, "notifications": items})

    async def ack(self, request):
        data = await body(request)
        if set(data) != {"id"} or not isinstance(data["id"], str) or str(UUID(data["id"])) != data["id"]:
            return error(400, "invalid_request")
        try:
            self.store.notifications(bearer(request), ack=data["id"])
        except (LookupError, ValueError):
            return error(401, "unauthorized")
        return web.json_response({"acknowledged": True})

    async def catalog(self, request):
        grant = self.store.authenticate(bearer(request), active_only=True)
        if not grant:
            return error(401, "unauthorized")
        data = await body(request)
        if set(data) != {"protocol", "tools"} or type(data["protocol"]) is not int or data["protocol"] != 1:
            return error(400, "invalid_protocol")
        self.channel.catalog(grant, data["tools"])
        return web.json_response({"protocol": 1, "accepted": True})

    async def tool_poll(self, request):
        grant = self.store.authenticate(bearer(request), active_only=True)
        if not grant:
            return error(401, "unauthorized")
        return web.json_response({"protocol": 1, "request": self.channel.poll(grant)})

    async def tool_result(self, request):
        grant = self.store.authenticate(bearer(request), active_only=True)
        if not grant:
            return error(401, "unauthorized")
        data = await body(request)
        if (set(data) != {"protocol", "turn_id", "request_id", "result"}
                or type(data["protocol"]) is not int or data["protocol"] != 1
                or not isinstance(data["turn_id"], str)
                or not isinstance(data["request_id"], str)
                or not isinstance(data["result"], dict) or not checked_json(data["result"])):
            return error(400, "invalid_tool_result")
        if not self.channel.result(grant, data):
            return error(409, "stale_or_unknown_tool_request")
        return web.json_response({"protocol": 1, "accepted": True})
