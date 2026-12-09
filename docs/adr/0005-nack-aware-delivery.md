# ADR-0005: The library owns NACK detection and retry, using CKO's park, re-tag and reset algorithm

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will detect a rejection (NACK) by `error_detail`, never answer it directly, and retry by resetting the stream after an exponential backoff with content that differs from what was rejected, because go-control-plane re-sends rejected resources in a loop and Envoy skips content it has already seen. The main trade-off is per-proxy delivery state held in memory.

## Context

**go-control-plane loops on a rejection.** Its server and caches never read `error_detail`. `SnapshotCache` sees a rejection as a version mismatch and re-sends the same resource at once (issues #46 and #962). See [go-control-plane notes][gcp] section 3.

**Envoy will not rebuild content it has already seen.** Envoy stores a hash of the last `typed_config` before the config is applied, so a config rejected while being applied is acknowledged unbuilt when resent (`envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:136-167`, issue #48760, open). A retry must therefore carry different content. See [ADR-0004](0004-consumer-contract.md), the tag carrier.

**Some rejections are expected.** Remote Wasm and remote dynamic modules delivered through ECDS reject the first push on a cache miss by design. This is an inference in the [Envoy notes][envoy] section 5, not a tested result.

**An acknowledgement is weak evidence.** An ACK means the config was valid in isolation. It is not proof that the filter is running or healthy.

**An empty response is dangerous.** A state-of-the-world response without the resource is ignored by Envoy up to 1.40 and rejected on `main`. A server must never serialise "no resource" as an empty success.

**Existing servers disagree on policy.** Kuma sleeps a fixed time, kgateway parks the watch and retries from 1 s doubling to 1 min, Cilium rolls the cache back, Envoy Gateway and Istio only count and log. See [prior-art notes][prior], second question.

**CKO's algorithm is the most complete and is tested.** It keeps a bounded per-proxy delivery record (at most `4 × MaxStreams`, 2,048 by default), backs off from 2 s doubling to 30 s with no attempt limit, and isolates proxies from each other so one rejecting proxy does not cause sends to the others. See [CKO notes][cko] section 4.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. CKO's algorithm as the library default | Tested against a model of Envoy's client; tolerates lost rejections; no shared state | Complex; needs the tag carrier from the consumer |
| B. Count and log only, as Istio and Envoy Gateway do | Simple | Transient rejections never recover; a fail-closed proxy stays closed |
| C. Fixed sleep before re-sending, as Kuma does | Simple | Re-sends identical content, which Envoy acknowledges without building |
| D. Pluggable retry policy interface | Flexible | An abstraction with one implementation; policy mistakes become consumer bugs |

## Decision

We will take option A. The library behaves as follows:

1. A request with `error_detail` is a rejection. It is validated, bounded and counted, and no response is sent for it.
2. A stale or repeated rejection is counted as ignored and changes nothing.
3. Otherwise the library advances the content key to the next tag, so the next delivery has different content, and arms a timer.
4. The timer delay starts at 2 s and doubles for each rejection in a row, capped at 30 s. There is no attempt limit, because giving up strands a proxy that fails closed.
5. When the timer fires, the library resets the stream with `Unavailable`, and the proxy resubscribes. Resetting re-runs admission and authorization.
6. An ACK of exactly what was last sent, or the publication of new content, ends the backoff.

The base delay and cap are configuration. A consumer without a tag carrier gets steps 1 and 2 plus a rejection signal, and no retry. Secrets always work this way, because a rejected secret cannot succeed unchanged ([ADR-0013](0013-secrets-as-second-kind.md)). Every ACK and rejection is surfaced to the consumer. See [ADR-0009](0009-observability-without-leaks.md).

## Consequences

- **Positive:** consumers get recovery from transient rejections without writing any protocol code.
- **Positive:** a rejection never costs a response, so a rejecting proxy cannot drive a hot loop.
- **Negative:** delivery records, generations and the per-process epoch are in memory and per replica. A proxy that moves to another replica after a rejection is sent that replica's content and builds its filter again.
- **Negative:** the algorithm is the hardest part of the code to change safely. It must keep its model-based tests. See [ADR-0011](0011-test-kit-and-envoy-matrix.md).
- **Follow-up work:** if a consumer needs a visible "this proxy keeps rejecting" state, then build it on the rejection signal; CKO lists this as open work.
- **Follow-up work:** if real-Envoy tests contradict the cache-miss inference above, then update this ADR before the first release.

## References

- [CKO serving-plane notes][cko], sections 3 and 4.
- [Envoy mechanics notes][envoy], sections 1, 4 and 5.
- [go-control-plane notes][gcp], sections 3 and 4.
- [Prior-art survey][prior], NACK table.
- Envoy issue [#48760](https://github.com/envoyproxy/envoy/issues/48760); go-control-plane issue [#962](https://github.com/envoyproxy/go-control-plane/issues/962).

[cko]: <../research_notes/Common ECDS server library/cko_serving_plane.md>
[envoy]: <../research_notes/Common ECDS server library/envoy_xds_ecds_mechanics.md>
[gcp]: <../research_notes/Common ECDS server library/go_control_plane_capabilities_gaps.md>
[prior]: <../research_notes/Common ECDS server library/prior_art_survey.md>
