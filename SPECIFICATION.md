# Hermes Kodor — implementation specification

Status: development implementation, not deployed or accepted. This document defines the full target. See docs/PROTOCOL.md for implemented behavior and explicitly outstanding requirements.

## 1. Goal and boundary

Build a replaceable Hermes platform integration that makes Kodor usable as a personal smart display without a laptop, a manual reverse tunnel, or a copied long-lived Hermes administrator key. Hermes is one provider among several; Kodor remains functional offline for its local utilities. The plugin must not own Kodor's microphone, wake word, speech engines, settings, plugin lifecycle or permanent widget layout.

Use the Hermes-supported platform adapter and plugin APIs. Start by inspecting the installed Hermes version, the platform adapter guide, registry, Messaging catalog and supported Desktop setup fields. Do not monkey-patch private gateway internals or advertise an unavailable registration hook. If a required server extension point is absent, propose a supported upstream extension or an independently hosted companion transport, with explicit installation and TLS configuration.

References:
- https://github.com/NousResearch/hermes-agent/blob/v1.0.0/website/docs/developer-guide/adding-platform-adapters.md
- https://github.com/NousResearch/hermes-agent/blob/v1.0.0/gateway/platform_registry.py
- https://github.com/NousResearch/hermes-agent/blob/v1.0.0/hermes_cli/web_server_messaging.py
- https://github.com/ragnarok22/kodor

## 2. User experience

1. Install/enable Hermes Kodor through the supported Hermes plugin workflow.
2. In the desired Hermes profile, open Connections → Messaging → Kodor.
3. Approve a new display, giving it a recognizable name. Issue a single-use approval code and show the trusted HTTPS server address.
4. In Kodor guided setup, select Hermes, enter/scan the pairing information and confirm the intended profile.
5. Exchange the code for a device-scoped credential, verify a real agent response and separately verify the authorized tool path. Only then commit the connection.
6. Show connection status, device name/identity, assigned profile and last successful connection on Hermes. Permit disconnect/revoke, and re-pair with a fresh code.
7. Restore approved connections on reboot and network loss without requiring new pairing or replaying old commands.

The initial Kodor client accepts a code issued by Hermes. A future QR flow may reverse the initiation direction (display generates a challenge which the owner approves in Hermes); explicitly version that exchange instead of overloading the initial one. The QR contains only short-lived pairing data and an authenticated endpoint, never a permanent secret. Support an accessible manual alternative. All owner actions remain distinct from agent actions.

## 3. Compatibility contract — v1 initial client

Coordinate implementation with Kodor PR #67 and its docs/HERMES-PAIRING.md. The initial client currently expects a trusted HTTPS base URL ending in /v1 and this exchange:

    POST /v1/kodor/pair
    Authorization: Bearer <single-use approval code>
    Content-Type: application/json

    {"device_id":"<persistent Kodor UUID>"}

Successful response (JSON, HTTP 200):

    {
      "device_id": "<same UUID>",
      "api_key": "<new opaque device-scoped credential>",
      "model": "<approved profile alias>"
    }

The issuing side selects the profile before creating the code; never accept a client-supplied profile as authorization. Bind the code to its profile, issuer and approved device where known. Use at least 128 bits of cryptographic randomness (e.g. 32 random bytes), store only its digest, expire within ten minutes, consume atomically, rate-limit failed attempts, and make concurrent exchanges yield at most one valid credential. Return fixed redacted errors; never include keys, transcripts or internal exception details. Bound request size and execution time. Require TLS outside loopback; do not accept redirects, insecure remote HTTP or untrusted certificates.

The returned credential must NOT be the general Hermes API key, Kodor owner token, or Kodor MCP credential. It authorizes only the paired device, selected profile, permitted methods and selected model alias. The compatible gateway routes must enforce this on every request:

- GET /v1/models: expose only the approved model/profile alias.
- POST /v1/chat/completions: support the existing Kodor Hermes text adapter and return the expected complete response semantics.
- Optionally POST /v1/responses with SSE, if the target Hermes release supports it; validate completed tool-call/result correlation and never report incomplete output as success.

Do not simply issue a new token accepted as unrestricted access to Hermes' general API. A scoped companion proxy with strict routing is preferable to modifying the existing general API's authorization. If the official platform SDK cannot register these routes, document the required companion service and keep the API-key compatibility route available.

Add protocol version negotiation before introducing incompatible changes. The initial Kodor client uses the v1 paths and fields above; update both repositories and test their contract together when extending it. Document exact error codes, timeout limits, and reconnect behavior. No automatic retry of requests that may have executed side effects.

## 4. Connection and identity management

Use one persisted Hermes identity per Kodor device UUID. Support at least two simultaneously paired devices with different profiles and independent grants. Keep a stable device identity across restarts; support safe credential rotation, revocation and re-pairing. Use opaque high-entropy tokens, constant-time digest comparisons and a protected persistent store with atomic writes or transactions. Store token digests on the server and redact credentials in logs/diagnostics. Protect the profile's own credentials. Provide a migration and compatibility policy. Store no voice recordings or device conversation transcripts in this plugin beyond existing explicitly configured Hermes behavior; clearly communicate Hermes' own retention settings.

