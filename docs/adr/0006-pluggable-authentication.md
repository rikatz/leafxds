# ADR-0006: Authentication is an interface; Kubernetes TokenReview with an explicit audience is the first implementation

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will make proxy authentication a library interface that returns a verified identity, and ship one implementation first: Kubernetes TokenReview with a mandatory, explicitly configured audience. We choose this because it is the only credential path proven to work beside Istio without changing gateway pods. The main trade-off is that the default pod token is replayable against the Kubernetes API server, which the library must state openly instead of hiding.

## Context

**Envoy offers two ways to reach a second server, and each constrains the credential.**

- With `envoy_grpc`, the cluster must be statically defined in the bootstrap (`envoy@b45fd5c1a6: source/common/config/utility.cc:123-134`). A third party beside Istio cannot add one. The credential is the cluster's TLS socket plus static metadata, with no first-class rotating bearer token.
- With `google_grpc`, no cluster is needed, and the `envoy.grpc_credentials.file_based_metadata` plug-in re-reads a token file on each call (`source/extensions/grpc_credentials/file_based_metadata/config.cc:66-79`). It is a build-time option. It is compiled into `istio/proxy` (`istio-proxy@82aba31a60: bazel/extension_config/extensions_build_config.bzl:48`), and it is not deprecated.

See [Envoy notes][envoy] section 6.

**The credential is the least portable part.** Envoy Gateway and kgateway mount no default service-account token, and Cilium's proxy build lacks `file_based_metadata`. See [use-case notes][use] section 1.

**The default pod token can be replayed.** Its audience is the API server. A server that receives it, or anyone who compromises that server's memory or logs, holds a credential valid against the Kubernetes API for the token's lifetime. CKO and Kuma accept this today. See [security notes][sec] section 2.

**The alternatives each cost something.**

- Istio's `istio-ca` token moves the replay target to istiod.
- A dedicated-audience token needs a projected volume, which means changing the pod template. Envoy cannot call the TokenRequest API itself.
- Mesh mutual TLS avoids replay, but it is mesh-specific, and it runs into the `envoy_grpc` static-cluster rule above.
- Offline JWT validation removes API-server load but loses revocation on pod deletion, and comparable JWKS code has produced three advisories.

**Most real vulnerabilities here are identity confusion.** Of 43 advisories read, most authenticate one value and then authorize on another, client-supplied one. See [security notes][sec] section 3 and [ADR-0007](0007-mandatory-authorization.md).

**Not every consumer runs on Kubernetes.** Kuma universal mode, Consul and VM proxies have no TokenReview.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Interface, with TokenReview (explicit audience) first | Works beside Istio today; other credentials can be added without API change | Default token is replayable to the API server |
| B. TokenReview hard-wired, as in CKO | Least code | Excludes Envoy Gateway, kgateway, Cilium and non-Kubernetes use |
| C. Mesh mutual TLS first | No replay; no token handling | No verified way to configure it beside Istio without bootstrap changes |
| D. Offline JWT validation first | No API-server load | Loses revocation; adds a JWKS fetcher, a known vulnerability class |

## Decision

We will take option A. The authenticator interface receives the transport-level credential and returns a verified identity or an error; it never sees or trusts the xDS `Node`. The first implementation uses TokenReview and has these properties:

- **Audience is mandatory configuration** with no silent default, and `status.audiences` is verified.
- **ServiceAccount identities only.** A missing claim fails closed.
- **Pod-bound claims are used when present**, so that quotas can be per pod.
- **The cache is success-only and bounded by an entry cap as well as a lifetime**, with hashed keys, a concurrency limit and a timeout on reviews. CKO bounds it by lifetime only, so the entry cap is new work.
- **Open streams are revalidated periodically** and have a maximum lifetime.
- **Authentication happens before the request body is read**, on every registered method.

At startup the library logs which replay class the configured audience has. Using the default pod token in the first release was accepted on 2026-12-08, on the condition that authentication stays an interface, so that a dedicated-audience or mutual-TLS credential can be added without changing consumers. A mutual-TLS authenticator for SPIFFE identities is the next implementation. Running without authentication is possible only through an explicitly named insecure option that warns at startup.

## Consequences

- **Positive:** CKO can adopt the library without changing how gateways authenticate.
- **Positive:** Envoy Gateway and kgateway deployments can pass their own projected-token audience.
- **Negative:** with the default pod token, a compromise of the server exposes API-server credentials of every connected gateway ServiceAccount. Consumers must be told this in the documentation and in the startup log.
- **Negative:** the per-pod controls depend on pod-bound tokens exposing a pod UID.
- **Follow-up work:** if mutual TLS beside Istio is wanted, then first run an experiment. Whether an Istio-managed proxy can present its workload certificate to a third-party server without bootstrap changes is unverified, and the static-cluster rule suggests it is not straightforward. This is our inference, not a finding.
- **Follow-up work:** secrets make the mutual-TLS authenticator more urgent. Istio's SDS extension provider reaches the server through `envoy_grpc` with no token, and an SDS config source is exempt from the static-cluster rule, so mutual TLS is the natural credential on that path ([ADR-0013](0013-secrets-as-second-kind.md)).
- **Follow-up work:** if OpenShift Service Mesh is a target, then verify that its proxy build includes the Google gRPC client and `file_based_metadata`. CKO's design lists this as open.

## References

- [Security notes][sec], sections 2, 3 and 10.
- [Envoy mechanics notes][envoy], sections 2 and 6.
- [Use-case and attachment notes][use], sections 1 and 5.
- [CKO serving-plane notes][cko], section 5.
- [Istio notes][istio], sections 3 and 6.

[sec]: <../research_notes/Common ECDS server library/security_threat_model_inputs.md>
[envoy]: <../research_notes/Common ECDS server library/envoy_xds_ecds_mechanics.md>
[use]: <../research_notes/Common ECDS server library/use_cases_and_attachment.md>
[cko]: <../research_notes/Common ECDS server library/cko_serving_plane.md>
[istio]: <../research_notes/Common ECDS server library/istio_xds_practices.md>
