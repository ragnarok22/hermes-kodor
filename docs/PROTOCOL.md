# Bridge protocol 1 (development)

All remote requests use TLS at the trusted reverse proxy. The listener is
loopback-only. No redirect is followed upstream. All errors are redacted.
Pairing codes and device keys are 32 random bytes, encoded as URL-safe base64.
Only digests are stored in a profile-private SQLite database. Codes and
unverified credentials expire in ten minutes; failed and successful pairing
attempts share a 30/minute per-profile limit. The device sends its canonical UUID.
The owner issues codes locally, never through agent-accessible routes.

- POST /v1/kodor/pair: Bearer code, JSON {"device_id":"UUID"}. Returns device_id,
  api_key, model. A successful complete chat activates the credential.
- GET /v1/models: Bearer device key; only the configured alias.
- POST /v1/chat/completions: one nonempty user text message, approved model,
  stream=false. No custom headers are forwarded. Server-owned session identity
  is injected and checked against the upstream response. A turn is limited to
  110 seconds upstream, 64 KiB request, 1 MiB response, eight concurrent devices
  and one in-flight turn per device. Do not retry uncertain turns.
- POST /v1/kodor/revoke: active Bearer device key, revokes that device.
  A response after revocation is rejected if its credential was invalidated.
  An already-started Hermes turn may still execute; cancellation is not promised.
- GET /v1/kodor/channel/notifications: active device key; returns protocol=1
  and up to 20 queued notifications with stable id, title, body, speak=false.
- POST /v1/kodor/channel/ack: active device key, JSON {"id":"delivery UUID"}.
  Acknowledgement is idempotent and scoped to the authenticated device.
  The client must persist delivery IDs before display and acknowledge only
  after processing. Delivery is at-least-once until ACK, not exactly-once
  without client deduplication. Queue: 100 per device, 24-hour expiry.

400 malformed/unsupported input, 401 rejected grant or code, 403 browser
origin denied, 404 unimplemented route, 429 concurrent turn limit,
502 upstream or incomplete reply, 503 service failure. No automatic retry
of potentially side-effecting turns.

The Kodor client has not implemented notification or tool polling. Responses
SSE is not implemented. Do not claim end-to-end tool support or remote
cancellation are supported. Native Messaging provides platform
configuration, not custom owner action buttons. Use local CLI for issuance
and revocation. Profile identity depends on a separate owner-configured
loopback API and profile home; no multiplexed backend is supported.

## Local tool channel (server-side)

The device must refresh its catalog at least every 60 seconds, sending only
tools granted by its existing registry. No owner or administrative operations
may appear. All endpoints require the active device credential.

- POST /v1/kodor/channel/catalog: {"protocol":1,"tools":[{"name":"timers.list",
  "description":"List timers","inputSchema":{"type":"object"}}]}. Max 64 tools,
  32 KiB JSON. A replacement catalog immediately invalidates removed tools.
- GET /v1/kodor/channel/tools: {"protocol":1,"request":null} or an object with
  protocol, turn_id, request_id, name, arguments. A request is dispatched once.
  Poll independently of the pending text request. The client validates the
  authenticated identity, request ID, current grant, tool schema and arguments
  again, executes at most once, and reports the actual outcome.
- POST /v1/kodor/channel/result: {"protocol":1,"turn_id":"UUID",
  "request_id":"UUID","result":{...}}. Stale, duplicate or mismatched results
  return 409. Maximum 32 KiB. Do not retry an uncertain tool invocation.

The plugin defines kodor_list_tools and kodor_call_tool using the native tool
SDK. The entry point registers both the platform and the native tools. Verify live
discovery in an actual Hermes profile before claiming end-to-end support. The
handlers are usable only inside a live API-server turn with the bridge-owned
session key. The handler never accepts a device ID from the model. The bridge
uses a stable random device session ID and the same value as its scoped
memory key. Catalogs and tool requests/results live only in memory, expire,
and are cleared on shutdown or turn completion. A timed-out invocation has an
unknown outcome. In-process plugin loading is required; isolated tool workers
without the live bridge fail closed. A real Hermes/Kodor test is still needed.
