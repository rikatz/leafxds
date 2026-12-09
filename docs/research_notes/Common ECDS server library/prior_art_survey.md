# Prior art survey: reusable hardened ECDS / narrow xDS server libraries (state on 2026-12-08)

How to read the references in this file:

- `project@sha: path:line` is a line in a fresh upstream clone taken on 2026-12-08 under `.research-scratch/upstream/` (go-control-plane `bb8feea`, Envoy Gateway `4b0f61c`, kgateway `bb9b486`, Cilium `282a1186`, Kuma `6d104cc`, Istio `a68857f`, istio/proxy `82aba31`, Envoy `b45fd5c1`). The older local checkouts named in the brief were not used for any claim.
- For projects that were not cloned, the default branch was read through the GitHub API on 2026-12-08. The URL carries the commit that was read. Line numbers on those URLs come from that commit.
- UNVERIFIED marks a statement that I did not confirm from a primary source.
- Classification: (a) reusable library that already solves the problem, (b) reusable library that solves part of it, (c) application-internal code worth learning from, (d) not relevant.

## Is there any existing reusable library that provides a hardened ECDS (or generic single-type xDS) serving plane?

### Takeaway

No. Nothing found is class (a). The complete feature set (TLS, proxy authentication, per-resource authorization, stream limits, NACK backoff, metrics, readiness) exists in exactly one place, the `internal/xds` package of networking-incubator/coraza-kubernetes-operator, which Go forbids other modules to import. The proposed library would duplicate no published library; it would generalise that package.

### Cited Findings

#### Catalogue summary

| Project | Class | Licence | Importable? | Auth | Per-resource authz | Limits | NACK handling | Metrics | Status |
|---|---|---|---|---|---|---|---|---|---|
| envoyproxy/go-control-plane | (b) base layer | Apache-2.0 | yes, `pkg/server/v3`, `pkg/cache/v3` | none | none | none | none (never reads `error_detail`) | none | active, v0.15.0 |
| networking-incubator/coraza-kubernetes-operator `internal/xds` | (c) nearest neighbour | Apache-2.0 | no (`internal/`) | TokenReview, cached, revalidated | yes, per Engine | yes, many | exponential backoff, cap 30 s | yes, about 23 series | active, commit 2026-12-08 |
| kumahq/kuma `pkg/util/xds`, `pkg/xds/server/callbacks`, `pkg/xds/auth` | (b) in path terms, (c) in practice | Apache-2.0 | public path, but coupled to Kuma core and a forked go-control-plane | TokenReview or dataplane token | bound to Kuma Dataplane resource | `MaxConcurrentStreams` 1,000,000 | fixed sleep | yes | active, v3.0.1 |
| linkedin/diderot | (b) | BSD-2-Clause | yes, root package | none | consumer code in `ResourceLocator` | request and response rate limits, max delta response size | reports `IsNACK` only | stats handler | last commit 2026-01-16, v0.3.2 |
| JonathanO/go-envoy-xds | (b) | Apache-2.0 | yes | none (`ConfigFor` hook) | none | none | freezes stream, `ResyncAfterNack` backoff | `Metrics` interface | new, 0 stars, commit 2026-11-04 |
| solo-io/solo-kit `pkg/api/v1/control-plane` | (b) | Apache-2.0 | yes | none | none | none | none seen | none seen | commit 2026-11-09 |
| kgateway-dev/kgateway `pkg/kgateway/setup` | (c) | Apache-2.0 | public path, application wiring | TokenReview through Istio packages | role derived from ServiceAccount | `MaxRecvMsgSize` only | park and exponential retry, 1 s to 1 min | yes | active, v2.5.2 |
| envoyproxy/gateway `internal/xds` | (c) | Apache-2.0 | no (`internal/`) | mTLS, or TLS plus TokenReview | node ID must equal pod name | message size, keepalive, connection age | metric and log only | yes | active, v1.10.0 |
| cilium/cilium `pkg/envoy/xds`, `pkg/envoy/xdsnew` | (c) | Apache-2.0 | public path inside a very large module | Unix socket permissions | none | none | ACK tracking, rollback on NACK | yes | active, v1.20.5 |
| istio/istio `pkg/xds`, `pilot/pkg/xds` | (c) | Apache-2.0 | public path, no API stability, very large module | JWT or mTLS identities | namespace of identity must match proxy | request rate limiter, stream and message limits | records last error, metric | yes | active, 1.32.1 |
| spiffe/spire agent SDS | (c) | Apache-2.0 | public path, coupled to SPIRE | Unix socket peer plus workload attestation | selectors decide which SVIDs | `RateLimiter` interface | logs `error_detail` | telemetry | active, v1.16.0 |
| hashicorp/consul `agent/xds` | (c), do not copy | BUSL-1.1 | n/a | ACL token | ACL check per snapshot, rechecked | session limiter | tracks NACK per type | yes | active |
| kubewaf-io/kubewaf `internal/dataplane/ecds` | (c) as a counter-example | Apache-2.0 | no (`internal/`) | none | none (one shared snapshot) | `MaxConcurrentStreams` 1,000,000 | none | none | default branch commit 2026-08-18 |
| tetratelabs/wasmxds | (c) historical | Apache-2.0 | repository gone | none seen | none seen | none seen | none seen | none seen | 2020, upstream 404 |
| lyft/clutch chaos `xds` module | (c) historical | Apache-2.0 | part of Clutch backend | none in module | none | none | counts errors | tally counters | archived |
| projectcontour/contour `internal/xds` | (c), minor | Apache-2.0 | no (`internal/`) | TLS options, `--insecure` flag | none | none | none | grpc-prometheus | active |
| aeraki-mesh/aeraki `internal/xds` | (c), minor | Apache-2.0 | no (`internal/`) | TLS config | none | `MaxConcurrentStreams` | none | none | last commit 2025-05-12 |
| smallstep/step-sds | (c), minor | Apache-2.0 | application | mTLS client identity or fingerprint | none | none | logs `error_detail` | logs | commit 2026-11-24 |
| emissary-ingress/emissary `pkg/ambex` | (d) | Apache-2.0 | application | none (`grpc.NewServer()`) | none | update rate limit by memory | none | none | active |
| envoyproxy/java-control-plane | (b) for Java only | Apache-2.0 | yes (Java) | none seen | none seen | none seen | none seen | callbacks | active, v1.0.55 |
| jpittis/rust-control-plane | (d) | none declared | Rust crate | none seen | none seen | none seen | none seen | none seen | last commit 2022-12-29 |
| envoyproxy/xds-relay | (d) | Apache-2.0 | application | not examined | not examined | not examined | not examined | not examined | last commit 2022-03-30 |
| cetanu/sovereign | (d) | Apache-2.0 (file header) | Python application | not examined | n/a | n/a | n/a | n/a | commit 2026-01-22 |
| Higress, Kuadrant, Envoy AI Gateway, built-on-envoy, solo-io/wasm, istio-ecosystem/wasm-extensions, dynamic-modules-examples | (d) for the serving plane | Apache-2.0 | n/a | n/a | n/a | n/a | n/a | n/a | see below |

