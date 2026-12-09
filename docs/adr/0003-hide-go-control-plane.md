# ADR-0003: Use go-control-plane internally and expose none of its Go types

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will build on go-control-plane's state-of-the-world server and `SnapshotCache`, as CKO does, but keep them behind the library's own API, because go-control-plane is pre-1.0 and broke its callback or cache interface in each of the last two releases. The only upstream types in the public API are the Envoy protobuf messages. The main trade-off is a thin layer of our own types to maintain.

## Context

**go-control-plane is required and it is small.** It provides the stream state machine for state-of-the-world and delta xDS, three in-memory caches and nine synchronous callbacks, in about 4,500 lines of non-generated code. It has nothing for TLS, authentication, authorization, limits, metrics, validation, readiness or draining. See [go-control-plane notes][gcp] sections 1 and 2.

**Its interfaces change.** It is pre-1.0 with no written compatibility policy. `ConfigWatcher` broke in `v0.14.0`, `Callbacks` broke in `v0.15.0`, and open PR #1606 would break `ConfigWatcher` again. Thirteen months passed between `v0.14.0` and `v0.15.0`. Major users pin unreleased commits or keep a fork. See [go-control-plane notes][gcp] section 5.

**Its NACK behaviour is unsafe by default.** The server and caches never read `error_detail`. `SnapshotCache` treats a rejection as a version mismatch and re-sends the same resource immediately, in a loop (issues #46 and #962, the latter closed as not planned). See [go-control-plane notes][gcp] section 3.

**Two more defaults are traps for ECDS.** A snapshot that lacks the requested name produces an empty response. Envoy ignores that response with the legacy mux (the default up to 1.40) and rejects it with the unified mux (the default on `main`), so on newer proxies it can feed the re-send loop above; the loop itself is inferred from code, not reproduced. `ClearSnapshot` orphans open watches (issue #505, open since 2021).

**The cache is keyed by a client-chosen value.** `SnapshotCache` selects a snapshot by node hash, and node status entries grow per node ID. If the node ID comes from the client, the client decides what it receives and how much memory the server keeps. CKO overwrites the node with a value the server derives.

**Every serious user wraps it.** Envoy Gateway, kgateway, Kuma (through a fork) and Cilium's newer code all wrap or patch go-control-plane, most often for ACK/NACK handling, per-node bookkeeping and authentication. See [go-control-plane notes][gcp] section 7.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Use go-control-plane internally, expose only Envoy protobuf messages | A go-control-plane upgrade does not break consumers; unsafe defaults are unreachable | We maintain our own small API types |
| B. Expose go-control-plane types (`Callbacks`, `ConfigWatcher`, `Snapshot`) | Less wrapping code; familiar to xDS authors | Every upstream break becomes our break; consumers can bypass authorization and NACK handling |
| C. Write our own stream state machine | Full control | Violates the requirement to use go-control-plane; re-creates solved protocol code |

## Decision

We will take option A. The library uses the state-of-the-world server and `SnapshotCache` in the way CKO already does: the cache key is a value the server derives from the authenticated identity and the delivery tag, never the client's node ID. The library registers only the generated ECDS and SDS stream methods ([ADR-0002](0002-scope-ecds-and-sds.md)), and it never registers Fetch or a delta method. Consumers see the library's own types plus Envoy's protobuf messages, such as `TypedExtensionConfig` and `Secret`.

## Consequences

- **Positive:** a go-control-plane upgrade is an internal change, tested once in the library.
- **Positive:** the re-send loop, the empty-response trap and the orphaned-watch issue are handled in one place. See [ADR-0005](0005-nack-aware-delivery.md).
- **Negative:** consumers who want raw callbacks or a custom cache cannot have them. That is intended, because those are the seams through which authorization gets bypassed.
- **Negative:** the Envoy API protobuf module (`go-control-plane/envoy`) is still part of the public surface, and its version is chosen by the library.
- **Follow-up work:** if PR #1606 or the announced cache rework merges, then adapt inside the library and record the minimum supported go-control-plane version in the release notes.
- **Follow-up work:** if go-control-plane ships NACK-aware state-of-the-world handling, then re-evaluate how much of [ADR-0005](0005-nack-aware-delivery.md) can be delegated.

## References

- [go-control-plane notes][gcp], sections 1 to 5 and 7.
- [CKO serving-plane notes][cko], section 2.
- go-control-plane issues [#46](https://github.com/envoyproxy/go-control-plane/issues/46), [#962](https://github.com/envoyproxy/go-control-plane/issues/962), [#505](https://github.com/envoyproxy/go-control-plane/issues/505), and PR [#1606](https://github.com/envoyproxy/go-control-plane/pull/1606).

[gcp]: <../research_notes/Common ECDS server library/go_control_plane_capabilities_gaps.md>
[cko]: <../research_notes/Common ECDS server library/cko_serving_plane.md>