Design a revocation operation authenticated as the relevant Hermes owner or the device itself (e.g. POST /v1/kodor/revoke); agree the route and response with Kodor before enabling it. Revocation must invalidate subsequent requests immediately and stop existing authenticated channels; distinguish local disconnect from confirmed remote revocation. Replacement, expiry, and reconnect must never resurrect revoked access. Failed pairing must not replace an existing healthy connection.

## 5. Bidirectional messaging and tools

Use supported Hermes routing APIs, with device-scoped conversation identity and bounded ephemeral request correlation. Separate conversational replies from asynchronous notifications and tool results. Carry request IDs, device ID, profile assignment and protocol version in authenticated envelopes; reject mismatches, duplicates and stale replies. Implement timeouts, bounded queues, backpressure, exponential reconnect with jitter, and cancellation when supported. Do not promise remote cancellation if the underlying provider cannot guarantee it.

For local tool invocation, Kodor's existing plugin registry and scoped permissions are authoritative. Discover only granted tools, validate each invocation again, correlate its result with the initiating turn, and never grant owner operations to the agent. Do not expose Kodor's loopback MCP endpoint publicly or distribute its general MCP token. The production design should use an outbound Kodor-initiated authenticated channel to carry authorized tool requests/results and notifications, avoiding inbound port forwarding and manual SSH. Define that channel and its authentication/handshake in a separate versioned contract with Kodor. A short-lived authorization proof cannot substitute for a durable scoped channel credential.

Notification delivery should support a stable delivery UUID for idempotency, a bounded title/body, source/profile information when supported, and optional arrival chime governed by Kodor. The agent must not initiate unsolicited spoken conversations, activate the microphone, modify settings, install plugins or rearrange widgets. Notification contents are read aloud only on an explicit user request. Scheduled local alarms/reminders are handled by Kodor.

## 6. Code organization

Keep implementation independently replaceable. Proposed structure (adapt to the actual Hermes plugin SDK):

    README.md
    SPECIFICATION.md
    LICENSE
    pyproject.toml
    plugin.yaml
    src/hermes_kodor/
        __init__.py
        plugin.py
        config.py
        pairing.py
        credentials.py
        connections.py
        protocol.py
        transport.py
        routing.py
        tools.py
        notifications.py
    tests/
    docs/

Choose the supported entry-point/manifest format after inspecting the current SDK. No hardcoded profile paths, local IPs, personal credentials or provider-private APIs. Use standard typing, small interfaces and explicit dependency injection for transport, clock, storage and gateway. Follow the project's Python uv/Ruff conventions. Ship only verified dependencies, reproducible builds and a clear changelog. Add an actual Apache-2.0 license before the first release.

## 7. Configuration and operation

Expose a minimal Hermes Messaging card with enable/disable, pair new device, list/revoke devices, connection status and sensible defaults. Prefer the currently selected profile; ask for a server address only when discovery is unavailable. Validate the card on actual supported Desktop/web/CLI releases. Provide one-copy-paste installation, configuration discovery, safe diagnostic commands and clear uninstall/credential revocation steps. Never require a user to edit a secret file or manually open a reverse tunnel for ordinary use.

Version the plugin separately from Kodor. Document minimum supported Hermes and Kodor versions and the protocol compatibility matrix. CI must validate manifest loading, formatting, lint, typing, unit/integration tests and packaging. Release only from reviewed commits, with tags and release notes, and verify upgrade/rollback behavior.

## 8. Implementation milestones

Checked items have implementation or automated evidence at the revision noted below. Unchecked items remain open, including partially implemented requirements. Parent milestones are checked only when all their requirements are met.

- [ ] **1. SDK, packaging and registration**
  - [x] Inspect the Hermes v1.0.0 platform adapter, registry and Messaging catalog contracts.
  - [x] Add the native directory entry point, manifest, Python project and profile-local configuration.
  - [x] Pass Hermes v1.0.0 plugin doctor and validate checks in CI.
  - [ ] Verify native registration and the Messaging card in a clean running Hermes profile.
  - [ ] Verify package builds, dependency locking and supported Desktop setup fields.
- [ ] **2. Pairing, credentials and inventory**
  - [x] Implement short-lived, single-use pairing codes and transactional exchange with a concurrent-exchange test.
  - [x] Implement scoped credentials, persisted device inventory, rotation and revocation.
  - [x] Test expiry, device binding, rotation and rejection of revoked credentials.
  - [ ] Validate all credential failure cases, revocation races and live connection invalidation.
- [ ] **3. Profile-scoped model and turn routing**
  - [x] Implement allowlisted v1 model and text completion endpoints with server-owned conversation identity.
  - [x] Pass the simulated upstream HTTP contract and distinct-device session test.
  - [ ] Prove real Hermes replies and isolation across two separately configured profiles.
