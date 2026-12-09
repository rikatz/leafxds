# A common ECDS library fills an unclaimed gap

**Summary.** A common Go library on `envoyproxy/go-control-plane` is feasible: the complete serving plane already exists once, inside the non-importable `internal/xds` package of the Coraza Kubernetes Operator (CKO), and about 4,900 of its 6,038 non-test lines are generic. No published library provides it, at least seven projects rebuilt the same pieces on their own, and the advisory record shows that those rebuilt pieces are where most defects were found. The open risks are the proxy credential (proven only on Istio), Envoy's "hash before build" ECDS behaviour, and the absence of a second consumer to prove the boundary.

**This covers:** sources and labels (1), feasibility and boundary (2), prior art (3), consumers and attachment (4), best practices (5), scope beyond ECDS (6), security (7), obligations, reuse, licences and unknowns (8), key takeaways (9).

## 1/9 — Every fact traces to upstream code read on 2026-12-08

This report synthesises seven research notes. It presents findings, options with trade-offs, and evidence. It does not choose an architecture and contains no implementation code.

All upstream code was read from fresh read-only clones taken on 2026-12-08. Older local checkouts were not used for any claim (prior-art note, header). No note ran a build or a test, so every behaviour statement comes from reading code, documentation, issues or advisories.

### Citation keys differ slightly between notes and are kept as written

Source-code citations keep the `project@commit: path:line` form of the note they come from. The table maps each key to its repository.

| Key in citations | Repository and commit | Latest release on 2026-12-08 |
|---|---|---|
| `gcp@v0.15.0`, `go-control-plane@v0.15.0` | `envoyproxy/go-control-plane` tag `v0.15.0`, released 2026-12-02 | `v0.15.0` |
| `gcp@bb8feea8b6`, `gcp@bb8feea`, `go-control-plane@bb8feea` | `envoyproxy/go-control-plane` `main`, 26 commits after `v0.15.0` | n/a |
| `envoy@v1.40.0` (go-control-plane note only) | the Go sub-module `github.com/envoyproxy/go-control-plane/envoy` | `envoy/v1.40.0`, 2026-10-14 |
| `envoy@b45fd5c1a6`, `envoy@b45fd5c1`, `envoy@b45fd5c` | `envoyproxy/envoy` `main`, `VERSION.txt` = `1.41.0-dev` | `v1.40.2`, 2026-10-27 |
| `envoy@v1.39.2` | `envoyproxy/envoy` tree at `v1.39.2`, used only to show differences | n/a |
| `istio@a68857f046`, `istio@a68857f` | `istio/istio` `master` | `1.32.1`, 2026-12-02 |
| `istio-proxy@82aba31a60`, `istio-proxy@82aba31`, `istio_proxy@82aba31` | `istio/proxy` `master` | n/a |
| `istio-api@0b6d841` | `istio.io/api` version pinned by `istio@a68857f: go.mod:102` | n/a |
| `gateway@4b0f61c`, `envoy-gateway@4b0f61c`, `envoy-gateway@4b0f61cdba` | `envoyproxy/gateway` `main` | `v1.10.0`, 2026-11-06 |
| `kgateway@bb9b486`, `kgateway@bb9b486bbd` | `kgateway-dev/kgateway` `main` | `v2.5.2` (the use-cases note says this value was supplied to it and not re-checked) |
| `cilium@282a1186`, `cilium@282a118`, `cilium@282a1186b9` | `cilium/cilium` `main`; the go-control-plane note dates this clone 2026-11-26 | `v1.20.5` (same caveat as kgateway) |
| `cilium-proxy@0c9c33f` | `cilium/proxy` `main`, read through the GitHub contents API | n/a |
| `kuma@6d104cc`, `kuma@6d104ccd97` | `kumahq/kuma` `master` | `v3.0.1`, 2026-10-30 |
| `cko@537838d`, `CKO@537838d` | `networking-incubator/coraza-kubernetes-operator` upstream `main` | n/a |
| `cko@b008a6c`, `CKO@b008a6c` | the same repository one commit later; that commit changes documentation only | n/a |
| `grpc-go v1.85.0` | latest `grpc-go` release, published 2026-10-27 | `v1.85.0` |
| `apiserver v0.37.2` | `k8s.io/apiserver` module | n/a |
| `agentgateway@6243c197` | agentgateway, 2026-12-02 | n/a |
| `waf-dynamic@2536932` | a WAF dynamic-module wrapper, 2026-10-01; the use-cases note marks it "possibly outdated" and its reload document is a plan | n/a |

The CKO note verified that `git diff 537838d b008a6c` is empty for `internal/`, `cmd/`, `design/` and `go.mod`. Code line numbers are therefore identical at both commits (`cko_serving_plane.md`, "Source currency").

The go-control-plane note verified that `pkg/cache/v3/cache.go`, `simple.go`, `snapshot.go`, `status.go`, `mux.go`, all of `pkg/server/sotw`, `pkg/server/delta`, `pkg/server/rest`, `pkg/server/v3`, `pkg/server/config` and `pkg/log` are byte-identical between `v0.15.0` and `main`. Every `gcp@v0.15.0` reference to those files is therefore also valid on `main`.

Repositories that live under a personal account are cited by repository name and commit only. The notes hold their full URLs.

### Labels from the notes are carried unchanged

| Label | Meaning |
|---|---|
| UNVERIFIED | The note did not confirm the statement in a primary source. This report keeps the label wherever it repeats the statement. |
| Inference | A note's reading of cited code, not a documented statement and not an executed test. |
| CKO claim | A statement about Envoy behaviour taken from CKO comments, design text or its test model, which the CKO note did not check against Envoy source. |
| DOCUMENTED / POSSIBLE-UNSUPPORTED / SPECULATION | Use-cases note labels: supported by the project; permitted by the API but unsupported or untested; reasoning without evidence of anyone doing it. |
| `[COPY]` / `[ADAPT]` / `[AVOID]` | Verdicts in the Istio note. They are that researcher's judgement, not Istio statements and not decisions of this report. |

Recap: every claim below is tied to a commit or a URL read on 2026-12-08, and every label of doubt from the notes is preserved.

## 2/9 — The library is feasible, and five consumer inputs define the boundary

### go-control-plane already serves ECDS and deliberately stops there