#### The base layer: envoyproxy/go-control-plane

- Its README limits the scope to two components, a generic gRPC API server and a configuration cache, and says the code base "does not attempt to be a full scale control plane". — go-control-plane@bb8feea: README.md:18-33
- The server already implements ECDS: `StreamExtensionConfigs`, `FetchExtensionConfigs`, `DeltaExtensionConfigs`. — go-control-plane@bb8feea: pkg/server/v3/server.go:222, :293, :347
- The ECDS type constant is `ExtensionConfigType = APITypePrefix + "envoy.config.core.v3.TypedExtensionConfig"`. — go-control-plane@bb8feea: pkg/resource/v3/resource.go:26
- The only extension point is the `Callbacks` interface (REST, state-of-the-world and delta callbacks). — go-control-plane@bb8feea: pkg/server/v3/server.go:66-70; pkg/server/sotw/v3/server.go:39-46
- Absence of hardening in the library: a case-insensitive search of non-test files in `pkg/server` and `pkg/cache` for `authenticat`, `authoriz`, `tls.`, `rate.Limiter`, `MaxConcurrentStreams` and `prometheus` returned one unrelated hit (`NewSnapshotWithTTLs`, pkg/cache/v3/snapshot.go:67). — go-control-plane@bb8feea, search run 2026-12-08
- The server and cache never inspect a NACK: a search for `ErrorDetail` in non-test, non-generated files under `pkg/` returned only the client (pkg/client/sotw/v3/client.go:164). — go-control-plane@bb8feea, search run 2026-12-08
- Licence Apache-2.0, 1,747 stars, pushed 2026-12-08, latest tag v0.15.0. — https://github.com/envoyproxy/go-control-plane

#### Nearest neighbour: coraza-kubernetes-operator `internal/xds` (class c)

- What it is: a Kubernetes operator ("Web Application Firewall (WAF) for Kubernetes Gateways") that delivers one `TypedExtensionConfig` per Engine to Istio gateway Envoys over ECDS, beside Istiod. Apache-2.0, 25 stars, HEAD `537838dc` dated 2026-12-08. — https://github.com/networking-incubator/coraza-kubernetes-operator ; https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/design/002-ecds-rule-distribution.md
- It builds on go-control-plane v0.15.0 and imports its ECDS service and server packages (the registration call itself was not located). — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/go.mod#L7 ; https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/server.go#L33-L36
- The package lives under `internal/`, so no other Go module can import it. File list read from the tree: `auth.go`, `auth_limiter.go`, `authorize.go`, `ca.go`, `certexpiry.go`, `delivery.go`, `deps.go`, `limits.go`, `listener.go`, `metrics.go`, `readyz.go`, `server.go`, `store.go`. — https://github.com/networking-incubator/coraza-kubernetes-operator/tree/537838dc/internal/xds
- Authentication: `Authenticator` validates the proxy's ServiceAccount token with TokenReview, caches successes, and `StreamRegistry.revalidateAll` rechecks live streams. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/auth.go#L83-L126 and #L385-L519
- Per-resource authorization: `AuthzIndex.Authorize(resourceName, id)` with a staleness bound and revocation. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/authorize.go#L96-L128 and #L380
- Limits: a `Limits` struct with `MaxStreams`, `MaxStreamsPerIdentity`, `MaxConnectionsPerSource`, `MaxPendingWatches`, `MaxMessageBytes`, `StreamMaxLifetime`, `TokenReviewRevalidate`, `AuthFailureRate` and others; a per-source failed-authentication limiter. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/limits.go#L123-L141 ; https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/auth_limiter.go#L70-L129
- NACK handling: exponential backoff capped at `nackRetryMaxDelay = 30 * time.Second`, with no attempt bound; a per-proxy record of what was sent, acknowledged and rejected. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/server.go#L49-L53 and #L997-L1006 ; https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/delivery.go#L113-L163
- Metrics: `coraza_xds_streams_active`, `coraza_xds_nacks_total`, `coraza_xds_auth_failures_total`, `coraza_xds_stream_limit_rejections_total`, `coraza_xds_serving_cert_not_after_seconds` and others. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/metrics.go#L65-L162
- Readiness: `PublicationReadiness` gates readiness on reconstruction of accepted records. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/readyz.go#L61-L165
- Transport: one TLS listener serves ECDS and the Wasm asset; certificates are watched and reloaded. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/listener.go#L114-L153 and #L815-L860
- Scope limits stated by its own design document: streaming state-of-the-world ECDS only, one explicit resource per stream, no wildcard, no delta ECDS, no ADS. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/design/002-ecds-rule-distribution.md
- The package is tied to the operator's own API types (`wafv1alpha1.Engine` appears in `authorize.go` and `readyz.go`). — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/authorize.go#L161 ; https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/readyz.go#L98

#### Kuma (class b by path, c in practice)

