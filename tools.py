"""Hermes tool registrations. Owner pairing/revocation are never agent tools."""

import json

from gateway.session_context import get_session_env

from .kodor_bridge.channel import invoke_from_worker


def handler(args, *, call=False, **kwargs):
    if get_session_env("HERMES_SESSION_PLATFORM") != "api_server":
        return json.dumps({"error": "no_active_kodor_turn"})
    key = get_session_env("HERMES_SESSION_KEY")
    if not key or not isinstance(args, dict):
        return json.dumps({"error": "no_active_kodor_turn"})
    if call:
        if set(args) != {"name", "arguments"} or not isinstance(args["name"], str):
            return json.dumps({"error": "invalid_arguments"})
        result = invoke_from_worker(key, args["name"], args["arguments"])
    else:
        if args:
            return json.dumps({"error": "invalid_arguments"})
        result = invoke_from_worker(key, None, {})
    return json.dumps(result, allow_nan=False)


def register_tools(ctx):
    ctx.register_tool(
        name="kodor_list_tools", toolset="kodor",
        schema={"name": "kodor_list_tools",
                "description": "List owner-approved local tools for the current Kodor display.",
                "parameters": {"type": "object", "properties": {},
                               "additionalProperties": False}},
        handler=handler,
    )
    ctx.register_tool(
        name="kodor_call_tool", toolset="kodor",
        schema={"name": "kodor_call_tool",
                "description": "Invoke a granted local tool on the current Kodor display. "
                               "Discover tools first. Never retry an uncertain side effect.",
                "parameters": {"type": "object", "properties": {
                    "name": {"type": "string"}, "arguments": {"type": "object"}},
                    "required": ["name", "arguments"], "additionalProperties": False}},
        handler=lambda args, **kwargs: handler(args, call=True, **kwargs),
    )
