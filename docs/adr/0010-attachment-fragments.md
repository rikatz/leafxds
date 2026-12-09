# ADR-0010: The library generates the Envoy-side configuration fragment; wrapping it for a control plane stays with the consumer

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will have the library produce the `config_discovery` block and the gRPC service definition that point a proxy at the server, because the two sides must agree on values that are security-relevant, and the fragment is identical on every control plane that allows patching. The consumer wraps the fragment in its control plane's object, and Istio `EnvoyFilter` is the only wrapper proven today. The main trade-off is that the library does not make attachment portable; it only makes it consistent.

## Context

**Attachment is the narrowest point of the whole design.** Only Istio has a proven path, an `EnvoyFilter`, and that API is alpha, Developer Preview in OpenShift Service Mesh, and unusable in Google's managed mesh. See [use-case notes][use] section 1.

**Other control planes range from untested to impossible.**

| Control plane | Mechanism | Status for this use |
| --- | --- | --- |
| Istio | `EnvoyFilter` | Proven by CKO; alpha API |
| Envoy Gateway | `EnvoyPatchPolicy` | Can express it; untested; its supported vendor route is the Extension Server |
| Kuma | `MeshProxyPatch` | Can express it; untested |
| Cilium | `CiliumEnvoyConfig` | Can express it; proxy lacks `file_based_metadata` |
| kgateway, Contour, Consul, agentgateway | none | Not possible |

**The fragment is the same protobuf everywhere.** It is an `HttpFilter` with `config_discovery`, plus optionally a `Cluster`. Only the wrapper differs.

**Both sides must agree on load-bearing values.** In CKO the filter `name` must equal the served resource name, the proxy's `grpc.max_receive_message_length` (16,777,216) must match the server's message limit, and the CA, authority and token path must match the listener. Today the two message limits are independent constants. See [CKO notes][cko] section 10.

**CKO's fragment is the working reference.** It uses `api_type: GRPC`, `set_node_on_first_message_only: true`, `google_grpc` with `target_uri`, inline `root_certs`, and `envoy.grpc_credentials.file_based_metadata` reading `/var/run/secrets/kubernetes.io/serviceaccount/token`.

**The failure policy is a consumer decision.** CKO sets `apply_default_config_without_warming: true` with a default RBAC filter that either denies or allows everything until the first config arrives. Whether to fail open or closed is a product choice.

**An untargeted attachment is dangerous.** CKO refuses to render an `EnvoyFilter` when no target selector can be derived, because it could apply namespace-wide or mesh-wide.

**Envoy's own advice points the other way.** Envoy's documentation recommends the Envoy gRPC client in most cases, and `google_grpc` can be compiled out of a proxy build. `google_grpc` is used here because `envoy_grpc` needs a cluster that is static in the bootstrap. See [ADR-0006](0006-pluggable-authentication.md).

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Library builds the neutral fragment; consumer wraps it | One source of truth for name, limit, CA and credential; no control-plane dependency in the library | Consumer still writes the wrapper |
| B. Library also ships wrappers for Istio, Envoy Gateway and Kuma | Less consumer work | Two of three are untested and unstable; adds their API modules as dependencies |
| C. Documentation only | No code | Each consumer re-derives the fragment and can mismatch the server |

## Decision

We will take option A. The library builds, as Envoy protobuf messages, the `config_discovery` block and the gRPC service definition from the same configuration object that configures the server, so that the resource name, message size limit, authority, CA and credential source cannot drift apart. The first release produces the `google_grpc` form with a token file. From the same object it also builds the `SdsSecretConfig` that a filter configuration uses to reference a secret on this server ([ADR-0013](0013-secrets-as-second-kind.md)). The consumer supplies the default config, the accepted type URLs and the failure policy, and wraps the fragment in its control plane's object. The Istio `EnvoyFilter` wrapping is documented with CKO's as the worked example, including the rule that an attachment without a target is refused.

## Consequences

- **Positive:** a mismatch between proxy configuration and server configuration becomes impossible to express.
- **Positive:** the library has no dependency on Istio, Envoy Gateway or Kuma API modules.
- **Negative:** the library is, in practice, usable only where a raw-patch API exists and the proxy build has the needed credential extension. That is a property of the ecosystem, not something the library can remove.
- **Negative:** consumers on Istio depend on an alpha API that vendors mark unsupported.
- **Follow-up work:** if a consumer needs Envoy Gateway or Kuma, then run one end-to-end test on that control plane before writing any wrapper.
- **Follow-up work:** if the mutual-TLS authenticator is added, then add the `envoy_grpc` form of the fragment with it.
- **Decided 2026-12-08:** Istio is the declared target. OpenShift Service Mesh is not a declared target for now; it is built on Istio, so compatibility is expected to follow, but it is neither claimed nor tested.
- **Decided 2026-12-08:** no approval is sought from Istio. Istio is used here as prior art, and no Istio position on third-party ECDS sources was found.
- **Follow-up work:** if Kuadrant is to be a consumer, then first confirm how it delivers its Wasm shim configuration today. It injects the filter with an `EnvoyFilter` or an `EnvoyExtensionPolicy` and serves the binary over HTTP (`kuadrant-operator@e014132a: internal/controller/wasm_server.go:45-85`), and it does not use `config_discovery`, so the attachment path exists on Istio but the benefit is unverified.

## References

- [Use-case and attachment notes][use], sections 1 and 6.
- [CKO serving-plane notes][cko], section 10.
- [Envoy mechanics notes][envoy], sections 2, 3 and 6.
- [Istio notes][istio], section 6.

[use]: <../research_notes/Common ECDS server library/use_cases_and_attachment.md>
[cko]: <../research_notes/Common ECDS server library/cko_serving_plane.md>
[envoy]: <../research_notes/Common ECDS server library/envoy_xds_ecds_mechanics.md>
[istio]: <../research_notes/Common ECDS server library/istio_xds_practices.md>