- Module path `github.com/kumahq/kuma/v3`; the packages are under `pkg/`, not `internal/`, and pkg.go.dev serves them (HTTP 200 on 2026-12-08). — kuma@6d104cc: go.mod:1 ; https://pkg.go.dev/github.com/kumahq/kuma/v3/pkg/util/xds
- Kuma replaces go-control-plane with its own fork: `github.com/envoyproxy/go-control-plane => github.com/kumahq/go-control-plane v0.14.0-kong-1` (and the `envoy`, `contrib`, `ratelimit` modules). — kuma@6d104cc: go.mod:299-302
- NACK backoff is a fixed `time.Sleep(n.backoff)` in the response callback when the request carries an error. — kuma@6d104cc: pkg/xds/server/callbacks/nack_backoff.go:19-46 ; the setting is `kuma_xds_server_nack_backoff` — kuma@6d104cc: pkg/config/xds/config.go:29
- Stats callbacks give `<ds>_responses_sent`, `_responses_sent_bytes`, `_requests_received`, `_streams_active`, `_client_versions`, `_stream_likely_window_depletion_total`. — kuma@6d104cc: pkg/util/xds/stats_callbacks.go:105-169
- This file imports Kuma core packages (`pkg/core`, `pkg/kds/util`, `pkg/metrics`). — kuma@6d104cc: pkg/util/xds/stats_callbacks.go (import block)
- Authentication is an interface bound to Kuma's resource model: `Authenticate(ctx, resource model.Resource, credential Credential) (Binding, error)`. — kuma@6d104cc: pkg/xds/auth/interfaces.go:11-15 ; the callbacks take a Kuma `ReadOnlyResourceManager` — kuma@6d104cc: pkg/xds/auth/callbacks.go:47, :132, :200
- The Kubernetes authenticator uses TokenReview. — kuma@6d104cc: pkg/xds/auth/k8s/authenticator.go:37-90
- Reusable shapes: a callbacks chain and adapters (`CallbacksChain`, `AdaptCallbacks`, `AdaptDeltaCallbacks`) and a `SingleTypeSnapshot` for servers that serve one type. — kuma@6d104cc: pkg/util/xds/v3/callbacks_chain.go:12 ; pkg/util/xds/v3/callbacks.go:24, :56 ; pkg/util/xds/v3/single_type_snapshot.go:15-30
- Wiring order of the chain (stats, auth, lifecycle, sync tracker, status tracker, NACK backoff). — kuma@6d104cc: pkg/xds/server/v3/components.go:30-62
- gRPC server: `grpcMaxConcurrentStreams = 1000000`, TLS with configurable minimum version. — kuma@6d104cc: pkg/dp-server/server/server.go:34, :71, :155-156
- Apache-2.0, 4,024 stars, latest release v3.0.1 (2026-10-30). — https://github.com/kumahq/kuma

#### linkedin/diderot (class b)

- "A fast and flexible implementation of the xDS protocol"; BSD-2-Clause; 23 stars; latest tag v0.3.2; last commit `2f8065ae` on 2026-01-16. — https://github.com/linkedin/diderot
- It is its own protocol implementation (`ADSServer`), ADS only, both state-of-the-world and delta; it depends on go-control-plane v0.13.4 for the protos. — https://github.com/linkedin/diderot/blob/2f8065ae/server.go#L26-L44 and #L220-L254 ; https://github.com/linkedin/diderot/blob/2f8065ae/go.mod
- Limits offered: `WithRequestRateLimit`, `WithGlobalResponseRateLimit`, `WithGranularResponseRateLimit`, `WithMaxDeltaResponseSize`. — https://github.com/linkedin/diderot/blob/2f8065ae/server.go#L84-L127
- Metrics: `WithServerStatsHandler`; the `RequestReceived` event carries `IsNACK`. — https://github.com/linkedin/diderot/blob/2f8065ae/server.go#L115 ; https://github.com/linkedin/diderot/blob/2f8065ae/stats/server/server_stats.go#L22-L30
- NACK: logged and reported, no retry policy. — https://github.com/linkedin/diderot/blob/2f8065ae/server.go#L411-L425
- No authentication or TLS; the documentation tells users to write their own gRPC stream interceptor. The consumer interface is `ResourceLocator.Subscribe(streamCtx, typeURL, resourceName, handler)`, which is a natural place for per-resource authorization. — https://github.com/linkedin/diderot/blob/2f8065ae/server.go#L444-L475

#### Other libraries (class b, weaker)

- JonathanO/go-envoy-xds: "Envoy xDS control plane library for Go: SotW and delta ADS, in make-before-break order"; Apache-2.0; 0 stars; commit `19a7460a` on 2026-11-04. A NACK freezes the stream; `ResyncAfterNack` waits `initial`, doubles up to `maxWait`. It has a `Metrics` interface and a `ConfigFor(ctx, node)` hook. Its README and usage guide do not mention authentication, TLS or ECDS (search of `docs/USAGE.md` for those words, 2026-12-08). — https://github.com/JonathanO/go-envoy-xds/blob/19a7460a/README.md ; https://github.com/JonathanO/go-envoy-xds/blob/19a7460a/docs/USAGE.md ; https://github.com/JonathanO/go-envoy-xds/blob/19a7460a/api.go#L121-L148
- solo-io/solo-kit has a generic xDS server and cache for arbitrary resource types, derived from go-control-plane (file header "Copyright 2018 Envoyproxy Authors"), with a `Callbacks` interface and nothing else. Apache-2.0, commit `6a940404` on 2026-11-09. — https://github.com/solo-io/solo-kit/blob/6a940404/pkg/api/v1/control-plane/server/generic_server.go#L1 and #L52-L95
- solo-io/go-control-plane: the GitHub API returns 404 (2026-12-08). — https://api.github.com/repos/solo-io/go-control-plane
- solo-io/gloo: Apache-2.0, description identical to kgateway's; a code search for `ConfigDiscovery` in the repository returned nothing. — https://github.com/solo-io/gloo
- envoyproxy/java-control-plane: Apache-2.0, tag v1.0.55, commit 2026-12-08. `V3DiscoveryServer` implements the ECDS service base class; the server module has `DiscoveryServerCallbacks` and no file whose name suggests authentication or limits. — https://github.com/envoyproxy/java-control-plane/tree/16af3a6d/server/src/main/java
- jpittis/rust-control-plane: "Envoy xDS library for writing dynamic control-planes", has an `extensionconfig.rs` service, no licence, last commit 2022-12-29. — https://github.com/jpittis/rust-control-plane
- envoyproxy/xds-relay: "Caching, aggregation, and relaying for xDS compliant clients and origin servers"; Apache-2.0; last commit `0611383b` on 2022-03-30. It is a relay application. — https://github.com/envoyproxy/xds-relay
- cetanu/sovereign: Python "JSON control-plane" with templates per resource type, including `extension_configs`. — https://github.com/cetanu/sovereign/blob/f58745b6/README.md
- allegro/envoy-control (Kotlin): archived. junction-labs/ezbake (Rust): archived. — https://github.com/allegro/envoy-control ; https://github.com/junction-labs/ezbake

#### Application-internal xDS servers (class c)

Envoy Gateway (main `4b0f61c`, release v1.10.0):

