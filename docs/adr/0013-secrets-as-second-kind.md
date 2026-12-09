# ADR-0013: Secrets are a second resource kind on the same baseline, with stricter rules and no retry

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will serve SDS `Secret` resources through the same listener, authentication, authorization, limits and observability as ECDS, and add rules that apply only to secrets: no insecure mode, a separate authorization question, no payload transformation and no retry of rejected content. We choose this because SDS is the only way to keep a secret out of the proxy's `/config_dump`, and Envoy's SDS client has the same shape as its ECDS client. The main trade-off is that the server becomes a holder of secret material, and that only some Envoy extensions can read secrets this way.

## Context

**Extension configs leak; SDS secrets do not.** Envoy's `/config_dump` redacts only fields annotated `sensitive`. `GenericSecret.secret`, `TlsCertificate.private_key` and session ticket keys are annotated (`envoy@b45fd5c1a6: api/envoy/extensions/transport_sockets/tls/v3/secret.proto:27,31`); the Wasm plugin configuration field is not. See [Envoy notes][envoy] section 7.

**Only some extensions can consume an SDS secret.** `SdsSecretConfig` is referenced by TLS contexts on listeners and clusters, the OAuth2 filter, the credential-injector providers (generic and OAuth2), the generic-secret formatter and the QUIC-LB connection-ID generator. The Wasm filter's configuration protos contain no SDS reference (checked by search on `envoy@b45fd5c1a6`, under `api/envoy/extensions/wasm` and `filters/http/wasm`), so a Wasm plugin's own configuration cannot move its secrets to SDS. A dynamic module can: since Envoy 1.40.0 a module subscribes to a generic secret by name while its filter configuration is initialised, and it may pass a `ConfigSource` to fetch that secret over SDS (`envoy@b45fd5c1a6: changelogs/1.40.0.yaml:1869-1875`).

**SDS is easier to delegate than ECDS in one respect.** An SDS config source is exempt from the rule that the gRPC cluster must be static in the bootstrap (`envoy@b45fd5c1a6: source/common/config/subscription_factory_impl.cc:78-84`). `envoy_grpc` to a cluster delivered through CDS therefore works for SDS, where it does not for ECDS.

**Two attachment paths exist.**

- **Istio's SDS extension provider.** A gateway credential written as `sds://<name>` makes istiod emit an `SdsSecretConfig` with `envoy_grpc` to the provider's cluster and `set_node_on_first_message_only` (`istio@a68857f: pilot/pkg/security/model/authentication.go:96-128,142-165`). It carries no credential fields, so the proxy authenticates with whatever the mesh gives that cluster. Only a single provider is supported, and the feature is still being fixed on `master`.
- **A filter delivered by this library.** A consumer that delivers a filter through ECDS controls that filter's configuration, including any `sds_config` inside it, so it can point secret lookups at the same server with no further attachment API. Nobody was found doing this; the [use-case notes][use] mark it as speculation.

**Workload identity is a different problem.** SPIRE serves SDS on a node-local Unix socket, authenticated by peer attestation. A networked library adds nothing there.

**Envoy has the same "remembered" behaviour for secrets.** The SDS client stores the hash of the secret (`sds_api.cc:121-126`) before it loads and applies it (`sds_api.cc:163-166`). A secret that fails to load is still recorded, so sending it again is acknowledged without loading. Envoy issue #48860 is open.

**A rejected secret is rejected for good.** With inline data, a secret fails for a reason in its content, such as a key that does not match its certificate. Sending the same content again cannot succeed, and corrected content has a different hash. A retry tag is therefore unnecessary for secrets.

**A proxy waits for its secrets.** A listener whose certificate comes from remote SDS is not marked active until the certificate is fetched, and the same holds for a cluster's client certificate (`envoy@b45fd5c1: docs/root/configuration/security/secret.rst:12-14`).

