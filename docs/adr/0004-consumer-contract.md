# ADR-0004: A consumer supplies five things; the library never interprets the payload

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will define the boundary between library and consumer as five inputs: resource content per key, an optional way to vary the bytes per retry, an authorization decision, change signals, and the proxy-side attachment. We choose this because it is the seam CKO's code already isolates. The main trade-off is that one of the five, the "tag carrier", depends on the payload type and is proven for Wasm only.

## Context

**CKO's coupling is concentrated.** The Coraza-specific code sits in `authorize.go` (the Engine, Gateway and Pod model), in `readyz.go` (accepted-configuration records), and in one decode-and-tag function pair in `store.go`. `internal/ecds/render` is entirely Coraza-specific. See [CKO notes][cko] sections 1 and 13.

**The retry tag must change the resource content, not only the version.** Envoy records a 64-bit hash of the last `typed_config` it received and skips an update whose hash matches, even when that config was rejected while being applied (`envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:136-167`, upstream issue #48760, open). A retry with the same content is therefore acknowledged without being built. CKO solves this by appending a tag to the Wasm VM ID.

**Not every payload needs a retry.** Retrying identical content only helps when the rejection was transient, for example a remote Wasm or dynamic-module fetch that rejects on a cache miss. A config that is invalid in itself stays invalid until its content changes.

**Replicas share nothing.** Every CKO replica serves from its own memory. This works only because the content version is an opaque string that is equal exactly when the bytes are equal on every replica. See [CKO notes][cko] section 9.

**Payload semantics belong to the consumer.** Rendering, validation, size budgeting, the decision that content is accepted, and what may be placed in a payload all need knowledge the library cannot have.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Five consumer inputs, payload-neutral library | Matches the existing seam; covers Wasm, dynamic modules and code-free filters | The tag carrier is type-specific |
| B. Library understands known filter types (Wasm, dynamic module) and tags them itself | Less work per consumer | Library must track every filter schema; breaks payload neutrality |
| C. No retry tag: report the rejection and wait for new content | Simplest contract | Transient rejections never recover without a content change; Envoy issue #48760 keeps the proxy stuck |

## Decision

We will take option A. A consumer supplies:

1. **Resource source.** For each content key: the resource name, an opaque content version that is deterministic across replicas, and one resource of a stated kind: a `TypedExtensionConfig` or a `Secret`. Also the signal "this key is withdrawn".
2. **Tag carrier (optional, extension configs only).** A function that, given the resource and a tag string, returns a resource with different content and the same meaning. A consumer that does not supply one gets reporting only: a rejection is surfaced and the library waits for new content.
3. **Authorization decision.** Given a verified identity, a resource kind and a resource name: allow or deny, the content key, and optionally a capacity hint. See [ADR-0007](0007-mandatory-authorization.md).
4. **Change signals.** Publish, withdraw, and "authorization for this resource changed", so the library can close affected streams at once.
5. **Attachment.** The consumer creates the object that points proxies at the server. The library provides the Envoy configuration fragments. See [ADR-0010](0010-attachment-fragments.md).

The library does not read, validate, log or transform the payload, apart from calling the tag carrier. Everything outside item 1 and item 2 is the same for both kinds, so a consumer publishes a secret the way it publishes a filter configuration. Secret-only rules are in [ADR-0013](0013-secrets-as-second-kind.md).

## Consequences

- **Positive:** a server for another Wasm plugin, a dynamic module or a code-free filter needs no type-specific code in the library.
- **Positive:** multi-replica serving needs no shared state and no leader election in the library.
- **Negative:** the consumer must produce a content version that is identical on every replica for identical bytes. A consumer that gets this wrong causes needless rebuilds on proxies that move between replicas.
- **Negative:** for Wasm, changing the VM ID has runtime meaning beyond changing bytes. What that costs a proxy is not documented in CKO.
- **Follow-up work:** if a payload-neutral tag carrier is wanted, then run an experiment against real Envoy first. Whether one exists for arbitrary filter types is unverified.
- **Follow-up work:** if Envoy merges a fix for issue #48760 (PRs #49096 and #49640 are open), then keep the tag for older proxies and document from which Envoy version it is unnecessary.

## References

- [CKO serving-plane notes][cko], sections 1, 3, 9 and 13.
- [Envoy mechanics notes][envoy], section 4.
- Envoy issue [#48760](https://github.com/envoyproxy/envoy/issues/48760).

[cko]: <../research_notes/Common ECDS server library/cko_serving_plane.md>
[envoy]: <../research_notes/Common ECDS server library/envoy_xds_ecds_mechanics.md>