- The xDS server is under `internal/` and registers ADS, SDS, CDS, EDS, LDS, RDS and RTDS. ECDS is not registered. — gateway@4b0f61c: internal/xds/runner/runner.go:247-248, :291-297
- A search of `internal/` and `api/` (non-test Go) for `ExtensionConfigDiscovery`, `ExtensionConfigType` and `ConfigDiscovery:` returned nothing: Envoy Gateway does not use ECDS. — gateway@4b0f61c, search run 2026-12-08
- Default mode is mutual TLS (`tls.RequireAndVerifyClientCert`). — gateway@4b0f61c: internal/crypto/cert_load.go:38-39, :51
- In gateway-namespace mode it uses server TLS plus a ServiceAccount token interceptor. — gateway@4b0f61c: internal/xds/runner/runner.go:226-242
- The interceptor validates the token on the first message with TokenReview and requires the pod name in the token to equal the xDS node ID. — gateway@4b0f61c: internal/xds/server/kubejwt/jwtinterceptor.go:47-94 ; internal/xds/server/kubejwt/tokenreview.go:37-70
- Limits: `MaxRecvMsgSize`, keepalive enforcement, randomised `MaxConnectionAge`. — gateway@4b0f61c: internal/xds/runner/runner.go:130, :165-167, :209-211
- NACK: a counter `xds_nack_total` and a log line; no retry policy. — gateway@4b0f61c: internal/xds/cache/metrics.go:27-28 ; internal/xds/cache/snapshotcache.go:256-263, :379-386
- A second, narrow xDS server exists beside the main one: the rate limit runner serves ADS with TLS and empty callbacks. — gateway@4b0f61c: internal/globalratelimit/runner/runner.go:103-108
- Wasm modules reach proxies over HTTP(S) from the controller on port 18002, at a salted "unguessable" path, not over xDS. — gateway@4b0f61c: internal/wasm/httpserver.go:26, :35, :62, :175-229, :234
- Extension delivery is through its own API: `EnvoyExtensionPolicy` with `wasm`, `extProc`, `lua`, `dynamicModule`. — gateway@4b0f61c: api/v1alpha1/envoyextensionypolicy_types.go:82, :89, :96, :107 ; `EnvoyPatchPolicy` — gateway@4b0f61c: api/v1alpha1/envoypatchpolicy_types.go:43
- The extension server protocol is a set of translation hooks (`PostRouteModify`, `PostHTTPListenerModify`, `PostClusterModify`, `PostTranslateModify`, and others), not an xDS server. — gateway@4b0f61c: proto/extension/service.proto:22-67

kgateway (main `bb9b486`, release v2.5.2):

- Services registered: EDS, CDS, RDS, LDS, ADS. ECDS is not registered. — kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:347-351
- Authentication is a gRPC stream interceptor that uses Istio's `security.Authenticator` and `tokenreview` packages, with audience `kgateway`. — kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:372-389 ; pkg/kgateway/setup/authn.go:10-11, :23
- Authorization: the proxy's role is derived from the authenticated pod namespace and ServiceAccount, not from node metadata. — kgateway@bb9b486: pkg/krtcollections/uniqueclients.go:170-171, :263-270
- TLS: minimum TLS 1.2, certificate from a watcher. `MaxRecvMsgSize` is `math.MaxInt32`. — kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:371, :404-407
- NACK: a cache wrapper parks a watch whose NACKed version is still current and re-sends after `nackRetryBase = time.Second`, doubling to `nackRetryMax = time.Minute`. The comment states the reason: without it "both sides spin (thousands of responses per second per type)". — kgateway@bb9b486: pkg/kgateway/setup/cache_watch_policy.go:39-52, :133-141
- Metrics: `auth_rq_total`, `auth_rq_success_total`, `auth_rq_failure_total`, `rejects_total`, `rejects_active`, `nack_resends_suppressed_total`. — kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:48-65 ; pkg/kgateway/setup/envoy_error.go:29-41 ; pkg/kgateway/setup/cache_watch_policy.go:26-34
- The `agentgatewaysyncer` directory present in older checkouts no longer exists on main. — kgateway@bb9b486: `ls pkg/kgateway/agentgatewaysyncer` fails

Cilium (main `282a1186`, release v1.20.5):

- `pkg/envoy/xds` is Cilium's own protocol implementation. — cilium@282a1186: pkg/envoy/xds/doc.go:4-8
- It tracks ACK and NACK per node and completes or fails pending operations. — cilium@282a1186: pkg/envoy/xds/ack.go:540, :668 ; pkg/envoy/xds/server.go:444, :897
- A second implementation, `pkg/envoy/xdsnew`, layers the same guarantees on go-control-plane's SnapshotCache: "retains sparse rollback state for caller failures and Envoy NACKs". — cilium@282a1186: pkg/envoy/xdsnew/design.md:1-20 ; pkg/envoy/grpcnew.go:34-42 ; pkg/envoy/xdsnew/callbacks/completion_callbacks.go:699, :837-853 ; pkg/envoy/xdsnew/callbacks/nack.go:105
- The agent picks one of the two servers at start. — cilium@282a1186: pkg/envoy/cell.go:134, :146
- Transport security is a Unix domain socket with mode 0660 and the proxy's group; there is no gRPC credential. — cilium@282a1186: pkg/envoy/xds_server_ads.go:161-179 ; pkg/envoy/grpcnew.go:41

Istio (master `a68857f`, release 1.32.1):

- `pkg/xds` is a small shared stream layer (`ConnectionContext`, `Stream`, `Receive`, `ShouldRespond`, `Send`). — istio@a68857f: pkg/xds/server.go:222, :235, :296, :353, :464
- It is imported by ten files in five directories inside Istio (pilot/pkg/xds, pilot/pkg/model, security/pkg/nodeagent/sds, pkg/istio-agent, pilot/pkg/bootstrap). — istio@a68857f, search run 2026-12-08
- NACK: it logs, stores `LastError` and increments a reject metric. — istio@a68857f: pkg/xds/server.go:359-370 ; pkg/xds/monitoring.go:95
- Authentication and authorization are in pilot, not in the shared layer: the identity's namespace must match the proxy's. — istio@a68857f: pilot/pkg/xds/auth.go:35, :43, :76-82 ; pilot/pkg/features/security.go:36, :39
- Limit: a request rate limiter. — istio@a68857f: pilot/pkg/xds/discovery.go:110-111, :179, :646
- Istio serves ECDS over ADS; no file in the repository calls `RegisterExtensionConfigDiscoveryServiceServer`. — istio@a68857f, search run 2026-12-08 ; pilot/pkg/xds/ecds.go:78
- Extension filters reference ECDS through `ConfigDiscovery`. — istio@a68857f: pilot/pkg/networking/core/extension/extensionfilter.go:92, :114-115
- The agent intercepts ECDS to replace remote extension sources with local files, and its code assumes Istiod is the ECDS server: "This needs update to support per resource versioning, in case istiod changes its behavior, or a different ECDS server is used." — istio@a68857f: pkg/istio-agent/xds_proxy.go:103-112, :464, :517
- A `TrafficExtension` API was added. — istio@a68857f: releasenotes/notes/trafficextension.yaml:6

Single-purpose xDS servers that live beside another control plane:

