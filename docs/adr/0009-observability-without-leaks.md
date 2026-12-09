# ADR-0009: The library ships bounded metrics, delivery signals and readiness, and no debug surface

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will give every consumer the same metric set, an ACK and rejection signal, generic readiness checks and audit events, and we will forbid client-controlled or secret values as metric labels or log fields, because observability code is where tokens and tenant data leak, and debug endpoints are where authorization gets bypassed. The main trade-off is that the library offers no built-in way to inspect what a proxy was sent.

## Context

**go-control-plane has no metrics.** A search of its non-test code for `prometheus` and `otel` finds nothing. Envoy Gateway, kgateway, Kuma, Cilium, Contour and CKO each wrote their own. See [go-control-plane notes][gcp] section 2 and [prior-art notes][prior].

**CKO has a working, bounded set.** It exports 23 metric families. All but one are label-free or use a fixed, enumerated label set, and its stated rule is that client-controlled or secret values never become labels. Its metric prefix and logger names are hard-coded. See [CKO notes][cko] section 7.

**Istio shows the pattern to avoid.** istiod exports about twenty xDS metrics with small label sets, except the legacy per-node reject gauges, which grow with the number of proxies. See [Istio notes][istio] section 7.

**An acknowledgement is not health, and a rejection is otherwise invisible.** CKO logs and counts rejections, but an Engine-visible condition for persistent rejection is still open work there. For a security filter, an unnoticed rejection means stale rules until the next change.

**Debug surfaces are a recurring vulnerability.** Istio's `/debug` endpoints and debug xDS types needed authentication, namespace scoping and input validation added in 2026, after vulnerabilities. See [Istio notes][istio] section 8.

**Tokens end up in logs.** The advisory catalogue includes tokens written to logs and log injection through client-supplied strings. See [security notes][sec] sections 4 and 9.

**The proxy does not protect payloads either.** Envoy does not redact Wasm plugin configuration in `/config_dump`, so anything in an extension config is readable by whoever reaches the proxy admin interface. The library cannot change that; it can only document it.

**Readiness has a generic part and a consumer part.** CKO gates a replica on three checks: assets verified, listener bound with certificate and CA loaded, and startup reconstruction of accepted content. Only the second is generic. See [CKO notes][cko] section 9.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Fixed bounded metric set, delivery signals, generic readiness, no debug surface | Same dashboards for every consumer; no leak by construction | No per-proxy introspection from the library |
| B. Callback hooks only; consumers build their own metrics | Smallest library | Every consumer repeats the cardinality and leak mistakes |
| C. Add a debug or status endpoint for per-proxy state | Easier troubleshooting | The exact surface that produced advisories elsewhere |

## Decision

We will take option A. The library provides:

- **Metrics** registered on a Prometheus registerer the consumer supplies, with a consumer-chosen prefix. Label values come only from fixed, enumerated sets. No identity, node ID, resource name from a request, token or hash is ever a label.
- **Delivery signals.** A consumer-visible event for each ACK and each rejection, carrying the verified identity and the resource name, so that the consumer can show "this gateway keeps rejecting" in its own status.
- **Generic readiness**: listener bound, serving certificate and CA loaded. The consumer adds its own content gates.
- **Audit events** for authentication and authorization decisions, without tokens or payloads.
- **Structured logs** through a logger the consumer supplies. Tokens, headers and payloads are never logged; client-supplied strings are bounded before logging.
- **Fixed error strings to peers.**

The library exposes no reflection, channelz, pprof, admin or debug xDS type. Any debug endpoint is the consumer's deliberate act, on a separate authenticated listener.

## Consequences

- **Positive:** one dashboard and one alert set can serve every consumer of the library.
- **Positive:** consumers can finally surface persistent rejection as a status condition.
- **Negative:** the per-resource information that operators want (which version each proxy holds) must be built by the consumer from the delivery signals.
- **Negative:** documentation must warn consumers that payloads are visible in the proxy's `/config_dump`, so secrets should stay out of extension configs. Envoy does redact SDS-typed resources, which the library serves as its second kind ([ADR-0013](0013-secrets-as-second-kind.md)); filters that cannot reference SDS, such as Wasm, keep the exposure.
- **Follow-up work:** if a consumer asks for OpenTelemetry, then add it behind the same bounded-label rule; it is not in the first release.
- **Follow-up work:** when extracting CKO's metrics, then drop the one per-object info gauge from the generic set, because its label values are consumer objects.

## References

- [CKO serving-plane notes][cko], sections 7, 9 and 12.
- [Istio notes][istio], sections 7 and 8.
- [Security notes][sec], sections 4, 9 and 10.
- [Envoy mechanics notes][envoy], section 7.
- [Prior-art survey][prior], metrics.

[cko]: <../research_notes/Common ECDS server library/cko_serving_plane.md>
[istio]: <../research_notes/Common ECDS server library/istio_xds_practices.md>
[sec]: <../research_notes/Common ECDS server library/security_threat_model_inputs.md>
[envoy]: <../research_notes/Common ECDS server library/envoy_xds_ecds_mechanics.md>
[gcp]: <../research_notes/Common ECDS server library/go_control_plane_capabilities_gaps.md>
[prior]: <../research_notes/Common ECDS server library/prior_art_survey.md>
