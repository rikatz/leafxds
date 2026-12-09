# ADR-0002: The library serves two resource kinds, ECDS extension configs and SDS secrets, on one baseline

**Status:** Proposed (revised 2026-12-08: SDS moved from "later" into scope)

**Date:** 2026-12-08

**Summary:** We will serve two xDS resource kinds from one serving baseline: extension configs (ECDS) and secrets (SDS), each over state-of-the-world gRPC with one explicitly named resource per stream, because that is exactly what Envoy's ECDS and SDS clients send to a non-ADS source, and because both kinds face the same serving problems. The main trade-off is that delta xDS, ADS and every other xDS type are deliberately absent, and that the server now holds secret material.

## Context

**Envoy gives both kinds the same shape.** An ECDS subscription carries exactly one resource name, the filter name (`envoy@b45fd5c1: source/common/filter/config_discovery_impl.cc:112-116`). An SDS subscription also starts with exactly one name and rejects any update that does not hold exactly one secret with that name (`envoy@b45fd5c1a6: source/common/secret/sds_api.cc:104-119`, `sds_api.cc:206-224`, `sds_api.cc:234`). Each non-ADS gRPC subscription gets its own stream (`source/extensions/config_subscription/grpc/grpc_subscription_factory.cc:37-74`). As a result, one "one named resource per stream" baseline fits both.

**Aggregated streams are not available to a second server.** Aggregated API types are rejected for a non-ADS source (`source/common/config/subscription_factory_impl.cc:89,91`).

**State-of-the-world cannot remove either kind.** An ECDS response that omits the resource is ignored up to Envoy 1.40 and rejected on `main`. An SDS update with no resource is an error, "Missing SDS resources" (`sds_api.cc:206-212`). See [Envoy notes][envoy] sections 1 and 3.

**Envoy is the only client.** gRPC proxyless clients, Cilium's agent, ztunnel and agentgateway speak neither ECDS nor third-party SDS. See [Envoy notes][envoy] section 9.

**The named ECDS cases need no new protocol.** "A different Wasm plugin" and "an Envoy dynamic module" are both a `TypedExtensionConfig` with a different inner type.

**SDS is the only other type with real third-party use.** It appears as gateway certificates and generic secrets from an external store (Istio's SDS extension provider, a first-class API), and as node-local workload identity (SPIRE). The first shape has the same problems as ECDS: authenticate the proxy, authorize per resource, never return an empty success, rotate. See [use-case notes][use] section 3.

**SDS is the only way to keep a secret out of the proxy's dump.** Envoy redacts SDS secret fields in `/config_dump` and does not redact extension configs. See [ADR-0013](0013-secrets-as-second-kind.md).

**The remaining types have no path.** LDS and CDS are bootstrap-only. RDS, VHDS, SRDS, EDS and LEDS reference objects the host control plane owns, and nothing sequences two servers. RTDS attaches only through the bootstrap. The only third-party example found for any of them is `aeraki`, an RDS-only server beside Istio whose last commit is from 2025-05-12 (`aeraki@56e4de0f: internal/xds/server.go:25-76`). See [Envoy notes][envoy] section 2 and the [prior-art notes][prior].

**Evidence of demand is thin for both kinds.** Hard evidence of a third party running its own ECDS server beside another control plane exists for WAF rules only. For SDS, who implements Istio's provider in production was not established.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. ECDS and SDS as two kinds on one baseline | One listener, one authentication and authorization path, one set of limits and metrics; an SDS consumer is a second proof of the generic boundary | The server holds secrets; SDS needs stricter rules and its own tests |
| B. ECDS only; SDS when a consumer commits | Smallest first release | Secrets keep travelling inside extension configs; the baseline is shaped by one kind only |
| C. Generic multi-type xDS framework | Widest reach | Re-creates go-control-plane's scope; most types have no attachment path |
| D. Add delta xDS now | Supports resource removal | Envoy sends one resource per stream for both kinds, so delta adds nothing but removal |

## Decision

We will take option A. The library serves `type.googleapis.com/envoy.config.core.v3.TypedExtensionConfig` and `type.googleapis.com/envoy.extensions.transport_sockets.tls.v3.Secret`, each over its state-of-the-world stream method only, and it interprets neither payload. A consumer chooses the kind when it publishes a resource; everything else it sees is the same for both kinds. The kinds are a closed, internal list of two: there is no public plug-in API for further resource types. The rules that apply only to secrets are in [ADR-0013](0013-secrets-as-second-kind.md).

## Consequences

- **Positive:** a consumer that needs to deliver a filter configuration and the credentials that filter uses gets both from one server and one integration.
- **Positive:** the listener, authentication, authorization and limit code must be free of kind-specific logic from the start, which keeps the baseline honest.
- **Positive:** only two stream methods are registered, which keeps the "unauthenticated RPC variant" class of bugs small. See [ADR-0008](0008-library-owns-listener-and-hardening.md).
- **Negative:** a consumer cannot remove a resource through this server. "Withdraw" means the server stops distributing it; proxies keep what they hold.
- **Negative:** per-route resources are not possible through ordinary route config, because routes belong to the host control plane.
- **Negative:** the scope is larger, and the SDS half rests on fewer verified facts than the ECDS half. SDS is on the roadmap and ECDS does not wait for it.
- **Out of scope, stated explicitly:** LDS, CDS, RDS, VHDS, SRDS, EDS, LEDS, RTDS, ADS, delta xDS, workload-identity SDS over a node-local socket, and the data-path gRPC services (ext_proc, ext_authz, rate limit, RLQS, access log, tap, load reporting, CSDS).
- **Follow-up work:** if the SDS experiments in the [index](../README.md) fail, then ship ECDS first and keep SDS behind them; the baseline stays kind-neutral either way.
- **Follow-up work:** if Envoy starts multiplexing names on one stream, then revisit delta xDS.

## References

- [Envoy mechanics notes][envoy], sections 1, 2, 3 and 9.
- [Use-case and attachment notes][use], sections 2, 3, 5 and 6.
- [CKO design](https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/design/002-ecds-rule-distribution.md), "ECDS and recovery".
- Envoy's SDS client, read on `main` for this revision: `envoy@b45fd5c1a6: source/common/secret/sds_api.cc`.

[envoy]: <../research_notes/Common ECDS server library/envoy_xds_ecds_mechanics.md>
[use]: <../research_notes/Common ECDS server library/use_cases_and_attachment.md>
[prior]: <../research_notes/Common ECDS server library/prior_art_survey.md>