- SPIRE agent serves SDS directly to Envoy. It is a hand-written handler that imports only go-control-plane protos, not `pkg/server`. — https://github.com/spiffe/spire/blob/7b3b507a/pkg/agent/endpoints/sdsv3/handler.go#L15-L18 and #L96-L102
- SPIRE authenticates by Unix socket peer credentials (`peertracker.NewCredentials()`) and workload attestation; `DeltaSecrets` exists as a method and the stream handler logs `ErrorDetail`. — https://github.com/spiffe/spire/blob/7b3b507a/pkg/agent/endpoints/endpoints.go#L125-L136 ; https://github.com/spiffe/spire/blob/7b3b507a/pkg/agent/endpoints/sdsv3/handler.go#L41-L49, #L151-L154, #L256
- smallstep/step-sds: an SDS server whose `validateRequest` checks the TLS peer against an authorized identity or fingerprint. Apache-2.0. — https://github.com/smallstep/step-sds/blob/5b41bf91/sds/service.go#L57-L75 and #L251-L262
- aeraki: an RDS-only server beside Istio, go-control-plane based, TLS credentials and `MaxConcurrentStreams`. Apache-2.0, last commit 2025-05-12. — https://github.com/aeraki-mesh/aeraki/blob/56e4de0f/internal/xds/server.go#L25-L76
- Consul `agent/xds`: own delta implementation, ACL token authentication, ACL recheck on every request and response, session limiter. Source files carry `SPDX-License-Identifier: BUSL-1.1`. — https://github.com/hashicorp/consul/blob/f0d9b47d/agent/xds/server.go#L1-L2, #L311-L338 ; https://github.com/hashicorp/consul/blob/f0d9b47d/agent/xds/delta.go#L203-L215, #L348, #L776-L784
- Contour: go-control-plane server, gRPC metrics by grpc-prometheus, TLS options and an `--insecure` flag. — https://github.com/projectcontour/contour/blob/86bd3ae1/internal/xds/server.go#L24-L45 ; https://github.com/projectcontour/contour/blob/86bd3ae1/cmd/contour/serve.go#L160, #L915-L926
- Emissary `ambex`: go-control-plane based ADS started with a bare `grpc.NewServer()`. — https://github.com/emissary-ingress/emissary/blob/1d2efd69/pkg/ambex/main.go#L214-L217
- Vault and cert-manager: I found no xDS server in either and did not search their repositories. UNVERIFIED.
- openservicemesh/osm: archived (pushed 2023-07-11). Its xDS authentication was not read. UNVERIFIED. — https://github.com/openservicemesh/osm

#### Every non-fork project found that serves ECDS

Searches run on 2026-12-08 with GitHub code search: `RegisterExtensionConfigDiscoveryServiceServer` (all languages and Go), `"StreamExtensionConfigs(stream"` (Go), `'resource.ExtensionConfigType' NewSnapshot` (Go), `'resource.ExtensionConfigType' NewLinearCache` (Go, no results), `ExtensionConfigDiscoveryService` (Rust, TypeScript), `ExtensionConfigDiscoveryServiceImplBase` (Java, Kotlin, Scala), `ExtensionConfigDiscoveryServiceServicer` (Python), `stream_extension_configs` (Rust). Generated stubs and vendored copies are left out.

| Project | What it uses ECDS for | Notes |
|---|---|---|
| envoyproxy/go-control-plane | library implementation | see above |
| networking-incubator/coraza-kubernetes-operator | WAF rules for a Wasm filter, beside Istio | hardened, `internal/` |
| kubewaf-io/kubewaf | Wasm WAF filter configs for Envoy Gateway, Istio, Cilium | not hardened, `internal/` |
| tetratelabs/wasmxds (copy at isgasho/wasmxds) | Wasm extension configs from a `WasmExtension` CRD | 2020, go-control-plane v0.9.7, upstream repository 404 |
| lyft/clutch | fault injection configs (ECDS) and runtime (RTDS) for chaos experiments | archived |
| apache/dubbo-go-pixiu, dubbo-go-pixiu/pixiu-admin, dubbo-go-pixiu-samples | registers every xDS service including ECDS for the Pixiu gateway | not an Envoy add-on |
| istio/proxy | test driver only | istio_proxy@82aba31: test/envoye2e/driver/xds.go:60 ; test/envoye2e/driver/extensionserver.go:48 |
| snowp/ecds-fault-poc | proof of concept, 2020, no licence | not read |
| wtzhang23/xds-backend | `internal/filexds/filexds.go` registers ECDS; the project bridges external EDS servers into Envoy Gateway | purpose of that file UNVERIFIED |
| pjjwpc/envoyadmin, fristonio/xds, feature-id/envoy-control-plane, protoconf/protoconf-xds, grpc/test-infra | general control planes or test servers that include the ECDS type | not read; UNVERIFIED beyond the search hit |
| envoyproxy/java-control-plane | library implementation (Java) | see above |
| jpittis/rust-control-plane | library implementation (Rust) | dormant, no licence |

- kubewaf's ECDS server: plaintext `grpc.NewServer` with keepalive and `grpcMaxConcurrentStreams = 1000000`; `serverv3.NewServer(ctx, c, nil)` with no callbacks; a `constHasher` so "every Envoy shares one snapshot"; no credentials option. Apache-2.0, 19 stars, default-branch HEAD `6d4cabc1` (2026-08-18). — https://github.com/kubewaf-io/kubewaf/blob/6d4cabc1/internal/dataplane/ecds/server.go
- wasmxds README: "an implementation of Extension Configuration Discovery Service (ECDS) as a Kubernetes operator". The module path is `github.com/tetratelabs/wasmxds`; that repository returns 404. — https://github.com/isgasho/wasmxds/blob/HEAD/README.md ; https://api.github.com/repos/tetratelabs/wasmxds
- Clutch registers RTDS and ECDS servers built on go-control-plane and counts stream errors with tally. — https://github.com/lyft/clutch/blob/b0bb7a16/backend/module/chaos/experimentation/xds/xds.go#L140-L149, #L170 ; https://github.com/lyft/clutch/blob/b0bb7a16/backend/module/chaos/experimentation/xds/ecds_server.go#L24-L38
- Pixiu registers ECDS with the other services. — https://github.com/apache/dubbo-go-pixiu/blob/8b9ce25c/admin/core/xds.go#L68-L75

#### Wasm and extension distribution projects (class d for the serving plane)

