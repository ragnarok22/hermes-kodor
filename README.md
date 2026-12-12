# Hermes Kodor

A planned integration plugin that connects [Kodor](https://github.com/ragnarok22/kodor), a local-first smart display, to a user's [Hermes Agent](https://github.com/NousResearch/hermes-agent) profile.

**Status: specification only.** No installable plugin, server, published package or release exists yet. See [SPECIFICATION.md](SPECIFICATION.md) for the implementation contract and acceptance criteria.

## What it will do

- Appear as **Kodor** in Hermes Connections → Messaging on supported Hermes releases.
- Pair each display to an explicitly selected Hermes profile with a short-lived, single-use approval code; no shared administrator API key is copied to the device.
- Send user-initiated requests to the selected profile and deliver replies to the display.
- Allow the profile to invoke only owner-approved Kodor tools, and send asynchronous notifications to the device without unsolicited spoken replies.
- Keep connections independent, recover after restarts and network interruptions, and allow the owner to revoke access.

Kodor owns the device UI, audio, local utilities, device authorization and widget configuration. This repository owns the Hermes-side integration, profile routing, pairing and connection lifecycle. Neither project should depend on the other's internal implementation.

## Installation

Installation instructions will be published with the first tested release. The target is installation through the supported Hermes plugin workflow, with minimal configuration and no manual SSH tunnels. Do not run an unimplemented or unverified pairing service.

## Development

The implementation will target Python and the supported Hermes plugin SDK, with independently versioned protocol contracts, a test suite, CI and documented compatibility. The initial reference is Hermes Agent v1.0.0; verify the actual platform and Desktop extension contracts before shipping.

- [Implementation specification](SPECIFICATION.md)
- [Kodor repository](https://github.com/ragnarok22/kodor)
- [Hermes Agent repository](https://github.com/NousResearch/hermes-agent)

Intended license: Apache-2.0. Add the actual license text before publishing code or a release.