**Envoy's documentation expects a secured SDS connection.** It names a local Unix socket, or TLS with mutual TLS or AWS SigV4 (`secret.rst:16-21,34`). A bearer token over server-authenticated TLS, the first authenticator of [ADR-0006](0006-pluggable-authentication.md), is not in that list.

**Secret-serving planes have a vulnerability record.**

| Advisory | Project | Root cause |
| --- | --- | --- |
| [CVE-2021-34824](https://istio.io/latest/news/security/istio-security-2021-007/) | Istio | A shared cache was read before the authorization check, so any authorized client could read any cached TLS key |
| [GHSA-qxh6-6qr5-cmv3](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3) | kgateway | SDS listener without TLS or authentication; the node hash ignored the caller |
| [GHSA-xqhm-7xhv-6ppj](https://github.com/cilium/cilium/security/advisories/GHSA-xqhm-7xhv-6ppj) | Cilium | Resource names could collide across tenants, so one namespace overwrote another's secret |

**One networked SDS server already exists as an application, and it is single-tenant by design.** `smallstep/step-sds` (Apache-2.0) serves certificates minted by a `step-ca` provisioner. It hand-writes the SDS stream loop on go-control-plane's generated types, without go-control-plane's server or cache (`step-sds@5b41bf91: sds/service.go:98-220`). Its last release is `v0.2.1` from 2022-09-15; later commits are dependency updates.

| What step-sds does | Reference | For this library |
| --- | --- | --- |
| Mutual TLS on TCP: `tls.RequireAndVerifyClientCert`, minimum TLS 1.2 | `commands/run.go:163-166` | Learn: the reference shape for the mutual-TLS authenticator |
| Envoy reaches it with `envoy_grpc` to a cluster, for a certificate and a validation context | `examples/docker/envoy-sds/server.yaml` | Learn: the Envoy-side configuration for that path |
| Pushes a renewed certificate on the open stream before expiry | `sds/service.go:178-182` | Learn: rotation is a server push, confirmed by an ACK |
| One authorized client for the whole server, by certificate common name or fingerprint | `sds/service.go:251-290` | Differs: this library authorizes each identity for each name, and reads identity from URI SANs |
| The requested resource name becomes the certificate subject | `sds/service.go:157-165` | Differs: here the consumer decides which names an identity may read |
| Logs a rejection and continues; no limits or metrics | `sds/service.go:133-136`; `commands/run.go:126-129` | Differs: rejections are surfaced, and every limit is explicit |
| Implements unary `FetchSecrets` | `sds/service.go:223-249` | Differs: only the stream method is registered |

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Second kind on the same baseline, with secret-only rules | One integration for config and credentials; hardening is inherited; secrets leave `/config_dump` | Server holds secrets; Wasm filters cannot use it |
| B. Keep secrets inside extension configs | Nothing to build | Readable by whoever reaches the proxy admin interface |
| C. A separate SDS library or server | Isolates secret handling | Second listener, second authentication path, second set of limits; the duplication this project exists to remove |
| D. Treat secrets exactly like extension configs | Least code | Insecure test options, retry transformations and logging rules that are tolerable for configs are not tolerable for keys |

## Decision

We will take option A. Secrets use the baseline of ADR-0003 to ADR-0012 unchanged, plus these rules:

1. **Any `Secret` is accepted**: TLS certificate, validation context, session ticket keys or generic secret. The library does not interpret it.
2. **No insecure mode.** The explicitly named insecure options of [ADR-0008](0008-library-owns-listener-and-hardening.md) are refused when the secret kind is enabled. TLS and authentication are always required.
3. **Authorization asks about the kind.** The consumer's decision receives the kind together with the identity and the name, so a right to read a filter configuration never implies a right to read a secret. See [ADR-0007](0007-mandatory-authorization.md).
4. **Names are scoped by the consumer.** The library never shares a cache entry between identities, and it checks authorization before any lookup.
5. **No transformation and no retry.** There is no tag carrier for secrets. A rejection is reported to the consumer, and the library waits for new content. See [ADR-0005](0005-nack-aware-delivery.md).
6. **Payloads are never observable.** Not in logs, metric labels, audit events or error text. Events carry the identity, the name and the opaque version only.
7. **One copy in memory, nothing on disk.**
8. **Withdrawing stops distribution and closes the streams.** It cannot erase a secret a proxy already holds.
9. **Node-local workload identity and a Unix-socket listener stay out of scope.**

SDS is on the roadmap, as confirmed on 2026-12-08, and the baseline is built for both kinds from the start. The first SDS delivery supports the path that works with the first authenticator: a filter delivered by this library that references a secret on the same server, over `google_grpc` with the token file. Istio's SDS extension provider follows once the mutual-TLS authenticator exists. ECDS does not wait for SDS if the SDS experiments take longer.

## Consequences

- **Positive:** a consumer whose filter can reference SDS, such as OAuth2 or the credential injector, keeps its credentials out of the proxy's dump.
- **Positive:** the dynamic-module consumer chosen in [ADR-0001](0001-extract-a-new-library-from-cko.md) can take its secrets from the same server, on Envoy 1.40.0 or newer.
- **Positive:** an SDS consumer is a second, non-Wasm proof of the generic boundary that [ADR-0001](0001-extract-a-new-library-from-cko.md) asks for.
- **Positive:** the consumer publishes a secret the same way it publishes a filter configuration and learns nothing about streams, versions or nonces.
- **Negative:** CKO's own sensitive rule data stays inside the Wasm plugin configuration, because that filter cannot reference SDS. A dynamic-module variant of the WAF would not have this limit.
- **Negative:** generic secrets need Envoy 1.38.7, 1.39.4 or 1.40.0, because an earlier client race was fixed there ([ADR-0011](0011-test-kit-and-envoy-matrix.md)).
- **Negative:** a compromise of the server now yields key material as well as configuration, and, with the default pod token, replayable tokens too.
- **Negative:** Go cannot guarantee that memory holding a secret is wiped, so "one copy in memory" limits exposure and does not end it.
- **Negative:** revoking a secret means rotating it at its source. The server cannot make a proxy forget.
- **Negative:** a gateway listener that takes its certificate from this server does not start while the server is unreachable, so the server joins the gateway's startup path.
- **Follow-up work:** if `google_grpc` with a token file does not work inside an `SdsSecretConfig` on `istio/proxy`, then SDS waits for the mutual-TLS authenticator. This is unverified.
- **Follow-up work:** before designing the mutual-TLS authenticator, then find out which identity an Istio gateway presents to an SDS extension provider's cluster. This was not established.
- **Follow-up work:** if a consumer needs a Wasm plugin to read a secret, then check whether another route exists; only its configuration protos were searched.
- **Follow-up work:** if a filter configuration and the secret it references are published together, then test the order in which Envoy applies them.

## References

- [Use-case and attachment notes][use], section 3.
- [Envoy mechanics notes][envoy], sections 2 and 7.
- [Security notes][sec], sections 4 and 7.
- [Istio notes][istio], section 5.
- Envoy issue [#48860](https://github.com/envoyproxy/envoy/issues/48860).
- [smallstep/step-sds](https://github.com/smallstep/step-sds), read at commit `5b41bf91` (2026-11-24).
- Read on upstream `main` for this ADR: `envoy@b45fd5c1a6: source/common/secret/sds_api.cc:104-172`, `source/common/config/subscription_factory_impl.cc:78-84`; `istio@a68857f046: pilot/pkg/security/model/authentication.go:142-165`.

[use]: <../research_notes/Common ECDS server library/use_cases_and_attachment.md>
[envoy]: <../research_notes/Common ECDS server library/envoy_xds_ecds_mechanics.md>
[sec]: <../research_notes/Common ECDS server library/security_threat_model_inputs.md>
[istio]: <../research_notes/Common ECDS server library/istio_xds_practices.md>