- built-on-envoy (tetratelabs/built-on-envoy, Apache-2.0, HEAD `97761dbb`, 2026-12-08) is "a community-driven marketplace for Envoy Proxy extensions" plus the `boe` CLI. — https://github.com/tetratelabs/built-on-envoy/blob/97761dbb/README.md
- It has no xDS server: the root `go.mod` requires only `go-control-plane/envoy` (the protos). — https://github.com/tetratelabs/built-on-envoy/blob/97761dbb/go.mod#L7
- ECDS appears in two places. The manifest schema lets a native HTTP filter entry carry `config_discovery` ("ECDS config source for dynamic filter configuration"). The `mcp-openapi` extension writes an ECDS resource file to a path (`writeECDSConfig(path, tools)`), which is filesystem ECDS, not a gRPC server. — https://github.com/tetratelabs/built-on-envoy/blob/97761dbb/extensions/manifest.schema.json#L279-L315 ; https://github.com/tetratelabs/built-on-envoy/blob/97761dbb/extensions/composer/mcp-openapi/ecds.go
- Higress (higress-group/higress, Apache-2.0, HEAD `fb29bf5e`, 2026-12-03) delivers a filter config over ECDS through its own Istio-based control plane: `config_source: ads` plus an `EXTENSION_CONFIG` patch. — https://github.com/higress-group/higress/blob/fb29bf5e/pkg/ingress/kube/configmap/mcp_server.go#L127-L139, #L228-L232, #L495
- Kuadrant operator (Apache-2.0, HEAD `e014132a`, 2026-12-08) does not serve ECDS. It serves the Wasm binary itself over HTTP (h2c) at `GET /plugin.wasm` and injects the filter with an Istio `EnvoyFilter` or an Envoy Gateway `EnvoyExtensionPolicy`. — https://github.com/Kuadrant/kuadrant-operator/blob/e014132a/internal/controller/wasm_server.go#L45-L85 ; https://github.com/Kuadrant/kuadrant-operator/blob/e014132a/internal/controller/istio_extension_reconciler.go#L43, #L119 ; https://github.com/Kuadrant/kuadrant-operator/blob/e014132a/internal/controller/envoy_gateway_extension_reconciler.go#L45, #L113
- A code search for `ConfigDiscovery` in Kuadrant/kuadrant-operator returned nothing. — GitHub code search, 2026-12-08
- Envoy AI Gateway: the GitHub API resolves `envoyproxy/ai-gateway` to `theagentrouter/agent-router` ("Manages Unified Access to Generative AI Services built on Envoy Gateway", Apache-2.0, repository id 875880554, created 2024-10-21). A code search for `ConfigDiscovery` in it returned nothing. — https://api.github.com/repos/envoyproxy/ai-gateway (read 2026-12-08)
- solo-io/wasme now resolves to solo-io/wasm; its last commit is 2022-08-23. — https://github.com/solo-io/wasm
- istio-ecosystem/wasm-extensions: C++ extensions, last commit 2025-04-01. — https://github.com/istio-ecosystem/wasm-extensions
- envoyproxy/dynamic-modules-examples: Rust examples, last commit 2026-03-09. — https://github.com/envoyproxy/dynamic-modules-examples

#### Searches that returned nothing relevant (evidence for absence)