- [ ] **4. Outbound authenticated tools, notifications and reconnect**
  - [x] Implement and document the server-side versioned polling contract, catalog and correlated tool exchange.
  - [x] Define native Kodor discovery and invocation tool handlers and schemas.
  - [ ] Wire tool registration into the plugin entry point and verify live discovery.
  - [x] Implement durable notification IDs, polling, scoped acknowledgements and queue limits.
  - [x] Test simulated tool correlation, duplicate result rejection and cross-device denial.
  - [ ] Implement the protocol-1 client in Kodor using its existing scoped registry; the merged Kodor documentation references this contract.
  - [ ] Verify invocation-time permission checks, schema validation, reconnect/backoff, notification deduplication and cancellation behavior end to end.
- [ ] **5. Messaging/Desktop setup and documentation**
  - [x] Declare Messaging configuration metadata and document installation, TLS setup and owner CLI issuance/revocation.
  - [ ] Implement and validate native owner-facing pairing, inventory, status and revocation UI.
  - [ ] Complete accessible Kodor guided setup with real reply and tool verification before committing a connection.
  - [ ] Verify discovery, simplified installation, diagnostics and uninstall behavior.
- [ ] **6. Acceptance and release**
  - [x] Pass the current CI matrix (Python 3.11/3.12 and Hermes v1.0.0 validation).
  - [ ] Complete formatting, typing, packaging and remaining integration test gates.
  - [ ] Run live two-device acceptance, fault injection, upgrade/rollback and security review.
  - [ ] Publish the first reviewed stable release only after all acceptance gates pass.

## 9. Acceptance criteria

The full acceptance criteria below remain open until every part of each criterion is verified. Subchecks distinguish verified behavior from remaining evidence; a successful mock test is not a live acceptance test.

- [ ] Installation/enablement succeeds in a clean supported Hermes profile and the Kodor card appears.
  - [x] Hermes v1.0.0 doctor and validate pass in CI.
  - [ ] Verify clean live installation, enablement and Messaging card.
- [ ] Pairing code expires, cannot be replayed, and concurrent exchanges cannot issue multiple grants. Unknown, malformed, stolen-but-expired and revoked credentials fail closed.
  - [x] Unit tests cover single-use concurrent exchange, code expiry, device binding and revoked grant rejection.
  - [ ] Test all remaining malformed, unknown and expired credential cases explicitly.
- [ ] Pair two devices to distinct profiles. Requests, replies, tools and notifications never cross device/profile boundaries.
  - [x] Simulated tests verify distinct device session IDs and cross-device tool-result and notification isolation.
  - [ ] Verify two real devices assigned to distinct profiles and all cross-profile boundaries.
- [ ] Verify one actual reply and one authorized local tool through Kodor, plus rejection of a revoked tool and owner-only actions.
  - [x] Simulated text reply and tool exchange pass; non-granted tool calls are rejected in the channel test.
  - [ ] Verify real reply, real registry invocation, revoked tool denial and owner-operation rejection through Kodor.
- [ ] Deliver a notification exactly once, with no unsolicited speech. Reconnect after network loss and restart without replaying commands.
  - [x] Server tests verify stable notification IDs, device-scoped acknowledgement and speak=false.
  - [ ] Verify client deduplication, no unsolicited speech, network loss and restart recovery without replay.
- [ ] Reject redirects, unsafe endpoints, oversized payloads, invalid identifiers and invalid authentication; confirm secrets and conversation content are not exposed in plugin logs.
  - [x] Simulated HTTP test verifies unsupported chat fields and non-allowlisted route rejection.
  - [ ] Complete explicit negative tests for all transport/input cases and verify log redaction.
- [ ] Test cancellation, timeout, disconnect, re-pairing, credential rotation and revocation during an active connection.
  - [x] Unit tests verify credential rotation and revocation.
  - [ ] Verify remaining failure paths and revocation during a live turn or channel exchange.
- [ ] Exercise real Kodor guided setup, Hermes Messaging UI and standalone operation without manual SSH forwarding. Record supported versions and test evidence, without keys or transcripts.
- [ ] Run all automated tests and review the security boundaries before claiming production readiness.
  - [x] Current Ruff, pytest and Hermes v1.0.0 contract validation jobs pass.
  - [ ] Finish all planned automated gates and independent security review.

### Evidence and scope

- Implementation revision: [cb0d965](https://github.com/ragnarok22/hermes-kodor/commit/cb0d96539c535e683fb3a99b5b223d8e24b9d7f4).
- [CI run 49034498690](https://github.com/ragnarok22/hermes-kodor/actions/runs/49034498690): all three jobs succeeded (Python 3.11, Python 3.12, Hermes v1.0.0 contract).
- Automated HTTP tests use a simulated upstream. Native SDK validation does not establish live agent or Desktop compatibility.
- The companion currently requires a trusted HTTPS reverse proxy and a separate loopback API per profile. Multiplexed routing is not supported. The Kodor client channel and native owner pairing UI remain open.
- No production deployment, live acceptance or stable release has been verified.

## 10. Out of scope for the first release

Custom Kodor hardware, speech processing, changes to the Kodor widget layout or plugin manager, general-purpose remote administration, arbitrary plugin installation, and unrelated agent providers. Kodor handles OpenAI OAuth separately.