The project README limits its scope to two components, an "API Server" and a "Configuration Cache", and says the code base "does not attempt to be a full scale control plane" (`gcp@v0.15.0: README.md`, Scope section; [README](https://github.com/envoyproxy/go-control-plane/blob/main/README.md)). Because of that scope, everything about the gRPC server itself is left to the caller.

The server already implements the three ECDS methods `StreamExtensionConfigs`, `FetchExtensionConfigs` and `DeltaExtensionConfigs` (`go-control-plane@bb8feea: pkg/server/v3/server.go:222, :293, :347`). The type constant is `ExtensionConfigType = APITypePrefix + "envoy.config.core.v3.TypedExtensionConfig"` (`go-control-plane@bb8feea: pkg/resource/v3/resource.go:26`).

go-control-plane never creates a `grpc.Server` and never registers on one. Registration is the generated function `RegisterExtensionConfigDiscoveryServiceServer` (`envoy@v1.40.0: service/extension/v3/config_discovery_grpc.pb.go:119`), so serving only ECDS is one call.

That generated registration exposes all three RPCs of the service (`envoy@v1.40.0: service/extension/v3/config_discovery_grpc.pb.go:88-92`). CKO wanted only the stream method, so it registers a hand-written `grpc.ServiceDesc` (`cko@537838d: internal/xds/server.go:229-246`).

The only extension point is the `Callbacks` interface (`go-control-plane@bb8feea: pkg/server/v3/server.go:66-70`; `pkg/server/sotw/v3/server.go:39-46`). It has no hook for ACK, NACK, send failure, watch creation or cancellation, or the reason a stream ended (`gcp@v0.15.0: pkg/server/sotw/v3/server.go:39-48`; `pkg/server/delta/v3/server.go:27-36`).

The library code is small: `pkg/cache/v3`, `pkg/server/**`, `pkg/log` and `pkg/resource` total roughly 4,500 non-test lines (`gcp@v0.15.0: pkg/`, measured with `wc -l`).

### Thirteen serving-plane concerns are absent from go-control-plane

The go-control-plane note searched all non-test files under `pkg/` and `internal/` for `credentials`, `tls.`, `peer.`, `prometheus`, `otel`, `interceptor`, `MaxRecvMsgSize`, `MaxSendMsgSize`, `proto.Size`, `Validate()`, `health`, `GracefulStop` and `ErrorDetail`. The only hits are in `pkg/test/server.go`, `internal/example/server.go`, `pkg/test/main/main.go` and `pkg/client/sotw/v3/client.go`.

| Concern | What exists in `v0.15.0` | Evidence |
|---|---|---|
| TLS and listener management | Nothing. Only the test helper and the example create a plaintext `grpc.NewServer` | `gcp@v0.15.0: pkg/test/server.go:59-94`; `internal/example/server.go:84,129` |
| Peer authentication | Nothing. The only place to reject a peer is `OnStreamOpen` or `OnDeltaStreamOpen` | `gcp@v0.15.0: pkg/server/sotw/v3/xds.go:34-38`; `pkg/server/delta/v3/server.go:170-174` |
| Authorisation of resource names per client | Nothing. The cache key is `hash.ID(request.GetNode())`, a client-supplied value | `gcp@v0.15.0: pkg/cache/v3/simple.go:448,631-638`; `pkg/cache/v3/status.go:35-41` |
| Stream admission limits and per-client quotas | Nothing. `streamCount` is only an ID generator; the test helper sets `MaxConcurrentStreams` to 1,000,000 | `gcp@v0.15.0: pkg/server/sotw/v3/server.go:101-102`; `pkg/test/server.go:25,66` |
| Rate limiting | Nothing. A maintainer wrote "there is no way to plug in server side rate limiter ATM" | ([issue #46](https://github.com/envoyproxy/go-control-plane/issues/46); [issue #962](https://github.com/envoyproxy/go-control-plane/issues/962)) |
| Metrics | Nothing. Only `StatusInfo` and `LinearCache.Num*` getters | `gcp@v0.15.0: pkg/cache/v3/status.go:45-61`; `pkg/cache/v3/linear.go:657-701` |
| NACK detection | Nothing. `ErrorDetail` is not read in `pkg/server` or `pkg/cache` | ([issue #582](https://github.com/envoyproxy/go-control-plane/issues/582); [PR #794](https://github.com/envoyproxy/go-control-plane/pull/794)) |
| NACK retry or backoff | Nothing. The snapshot cache re-sends at once | `gcp@v0.15.0: pkg/cache/v3/simple.go:604-638` |
| Resource validation before sending | Nothing. No call to generated `Validate()` methods | ([issue #564](https://github.com/envoyproxy/go-control-plane/issues/564)) |
| Message size checks | Nothing. CKO sets `grpc.MaxRecvMsgSize` and `grpc.MaxSendMsgSize` itself | `cko@537838d: internal/xds/listener.go:169-172` |
| Multi-tenancy isolation between node IDs | Nothing. `NodeHash` sees only the node message | `gcp@v0.15.0: pkg/cache/v3/status.go:26-30`; `pkg/cache/v3/simple.go:453-457` |
| Graceful shutdown and draining | Only context cancellation, which makes every stream loop return `nil`. No per-stream close API | `gcp@v0.15.0: pkg/server/sotw/v3/xds.go:70-71`; `cko@537838d: internal/xds/server.go:441-443` |
| Readiness | Nothing. `GetSnapshot` returning an error is the only probe | `gcp@v0.15.0: pkg/cache/v3/simple.go:424-434` |

A fourteenth item is partial: `Snapshot.Consistent()` checks only EDS names against CDS and RDS names against LDS, SRDS and FCDS. It is not called by `SetSnapshot`, and ECDS and SDS references are not checked (`gcp@v0.15.0: pkg/cache/v3/snapshot.go:84-131`; `pkg/cache/v3/resource.go:159-205`).

CKO and kgateway each filled this same list independently. The go-control-plane note reads that as the strongest evidence that the list is the right scope for a shared library (inference in that note).

### CKO proves the whole plane fits on go-control-plane in about 6,000 lines

CKO builds on go-control-plane `v0.15.0` (`cko@537838d: go.mod:7`). Its package documentation lists its responsibilities as "immutable snapshot store, the state-of-the-world ExtensionConfigDiscoveryService, bearer-token authentication, per-Engine authorization, stream revalidation, TLS/ALPN dispatch, the digest-addressed WASM asset handler, readiness, and bounded metrics" (`cko@537838d: internal/xds/limits.go:17-22`).

The two notes that measured the package disagree on its size. The CKO note counts 13 non-test files with 6,038 lines and 16 test files with 10,024 lines (`cko_serving_plane.md`, "Sizes"). The go-control-plane note states "about 6,900 non-test lines over 13 files" (`go_control_plane_capabilities_gaps.md`, section 2). Both used `wc -l`; the cause of the difference is not recorded.

CKO's touch surface on go-control-plane is small. It uses `NewSnapshotCache(false, IDHash{}, nil)`, `NewSnapshot`, `SetSnapshot`, `ClearSnapshot`, `NewServer` with four callbacks, the type URL constant and the generated service types (`cko@537838d: internal/xds/store.go:258, 286-294, 363, 432`; `internal/xds/server.go:217-222, 227-246`).

CKO exposes none of go-control-plane's types to its own controller except `*corev3.TypedExtensionConfig` (`cko@537838d: internal/xds/store.go:512`). The CKO note infers from this that a library can keep go-control-plane as an internal detail.

| Need | Why go-control-plane does not cover it | What CKO built | Evidence |
|---|---|---|---|
| Close a stream from the server side | "go-control-plane has no public close-stream API" | A stream interceptor that adds a cancel cause and unblocks a blocked `Recv`; close causes map to fixed gRPC statuses | `cko@537838d: internal/xds/server.go:413-439, 441-518` |
| Register only the SotW stream method | The generated service also has unary and delta methods | A hand-written `ServiceDesc` with one stream | `cko@537838d: internal/xds/server.go:229-246`; test `internal/xds/server_test.go:359` |
| Node isolation | The cache selects a snapshot by the client's node ID | The node on every request is overwritten with a server-chosen cache node | `cko@537838d: internal/xds/server.go:785-804, 806-827` |
| NACK semantics | The cache answers any request whose version differs with the full resource | Rejections are parked under a node that has no snapshot | `cko@537838d: internal/xds/server.go:69-71, 600-605, 639-640` |
| Watch preservation | The server replaces the stream's watch on every request | `keepWatch` rewrites an ignored rejection so the replacement watch equals the old one | `cko@537838d: internal/xds/server.go:939-952`; `gcp@v0.15.0: pkg/server/sotw/v3/xds.go:122-143` |
| Lazy, shared resource bytes | The cache stores whole messages | A custom `cachetypes.Resource` renders in `ProtoReflect` and shares one rendering through a weak pointer | `cko@537838d: internal/xds/store.go:156-183` |
| Response observation | No ACK or NACK hook | `onStreamResponse` records the version and nonce last sent | `cko@537838d: internal/xds/server.go:1016-1032` |
| Limits, transport, metrics | Absent | `limits.go`, `listener.go`, `metrics.go`, `auth_limiter.go`, `delivery.go` | `cko@537838d: internal/xds/` |

Nothing CKO works around was fixed upstream between `v0.15.0` and `bb8feea`. The CKO note compared seven files with `diff -q` and found them byte-identical, so a library built today needs the same workarounds (inference in that note).

### Most of CKO's serving plane is generic, and the coupling sits in three files

The CKO note classifies about 4,900 of the 6,038 non-test lines in `internal/xds` as generic serving-plane code. The Coraza coupling is concentrated in `authorize.go`, `store.go` and `readyz.go`, and `internal/ecds/render` is entirely Coraza-specific.

| File (`cko@537838d`) | Lines | Role | Class | Coupling points |
|---|---|---|---|---|
| `internal/xds/server.go` | 1138 | Server wiring, admission, stream caps, request validation, node pinning, NACK retry, response budget, bearer parsing | Generic | No CKO or Kubernetes imports (`:19-43`); only naming leaks such as "Engine key" (`:73-80`) and `resourceNamePrefix` (`:707-709`) |
| `internal/xds/store.go` | 521 | Tagged snapshot store on `SnapshotCache`, lazy rendering, leases, wire-version format | Mostly generic, one hard coupling | Decodes the resource as `wasmhttp.Wasm` and appends the tag to `VmId` (`:113-133, :139-154`); prefix `"coraza.waf."` (`:499`) |
| `internal/xds/delivery.go` | 172 | Per-proxy delivery records, bounded LRU | Generic | Only `SnapshotStore.Advance` and `Identity` (`:34-37, :104`) |
| `internal/xds/auth.go` | 666 | TokenReview authenticator, success cache, `StreamRegistry`, revalidation, close causes | Generic for Kubernetes | Identity hard-wired to a ServiceAccount (`:299-306`); calls `AuthzIndex.RefreshAll` and `Authorize` (`:522, :586`) |
| `internal/xds/auth_limiter.go` | 185 | Per-source-IP failed-authentication token bucket | Generic | `x/time/rate` and gRPC `peer` only (`:19-27`) |
| `internal/xds/authorize.go` | 595 | Authorization index: resource name to ServiceAccounts, pod counts, staleness, revocation | Coraza-specific policy, generic shape | controller-runtime `client.Reader`, Gateway API, `wafv1alpha1.Engine` (`:32-35, :161`) |
| `internal/xds/limits.go` | 277 | `Limits` struct, defaults, validation, flags | Mixed | Coraza fields `MaxDecodedDataBytes`, `MaxDataFiles` (`:102-119, :222-242`) |
| `internal/xds/listener.go` | 1260 | TLS listener, ALPN dispatch, HTTP/2 hardening, pre-body admission, framing, write deadlines, connection pools, certificate watcher, asset handler | Generic except the asset handler | controller-runtime `certwatcher` (`:47`); `AssetHandler` for `/wasm/<sha256>.wasm` (`:1168-1260`) |
| `internal/xds/metrics.go` | 494 | Bounded Prometheus metric set | Mixed | Every name carries the `coraza_` prefix; six Coraza-only families (`:100-119, :154-157`) |
| `internal/xds/readyz.go` | 277 | Bundled-manifest check, `PublicationReadiness`, `PublicationStartup` | Coraza-specific | Reads `Engine.Status.AcceptedConfiguration` (`:108-119`) |
| `internal/xds/deps.go` | 163 | Builds the serving plane once, exposes three readiness checks | Wiring | `kubernetes.Interface`, controller-runtime cache and client (`:19-29`) |
| `internal/xds/ca.go` | 80 | Lazy CA bundle loader | Generic | None (`:19-26`) |
| `internal/xds/certexpiry.go` | 210 | Certificate and CA expiry metrics and logs | Generic | None beyond `Metrics` (`:19-30`) |
| `internal/ecds/render/render.go` | 622 | Renders the Engine's `TypedExtensionConfig`, hashes, resource name | Coraza-specific | `internal/assets`, `internal/rulesets/assemble`, `internal/rulesets/validation` (`:47-49`) |
| `internal/ecds/render/size.go` | 171 | Size budgeting of the plugin configuration envelope | Coraza-specific | `internal/rulesets/assemble` (`:27`) |

The split does not follow file boundaries (inference in the CKO note). `server.go` is generic but names its partition key "Engine", and `store.go` is generic except one function pair that knows the resource is a Wasm filter.

`server.go` and `delivery.go` already reach `AuthzIndex` through only five calls: `Authorize`, `EngineKey`, `podShare`, `soleResource` and `RefreshAll` (`cko@537838d: internal/xds/server.go:77, 345, 749, 866`; `internal/xds/auth.go:522`). The CKO note reads those five calls as the existing shape of an authorization interface.

### Five inputs from the consumer are enough to draw the boundary

The CKO note derives the smallest set a consumer would supply. This is an inference from one implementation, presented here as a candidate boundary and not as a decision.

| Consumer input | What the consumer supplies | Why the library needs it | Evidence in existing code |
|---|---|---|---|
| Resource source | For each content key: resource name, content version, the resource, and "this key is withdrawn" | The store keeps only metadata plus one decoded copy; the key is the stable `<namespace>/<name>` so it "survives a UID change" | `cko@537838d: internal/xds/store.go:296-320, 501-513` |
| Tag carrier | Given a resource and a tag string, the same resource with different bytes and the same meaning | Envoy accepts hash-equal config without building it, so a retry must differ in content | `cko@537838d: internal/xds/store.go:111-154`; test `internal/xds/store_test.go:552` |
| Authorization decision | Identity plus resource name gives allow or deny, the content key, and optionally a capacity hint | Stream caps and the response budget scale with how many proxies share an identity | `cko@537838d: internal/xds/server.go:77, 345, 749, 866` |
| Revocation signal | "This resource's authorization changed", plus an optional "refresh now" | The library closes live streams at once | `cko@537838d: internal/xds/authorize.go:89-92`; `internal/xds/deps.go:90-93`; `internal/xds/auth.go:520-522` |
| Proxy-side configuration | The attachment object, the default config and the permitted type URLs | The library can generate or document the `config_discovery` block; attaching it is control-plane-specific | `cko@537838d: internal/controller/engine_controller_envoyfilter.go:365-462` |

The content version must be "an opaque string that is equal exactly when the bytes are equal on every replica" (CKO note, section 13). Deterministic rendering across replicas is therefore a consumer obligation, because a tag minted by another replica is replayed only when the content version matches (`cko@537838d: internal/xds/store.go:406-416`; test `internal/xds/store_test.go:195`).

| Stays in the library (CKO note, section 13) | Stays in the consumer |
|---|---|
| TLS listener, ALPN dispatch, HTTP/2 hardening, connection pools, pre-body admission, request framing, write deadlines | Who is authorized for what (CKO: Engine to Gateway to Pod to ServiceAccount, `cko@537838d: internal/xds/authorize.go:161-279`) |
| TokenReview authentication, cache, failure limiter, slots and permits, revalidation, stream lifetime, close causes and statuses | Rendering, content hashing and size budgeting (`internal/ecds/render`) |
| Single-resource request validation, node pinning, ACK normalization, response budget | Leader acceptance, deterministic reconstruction and its readiness gate |
| Tag store, leases, delivery records, NACK backoff and stream reset | The asset route and module cluster (`cko@537838d: internal/xds/listener.go:1168-1260`) |
| Certificate watcher, CA source, expiry reporting | NetworkPolicy and proxy attachment objects |
| The generic metrics and generic readiness checks | Resource naming |
| The Envoy client model and conformance tests | Payload content, including any secrets or fetch URLs |

The CKO note lists five design tensions that the extraction must resolve. They are open choices, not settled findings.

| Tension | Current state in CKO | Trade-off | Evidence |
|---|---|---|---|
| Authenticator pluggability | TokenReview and ServiceAccount identity are hard-wired | A fixed authenticator fits "any operator beside Istio"; per-pod controls depend on pod-bound tokens exposing a pod UID, which other credentials lack | `cko@537838d: internal/xds/auth.go:45-47, 313-315` |
| controller-runtime dependency | Generic code uses it only for `certwatcher` and the Runnable method shape | Keeping it eases operator integration; dropping it widens use outside controller-runtime | `cko@537838d: internal/xds/listener.go:47` |
| Asset serving on the same port | The connection pool's "protected" rank and `serveAsset` are woven into the listener | A generic "other HTTP handler" slot keeps one port; dropping HTTP/1.1 dispatch simplifies the listener | `cko@537838d: internal/xds/listener.go:229-234, 1035-1048` |
| Metric prefix and logger names | Hard-coded `coraza_` | A configurable prefix is needed for reuse | `cko@537838d: internal/xds/metrics.go:64-149`; `internal/xds/deps.go:88-101` |
| Hard-coded constants | For example `podStreamCap` | They encode an Envoy-per-pod assumption that another deployment shape breaks | `cko@537838d: internal/xds/server.go:57-62` |

### Envoy's "hash before build" behaviour makes one seam resource-type-specific

Envoy computes `config_hash_ = MessageUtil::hash(filter_config.typed_config())` for each ECDS update and returns OK when it equals the last hash (`envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:136-141`). It then stores the new record with `last_ = std::move(next)` before the providers build the filter factory, and nothing restores `last_` when the build fails (`envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:157-167`).

The effect is that a config rejected while building is acknowledged without a build when it is sent again. The Envoy note verified the same order at `v1.40.2` and in `envoy@v1.39.2: source/common/filter/config_discovery_impl.cc:126-162`.

An open upstream bug confirms it: "rejected filter config is committed to the subscription cache and never rolled back, freezing all subsequent LDS updates" ([envoy issue #48760](https://github.com/envoyproxy/envoy/issues/48760)). Two fixes were open and unmerged on 2026-12-08 ([envoy PR #49096](https://github.com/envoyproxy/envoy/pull/49096); [envoy PR #49640](https://github.com/envoyproxy/envoy/pull/49640)).

The Envoy note refines CKO's wording in two ways. Envoy keeps a 64-bit hash of the parsed `typed_config`, not the bytes, and `name` and `version_info` are not hashed. The behaviour applies to rejections during factory construction, not to rejections at the earlier checks (resource count, name, type URL, factory lookup, terminal-filter rule).

Because the version string is not hashed, changing `version_info` alone cannot trigger a rebuild. CKO therefore appends a tag `<epoch>-<generation>` to the Wasm `vm_id` so that the config content differs on every retry (`cko@537838d: internal/xds/store.go:45-63, 139-154, 254-259`).

This remedy is resource-type-specific, which is why the CKO note calls it "the hardest part of the extraction seam". For a Wasm filter the inert field is the VM ID; a consumer of another filter type must name a different field.

Whether one tag-carrier hook can be made safe for arbitrary filter types is UNVERIFIED. The CKO repository demonstrates it only for Wasm, where changing the VM ID has runtime meaning beyond changing bytes, and what that costs a proxy (for example a new VM per tag) is not documented there.

### go-control-plane's cache semantics dictate what the library must intercept

With `NewSnapshotCache(false, …)` in state-of-the-world mode, the cache decides only on the equality of `request.version_info` and the snapshot's version string, plus the per-stream "returned resources" map. It has no notion of ACK or NACK.

| Situation | What go-control-plane does | Consequence for a library | Evidence |
|---|---|---|---|
| NACK | A NACK is a request with a different version, so the full response is sent again at once | A re-send loop. kgateway describes it as "both sides spin (thousands of responses per second per type)" | `gcp@v0.15.0: pkg/cache/v3/simple.go:604-638, 488-494`; `kgateway@bb9b486: pkg/kgateway/setup/cache_watch_policy.go:39-52` |
| No snapshot for the node key | The watch is stored and nothing is sent; the stream stays open | Usable as a "park" state, which CKO relies on | `gcp@v0.15.0: pkg/cache/v3/simple.go:473-476` |
| Snapshot exists but lacks the requested name | A response with zero resources and the snapshot's version is sent | See the conflict note below | `gcp@v0.15.0: pkg/cache/v3/simple.go:604-638, 657-662` |
| `SetSnapshot` with an unchanged version string | Open watches are not answered; content is not compared | The version must change with every content change | `gcp@v0.15.0: pkg/cache/v3/simple.go:321-326` |
| `ClearSnapshot` | Deletes the node's status including open watches without notifying them | Streams wait forever unless the library also closes them; open since 2021 | `gcp@v0.15.0: pkg/cache/v3/simple.go:436-443`; ([issue #505](https://github.com/envoyproxy/go-control-plane/issues/505)) |
| Request from a new node ID | A status entry is created and removed only by `ClearSnapshot` | Unauthenticated clients can grow `cache.status` without bound (inference) | `gcp@v0.15.0: pkg/cache/v3/simple.go:453-457, 437-443` |
| Non-empty `type_url` on a per-type stream | It is used as-is; only an empty one is replaced by the default | An ECDS-only server must reject other type URLs itself | `gcp@v0.15.0: pkg/server/sotw/v3/xds.go:93-100, 108` |
| Stale nonce | The request is skipped, but `OnStreamRequest` has already run | ACK tracking in callbacks needs its own stale-nonce filter | `gcp@v0.15.0: pkg/server/sotw/v3/xds.go:102-120` |
| Stream IDs | SotW and delta use two independent counters | Streams must be keyed by protocol and ID | `gcp@v0.15.0: pkg/server/sotw/v3/server.go:101-102`; `pkg/server/delta/v3/server.go:45-46` |
| Delta request callback | `OnStreamDeltaRequest` runs before node and type URL are defaulted | A shared authorization hook cannot assume the node is present in delta | `gcp@v0.15.0: pkg/server/delta/v3/server.go:32-34, 205-226` |
| `SetSnapshot` locking | Holds the cache-wide write lock for its whole duration, including channel sends | With delta and ordered ADS a full channel can block under the lock | `gcp@v0.15.0: pkg/cache/v3/simple.go:288-317`; ([PR #1606](https://github.com/envoyproxy/go-control-plane/pull/1606)) |

The notes disagree on what an empty ECDS response does to Envoy. The go-control-plane note infers a hot loop: Envoy rejects a response without exactly one resource, the NACK carries version `""`, and the cache answers again with the same empty response (derived from `gcp@v0.15.0: pkg/cache/v3/simple.go:604-662` and `envoy@b45fd5c1: source/common/filter/config_discovery_impl.cc:120-126`; "not reproduced by test"). The Envoy note finds the outcome depends on the mux: on the legacy state-of-the-world mux, the default in 1.39 and 1.40, a response that omits the resource does not call the watch and is ACKed (`envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_mux_impl.cc:533-536`); on the unified mux, the default on `main`, the watch is called with an empty list (`envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/watch_map.cc:365-378`) and the Envoy note infers it is "NACKed once". Both notes agree on the design consequence: a request must never reach a snapshot that lacks the requested name.

Three seams for steering the cache appear in the notes. Each depends on a different unstable interface.

| Option | Who uses it | What it depends on | Trade-off |
|---|---|---|---|
| Mutate the request in `OnStreamRequest` and keep `SnapshotCache` | CKO (`cko@537838d: internal/xds/server.go:578-618, 940-952, 1012-1031`) | The undocumented fact that the same request pointer goes to `CreateWatch` (`gcp@v0.15.0: pkg/server/sotw/v3/xds.go:102-134`); the `Callbacks` interface changed in `v0.15.0` | Smallest change from the proven code; relies on undocumented behaviour |
| Wrap `cache.Cache` and adjust a copy of the request | kgateway (`kgateway@bb9b486bbd: pkg/kgateway/setup/cache_watch_policy.go:39-78`) | `ConfigWatcher`, which changed in `v0.14.0` and is proposed to change again in PR #1606 | Cleaner seam; exposed to the next announced breaking change |
| Supply an own `cache.ConfigWatcher` with `PassthroughResponse` to `sotw.NewServer` | Named by the go-control-plane note as the narrowest dependency (inference) | Two methods of `ConfigWatcher` (`gcp@v0.15.0: pkg/cache/v3/cache.go:74-111, 247-281`) | Full control of delivery semantics; the library owns versioning and watch state itself |

The go-control-plane note adds that staying on unordered state-of-the-world with one type per stream avoids most known deadlock and panic reports, which are in delta, ordered ADS and `LinearCache` (inference; see issues #503, #530, #875 and PR #1606).

### The base layer is maintained but unstable: each of the last two releases broke an interface

go-control-plane is pre-1.0 and its `README.md`, `CONTRIBUTING.md` and `docs/` contain no API-stability, deprecation or semantic-versioning statement ([CONTRIBUTING.md](https://github.com/envoyproxy/go-control-plane/blob/main/CONTRIBUTING.md)). Core module releases are irregular: `v0.13.4` on 2025-01-06, `v0.14.0` on 2025-11-04, `v0.15.0` on 2026-12-02 ([releases](https://github.com/envoyproxy/go-control-plane/releases)).

| Release | Change | Evidence |
|---|---|---|
| `v0.12.0` | `OnStreamDelatResponse` renamed to `OnStreamDeltaResponse` | ([CHANGELOG on main](https://github.com/envoyproxy/go-control-plane/blob/main/CHANGELOG.md)) |
| `v0.14.0` | `CreateWatch` takes a `Subscription` instead of the stream state and returns an error | `go-control-plane@v0.14.0: pkg/cache/v3/cache.go:80,92` |
| `v0.15.0` | Five callbacks gain `context.Context`; `LinearCache.SetResources` returns `error`; the module requires Go 1.26 | ([v0.15.0 notes](https://github.com/envoyproxy/go-control-plane/releases/tag/v0.15.0)) |
| `v0.15.0`, not listed as breaking | `cache.Subscription` gains `SubscribedPrefixes()`; `types.ResponseType` ordinals shift | `gcp@v0.15.0: pkg/cache/v3/cache.go:57-61`; `pkg/cache/types/types.go:45-59` |
| `v0.15.0`, behaviour | The snapshot cache returns only changed resources in SotW for types other than listeners and clusters | ([v0.15.0 notes](https://github.com/envoyproxy/go-control-plane/releases/tag/v0.15.0)) |
| `main`, six days later | `ExtensionConfig` moves from ordinal 9 to ordinal 4 in `types.ResponseType` | `gcp@bb8feea8b6: pkg/cache/types/types.go:45-64` |
| Proposed | PR #1606 adds `ctx` to `CreateWatch` and `CreateDeltaWatch`; PR #1605 adds TTL and NACK recovery for delta only | ([PR #1606](https://github.com/envoyproxy/go-control-plane/pull/1606); [PR #1605](https://github.com/envoyproxy/go-control-plane/pull/1605)) |

Major users do not consume tagged releases directly. Envoy Gateway and kgateway require pseudo-versions of `main`, and Kuma replaces the module with its fork `github.com/kumahq/go-control-plane v0.14.0-kong-1` (`envoy-gateway@4b0f61cdba: go.mod:15`; `kgateway@bb9b486bbd: go.mod:20`; `kuma@6d104ccd97: go.mod:299`).

On 2026-12-08, six days after `v0.15.0`, none of Envoy Gateway, kgateway, Kuma or Cilium had absorbed the `v0.15.0` callback signature change (`envoy-gateway@4b0f61cdba: internal/xds/cache/snapshotcache.go:182`).

The `go 1.26.0` directive in `v0.15.0` forces the library and all its consumers onto Go 1.26 or later, and `main` already requires `go 1.26.11` and `grpc v1.85.0` (`gcp@bb8feea8b6: go.mod:3,17`). The minimum Go version will therefore keep moving with upstream (inference).

The go-control-plane note infers which types are safe to expose. Safe: the Envoy protobuf messages a consumer must build anyway, such as `corev3.TypedExtensionConfig` and `tlsv3.Secret`, and plain strings for type URLs and resource names. To hide: `server.Callbacks`, `cache.ConfigWatcher`, `cache.Subscription`, `cache.SnapshotCache`, `types.ResponseType` values, `log.Logger`, stream IDs and `cache.StatusInfo`.

Behaviour, not only signatures, changes between minors ([PR #1356](https://github.com/envoyproxy/go-control-plane/pull/1356); [issue #1318](https://github.com/envoyproxy/go-control-plane/issues/1318)). Upstream tests contain no NACK case, so the note infers that a library needs its own protocol-level tests against a real or simulated Envoy client.

No published security advisory exists for go-control-plane ([repository advisories](https://github.com/envoyproxy/go-control-plane/security/advisories); [advisory database search](https://github.com/advisories?query=go-control-plane)). The note reads this as a reflection of scope, not hardness, because the library has no authentication, limits or validation of its own.

### Four facts limit the feasibility claim

The CKO repository contains no second consumer. Every "generic" classification above is therefore a reading of one implementation, not a demonstrated reuse (CKO note, section 13 gaps).

The CKO tests were read, not run, so their pass status at HEAD is UNVERIFIED. The CKO note also found no end-to-end test against a real Envoy for the ECDS path, and the design lists real-proxy campaigns as "acceptance goals, not a claim that the full campaign has passed" (`cko@537838d: design/002-ecds-rule-distribution.md:147`).

CKO was validated only on upstream Istio 1.31.1 on KIND (`cko@537838d: design/002-ecds-rule-distribution.md:5`). Other meshes and Envoy Gateway are not addressed in that repository.

The tag-carrier hook for non-Wasm resources is UNVERIFIED, as stated above.

Recap: go-control-plane supplies the stream machinery and ECDS handlers, CKO proves the missing plane can be built on it, and the candidate boundary is five consumer inputs, with the byte-perturbation hook and the cache seam as the two hardest parts.

## 3/9 — No reusable hardened ECDS library exists, and seven projects rebuilt the same pieces

### Nothing published provides the complete serving plane

The prior-art note classifies each project as (a) a reusable library that already solves the problem, (b) a reusable library that solves part of it, (c) application-internal code worth learning from, or (d) not relevant. Nothing found is class (a).

The complete feature set (TLS, proxy authentication, per-resource authorization, stream limits, NACK backoff, metrics, readiness) exists in exactly one place: CKO's `internal/xds`, which Go forbids other modules to import. A library would therefore generalise that package and duplicate no published library (inference in the prior-art note).

Projects cited by URL in the notes are cited below as `project@commit: path:line` with the commit the note read.

| Project | Class | Licence | Importable? | Authentication | Per-resource authz | Limits | NACK handling | Metrics | Status |
|---|---|---|---|---|---|---|---|---|---|
| `envoyproxy/go-control-plane` | (b) base layer | Apache-2.0 | yes, `pkg/server/v3`, `pkg/cache/v3` | none | none | none | none (never reads `error_detail`) | none | active, `v0.15.0` |
| CKO `internal/xds` | (c) nearest neighbour | Apache-2.0 | no (`internal/`) | TokenReview, cached, revalidated | yes, per Engine | yes, many | exponential backoff, cap 30 s | yes | active, commit 2026-12-08 |
| `kumahq/kuma` `pkg/util/xds`, `pkg/xds/server/callbacks`, `pkg/xds/auth` | (b) by path, (c) in practice | Apache-2.0 | public path, coupled to Kuma core and a forked go-control-plane | TokenReview or dataplane token | bound to Kuma Dataplane resource | `MaxConcurrentStreams` 1,000,000 | fixed sleep | yes | active, `v3.0.1` |
| `linkedin/diderot` | (b) | BSD-2-Clause | yes, root package | none | consumer code in `ResourceLocator` | request and response rate limits, max delta response size | reports `IsNACK` only | stats handler | last commit 2026-01-16, `v0.3.2` |
| `go-envoy-xds` (personal-account repository) | (b) | Apache-2.0 | yes | none (`ConfigFor` hook) | none | none | freezes stream, `ResyncAfterNack` backoff | `Metrics` interface | new, 0 stars, commit 2026-11-04 |
| `solo-io/solo-kit` `pkg/api/v1/control-plane` | (b) | Apache-2.0 | yes | none | none | none | none seen | none seen | commit 2026-11-09 |
| `kgateway-dev/kgateway` `pkg/kgateway/setup` | (c) | Apache-2.0 | public path, application wiring | TokenReview through Istio packages | role derived from ServiceAccount | `MaxRecvMsgSize` only | park and exponential retry, 1 s to 1 min | yes | active, `v2.5.2` |
| `envoyproxy/gateway` `internal/xds` | (c) | Apache-2.0 | no (`internal/`) | mTLS, or TLS plus TokenReview | node ID must equal pod name | message size, keepalive, connection age | metric and log only | yes | active, `v1.10.0` |
| `cilium/cilium` `pkg/envoy/xds`, `pkg/envoy/xdsnew` | (c) | Apache-2.0 | public path inside a very large module | Unix socket permissions | none | none | ACK tracking, rollback on NACK | yes | active, `v1.20.5` |
| `istio/istio` `pkg/xds`, `pilot/pkg/xds` | (c) | Apache-2.0 | public path, no API stability, very large module | JWT or mTLS identities | namespace of identity must match proxy | request rate limiter, stream and message limits | records last error, metric | yes | active, `1.32.1` |
| `spiffe/spire` agent SDS | (c) | Apache-2.0 | public path, coupled to SPIRE | Unix socket peer plus workload attestation | selectors decide which SVIDs | `RateLimiter` interface | logs `error_detail` | telemetry | active, `v1.16.0` |
| `hashicorp/consul` `agent/xds` | (c), do not copy | BUSL-1.1 | n/a | ACL token | ACL check per snapshot, rechecked | session limiter | tracks NACK per type | yes | active |
| `kubewaf-io/kubewaf` `internal/dataplane/ecds` | (c) as a counter-example | Apache-2.0 | no (`internal/`) | none | none (one shared snapshot) | `MaxConcurrentStreams` 1,000,000 | none | none | default-branch commit 2026-08-18 |
| `tetratelabs/wasmxds` | (c) historical | Apache-2.0 | repository gone | none seen | none seen | none seen | none seen | none seen | 2020, upstream returns 404 |
| `lyft/clutch` chaos `xds` module | (c) historical | Apache-2.0 | part of the Clutch backend | none in module | none | none | counts errors | tally counters | archived |
| `projectcontour/contour` `internal/xds` | (c), minor | Apache-2.0 | no (`internal/`) | TLS options, `--insecure` flag | none | none | none | grpc-prometheus | active |
| `aeraki-mesh/aeraki` `internal/xds` | (c), minor | Apache-2.0 | no (`internal/`) | TLS config | none | `MaxConcurrentStreams` | none | none | last commit 2025-05-12 |
| `smallstep/step-sds` | (c), minor | Apache-2.0 | application | mTLS client identity or fingerprint | none | none | logs `error_detail` | logs | commit 2026-11-24 |
| `emissary-ingress/emissary` `pkg/ambex` | (d) | Apache-2.0 | application | none (`grpc.NewServer()`) | none | update rate limit by memory | none | none | active |
| `envoyproxy/java-control-plane` | (b) for Java only | Apache-2.0 | yes (Java) | none seen | none seen | none seen | none seen | callbacks | active, `v1.0.55` |
| `rust-control-plane` (personal-account repository) | (d) | none declared | Rust crate | none seen | none seen | none seen | none seen | none seen | last commit 2022-12-29 |
| `envoyproxy/xds-relay` | (d) | Apache-2.0 | application | not examined | not examined | not examined | not examined | not examined | last commit 2022-03-30 |
| `sovereign` (personal-account repository, Python) | (d) | Apache-2.0 (file header) | Python application | not examined | n/a | n/a | n/a | n/a | commit 2026-01-22 |
| Higress, Kuadrant, Agent Router (formerly Envoy AI Gateway), built-on-envoy, `solo-io/wasm`, `istio-ecosystem/wasm-extensions`, `envoyproxy/dynamic-modules-examples` | (d) for the serving plane | Apache-2.0 | n/a | n/a | n/a | n/a | n/a | n/a | see below |

The notes differ on how to count CKO's metrics. The prior-art note says "about 23 series"; the CKO note counts 23 metric families that export 67 fixed series per replica plus one per published Engine (`cko@537838d: docs/content/reference/metrics-cardinality.md:70-72`).

### The four nearest neighbours each miss a different part

| Neighbour | What it offers | Why it is not a drop-in | Evidence |
|---|---|---|---|
| CKO `internal/xds` | Authentication, per-resource authorization, limits, NACK backoff, metrics, readiness, one TLS listener for ECDS and the Wasm asset | Lives under `internal/`; tied to `wafv1alpha1.Engine`; scope is streaming SotW ECDS, one explicit resource per stream, no wildcard, no delta, no ADS | `cko@537838d: internal/xds/auth.go:83-126, 385-519`; `internal/xds/authorize.go:96-128, 161, 380`; `internal/xds/limits.go:123-141`; `design/002-ecds-rule-distribution.md` |
| Kuma | A callbacks chain and adapters (`CallbacksChain`, `AdaptCallbacks`, `AdaptDeltaCallbacks`), a `SingleTypeSnapshot`, NACK backoff, stats callbacks, a TokenReview authenticator | The stats file imports Kuma core packages; authentication is bound to Kuma's resource model; Kuma replaces go-control-plane with its own fork, and Go ignores `replace` directives of dependencies, so a consumer would have to repeat the replacement (inference) | `kuma@6d104cc: pkg/util/xds/v3/callbacks_chain.go:12`; `pkg/util/xds/v3/single_type_snapshot.go:15-30`; `pkg/xds/server/callbacks/nack_backoff.go:19-46`; `pkg/xds/auth/interfaces.go:11-15`; `go.mod:299-302` |
| Diderot | Request and response rate limits, a maximum delta response size, a stats handler whose `RequestReceived` event carries `IsNACK` | Its own protocol implementation (`ADSServer`), ADS only; depends on go-control-plane `v0.13.4` for protos only; no authentication or TLS; adopting it changes the base layer | `diderot@2f8065ae: server.go:26-44, 84-127, 220-254, 411-425, 444-475`; `stats/server/server_stats.go:22-30` |
| `go-envoy-xds` | NACK freezes the stream; `ResyncAfterNack` waits `initial` and doubles up to `maxWait`; a `Metrics` interface; a `ConfigFor(ctx, node)` hook | New, 0 stars; its README and usage guide do not mention authentication, TLS or ECDS | `go-envoy-xds@19a7460a: README.md`; `docs/USAGE.md`; `api.go:121-148` |

Diderot's consumer interface `ResourceLocator.Subscribe(streamCtx, typeURL, resourceName, handler)` is, in the prior-art note's reading, a natural place for per-resource authorization. The Diderot documentation tells users to write their own gRPC stream interceptor for authentication (`diderot@2f8065ae: server.go:444-475`).

`solo-io/solo-kit` has a generic xDS server and cache for arbitrary resource types, derived from go-control-plane, with a `Callbacks` interface and nothing else (`solo-kit@6a940404: pkg/api/v1/control-plane/server/generic_server.go:1, 52-95`). `envoyproxy/java-control-plane` implements the ECDS service base class and has no file whose name suggests authentication or limits (`java-control-plane@16af3a6d: server/src/main/java`).

### Application-internal servers show what each project wrote for itself

| Project | Relation to ECDS | Serving-plane code it wrote | Evidence |
|---|---|---|---|
| Envoy Gateway | Registers ADS, SDS, CDS, EDS, LDS, RDS and RTDS; ECDS is not registered and not used | Default mutual TLS; in gateway-namespace mode server TLS plus a TokenReview interceptor that requires the token's pod name to equal the xDS node ID; `MaxRecvMsgSize`, keepalive enforcement, randomised `MaxConnectionAge`; NACK counter `xds_nack_total` and a log line | `gateway@4b0f61c: internal/xds/runner/runner.go:130, 165-167, 209-211, 226-242, 247-248, 291-297`; `internal/crypto/cert_load.go:38-39, 51`; `internal/xds/server/kubejwt/jwtinterceptor.go:47-94`; `internal/xds/cache/metrics.go:27-28` |
| kgateway | Registers EDS, CDS, RDS, LDS, ADS; ECDS is not registered | A stream interceptor using Istio's `security.Authenticator` and `tokenreview` packages with audience `kgateway`; role derived from the authenticated ServiceAccount; a cache wrapper that parks NACKed watches; six auth and reject metrics | `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:48-65, 347-351, 372-389`; `pkg/kgateway/setup/authn.go:10-11, 23`; `pkg/krtcollections/uniqueclients.go:170-171, 263-270`; `pkg/kgateway/setup/cache_watch_policy.go:39-52, 133-141` |
| Cilium | Own protocol implementation in `pkg/envoy/xds`; a second one, `pkg/envoy/xdsnew`, on go-control-plane's `SnapshotCache` | ACK and NACK tracking per node; `xdsnew` "retains sparse rollback state for caller failures and Envoy NACKs"; transport security is a Unix domain socket with mode 0660 | `cilium@282a1186: pkg/envoy/xds/doc.go:4-8`; `pkg/envoy/xds/ack.go:540, 668`; `pkg/envoy/xdsnew/design.md:1-20`; `pkg/envoy/xds_server_ads.go:161-179`; `pkg/envoy/grpcnew.go:41` |
| Istio | Serves ECDS over ADS only; no file calls `RegisterExtensionConfigDiscoveryServiceServer` | A small shared stream layer `pkg/xds` used inside Istio only; authentication and authorization live in pilot | `istio@a68857f: pkg/xds/server.go:222, 235, 296, 353, 464`; `pilot/pkg/xds/auth.go:35, 43, 76-82`; `pilot/pkg/xds/ecds.go:78` |
| SPIRE agent | Serves SDS directly to Envoy beside another control plane | A hand-written handler that imports only go-control-plane protos; authentication by Unix socket peer credentials and workload attestation | `spire@7b3b507a: pkg/agent/endpoints/sdsv3/handler.go:15-18, 41-49, 96-102, 151-154, 256`; `pkg/agent/endpoints/endpoints.go:125-136` |
| `smallstep/step-sds` | SDS server | `validateRequest` checks the TLS peer against an authorized identity or fingerprint | `step-sds@5b41bf91: sds/service.go:57-75, 251-262` |
| aeraki | RDS-only server beside Istio on go-control-plane | TLS credentials and `MaxConcurrentStreams` | `aeraki@56e4de0f: internal/xds/server.go:25-76` |
| Consul | Own delta implementation | ACL token authentication, ACL recheck on every request and response, session limiter; source is BUSL-1.1 | `consul@f0d9b47d: agent/xds/server.go:1-2, 311-338`; `agent/xds/delta.go:203-215, 348, 776-784` |
| Contour | go-control-plane server nearly as-is | gRPC metrics by grpc-prometheus, TLS options, an `--insecure` flag | `contour@86bd3ae1: internal/xds/server.go:24-45`; `cmd/contour/serve.go:160, 915-926` |
| Emissary `ambex` | go-control-plane ADS | Started with a bare `grpc.NewServer()` | `emissary@1d2efd69: pkg/ambex/main.go:214-217` |

The Istio agent's code assumes istiod is the ECDS server. Its comment reads: "This needs update to support per resource versioning, in case istiod changes its behavior, or a different ECDS server is used." (`istio@a68857f: pkg/istio-agent/xds_proxy.go:103-112, 464, 517`).

The Cilium references differ between notes because Cilium has two servers. The prior-art note cites `pkg/envoy/xds_server_ads.go:161-179` and `pkg/envoy/grpcnew.go:41`; the security note cites `cilium@282a118: pkg/envoy/xds_server.go:287-305` and `pkg/envoy/grpc.go:40`. Both describe a Unix socket with mode 0660 and no gRPC credential.

Vault and cert-manager: the prior-art note found no xDS server in either and did not search their repositories. UNVERIFIED. `openservicemesh/osm` is archived (pushed 2023-07-11) and its xDS authentication was not read. UNVERIFIED.

### The same four pieces were written again in at least seven projects

The prior-art note concludes that at least seven projects on go-control-plane wrote their own authentication, NACK handling, metrics or limits: Envoy Gateway, kgateway, Kuma, Cilium, Contour, Clutch and CKO. Four more did the same on their own protocol implementations.

| Piece | Who wrote it on go-control-plane | Who wrote it on another base | Evidence |
|---|---|---|---|
| Proxy authentication | Envoy Gateway (TokenReview interceptor or mutual TLS), kgateway (TokenReview through Istio packages), Kuma (authentication callbacks with a TokenReview authenticator), CKO (TokenReview with cache and revalidation) | Istio, Consul (ACL tokens), SPIRE (peer attestation), step-sds (client certificates) | `gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:37-70`; `kgateway@bb9b486: pkg/kgateway/setup/authn.go:10-11, 23`; `kuma@6d104cc: pkg/xds/auth/callbacks.go:47-132`; `pkg/xds/auth/k8s/authenticator.go:37-90`; `cko@537838d: internal/xds/auth.go:83-126` |
| Authorization of what a proxy may receive | Envoy Gateway (pod name equals node ID), kgateway (role from the authenticated ServiceAccount), CKO (each requested resource name) | Istio (identity's namespace) | `gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:65-70`; `kgateway@bb9b486: pkg/krtcollections/uniqueclients.go:170-171`; `cko@537838d: internal/xds/authorize.go:380`; `istio@a68857f: pilot/pkg/xds/auth.go:76-82` |
| Metrics | Kuma stats callbacks, Envoy Gateway `xds_nack_total` and stream metrics, kgateway auth and reject metrics, Cilium ACK and NACK counters, Contour gRPC metrics, CKO | Istio | `kuma@6d104cc: pkg/util/xds/stats_callbacks.go:105-169`; `gateway@4b0f61c: internal/xds/cache/metrics.go:11-35`; `cilium@282a1186: pkg/envoy/xdsnew/callbacks/nack.go:105`; `cko@537838d: internal/xds/metrics.go:65-162` |
| Limits | Envoy Gateway (message size, keepalive, connection age), Kuma and kubewaf (`MaxConcurrentStreams` 1,000,000), kgateway (`MaxRecvMsgSize` = `math.MaxInt32`), CKO (per-identity, per-source and global stream limits) | Istio request rate limiter, Consul session limiter, Diderot rate limits | `gateway@4b0f61c: internal/xds/runner/runner.go:130, 209-211`; `kuma@6d104cc: pkg/dp-server/server/server.go:34, 71`; `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:371`; `cko@537838d: internal/xds/limits.go:123-141` |
| Callback chaining | Kuma `CallbacksChain`, Cilium `ChainedCallbacks`, kgateway `chainCallbacks` | none | `kuma@6d104cc: pkg/util/xds/v3/callbacks_chain.go:12`; `cilium@282a1186: pkg/envoy/grpcnew.go:98-99`; `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:322` |

NACK handling alone has five independent retry implementations with different delays, plus two projects that only count.

| Project | NACK behaviour | Evidence |
|---|---|---|
| Kuma | Fixed sleep before the next response; setting `kuma_xds_server_nack_backoff` | `kuma@6d104cc: pkg/xds/server/callbacks/nack_backoff.go:33-46`; `pkg/config/xds/config.go:29` |
| kgateway | Park the watch, retry after 1 s doubling to 1 min | `kgateway@bb9b486: pkg/kgateway/setup/cache_watch_policy.go:39-52, 133-141` |
| CKO | Exponential, capped at 30 s, never gives up | `cko@537838d: internal/xds/server.go:49-53, 997-1006` |
| Cilium `xdsnew` | Roll the cache back to the accepted state | `cilium@282a1186: pkg/envoy/xdsnew/design.md:1-20` |
| `go-envoy-xds` | Freeze the stream, resync after 1 min doubling to 30 min (example values) | `go-envoy-xds@19a7460a: docs/USAGE.md` |
| Envoy Gateway | Counter and log only | `gateway@4b0f61c: internal/xds/cache/snapshotcache.go:256-263` |
| Clutch | Counter only | `clutch@b0bb7a16: backend/module/chaos/experimentation/xds/xds.go:170` |

Because the implementations disagree on policy (sleep, park, roll back, freeze), the prior-art note infers that NACK policy is a point where a library would need configurability, not one hard-coded answer.

Authentication converges on one recipe in four projects: ServiceAccount token, TokenReview, then bind the token's identity to what the proxy may request. The note calls this the part most worth standardising (inference).

Limits are the weakest area in existing code: two projects effectively disable the stream limit and one disables the message size limit (inference from the table above).

### Every project found serving ECDS either hardened it alone or shipped it open

The prior-art note ran GitHub code searches on 2026-12-08 for `RegisterExtensionConfigDiscoveryServiceServer`, `"StreamExtensionConfigs(stream"`, `'resource.ExtensionConfigType' NewSnapshot`, `'resource.ExtensionConfigType' NewLinearCache` (no results), and the Rust, TypeScript, Java, Kotlin, Scala and Python equivalents. Generated stubs and vendored copies are excluded.

| Project | What it uses ECDS for | Notes |
|---|---|---|
| `envoyproxy/go-control-plane` | Library implementation | See section 2 |
| CKO | WAF rules for a Wasm filter, beside Istio | Hardened, `internal/` |
| `kubewaf-io/kubewaf` | Wasm WAF filter configs for Envoy Gateway, Istio, Cilium | Not hardened, `internal/` |
| `tetratelabs/wasmxds` | Wasm extension configs from a `WasmExtension` CRD | 2020, go-control-plane `v0.9.7`; the upstream repository returns 404 and a third-party copy remains |
| `lyft/clutch` | Fault injection configs (ECDS) and runtime (RTDS) for chaos experiments | Archived |
| `apache/dubbo-go-pixiu` and its admin and samples repositories | Registers every xDS service including ECDS for the Pixiu gateway | Not an Envoy add-on |
| `istio/proxy` | Test driver only | `istio_proxy@82aba31: test/envoye2e/driver/xds.go:60`; `test/envoye2e/driver/extensionserver.go:48` |
| `ecds-fault-poc` (personal-account repository) | Proof of concept, 2020, no licence | Not read |
| `xds-backend` (personal-account repository) | `internal/filexds/filexds.go` registers ECDS | Purpose of that file UNVERIFIED |
| Five general control planes or test servers that include the ECDS type (two under personal accounts, plus `feature-id/envoy-control-plane`, `protoconf/protoconf-xds`, `grpc/test-infra`) | General | Not read; UNVERIFIED beyond the search hit |
| `envoyproxy/java-control-plane` | Library implementation (Java) | See above |
| `rust-control-plane` (personal-account repository) | Library implementation (Rust) | Dormant, no licence |

kubewaf shows what an operator ships when no library exists (inference in the prior-art note). Its ECDS server is a plaintext `grpc.NewServer` with keepalive and `grpcMaxConcurrentStreams = 1000000`, `serverv3.NewServer(ctx, c, nil)` with no callbacks, a `constHasher` so "every Envoy shares one snapshot", and no credentials option (`kubewaf@6d4cabc1: internal/dataplane/ecds/server.go`).

Clutch registers RTDS and ECDS servers built on go-control-plane and counts stream errors with tally (`clutch@b0bb7a16: backend/module/chaos/experimentation/xds/xds.go:140-149, 170`; `backend/module/chaos/experimentation/xds/ecds_server.go:24-38`).

### Extension-distribution projects avoid a second xDS server when the host API suffices

| Project | How it delivers extension configuration | Evidence |
|---|---|---|
| Kuadrant operator | Serves the Wasm binary over HTTP (h2c) at `GET /plugin.wasm` and injects the filter with an Istio `EnvoyFilter` or an Envoy Gateway `EnvoyExtensionPolicy`; a code search for `ConfigDiscovery` returned nothing | `kuadrant-operator@e014132a: internal/controller/wasm_server.go:45-85`; `internal/controller/istio_extension_reconciler.go:43, 119`; `internal/controller/envoy_gateway_extension_reconciler.go:45, 113` |
| Higress | Delivers a filter config over ECDS through its own Istio-based control plane: `config_source: ads` plus an `EXTENSION_CONFIG` patch | `higress@fb29bf5e: pkg/ingress/kube/configmap/mcp_server.go:127-139, 228-232, 495` |
| Envoy Gateway | Wasm modules reach proxies over HTTP(S) from the controller on port 18002 at a salted "unguessable" path; extensions go through `EnvoyExtensionPolicy` (`wasm`, `extProc`, `lua`, `dynamicModule`) | `gateway@4b0f61c: internal/wasm/httpserver.go:26, 35, 62, 175-229, 234`; `api/v1alpha1/envoyextensionypolicy_types.go:82, 89, 96, 107` |
| built-on-envoy | A marketplace and the `boe` CLI with no xDS server; ECDS appears only as a manifest field and as a file written to a path (filesystem ECDS) | `built-on-envoy@97761dbb: go.mod:7`; `extensions/manifest.schema.json:279-315`; `extensions/composer/mcp-openapi/ecds.go` |

The notes disagree on Kuadrant. The use-cases note records "how Kuadrant delivers configuration to its Wasm shim on Istio and Envoy Gateway was not confirmed (UNVERIFIED)". The prior-art note read the operator at `e014132a` and cites the files above for binary delivery and filter injection.

The prior-art note infers a pattern. Projects that can push configuration through the host control plane's own API or a file avoid a second xDS server. Operators that must deliver large or secret configuration without that path (CKO, kubewaf, wasmxds, Clutch) each wrote their own ECDS server.

### Upstream was asked for NACK handling four times and merged none of it

The prior-art note found no proposal in go-control-plane for authentication, authorization, TLS, stream limits or server metrics. Its issue searches for those terms returned only ext_authz protos, releases and build problems.

| Item | State on 2026-12-08 | Subject | Outcome |
|---|---|---|---|
| ([#46](https://github.com/envoyproxy/go-control-plane/issues/46)) | Closed by the stale bot 2021-04-13 | "Avoid repeated push of rejected configuration" (2018) | No change; a contributor noted there is no server-side rate limiter hook |
| ([#582](https://github.com/envoyproxy/go-control-plane/issues/582)) | Closed as stale, no maintainer answer | "Should error_detail be used to detect NACK?" (2022) | Never decided |
| ([PR #794](https://github.com/envoyproxy/go-control-plane/pull/794)) | Closed as stale 2023-11-16 | `OnStreamResponseNacked` callbacks | A contributor asked whether the right approach is "to actually remove the invalid configuration from the cache" |
| ([#962](https://github.com/envoyproxy/go-control-plane/issues/962)) | Closed as not planned | "Resource is constantly re-sent if NACKed" (2024, from gRPC-Go) | A maintainer answered that some NACKs succeed on retry and "this change of behavior can be impactful for users" |
| ([PR #1605](https://github.com/envoyproxy/go-control-plane/pull/1605)) | Open since 2026-12-05 | TTLs and NACK recovery for delta xDS | Depends on #1598 and #1596; delta only |
| ([#1471](https://github.com/envoyproxy/go-control-plane/issues/1471)) | Closed as not planned 2026-11-07 | Custom resource types in the snapshot cache | Closed after stale-bot cycles despite support from an xDS API shepherd |
| ([#500](https://github.com/envoyproxy/go-control-plane/issues/500)) | Open since 2021 | "What would a reference implementation control plane look like?" | No outcome; the project has no higher layer |

The maintainers keep policy out of the library, which matches the README scope. A separate library on top is consistent with that position and does not compete with upstream work (inference in the prior-art note).

The stale bot closes proposals within about 37 days of silence. Absence of a merged feature therefore does not prove that maintainers rejected it on merit (inference in the same note).

ECDS support itself was added in 2020 and 2021 ([PR #379](https://github.com/envoyproxy/go-control-plane/pull/379); [PR #400](https://github.com/envoyproxy/go-control-plane/pull/400)), and [PR #1566](https://github.com/envoyproxy/go-control-plane/pull/1566), merged 2026-09-23, orders `ExtensionConfig` between `Listener` and `Route` in ADS.

### Control planes that adopted go-control-plane's cache all wrapped, forked or patched it

| Project | Use of go-control-plane server and cache | What it added or changed | Evidence |
|---|---|---|---|
| Istio | None; requires only the `envoy` and `contrib` proto modules | Own server in `pkg/xds`; its design notes say requests, ACKs and NACKs "are not clearly distinguished in the API" | `istio@a68857f046: go.mod:26-27`; `pkg/xds/server.go:63, 133, 353`; `architecture/networking/pilot.md:131` |
| Cilium | Own implementation by default; go-control-plane in the ADS modes | `pkg/envoy/xdsnew` "extends go-control-plane's SnapshotCache" with an "Accepted" view of what Envoy acknowledged | `cilium@282a1186b9: pkg/envoy/cell.go:131-153`; `pkg/envoy/grpcnew.go:34`; `pkg/envoy/xdsnew/design.md:5-8, 20-24` |
| Consul | None in production code; only a test SDS server imports it | Own `DeltaAggregatedResources` with its own resource hashing | ([agent/xds/delta.go](https://github.com/hashicorp/consul/blob/main/agent/xds/delta.go)) |
| Kuma | Server and cache, through a fork one commit ahead | Own `ResourceSnapshot`, own `NodeHash`, callback chains and tenancy callbacks | `kuma@6d104ccd97: go.mod:18-19, 299-302`; `pkg/xds/server/v3/components.go:69-74`; `pkg/kds/server/tenant_callback.go:17-55` |
| Contour | Both, nearly as-is, over a `MuxCache` of a `SnapshotCache` and a `LinearCache` | TLS from its own gRPC options | ([cmd/contour/serve.go](https://github.com/projectcontour/contour/blob/main/cmd/contour/serve.go)) |
| Envoy Gateway | Both, wrapped | A cache that tracks nodes per stream; the source calls it "a little bit hacky" and a "nasty wrapper hack" | `envoy-gateway@4b0f61cdba: internal/xds/cache/snapshotcache.go:42-50, 144-147, 172-209, 293-331` |
| kgateway | Both, heavily wrapped | A `watchPolicy` that stops the NACK spin, answers reconnects against an empty cache and forces EDS re-sends | `kgateway@bb9b486bbd: pkg/kgateway/setup/cache_watch_policy.go:39-78` |

The go-control-plane note infers the reasons for Istio and Consul from code structure, not from a quoted statement. Consul's stated reason was not found (UNVERIFIED as a stated reason).

Every project that adopted the cache ended up writing the same three things: a per-stream or per-node bookkeeping layer in callbacks, a NACK policy, and transport security (inference in the go-control-plane note). That is the scope the proposed library would cover.

### No standard for delegating part of xDS to a third-party server is implemented

`cncf/xds` holds three proposals: TP1 "xds-transport-next" (`xdstp://`), TP2 on dynamically generated cacheable resources, and TP3 on error propagation, with a last commit on 2026-02-02 ([cncf/xds proposals](https://github.com/cncf/xds/tree/dba9d589/proposals)). The content of TP3 was not read.

Envoy's bootstrap fields for resolving `xdstp://` authorities to config sources, `config_sources` and `default_config_source`, are marked `[#not-implemented-hide:]` (`envoy@b45fd5c1: api/envoy/config/bootstrap/v3/bootstrap.proto:362-379`). Filter ECDS does not use the `xdstp://` resolver at all (`envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:105`).

The delegation mechanism that works today is per extension: `ExtensionConfigSource` carries its own `config_source`, an optional `default_config`, and a required list of permitted `type_urls` (`envoy@b45fd5c1: api/envoy/config/core/v3/config_source.proto:274-303`). This is the mechanism the library's consumers depend on (inference in the prior-art note).

Issue searches for `external ECDS server` and `third-party xDS server delegate` in `istio/istio`, `extension config discovery` and `external xDS server` in `envoyproxy/gateway`, `xDS extension` in `kubernetes-sigs/gateway-api`, and `xdstp federation` in `envoyproxy/envoy` returned nothing (GitHub issue search, 2026-12-08).

### The absence claim has stated limits

GitHub code search covers indexed default branches only and excludes forks, so private or unindexed ECDS servers cannot be ruled out. GitLab, Bitbucket and vendor-internal code were not searched.

The number of external importers of Kuma's and Diderot's packages could not be read from pkg.go.dev. Envoy Slack, the go-control-plane community meeting notes and mailing lists were not searched, and pull requests #1596 and #1598 were not read.

Recap: nothing importable offers a hardened ECDS serving plane, CKO is the only complete implementation, and authentication, NACK handling, metrics and limits were each rebuilt several times with diverging choices.

## 4/9 — Only Istio has a proven attachment path, and WAF rules are the only demonstrated consumer

### Envoy sets the same conditions for every attachment

Envoy documents ECDS as the mechanism for "systems that are more appropriately split from the primary control plane such as WAF, fault testing, etc." (`envoy@b45fd5c1a6: docs/root/intro/arch_overview/operations/dynamic_configuration.rst:119-122`). The conditions below hold whichever control plane owns the proxy.

| Condition | Consequence for a third-party server | Evidence |
|---|---|---|
| A non-ADS config source cannot use `AGGREGATED_GRPC` or `AGGREGATED_DELTA_GRPC` ("Unsupported config source AGGREGATED_GRPC") | The server is reached with `GRPC` or `DELTA_GRPC`, never ADS | `envoy@b45fd5c1: source/common/config/subscription_factory_impl.cc:89, 91` |
| "A single ADS stream is available per Envoy instance" | The host control plane keeps ADS | `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:835` |
| With `envoy_grpc`, the cluster "must have a statically defined non-EDS cluster"; the primary set is filled only from `bootstrap.static_resources.clusters` | An `envoy_grpc` attachment needs a static cluster in the Envoy bootstrap; a cluster added through CDS does not pass the check | `envoy@b45fd5c1a6: source/common/config/utility.cc:123-134, 136-167`; `source/common/upstream/cluster_manager_impl.cc:395-405` |
| SDS skips that check | An SDS cluster may come from CDS | `envoy@b45fd5c1a6: source/common/config/subscription_factory_impl.cc:80-84` |
| With `google_grpc` there is no cluster to check | A `google_grpc` attachment needs no bootstrap change | `envoy@b45fd5c1a6: source/common/config/utility.cc:159-167` |
| Each non-ADS subscription creates its own mux and its own gRPC stream | N filter names mean N streams to the server (inference) | `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_subscription_factory.cc:37-74` |
| A subscription always asks for exactly one name; there is no wildcard | "One resource per stream" is what Envoy sends | `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:112-117` |
| `ExtensionConfigSource` requires `config_source` and at least one `type_urls` entry; `default_config` and `apply_default_config_without_warming` are optional | The attachment declares which types the server may send and what applies when nothing arrives | `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:286-302` |

How each control plane exposes bootstrap changes for a static cluster is UNVERIFIED in the Envoy note.

Whether Envoy shares one gRPC stream between two filters that reference the same third-party config source was not verified in code. "One stream per filter name" is the use-cases note's reading of the factory code.

### ECDS covers eight extension points, and a missing config fails closed

| Extension point | API field | Added in | Evidence (`envoy@b45fd5c1a6`) |
|---|---|---|---|
| HTTP filters in the HTTP connection manager | `HttpFilter.config_discovery` | 1.16.0 | `changelogs/1.16.0.yaml:546-549` |
| TCP listener filters | `ListenerFilter.config_discovery` | 1.23.0 | `changelogs/1.23.0.yaml:304-307` |
| Downstream network filters | `listener.v3.Filter.config_discovery` | 1.28.0 | `changelogs/1.28.0.yaml:279-281` |
| Upstream network filters | `cluster.v3.Filter.config_discovery` | 1.28.0 | `changelogs/1.28.0.yaml:317-319` |
| QUIC listener filters | the same `ListenerFilter` field | 1.28.0 | `changelogs/1.28.0.yaml:306-309` |
| Upstream HTTP filters | `HttpFilter.config_discovery` | before 1.28; exact release UNVERIFIED; crash fixes in 1.28.0 and 1.40.0 | `changelogs/1.28.0.yaml:160-162`; `changelogs/1.40.0.yaml:901-912` |
| Composite filter action | `DynamicConfig.config_discovery` | 1.29.0 | `changelogs/1.29.0.yaml:209-212` |
| UDP session filters (`udp_proxy`) | `SessionFilter.config_discovery` | 1.32.0 | `changelogs/1.32.0.yaml:400-403` |
| Bootstrap dynamic modules | the module calls `subscribe_ecds` | `main` only, merged 2026-11-21 | `docs/root/configuration/other_features/bootstrap_extensions/dynamic_modules.rst:302-347` |
| UDP listener filters | not supported | n/a | `source/common/listener_manager/listener_manager_impl.cc:230-234` |
| Access loggers and other bootstrap extensions | not supported (open requests) | n/a | ([envoy #12893](https://github.com/envoyproxy/envoy/issues/12893); [envoy #18011](https://github.com/envoyproxy/envoy/issues/18011)) |

Without a default, "the extension is disabled … a filter chain with a disabled extension filter rejects all incoming streams" (`envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:275-285`). The effect differs per filter type.

| Filter type | Effect while the config is missing | Evidence (`envoy@b45fd5c1a6`) |
|---|---|---|
| HTTP | A `MissingConfigFilter` sends a local 500 and sets the `NoFilterConfigFound` response flag | `source/common/http/filter_chain_helper.cc:37-43` |
| Network | The connection is closed and `network_extension_config_missing` is incremented | `source/common/listener_manager/listener_impl.cc:1208-1213` |
| TCP and QUIC listener | The socket is closed and `extension_config_missing` is incremented | `source/common/listener_manager/listener_impl.cc:1220-1244` |
| UDP session | The session is removed (`session_filter_config_missing`) | `source/extensions/filters/udp/udp_proxy/udp_proxy_filter.cc:306` |
| Composite dynamic config | 500 | `source/extensions/filters/http/composite/action.cc:34` |

The parent resource warms until the first answer, a rejection, or the fetch timeout. `initial_fetch_timeout` defaults to 15 s, and 0 means wait forever (`envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:260-267`; `source/common/config/utility.cc:205-209`).

`default_config` is the only fail-open lever a delegating control plane has. Without it, an unreachable second server at first load means 500s after `initial_fetch_timeout` (inference in the Envoy note).

Per-route configuration (`typed_per_filter_config`) lives in RDS, so ECDS delivers only the listener-level filter config and a second server cannot own per-route overrides (inference; `envoy@b45fd5c1a6: api/envoy/config/route/v3/route_components.proto:180, 376, 580`).

### CKO's `EnvoyFilter` is the one reference pattern that has run

CKO renders one Istio `EnvoyFilter` per Engine with two patches (`cko@537838d: internal/controller/engine_controller_envoyfilter.go:189-231, 365-421`). The first patch is the generic contract; the second is Wasm-specific.

| Element | Value in CKO | Generic or consumer-specific | Evidence (`cko@537838d: internal/controller/engine_controller_envoyfilter.go`) |
|---|---|---|---|
| HTTP filter patch | `applyTo: HTTP_FILTER`, context `GATEWAY`, `INSERT_BEFORE` the router; the filter `name` equals the ECDS resource name | Generic | `:206-231` |
| `config_source.api_config_source` | `api_type: GRPC`, `transport_api_version: V3`, `set_node_on_first_message_only: true`, one `grpc_services` entry | Generic | `:403-405` |
| `type_urls` | The Wasm HTTP filter and the RBAC HTTP filter | Consumer | `:73-74, :415` |
| `default_config` | An RBAC filter with no policies; action `ALLOW` denies everything (fail closed), action `DENY` allows everything (fail open); applied with `apply_default_config_without_warming: true` | Consumer | `:380-389` |
| gRPC service | `google_grpc`, not `envoy_grpc`; an `envoy_grpc` fallback cluster is deliberately omitted | Generic | `:190, :423-462` |
| Target | `<service>.<namespace>.svc.cluster.local`, port 18080 | Generic | `cko@537838d: cmd/manager/main.go:272-275` |
| Channel credentials | `ssl_credentials.root_certs` with the CA PEM inline | Generic | `:423-462` |
| Call credentials | `from_plugin` `FileBasedMetadataConfig` reading `/var/run/secrets/kubernetes.io/serviceaccount/token`, `header_key: authorization`, `header_prefix: "Bearer "`; `credentials_factory_name: envoy.grpc_credentials.file_based_metadata` | Generic | `:66-68, :75-77, :369-375` |
| Receive limit | `channel_args` `grpc.max_receive_message_length` = 16,777,216 | Generic; must agree with the server's `MaxMessageBytes` | `:71` |
| Module fetch cluster | `STRICT_DNS` cluster `coraza_wasm`, TLS 1.3 only, inline `trusted_ca`, SAN matcher | Wasm-specific | `:303-363` |
| Scope | `targetRefs` to the Gateway; rendering fails closed when no target selector can be derived | Generic | `:180-185, :242-248` |

The 16 MiB receive limit in the proxy config and `MaxMessageBytes` on the server are two independent constants today (`cko@537838d: internal/controller/engine_controller_envoyfilter.go:71`; `internal/xds/limits.go:40`). They must agree, so this is a place where the two sides can drift (inference in the CKO note).

CKO's code comment states that the default `GoogleGrpc` credentials factory "silently drops the from_plugin token", which is why it names the factory explicitly (`cko@537838d: internal/controller/engine_controller_envoyfilter.go:75-77`). This is a CKO claim, UNVERIFIED against Envoy source.

### On Istio the agent is bypassed, so its Wasm conveniences and protections do not apply

The Istio agent's xDS proxy registers only the Aggregated Discovery Service on a Unix socket (`istio@a68857f046: pkg/istio-agent/xds_proxy.go:673-687`). ECDS interception happens only inside the handler for responses from that upstream ADS stream (`istio@a68857f046: pkg/istio-agent/xds_proxy.go:481-541`).

An ECDS subscription whose `config_source` names another gRPC service therefore does not pass through the agent. The Istio note derives this from structure; it was not tested on a running proxy.

Bypassing the agent has consequences (inference in the Istio note): no remote-to-local Wasm rewrite, no pull-secret handling, no automatic RBAC substitution on fetch failure, and no `ISTIO_META_*` stripping. The third-party server must provide fail-closed behaviour itself through `default_config`.

Within istiod, `config_discovery` is produced in exactly one place, and no code was found that inspects or rewrites a `config_discovery` block supplied through an `EnvoyFilter` (`istio@a68857f046: pilot/pkg/networking/core/extension/extensionfilter.go:112-123`).

No `istio/istio` issue or pull request about external or third-party ECDS sources was found. The queries "external ECDS", "config_discovery EnvoyFilter", "third-party xDS", "ECDS api_config_source", "secondary xds server" and "file_based_metadata" all returned nothing. Maintainers' position is therefore unknown; GitHub Discussions, Slack and design documents were not searched.

`applyTo: EXTENSION_CONFIG` is a different integration: it makes istiod serve the ECDS resource from the patch and does not point Envoy at another server (`istio@a68857f: pilot/pkg/networking/core/envoyfilter/extension_configuration_patch.go:28-34`).

In ambient mode a third-party ECDS source can attach only at a waypoint or gateway (inference). ztunnel registers handlers for exactly two non-Envoy types and has one control-plane address setting, `XDS_ADDRESS` ([ztunnel `src/xds/types.rs`](https://github.com/istio/ztunnel/blob/master/src/xds/types.rs); [ztunnel `src/config.rs`](https://github.com/istio/ztunnel/blob/master/src/config.rs)). `EnvoyFilter` on waypoints requires `targetRefs` ([EnvoyFilter reference](https://istio.io/latest/docs/reference/config/networking/envoy-filter/)).

### Attachment per control plane: one proven path, three expressible but untested, four with no usable API

| Control plane | API that can express the attachment | Status in the latest release | Can add the cluster? | Credential the proxy can present | Verdict in the use-cases note |
|---|---|---|---|---|---|
| Istio 1.32 | `EnvoyFilter` (`HTTP_FILTER`, `CLUSTER`, `BOOTSTRAP` patches) | `networking.istio.io/v1alpha3`, release channel "extended" | Yes | ServiceAccount token file; `file_based_metadata` compiled in | Works; proven by the first consumer. POSSIBLE-UNSUPPORTED in the sense that Istio does not test this use |
| OpenShift Service Mesh 3.x | The same `EnvoyFilter` | Developer Preview; unsupported unless explicitly documented | Yes | UNVERIFIED for the vendor's proxy image | POSSIBLE-UNSUPPORTED |
| Google Cloud Service Mesh (managed) | `EnvoyFilter` subset | Only `HTTP_FILTER`, four named filter types | No | n/a | Not possible |
| Envoy Gateway 1.10 | `EnvoyPatchPolicy` (JSONPatch on xDS), or an Extension Server | `v1alpha1`, disabled by default, documented as permanently unstable | Yes | No token by default; an Envoy Gateway-audience token only in gateway-namespace mode; an Envoy Gateway-issued client certificate | POSSIBLE-UNSUPPORTED |
| kgateway 2.5 | None | n/a | n/a | Projected token with audience `kgateway` | Not possible through a user API |
| Cilium 1.20 | `CiliumEnvoyConfig` (whole Listener and Cluster resources) | `cilium.io/v2`, "implementation detail", cluster-admin only | Yes | `file_based_metadata` not compiled in | POSSIBLE-UNSUPPORTED, UNVERIFIED end to end |
| Contour 1.33 | None | n/a | n/a | n/a | Not possible |
| Consul | None (`property-override` edits fields only) | n/a | No | n/a | Not possible |
| Kuma | `MeshProxyPatch` | `v1alpha1` policy | Yes | Dataplane token file; Kuma itself uses `file_based_metadata` | POSSIBLE-UNSUPPORTED, UNVERIFIED end to end |
| Agent Router (formerly Envoy AI Gateway) | Inherits Envoy Gateway | See Envoy Gateway | See Envoy Gateway | See Envoy Gateway | Same as Envoy Gateway |
| agentgateway | None; not Envoy | n/a | n/a | n/a | Not applicable |

The use-cases note ran no attachment beyond what the first consumer already tested. The Envoy Gateway, Kuma and Cilium rows mean "the API can express it", not "it works".

| Control plane | Key evidence |
|---|---|
| Istio | `EnvoyFilter` is `v1alpha3` with `applyTo` values including `HTTP_FILTER`, `CLUSTER`, `EXTENSION_CONFIG` and `BOOTSTRAP` (`istio-api@0b6d841: networking/v1alpha3/envoy_filter.proto:443, 473, 489, 492, 495`). Its reference warns that "any envoy configuration provided through this mechanism should be carefully monitored across Istio proxy version upgrades" (`istio-api@0b6d841: networking/v1alpha3/envoy_filter.proto:36-40`). `TrafficExtension` supports only Wasm and Lua and has no field for an external config source (`istio-api@0b6d841: extensions/v1alpha1/traffic_extension.proto:289, 296, 373-378`). |
| OpenShift Service Mesh | The vendor lists the `EnvoyFilter` API as Developer Preview in 3.0 through 3.3 ([feature support tables](https://docs.redhat.com/en/documentation/red_hat_openshift_service_mesh/3.3/html/release_notes/ossm-release-notes-feature-support-tables)). The page returned HTTP 403 to a direct fetch, so the exact wording is UNVERIFIED. |
| Google managed mesh | Supports "only `HTTP_FILTER`", only `INSERT_FIRST` and `INSERT_BEFORE`, no `targetRefs`, and four extension types ([data plane extensibility](https://docs.cloud.google.com/service-mesh/docs/data-plane-extensibility)). |
| Envoy Gateway | `EnvoyPatchPolicy` is behind `extensionApis.enableEnvoyPatchPolicy`; its documentation says "This API will always be an unstable API" (`gateway@4b0f61c: api/v1alpha1/envoygateway_types.go:430`; `site/content/en/latest/tasks/extensibility/envoy-patch-policy.md:8, 48, 773`). The translator emits no `config_discovery` anywhere. The Extension Server is a single `extensionManager` in static configuration (`gateway@4b0f61c: api/v1alpha1/envoygateway_types.go:109`). A community member reports running a Coraza Go filter "by using the contrib image and EnvoyPatchPolicy" ([gateway #671](https://github.com/envoyproxy/gateway/issues/671)). |
| kgateway | `GatewayExtension` types are `ExtAuth;ExtProc;RateLimit;JWT;OAuth2` (`kgateway@bb9b486: api/v1alpha1/kgateway/gateway_extensions_types.go:52`). No non-generated Go file under `pkg/` or `internal/` references `ConfigDiscovery`. Wasm requests were closed as not planned ([kgateway #11454](https://github.com/kgateway-dev/kgateway/issues/11454); [kgateway #13450](https://github.com/kgateway-dev/kgateway/issues/13450)). |
| Cilium | `CiliumEnvoyConfig` accepts whole Listener, RouteConfiguration, Cluster, ClusterLoadAssignment and Secret resources (`cilium@282a1186: pkg/k8s/apis/cilium.io/v2/cec_types.go:74-79`). The docs say such resources "are implementation details" (`cilium@282a1186: Documentation/network/servicemesh/l7-traffic-management.rst:29-40, 77-83`). |
| Contour | The alpha API has `ExtensionService` and configuration types only; Wasm and generic-filter requests were closed as not planned ([contour #2385](https://github.com/projectcontour/contour/issues/2385); [contour #3006](https://github.com/projectcontour/contour/issues/3006); [contour #4276](https://github.com/projectcontour/contour/issues/4276); [contour #5123](https://github.com/projectcontour/contour/issues/5123)). |
| Consul | `property-override` works on existing fields of resources Consul generates ([property-override reference](https://developer.hashicorp.com/consul/docs/reference/proxy/extensions/property-override)). The finding rests on documentation, not source. |
| Kuma | `MeshProxyPatch` supports `Add` for clusters and `AddFirst` or `AddBefore` and JSON patches for HTTP filters (`kuma@6d104cc: pkg/plugins/policies/meshproxypatch/api/v1alpha1/meshproxypatch.go:26-38, 59-62, 74, 85-88`). |
| agentgateway | "We use the XDS Transport Protocol, but do not use the Envoy types" (`agentgateway@6243c197: architecture/configuration.md:21-25`). |

The attachment fragment is the same protobuf on every control plane that allows patching: an `HttpFilter` with `config_discovery`, plus optionally a `Cluster`. Only the wrapper differs (inference in the use-cases note). The fragment could therefore be offered in a control-plane-neutral form while wrappers stay with consumers; that is an option, not a finding of use.

On Envoy Gateway the supported route for a vendor is the Extension Server, not ECDS. It is a single, admin-configured hook, so two vendors cannot both use it (inference).

The reason `envoyproxy/ai-gateway` now resolves to another organisation's repository is UNVERIFIED.

### The proxy credential is the least portable part of the attachment

| Proxy side | Mounted ServiceAccount token | Token audience | Google gRPC and `file_based_metadata` in the proxy build | Client certificate the proxy already holds | Evidence |
|---|---|---|---|---|---|
| Istio gateway | Default token, plus a projected `istio-token` (`expirationSeconds: 43200`) | API server for the default token; `istio-ca` for `istio-token` | `file_based_metadata` is listed in the build config; Google gRPC is disabled only under `compile-time-options` | Workload certificate through SDS names `default` and `ROOTCA` | `istio@a68857f046: manifests/charts/istio-control/istio-discovery/files/kube-gateway.yaml:296-302`; `istio-proxy@82aba31a60: bazel/extension_config/extensions_build_config.bzl:44-48`; `envoy.bazelrc:261`; `istio@a68857f046: tools/packaging/common/envoy_bootstrap.json:766-800` |
| Envoy Gateway | `automountServiceAccountToken: false`; a projected token only in gateway-namespace mode at `/var/run/secrets/token/sa-token` | The Envoy Gateway service | Default image is upstream Envoy distroless | xDS client certificate at `/certs/tls.crt` | `gateway@4b0f61c: internal/infrastructure/kubernetes/proxy/resource_provider.go:42, 45, 281, 564, 789`; `internal/infrastructure/kubernetes/proxy/resource.go:364-392` |
| kgateway | `automountServiceAccountToken: false`; projected `xds-token` at `/var/run/secrets/tokens` | `kgateway` | Own Envoy wrapper image | n/a | `kgateway@bb9b486: pkg/kgateway/helm/envoy/templates/serviceaccount.yaml:16`; `pkg/kgateway/helm/envoy/templates/deployment.yaml:100-102, 351-355` |
| Cilium | n/a (per-node DaemonSet `cilium-envoy`) | n/a | `envoy.grpc_credentials.file_based_metadata`, Lua, `credential_injector` and every dynamic-module extension are commented out | n/a | `cilium-proxy@0c9c33f: envoy_build_config/extensions_build_config.bzl:11, 60, 184, 189-190, 208, 218-219, 225, 233, 434-437`; `cilium@282a1186: install/kubernetes/cilium/values.yaml:3170` |
| Kuma | Dataplane token file | n/a | Kuma's own bootstrap uses `google_grpc` with `file_based_metadata`, so its build has both | n/a | `kuma@6d104cc: pkg/xds/bootstrap/template_v3.go:367-382` |

The ServiceAccount-token-file method needs three things at once: Google gRPC compiled in, `file_based_metadata` compiled in, and a readable token whose audience the server accepts. Istio and Kuma have all three (inference in the use-cases note).

Whether released Istio proxy binaries link the Google gRPC client was not confirmed from a binary: UNVERIFIED. The Istio note reads the build files as including it, because Envoy compiles Google gRPC by default and nothing in the `istio/proxy` release configuration disables it (`istio-proxy@82aba31a60: .bazelrc:50-52`; `Makefile.core.mk:38, 56`).

Envoy's two gRPC clients offer different credential mechanisms.

| Client | Transport security | Bearer credential | Availability | Evidence (`envoy@b45fd5c1a6`) |
|---|---|---|---|---|
| `envoy_grpc` | The cluster's TLS transport socket; file-based SDS gives rotating client certificates | `GrpcService.initial_metadata` is a static header list; the client "does not include advanced gRPC features such as OAuth2" | Always present; "It is recommended to use the Envoy gRPC client in most cases" | `api/envoy/config/core/v3/grpc_service.proto:37-40, 357-362`; `docs/root/intro/arch_overview/other_protocols/grpc.rst:70-72, 82-85` |
| `google_grpc` | Channel credentials (`ssl_credentials` and others) | Call credentials including `from_plugin`; `envoy.grpc_credentials.file_based_metadata` reads the data source inside `GetMetadata`, that is per call | A compile-time option (`--define google_grpc=disabled`); not deprecated; `retry_policy` is ignored | `api/envoy/config/core/v3/grpc_service.proto:105-256, 290-302, 369-372`; `source/extensions/grpc_credentials/file_based_metadata/config.cc:66-79`; `bazel/README.md:626` |

A rotating bearer token with `envoy_grpc` would need an upstream HTTP filter on the static xDS cluster, such as the credential injector with a file-backed generic secret. Both halves are code reading; the end-to-end setup is UNVERIFIED (Envoy note, section 6).

The Envoy-gRPC call-credential equivalent of the file-based plugin is marked `[#not-implemented-hide:]` (`envoy@b45fd5c: api/envoy/extensions/grpc_service/call_credentials/file_based_metadata/v3/file_based_metadata_credentials.proto:18`).

Mutual TLS with file-based SDS on the static cluster is, in the Envoy note's reading, the best-supported way to authenticate Envoy to a second server (inference). A second method beyond the token file is needed for anything other than Istio and Kuma (inference in the use-cases note).

On Cilium the proxy is a per-node DaemonSet, so a per-gateway identity is not available from the proxy's own credentials. SPECULATION in the use-cases note: per-gateway authorization would not be possible there.

Envoy reconnects with jittered exponential backoff: base 500 ms, cap 30,000 ms, no retry limit, and the interval resets when any message is received (`envoy@b45fd5c1a6: envoy/config/subscription_factory.h:34-35`; `source/common/common/backoff_strategy.cc:13-21`; `source/extensions/config_subscription/grpc/grpc_stream.h:71-76, 95-97`). With `google_grpc`, whether the gRPC library adds its own channel backoff on top is UNVERIFIED.

### Demand is proven for one use case and plausible for two more

The use-cases note found hard evidence of a third party running its own ECDS server beside another control plane for one case only: WAF rules. Cells marked *(est.)* are that note's estimates, not sourced facts.

| # | Use case | Envoy extension | Granularity | Payload size | Secret? | If the server is unreachable | Evidence of demand |
|---|---|---|---|---|---|---|---|
| 1 | WAF rules and data | Wasm HTTP filter (Coraza); RBAC as bootstrap default | One resource per Engine | Up to 16 MiB per gRPC message, 6 MiB rule data, 8 MiB decompressed plugin cap | Rule data yes; module no | An established proxy keeps its WAF; a fresh proxy uses the RBAC default | Strong: implemented |
| 2 | Configuration of another Wasm plugin | Wasm HTTP or network filter | Per gateway or per workload | KB-scale *(est.)* unless it embeds data | Depends | Wasm `failure_policy` plus ECDS default config | Weak: no second implementer found |
| 3 | Dynamic-module filter configuration | `envoy.filters.http.dynamic_modules` | Per gateway | Same as the equivalent Wasm case *(est.)* | Depends | ECDS default config; remote module fetch is fail-open | Medium: demand for dynamic modules is clear; demand for ECDS delivery is not shown |
| 4 | Lua scripts | Lua HTTP filter | Per gateway | KB-scale | No | ECDS default | None for a third-party server; Istio and Envoy Gateway serve it first-class |
| 5 | `ext_proc` or `ext_authz` filter configuration | `ext_proc`, `ext_authz` | Per gateway | Small *(est.)* | No | The filter's own failure mode | None for ECDS; control planes attach these first-class |
| 6 | Inline credentials (API keys, basic-auth users) | `api_key_auth`, `basic_auth` | Per gateway or per route | KB to MB *(est.)* | Yes | Should fail closed *(est.)* | None found; SPECULATION |
| 7 | JWT providers and JWKS | `jwt_authn` | n/a | n/a | No | n/a | None: Envoy fetches remote JWKS itself |
| 8 | Large data sets (IP reputation, bot signatures, geo) | `ip_tagging`, `geoip`, or WAF data | Per gateway or global | MB to hundreds of MB *(est.)* | Sometimes | Keep last data *(est.)* | Only as WAF rule data; Envoy's native filters take files, not xDS |
| 9 | Rate-limit configuration | `envoyproxy/ratelimit` service (not Envoy) | Global per rate-limit service | Small *(est.)* | No | Client retries with backoff; whether it keeps the last config is UNVERIFIED | Medium: documented upstream; Envoy Gateway does it for itself |
| 10 | AI gateway guardrails and model routing | `ext_proc` today; dynamic modules proposed | Per gateway, route, backend | Small config *(est.)* | Credentials yes | `ext_proc` failure mode | None for ECDS today |
| 11 | Per-tenant policy in a shared gateway | Composite filter with `dynamic_config` | Per tenant or per match | Small, many resources *(est.)* | Depends | 500 without default config | Weak: the Envoy mechanism exists and is exercised; no third-party server found |
| 12 | Gateway TLS certificates from an external store | TLS transport socket via SDS | Per certificate | KB | Yes | Listener not activated until first fetch | Strong: Istio has a first-class API (section 6) |

The three consumers named in the research question map to rows 1, 2 and 3.

| Named consumer | State of evidence | What it needs from the server beyond CKO's needs |
|---|---|---|
| CKO | Implemented; one ECDS resource per Engine named `coraza.waf.<namespace>.<engine-name>.<engine-uid>` (`cko@b008a6c: design/002-ecds-rule-distribution.md:62-72`) | Nothing; it is the source of the generic code |
| A server for a different Wasm plugin | No second implementer was found | Nothing type-specific, because the payload is an opaque `TypedExtensionConfig` (inference) |
| A server for an Envoy dynamic module | Demand for dynamic modules is clear; demand for ECDS delivery is not shown | Tolerance of a first NACK that is expected by design; a different byte-perturbation field |

CKO rejected Istio `WasmPlugin` because it "keeps payloads in Kubernetes extension objects and makes Istiod the serving control plane" (`cko@b008a6c: design/002-ecds-rule-distribution.md:166`). etcd's default maximum request size is 1.5 MiB, which bounds any configuration held in a Kubernetes object ([etcd system limits](https://etcd.io/docs/v3.5/dev-guide/limit/)).

Those reasons generalise to any extension whose configuration is large, secret, or produced by a validation pipeline the host control plane does not own. Extensions with small, non-secret configuration have no reason to leave the host control plane's own API (inference in the use-cases note).

Envoy Gateway has had an open "Add Support for WAF" issue since 2022-11-01 whose task list includes translating "into xds APIs, e.g. ECDS". Users there report that the Coraza Wasm plugin's "performance, memory and cpu usage made it a non-starter" ([gateway #671](https://github.com/envoyproxy/gateway/issues/671)).

### Dynamic modules became a credible target in Envoy 1.40, and they NACK the first push by design

Envoy `main` documents a "strict no-breaking-change policy" for the dynamic-module ABI: "Released ABI is frozen", and "A dynamic module built with the SDK for Envoy version X.Y keeps working with later Envoy versions" (`envoy@b45fd5c1: docs/root/intro/arch_overview/advanced/dynamic_modules.rst:88-126`; `source/extensions/dynamic_modules/abi/abi.h:41-104`). The 1.40.0 changelog already refers to the deprecation period of that policy (`envoy@b45fd5c1: changelogs/1.40.0.yaml:1172-1177`).

A conflict exists inside Envoy `main`. The API proto comment still says compatibility "is only guaranteed by an exact version match" (`envoy@b45fd5c1: api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:28-33`). The use-cases note treats the architecture document and `abi.h` as authoritative because the changelog matches them.

"When using module.remote with ECDS or per-route configurations, [nack_on_cache_miss] must be set to true", and warming mode "is not available in ECDS" (`envoy@b45fd5c1a6: api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:98-114`). The effect is that the first config is NACKed, a background fetch starts, and "the module will be available on the next config push".

Combined with the hash behaviour in section 2, an identical resend after that expected NACK is ACKed without loading the module. The retry must differ in content, or the code must be in the cache before the first push. The Envoy note derives this from code and calls it "the most important operational trap for a third-party server"; it is UNVERIFIED by test.

Modules are "fully trusted and have the same privilege level as the main Envoy program" (`envoy@b45fd5c1: docs/root/intro/arch_overview/advanced/dynamic_modules.rst:153`). "Only the HTTP filter supports remote module sources", and a failed remote fetch leaves the filter uninstalled so traffic passes (`envoy@b45fd5c1: docs/root/intro/arch_overview/advanced/dynamic_modules.rst:209`; `api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:88-96`).

Envoy Gateway supports dynamic modules first-class through `EnvoyProxy.spec.dynamicModules` and `EnvoyExtensionPolicy.spec.dynamicModule` with inline JSON `config` (`gateway@4b0f61c: api/v1alpha1/dynamic_module_types.go:49, 63, 114, 138`). Istio has no first-class dynamic-module API; an open issue proposes one ([istio #59839](https://github.com/istio/istio/issues/59839)).

A dynamic module can do its own network I/O, so its vendor can skip xDS. The WAF dynamic-module variant plans to poll a rule server over HTTPS with a projected ServiceAccount token (`waf-dynamic@2536932: docs/ruleserver-reload-plan.md`). That document is a plan dated 2026-10-01 and may be outdated.

### No non-Envoy xDS client can consume an ECDS server

| Client | What it speaks | Can it consume ECDS or SDS from a second server? | Evidence |
|---|---|---|---|
| gRPC proxyless | "LDS->RDS->CDS->EDS flow" over ADS; "only ADS is supported"; certificate providers instead of SDS | No | ([gRPC xDS features](https://github.com/grpc/grpc/blob/master/doc/grpc_xds_features.md); [gRFC A29](https://github.com/grpc/proposal/blob/master/A29-xds-tls-security.md)) |
| Cilium agent | Serves Listener, RouteConfiguration, Cluster, ClusterLoadAssignment, Secret and two Cilium types to its embedded Envoy over a local socket | Not practical today (inference) | ([cilium `pkg/envoy/resources.go`](https://github.com/cilium/cilium/blob/main/pkg/envoy/resources.go)) |
| Istio ztunnel | A delta ADS client for `istio.workload.Address` and `istio.security.Authorization` | No | ([ztunnel `src/xds/client.rs`](https://github.com/istio/ztunnel/blob/master/src/xds/client.rs)) |
| agentgateway | A delta ADS client for three custom types; speaks `ext_proc`, `ext_authz` and rate limit as a client | No for ECDS; reachable through `ext_proc` or `ext_authz` instead | `agentgateway@6243c197: crates/xds/src/client.rs:439, 642`; `crates/agentgateway/src/state_manager.rs:27-31` |

Whether an in-progress gRFC adds ECDS to gRPC was not searched: UNVERIFIED that none exists.

### A second consumer changes authentication, NACK tolerance and payload neutrality, not the wire protocol

The use-cases note derives which requirements differ from the first consumer's. All rows are inferences.

| Requirement | Driven by | Needed from Envoy's side? |
|---|---|---|
| Payload-neutral resources (any `TypedExtensionConfig`, including composite filter chains) | Other Wasm plugins, dynamic modules, Lua, RBAC | Yes |
| Tolerate a NACK that is expected, then resend; never resend identical bytes after a NACK | Remote dynamic modules; Envoy issue #48760 | Yes |
| A second proxy authenticator: mutual TLS or SPIFFE identity over `envoy_grpc` | Envoy Gateway, kgateway, Cilium, Istio's SDS-provider pattern, non-Kubernetes | Yes |
| Configurable accepted token audience | Envoy Gateway and kgateway projected tokens | Yes |
| Many small resources and many streams per proxy | Per-tenant composite `dynamic_config`; several plugins on one gateway | Yes |
| Network-filter and listener-filter ECDS | TCP-level plugins | Same wire protocol; only failure semantics differ |
| Secret payloads: no payload logging, mandatory per-resource authorisation, no debug dumps | SDS generic secrets, inline credentials | Yes for SDS |
| Delta xDS | Large numbers of resources on one stream | No for Envoy ECDS; yes for SDS at scale and for non-Envoy clients |
| Wildcard subscriptions, several resources per stream, ADS | Non-Envoy clients such as `envoyproxy/ratelimit` | No for Envoy ECDS |
| Very large payloads (above tens of MiB) | Reputation or signature data sets | Better served out of band than through one xDS resource |
| Asset serving (Wasm or `.so` over HTTPS with SHA-256) next to the xDS listener | Wasm and remote dynamic modules | Optional helper; the first consumer already does it |
| Non-Kubernetes deployment (no TokenReview, no informers) | Kuma universal mode, Consul, VM proxies | Authenticator and authoriser must be interfaces |

Stream-count and memory behaviour with hundreds of ECDS subscriptions per proxy has not been measured by anyone the use-cases note could find.

Recap: the attachment fragment is identical everywhere, but only Istio's `EnvoyFilter` with `google_grpc` and a token file has run, and only the WAF use case has a real third-party ECDS server behind it.

## 5/9 — The best practices are written down in code, and almost all of them sit below the consumer's line

The practices of Istio, CKO, go-control-plane users and Envoy's own protocol rules are identifiable line by line. Almost all of them concern the generic serving plane, so a library can carry them while a consumer supplies the five inputs from section 2. Three limits apply: projects disagree on NACK policy, several CKO constants encode an Envoy-per-pod assumption, and every `[COPY]`, `[ADAPT]` and `[AVOID]` below is the Istio note's judgement, not a decision.

### Envoy's protocol rules define what "correct" means for the server

| Rule | Detail | Evidence (`envoy@b45fd5c1a6`) |
|---|---|---|
| ACK means "valid in isolation" | An ACK "does not mean that the configuration has been applied successfully. After the client sends ACK, it can still fail to apply the resources." | `docs/root/api-docs/xds_protocol.rst:397-400, 447-451` |
| Detect NACK by `error_detail` | "The preferred mechanism for a server to detect a NACK is to look for the presence of the error_detail field"; comparing version and nonce does not work for types other than LDS and CDS | `docs/root/api-docs/xds_protocol.rst:427-435` |
| A NACK carries the previous version | "a NACK does not necessarily mean that none of the resources were accepted" | `docs/root/api-docs/xds_protocol.rst:405-411` |
| Send only on change | Resending the same set "could have a severe performance impact" | `docs/root/api-docs/xds_protocol.rst:465-471` |
| Do not answer a stale nonce | Envoy "does not expect a DiscoveryResponse for every DiscoveryRequest" | `docs/root/api-docs/xds_protocol.rst:692-705` |
| Remember subscriptions | "Management servers must remember the set of resources being requested by the client" and must send a resource that appears later | `docs/root/api-docs/xds_protocol.rst:621-625` |
| State-of-the-world cannot remove an ECDS resource | For types other than LDS and CDS "the API provides no mechanism for the server to tell the client that resources have been deleted" | `docs/root/api-docs/xds_protocol.rst:578-590` |
| TTL is the SotW removal path | A TTL is set per `Resource`; a heartbeat is a `Resource` with no body; on expiry the mux reports the names as removals | `docs/root/api-docs/xds_protocol.rst:791-802`; `source/extensions/config_subscription/grpc/grpc_mux_impl.cc:615-637` |
| Delta nonce is not a staleness filter | In delta the nonce "should *not* be used to reject stale requests" | `docs/root/api-docs/xds_protocol.rst:876-878` |
| Delta removal applies at once for ECDS | A removal resets the cache and applies the default config or nothing; HTTP 500s follow unless a default exists | `source/common/filter/config_discovery_impl.cc:175-193`; ([envoy #32823](https://github.com/envoyproxy/envoy/issues/32823)) |

What a server may conclude from an ECDS ACK is limited (inference in the Envoy note). Either the main thread built the filter factory and queued it to the workers, or the content hash matched and nothing was built. It may not conclude that workers apply it or that a plugin loaded.

Envoy updates ECDS atomically per worker: the factory is built on the main thread, then posted to every worker's thread-local slot (`envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.h:113-119, 150-163`). `config_reload` increments when all workers have applied it and `config_fail` on rejection or timeout (`envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:195-207, 263-274`).

### Istio's stream admission and loop design is the most reusable control-flow model

| Practice in istiod | Evidence (`istio@a68857f046`) | Verdict in the Istio note |
|---|---|---|
| Check server readiness first and return `Unavailable` until caches are synced, so reconnecting Envoys do not receive empty config | `pilot/pkg/xds/ads.go:199-209`; `pilot/pkg/xds/discovery.go:249-264` | `[COPY]` |
| Apply the new-stream rate limit (`ResourceExhausted`), then authenticate (`Unauthenticated`), then create the connection | `pilot/pkg/xds/ads.go:217-238` | `[ADAPT]` |
| Require `node.id` on the first request, otherwise `InvalidArgument` | `pkg/xds/server.go:322-333` | `[COPY]` |
| Authorize before the expensive proxy initialisation | `pilot/pkg/xds/ads.go:243-285, 300-317` | `[COPY]` |
| Register the connection for pushes before initialisation completes; pushes wait on an `initialized` channel | `pilot/pkg/xds/ads.go:269-284`; `pkg/xds/server.go:246-251` | `[COPY]` |
| Two goroutines per stream because `Recv()` blocks; requests through a channel of size 1, pushes through an unbuffered channel | `pkg/xds/server.go:164-175, 242-244` | `[COPY]` |
| Poll requests first, then requests and pushes together, so requests get about twice the service but cannot starve pushes | `pkg/xds/server.go:253-293` | `[COPY]` |
| Process requests and pushes on the same goroutine to avoid mutexes on per-connection state | `pilot/pkg/xds/ads.go:139-141` | `[COPY]` |
| Never close the push channel ("Closing the channel can cause subtle race conditions with push") | `pkg/xds/server.go:237-240` | `[COPY]` |
| Classify expected disconnect errors separately from internal errors | `pilot/pkg/grpc/grpc.go:132-183`; `pkg/xds/server.go:311-321` | `[COPY]` |
| Debounce config events: push after `PILOT_DEBOUNCE_AFTER` (100 ms) of quiet or at most `PILOT_DEBOUNCE_MAX` (10 s) after the first event | `pilot/pkg/xds/discovery.go:182, 392-477`; `pilot/pkg/features/tuning.go:77-90` | `[COPY]` |
| `PushQueue` holds at most one pending entry per connection and merges later requests | `pilot/pkg/xds/pushqueue.go:23-119` | `[COPY]` |
| Cap concurrent pushes with a semaphore sized by `PILOT_PUSH_THROTTLE`; default `min(15+5*GOMAXPROCS, 100)` | `pilot/pkg/features/tuning.go:39-56`; `pilot/pkg/xds/discovery.go:108-109, 178, 521-569` | `[COPY]` |
| Limit new streams with a token bucket `PILOT_MAX_REQUESTS_PER_SECOND`, burst 1; a stream waits at most 1 s and then fails so the client can try another replica | `pilot/pkg/features/tuning.go:58-75`; `pilot/pkg/xds/discovery.go:110-111, 179, 645-655` | `[COPY]` |
| On stop: `GracefulStop`, force `Stop` after `--shutdownDuration` (10 s), recover if `GracefulStop` panics | `pilot/pkg/bootstrap/server.go:715-773` | `[COPY]` |
| A test-only switch turns protocol-state inconsistencies into panics (`UNSAFE_PILOT_ENABLE_RUNTIME_ASSERTIONS`) | `pilot/pkg/features/pilot.go:212-217`; `pkg/xds/server.go:398-402` | `[COPY]` as a test-only option |

The notes describe Istio's limiter differently. The prior-art and security notes call it a "request rate limiter" that limits "new xDS requests". The Istio note found that, despite its name, it is consulted once per stream open and not per discovery request (`istio@a68857f046: pilot/pkg/xds/ads.go:217`; `pilot/pkg/xds/delta.go:71`).

Because Istio's limiter runs before authentication and has burst 1, an unauthenticated client that can reach the port can consume tokens and delay legitimate reconnects (inference in the Istio note). This is the cause of the `[ADAPT]` verdict on admission order.

Istio's shared layer `pkg/xds` is not a dependency-free library: it imports `istio.io/istio/pilot/pkg/features`, `istio.io/istio/pilot/pkg/grpc` and `istio.io/istio/pkg/model` (`istio@a68857f046: pkg/xds/server.go:27-30`). The Istio note's verdict is `[AVOID]` for depending on it and `[ADAPT]` for its interface split.

Istio's delta path does not use `xds.Stream`; it duplicates the receive and select loop (`istio@a68857f046: pilot/pkg/xds/delta.go:44-150, 180-231, 642-648`). Because of the duplication, the 2026 NACK crash had to be fixed twice (verdict `[AVOID]`).

### Istio's ACK and NACK state rules are small enough to restate

| Rule in istiod | Evidence (`istio@a68857f046`) | Verdict |
|---|---|---|
| Any request with `error_detail` is a NACK: log, count, store `LastError`, do not respond; relying on version info is "fragile" | `pkg/xds/server.go:356-374`; `pilot/pkg/xds/delta.go:363-381` | `[COPY]` with a nil guard |
| No retry on NACK; a new response is sent only on the next config change | `pkg/xds/server.go:373` | `[ADAPT]`: surface the NACK to the operator |
| An empty resource list for a non-wildcard type deletes the watch and sends nothing | `pkg/xds/server.go:376-380, 455-462` | `[COPY]` |
| SDS, EDS, RDS and ECDS are non-wildcard; CDS and LDS are wildcard | `pkg/xds/server.go:108-127` | `[COPY]` |
| First request or reconnect (empty nonce, or no stored state): always respond | `pkg/xds/server.go:382-392` | `[COPY]` |
| Stale nonce: ignore and increment `pilot_xds_expired_nonce` | `pkg/xds/server.go:394-407` | `[COPY]` |
| ACK: store `NonceAcked`, clear `LastError`, replace the name set; respond again only if names were added | `pkg/xds/server.go:409-453` | `[COPY]` |
| Record `NonceSent` only after a successful `Send` | `pkg/xds/server.go:471-482` | `[COPY]` |
| Delta: a request without nonce is a subscription change; a request with a nonce is an ACK and must not change subscriptions | `pilot/pkg/xds/delta.go:427-465` | `[COPY]` |
| Delta responses never list removed ECDS resources, so extensions are garbage-collected instead of deleted at once | `pilot/pkg/xds/delta.go:558-560, 624-629` | `[COPY]` |
| `LastError` makes syncz report `ConfigStatus_ERROR` with the message | `pilot/pkg/xds/statusgen.go:156-165, 194-200` | `[COPY]` |

Since ECDS is non-wildcard and requested by name, a generic server needs only a nonce match, a name-set diff and a NACK record. The EDS and CDS warming machinery can be left out (inference in the Istio note).

A NACK leaves the client on its previous config with no automatic recovery. For a security filter this means "stale rules until the next change" (inference in the Istio note). CKO takes the opposite position and retries forever, "because giving up strands a fail-closed proxy" (`cko@537838d: internal/xds/server.go:49-53, 888`).

### CKO's NACK algorithm is leaderless and tolerates lost NACKs

A NACK is never answered in CKO. It is parked, the Engine's generation is advanced so the next delivery has different content, and the stream is reset after an exponential delay so the proxy resubscribes.

| State | Contents | Evidence (`cko@537838d`) |
|---|---|---|
| Per proxy (delivery record) | Key, engine key, last sent `{content version, tag}`, `acked`, `attempts`; the key is `sha256` over the engine key, the identity `ns/name`, the ServiceAccount UID and the pinned node ID | `internal/xds/delivery.go:34-37, 45-55` |
| Per stream | `lastVersion`, `lastNonce`, `retryTimer`, `retryEngine`, `retryVersion`, `nackedNonce`, `lease`, `ackedVersion`, `closed` | `internal/xds/server.go:117-148` |
| Per Engine (store) | Current generation, publication counter `renders`, a refcount per held tag | `internal/xds/store.go:204-217` |
| Bound | At most `4 × MaxStreams` records (2,048 by default), least recently written dropped first | `internal/xds/delivery.go:27-29, 92-108` |

| Step for a request with `error_detail` | Evidence (`cko@537838d: internal/xds/server.go`) |
|---|---|
| 1. Validate and bound the request, then pin and park the node | `:573-576, :688-698, :789-804` |
| 2. Ignore a rejection whose nonce is not the last one sent (stale) or one that repeats while a retry already waits; count it as `nacks{reason="ignored"}` and preserve the watch | `:579-583, :921-952` |
| 3. Otherwise count `nacks{reason="rejected"}`, resolve the resource name and authorize it; the request stays under the parked node so the cache sends nothing | `:597-605, :853-869` |
| 4. `resubscribeRejected`: read the attempt count; if the Engine's current content is the rejected content, `Store.Advance` moves the Engine to the next generation once, however many proxies rejected the tag; arm the timer | `:878-919` |
| 5. When the timer fires, `ResetStream` cancels the stream with `ErrResubscribe`, mapped to `Unavailable` "stream must be re-established" | `:954-964, :427` |
| 6. On resubscribe, `leaseFor` never serves a tag the proxy was sent and did not acknowledge | `:829-851` |

The backoff base is 2 s. The delay doubles for each rejection in a row after the first and is capped at 30 s, with no attempt or time limit (`cko@537838d: internal/xds/server.go:49-53, 162-164, 205, 996-1010`).

A delivery record is written when a response is sent, "before the proxy can answer it". The effect is that a rejection that never arrives still leaves a record, so lost NACKs are tolerated (`cko@537838d: internal/xds/delivery.go:57-63`).

An ACK of exactly what was last sent zeroes `attempts`, sending other content zeroes `attempts`, and new content published while a retry waits fires the timer at once (`cko@537838d: internal/xds/delivery.go:110-137`; `internal/xds/server.go:215, 966-985`).

Each stream holds a lease on its own tag snapshot. Advancing the Engine for one rejecting proxy therefore sends nothing to proxies that acknowledged (`cko@537838d: internal/xds/server.go:810-814`; test `internal/xds/server_test.go:467`). This replaced an earlier design in which "one persistently rejecting proxy forces every other replica to rebuild the same WAF on every retry, forever" (CKO commit `2f1dc34`).

Delivery records, generations and epochs are in-memory and per process. A new process has a new random epoch, so its tags never collide with another's (`cko@537838d: internal/xds/store.go:48-50, 254-262`).

A parked NACK costs no response. Each retry costs one new subscription, charged to a per-identity budget of 1 full response per second with a burst of 16 (`cko@537838d: internal/xds/server.go:759-774, 1073-1122`).

The CKO note infers that the algorithm is portable to any consumer that can supply "content version" and "bytes for tag". The retry trigger is a stream reset, not a push, because resetting also re-runs admission and authorization.

An Engine-visible condition for persistent NACKs is "follow-up work" in CKO (`cko@537838d: design/002-ecds-rule-distribution.md:82`). What Envoy does after CKO closes a stream with `InvalidArgument` for an unresolvable NACK is not stated in the repository.

### Twenty-one Envoy quirks are already worked around in CKO, most of them unverified against Envoy source

The CKO note took every behaviour below from CKO's comments, design text and test model, and marks all of them "CKO claim", UNVERIFIED against Envoy source. The last column records where another note checked the claim.

| # | Behaviour | CKO mechanism | Evidence (`cko@537838d`) | Checked elsewhere |
|---|---|---|---|---|
| 1 | Envoy stores a hash of the last ECDS config before building it and accepts an equal hash without a build | Every delivery carries a tag `<epoch>-<generation>` in the wire version and in the Wasm `vm_id` | `internal/xds/store.go:45-63, 66, 145, 254-259`; `internal/xds/proxymodel_test.go:55-59` | Confirmed in substance by the Envoy note (section 2) |
| 2 | The tag must change bytes, not only `version_info` | The tag goes into the resource (`VmId`), never into a content hash, status or readiness check | `internal/xds/store.go:49-51, 139-154` | Confirmed: `version_info` is not hashed |
| 3 | A proxy with a cold Wasm code cache rejects the first push (`nack_on_code_cache_miss`) and "never asks for that resource again on its own" | After a delay the stream is reset with a retryable status | `internal/ecds/render/render.go:502-505`; `internal/xds/server.go:585-588, 871-877` | The NACK on a cache miss is confirmed (`envoy@b45fd5c1a6: source/extensions/common/wasm/wasm.cc:479-491, 700-707`); the "never asks again" part is not |
| 4 | A NACK's `version_info` is the last version the proxy accepted | The rejected response is identified by nonce | `internal/xds/server.go:606-609, 1012-1015, 1034-1045` | Consistent with the protocol document |
| 5 | At stream start Envoy clears the nonce, keeps its last accepted version, and replays a rejection that was never sent; the NACK can be the first message, possibly without `resource_names` | Resolve the name from the stream, the request, or the single resource the identity is authorized for | `internal/xds/server.go:588-599, 853-869`; `internal/xds/authorize.go:466-485` | CKO claim, UNVERIFIED |
| 6 | An empty successful SotW response could be read as removal of the filter | A missing snapshot produces no response at all | `design/002-ecds-rule-distribution.md:78`; `internal/xds/store.go:389-397` | Mux-dependent; see the conflict in section 2 |
| 7 | A rendering failure must not yield a partial config | A failed rendering returns the resource without its typed config, "which a proxy rejects" | `internal/xds/store.go:135-154` | CKO claim, UNVERIFIED |
| 8 | Envoy treats `PermissionDenied` as terminal for a subscription | Authorization misses return `Unavailable`; only a real revocation returns `PermissionDenied` | `internal/xds/server.go:632-636, 421, 725` | UNVERIFIED (also flagged in the security note) |
| 9 | The client node ID is untrusted, and the cache keys snapshots by it | The first node ID is pinned and used only to partition delivery records; the request's node is replaced | `internal/xds/server.go:785-804`; `internal/xds/delivery.go:31-33` | The cache keying is confirmed in go-control-plane source |
| 10 | Envoy node metadata is about 47 KB on the first request | `set_node_on_first_message_only: true`; request cap 256 KiB | `internal/controller/engine_controller_envoyfilter.go:403-405`; `internal/xds/limits.go:41-44` | The field exists (`envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:109-110`); the size is CKO's figure |
| 11 | One explicit resource per stream | Exactly one valid name; names with `*` or `?` are refused | `internal/xds/server.go:622-630, 638, 705-709` | Confirmed: Envoy asks for exactly one name |
| 12 | An ACK must not trigger a resend whatever version it claims | An ACK carrying the current nonce has its `version_info` overwritten with the version the server sent | `internal/xds/server.go:613-620` | The cache's version comparison is confirmed in go-control-plane source |
| 13 | A proxy may repeat its ACK | Acceptance is logged once per version | `internal/xds/server.go:663-668` | CKO claim, UNVERIFIED |
| 14 | Envoy echoes server versions and nonces and truncates its rejection message to 4096 characters | Bounds: resource name 1 KiB, version 2 KiB, nonce 2 KiB, node ID 1 KiB; error message truncated to 8 KiB | `internal/xds/server.go:674-698` | The Envoy note confirms a truncated message, not the length |
| 15 | Envoy keeps one ECDS stream per pod and has at most an ACK and a subscription change outstanding | 8 HTTP/2 streams per connection, 2 messages read ahead, 10 s per request message | `internal/xds/listener.go:70-72, 99-110` | CKO claim, UNVERIFIED |
| 16 | A stream revoked while a response is being written ends with `RST_STREAM`, not its status | Accepted: "Envoy retries and admission refuses the retry" | `internal/xds/server.go:446-450` | CKO claim, UNVERIFIED |
| 17 | GoogleGrpc's default credentials factory silently drops `from_plugin` call credentials | `credentials_factory_name: envoy.grpc_credentials.file_based_metadata` | `internal/controller/engine_controller_envoyfilter.go:75-77, 430-432` | CKO claim, UNVERIFIED; no commit or design text explains it |
| 18 | Envoy upstream TLS defaults to a TLS 1.2 maximum | The asset cluster pins minimum and maximum to TLS 1.3 | `internal/controller/engine_controller_envoyfilter.go:306-314` | CKO claim, UNVERIFIED; no commit or design text explains it |
| 19 | Envoy's exact DNS SAN match applies wildcard semantics | An anchored, case-insensitive safe-regex of the escaped host | `internal/controller/engine_controller_envoyfilter.go:264-301` | CKO claim, UNVERIFIED; no commit or design text explains it |
| 20 | Another replica may send the same tag with the same bytes | A tag minted by another process is never reused for new content | `internal/xds/store.go:221-236, 335-366` | CKO design rule |
| 21 | Versions from earlier releases (bare hashes, `.retry<N>`) | `parseWireVersion` accepts only the canonical form | `internal/xds/store.go:68-89` | CKO design rule |

CKO's test model states that Envoy's unified mux "is not modelled" (`cko@537838d: internal/xds/proxymodel_test.go:53`). The unified mux is on by default on Envoy `main` (`envoy@b45fd5c1a6: source/common/runtime/runtime_features.cc:254`), so the model covers the default of 1.39 and 1.40 but not the default of `main` (`1.41.0-dev`, unreleased).

CKO also records Go, gRPC and Kubernetes behaviours, verified in its comments and not in upstream source.

| Behaviour | Effect | Evidence (`cko@537838d`) |
|---|---|---|
| `x/net/http2` applies `http.Server` read and write timeouts as per-stream deadlines | They would reset idle long-lived streams, so they are dropped for HTTP/2 | `internal/xds/listener.go:423-430` |
| Under `grpc.Server.ServeHTTP`, `SendMsg` returns once a write is handed over | A write deadline must wrap the `ResponseWriter` | `internal/xds/listener.go:545-549` |
| grpc-go's `ServeHTTP` transport reads the body into pooled 16 KiB buffers kept until a message completes | One-byte frames would hold about 16 KiB of heap per message byte | `internal/xds/listener.go:651-661` |
| `grpc.Server.ServeHTTP` supplies a string-backed `host:port` peer address | The limiter must parse it or every peer shares one bucket | `internal/xds/auth_limiter.go:100-116` |
| TLS gives its close alert a 5 s write deadline | A stalled connection is kept longer | `internal/xds/listener.go:1097-1109` |
| The API server reports its own authenticator failures in the same shape as a rejected token | One revalidation rejection is not enough to close a stream | `internal/xds/auth.go:48-51, 281-290` |
| `certwatcher.New` rejects missing files | Creation is deferred until they exist | `internal/xds/listener.go:810-814` |

### Limits: CKO made 13 generic bounds configurable and left many more as constants

`Limits` has 17 fields (`cko@537838d: internal/xds/limits.go:123-141`). Zero or negative means the default (`:164-204`), and inconsistent combinations are rejected at startup (`:206-244`).

| Field | Default | Protects | Class |
|---|---|---|---|
| `MaxMessageBytes` | 16 MiB | gRPC send size | Generic bound, Coraza validation |
| `MaxRequestBytes` | 256 KiB | One request message from a proxy | Generic |
| `WriteTimeout` | 30 s | Per-chunk and per-flush write progress | Generic |
| `MaxDecodedDataBytes` | 6 MiB | Rule data bytes per Engine | Coraza |
| `MaxDataFiles` | 1024 | Rule data files per Engine | Coraza |
| `MaxStreams` | 512 | Concurrent streams per replica; also sizes the unadmitted-connection pool, auth slots, review permits and delivery records | Generic |
| `MaxStreamsPerIdentity` | 0, meaning `MaxStreams` | Ceiling over the per-ServiceAccount cap | Generic |
| `MaxConnectionsPerSource` | 0, meaning `MaxStreams/16` (32) | Connections without an admitted stream per source address | Generic |
| `MaxPendingWatches` | 1 | See the disagreement below | Unused according to the CKO note |
| `MaxQueuedUpdates` | 1 | See the disagreement below | Unused according to the CKO note |
| `StreamMaxLifetime` | 10 min | Forces a reconnect so a rotated token is re-read | Generic |
| `TokenReviewRevalidate` | 2 min | Revalidation interval; also the auth cache TTL | Generic |
| `AuthorizationMaxStaleness` | 5 min | Maximum age of an authorization mapping | Generic |
| `TokenReviewTimeout` | 5 s | One TokenReview call; also the total wait for a slot and permit | Generic |
| `TokenReviewRetries` | 2 | Retries after the first failed call | Generic |
| `AuthFailureRate` | 10/s | Failed authentications per second per peer IP | Generic |
| `AuthFailureBurst` | 1,024 | Failure burst per peer IP | Generic |

The notes disagree on two fields. The CKO note verified by search that `MaxPendingWatches` and `MaxQueuedUpdates` appear only in `internal/xds/limits.go` (lines 58-63, 132-133, 152-153, 193-194) and are never read. The prior-art note lists `MaxPendingWatches` among the limits the package offers, and the security note cites the same lines as evidence of "one pending watch and one queued update per stream, latest wins".

| Constant outside `Limits` | Value | Evidence (`cko@537838d`) |
|---|---|---|
| NACK backoff cap; retry base delay | 30 s; 2 s | `internal/xds/server.go:53, 205` |
| First-request deadline | 10 s | `internal/xds/server.go:56` |
| Streams per pod; identity slack | 4; 16 | `internal/xds/server.go:61-62` |
| Auth pool share | `MaxStreams/4` | `internal/xds/server.go:66` |
| Request string bounds | 1 to 8 KiB | `internal/xds/server.go:677-683` |
| Response budget | 1/s, burst 16, sweep 1 min | `internal/xds/server.go:1078-1083` |
| Revalidation rejections to close; workers | 2; 8 | `internal/xds/auth.go:51, 610` |
| Bearer token maximum | 64 KiB | `internal/xds/auth.go:44` |
| Failure buckets; idle TTL | 4,096; 10 min | `internal/xds/auth_limiter.go:31-37` |
| HTTP/2: streams per connection, max frame, idle timeout, read-idle ping, ping timeout | 8; 16 KiB; 15 s; 1 min; 15 s | `internal/xds/listener.go:70-89, 180-196` |
| TLS handshake timeout; header limit; header read timeout | 10 s; 16 KiB; 10 s | `internal/xds/listener.go:58, 63, 407-413, 427-430` |
| Certificate warning window | 30 days | `internal/xds/certexpiry.go:35` |
| Publication readiness deadline | 2 min | `internal/xds/readyz.go:56` |

CKO made tunable only what an operator must size to a fleet: streams, sources, timeouts and the failure budget (inference in the CKO note). Which constants become options is an open choice.

`MessageEnvelopeBytes` (1 KiB) reserves the `DiscoveryResponse` wrapper, because a resource that only fits without it "is Ready but undeliverable" (`cko@537838d: internal/xds/limits.go:86-92`).

Istio's gRPC options give a second reference point. Its maximum receive size is 4 MiB (`ISTIO_GPRC_MAXRECVMSGSIZE`), keepalive is 30 s with a 10 s timeout and enforcement `MinTime = Time/2`, and the Helm chart sets `--keepaliveMaxServerConnectionAge 30m` (`istio@a68857f046: pilot/pkg/features/tuning.go:32-37`; `pkg/keepalive/options.go:33-39, 51-58, 69-77`; `manifests/charts/istio-control/istio-discovery/values.yaml:88-91`).

Istio has no explicit maximum-connections setting; the only related bound is `ISTIO_GPRC_MAXSTREAMS`, default 100000 concurrent streams per HTTP/2 connection (`istio@a68857f046: pilot/pkg/features/tuning.go:26-30`). The Istio note's verdict is `[ADAPT]`: a small library "should offer a real connection cap".

### Identity practices: bind every authorization input to the credential

| Practice | Source | Evidence | Verdict in the Istio note |
|---|---|---|---|
| An ordered authenticator chain where the first success wins | Istio | `istio@a68857f046: pilot/pkg/bootstrap/server.go:389-422` | `[ADAPT]`: keep the interface, ship only mTLS and TokenReview |
| Generic failure text "authentication failure"; details only in the server log | Istio | `istio@a68857f046: pkg/security/authentication.go:54-61` | `[COPY]` |
| Take certificate identities only from the URI SANs that `crypto/x509` parsed on the verified leaf | Istio (fix for CVE-2026-145366) | `istio@a68857f046: security/pkg/server/ca/authenticate/cert_authenticator.go:56-87` | `[COPY]` |
| TokenReview with configured audiences; require group `system:serviceaccounts` and a 4-part username | Istio | `istio@a68857f046: security/pkg/server/ca/authenticate/kubeauth/kube_jwt.go:109-146, 170-185` | `[COPY]` with a library-specific audience |
| Store the matched identity once as `VerifiedIdentity`; later decisions use it, not the claimed metadata | Istio | `istio@a68857f046: pilot/pkg/xds/auth.go:60`; `pilot/pkg/xds/sds.go:99, 255, 272` | `[COPY]` |
| Every client-supplied attribute used for authorization must be bound to the credential (cluster binding, added 2026-11-07) | Istio | `istio@a68857f046: pilot/pkg/xds/auth.go:55-59, 65-74` | `[COPY]` |
| Authorize each requested resource name against the client identity | Istio ECDS | `istio@a68857f046: pilot/pkg/model/push_context.go:2251-2275` | `[COPY]` |
| Authorize before the cache lookup | Istio SDS (lesson of CVE-2021-34824) | `istio@a68857f046: pilot/pkg/xds/sds.go:139, 151-158` | `[COPY]` |
| Exclude denied or invalid names instead of failing the stream, with a metric and one aggregated warning | Istio SDS | `istio@a68857f046: pilot/pkg/xds/sds.go:136-139, 312-321` | `[COPY]` |
| Delegate authorization to Kubernetes RBAC through `SubjectAccessReview`, cached | Istio SDS | `istio@a68857f046: pilot/pkg/credentials/kube/secrets.go:198-231` | `[COPY]` |
| Never use node metadata to authorize; pin the node ID only to partition retries | CKO | `cko@537838d: internal/xds/server.go:785-804` | n/a |
| Authorize every request, not only the subscription | CKO | `cko@537838d: internal/xds/server.go:635-637`; test `internal/xds/request_test.go:186` | n/a |
| Expire authorization entries after a staleness bound and close live streams on revocation | CKO | `cko@537838d: internal/xds/authorize.go:89-92, 378-392, 461-464, 487-497` | n/a |

Istio's SDS design generalises directly to ECDS (inference in the Istio note): derive the namespace from the credential, accept names only inside it, omit instead of failing, and count the denials.

### ECDS delivery practices from Istio: a safe fallback type, namespaced names, and no secrets in band

| Practice | Evidence (`istio@a68857f046`) | Verdict |
|---|---|---|
| List both the extension type and RBAC in `type_urls` so a safe fallback can be substituted | `pilot/pkg/networking/core/extension/extensionfilter.go:112-123, 143-153` | `[COPY]` |
| Block proxy init with `initial_fetch_timeout: 0s` because the filters "might be critical for security" | `pilot/pkg/networking/core/extension/extensionfilter.go:32-40` | `[ADAPT]`: a third party cannot use ADS and must choose between blocking warm-up and `default_config` |
| Namespaced, prefixed resource names (`extensions.istio.io/trafficextension/<namespace>.<name>`) | `pilot/pkg/model/extensions.go:51-53, 349-355` | `[COPY]` |
| Push only on a relevant change | `pilot/pkg/xds/ecds.go:41-57, 59-100` | `[COPY]` |
| Ignore requests for unknown ECDS names at debug level | `pilot/pkg/networking/core/extension_config_builder.go:41-55` | `[COPY]` |
| Replace a failed module fetch with a deny-all or allow-all RBAC filter instead of NACKing | `pkg/trafficextension/convert.go:128-147, 148-167, 180-196` | `[ADAPT]`: a server can only do it by choosing what to send |
| Carry the image pull secret inside the ECDS resource as a VM environment variable that the agent strips | `pilot/pkg/xds/ecds.go:102-118`; `pkg/trafficextension/convert.go:337-373` | `[AVOID]`: the protection exists only when the agent is in the path |
| Rewrite and forward ECDS asynchronously | ([istio #59911](https://github.com/istio/istio/issues/59911); [istio #53865](https://github.com/istio/istio/issues/53865)) | `[AVOID]`: do not reorder or delay responses without per-resource versions |
| For any asset endpoint: size cap before allocation, checksum, magic-number check, bounded timeouts | `pkg/trafficextension/httpfetcher.go:78-139, 152-194`; `pkg/trafficextension/cache.go:265-287, 437-442` | `[COPY]` |
| Block link-local and cloud-metadata addresses on module fetches, including on redirects | `pkg/trafficextension/ssrf.go:27-62` | `[COPY]` if the library ever fetches user-supplied URLs |

A third-party ECDS server talks to Envoy directly, so anything it puts in a resource is visible in Envoy's `config_dump`. The Istio note concludes that a generic library "must never embed credentials in ECDS resources" (inference); section 7 gives the Envoy evidence.

Istio's RBAC-placeholder technique maps to Envoy's `default_config` plus `apply_default_config_without_warming` for a third party. CKO does exactly this with an empty-policy RBAC filter (`CKO@537838d: internal/controller/engine_controller_envoyfilter.go:380-392, 415-417`).

The notes differ on when `TrafficExtension` arrived. The Istio note says the first release that ships it "was not determined". The use-cases note cites the Istio blog for "introduced in Istio 1.30, alpha" ([TrafficExtension blog](https://istio.io/latest/blog/2026/traffic-extension-api/)).

### Metrics: fixed label sets, zero-initialised series, and no client-controlled label values

CKO's serving plane exports 23 metric families, of which the CKO note classes 17 as generic (`cko@537838d: internal/xds/metrics.go:61-189`).

| Generic family (prefix `coraza_xds_`) | Type | Labels | Measures |
|---|---|---|---|
| `streams_active` | gauge | none | Registered streams |
| `streams_admitted` | gauge at scrape time | none | Streams holding a slot |
| `max_streams` | gauge | none | Configured stream limit |
| `stream_reconnects_total` | counter | none | Streams registered, reconnects included |
| `stream_limit_rejections_total` | counter | none | Streams refused by a concurrency cap |
| `stream_closes_total` | counter | `cause` in {`lifetime_expired`, `revoked`, `revalidate_failed`, `resubscribe`, `other`} | Why registered streams ended |
| `responses_total` | counter | none | Responses handed to a stream |
| `acks_total` | counter | none | Acknowledged responses |
| `nacks_total` | counter | `reason` in {`rejected`, `ignored`} | Rejected responses |
| `auth_successes_total` | counter | none | Streams authenticated and admitted |
| `auth_failures_total` | counter | `result` in {`error`, `unauthorized`} | Authentication and authorization failures |
| `auth_throttled_total` | counter | none | Attempts refused by the per-peer failure budget |
| `token_review_duration_seconds` | histogram, 10 buckets from 5 ms to 5 s | `result` in {`success`, `error`} | Each TokenReview attempt |
| `refusals_total` | counter | `reason` in nine fixed values (`method`, `request_size`, `slow_request`, `write_timeout`, `invalid_request`, `response_budget`, `connection_evicted`, `authentication_queue`, `unauthorized`) | Requests and streams the listener refused or reset |
| `serving_cert_not_after_seconds` | gauge | none | Leaf expiry |
| `ca_not_after_seconds` | gauge | none | Expiry of the CA chain that verifies the leaf |
| `serving_cert_verified` | gauge | none | Whether the cached CA verifies the leaf |

The six consumer families are `publication_lag_seconds`, `hash_mismatch_total`, `cold_reconstruction_failures_total`, `snapshot_version_info{namespace,engine}`, `coraza_wasm_asset_requests_total{code}` and `coraza_bundled_manifest_verified`. The per-Engine info gauge is the only place a consumer-controlled string becomes a label.

| Cardinality rule in CKO | Evidence (`cko@537838d`) |
|---|---|
| "Labels never carry hashes, nonces, tokens, proxy IDs, rule bodies, or RuleData" | `internal/xds/metrics.go:29-30` |
| Label sets are fixed "so the label stays bounded" | `internal/xds/metrics.go:258, 427, 475` |
| Close causes and TokenReview results are exported at 0 from the start "so rate() and absent() see 0 rather than no data" | `internal/xds/metrics.go:165-172` |
| Successes are kept off the failures counter "so its rate stays alertable" | `internal/xds/metrics.go:241-242` |
| Never use IP addresses, numeric counts or raw error messages as label values | `docs/content/reference/metrics-cardinality.md:123-139` |
| Every `Metrics` method is nil-safe, so components run without metrics in tests | `internal/xds/metrics.go:192-198` |

Istio adds metrics that CKO lacks, and one pattern to avoid.

| Istio metric | Measures | Evidence (`istio@a68857f046`) | Verdict |
|---|---|---|---|
| `pilot_xds` with label `version` | Connected clients per proxy version | `pilot/pkg/xds/monitoring.go:39-44, 118-123` | `[COPY]` |
| `pilot_debounce_time`, `pilot_proxy_queue_time`, `pilot_xds_push_time`, `pilot_proxy_convergence_time` | Timings from change to push | `pilot/pkg/xds/monitoring.go:57-90` | `[COPY]` |
| `pilot_xds_config_size_bytes` with buckets at 10K, 1M, 4M, 10M, 40M | Response size around the 4M gRPC default | `pilot/pkg/xds/monitoring.go:107-115` | `[COPY]` |
| `pilot_xds_recv_max` | Largest request received, to warn before the receive limit is hit | `pkg/xds/monitoring.go:77-82` | `[COPY]` |
| `pilot_xds_expired_nonce`, `pilot_total_xds_rejects`, `pilot_xds_write_timeout`, `pilot_xds_send_time`, `pilot_total_xds_internal_errors` | Protocol and send health | `pkg/xds/monitoring.go:33-41, 67-75, 84-88` | `[COPY]` |
| `pilot_sds_certificate_errors_total` | A denied-resource counter | `pilot/pkg/xds/monitoring.go:97-100` | `[COPY]` |
| `pilot_xds_cds_reject` and siblings with labels `node` and `err` | Per-node reject gauges kept "for backwards compatibility" | `pkg/xds/monitoring.go:43-65, 97-106` | `[AVOID]`: unbounded cardinality |
| Dual publication of renamed metrics (`traffic_extension_*` beside deprecated `wasm_*`) | Rename without breaking dashboards | `pkg/trafficextension/monitoring.go:76-147` | `[COPY]` |

Missing from Istio and useful for a library, in the Istio note's view: authentication and authorization failure counters by reason, per-type ACK counters and time-to-ACK, and a gauge for clients currently in NACKed state (inference).

Istio's gRPC Prometheus interceptors are unary-only, so they do not cover xDS streams (`istio@a68857f046: pilot/pkg/bootstrap/server.go:798-801`).

### Readiness, replicas and shutdown: every replica serves, and none shares state

CKO registers three readiness checks: `xds-assets`, `xds-server` and `xds-publication` (`cko@537838d: cmd/manager/main.go:535-545`; `internal/xds/deps.go:150-163`).

| Check | Condition | Generic? | Evidence (`cko@537838d`) |
|---|---|---|---|
| `xds-server` | Listener bound, serving certificate loaded, CA bundle loaded; missing files are retried | Generic | `internal/xds/listener.go:334-349, 870-877`; `internal/xds/ca.go:74-80` |
| `xds-assets` | The bundled module's digest matches its manifest | Consumer | `internal/xds/readyz.go:39-50` |
| `xds-publication` | Startup reconstruction of accepted configurations, bounded to 2 min; then stuck records stop gating | Consumer notion, but the library needs a hook for it (inference) | `internal/xds/readyz.go:52-56, 94-125, 164-243` |

The 2-minute deadline exists because one unreconstructable record would "keep every replica unready, which fails every Gateway closed" (`cko@537838d: internal/xds/readyz.go:52-56`). Certificate expiry never affects readiness (`cko@537838d: internal/xds/certexpiry.go:42-45`).

"The elected leader validates rules and records accepted hashes in Kubernetes status. Every operator replica reconstructs accepted configurations, verifies the hashes, and serves its own snapshots" (`cko@537838d: design/002-ecds-rule-distribution.md:9`). "Snapshots are local to each replica", and readiness "does not guarantee identical snapshots across replicas" (`:125`).

On failover, existing proxies keep their configuration and reconnect to another ready replica. A proxy that reports its last accepted tag is replayed the same content if it is current, so Envoy skips the build (`cko@537838d: internal/xds/store.go:375-383`).

On shutdown, CKO's registry cancels every stream with `ErrServerShutdown`, mapped to `Unavailable`; the listener closes connections, then stops gRPC gracefully with a 5 s limit (`cko@537838d: internal/xds/auth.go:488-495, 503-507`; `internal/xds/listener.go:770-804`). `grpc.Server.GracefulStop` alone does not finish, because xDS streams are long-lived (inference in the go-control-plane note).

Withdrawing a configuration deletes the snapshots and revokes the streams, because "ClearSnapshot orphans the proxy's open watch" (`cko@537838d: internal/controller/publication_controller.go:155-162, 412-418`).

No file in CKO states how the Service load-balances long-lived streams across replicas. Istio uses a maximum connection age for that purpose: it "balances out load across pilot instances at the cost of increasing system churn" (`istio@a68857f046: pkg/keepalive/options.go:51-58`).

### Debug surfaces: Istio's history argues for none on the proxy-facing listener

| Practice | Evidence (`istio@a68857f046`) | Verdict |
|---|---|---|
| HTTP `/debug/*` endpoints on by default (`ENABLE_DEBUG_ON_HTTP` true) | `pilot/pkg/bootstrap/server.go:134-138, 673, 683`; `pilot/pkg/features/pilot.go:97-98` | `[AVOID]`: default should be off |
| Mutating endpoints only behind `UNSAFE_ENABLE_ADMIN_ENDPOINTS` | `pilot/pkg/xds/debug.go:201-203` | `[COPY]` |
| Loopback callers unrestricted | `pilot/pkg/xds/debug.go:243-307` | `[ADAPT]`: authenticate always, no loopback bypass |
| Namespace authorization for debug data | `pilot/pkg/xds/debug.go:282-346, 1174-1196` | `[COPY]` |
| An xDS type `istio.io/debug` that tunnels the HTTP debug API | `pilot/pkg/xds/debuggen.go:85-106, 135-179` | `[AVOID]`: two CVE-class bugs in 2026 |
| Status output in the CSDS `ClientConfig` and `GenericXdsConfig` message shapes | `pilot/pkg/xds/statusgen.go:20-23, 153-200` | `[COPY]` |
| gRPC reflection registered on both servers | `pilot/pkg/bootstrap/server.go:805, 852` | `[AVOID]` |
| An unknown type URL falls through to the `api` or `event` generator | `pilot/pkg/xds/xdsgen.go:95-106` | `[AVOID]`: a narrow library must reject type URLs it does not serve |

For a narrow library the Istio note considers the safest debug surface to be read-only, on a separate loopback or authenticated listener, namespaced by the caller's identity, with identifiers matched exactly (inference).

### A reusable test kit already exists in CKO's test files

CKO's package has about 244 test functions in 16 files, almost all running against the production TLS listener on loopback with a fake TokenReview. The CKO note names four candidates for a library test kit, in order of value.

| Candidate | What it is | Evidence (`cko@537838d`) |
|---|---|---|
| Envoy ECDS client model | `ecdsClient` reproduces the hash-before-build rule, the kept version, nonce and unsent rejection, and node-on-first-request; it counts `unbuilt` responses, which every scenario asserts to be zero | `internal/xds/proxymodel_test.go:50-67, 79-88, 90-199, 739-740` |
| Conformance suite of admission and request tests | Refused requests leave no stream and no body read; one-byte frames hold no more than the message; a stalled reader is reset while an idle stream survives | `internal/xds/admission_test.go:332-334, 392-395, 452-455` |
| Fake authenticator and loopback TLS fixture | `listenerFixture`, `serverStack`, `streamFixture`, and a `rawH2` client that drives raw HTTP/2 frames | `internal/xds/listener_test.go:61-98`; `internal/xds/server_test.go:80-150, 171-172`; `internal/xds/admission_test.go:98` |
| Named multi-replica scenarios | First rejection then convergence, lost rejection, forty proxies starting together, moving between replicas during publication, versions from an earlier release | `internal/xds/proxymodel_test.go:556, 860, 897, 1057, 1110` |

The client model needs generalising before reuse: `build` is already a function field, but `apply` decodes `wasmhttp.Wasm` (`cko@537838d: internal/xds/proxymodel_test.go:158-167`).

Limit tests include fleet-scale cases, such as a 500-pod reconnect storm with uncached tokens that converges under default limits while simulating Envoy's 500 ms to 30 s jittered backoff (`cko@537838d: internal/xds/peer_limits_test.go:262-265`).

go-control-plane ships test helpers of its own: a programmatic SotW ADS client with `Ack` and `Nack(message)`, and an end-to-end driver that starts a real `envoy` binary (`gcp@v0.15.0: pkg/client/sotw/v3/client.go:39-51, 75, 124-133`; `pkg/test/main/main.go:71-157`). It has no delta client, and integration with the xDS conformance suite is an open issue since 2022 ([issue #605](https://github.com/envoyproxy/go-control-plane/issues/605)).

CKO's stated strategy is: "A valid protobuf alone does not establish proxy behavior" (`cko@537838d: design/002-ecds-rule-distribution.md:158`).

Recap: the practices exist as cited code in Istio and CKO, they are almost entirely generic, and the places where projects disagree (NACK policy, admission order, constants) are the places where a library would need options.

## 6/9 — SDS is the one realistic addition; other types lack an attachment path or evidence of demand

### Envoy lets a second server own only types whose parent carries its own `ConfigSource`

Any type whose parent resource carries its own `ConfigSource` can be owned by another server. The practical blocker is that a gRPC `api_config_source` with `envoy_grpc` must name a cluster that is static in the bootstrap, except for SDS (section 4). All references below are `envoy@b45fd5c1a6`.

| Type | Resource | Where its `ConfigSource` is set | Own source at the point of use? | Notes |
|---|---|---|---|---|
| LDS | `Listener` | Bootstrap `dynamic_resources.lds_config` (`api/envoy/config/bootstrap/v3/bootstrap.proto:76-78`) | No, bootstrap only | "provided by a single LDS configuration source" |
| CDS | `Cluster` | Bootstrap `cds_config` (`bootstrap.proto:84-87`) | No, bootstrap only | |
| ADS | all | Bootstrap `ads_config` (`bootstrap.proto:93-100`) | No | One ADS stream per Envoy |
| RDS | `RouteConfiguration` | `HttpConnectionManager.Rds.config_source` (`http_connection_manager.proto:1234`) | Yes | The parent is the listener |
| SRDS | `ScopedRouteConfiguration` | `ScopedRds.scoped_rds_config_source` and `rds_config_source` (`http_connection_manager.proto:1390, 1364`) | Yes | |
| VHDS | `VirtualHost` | `Vhds.config_source` (`api/envoy/config/route/v3/route.proto:205`) | Yes | Delta only |
| EDS | `ClusterLoadAssignment` | `Cluster.EdsClusterConfig.eds_config` (`api/envoy/config/cluster/v3/cluster.proto:206`) | Yes | The parent is the cluster |
| LEDS | `LbEndpoint` | `LedsClusterLocalityConfig.leds_config` (`api/envoy/config/endpoint/v3/endpoint_components.proto:163`) | Yes | Collection subscription |
| SDS | `Secret` | `SdsSecretConfig.sds_config` (`api/envoy/extensions/transport_sockets/tls/v3/secret.proto:42`) | Yes | Exempt from the static-cluster check |
| On-demand SDS | `Secret` | Certificate selector `config_source` (`api/envoy/extensions/transport_sockets/tls/cert_selectors/on_demand_secret/v3/config.proto:30`) | Yes | Fetch during the TLS handshake |
| ECDS | `TypedExtensionConfig` | `ExtensionConfigSource.config_source` at each extension point | Yes | |
| On-demand CDS | `Cluster` | `OnDemandCds.source` (`api/envoy/extensions/filters/http/on_demand/v3/on_demand.proto:31`) | Yes | |
| RTDS | `Runtime` | Bootstrap `layered_runtime` `rtds_layer.rtds_config` (`bootstrap.proto:769`) | Own source, but bootstrap only | |
| FCDS | `FilterChain` | `Listener.fcds_config.config_source` (`api/envoy/config/listener/v3/listener.proto:164-177, 227-228`) | Hidden API; "only supports AGGREGATED_GRPC" | Not delegable to a non-ADS server |
| Thrift, Dubbo and generic-proxy routes | filter-specific | `config_source` in each network filter | Yes | |
| Access-log token bucket | `type.v3.TokenBucket` | `DynamicTokenBucket.config_source` (`api/envoy/extensions/access_loggers/filters/process_ratelimit/v3/process_ratelimit.proto:31`) | Yes | |
| LRS, HDS | not xDS resources | `Cluster.lrs_server` (`cluster.proto:1292`); bootstrap `load_stats_config` and `hds_config` | n/a | |

ECDS and SDS are the most practical types to delegate: they are leaf resources, the parent warms on them, and the delegating server only needs to emit a name and a `ConfigSource` (inference in the Envoy note).

RDS and EDS delegation is possible but fragile. Those types reference clusters and listeners owned by the first server, and nothing sequences the two servers; the "make before break" order can only be kept inside one ADS stream (inference; `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:759-768`).

### Only SDS has demonstrated third-party use beside an existing control plane

| Type or service | Attachment path beside a host control plane | Demonstrated third-party use | Assessment in the use-cases note | Evidence |
|---|---|---|---|---|
| ECDS | A patch API that inserts `config_discovery` (section 4) | CKO, kubewaf, wasmxds, Clutch | In scope | Sections 3 and 4 |
| SDS for gateway certificates and generic secrets (networked) | Istio's first-class SDS extension provider, `sds://provider-name` | A supported API exists; who implements it in production was not established | Highest-value later addition | `istio-api@0b6d841: mesh/v1alpha1/config.proto:636-639, 1419`; `istio@a68857f: pilot/pkg/security/model/authentication.go:96-128, 142-165` |
| SDS for workload identity (node-local) | A custom SDS workload socket at `./var/run/secrets/workload-spiffe-uds/socket` | SPIRE | Out: SPIRE owns it over a node-local socket with a different trust model | `istio@a68857f: pkg/istio-agent/agent.go:377-400`; ([Istio SPIRE integration](https://istio.io/latest/docs/ops/integrations/spire/)) |
| RTDS | Bootstrap layered runtime only | Clutch (archived) used RTDS with ECDS for chaos experiments; none found beside the named control planes | Out: bootstrap-only attachment and no demand found | `envoy@b45fd5c1: api/envoy/config/bootstrap/v3/bootstrap.proto:761-769` |
| EDS and LEDS | Expressible for a vendor-added cluster | None found | Out | `gcp@bb8feea: pkg/server/v3/server.go:46-52` |
| RDS, VHDS, SRDS | Would replace routes the host control plane owns | aeraki serves RDS beside Istio (prior-art note); none found by the use-cases note | Out | `aeraki@56e4de0f: internal/xds/server.go:25-76` |
| LDS, CDS, ADS | None: bootstrap only, and Envoy refuses ADS for third-party sources | None | Out | `envoy@b45fd5c1: source/common/config/subscription_factory_impl.cc:89, 91` |
| Rate-limit config type for `envoyproxy/ratelimit` | The rate-limit service's own `CONFIG_TYPE=GRPC_XDS_SOTW` setting | Envoy Gateway serves it to its own rate-limit service | Later: real and documented, but the client is ADS and is not Envoy | ([ratelimit README](https://github.com/envoyproxy/ratelimit#xds-management-server-based-configuration-loading)); `gateway@4b0f61c: internal/globalratelimit/runner/runner.go:148, 216` |

The use-cases note found no evidence of any third party serving RTDS, EDS, LEDS, RDS, VHDS or SRDS beside Istio, Envoy Gateway, kgateway, Cilium, Kuma or Consul. It states that this is absence of evidence after a limited search, not proof. The prior-art note's aeraki finding (an RDS-only server beside Istio, last commit 2025-05-12) is the one counter-example in the notes.

go-control-plane already serves ECDS, SDS, RTDS and the rate-limit config type, so adding a type later is a registration matter and not new protocol work (inference; `gcp@bb8feea: pkg/server/v3/server.go:46-57`).

### SDS fits the same serving plane but needs stricter payload rules

Envoy's SDS documentation says the SDS connection must be secured, by a local Unix domain socket or by TLS with mTLS or AWS SigV4 (`envoy@b45fd5c1: docs/root/configuration/security/secret.rst:16-21, 34`). A listener whose certificate comes from remote SDS "will NOT be marked as active" until the certificate is fetched (`:12-14`).

Istio's SDS extension provider lets a mesh operator "configure an external SDS service to supply secrets for certain Gateways ... useful for scenarios where the secrets are stored in an external secret store like Vault" (`istio-api@0b6d841: mesh/v1alpha1/config.proto:636-639, 1419`). It is present in the `release-1.30`, `release-1.31` and `release-1.32` branches of `istio/api`.

For an `sds://<resource-name>` credential, istiod emits an `SdsSecretConfig` with `api_type: GRPC`, `envoy_grpc` to the provider's cluster and `set_node_on_first_message_only`. "Currently only a single SDS extension provider is supported" (`istio@a68857f: pilot/pkg/security/model/authentication.go:96-128, 142-165`).

Because that provider uses `envoy_grpc` with no credential fields of its own, the proxy's authentication to the SDS server is whatever the mesh gives that cluster. This is the opposite choice from CKO's `google_grpc` plus token, so a library that serves both would need a mutual-TLS or mesh-identity authenticator and not only TokenReview (inference in the use-cases note).

Generic (non-TLS) secrets are consumed through `SdsSecretConfig` by the OAuth2 filter, the credential-injector providers, the generic-secret formatter and the QUIC-LB connection-ID generator (`envoy@b45fd5c1: api/envoy/extensions/filters/http/oauth2/v3/oauth.proto`; `api/envoy/extensions/http/injected_credentials/generic/v3/generic.proto`; `api/envoy/extensions/formatter/generic_secret/v3/generic_secret.proto`).

SDS has a confidentiality advantage over ECDS. `GenericSecret.secret`, `TlsCertificate.private_key` and related fields are annotated sensitive and redacted in `config_dump`, while the Wasm, Lua, `ext_proc` and dynamic-module protos carry no such annotation (`envoy@b45fd5c1a6: api/envoy/extensions/transport_sockets/tls/v3/secret.proto:27, 31`; `api/envoy/extensions/transport_sockets/tls/v3/common.proto:243, 269, 284, 310, 369`). The security note lists this as one reason to consider SDS in scope.

An open Envoy bug mirrors the ECDS quirk for SDS: "a TLS certificate that fails to load is still recorded as the current secret, so re-sending it is ACKed without loading" ([envoy #48860](https://github.com/envoyproxy/envoy/issues/48860), opened 2026-10-30). NACK handling is therefore a correctness matter for an SDS server too.

The two SDS shapes need different serving planes (inference in the use-cases note). Workload identity is node-local, authenticated by socket peer attestation and already owned by SPIRE. Gateway certificates and generic secrets from a networked server face exactly CKO's problems: authenticate the proxy, authorise per resource, never return an empty success, rotate.

ECDS plus SDS on the same server is a natural pair, because a vendor that delivers a filter by ECDS controls any `sds_config` inside it. SPECULATION in the use-cases note: no one was found doing this.

Envoy Gateway, kgateway and Kuma were not checked for an equivalent of Istio's SDS provider. Whether SPIRE's SDS server or any Vault integration is built on go-control-plane was not checked by the use-cases note; the prior-art note found SPIRE's handler imports only go-control-plane protos.

### Envoy's other gRPC services share the edge problem but not the xDS machinery

`ext_proc`, `ext_authz`, the rate-limit service and the gRPC access logger are each configured with a `core.v3.GrpcService`, the same message xDS config sources use (`envoy@b45fd5c1: api/envoy/extensions/filters/http/ext_proc/v3/ext_proc.proto:129`; `api/envoy/extensions/filters/http/ext_authz/v3/ext_authz.proto:45`; `api/envoy/config/ratelimit/v3/rls.proto:30`; `api/envoy/extensions/access_loggers/grpc/v3/als.proto:71`). They therefore have the same `envoy_grpc` versus `google_grpc` credential options.

| Service | How control planes attach it | How vendors host it | Shares with an xDS serving plane | Differs from xDS |
|---|---|---|---|---|
| `ext_proc` | First-class: Envoy Gateway `extProc`, kgateway `GatewayExtension` | Agent Router runs it as a sidecar over a Unix domain socket; a commercial WAF connector runs it on a remote node with a trusted TLS certificate | TLS, proxy authentication, connection and message limits, metrics | On the request path; no resource cache, no ACK or NACK, no last-known-good on the proxy |
| `ext_authz` | First-class: kgateway `ExtAuth`, Istio extension providers | Vendor service | The same edge | The same differences |
| Rate-limit service | First-class: kgateway `RateLimit` | Vendor or control plane | The same edge | The same differences |
| Access-log service | First-class: Istio OpenTelemetry access-log providers | Vendor | The same edge | Telemetry sink |
| RLQS, tap, metrics, event reporting, network `ext_proc`, Redis auth | Not examined beyond confirming they exist | Not examined | Not examined | Not examined |
| CSDS, load reporting | Tied to the management server that owns the proxy's primary configuration | A third-party server is the wrong host (SPECULATION from the configuration shape) | n/a | n/a |

Evidence for the table: `gateway@4b0f61c: api/v1alpha1/envoyextensionypolicy_types.go:89`; `kgateway@bb9b486: api/v1alpha1/kgateway/gateway_extensions_types.go:52`; ([agent-router control-plane document](https://github.com/theagentrouter/agent-router/blob/main/site/docs/concepts/architecture/control-plane.md)); `envoy@b45fd5c1: api/envoy/service/`.

The reusable part is a gRPC server option set and interceptors: authenticator, per-source failure limits, stream lifetime, metrics. If a library builds its xDS hardening that way, an `ext_proc` or `ext_authz` vendor can reuse it at no extra cost to the library; adding service-specific support would be new scope (inference in the use-cases note).

No source was found in which an `ext_proc` or `ext_authz` vendor asks for a shared hardened listener. The need is inferred.

### Delta, ADS, wildcard and multi-resource streams are not something Envoy's ECDS client sends

| Variant | What Envoy's ECDS client does | State in go-control-plane | CKO's analysis | Evidence |
|---|---|---|---|---|
| State-of-the-world, one name per stream | The default for a `GRPC` config source | Unordered SotW with one type per stream avoids most known deadlock reports (inference) | Implemented | `envoy@b45fd5c1: source/common/filter/config_discovery_impl.cc:112-116` |
| Delta (`DELTA_GRPC`) | Supported by Envoy; removal applies at once; a "does not exist" answer before a first good config can leave a listener warming forever (code reading, UNVERIFIED by test) | The delta server does not compare `response_nonce`; a delta NACK produces no re-send; PR #1606 documents a panic and a deadlock | "Delta xDS updates named resources, not fields", so it would not reduce bytes for one large resource | `gcp@v0.15.0: pkg/server/delta/v3/server.go:123-124, 145, 147`; `cko@537838d: design/002-ecds-rule-distribution.md:182-184`; ([envoy #30379](https://github.com/envoyproxy/envoy/issues/30379)) |
| ADS | Refused for third-party sources | Ordered ADS uses one shared channel of capacity 12 with no per-resource back pressure | "does not itself reduce payload size" | `gcp@v0.15.0: pkg/server/sotw/v3/ads.go:16-24`; `cko@537838d: design/002-ecds-rule-distribution.md:186` |
| Wildcard | ECDS has none | Legacy and explicit wildcard are implemented and can be turned off per server or per type | Refused | `gcp@v0.15.0: pkg/server/config/config.go:27-65` |
| Several resources per stream | Not sent by Envoy for a non-ADS source | Supported | Would "require per-resource authorization, revocation, and ACK/NACK handling" | `cko@537838d: design/002-ecds-rule-distribution.md:182-184` |
| TTL and heartbeat | "Support TTL removals for ECDS" was implemented in Envoy | `NewSnapshotCacheWithHeartbeating` exists for SotW; delta responses carry no TTL | Not used | `gcp@v0.15.0: pkg/cache/v3/simple.go:186-285`; ([envoy #15336](https://github.com/envoyproxy/envoy/issues/15336)) |
| REST fetch | `FetchExtensionConfigs` exists in the service | The docs call REST "*(This will soon be deprecated)*"; `LinearCache.Fetch` is "not implemented" | Not registered | `gcp@v0.15.0: docs/server.md`; `pkg/cache/v3/linear.go:653-655` |

CKO describes its protocol scope as "current implementation choices, not permanent exclusions", tracked in its issue #579 (`cko@537838d: design/002-ecds-rule-distribution.md:76`).

A library that keeps "one resource per stream" inherits a clean authorization and revocation model. Multi-resource support would touch the registry, the response budget, the NACK resolver and the lease model (inference in the CKO note).

Delta xDS and ADS were not analysed for their additional threats, such as per-resource authorization on multi-resource streams and removed-resources semantics (security note, gaps).

The legacy TTL expiry loop looks as if it removes the config of every ECDS watch on a shared ADS SotW stream when any one TTL expires. This is code reading only, UNVERIFIED by test, and it cannot happen with one stream per subscription (Envoy note).

### Scope options and what each costs

The use-cases note ranks scope as "first release", "later" and "out". The table restates that ranking as options with their trade-offs; the choice is left to the architecture work.

| Option | Contents | What supports it | What it costs or risks |
|---|---|---|---|
| ECDS only, SotW, one named resource per stream, payload-neutral | Any `TypedExtensionConfig`; HTTP filters tested, other filter kinds not blocked | Exactly what Envoy sends; the only proven consumer uses it; covers "another Wasm plugin" and "a dynamic module" without type-specific code | Leaves secrets in non-redacted extension configs unless consumers avoid them |
| Add SDS for generic secrets and gateway certificates | A second type on the same listener, authentication and authorization | Istio has a supported attachment API; Envoy has several generic-secret consumers; SDS types are redacted | Needs stricter rules for secret payloads and, for Istio's provider pattern, an mTLS or mesh-identity authenticator; no committed consumer was found |
| Add an mTLS or SPIFFE authenticator and an `envoy_grpc` attachment variant | A second credential path | Needed for Envoy Gateway, kgateway, Cilium and Istio's SDS-provider pattern | End-to-end setups are UNVERIFIED; certificate identity parsing is itself a vulnerability class (section 7) |
| Add delta and multi-resource streams | More of the protocol | Useful for SDS at scale or a non-Envoy client | Buys nothing for Envoy ECDS today; enters the area of go-control-plane's known deadlock and panic reports |
| Add the rate-limit config type | A non-Envoy ADS client | Documented upstream and already in go-control-plane | Exercises a different code path (ADS, not Envoy) |
| Serve LDS, CDS, RDS, VHDS, SRDS, EDS, LEDS, RTDS, ADS | Types the host control plane owns | None found | No attachment API points them elsewhere; no demand found |
| Implement `ext_proc`, `ext_authz`, rate-limit, access-log and similar servers | Data-path services | Share the edge problem | Not xDS, on the request path, attached first-class by control planes |

The ranking assumes the second consumer will run on Istio. If it is on Envoy Gateway, the use-cases note says the mutual-TLS authenticator and an `EnvoyPatchPolicy` wrapper move forward, and the instability of `EnvoyPatchPolicy` becomes a product risk that the research cannot remove.

No user was interviewed and no usage data exists. "Evidence of demand" in the notes means public issues, documentation and existing code.

Recap: ECDS is what Envoy lets a third party own with one name per stream, SDS is the only other type with a supported attachment and real use, and everything else either belongs to the host control plane or sits on the data path.

## 7/9 — Authorization gaps and unrecovered panics, not cryptography, cause most real vulnerabilities

The security note opened and verified forty-three advisories whose root cause is in an xDS or SDS serving plane, proxy-to-control-plane authentication, or a directly adjacent component. More than half are authorization or input-handling defects in code that the embedding project wrote around go-control-plane or grpc-go, not in those libraries (inference in that note).

The projects with the most recent advisories also changed their authentication design within the last 18 months: kgateway added authentication in 2.0.5 and 2.1.0, and Envoy Gateway added a token mode. New authentication paths are where the defects are (inference in the security note).

### The realistic attacker is a tenant workload that holds a valid token

Envoy treats its management server as trusted: "The control plane management server is generally trusted. We do not consider wire-level exploits against the xDS transport protocol to be a concern as a result." (`envoy@b45fd5c: docs/root/intro/arch_overview/security/threat_model.rst:90-91`). For Wasm and Lua "we assume that the dynamically loaded code is trusted" (same file, line 150).

Because Envoy does not defend against its management server, any party that can impersonate the server to a proxy, or make it serve chosen content, gains code execution inside the proxy when the extension type is Wasm or a dynamic module (inference). Server authentication to the proxy is therefore as important as proxy authentication to the server.

| Attacker position | Why the position is real | Evidence |
|---|---|---|
| A1: unauthenticated in-cluster network peer | "By default, all pods in a Kubernetes cluster are allowed to communicate with each other, and all network traffic is unencrypted." | ([Kubernetes multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/)); CVE-2025-64323; CVE-2026-53714 |
| A2: compromised or malicious tenant workload with its own ServiceAccount token | A mesh identity is "a workload certificate or a service account token with audience `istio-ca`, which any user who can create a pod can obtain" | ([GHSA-635j-qv98-9275](https://github.com/istio/istio/security/advisories/GHSA-635j-qv98-9275)) |
| A3: tenant who can create attachment or reference objects | A namespace admin became a cluster-wide Secret reader through a tenant-authored object; CKO states that "pod-create permission in the namespace must be treated as equivalent to 'may read this Engine's rules'" | ([GHSA-gmx8-fhfh-mgjx](https://github.com/envoyproxy/gateway/security/advisories/GHSA-gmx8-fhfh-mgjx)); `CKO@b008a6c: internal/xds/authorize.go:288-294` |
| A4: compromised proxy | A compromised application "can tamper with the proxy", including "exfiltration of private key material" | ([Istio security model](https://istio.io/latest/docs/ops/deployment/security-model/)) |
| A5: malicious or buggy library consumer | An interceptor registered for streams but not unary RPCs; an SDS server whose `ID()` ignored the caller; `grpc.MaxRecvMsgSize(math.MaxInt32)` in production | CVE-2026-53714; ([GHSA-qxh6-6qr5-cmv3](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3)); `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:371` |
| A6: on-path attacker | A data plane sent its token over an unverified TLS connection when no CA was configured; kgateway still ships xDS TLS disabled by default | ([GHSA-wvmp-6r4v-j6cv](https://github.com/kumahq/kuma/security/advisories/GHSA-wvmp-6r4v-j6cv)); `kgateway@bb9b486: api/settings/settings.go:275-277` |
| A7: compromise of the server itself | The server receives replayable credentials | See "Token replay" below |

A2 is the default adversary for design purposes: every control that only stops unauthenticated peers leaves the multi-tenant problem unsolved (inference in the security note).

The assets are the resource payloads, the proxy bearer tokens presented to the server, the server's TLS key and CA, the server's own ServiceAccount token, and the availability of three things: the server, the Kubernetes API server behind TokenReview, and the proxies.

No public incident data was found for a third-party (non-mesh-owner) xDS server specifically. All evidence comes from mesh-owned and gateway-owned control planes.

### Authentication: every surveyed plane uses TokenReview or certificates, and the failures are in coverage

| Project | Transport | Proxy credential | Validation | Audience | Evidence |
|---|---|---|---|---|---|
| Istio (istiod 15012) | TLS, `ClientAuth: tls.VerifyClientCertIfGiven`, minimum TLS 1.2 by default | Projected token `istio-token`, 43200 s, or workload client certificate | TokenReview with no result cache, or certificate identities from the verified chain | `istio-ca` | `istio@a68857f: pilot/pkg/bootstrap/server.go:823, 832`; `security/pkg/k8s/tokenreview/k8sauthn.go:45-54`; `security/pkg/server/ca/authenticate/kubeauth/kube_jwt.go:130` |
| Istio (istiod 15010) | Plaintext | None | None: "The plaintext xDS port 15010 requires no authentication" | n/a | ([GHSA-r567-vfff-9c27](https://github.com/istio/istio/security/advisories/GHSA-r567-vfff-9c27)) |
| kgateway | TLS optional and off by default; minimum TLS 1.2 when on | Projected token `xds-token`, 43200 s | TokenReview through Istio's `ValidateK8sJwt`; authentication on by default | `kgateway` | `kgateway@bb9b486: api/settings/settings.go:271-277`; `pkg/kgateway/setup/authn.go:23, 76` |
| Envoy Gateway, controller-namespace mode (default) | Mutual TLS, TLS 1.3, `RequireAndVerifyClientCert`, certificate reloaded per handshake | Client certificate from the project's own CA | X.509 chain | n/a | `envoy-gateway@4b0f61c: internal/crypto/cert_load.go:35-56`; `internal/xds/runner/runner.go:216` |
| Envoy Gateway, gateway-namespace mode | Server TLS | Projected token `sa-token`, 3600 s | TokenReview; the pod name from `user.extra` must equal the xDS node ID; stream and unary interceptors | `envoy-gateway.<ns>.svc.<domain>` | `envoy-gateway@4b0f61c: internal/xds/runner/runner.go:225-243`; `internal/xds/server/kubejwt/tokenreview.go:37-76`; `internal/xds/server/kubejwt/jwtinterceptor.go:47-125` |
| Kuma on Kubernetes | TLS, CA injected into sidecars by the webhook | Pod ServiceAccount token | TokenReview without `spec.audiences`; token namespace and name compared with the Pod | None (API-server audience) | `kuma@6d104cc: pkg/xds/auth/k8s/authenticator.go:67-71, 96-108` |
| Kuma Universal | TLS | Kuma-issued JWT | Signature check and a revocation list; "Authentication between the control plane and data planes is only checked at connection start" | n/a | ([Kuma dp-auth](https://kuma.io/docs/latest/production/secure-deployment/dp-auth/)) |
| Consul on Kubernetes | gRPC to servers | Consul ACL token obtained with the pod's ServiceAccount JWT | The Consul leader "uses the TokenReview API to validate the provided JWT" | Not mentioned in the docs | ([Consul Kubernetes auth method](https://developer.hashicorp.com/consul/docs/secure/acl/auth-method/k8s)) |
| Cilium | Unix domain socket, mode 0660 | Filesystem permission only | None | n/a | `cilium@282a118: pkg/envoy/xds_server.go:287-305`; `pkg/envoy/grpc.go:40` |
| Contour | TLS with client and server certificates from a shared CA | Client certificate | X.509 chain | n/a | ([Contour gRPC TLS how-to](https://projectcontour.io/docs/main/grpc-tls-howto/)) |
| SPIRE (SDS only) | Unix domain socket | None; "the Agent attests Envoy" | Workload attestation | n/a | ([SPIFFE Envoy guide](https://spiffe.io/docs/latest/microservices/envoy/)) |
| CKO | Server TLS 1.3 | The pod's default token, read by Envoy's `file_based_metadata` credential | TokenReview with a success-only cache keyed by SHA-256 of the token, periodic revalidation, per-source failure limiter | API-server audience by default; an optional configured audience must appear in `status.audiences` | `CKO@b008a6c: internal/xds/auth.go:92, 124-147, 223-230, 292-297`; `internal/xds/listener.go:362-367` |

| Authentication threat | Evidence from real vulnerabilities | Mitigation observed |
|---|---|---|
| An unauthenticated peer opens a stream and reads config | kgateway's xDS interface had no authentication (CVE-2025-64323, [GHSA-4766-x535-jw3r](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-4766-x535-jw3r)) | Authentication mandatory and on by default, at admission, for every registered method |
| Authentication applied to one RPC variant or message type only | Envoy Gateway's JWT check was a stream interceptor only, so unary Fetch RPCs were unauthenticated, and it validated only `DeltaDiscoveryRequest` (CVE-2026-53714, [GHSA-22xc-xg2r-9j7v](https://github.com/envoyproxy/gateway/security/advisories/GHSA-22xc-xg2r-9j7v)) | Register only served methods; authenticate from transport and headers, not from message type. CKO registers only the stream method (`CKO@b008a6c: internal/xds/server.go:229-257`) |
| A token for another audience is accepted | TokenReview: a client "that sets the spec.audiences field should validate that a compatible audience identifier is returned in the status.audiences field" ([TokenReview v1](https://kubernetes.io/docs/reference/kubernetes-api/authentication-resources/token-review-v1/)) | Set `spec.audiences` and require the audience in `status.audiences` (`CKO@b008a6c: internal/xds/auth.go:292-297`) |
| A stale token from a deleted pod is accepted | Offline validators "do not verify the claims embedded in the JWT token to be current and still valid" ([Managing service accounts](https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/)) | TokenReview, periodic revalidation, bounded stream lifetime (`CKO@b008a6c: internal/xds/limits.go:64-68`) |
| A missing claim crashes the server | Indexing a missing `pod-name` entry in TokenReview `extra` crashed Envoy Gateway's xDS server ([GHSA-2fvr-33wm-m245](https://github.com/envoyproxy/gateway/security/advisories/GHSA-2fvr-33wm-m245)) | Treat TokenReview output as untrusted input; a missing claim is an authentication failure |
| Token pre-parsing is attack surface | Kuma's validator panicked on a non-string `kid` before any signature check ([GHSA-5mxq-7xq4-3vx8](https://github.com/kumahq/kuma/security/advisories/GHSA-5mxq-7xq4-3vx8)) | Bound and validate before parsing; recover panics |
| An identity is forged in a client certificate | Istio's SAN extractor returned extra identities from a mis-encoded SAN (CVE-2026-145366, [GHSA-jjv7-h974-mjch](https://github.com/istio/istio/security/advisories/GHSA-jjv7-h974-mjch)); Cilium accepted another identity's certificate appended to the chain (CVE-2026-83620, [GHSA-33qq-jq9c-6gcc](https://github.com/cilium/cilium/security/advisories/GHSA-33qq-jq9c-6gcc)) | Standard-library URI SANs from the verified leaf only; exactly one URI SAN; trust-domain check ([X509-SVID](https://github.com/spiffe/spiffe/blob/main/standards/X509-SVID.md)) |
| A rogue server impersonates the library to proxies | Kuma's data plane skipped server verification when no CA was configured, then sent its token (CVE-2026-52724) | Server TLS with the CA pinned in the proxy config; a missing CA is an error |
| A bearer token is sent over plaintext or unverified TLS | kgateway ships xDS TLS off by default while authenticating by bearer token (`kgateway@bb9b486: api/settings/settings.go:275-277`) | Refuse to serve token authentication without TLS |
| A fallback substitutes a default | A JWKS fetch failure exposed hard-coded default keys (CVE-2026-31837, [GHSA-v75c-crr9-733c](https://github.com/istio/istio/security/advisories/GHSA-v75c-crr9-733c)) | A failed key or identity lookup must deny |
| Trust by source address | Localhost access to istiod allowed impersonating any workload identity (CVE-2022-39388, [GHSA-6c6p-h79f-g6p4](https://github.com/advisories/GHSA-6c6p-h79f-g6p4)); Kuma leaked an admin token through permissive CORS plus localhost-is-admin (CVE-2026-45021, [GHSA-3vcp-chfh-f6r2](https://github.com/kumahq/kuma/security/advisories/GHSA-3vcp-chfh-f6r2)) | No address-based trust, loopback included |
| A pod mimics a gateway pod to qualify its ServiceAccount | CKO counts a pod only if Running, not terminating and controlled by an `apps/v1` ReplicaSet or Deployment, "because the label is self-assertable" | Consumer RBAC on pod creation; document the equivalence (`CKO@b008a6c: internal/xds/authorize.go:281-294`) |

A mesh certificate authenticates the mesh, not the tenant: istiod's "Port 15012 requires mTLS but accepts any valid workload identity in the mesh" ([GHSA-r567-vfff-9c27](https://github.com/istio/istio/security/advisories/GHSA-r567-vfff-9c27)). Authentication alone is therefore not a denial-of-service barrier, and pre-subscription code paths must be crash-proof for any authenticated tenant (inference in the Istio note).

The code-level root causes of CVE-2022-23635 and CVE-2022-39388 were not published: UNVERIFIED.

### Token replay: no credential is both portable and non-replayable without touching the pod template

Kubernetes states that the default mounted token "is bound to the specific Pod and has the kube-apiserver as its audience" ([Managing service accounts](https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/)). Audience and lifetime "are _not_ configurable on the default ServiceAccount token"; a different audience needs a `serviceAccountToken` projected volume in the Pod `spec` ([Configure service accounts](https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/)).

"There is no specific mechanism to invalidate a token issued via TokenRequest. If you no longer trust a bound service account token for a Pod, you can delete that Pod." ([Managing service accounts](https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/)).

A TokenReview with no `spec.audiences` validates the token for the API-server audience. A server that accepts the default token therefore receives, on every new stream, a credential that the API server also accepts for that ServiceAccount until it expires or the pod is deleted. CKO does this by default (`CKO@b008a6c: design/002-ecds-rule-distribution.md:88`) and Kuma does it on Kubernetes (`kuma@6d104cc: pkg/xds/auth/k8s/authenticator.go:67-71`).

The effect is that a compromise of the library-based server, or of its logs or memory, yields live API-server credentials for every connected gateway ServiceAccount (inference from the two Kubernetes statements; no project was found documenting it for an xDS server).

Envoy reads a token from a file; it cannot call the TokenRequest API. A dedicated-audience token therefore needs either a projected volume, which requires changing the pod template, or a component with `serviceaccounts/token` create permission that mints tokens and delivers them another way (inference in the security note).

| Authentication mode | Replay exposure | Needs a pod-template change? | Other costs | Evidence |
|---|---|---|---|---|
| Default ServiceAccount token (API-server audience) | Replayable to the Kubernetes API with the gateway's RBAC | No | Works wherever `google_grpc` and `file_based_metadata` exist | `CKO@b008a6c: design/002-ecds-rule-distribution.md:86-88` |
| Istio's `istio-token` (audience `istio-ca`) | Replayable to istiod's CA and xDS as the gateway's identity; "arguably worse" for a gateway whose ServiceAccount has little RBAC. Not tested | No | Couples to Istio | `istio@a68857f: security/pkg/server/ca/authenticate/kubeauth/kube_jwt.go:130`; `pkg/security/security.go:145` |
| Dedicated-audience projected token | None outside the library's server | Yes; an `EnvoyFilter` cannot make that change | kgateway and Envoy Gateway can do it because they own the Deployment | ([Projected volumes](https://kubernetes.io/docs/concepts/storage/projected-volumes/)) |
| Mutual TLS with the mesh workload certificate | None: the private key never leaves the pod | No in a mesh | Couples to one mesh; needs the root from `istio-ca-root-cert` with rotation; still needs authorization by namespace and ServiceAccount. That an `EnvoyFilter`-defined cluster can reference SDS secret `default` for the ECDS connection is UNVERIFIED end to end | `istio@a68857f: pkg/spiffe/spiffe.go:319-353`; `pkg/security/security.go:52, 108, 112` |
| Kubernetes `podCertificate` projected volume | None | Yes | "Stable since Kubernetes v1.37"; signers "may… refuse to issue certificates to your pod" | ([Projected volumes](https://kubernetes.io/docs/concepts/storage/projected-volumes/)) |
| Offline JWT validation (JWKS) | As the token's audience | No | Loses pod-deletion revocation; adds a fetch-and-cache component that produced three advisories in comparable code (CVE-2026-145370, CVE-2026-31837, GHSA-5mxq-7xq4-3vx8) | ([Kubernetes service accounts](https://kubernetes.io/docs/concepts/security/service-accounts/)) |

The security note calls the default authentication mode "the single highest-leverage decision still open". It also infers that "audience" should be mandatory configuration with no silent default.

If the library revalidates open streams, it must hold the bearer token in memory, which makes process memory (core dumps, heap profiles) a token store. CKO keys its cache by SHA-256 but still holds the raw token per stream for revalidation (`CKO@b008a6c: internal/xds/auth.go:319-322, 366`).

The Kubernetes API server's own token cache keys with "HMAC with SHA-256 and a random key… to prevent precomputation and length extension attacks" (`apiserver v0.37.2: pkg/authentication/token/cache/cached_token_authenticator.go:80-82`).

Whether Consul's Kubernetes auth method supports or enforces a token audience was not found.

### Authorization: the recurring root cause is authenticating one value and authorizing on another

go-control-plane selects the snapshot by a hash of the client-supplied node: `nodeID := cache.hash.ID(request.GetNode())` (`go-control-plane@bb8feea: pkg/cache/v3/simple.go:448, 680, 847`). It also exposes unary `Fetch*` methods for every type, including `FetchSecrets` and `FetchExtensionConfigs` (`go-control-plane@bb8feea: pkg/server/v3/server.go:233-301`).

| Authorization threat | Evidence from real vulnerabilities | Mitigation observed |
|---|---|---|
| Node ID or node metadata is used as identity | Istio validated a token against one cluster and served secrets by the client-claimed `CLUSTER_ID`: "The two were never compared" (CVE-2026-145237, [GHSA-gf6w-6mxv-5fj4](https://github.com/istio/istio/security/advisories/GHSA-gf6w-6mxv-5fj4)) | Ignore `Node` for decisions and overwrite it before the cache (`CKO@b008a6c: internal/xds/server.go:785-788`) |
| A node hash ignores the caller | kgateway's SDS `ID()` "ignores the caller's Node identity and always maps to the single populated snapshot" ([GHSA-qxh6-6qr5-cmv3](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3)) | A server-derived cache key |
| An optional binding becomes a bypass | A Kuma label became the SPIFFE ID without being bound to the token (CVE-2026-18677, [GHSA-744g-c785-x65q](https://github.com/kumahq/kuma/security/advisories/GHSA-744g-c785-x65q)); a zone's in-band identifier was trusted over the authenticated zone ([GHSA-m58j-fjmc-h3g4](https://github.com/kumahq/kuma/security/advisories/GHSA-m58j-fjmc-h3g4)) | Bind identity inputs to the credential or reject |
| Authenticated is treated as authorized for any name | Any Consul `service:write` token could register a proxy for another service (CVE-2021-38698, [HCSEC-2021-24](https://discuss.hashicorp.com/t/hcsec-2021-24-consul-missing-authorization-check-on-txn-apply-endpoint/29026)); a SPIRE agent obtained an SVID it was not authorized for (CVE-2021-27098, [GHSA-h746-rm5q-8mgq](https://github.com/spiffe/spire/security/advisories/GHSA-h746-rm5q-8mgq)) | A mandatory per-request decision on `(identity, resource name)`, default deny |
| A shared cache is read before authorization | An authorized client could retrieve any TLS key cached in istiod's xDS cache (CVE-2021-34824, [ISTIO-SECURITY-2021-007](https://istio.io/latest/news/security/istio-security-2021-007/)) | Authorize before any cache read; key caches by authorization scope |
| A wildcard or empty-name subscription returns everything | For wildcard the server uses "site-specific business logic to determine the full set of resources" ([xDS protocol](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)) | CKO accepts exactly one name with a fixed prefix and rejects `*` and `?` (`CKO@b008a6c: internal/xds/server.go:622-630, 705-709`) |
| A resource-existence oracle | Peer-visible errors elsewhere include internal detail: istiod returns the authenticator error string (`istio@a68857f: pilot/pkg/xds/ads.go:224`); kgateway returns all authenticator failure messages (`kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:390-391`) | CKO returns the same answer for "unknown, expired, and unauthorized resources" (`CKO@b008a6c: internal/xds/authorize.go:378-380`) |
| Resource names collide across tenants | Name collisions between synced objects let one namespace overwrite another's SDS resource (CVE-2026-77531, [GHSA-xqhm-7xhv-6ppj](https://github.com/cilium/cilium/security/advisories/GHSA-xqhm-7xhv-6ppj)) | Names include namespace and UID with an unambiguous structure (`CKO@b008a6c: design/002-ecds-rule-distribution.md:62-68`) |
| A tenant-controlled attachment object redirects another tenant's proxy | Consul let a service owner patch remote proxies through an Envoy extension (CVE-2023-2816, [HCSEC-2023-16](https://discuss.hashicorp.com/t/hcsec-2023-16-consul-envoy-extension-downstream-proxy-configuration-by-upstream-service-owner/54525)) | An owner-consent handshake for cross-namespace attachment; RBAC on attachment objects |
| A cross-namespace reference is accepted without consent | kgateway rendered another namespace's OAuth2 client secret into SDS output (CVE-2026-102688, [GHSA-36fr-64g3-wqx4](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-36fr-64g3-wqx4)); Envoy Gateway accepted a cross-namespace backendRef (CVE-2026-53718, [GHSA-fcrp-7gc2-93g7](https://github.com/envoyproxy/gateway/security/advisories/GHSA-fcrp-7gc2-93g7)) | "Implementations that support ReferenceGrant MUST NOT permit cross-namespace references which have no grant" ([gateway-api ReferenceGrant types](https://github.com/kubernetes-sigs/gateway-api/blob/main/apis/v1beta1/referencegrant_types.go)) |
| A tenant object makes the operator grant its own identity | A tenant-authored object made the controller run a tenant-controlled pod with the controller's own ServiceAccount ([GHSA-gmx8-fhfh-mgjx](https://github.com/envoyproxy/gateway/security/advisories/GHSA-gmx8-fhfh-mgjx)) | Validate tenant-authored objects against controller-owned names and identities |
| A revoked identity keeps receiving updates | Cilium kept using secrets after a ReferenceGrant was revoked (CVE-2024-42486, [GHSA-vwf8-q6fw-4wcm](https://github.com/cilium/cilium/security/advisories/GHSA-vwf8-q6fw-4wcm)) | CKO: revalidation every 2 min, mapping staleness limit 5 min, stream lifetime 10 min with jitter, immediate revoke callbacks (`CKO@b008a6c: internal/xds/limits.go:64-72`; `internal/xds/authorize.go:89-92, 487-527`) |
| A path-based or method-based deny rule is bypassed | A non-canonical `:path` routed correctly but did not match deny rules (CVE-2026-33186, [GHSA-p77j-4mvh-x3m3](https://github.com/grpc/grpc-go/security/advisories/GHSA-p77j-4mvh-x3m3)) | An allow-list of exact methods |
| An alternative entry point skips the authorization context | Istio's debug handler over xDS did not set the caller namespace (CVE-2026-31838, [GHSA-974c-2wxh-g4ww](https://github.com/istio/istio/security/advisories/GHSA-974c-2wxh-g4ww)) | Every registered generator needs its own authorization rule; default-deny unknown type URLs |

Three bugs (CVE-2021-34824, CVE-2026-145237, CVE-2026-145366) share one shape: authorization evaluated against something other than the cryptographically verified identity. The Istio note's design rule is one verified identity object, created once at stream start and used by every later decision (inference).

CKO is explicit about a residual risk: "An interrupted watch can therefore refresh a mapping from stale data; the bound alone does not guarantee revocation during a watch partition" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:90`). It also has no ServiceAccount watch, so a rotated ServiceAccount is caught by the next refresh event or the staleness bound (`cko@537838d: internal/controller/publication_controller.go:96-99`).

"Workloads sharing a ServiceAccount also share its Engine access" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:86`).

No source discussed timing side channels on xDS authorization. The security note treats response timing as an open risk.

### Leaks: Envoy does not redact extension configs, and admin or debug exposure is a frequent advisory class

| Leak threat | Evidence from real vulnerabilities | Mitigation observed |
|---|---|---|
| Secrets in an extension config are visible in `/config_dump` | Redaction covers only fields annotated `(udpa.annotations.sensitive) = true`; `PluginConfig.configuration` and `VmConfig.configuration` carry no annotation (`envoy@b45fd5c: api/envoy/extensions/wasm/v3/wasm.proto:117, 181`). A path traversal from Envoy Gateway's metrics endpoint reached `/config_dump` (CVE-2025-24030, [GHSA-j777-63hf-hx76](https://github.com/envoyproxy/gateway/security/advisories/GHSA-j777-63hf-hx76)) | Document it; prefer SDS references; the consumer secures the admin interface |
| The proxy admin interface is reachable | Kuma's readiness port forwarded the admin API ([GHSA-r9pv-x3pm-4r2w](https://github.com/kumahq/kuma/security/advisories/GHSA-r9pv-x3pm-4r2w)); Cilium's world-accessible admin socket exposed TLS secrets (CVE-2026-49445, [GHSA-3fcv-jvfp-m4q9](https://github.com/cilium/cilium/security/advisories/GHSA-3fcv-jvfp-m4q9)); a Contour ExternalName service reached it (CVE-2021-32783, [GHSA-5ph6-qq5x-7jwc](https://github.com/projectcontour/contour/security/advisories/GHSA-5ph6-qq5x-7jwc)) | Outside the server; health endpoints must expose only health |
| Debug, reflection, channelz or pprof on the proxy-facing listener | Istio's debug xDS type parsed a resource name, ignored the error and dereferenced nil before the authorization check (CVE-2026-145238, [GHSA-635j-qv98-9275](https://github.com/istio/istio/security/advisories/GHSA-635j-qv98-9275)) | Register none; grpc-go ships reflection, channelz and `admin` as opt-in, experimental registrations (`grpc-go v1.85.0: reflection/serverreflection.go:86-146`) |
| Tokens or payloads in logs | grpc-go 1.64.0 printed all metadata, including authorization headers, when a context was logged ([GHSA-xr7q-jx4m-x55m](https://github.com/grpc/grpc-go/security/advisories/GHSA-xr7q-jx4m-x55m)); Cilium debug mode logged TLS private keys (CVE-2023-29002, [GHSA-pg5p-wwp8-97g8](https://github.com/cilium/cilium/security/advisories/GHSA-pg5p-wwp8-97g8)) | "Tokens are never logged and never used as metric labels" (`CKO@b008a6c: internal/xds/auth.go:81-82`) |
| Internal detail in errors to peers | Envoy Gateway returns the Kubernetes API client error text to the peer when the TokenReview call itself fails (`envoy-gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:47`) | Fixed strings such as "authentication failed" (`CKO@b008a6c: internal/xds/server.go:261, 534, 560, 782`) |
| Log injection through peer-controlled strings | Envoy Gateway CVE-2025-25294 ([GHSA-mf24-chxh-hmvj](https://github.com/envoyproxy/gateway/security/advisories/GHSA-mf24-chxh-hmvj)) | Structured logging; bound and sanitise peer strings (`CKO@b008a6c: internal/xds/server.go:674-698`) |
| A peer can trigger error-level logs at will | kgateway logs the full list of authenticator failure reasons at error level for every failed attempt (`kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:390`) | CKO logs unauthorized subscriptions at reduced verbosity and without the client-supplied resource name (`CKO@b008a6c: internal/xds/server.go:753-755`) |
| Payloads or tokens persisted | CKO keeps payloads in memory only: "Snapshots are local to each replica; Kubernetes stores accepted metadata, not historical payloads" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:125`) | In-memory payloads; never write tokens to API objects |
| A fetched URL result leaks through xDS | istiod fetched a tenant-supplied `jwksUri` and the result could leak through xDS config (CVE-2026-41413, [GHSA-fgw5-hp8f-xfhc](https://github.com/istio/istio/security/advisories/GHSA-fgw5-hp8f-xfhc)) | No server-side fetch of tenant URLs |

A payload sent as `TypedStruct` or as an unknown `Any` is never redacted (inference; `envoy@b45fd5c1a6: source/common/protobuf/utility.h:613`; `source/common/protobuf/utility.cc:516-522`). `config_dump` prints each ECDS entry with the full config, `version_info` and `last_updated` (`envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:306-324`).

Envoy `main` adds that "Issues that can only be exploited via Envoy's admin interface are not covered by the threat model" (`envoy@b45fd5c1a6: docs/root/intro/arch_overview/security/threat_model.rst:73-78`).

TLS policy differs between projects: CKO and Envoy Gateway require TLS 1.3; kgateway and istiod use a TLS 1.2 minimum (`CKO@b008a6c: internal/xds/listener.go:362-367`; `envoy-gateway@4b0f61c: internal/crypto/cert_load.go:40, 50`; `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:404, 410`; `istio@a68857f: pilot/pkg/bootstrap/server.go:832-836`).

OpenShift TLS profiles define Old (TLS 1.0 minimum), Intermediate (TLS 1.2 minimum), Modern (TLS 1.3 minimum) and Custom ([openshift/api TLS profile types](https://github.com/openshift/api/blob/master/config/v1/types_tlssecurityprofile.go)). The OpenShift default profile, commonly Intermediate, was not confirmed: UNVERIFIED. The security note infers that a consumer-supplied `*tls.Config` hook is needed for such profiles and for FIPS builds.

Whether Envoy logs ECDS payload fragments on a NACK was not checked. CKO truncates the proxy's rejection message to 8 KiB, which suggests the text can be large; its content is UNVERIFIED.

The two audit documents cited by the security note are local-only. The CKO note found that `SECURITY_AUDIT.md` and `.findings-to-track.md` are untracked files excluded by `.gitignore:37`, are not part of `cko@537838d`, date from 2026-04-14, and audit a deleted HTTP cache server. The security note cites them as `CKO@b008a6c: SECURITY_AUDIT.md:…`. This report uses them only as a list of problem classes, as the CKO note advises.

### Integrity: the protocol gives the server full control and almost no signals

| Integrity threat | Evidence | Mitigation observed |
|---|---|---|
| An empty or missing snapshot is interpreted as removal | "The SotW protocol variants do not provide any explicit mechanism to determine when a requested resource does not exist" ([xDS protocol](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)) | "A missing snapshot must not produce an empty successful response that Envoy could interpret as removal" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:78`) |
| A replica serves older or different content | "readiness does not guarantee identical snapshots across replicas" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:125`) | Content-derived versions; a single acceptance authority; replicas publish "only when the identities and hashes match" (`:9, :54-56`) |
| A client manipulates version or nonce to force resends | Nonces are "valid only in the context of an individual xDS stream" | Server-tracked version and nonce per stream; an ACK cannot be turned into a resend by a client-chosen `version_info` (`CKO@b008a6c: internal/xds/server.go:613-620`) |
| An ACK is treated as proof that config is enforced | An ACK "does not mean that the configuration has been applied successfully" | "`Ready`… does **not** mean that a proxy ACKed it" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:58`) |
| Envoy re-accepts hash-equal content without rebuilding | Envoy issue #48760 (section 2) | A per-process epoch and generation tag so "a retry always carries other bytes" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:80`) |
| A malicious module is fetched by the proxy | Envoy Gateway's fetcher treated the digest as optional and checked it after decompression (CVE-2026-53716, [GHSA-cxpq-8v7q-cg56](https://github.com/envoyproxy/gateway/security/advisories/GHSA-cxpq-8v7q-cg56)) | Envoy's `RemoteDataSource.sha256` is required (`envoy@b45fd5c: api/envoy/config/core/v3/base.proto:618`); CKO requires URL and SHA-256 together |
| A fetcher downgrades transport | An HTTPS fetch silently retried over HTTP with the same registry credentials ([GHSA-vp65-6644-qpqj](https://github.com/envoyproxy/gateway/security/advisories/GHSA-vp65-6644-qpqj)) | No plaintext fallback on a path that carries credentials |
| On-path modification of config in transit | kgateway's default plaintext xDS (counter-example) | TLS with server authentication at minimum |
| A server compromise yields code execution in every proxy | Envoy assumes loaded code is trusted | Digest pinning by an authority separate from the serving replica; a separate serving deployment is an open decision in CKO (`CKO@b008a6c: design/002-ecds-rule-distribution.md:174-178`) |

CKO chose not to fetch remote bytes at all ("CKO does not fetch, cache, or proxy them") and states the remaining exposure: it "does not enforce a destination allowlist or block private and cluster-internal destinations… TLS and digest verification do not replace those controls" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:100-102`).

Cross-replica consistency cannot be guaranteed by the library alone (inference in the security note). It can require a content-derived version and expose the version each replica serves, so the consumer can detect skew.

No public advisory was found in which an xDS server served a rolled-back config because of replica skew. That risk is argued from design documents only.

Config-driven proxy crashes are usually fixed in the open as bugs, in line with Envoy's threat model. No published Envoy advisory has its root cause in the ECDS client, and ECDS memory-safety bugs were fixed without a CVE in 1.28.0, 1.31.0, 1.40.0 and on `main` (`envoy@b45fd5c1a6: changelogs/1.28.0.yaml:160-162`; `changelogs/1.31.0.yaml:213-215`; `changelogs/1.40.0.yaml:901-912`). A server must therefore assume that a bad config can crash or freeze a proxy (inference in the Envoy note).

### Denial of service: one uncaught panic is a full outage, and grpc-go's defaults are permissive

"Since the per-RPC goroutine does not recover from panics, the entire server process would terminate" (grpc-go CVE-2026-84445, [GHSA-2v4p-qf9q-27wj](https://github.com/grpc/grpc-go/security/advisories/GHSA-2v4p-qf9q-27wj)). istiod, Kuma, grpc-go and Envoy Gateway each shipped such a panic in 2026.

| Panic | Cause | State of the fix |
|---|---|---|
| Istio CVE-2026-145368 ([GHSA-r567-vfff-9c27](https://github.com/istio/istio/security/advisories/GHSA-r567-vfff-9c27)) | A NACK for a type the stream never subscribed to dereferenced nil; "Nothing on the xDS stream path recovers the panic — istiod registers gRPC interceptors for unary calls only" | Nil guard added in both paths (`istio@a68857f046: pkg/xds/server.go:364-369`; `pilot/pkg/xds/delta.go:371-376`); no stream interceptor or `recover()` exists on `master`, so the fix removes this crash and not the class |
| Kuma ([GHSA-5mxq-7xq4-3vx8](https://github.com/kumahq/kuma/security/advisories/GHSA-5mxq-7xq4-3vx8)) | "The dataplane (xDS) gRPC server has no panic recovery around its stream handlers" | Unary and stream recovery interceptors (`kuma@6d104cc: pkg/dp-server/server/recovery.go:16-52`) |
| Envoy Gateway ([GHSA-2fvr-33wm-m245](https://github.com/envoyproxy/gateway/security/advisories/GHSA-2fvr-33wm-m245)) | Indexing an absent TokenReview `extra` entry | Fixed in 1.8.5 and 1.9.2 |
| grpc-go CVE-2026-84445 | An interceptor indexed an empty authority slice | 1.82.2, 1.83.2, 1.84.0 |

go-control-plane has no `recover()` in `pkg/server` (`go-control-plane@bb8feea`, search on 2026-12-08). CKO recovers around the TokenReview client call (`CKO@b008a6c: internal/xds/auth.go:266-275`).

Of the eleven in-scope Istio bulletins the Istio note reviewed, at least seven include a crash reachable by a low-privilege or unauthenticated party (inference in that note).

| grpc-go `v1.85.0` setting | Default | Evidence (`grpc-go v1.85.0`) |
|---|---|---|
| Max concurrent streams per connection | `math.MaxUint32` | `server.go:189` |
| Max receive message | 4 MiB | `server.go:61, 190` |
| Max send message | `math.MaxInt32` | `server.go:62, 191` |
| Connection (handshake) timeout | 120 s | `server.go:192, 580-589` |
| Max header list size | 16 MiB (8 KiB only behind an experimental environment variable) | `internal/transport/defaults.go:48`; `internal/envconfig/envconfig.go:126-133` |
| Keepalive time and timeout | 2 h and 20 s | `keepalive/keepalive.go:81, 85` |
| Max connection idle, age and grace | Infinity; age gets ±10% jitter when set | `keepalive/keepalive.go:69-77` |
| Enforcement `MinTime` and `PermitWithoutStream` | 5 min and false | `keepalive/keepalive.go:94, 98` |
| Queued control-frame throttle | 10000 in source | `internal/envconfig/envconfig.go:145-154` |

The go-control-plane note left grpc-go's default message sizes UNVERIFIED ("commonly stated as 4 MiB receive, unlimited send"). The security note read them in source: 4 MiB receive and `math.MaxInt32` send.

A conflict exists in grpc-go's own material. The `v1.82.1` release notes say the control-frame limit default "is 100 frames, excluding DATA and HEADERS" ([v1.82.1 release](https://github.com/grpc/grpc-go/releases/tag/v1.82.1)), while `v1.85.0` source sets the default to 10000 (`grpc-go v1.85.0: internal/envconfig/envconfig.go:154`).

| Project | Concurrent streams | Max receive | Keepalive and enforcement | Connection age | Evidence |
|---|---|---|---|---|---|
| Istio | 100000 | 4 MiB | Time 30 s, timeout 10 s, `MinTime` = time/2 | Infinity by default, 10 s grace | `istio@a68857f: pilot/pkg/features/tuning.go:27-28, 34-35`; `pkg/keepalive/options.go:35, 38, 74-75` |
| Envoy Gateway | Not set | 32 MiB default, configurable | `MinTime` 15 s, `PermitWithoutStream` true | Random 10, 11 or 12 h, 2 min grace | `envoy-gateway@4b0f61c: internal/xds/runner/runner.go:75, 130-131, 165-167, 199-211` |
| Kuma | 1000000 | Not set | Time and timeout 15 s, `MinTime` 15 s | Not set | `kuma@6d104cc: pkg/dp-server/server/server.go:34-35, 71-83` |
| kgateway | Not set (default unlimited) | `math.MaxInt32` | Not set | Not set | `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:370-372` |
| Cilium | None (`grpc.NewServer()`), Unix socket only | Default | Default | Default | `cilium@282a118: pkg/envoy/grpc.go:40` |
| CKO | 8 per connection; 512 streams per replica; per-identity, per-namespace and per-pod caps | 256 KiB request, 16 MiB response | HTTP/2 idle 15 s, read-idle ping 1 min, ping timeout 15 s | Stream lifetime 10 min plus up to 10% jitter | `CKO@b008a6c: internal/xds/listener.go:70-111, 169-196`; `internal/xds/limits.go:38-84` |

CKO serves gRPC through `golang.org/x/net/http2.Server` and `grpc.Server.ServeHTTP`, not grpc-go's own transport (`CKO@b008a6c: internal/xds/listener.go:180-196, 421`). grpc-go keepalive and stream options therefore do not apply there, and different advisory streams apply to each transport. The security note calls this "a real design fork" (inference).

| HTTP/2 attack | Identifier | Go or `x/net` fix | grpc-go fix | Evidence |
|---|---|---|---|---|
| Ping flood, reset flood | CVE-2019-9512, CVE-2019-9514 | Go 1.11.13, 1.12.8 | Not researched | ([GO-2022-0536](https://pkg.go.dev/vuln/GO-2022-0536)) |
| Settings flood | CVE-2019-9515 | No Go record found under `golang.org/x/net` | grpc-go throttles queued PING and SETTINGS responses; fixed version UNVERIFIED | `grpc-go v1.85.0: internal/transport/controlbuf.go:101-117` |
| Rapid Reset | CVE-2023-44487 | Go 1.20.10, 1.21.3; `x/net` 0.17.0 | 1.56.3, 1.57.1, 1.58.3, 1.59.0 | ([GO-2023-2102](https://pkg.go.dev/vuln/GO-2023-2102); [GHSA-m425-mq94-257g](https://github.com/grpc/grpc-go/security/advisories/GHSA-m425-mq94-257g)) |
| CONTINUATION flood | CVE-2023-45288 | Go 1.21.9, 1.22.2; `x/net` 0.23.0 | CERT/CC lists gRPC status "Unknown"; no grpc-go advisory found | ([GO-2024-2687](https://pkg.go.dev/vuln/GO-2024-2687); [VU#421644](https://kb.cert.org/vuls/id/421644)) |
| MadeYouReset | CVE-2025-8671 | Go: "Not Affected" | CERT/CC lists gRPC "Affected", no vendor statement | ([VU#767506](https://kb.cert.org/vuls/id/767506)) |
| Rapid Reset mitigation bypass | No CVE | n/a | 1.82.1 | ([GHSA-hrxh-6v49-42gf](https://github.com/grpc/grpc-go/security/advisories/GHSA-hrxh-6v49-42gf)) |
| DATA-frame fragmentation memory exhaustion | CVE-2026-84304 | n/a | 1.83.1 | ([GHSA-vp52-pcj8-j9qc](https://github.com/grpc/grpc-go/security/advisories/GHSA-vp52-pcj8-j9qc)) |
| Server panic on frame types 0x0a to 0x0f | CVE-2026-27141 | `x/net` 0.51.0 | n/a | ([GO-2026-4559](https://pkg.go.dev/vuln/GO-2026-4559)) |
| Trailer-header memory exhaustion | CVE-2026-78659 | Go 1.26.9, 1.27.2; `x/net` 0.60.0 | n/a | ([GO-2026-6603](https://pkg.go.dev/vuln/GO-2026-6603)) |
| Double flow-control refund | CVE-2026-78663 | Go 1.26.9, 1.27.2; `x/net` 0.60.0 | n/a | ([GO-2026-6612](https://pkg.go.dev/vuln/GO-2026-6612)) |
| HPACK encoder race crash | CVE-2026-97032 | Go 1.26.9, 1.27.2; `x/net` 0.60.0 | n/a | ([GO-2026-6617](https://pkg.go.dev/vuln/GO-2026-6617)) |

All fixes above are contained in grpc-go `v1.85.0`, `x/net` `v0.60.0` and later, and Go 1.26.12 and 1.27.5, the current releases on 2026-12-08. MadeYouReset on grpc-go is unresolved from primary sources; the security note treats `>= 1.82.1` as the floor and says to re-check.

| Other denial-of-service threat | Evidence | Mitigation observed |
|---|---|---|
| TokenReview flood against the API server | "Each unauthenticated or cache-miss request triggers a TokenReview API call" (local audit document, see above); istiod calls TokenReview with `context.TODO()` and no cache (`istio@a68857f: security/pkg/k8s/tokenreview/k8sauthn.go:54`) | Authenticate from headers "before any of its body is read"; success-only cache; per-source failure bucket of 10/s after a burst with at most 4,096 buckets; fixed pools of authentication slots and review permits; 5 s timeout with 2 retries (`CKO@b008a6c: internal/xds/server.go:253-257, 274-321`; `internal/xds/auth_limiter.go:29-38`) |
| Reset during review to dodge the charge | CKO fix commit `d411383` | The review call uses a context detached from the caller and still charges a rejected token (`cko@537838d: internal/xds/auth.go:233-239`) |
| An API-server outage cascades into a reconnect storm | "the API server reports its own authenticator failures in the same shape as a rejected token" | Close a stream only after two consecutive rejections; leave streams open on transport errors (`CKO@b008a6c: internal/xds/auth.go:48-51, 568-579`) |
| Connection exhaustion and slow handshakes | grpc-go's default handshake timeout is 120 s | 10 s handshake timeout; per-source and global connection pools with ranked eviction; IPv6 sources keyed by /64 (`cko@537838d: internal/xds/listener.go:58, 898-1018, 1035-1048`) |
| Oversized requests or unbounded reads | A crafted message crashed istiod on TLS port 15012 without authentication (CVE-2022-23635, [GHSA-856q-xv3c-7f2f](https://github.com/advisories/GHSA-856q-xv3c-7f2f)); an unbounded JWKS read caused a crash loop (CVE-2026-145370, [GHSA-7vw6-2xxx-fch6](https://github.com/istio/istio/security/advisories/GHSA-7vw6-2xxx-fch6)); allocation from an attacker-declared tar header (CVE-2026-53717, [GHSA-h7pq-86h8-rp5x](https://github.com/envoyproxy/gateway/security/advisories/GHSA-h7pq-86h8-rp5x)) | A 256 KiB request cap checked on the 5-byte gRPC header before reading (`cko@537838d: internal/xds/listener.go:651-730`) |
| A slow reader pins large responses in memory | CKO fix commit `be61a68` | A write deadline per 256 KiB chunk, a minimum rate of 64 KiB/s, and connection close when writes make no progress (`CKO@b008a6c: internal/xds/listener.go:90-97, 184-190`) |
| A NACK or reconnect hot loop | kgateway's "thousands of responses per second per type" | Per-proxy backoff; a response budget per identity; jittered lifetimes |
| One tenant consumes all streams | CKO fix commit `f38ecf1` | Global `MaxStreams` (512); 4 per pod; per ServiceAccount `min(MaxStreamsPerIdentity, 4 × authorized pods + 16)`; per namespace `4 × counted pods + 16` (`cko@537838d: internal/xds/server.go:57-62, 344-367`) |
| A tenant-supplied slow dependency stalls the shared process | A lock held across registry I/O stalled translation for all tenants ([GHSA-4q5v-c23h-2v6h](https://github.com/envoyproxy/gateway/security/advisories/GHSA-4q5v-c23h-2v6h)) | No remote fetch in the server; no lock shared across tenants during I/O |
| An unbounded user field on the push path | An `EnvoyFilter` `proxyVersion` regex exhausted istiod CPU and memory ([ISTIO-SECURITY-2026-006](https://istio.io/latest/news/security/istio-security-2026-006/)) | Cap the size of every user field processed on the push path |
| A missing config makes proxies fail closed with HTTP 500 | Envoy's documented behaviour (section 4) | The consumer chooses the bootstrap policy; the library never withdraws a served resource implicitly |

CKO documents two residual risks. The failure budget is per source address, so gateways behind one address (host network, NAT) share it (`CKO@b008a6c: internal/xds/limits.go:272-276`). Authentication slots "are shared by all sources" (`:258-259`).

The Kubernetes API server's delegating token authenticator is a reference cache design: it caches for 10 s by default, is built with `cacheErrs=false`, and de-duplicates concurrent lookups with singleflight (`apiserver v0.37.2: pkg/server/options/authentication.go:254`; `pkg/authentication/token/cache/cached_token_authenticator.go:78, 112-119`).

Recommended numeric defaults for header-list size and keepalive enforcement are not evidenced by measurement against Envoy: UNVERIFIED. No public numbers for memory per idle xDS stream in grpc-go were found.

### Multi-tenancy: Kubernetes gives a shared cluster-scoped service no hard isolation

"By default, all pods in a Kubernetes cluster are allowed to communicate with each other", and "Network policies require a CNI plugin that supports the implementation of network policies. Otherwise, NetworkPolicy resources will be ignored." ([Kubernetes multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/)).

"Quotas cannot protect against all kinds of resource sharing, such as network traffic" (same page). Namespace isolation "doesn't apply to Kubernetes resources that can't be namespaced, such as Custom Resource Definitions, Storage Classes, and Webhooks".

Gateway API treats creating a Gateway as "a privileged permission" and requires "a handshake between namespaces" every time a namespace boundary is crossed ([Gateway API security model](https://gateway-api.sigs.k8s.io/concepts/security-model/)).

NetworkPolicy is the standard workaround in advisories (kgateway CVE-2025-64323, Istio CVE-2026-145368, Kuma GHSA-r9pv-x3pm-4r2w). CKO provisions one NetworkPolicy per Engine that allows ingress to the listener port only from the target Gateway's pods (`cko@537838d: internal/controller/engine_controller_network_policy.go:235-288`).

| Who decides | Decision | Basis |
|---|---|---|
| The library can be opinionated | The unit of isolation is the verified identity (namespace, ServiceAccount, UID, optionally pod UID); one identity never observes another's resource names, errors or quota consumption; all in-process caches are checked per request; there is no "trusted network" mode | Inference in the security note |
| Only the consumer can decide | The mapping from identities to resource names; whether cross-namespace attachment is allowed and which object expresses consent; which principals may create attachment objects; NetworkPolicy and CNI; whether tenants are teams (soft) or mutually hostile customers (hard) | Inference in the security note |

For hard tenancy the security note's guidance is one server instance, or one cluster, per tenant (inference). NetworkPolicy is defence in depth and not an authentication substitute, because it is ignored on CNIs without support and does not help against attacker position A2 inside an allowed namespace.

No Kubernetes or Gateway API document addresses a third-party server attached to another project's proxies. The guidance above is extrapolated from general multi-tenancy and Gateway API material.

### Operations: small privilege, explicit insecure options, and a fail-closed table

The library itself needs `create` on `tokenreviews.authentication.k8s.io` and nothing else (inference in the security note). CKO's documented RBAC is `get` on ServiceAccounts and `create` on TokenReviews (`cko@537838d: docs/content/explanation/security-model.md:20-22`).

Insecure switches exist today in comparable systems: kgateway's TLS default is false, Istio has a plaintext unauthenticated port, and Kuma offers `KUMA_DP_SERVER_AUTH_TYPE=none` with the warning that "any data plane proxy will be able to impersonate any service" ([Kuma dp-auth](https://kuma.io/docs/latest/production/secure-deployment/dp-auth/)).

Go has a native FIPS 140-3 mode since Go 1.24. In that mode `crypto/tls` "will ignore and not negotiate any protocol version, cipher suite, signature algorithm, or key exchange mechanism that is not FIPS 140-3 approved" ([Go FIPS 140-3](https://go.dev/doc/security/fips140)).

| Condition | Fail-closed behaviour the security note proposes to document | CKO evidence |
|---|---|---|
| TLS material missing | Do not serve | TLS handshakes fail until a certificate is loaded (`CKO@b008a6c: internal/xds/listener.go:858-860`) |
| TokenReview error on a new stream | `Unavailable`, no cache entry | Only successes are cached (`cko@537838d: internal/xds/auth.go:124-147`) |
| TokenReview rejects | `Unauthenticated` | `cko@537838d: internal/xds/server.go:413-428` |
| Audience missing from `status.audiences` | Reject | `CKO@b008a6c: internal/xds/auth.go:292-297` |
| Authorizer error or stale mapping | Deny | A refresh failure keeps the last good mapping only until the staleness bound, then revokes (`CKO@b008a6c: internal/xds/authorize.go:529-535`) |
| Payload source has no resource | Hold the stream, send nothing | `cko@537838d: internal/xds/store.go:389-397` |
| Limit exceeded | `ResourceExhausted` | `cko@537838d: internal/xds/server.go:331, 358` |
| Panic | Close that stream only | The notes record recovery in CKO only around the TokenReview client call (`CKO@b008a6c: internal/xds/auth.go:266-275`) |

CKO has one deliberate exception: a TokenReview transport error during revalidation leaves the stream open, bounded by the stream lifetime (`CKO@b008a6c: internal/xds/auth.go:568-579`).

CKO's CA handling has a known gap. The first valid CA read is cached and "Rotation still needs a restart" (`cko@537838d: internal/xds/ca.go:28-31`); "leaf certificate reload alone is not seamless CA rotation" (`cko@537838d: design/002-ecds-rule-distribution.md:106`). The CKO note infers that CA rotation is the limitation most likely to matter to every consumer, since the CA is inlined into proxy configuration that the server does not own.

### The advisory catalogue: forty-two rows and eight lessons

Every row was opened at the primary advisory on 2026-12-08 by the security note. "Fix" is the patched version stated there.

| Project | Identifier | Root cause | Fix | Lesson |
|---|---|---|---|---|
| Envoy Gateway | CVE-2026-53714, [GHSA-22xc-xg2r-9j7v](https://github.com/envoyproxy/gateway/security/advisories/GHSA-22xc-xg2r-9j7v) | JWT authentication was a stream interceptor only, and validated only `DeltaDiscoveryRequest`; any pod could read SDS private keys and all xDS | 1.7.4, 1.8.1 | Authenticate at admission independent of message type; register only the methods served |
| Envoy Gateway | [GHSA-2fvr-33wm-m245](https://github.com/envoyproxy/gateway/security/advisories/GHSA-2fvr-33wm-m245) | Indexing a missing `pod-name` entry in TokenReview `extra` crashed the xDS server | 1.8.5, 1.9.2 | Treat TokenReview output as untrusted input |
| Envoy Gateway | CVE-2025-24030, [GHSA-j777-63hf-hx76](https://github.com/envoyproxy/gateway/security/advisories/GHSA-j777-63hf-hx76) | Path traversal from the proxy metrics endpoint reached `/config_dump` | 1.2.6 | Payloads are readable from the proxy admin interface |
| Envoy Gateway | [GHSA-gmx8-fhfh-mgjx](https://github.com/envoyproxy/gateway/security/advisories/GHSA-gmx8-fhfh-mgjx) | A tenant-authored object made the controller run a tenant-controlled pod with the controller's own ServiceAccount | 1.8.5, 1.9.2 | Tenant-controlled objects must not select the identity the server authorizes |
| Envoy Gateway | CVE-2026-53718, [GHSA-fcrp-7gc2-93g7](https://github.com/envoyproxy/gateway/security/advisories/GHSA-fcrp-7gc2-93g7) | Cross-namespace backendRef accepted without a ReferenceGrant | 1.7.4, 1.8.1 | Cross-namespace references need target-namespace consent |
| Envoy Gateway | CVE-2026-53716, [GHSA-cxpq-8v7q-cg56](https://github.com/envoyproxy/gateway/security/advisories/GHSA-cxpq-8v7q-cg56) | Wasm HTTP fetch decompressed gzip with no output bound; digest optional and checked after decompression | 1.7.4, 1.8.1 | Do not fetch in the serving process |
| Envoy Gateway | CVE-2026-53717, [GHSA-h7pq-86h8-rp5x](https://github.com/envoyproxy/gateway/security/advisories/GHSA-h7pq-86h8-rp5x) | Allocation sized from an attacker-controlled tar header | 1.7.4, 1.8.1 | Never allocate from a peer-declared size |
| Envoy Gateway | [GHSA-vp65-6644-qpqj](https://github.com/envoyproxy/gateway/security/advisories/GHSA-vp65-6644-qpqj) | HTTPS fetch silently retried over HTTP with the same registry credentials | 1.8.4, 1.9.1 | No plaintext fallback on a path that carries credentials |
| Envoy Gateway | [GHSA-4q5v-c23h-2v6h](https://github.com/envoyproxy/gateway/security/advisories/GHSA-4q5v-c23h-2v6h) | A lock held across remote I/O let one tenant's slow registry stall all tenants | 1.8.4, 1.9.1 | No lock shared across tenants may be held during I/O |
| kgateway | CVE-2025-64323, [GHSA-4766-x535-jw3r](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-4766-x535-jw3r) | The xDS interface had no authentication | 2.0.5, 2.1.0 | Authentication on by default and impossible to forget |
| kgateway | [GHSA-qxh6-6qr5-cmv3](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3) | SDS server bound to all interfaces with no TLS or authentication; `ID()` ignored the caller | 2.3.8, 2.4.4 | A node hash that ignores the caller is an authorization bypass |
| kgateway | CVE-2026-102688, [GHSA-36fr-64g3-wqx4](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-36fr-64g3-wqx4) | Cross-namespace reference to a credential-bearing object without a ReferenceGrant | 2.2.7, 2.3.4 | The consent rule applies to whatever feeds the library |
| Istio | CVE-2026-145368, [GHSA-r567-vfff-9c27](https://github.com/istio/istio/security/advisories/GHSA-r567-vfff-9c27) | A NACK for a never-subscribed type dereferenced nil; no panic recovery on streams; reachable unauthenticated on the plaintext port | 1.30.9, 1.31.5, 1.32.1 | Recover panics; validate every request against stream state |
| Istio | CVE-2026-145238, [GHSA-635j-qv98-9275](https://github.com/istio/istio/security/advisories/GHSA-635j-qv98-9275) | Debug xDS type parsed a resource name, ignored the parse error and dereferenced nil before the authorization check | 1.30.8, 1.31.4 | Authorize before parsing; no debug types on the proxy listener |
| Istio | CVE-2026-145237, [GHSA-gf6w-6mxv-5fj4](https://github.com/istio/istio/security/advisories/GHSA-gf6w-6mxv-5fj4) | Token validated against one cluster, secrets served by the client-claimed `CLUSTER_ID` | 1.30.8, 1.31.4 | Every attribute used for authorization must come from the validated credential |
| Istio | CVE-2026-31838, [GHSA-974c-2wxh-g4ww](https://github.com/istio/istio/security/advisories/GHSA-974c-2wxh-g4ww) | Debug handler over xDS did not set the caller namespace | 1.27.8, 1.28.5, 1.29.1 | Alternative entry points must pass the same authorization context |
| Istio | CVE-2021-34824, [ISTIO-SECURITY-2021-007](https://istio.io/latest/news/security/istio-security-2021-007/) | An authorized client could retrieve any TLS key cached in istiod's xDS cache | 1.9.6, 1.10.2 | A shared response cache must be checked against the requester's authorization |
| Istio | CVE-2026-145366, [GHSA-jjv7-h974-mjch](https://github.com/istio/istio/security/advisories/GHSA-jjv7-h974-mjch) | Custom SAN parser returned identities that Go's `crypto/x509` and the signer did not see | 1.30.9, 1.31.5, 1.32.1 | Use the standard library's parsed URI SANs and require exactly one |
| Istio | CVE-2026-31837, [GHSA-v75c-crr9-733c](https://github.com/istio/istio/security/advisories/GHSA-v75c-crr9-733c) | JWKS resolver failure exposed hard-coded default keys | 1.27.8, 1.28.5, 1.29.1 | A failed lookup must deny |
| Istio | CVE-2026-145370, [GHSA-7vw6-2xxx-fch6](https://github.com/istio/istio/security/advisories/GHSA-7vw6-2xxx-fch6) | Unbounded read of a remote JWKS response; re-fetched after restart, causing a crash loop | 1.30.9, 1.31.5, 1.32.1 | Bound every remote read |
| Istio | CVE-2026-41413, [GHSA-fgw5-hp8f-xfhc](https://github.com/istio/istio/security/advisories/GHSA-fgw5-hp8f-xfhc) | Control plane fetched a tenant-supplied URL without filtering loopback and link-local | 1.28.6, 1.29.2 (first attempt incomplete) | Server-side fetch of tenant URLs is SSRF |
| Istio | CVE-2022-23635, [GHSA-856q-xv3c-7f2f](https://github.com/advisories/GHSA-856q-xv3c-7f2f) | Crafted message crashed istiod on TLS port 15012 without authentication | 1.11.7, 1.12.4, 1.13.1 | TLS is not authentication |
| Istio | CVE-2022-39388, [GHSA-6c6p-h79f-g6p4](https://github.com/advisories/GHSA-6c6p-h79f-g6p4) | Localhost access to istiod allowed impersonating any workload identity | 1.15.3 | Do not grant trust by source address |
| Kuma | [GHSA-5mxq-7xq4-3vx8](https://github.com/kumahq/kuma/security/advisories/GHSA-5mxq-7xq4-3vx8) | Unchecked type assertion on JWT `kid` panicked before signature validation | 2.7.29, 2.9.19, 2.11.18, 2.12.14, 2.13.10, 2.14.2 | Token pre-parsing is unauthenticated attack surface |
| Kuma | CVE-2026-18677, [GHSA-744g-c785-x65q](https://github.com/kumahq/kuma/security/advisories/GHSA-744g-c785-x65q) | A label became the workload identity without being bound to the token | 2.13.10, 2.14.2 | Optional bindings are bypasses |
| Kuma | CVE-2026-52724, [GHSA-wvmp-6r4v-j6cv](https://github.com/kumahq/kuma/security/advisories/GHSA-wvmp-6r4v-j6cv) | Data plane skipped server certificate verification when no CA was configured, then sent its token | 2.7.26, 2.9.16, 2.11.14, 2.12.11, 2.13.7 | Any client configuration the library helps generate must pin the CA |
| Kuma | [GHSA-m58j-fjmc-h3g4](https://github.com/kumahq/kuma/security/advisories/GHSA-m58j-fjmc-h3g4) | Synced resources attributed by an in-band sender identifier | 2.7.29 to 2.14.2 | Same as CVE-2026-145237 |
| Kuma | [GHSA-r9pv-x3pm-4r2w](https://github.com/kumahq/kuma/security/advisories/GHSA-r9pv-x3pm-4r2w) | Readiness port forwarded nearly the whole Envoy admin API unauthenticated | 2.14.2 | Health endpoints must expose only health |
| Consul | CVE-2021-38698, [HCSEC-2021-24](https://discuss.hashicorp.com/t/hcsec-2021-24-consul-missing-authorization-check-on-txn-apply-endpoint/29026) | Any `service:write` token could register a proxy for another service | 1.8.15, 1.9.9, 1.10.2 | Authorization must name the specific resource |
| Consul | CVE-2023-2816, [HCSEC-2023-16](https://discuss.hashicorp.com/t/hcsec-2023-16-consul-envoy-extension-downstream-proxy-configuration-by-upstream-service-owner/54525) | Envoy extension config from one service owner was applied to other owners' proxies | 1.15.3 | Extension config scope must follow ownership of the target proxy |
| Cilium | CVE-2026-77531, [GHSA-xqhm-7xhv-6ppj](https://github.com/cilium/cilium/security/advisories/GHSA-xqhm-7xhv-6ppj) | Name collisions between synced objects let one namespace overwrite another's SDS resource | 1.17.18, 1.18.12, 1.19.6 | Resource names must be collision-free across tenants |
| Cilium | CVE-2026-83620, [GHSA-33qq-jq9c-6gcc](https://github.com/cilium/cilium/security/advisories/GHSA-33qq-jq9c-6gcc) | Identity taken from a certificate other than the verified leaf | 1.17.18, 1.18.12, 1.19.6 | Take identity only from `VerifiedChains[0][0]` |
| Cilium | CVE-2026-49445, [GHSA-3fcv-jvfp-m4q9](https://github.com/cilium/cilium/security/advisories/GHSA-3fcv-jvfp-m4q9) | World-accessible Envoy admin socket exposed TLS secrets | 1.17.14, 1.18.8, 1.19.2 | Unix-socket deployments need explicit file permissions |
| Cilium | CVE-2024-42486, [GHSA-vwf8-q6fw-4wcm](https://github.com/cilium/cilium/security/advisories/GHSA-vwf8-q6fw-4wcm) | Revoked ReferenceGrants were not propagated | 1.15.8, 1.16.1 | Revocation needs its own trigger and a bounded latency |
| Cilium | CVE-2023-29002, [GHSA-pg5p-wwp8-97g8](https://github.com/cilium/cilium/security/advisories/GHSA-pg5p-wwp8-97g8) | Debug logging wrote TLS private keys and header values | 1.11.16, 1.12.9, 1.13.2 | No log level may print payloads or credentials |
| Contour | CVE-2021-32783, [GHSA-5ph6-qq5x-7jwc](https://github.com/projectcontour/contour/security/advisories/GHSA-5ph6-qq5x-7jwc) | Tenant-defined ExternalName service routed to the Envoy admin interface | 1.14.2, 1.15.2, 1.16.1, 1.17.1 | Tenant-controlled destinations can reach loopback admin surfaces |
| SPIRE | CVE-2021-27098, [GHSA-h746-rm5q-8mgq](https://github.com/spiffe/spire/security/advisories/GHSA-h746-rm5q-8mgq) | An authenticated agent could obtain an SVID for an identity it was not authorized to distribute | 0.8.5, 0.9.4, 0.10.2, 0.11.3, 0.12.1 | Authenticated is not authorized for a specific name |
| grpc-go | CVE-2026-84445, [GHSA-2v4p-qf9q-27wj](https://github.com/grpc/grpc-go/security/advisories/GHSA-2v4p-qf9q-27wj) | An interceptor indexed an empty authority slice; per-RPC goroutines do not recover | 1.82.2, 1.83.2, 1.84.0 | Interceptors are part of the unauthenticated surface |
| grpc-go | CVE-2026-33186, [GHSA-p77j-4mvh-x3m3](https://github.com/grpc/grpc-go/security/advisories/GHSA-p77j-4mvh-x3m3) | Non-canonical `:path` did not match deny rules in path-based interceptors | 1.79.3 | Use allow-lists when deciding by method name |
| grpc-go | [GHSA-hrxh-6v49-42gf](https://github.com/grpc/grpc-go/security/advisories/GHSA-hrxh-6v49-42gf), CVE-2026-84304, CVE-2023-44487 | HTTP/2 resource exhaustion in the transport | 1.82.1; 1.83.1; 1.56.3, 1.57.1, 1.58.3 | Pin a minimum grpc-go version; set `MaxConcurrentStreams` |
| grpc-go | [GHSA-xr7q-jx4m-x55m](https://github.com/grpc/grpc-go/security/advisories/GHSA-xr7q-jx4m-x55m) | Logging a context printed all metadata including tokens (1.64.0 only) | 1.64.1 | Never log a request context or metadata map |
| go-control-plane | None | No repository advisories and no Go vulnerability database records exist | n/a | Absence of advisories is not assurance: the library has no authentication, authorization or panic recovery of its own |

The security note reduces the catalogue to eight lessons: authenticate every RPC variant; never authorize on client-supplied identity; recover panics; bound every read; fail closed when a dependency or claim is missing; keep debug and admin surfaces off the proxy-facing listener; treat tenant-supplied URLs as hostile; and require owner consent for cross-namespace references.

Three fixes with release notes in the Istio tree could not be mapped to a bulletin (bulletin mapping UNVERIFIED): the `api` generator required no control-plane identity, StatusGen allowed any authenticated workload to enumerate proxies across namespaces, and Gateway API secret access was tightened (`istio@a68857f046: releasenotes/notes/xds-api-generator-auth.yaml`, `statusgen-xds-namespace.yaml`, `verify-sa-for-gateway-secrets.yaml`).

One Envoy Gateway advisory about an OIDC issuer URL appears in the repository advisory list but could not be opened by identifier, so it is not listed. A vendor bulletin with eight Consul vulnerabilities was seen in search results but not opened at the primary source.

### CKO's own history shows which controls were missing from an already-reviewed design

The real serving-plane findings in CKO are in the git history of `internal/xds`: fix commits between 2026-11-04 and 2026-11-24, each closing a distinct class of abuse (CKO note, section 6).

| Commit | Date | Finding | Fix |
|---|---|---|---|
| `2f1dc34` | 2026-11-04 | A retry bumped the Engine-wide version and VM ID, forcing every proxy to rebuild; any reachable peer could drive TokenReview load at line rate; the limiter keyed every production peer into one bucket | Per-proxy retry isolation; per-peer failure limiter returning `ResourceExhausted`; address parsing; bounded snapshots |
| `d411383` | 2026-11-23 | A rejected token was treated as a backend error and not charged; a caller could leave mid-review to avoid the charge; one revalidation rejection closed streams | Rejections charge the limiter even after the caller left; two consecutive rejections close |
| `be61a68` | 2026-11-23 | Bodies were read and gRPC dispatched before authentication; no bound on request size or arrival time, on response write time, or on responses in flight | Method allowlist, header-only authentication, trailers-only refusals, framed bounded requests, write deadlines |
| `87836c5` | 2026-11-23 | One stream could keep watches for other types, force resends with a foreign version, hold a registry slot without authorization, and send unbounded strings | Type URL check, single named subscription, authorize every message, bounded strings, pinned node, ACK version normalization, response budget |
| `f38ecf1` | 2026-11-23 | One peer could take the connections, memory, authentication capacity or streams other Gateways need | Connection pools per source with ranked eviction, authentication slots and review permits, per-pod, per-ServiceAccount and per-namespace caps |
| `600448b` | 2026-11-24 | The cache answered a NACK with the rejected bytes, "which Envoy accepts without building" | Park rejections; new content ends the wait at once |
| `39f9b1e` | 2026-11-24 | Per-retry snapshots copied megabytes of configuration | Tag snapshots rendered at send time |
| `fc7dcb1` | 2026-11-24 | A tag could be resent to a proxy that had not acknowledged it, including when the NACK was lost | Delivery records; retire a tag before resending it unacknowledged |

The fix commits of 2026-11-23 and 2026-11-24 together changed about 9,000 lines including tests, and each depends on the previous one. Every one of these controls was missing from the initial, already-reviewed implementation, which the CKO note reads as showing which controls are non-obvious (inference).

No file in the CKO repository records a security audit of the ECDS plane itself.

Recap: the advisory record points at coverage gaps in authentication, authorization on client-supplied values, unrecovered panics and unbounded reads, and the one decision with no free answer is which proxy credential to accept by default.

## 8/9 — Evidence fixes what the library must do, and a known list of facts stays unverified

### What the library must do: controls whose absence produced a published advisory

The security note's "MUST own" list is the set of controls whose absence produced a published advisory in at least one comparable system. It is evidence about obligations, not a design.

| Control | Rationale | Evidence |
|---|---|---|
| Authentication on every registered method, on by default, before the request body is processed | The most frequent critical defect is a method or message type left outside authentication | CVE-2026-53714; CVE-2025-64323 |
| Register only the xDS methods it implements (no unary Fetch, no unimplemented variants) | go-control-plane exposes Fetch for all types | `go-control-plane@bb8feea: pkg/server/v3/server.go:233-301` |
| TLS required for any bearer-token mode; no implicit plaintext | Tokens over plaintext are stolen credentials | `kgateway@bb9b486: api/settings/settings.go:275-277`; CVE-2026-52724 |
| TokenReview with an explicit audience and verification of `status.audiences`; ServiceAccount-only identities; missing claims fail closed | Kubernetes guidance; audience-unaware reviewers | ([TokenReview v1](https://kubernetes.io/docs/reference/kubernetes-api/authentication-resources/token-review-v1/)); GHSA-2fvr-33wm-m245 |
| Identity taken only from the validated credential; `Node` never used for decisions | The recurring authorization-bypass root cause | CVE-2026-145237; GHSA-qxh6-6qr5-cmv3; CVE-2026-18677 |
| A mandatory per-request authorization decision on `(identity, resource name)`, default deny, including on subscription changes | Authenticated is not authorized | CVE-2021-34824; CVE-2021-27098 |
| Reject wildcard and empty-name subscriptions unless explicitly enabled per type | Wildcard semantics hand the decision to "site-specific business logic" | ([xDS protocol](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol)) |
| Uniform status and message for unknown and unauthorized resources; fixed error strings to peers | Existence oracle and information leak | `CKO@b008a6c: internal/xds/authorize.go:378-380` |
| Panic recovery on all handlers and interceptors | One panic is a full outage in grpc-go | CVE-2026-84445; CVE-2026-145368; GHSA-5mxq-7xq4-3vx8 |
| Explicit gRPC and HTTP/2 limits: concurrent streams, receive and send size, header list, handshake timeout, keepalive enforcement, bounded age with jitter | grpc-go defaults are unlimited or very large | `grpc-go v1.85.0: server.go:189-192`; `internal/transport/defaults.go:48` |
| A bounded, success-only authentication cache with hashed keys; a concurrency limit and timeout on TokenReview | Amplification against the API server and cache exhaustion | `CKO@b008a6c: internal/xds/auth_limiter.go:29-38`; `internal/xds/server.go:274-321` |
| Bounds on every client-supplied string; one pending update per stream; write deadlines | Memory and slow-reader exhaustion | `CKO@b008a6c: internal/xds/server.go:674-698`; `internal/xds/listener.go:90-97` |
| Never log or label with tokens, headers, contexts or payloads | Tokens in logs | GHSA-xr7q-jx4m-x55m; CVE-2023-29002 |
| Never serialize "no resource" as an empty response; server-owned version and nonce state | Accidental removal and forced resends | `CKO@b008a6c: design/002-ecds-rule-distribution.md:78` |
| No reflection, channelz, admin, pprof or debug xDS types | Debug surfaces repeatedly bypass authorization | CVE-2026-31838; CVE-2026-145238 |
| Minimum dependency versions (grpc-go `>= 1.84.0` or patched 1.82.2 or 1.83.2, `x/net` `>= 0.60.0`, Go `>= 1.26.9` or `1.27.2`) and a stated advisory-tracking policy | Transport fixes land frequently | Section 7, HTTP/2 table |
| Insecure modes only through explicitly named options that warn at startup | Misconfiguration must be visible | `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:393, 410` |

The TLS floor is stated differently in two notes. The security note's list says "minimum TLS 1.2 floor with TLS 1.3 default". The Istio note's verdict is "default to TLS 1.3 and decide explicitly whether certificate-less clients are allowed" (`istio@a68857f046: pilot/pkg/bootstrap/server.go:821-841`).

A second set of obligations follows from Envoy's and go-control-plane's behaviour (sections 2 and 5). Each row is an inference in the note that states it.

| Functional obligation | Cause | Evidence |
|---|---|---|
| Never let a request reach a snapshot that lacks the requested name | The cache answers with an empty response, and Envoy requires exactly one ECDS resource | `gcp@v0.15.0: pkg/cache/v3/simple.go:604-662`; `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:124-127` |
| Change the version string on every content change, and derive it from the content | The cache compares version strings only; a reconnecting proxy that holds the content must not be re-sent it | `gcp@v0.15.0: pkg/cache/v3/simple.go:321-326` |
| After a rejection, send different `typed_config` content, not the same content with a new version | Envoy's hash comparison ACKs equal content without building it | `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:136-167` |
| Treat a first NACK as possibly expected | Remote Wasm with `nack_on_code_cache_miss` and remote dynamic modules NACK on a cache miss by design | `envoy@b45fd5c1a6: api/envoy/extensions/wasm/v3/wasm.proto:126-129`; `api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:98-114` |
| Reject type URLs the server does not serve | A per-type stream accepts any `type_url` | `gcp@v0.15.0: pkg/server/sotw/v3/xds.go:93-100, 108` |
| Build ACK tracking from `OnStreamResponse` and `OnStreamRequest`, with an own stale-nonce filter | go-control-plane has no ACK or NACK hook and calls `OnStreamRequest` before its nonce check | `gcp@v0.15.0: pkg/server/sotw/v3/xds.go:102-120` |
| Authenticate before the first request reaches the cache, or replace the node ID with a server-chosen key | `cache.status` grows by one entry per node ID | `gcp@v0.15.0: pkg/cache/v3/simple.go:453-457` |
| Do not use `ClearSnapshot` for a node key with open streams without also closing them | Open watches are orphaned | ([issue #505](https://github.com/envoyproxy/go-control-plane/issues/505)) |
| Cancel streams before `GracefulStop` | xDS streams are long-lived | `gcp@v0.15.0: pkg/server/sotw/v3/xds.go:70-71` |
| Keep the whole go-control-plane touch surface in one place and expose none of its types except Envoy protobuf messages | Each of the last two releases broke `Callbacks` or `ConfigWatcher` | Section 2, stability table |
| Run own protocol-level tests against a real or simulated Envoy client | Upstream tests contain no NACK case; behaviour changes between minors | ([PR #1356](https://github.com/envoyproxy/go-control-plane/pull/1356); [issue #1318](https://github.com/envoyproxy/go-control-plane/issues/1318)) |
| Make the NACK state observable to the operator | A NACK leaves the client on its previous config; `config_dump` can show a rejected config as current | `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:306-324` |

### What the library could offer as options, and what stays with the consumer

The security note's "SHOULD offer" list is the set of controls where the right setting depends on topology.

| Optional control | Rationale | Evidence |
|---|---|---|
| An mTLS authenticator for SPIFFE or Istio workload certificates with trust-domain and exactly-one-URI-SAN checks and a reloadable root pool | Removes token replay; no pod-template change in a mesh | `istio@a68857f: pkg/spiffe/spiffe.go:319-353` |
| A pod-bound token check (pod UID or name from `user.extra`) and per-pod quotas | Narrows a stolen ServiceAccount token to one pod | `envoy-gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:62-73`; `CKO@b008a6c: internal/xds/auth.go:313-315` |
| Periodic revalidation of open streams, a maximum stream lifetime with jitter, an immediate revoke API | Bounded revocation latency | `CKO@b008a6c: internal/xds/auth.go:497-591` |
| An authorization staleness bound that fails closed | Informer caches go stale silently | `CKO@b008a6c: internal/xds/limits.go:69-72` |
| A per-source failure limiter and per-identity, per-namespace stream and response budgets | Noisy neighbours and floods | `CKO@b008a6c: internal/xds/server.go:337-359, 759-774` |
| Certificate and CA hot reload with expiry metrics | Rotation without restart; CA overlap | `envoy-gateway@4b0f61c: internal/crypto/cert_load.go:49-56`; `CKO@b008a6c: internal/xds/listener.go:157-167` |
| A hook to supply a `*tls.Config` policy with validation of the floor | OpenShift profiles, FIPS builds | ([Go FIPS 140-3](https://go.dev/doc/security/fips140)) |
| Offline JWT validation as an explicit opt-in with a bounded JWKS fetch and a maximum token age | Lower API-server load at the cost of revocation | CVE-2026-145370 |
| NACK backoff and a consumer-visible NACK and ACK signal | Hot loops; an ACK is not health | `CKO@b008a6c: design/002-ecds-rule-distribution.md:80-82` |
| Structured audit events and bounded metrics | Repudiation | Section 7 |
| A validator for the `RemoteDataSource` shape (digest present, https, no userinfo) | A common consumer mistake | `envoy@b45fd5c: api/envoy/config/core/v3/base.proto:618`; CVE-2026-53716 |
| SDS serving, so secrets travel in redaction-annotated types | Extension configs are not redacted | `envoy@b45fd5c: api/envoy/extensions/transport_sockets/tls/v3/secret.proto:27, 31` |
| A Unix-domain-socket listener mode with an enforced file mode | Node-local deployments | `cilium@282a118: pkg/envoy/xds_server.go:287-305`; CVE-2026-49445 |

| Consumer responsibility | Rationale | Evidence |
|---|---|---|
| The identity-to-resource mapping and its source of truth | Only the consumer knows which gateway owns which resource | `CKO@b008a6c: internal/xds/authorize.go:94-96` |
| The token audience and how the proxy obtains the token (pod template, mesh token, or mTLS) | Depends on who owns the proxy Deployment | Section 7, token replay |
| RBAC on attachment objects and on pod creation in gateway namespaces; the cross-namespace consent model | Attachment and pod-create are privileged | ([Gateway API security model](https://gateway-api.sigs.k8s.io/concepts/security-model/)) |
| NetworkPolicy and CNI support | Defence in depth outside the process | ([Kubernetes multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/)) |
| What goes into payloads (secrets, fetch URLs), digest pinning, egress allow-lists for proxies | The library does not interpret payloads | `CKO@b008a6c: design/002-ecds-rule-distribution.md:100-102` |
| Proxy admin-interface exposure and `/config_dump` access | Outside the server | `envoy@b45fd5c: docs/root/operations/admin.rst:18` |
| The proxy bootstrap or failure policy when no config is available | Availability versus enforcement | `CKO@b008a6c: design/002-ecds-rule-distribution.md:112-117` |
| Certificate issuance, CA custody and rotation schedule | Deployment-specific PKI | `CKO@b008a6c: design/002-ecds-rule-distribution.md:106` |
| Payload validation, the acceptance authority and cross-replica consistency | Content semantics belong to the consumer | `CKO@b008a6c: design/002-ecds-rule-distribution.md:48-56` |
| The server pod's RBAC beyond TokenReview, resource limits, replicas, separation of serving from writing | Deployment decisions | `CKO@b008a6c: design/002-ecds-rule-distribution.md:174-178` |
| Any debug or profiling endpoint, on a separate authenticated listener | Must be a deliberate act | Section 5, debug table |
| The tenancy model (soft or hard) | Risk acceptance | ([Kubernetes multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/)) |

### What to copy or learn, from where, and under which licence

Almost every useful source is Apache-2.0 and can be copied with attribution. The prior-art note reports declared licences only; no legal review was done, and the NOTICE files of the Apache-2.0 sources were not read, so the exact attribution text each one requires is not recorded.

| Source | Licence | What the notes identify as worth taking | Copy code or learn the idea? | Evidence |
|---|---|---|---|---|
| CKO `internal/xds` | Apache-2.0 | The generic serving plane (about 4,900 lines), the NACK algorithm, the limits, the metric set, the Envoy client model and fixtures, the `config_discovery` fragment | Copy with headers and a NOTICE entry; generalise the Engine-specific parts | `cko@537838d: internal/xds/server.go:1-15`; section 2 |
| `envoyproxy/go-control-plane` | Apache-2.0 | The base layer; test helpers such as the SotW client with `Nack(message)` | Depend on it; hide its types | ([repository](https://github.com/envoyproxy/go-control-plane)) |
| `istio/istio` | Apache-2.0 | Admission order, the two-goroutine stream loop, ACK and NACK state rules, the authenticator-chain interface, SDS authorization, metrics, shutdown sequence | Learn or copy pieces; do not import `pkg/xds`, which pulls in Istio packages | Section 5 tables |
| `kgateway-dev/kgateway` | Apache-2.0 | The cache wrapper that parks NACKed watches with a retry delay from 1 s to 1 min | Copy or learn | `kgateway@bb9b486: pkg/kgateway/setup/cache_watch_policy.go:39-78` |
| `kumahq/kuma` | Apache-2.0 | `CallbacksChain`, `AdaptCallbacks`, `SingleTypeSnapshot`, unary and stream recovery interceptors | Copy pieces; do not depend on it, because of its Kuma core imports and forked go-control-plane | `kuma@6d104cc: pkg/util/xds/v3/callbacks_chain.go:12`; `pkg/dp-server/server/recovery.go:16-52` |
| `envoyproxy/gateway` | Apache-2.0 | Rebuilding the `tls.Config` inside `GetConfigForClient` on each handshake; stream and unary interceptors together; randomised connection age | Copy or learn | `envoy-gateway@4b0f61c: internal/crypto/cert_load.go:49-56`; `internal/xds/runner/runner.go:242-243` |
| `cilium/cilium` | Apache-2.0 | The "Accepted" view and rollback state on top of `SnapshotCache` | Learn | `cilium@282a1186: pkg/envoy/xdsnew/design.md:1-20` |
| `linkedin/diderot` | BSD-2-Clause | Rate-limit options, maximum delta response size, the stats handler shape | Copy only with its copyright notice and licence text | ([LICENSE](https://github.com/linkedin/diderot/blob/2f8065ae/LICENSE)) |
| `spiffe/spire`, `projectcontour/contour`, `emissary-ingress/emissary`, `aeraki-mesh/aeraki`, `smallstep/step-sds`, `lyft/clutch`, `kubewaf-io/kubewaf`, `solo-io/solo-kit`, `envoyproxy/java-control-plane`, `tetratelabs/built-on-envoy`, and the personal-account `go-envoy-xds` | Apache-2.0 | Narrow ideas: peer attestation, client-certificate checks, `ResyncAfterNack` | Copy allowed with attribution | GitHub API licence field, read 2026-12-08 |
| `k8s.io/apiserver` | Not recorded in the notes | The token cache design: HMAC keys with a random key, `cacheErrs=false`, singleflight | Learn the design | `apiserver v0.37.2: pkg/authentication/token/cache/cached_token_authenticator.go:78-82, 112-119` |
| `hashicorp/consul` | BUSL-1.1 ("Consul Version 1.17.0 or later") | ACL recheck on every request and response; session limiter | Ideas only; no code and no close paraphrase | `consul@f0d9b47d: agent/xds/server.go:1-2`; ([LICENSE](https://github.com/hashicorp/consul/blob/f0d9b47d/LICENSE)) |
| `rust-control-plane`, `ecds-fault-poc` and two other personal-account repositories | None declared | Nothing | Do not copy | GitHub API licence field is null, read 2026-12-08 |
| `proxyconf/proxyconf` | MPL-2.0 | Not a candidate | Only with the copied files kept under MPL-2.0 (UNVERIFIED against the licence text) | ([repository](https://github.com/proxyconf/proxyconf)) |

Whether pre-1.17 Consul sources, previously under another licence, could be used was not checked. The prior-art note treats Consul as off limits. UNVERIFIED.

kgateway's own derived files show the accepted attribution practice: "This file is derived from https://github.com/istio/istio/blob/master/pilot/pkg/xds/delta.go (Apache 2.0)". That header was read in an older local checkout (`kgateway@80f5050: pkg/kgateway/agentgatewaysyncer/krtxds/xds.go:1`), in a directory that no longer exists on `main`.

### Open choices and their trade-offs

| Choice | Options found in the notes | Trade-off | Where |
|---|---|---|---|
| Default proxy credential | API-server-audience token; mesh token; dedicated audience; mesh mTLS; `podCertificate` | Portability against replay exposure and pod-template ownership | Section 7 |
| Seam for steering the cache | Rewrite requests in callbacks; wrap the cache; own `ConfigWatcher` | Proximity to proven code against exposure to the next breaking change | Section 2 |
| Transport stack | `x/net/http2` with `grpc.Server.ServeHTTP` (CKO); grpc-go's own transport (others) | Pre-body admission and framing control against a different advisory stream and inapplicable grpc-go options | Section 7 |
| NACK policy | Park and reset with backoff (CKO); park and re-send (kgateway); fixed sleep (Kuma); roll back (Cilium); freeze (`go-envoy-xds`); record only (Istio, Envoy Gateway) | Recovery for fail-closed proxies against load and complexity | Sections 3 and 5 |
| Admission order | Rate-limit then authenticate (Istio); authenticate from headers first (CKO) | Cheap pre-auth limiting against token consumption by unauthenticated peers | Section 5 |
| Authenticator shape | Fixed TokenReview; an interface with TokenReview and mTLS | Per-pod controls against reach beyond Istio | Sections 2 and 4 |
| Scope | ECDS only; plus SDS; plus delta and multi-resource | Proven need against unproven demand and known upstream defects | Section 6 |
| Asset serving | Keep an HTTP handler slot on the same listener; drop HTTP/1.1 dispatch | One port against a simpler listener | Section 2 |
| Dependency on controller-runtime | Keep `certwatcher`; replace it | Operator convenience against wider reuse | Section 2 |
| Attachment helpers | Neutral fragment only; plus an Istio `EnvoyFilter` wrapper; plus wrappers for unstable APIs | Convenience against shipping untested bindings | Section 4 |
| Debug surface | None; read-only on a separate authenticated listener | Operability against a recurring vulnerability class | Section 5 |

### Where the notes disagree

| Topic | One note says | Another note says |
|---|---|---|
| Size of CKO `internal/xds` | 13 non-test files, 6,038 lines (`cko_serving_plane.md`) | "about 6,900 non-test lines over 13 files" (`go_control_plane_capabilities_gaps.md`, section 2) |
| CKO metrics | "about 23 series" (`prior_art_survey.md`) | 23 families, 67 fixed series per replica plus one per published Engine (`cko_serving_plane.md`, section 7) |
| `MaxPendingWatches` and `MaxQueuedUpdates` | Declared and defaulted but never read (`cko_serving_plane.md`, section 8) | Listed as a limit the package offers (`prior_art_survey.md`); cited as "one pending watch and one queued update per stream, latest wins" (`security_threat_model_inputs.md`, section 6) |
| Effect of an empty ECDS SotW response on Envoy | A hot loop of empty responses and NACKs (`go_control_plane_capabilities_gaps.md`, section 3, inference) | Ignored and ACKed on the legacy mux; NACKed once on the unified mux (`envoy_xds_ecds_mechanics.md`, section 1, inference) |
| CKO audit documents | Cited as `CKO@b008a6c: SECURITY_AUDIT.md` (`security_threat_model_inputs.md`) | Untracked local files, not part of `cko@537838d`, about a deleted cache server (`cko_serving_plane.md`, section 6) |
| CKO's Envoy behaviour claims | All marked "CKO claim", UNVERIFIED against Envoy source (`cko_serving_plane.md`, section 3) | The hash-before-build claim is confirmed in substance from Envoy source (`envoy_xds_ecds_mechanics.md`, section 4) |
| Kuadrant's delivery | "not confirmed (UNVERIFIED)" (`use_cases_and_attachment.md`) | Read at `e014132a`: binary over HTTP, filter injected by `EnvoyFilter` or `EnvoyExtensionPolicy` (`prior_art_survey.md`) |
| First Istio release with `TrafficExtension` | "was not determined" (`istio_xds_practices.md`) | "introduced in Istio 1.30, alpha" per the Istio blog (`use_cases_and_attachment.md`) |
| Istio's limiter | A "request rate limiter" (`prior_art_survey.md`, `security_threat_model_inputs.md`) | Consulted once per stream open, not per request (`istio_xds_practices.md`) |
| grpc-go default message sizes | UNVERIFIED (`go_control_plane_capabilities_gaps.md`) | 4 MiB receive, `math.MaxInt32` send, read in `grpc-go v1.85.0` source (`security_threat_model_inputs.md`) |
| Google gRPC in the Istio proxy | "compiled in" for `file_based_metadata`, "works" (`use_cases_and_attachment.md`); included as far as build files show (`istio_xds_practices.md`) | Not confirmed from a released binary: UNVERIFIED (`envoy_xds_ecds_mechanics.md`) |
| Third-party RDS beside a control plane | No evidence found (`use_cases_and_attachment.md`) | aeraki is an RDS-only server beside Istio (`prior_art_survey.md`) |
| Envoy's reconnect backoff | Not looked up (`security_threat_model_inputs.md`, gaps) | Base 500 ms, cap 30 s, jittered (`envoy_xds_ecds_mechanics.md`, section 6) |
| Envoy's client-side xDS rate limit | Not checked (`go_control_plane_capabilities_gaps.md`, gaps) | `rate_limit_settings` exists with defaults of 100 tokens and 10 per second (`envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:105-107, 143-155`) |
| CKO's ECDS registration | "the registration call itself was not located" (`prior_art_survey.md`) | A hand-written `ServiceDesc` at `internal/xds/server.go:229-246` (`cko_serving_plane.md`) or `:225-251` (`go_control_plane_capabilities_gaps.md`) |
| CKO commit read | `537838d` (`prior_art_survey.md`, `cko_serving_plane.md`) | `b008a6c` (`use_cases_and_attachment.md`, `security_threat_model_inputs.md`); reconciled by the empty code diff |

### What remains unverified

Every item below carries an UNVERIFIED label in the notes, or is recorded there as untested.

| Area | Unverified item | Note |
|---|---|---|
| Envoy behaviour | The "CKO claim" rows in section 5 that no other note checked (rows 5, 7, 8, 13, 15, 16, 17, 18, 19, and the "never asks again" part of row 3) | CKO |
| Envoy behaviour | That Envoy treats `PermissionDenied` as terminal for a subscription | CKO, security |
| Envoy behaviour | The remote Wasm or dynamic-module trap (first NACK plus hash caching) is derived from code, UNVERIFIED by test | Envoy |
| Envoy behaviour | A delta "does not exist" answer before a first good config can leave a listener warming forever (UNVERIFIED by test) | Envoy |
| Envoy behaviour | The legacy TTL expiry loop removing every ECDS watch's config on a shared SotW stream (UNVERIFIED by test) | Envoy |
| Envoy behaviour | Whether a missing cluster named by an ECDS-delivered filter is rejected at ECDS time | Envoy |
| Envoy behaviour | The release that first accepted ECDS for upstream HTTP filters | Envoy |
| Envoy behaviour | Whether Envoy logs ECDS payload fragments on a NACK, and the content of rejection text | Security |
| Credentials | Whether released Istio proxy binaries link the Google gRPC client | Envoy |
| Credentials | Whether the OpenShift vendor's proxy image contains Google gRPC and `file_based_metadata` | CKO, use-cases |
| Credentials | A rotating bearer token with `envoy_grpc` through the credential injector, end to end | Envoy |
| Credentials | An `EnvoyFilter`-defined cluster referencing SDS secret `default` for mTLS to the ECDS server, end to end | Security |
| Credentials | The gRPC C-core receive limit for `google_grpc` (commonly 4 MiB unless a channel argument sets it) | Envoy |
| Credentials | With `google_grpc`, whether the gRPC library adds its own channel backoff | Envoy |
| Attachment | How each control plane exposes bootstrap changes for a static cluster | Envoy |
| Attachment | Envoy Gateway, Kuma and Cilium attachments end to end | Use-cases |
| Attachment | The exact wording of the OpenShift Service Mesh support statement for `EnvoyFilter` | Use-cases |
| Attachment | Whether the `HTTP_FILTER` insert-before-router pattern matches waypoint filter chains | Istio |
| Library design | Whether one tag-carrier hook can be made safe for arbitrary filter types, and its cost to a proxy | CKO |
| Library design | Pass status of CKO's tests at HEAD | CKO |
| Library design | Numeric defaults for header-list size and keepalive enforcement against Envoy | Security |
| go-control-plane | Absence of issues on TLS, rate limit, validate, shutdown, backoff, tenant, leak, stuck and semver (the search was rate-limited) | go-control-plane |
| go-control-plane | Whether upstream intends a `v1.0`; whether an organisation-level security policy applies | go-control-plane |
| go-control-plane | Consul's stated reason for its own xDS implementation | go-control-plane |
| Prior art | Vault, cert-manager and OSM were not examined in code | Prior art |
| Prior art | The purpose of `filexds` in `xds-backend`, and five small ECDS-registering repositories beyond the search hit | Prior art |
| Prior art | Whether an in-progress gRFC adds ECDS to gRPC | Envoy |
| Prior art | The reason `envoyproxy/ai-gateway` resolves to another organisation | Prior art, use-cases |
| Use cases | Whether `envoyproxy/ratelimit` keeps its last config when the xDS server is unreachable | Use-cases |
| Use cases | Payload sizes and update frequencies for use cases 2 to 11 are estimates | Use-cases |
| Security | Code-level root causes of CVE-2022-23635 and CVE-2022-39388 | Istio |
| Security | Bulletin mapping of three Istio fixes | Istio |
| Security | grpc-go fixed versions for the 2019 flood CVEs; grpc-go's status for MadeYouReset and the CONTINUATION flood | Security |
| Security | The OpenShift default TLS profile | Security |
| Licences | MPL-2.0 copy conditions for `proxyconf`; usability of pre-1.17 Consul sources | Prior art |

Further gaps are stated in the notes without the label. The Cilium clone is dated 2026-11-26 and later commits to `pkg/envoy/xdsnew` up to 2026-12-02 were not read. Contour and Consul were read through the GitHub API only, so line numbers there may drift. NIST SP 800-204A was located but not read, and no OWASP document was consulted.

Recap: the obligations are traceable to advisories and to Envoy and go-control-plane behaviour, reuse is legally straightforward except for Consul and unlicensed code, and the unverified list is concentrated in Envoy runtime behaviour and in credentials outside Istio.

## 9/9 — Key takeaways

| # | Takeaway | Basis |
|---|---|---|
| 1 | The library is an extraction, not an invention: the complete plane exists once, in CKO's `internal/xds`, and nothing importable duplicates it. | Sections 2 and 3 |
| 2 | The boundary reduces to five consumer inputs, and the only resource-type-specific one is the hook that makes retried content differ, because Envoy hashes `typed_config` before building and the version is not hashed. | Section 2 |
| 3 | Portability is limited by the proxy credential, not by the wire protocol. The `config_discovery` fragment is identical on every patchable control plane, but the token-file method has run only on Istio. | Section 4 |
| 4 | "A different Wasm plugin" and "a dynamic module" need nothing type-specific from the server. They differ operationally: a remote dynamic module NACKs its first push by design, which collides with the hash behaviour unless the retry differs. | Sections 4 and 5 |
| 5 | The advisory record shifts the security emphasis from cryptography to coverage: every method authenticated, every decision bound to the verified identity, every handler recovered, every read bounded. | Section 7 |
| 6 | No default credential is free. The API-server-audience token is portable and replayable; a dedicated audience needs the pod template; mesh mTLS avoids both and couples to one mesh. | Section 7 |
| 7 | SDS is the one extension of scope with a supported attachment path and a confidentiality argument, because Envoy redacts SDS types and does not redact extension configs. | Section 6 |
| 8 | go-control-plane is a workable but moving base: both of its last two releases broke an interface and another break is proposed, so the cost of each upgrade depends on how small the touch surface is kept. | Section 2 |
| 9 | CKO's test model does not cover Envoy's unified mux, which is on by default on Envoy `main` (`1.41.0-dev`, unreleased). Behaviour on that mux, and every "CKO claim" not checked against Envoy source, is the largest block of unverified ground under the design. | Sections 5 and 8 |
| 10 | The claim "generic" rests on one implementation. A second consumer, or an end-to-end run against real Envoy outside Istio, is the evidence the notes lack. | Sections 2 and 8 |