- GitHub repository search, 2026-12-08: `"extension config discovery" in:name,description,readme` (relevant hits: coraza-kubernetes-operator and one 2021 demo); `ecds in:name,description` (only ECDSA projects); `xds sdk in:name,description` (nothing relevant); `"xds server" library in:description` (no results); `xds "control plane" toolkit in:description` (no results); `xds framework in:name,description` (nothing relevant); `xds control plane library in:description` (jpittis/rust-control-plane, JonathanO/go-envoy-xds, JonathanO/java-envoy-xds); `envoy control plane library in:description` (the same plus one Swift project from 2020); `envoy xds server rust in:description` (no results); `topic:xds` sorted by stars (examples and small control planes, no hardened serving library).
- Standards and proposals:
  - cncf/xds holds three proposals: TP1 "xds-transport-next" (`xdstp://`), TP2 "dynamically generated cacheable xDS resources", TP3 "xDS error propagation". Last commit 2026-02-02. — https://github.com/cncf/xds/tree/dba9d589/proposals
  - Envoy's bootstrap fields for resolving `xdstp://` authorities to config sources, `config_sources` and `default_config_source`, are marked `[#not-implemented-hide:]`. — envoy@b45fd5c1: api/envoy/config/bootstrap/v3/bootstrap.proto:362-379
  - `ConfigSource.authorities` exists. — envoy@b45fd5c1: api/envoy/config/core/v3/config_source.proto:224-228
  - The delegation mechanism that works today is per extension: `ExtensionConfigSource` carries its own `config_source`, an optional `default_config`, and a required list of permitted `type_urls`. — envoy@b45fd5c1: api/envoy/config/core/v3/config_source.proto:274-303
  - The ECDS service definition. — envoy@b45fd5c1: api/envoy/service/extension/v3/config_discovery.proto:44-56
  - Bootstrap dynamic modules can subscribe to ECDS (merged 2026-11-21). — envoy@b45fd5c1: docs/root/configuration/overview/extension.rst:41-48 ; https://github.com/envoyproxy/envoy/pull/49225
  - An open Envoy bug matters for any NACK design: "ECDS: rejected filter config is committed to the subscription cache and never rolled back, freezing all subsequent LDS updates" (opened 2026-10-27; fix PR #49096 open). — https://github.com/envoyproxy/envoy/issues/48760
  - Issue searches that returned nothing: `external ECDS server` and `third-party xDS server delegate` in istio/istio; `extension config discovery` and `external xDS server` in envoyproxy/gateway; `xDS extension` in kubernetes-sigs/gateway-api; `xdstp federation` in envoyproxy/envoy. In cncf/xds, `federation` matched only the TP1 and TP2 pull requests. — GitHub issue search, 2026-12-08

### Inferences

- The combination the proposal describes exists once, in coraza-kubernetes-operator's `internal/xds`. A library would be an extraction and generalisation of that package (its Engine-specific types removed), not a duplicate of something published.
- Kuma is the only project that publishes auth, stats and NACK callbacks in a non-internal path, but a consumer would pull in Kuma's core packages and would have to repeat Kuma's `replace` of go-control-plane, because Go ignores `replace` directives of dependencies. That makes it a design reference, not a dependency.
- Diderot is the closest true library for limits and stats. It is a different protocol implementation (not go-control-plane), ADS only, and leaves authentication to the user, so adopting it would mean changing the base layer the plan already chose.
- Every extension-distribution project examined (Kuadrant, Higress, Envoy Gateway, built-on-envoy) avoids a second xDS server by pushing configuration through the host control plane's own API or a file. Operators that must deliver large or secret configuration without that path (coraza-kubernetes-operator, kubewaf, wasmxds, Clutch) each wrote their own ECDS server.
- kubewaf shows what an operator ships when no library exists: plaintext, no authentication, one snapshot for all proxies.
- No standard for federating part of the xDS configuration to a third-party server is implemented in Envoy's bootstrap; per-filter `config_source` is the mechanism the library's consumers depend on.

### Gaps

- GitHub code search covers indexed default branches only and excludes forks, so private or unindexed ECDS servers cannot be ruled out.
- GitLab, Bitbucket and vendor-internal code were not searched.
- The number of external importers of Kuma's and Diderot's packages could not be read from pkg.go.dev.
- Several small ECDS-serving repositories (snowp/ecds-fault-poc, pjjwpc/envoyadmin, fristonio/xds, feature-id/envoy-control-plane, protoconf/protoconf-xds, wtzhang23/xds-backend `filexds`) were found by search but not read.
- Vault, cert-manager and OSM were not examined in code.
- Why `envoyproxy/ai-gateway` now resolves to another organisation was not investigated.
- The content of cncf/xds TP3 was not read; only its title is recorded.

## Which projects independently re-implemented the same pieces (auth, NACK backoff, metrics, limits) on top of go-control-plane?

### Takeaway

At least seven projects built on go-control-plane wrote their own authentication, NACK handling, metrics or limits, and four more did the same on their own protocol implementations. NACK backoff alone has five independent implementations with different delays.

### Cited Findings

Proxy authentication:

- Envoy Gateway: TokenReview interceptor, pod name must equal node ID; mutual TLS otherwise. — gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:37-70 ; internal/crypto/cert_load.go:38-39
- kgateway: TokenReview through Istio's packages, audience `kgateway`. — kgateway@bb9b486: pkg/kgateway/setup/authn.go:10-11, :23 ; pkg/kgateway/setup/controlplane.go:372-389
- Kuma: authentication callbacks with a TokenReview authenticator. — kuma@6d104cc: pkg/xds/auth/callbacks.go:47-132 ; pkg/xds/auth/k8s/authenticator.go:37-90
- coraza-kubernetes-operator: TokenReview with cache and revalidation. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/auth.go#L83-L126
- Not on go-control-plane's server: Istio (pilot/pkg/xds/auth.go:35-82 at istio@a68857f), Consul ACL tokens, SPIRE peer attestation, step-sds client certificates (references above).

Authorization of what a proxy may receive:

- Envoy Gateway ties the token's pod name to the node ID. — gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:65-70
- kgateway derives the role from the authenticated ServiceAccount. — kgateway@bb9b486: pkg/krtcollections/uniqueclients.go:170-171
- coraza-kubernetes-operator authorizes each requested resource name. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/authorize.go#L380
- Istio checks the identity's namespace. — istio@a68857f: pilot/pkg/xds/auth.go:76-82

NACK detection and retry:

| Project | Behaviour | Reference |
|---|---|---|
| Kuma | fixed sleep before the next response | kuma@6d104cc: pkg/xds/server/callbacks/nack_backoff.go:33-46 |
| kgateway | park the watch, retry after 1 s doubling to 1 min | kgateway@bb9b486: pkg/kgateway/setup/cache_watch_policy.go:39-52, :133-141 |
| coraza-kubernetes-operator | exponential, capped at 30 s, never gives up | https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/server.go#L49-L53 |
| Cilium (`xdsnew`) | roll the cache back to the accepted state | cilium@282a1186: pkg/envoy/xdsnew/design.md:1-20 |
| JonathanO/go-envoy-xds | freeze the stream, resync after 1 min doubling to 30 min (example values) | https://github.com/JonathanO/go-envoy-xds/blob/19a7460a/docs/USAGE.md |
| Envoy Gateway | counter and log only | gateway@4b0f61c: internal/xds/cache/snapshotcache.go:256-263 |
| Clutch | counter only | https://github.com/lyft/clutch/blob/b0bb7a16/backend/module/chaos/experimentation/xds/xds.go#L170 |

Metrics:

- Kuma stats callbacks. — kuma@6d104cc: pkg/util/xds/stats_callbacks.go:105-169
- Envoy Gateway `xds_nack_total`, snapshot and stream metrics. — gateway@4b0f61c: internal/xds/cache/metrics.go:11-35
- kgateway auth and reject metrics. — kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:48-65 ; pkg/kgateway/setup/envoy_error.go:29-41
- Cilium ACK and NACK counters. — cilium@282a1186: pkg/envoy/xds/ack.go:668 ; pkg/envoy/xdsnew/callbacks/nack.go:105
- Contour gRPC metrics. — https://github.com/projectcontour/contour/blob/86bd3ae1/internal/xds/server.go#L24-L45
- coraza-kubernetes-operator. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/metrics.go#L65-L162

Limits:

- Envoy Gateway: message size, keepalive, connection age. — gateway@4b0f61c: internal/xds/runner/runner.go:130, :209-211
- Kuma and kubewaf both set `MaxConcurrentStreams` to 1,000,000. — kuma@6d104cc: pkg/dp-server/server/server.go:34, :71 ; https://github.com/kubewaf-io/kubewaf/blob/6d4cabc1/internal/dataplane/ecds/server.go
- kgateway sets `MaxRecvMsgSize` to `math.MaxInt32`. — kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:371
- coraza-kubernetes-operator has per-identity, per-source and global stream limits. — https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/limits.go#L123-L141
- Not on go-control-plane: Istio request rate limiter, Consul session limiter, Diderot rate limits (references above).

Callback chaining, written three times: Kuma `CallbacksChain`, Cilium `ChainedCallbacks`, kgateway `chainCallbacks`. — kuma@6d104cc: pkg/util/xds/v3/callbacks_chain.go:12 ; cilium@282a1186: pkg/envoy/grpcnew.go:98-99 ; kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:322

### Inferences

- The problem is real and recurring: the same four pieces were rebuilt by Envoy Gateway, kgateway, Kuma, Cilium, Contour, Clutch and coraza-kubernetes-operator on go-control-plane, each inside its own application.
- The implementations disagree on policy (sleep, park, roll back, freeze), so a library should make NACK policy configurable and not hard-code one answer.
- Authentication converges on the same recipe in four projects: ServiceAccount token, TokenReview, then bind the token's identity to what the proxy may request. This is the part most worth standardising.
- Limits are the weakest area in existing code: two projects effectively disable the stream limit and one disables the message size limit.

### Gaps

- I did not measure how much code each project spends on these pieces.
- Gloo's and Emissary's older forks of go-control-plane were not compared with upstream.

## Has anyone proposed adding these pieces to go-control-plane itself, and what was the response?

### Takeaway

Only NACK handling was ever proposed, four times since 2018, and it was never merged: issues were closed by the stale bot and maintainers were reluctant to change behaviour. A pull request for NACK recovery in delta xDS has been open since 2026-12-05. I found no proposal for authentication, authorization, TLS, stream limits or server metrics.

### Cited Findings

- #46 "Avoid repeated push of rejected configuration" (opened 2018-02-28, closed by the stale bot 2021-04-13). A contributor wrote in 2020: "there is no way to plug in server side rate limiter ATM". — https://github.com/envoyproxy/go-control-plane/issues/46
- #582 "Should error_detail be used to detect NACK?" (2022-08-19) got no maintainer answer and was closed as stale. — https://github.com/envoyproxy/go-control-plane/issues/582
- PR #794 "Provide callback to decide if nack should be retried" (2023-10-11) proposed `OnStreamResponseNacked` callbacks. A contributor replied "I'm not sure about this in principle... isn't the right approach to actually remove the invalid configuration from the cache?" It was closed as stale on 2023-11-16. — https://github.com/envoyproxy/go-control-plane/pull/794
- #962 "Resource is constantly re-sent if NACKed" (2024-07-01, from gRPC-Go's use of the server) was closed as not planned. An xDS API reviewer said re-sending a NACKed resource is not useful but "it's useful for the xDS server to have a mechanism for reporting when clients NACK". A maintainer answered that some NACKs succeed on retry and "this change of behavior can be impactful for users". — https://github.com/envoyproxy/go-control-plane/issues/962
- PR #1605 "cache: support TTLs and NACK recovery for delta xDS" is open (2026-12-05) and depends on #1598 and #1596. — https://github.com/envoyproxy/go-control-plane/pull/1605
- #1471 "Extend snapshot cache with custom resource types" (2026-05-12) was closed as not planned on 2026-11-07 after stale-bot cycles, despite support from an xDS API shepherd. — https://github.com/envoyproxy/go-control-plane/issues/1471
- ECDS support itself was added in 2020 and 2021 (#379, #400, #401); #1566 (merged 2026-09-23) orders ExtensionConfig between Listener and Route in ADS. — https://github.com/envoyproxy/go-control-plane/pull/379 ; https://github.com/envoyproxy/go-control-plane/pull/400 ; https://github.com/envoyproxy/go-control-plane/pull/1566
- Issue searches in envoyproxy/go-control-plane on 2026-12-08 that returned no proposal for the server: `authentication is:issue`, `authorize OR authorization is:issue`, `mTLS OR "client certificate" OR token is:issue`, `"rate limit" OR throttle server is:issue`, `prometheus OR metrics OR observability is:issue`, `"stream limit" OR "max streams" OR "concurrent streams" OR DoS is:issue`, `production ready OR hardening OR security is:issue`, `auth in:title`, `metrics OR stats in:title`, `interceptor OR middleware`. The hits were about ext_authz protos, releases and build problems. — GitHub issue search

### Inferences

- go-control-plane's maintainers keep policy out of the library, which matches the README scope. A separate library on top is consistent with that position and does not compete with upstream work.
- If #1605 merges, delta NACK behaviour in the snapshot cache changes; the new library's NACK logic should be checked against it.
- The stale bot closes proposals within about 37 days of silence, so absence of a merged feature does not prove that maintainers rejected it on merit.

### Gaps

- Envoy Slack, the go-control-plane community meeting notes and mailing lists were not searched.
- I did not read pull requests #1596 and #1598.

## Which licences allow copying code and which do not?

### Takeaway

Almost every useful source is Apache-2.0 and can be copied with attribution. Consul is BUSL-1.1 and must not be copied. Diderot is BSD-2-Clause (copy with its notice). Two candidates have no licence and must not be copied.

### Cited Findings

| Source | Licence | Copy into an Apache-2.0 library? | Reference |
|---|---|---|---|
| envoyproxy/go-control-plane | Apache-2.0 | yes | https://github.com/envoyproxy/go-control-plane |
| networking-incubator/coraza-kubernetes-operator | Apache-2.0 | yes | https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/server.go#L1-L15 |
| kumahq/kuma | Apache-2.0 | yes | https://github.com/kumahq/kuma |
| kgateway-dev/kgateway | Apache-2.0 | yes | https://github.com/kgateway-dev/kgateway |
| envoyproxy/gateway | Apache-2.0 | yes | gateway@4b0f61c: internal/wasm/httpserver.go:1-4 |
| cilium/cilium | Apache-2.0 | yes | cilium@282a1186: pkg/envoy/xds/doc.go:1 |
| istio/istio | Apache-2.0 | yes | https://github.com/istio/istio |
| spiffe/spire, projectcontour/contour, emissary-ingress/emissary, aeraki-mesh/aeraki, smallstep/step-sds, lyft/clutch, kubewaf-io/kubewaf, solo-io/solo-kit, JonathanO/go-envoy-xds, envoyproxy/java-control-plane, tetratelabs/built-on-envoy | Apache-2.0 | yes | GitHub API licence field, read 2026-12-08 |
| linkedin/diderot | BSD-2-Clause | yes, keep copyright notice and licence text | https://github.com/linkedin/diderot/blob/2f8065ae/LICENSE |
| hashicorp/consul | BUSL-1.1 ("Consul Version 1.17.0 or later") | no | https://github.com/hashicorp/consul/blob/f0d9b47d/LICENSE ; https://github.com/hashicorp/consul/blob/f0d9b47d/agent/xds/server.go#L1-L2 |
| jpittis/rust-control-plane, snowp/ecds-fault-poc, pjjwpc/envoyadmin, fristonio/xds | none declared | no | GitHub API licence field is null, read 2026-12-08 |
| proxyconf/proxyconf | MPL-2.0 | only with the copied files kept under MPL-2.0 (UNVERIFIED against the licence text; not a candidate anyway) | https://github.com/proxyconf/proxyconf |

- kgateway's own derived files show the accepted attribution practice: "This file is derived from https://github.com/istio/istio/blob/master/pilot/pkg/xds/delta.go (Apache 2.0)". This header was read in the older local checkout (commit `80f5050`, 2026-02-09), in a directory that no longer exists on main. — kgateway@80f5050: pkg/kgateway/agentgatewaysyncer/krtxds/xds.go:1

### Inferences

- Copying from coraza-kubernetes-operator, Kuma, kgateway, Envoy Gateway and Cilium is legally straightforward: keep the copyright headers and add a NOTICE entry.
- Consul's ACL recheck and session limiter can inform the design as ideas, but no code or close paraphrase should be taken from it.
- Whether pre-1.17 Consul sources (previously under another licence) could be used was not checked; treat Consul as off limits. UNVERIFIED.

### Gaps

- NOTICE files of the Apache-2.0 sources were not read, so the exact attribution text each one requires is not recorded.
- No legal review was done; the table reports declared licences only.
