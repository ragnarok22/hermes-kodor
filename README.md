# Hermes Kodor

Native Hermes Agent 1.0+ platform plugin and scoped HTTP bridge for Kodor.
**Development build, not a verified production release.** Initial pairing and
text transport are implemented; live Hermes and Kodor acceptance is outstanding.
The notification and local-tool polling contracts are server-side only until
Kodor implements them. Native owner pairing UI remains unsupported; do not expose
the Kodor MCP port or use an unrestricted API key as a workaround.

## Setup

Use a dedicated, least-privilege Hermes profile with its official API server
enabled on IPv4 loopback, a private API_SERVER_KEY, and an explicitly approved
model alias. Disable any agent tools that should not be usable from the display.
The bridge cannot sandbox Hermes' own toolsets. Use a unique API port and bridge
port per profile; do not point a profile at another profile's API server.
Multiplexed routing is not supported by this implementation.

Install this development revision (not a stable release):

```sh
hermes -p PROFILE plugins install ragnarok22/hermes-kodor --ref main
hermes -p PROFILE plugins enable hermes-kodor
```

Use the profile's Messaging settings or configuration:

```dotenv
KODOR_PORT=8643
KODOR_UPSTREAM=http://127.0.0.1:8642/v1
KODOR_MODEL=hermes
KODOR_PUBLIC_URL=https://display.example.org/v1
```

Set the existing API server credential in the same profile through Hermes.
Enable the Kodor messaging platform and restart that profile's gateway.
The listener binds only to 127.0.0.1. Configure an owner-controlled HTTPS
reverse proxy to the bridge port, never directly to the general API server.
Use a trusted certificate, disable request/header logging, cap request size
and connection concurrency, and preserve the path. Do not expose the listener
directly. Assign distinct HTTPS hostnames and ports to distinct profiles.

From the installed plugin directory, using the Hermes Python interpreter:

```sh
python -m kodor_bridge.cli --home "$PROFILE_HOME" pair --name "Kitchen" --url https://display.example.org/v1
python -m kodor_bridge.cli --home "$PROFILE_HOME" devices
python -m kodor_bridge.cli --home "$PROFILE_HOME" revoke DEVICE_UUID
```

Keep the one-time code private; optionally bind it to a known UUID with
`--device`. Enter it and the URL in the Kodor pairing setup from PR #67.
The first complete chat reply activates the candidate credential and retires
the previous one. Failed attempts do not rotate an existing active grant.
Remote revocation must be performed in Hermes until Kodor supports the route.

## Protocol

See [SPECIFICATION.md](SPECIFICATION.md) for the target and
[docs/PROTOCOL.md](docs/PROTOCOL.md) for the implemented subset. The scoped
bridge deliberately rejects arbitrary upstream routes, streaming, caller-supplied
session IDs, chat tool definitions, model overrides and owner operations.
The native `kodor` tool handlers are defined, but the current plugin entry
point registers only the platform. Wire tool registration and validate live
discovery before enabling this toolset in the dedicated profile's API server.
Tools require an active Kodor turn and a current catalog from that same device;
Kodor must enforce its own grants and validate arguments when executing them.

## Development

```sh
uv sync
uv run ruff check .
uv run pytest -q
```

No release has been published. The tests use a fake upstream; they do not prove
real gateway loading, device tool execution or deployment readiness.
