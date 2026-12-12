"""Ephemeral, device-grant-scoped tool exchange for an active Hermes turn."""

import asyncio
import json
import re
import threading
import time
from concurrent.futures import TimeoutError as FutureTimeout
from uuid import uuid4

TOOL_ID = re.compile(r"[a-z][a-z0-9_.-]{0,95}")
MAX_CATALOG = 64
MAX_PAYLOAD = 32 * 1024
CATALOG_TTL = 60
WAIT = 25

# Hermes v1 predeclared tools and its platform adapter share the loaded package.
# Isolated workers without the live registry fail closed, never fall back to
# another profile, device or a stored credential.
_REGISTRY = {}
_LOCK = threading.Lock()


def checked_json(value):
    return len(json.dumps(value, allow_nan=False).encode()) <= MAX_PAYLOAD


class Channel:
    def __init__(self, store):
        self.store = store
        self.catalogs = {}
        self.turns = {}
        self.loop = None

    def catalog(self, grant, entries):
        if not isinstance(entries, list) or len(entries) > MAX_CATALOG or not checked_json(entries):
            raise ValueError("Invalid tool catalog")
        tools = {}
        for entry in entries:
            if (not isinstance(entry, dict)
                    or set(entry) != {"name", "description", "inputSchema"}
                    or not isinstance(entry["name"], str)
                    or not TOOL_ID.fullmatch(entry["name"])
                    or not isinstance(entry["description"], str)
                    or len(entry["description"]) > 1000
                    or not isinstance(entry["inputSchema"], dict)
                    or entry["inputSchema"].get("type") != "object"
                    or entry["name"] in tools):
                raise ValueError("Invalid tool catalog entry")
            tools[entry["name"]] = entry
        now = time.monotonic()
        self.catalogs = {k: v for k, v in self.catalogs.items() if v[0] > now}
        if len(self.catalogs) >= 128 and grant["hash"] not in self.catalogs:
            raise ValueError("Too many live catalogs")
        self.catalogs[grant["hash"]] = (now + CATALOG_TTL, tools)

    def _tools(self, grant):
        item = self.catalogs.get(grant["hash"])
        return item[1] if item and item[0] > time.monotonic() else {}

    def begin(self, grant, token):
        self.loop = asyncio.get_running_loop()
        key = grant["session"]
        if key in self.turns:
            raise ValueError("Turn already active")
        self.turns[key] = {"grant": grant, "token": token, "id": str(uuid4()), "pending": None}
        with _LOCK:
            if key in _REGISTRY:
                self.turns.pop(key, None)
                raise ValueError("Turn already active")
            _REGISTRY[key] = self

    def end(self, key):
        with _LOCK:
            if _REGISTRY.get(key) is self:
                _REGISTRY.pop(key)
        turn = self.turns.pop(key, None)
        if turn and turn["pending"] and not turn["pending"]["future"].done():
            turn["pending"]["future"].cancel()

    def close(self):
        for key in list(self.turns):
            self.end(key)
        self.catalogs.clear()

    def _turn(self, grant):
        turn = self.turns.get(grant["session"])
        if turn and turn["grant"]["hash"] == grant["hash"]:
            return turn
        return None

    def poll(self, grant):
        turn = self._turn(grant)
        pending = turn and turn["pending"]
        if not pending or pending["sent"] or pending["future"].done():
            return None
        if pending["name"] not in self._tools(grant):
            pending["future"].set_result({"error": "tool_revoked"})
            return None
        pending["sent"] = True
        return {"protocol": 1, "turn_id": turn["id"], "request_id": pending["id"],
                "name": pending["name"], "arguments": pending["args"]}

    def result(self, grant, data):
        turn = self._turn(grant)
        pending = turn and turn["pending"]
        if (not pending or not pending["sent"] or pending["future"].done()
                or data["turn_id"] != turn["id"] or data["request_id"] != pending["id"]):
            return False
        if pending["name"] not in self._tools(grant):
            pending["future"].set_result({"error": "tool_revoked"})
            return False
        pending["future"].set_result(data["result"])
        return True

    async def invoke(self, key, name, args):
        turn = self.turns.get(key)
        if not turn or not self.store.authenticate(turn["token"], active_only=True):
            return {"error": "device_not_available"}
        grant = turn["grant"]
        tools = self._tools(grant)
        if name is None:
            return {"tools": list(tools.values())}
        if name not in tools or not isinstance(args, dict) or not checked_json(args):
            return {"error": "tool_not_granted"}
        if turn["pending"]:
            return {"error": "tool_busy"}
        pending = {"id": str(uuid4()), "name": name, "args": args,
                   "sent": False, "future": self.loop.create_future()}
        turn["pending"] = pending
        try:
            result = await asyncio.wait_for(pending["future"], timeout=WAIT)
            if not self.store.authenticate(turn["token"], active_only=True):
                return {"error": "device_not_available"}
            return {"result": result}
        except TimeoutError:
            # No retries: the local side effect may already have occurred.
            return {"error": "tool_timeout_unknown_outcome"}
        finally:
            turn["pending"] = None


def invoke_from_worker(key, name, args):
    with _LOCK:
        channel = _REGISTRY.get(key)
    if channel is None or channel.loop is None or not channel.loop.is_running():
        return {"error": "no_active_kodor_turn"}
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    if running is channel.loop:
        return {"error": "tool_worker_required"}
    future = asyncio.run_coroutine_threadsafe(channel.invoke(key, name, args), channel.loop)
    try:
        return future.result(timeout=WAIT + 2)
    except FutureTimeout:
        future.cancel()
        return {"error": "tool_timeout_unknown_outcome"}
    except (RuntimeError, asyncio.CancelledError, ValueError):
        return {"error": "tool_unavailable"}
