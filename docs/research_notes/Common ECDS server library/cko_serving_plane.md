# CKO xDS/ECDS serving plane: inventory for a reusable ECDS server library

Scope and method. Everything below was read from the local CKO checkout and from `go-control-plane@v0.15.0` in the module cache. No web source was used. Statements about how Envoy itself behaves are CKO's own claims (code comments, design text, and a test model written "from Envoy 1.37 and 1.40", `internal/xds/proxymodel_test.go:50-53`); I did not read Envoy source, so each is marked "CKO claim". Tests were read, not run.

Citation convention. Every bare `path:line` reference in this file means `cko@537838d: path:line` (upstream `main` of networking-incubator/coraza-kubernetes-operator on 2026-12-08, as reported by the research coordinator). References that start with `go-control-plane@v0.15.0/` are relative to the Go module cache. A bare 7-character hash is a CKO commit.

Source currency, as verified locally on 2026-12-08:
- The checkout I read was at `b008a6c` on branch `docs/dataplane-observability`, one commit after `537838d` (`git log 537838d..b008a6c` shows only `b008a6c docs(observability): add a WAF traffic metrics how-to`). That commit changes only `docs/content/**`, `docs/assets`, `docs/layouts` and one e2e test; `git diff 537838d b008a6c` is empty for `internal/`, `cmd/`, `design/` and `go.mod`. All code line numbers are therefore identical at `537838d`.
- Of the doc files cited here, `docs/content/reference/ecds-plugin-contract.md` and `docs/content/reference/metrics-cardinality.md` are unchanged between the two commits. `security-model.md`, `monitoring-prometheus.md` and `helm-values.md` did change, but I re-checked each cited line at `537838d` and the line numbers and text match.
- The working tree had no uncommitted changes to tracked files (only untracked `.GCC/` and `design/issue-649-waf-access-logging.md`). This differs from the coordinator's description (HEAD `537838d` plus four uncommitted doc edits); the doc edits appear to have been committed as `b008a6c` in the meantime.
- The last commit touching `internal/xds` is `bff097d` (2026-12-07); the last touching `internal/ecds` is `e379dac` (2026-11-23).
- `SECURITY_AUDIT.md` and `.findings-to-track.md` are NOT part of `cko@537838d`. They are untracked local files excluded by `.gitignore:37` (`*.md`), so they do not exist upstream. See section 6.
- go-control-plane: v0.15.0 compared with a clone of upstream `main` at `bb8feea` (2026-12-08). See section 2.

Sizes: `internal/xds` holds 13 non-test files (6,038 lines) and 16 test files (10,024 lines). `internal/ecds/render` holds 2 non-test files (793 lines) and 3 test files (846 lines).

## 1. Per file: what it does, size, generic or Coraza-specific, coupling points

### Takeaway
About 4,900 of the 6,038 non-test lines in `internal/xds` are generic serving-plane code. The Coraza coupling is concentrated in three places: `authorize.go` (Engine/Gateway/Pod model), `store.go` (decodes a Wasm filter and tags its VM ID), and `readyz.go` (Engine accepted-configuration records). `internal/ecds/render` is entirely Coraza-specific.

### Cited Findings

| File | Lines | Role | Class | Exact coupling points |
|---|---|---|---|---|
| `internal/xds/server.go` | 1138 | go-control-plane server wiring, admission, stream caps, request validation, node pinning, NACK retry, response budget, bearer parsing | Generic | No CKO or Kubernetes imports (`server.go:19-43`). Concept leaks only: "Engine key" naming (`server.go:73-80`), resource-name prefix check via `resourceNamePrefix` (`server.go:707-709`), `podStreamCap`/"Gateway pod" wording (`server.go:57-62`) |
| `internal/xds/store.go` | 521 | Tagged snapshot store on top of `SnapshotCache`, lazy rendering, leases, wire-version format | Mostly generic, one hard coupling | Imports Wasm filter proto (`store.go:32`), `k8s.io/apimachinery/pkg/types` (`store.go:40`), `internal/ecds/render` (`store.go:42`). Decodes the resource as `wasmhttp.Wasm` and appends the tag to `VmId` (`store.go:113-133`, `store.go:139-154`). `Snapshot` carries `EngineName`, `EngineUID`, `RuleSetHash` (`store.go:505-513`). Prefix `"coraza.waf."` (`store.go:499`). `ResourceName` delegates to render (`store.go:519-521`) |
| `internal/xds/delivery.go` | 172 | Per-proxy delivery records (sent tag, acked, rejections in a row), bounded LRU | Generic | Only `SnapshotStore.Advance` and `Identity` (`delivery.go:34-37`, `delivery.go:104`) |
| `internal/xds/auth.go` | 666 | TokenReview authenticator, success cache, JWT-exp cache bound, `StreamRegistry`, revalidation loop, close causes | Generic for Kubernetes | `k8s.io/api/authentication/v1` and client-go TokenReview client (`auth.go:33-35`). Identity is hard-wired to a ServiceAccount (`auth.go:299-306`). Calls `AuthzIndex.RefreshAll` and `Authorize` (`auth.go:522`, `auth.go:586`). `Start`/`NeedLeaderElection` follow the controller-runtime Runnable shape without importing it (`auth.go:497-517`) |
| `internal/xds/auth_limiter.go` | 185 | Per-source-IP failed-authentication token bucket with provisional permits | Generic | `x/time/rate`, gRPC `peer` only (`auth_limiter.go:19-27`) |
| `internal/xds/authorize.go` | 595 | Authorization index: resource name to authorized ServiceAccounts, pod counts, staleness, revocation | Coraza-specific policy, generic shape | controller-runtime `client.Reader` (`authorize.go:32`), Gateway API (`authorize.go:33`), `wafv1alpha1.Engine` (`authorize.go:35`, `authorize.go:161`). Engine `Accepted` condition logic (`authorize.go:579-595`), Gateway pod label `gateway.networking.k8s.io/gateway-name` (`authorize.go:41`), pod ownership rule (`authorize.go:295-307`). Pod informer selector and transform exported for `main` (`authorize.go:48-72`) |
| `internal/xds/limits.go` | 277 | `Limits` struct, defaults, validation, flags | Mixed | Generic transport and auth fields; Coraza fields `MaxDecodedDataBytes`, `MaxDataFiles` and plugin caps (`limits.go:102-119`, `limits.go:222-242`); imports `internal/ecds/render` for `MaxConfigurationBytes` (`limits.go:31`, `limits.go:118`) |
| `internal/xds/listener.go` | 1260 | TLS listener, ALPN dispatch, HTTP/2 hardening, pre-body admission, request framing, write deadlines, connection pools, cert watcher, WASM asset handler | Generic, except the asset handler | controller-runtime `certwatcher` (`listener.go:47`), `internal/assets` (`listener.go:49`). `AssetHandler` serving `/wasm/<sha256>.wasm` is Coraza-adjacent (`listener.go:1168-1260`) |
| `internal/xds/metrics.go` | 494 | Bounded Prometheus metric set | Mixed | All names carry the `coraza_` prefix. Coraza-only: `hash_mismatch`, `cold_reconstruction_failures`, `snapshot_version_info{namespace,engine}`, `coraza_wasm_asset_requests_total`, `coraza_bundled_manifest_verified`, `publication_lag` (`metrics.go:100-119`, `metrics.go:154-157`) |
| `internal/xds/readyz.go` | 277 | Bundled-manifest check, `PublicationReadiness`, `PublicationStartup` | Coraza-specific | `wafv1alpha1` (`readyz.go:34`), `internal/assets`, `internal/ecds/render` (`readyz.go:35-36`), controller-runtime cache and client (`readyz.go:31-32`). Reads `Engine.Status.AcceptedConfiguration` (`readyz.go:108-119`) |
| `internal/xds/deps.go` | 163 | Builds the whole serving plane once, exposes three readiness checks | Wiring | `kubernetes.Interface`, controller-runtime cache and client, `internal/assets` (`deps.go:19-29`) |
| `internal/xds/ca.go` | 80 | Lazy CA bundle loader, caches first valid read | Generic | None (`ca.go:19-26`) |
| `internal/xds/certexpiry.go` | 210 | Serving certificate and CA chain expiry metrics and logs | Generic | None beyond `Metrics` (`certexpiry.go:19-30`) |
| `internal/ecds/render/render.go` | 622 | Renders the Engine's `TypedExtensionConfig` (Wasm filter, gzip+base64 plugin config), content and version hashes, resource name | Coraza-specific | `internal/assets`, `internal/rulesets/assemble`, `internal/rulesets/validation` (`render.go:47-49`) |
| `internal/ecds/render/size.go` | 171 | Size budgeting of the plugin configuration envelope | Coraza-specific | `internal/rulesets/assemble` (`size.go:27`) |

- Consumers outside the package: `PublicationReconciler` holds `Store`, `Authz`, `Readiness`, `Metrics`, `Limits` (`internal/controller/publication_controller.go:57-70`) and is wired in `internal/controller/manager.go:123-136`. `main` builds `xds.NewDependencies` and adds `Listener` and `Streams` to the manager (`cmd/manager/main.go:146-192`).
- The package doc lists its own responsibilities: "immutable snapshot store, the state-of-the-world ExtensionConfigDiscoveryService, bearer-token authentication, per-Engine authorization, stream revalidation, TLS/ALPN dispatch, the digest-addressed WASM asset handler, readiness, and bounded metrics" (`internal/xds/limits.go:17-22`).

### Inferences
- The split is not along file boundaries. `server.go` is generic but names its partition key "Engine"; `store.go` is generic except one function pair (`newContent`/`render`) that knows the resource is a Wasm filter.
- `server.go` and `delivery.go` already depend on `AuthzIndex` only through five calls: `Authorize`, `EngineKey`, `podShare`, `soleResource`, and (from the registry) `RefreshAll` (`server.go:77`, `server.go:345`, `server.go:749`, `server.go:866`, `auth.go:522`). That is the existing shape of an authorization interface.

### Gaps
- I did not read `internal/controller/engine_controller_wasm_driver.go`, which applies the EnvoyFilter and reports `TLSNotConfigured` (`internal/controller/engine_controller_wasm_driver.go:70-72`), so how the leader sequences NetworkPolicy, EnvoyFilter and acceptance is not covered here.

## 2. go-control-plane usage, and what CKO had to build around it

### Takeaway
CKO uses a small part of go-control-plane: the `SnapshotCache`, the state-of-the-world server with four callbacks, and the generated ECDS service types. Everything a multi-tenant, authenticated, single-resource ECDS endpoint needs beyond that (stream close, auth, node isolation, NACK handling, limits, transport hardening, metrics) is CKO code.

### Cited Findings

Used from go-control-plane (v0.15.0, `go.mod:7`):
- `cachev3.NewSnapshotCache(false, cachev3.IDHash{}, nil)`: non-ADS cache keyed by node ID (`internal/xds/store.go:258`).
- `cachev3.NewSnapshot`, `SetSnapshot`, `ClearSnapshot`, `cachetypes.Resource` (`internal/xds/store.go:286-294`, `store.go:363`, `store.go:392`, `store.go:432`, `store.go:471`).
- `resource.ExtensionConfigType` type URL (`internal/xds/store.go:288`, `internal/xds/server.go:689`).
- `xdsserver.NewServer` with `CallbackFuncs{StreamOpenFunc, StreamRequestFunc, StreamResponseFunc, StreamClosedFunc}` (`internal/xds/server.go:217-222`).
- Generated service: `ExtensionConfigDiscoveryService_ServiceDesc`, `..._StreamExtensionConfigs_FullMethodName`, `grpc.GenericServerStream[DiscoveryRequest, DiscoveryResponse]` (`internal/xds/server.go:227-246`).
- Envoy API protos for the proxy-side config: cluster, endpoint, core, grpc_credential, rbac, HCM, TLS, matcher (`internal/controller/engine_controller_envoyfilter.go:32-40`) and Wasm (`internal/ecds/render/render.go:39-41`).
- Tests also use `pkg/server/stream/v3` (`NewSotwSubscription`), per commit `bff097d`.

Built by CKO because go-control-plane does not provide it:
- **Closing a stream from the server side.** "go-control-plane has no public close-stream API" (`internal/xds/server.go:441-442`). CKO adds a gRPC stream interceptor that wraps the stream in a context with a cancel cause, and wraps `RecvMsg` in a goroutine so a blocked `Recv` unblocks on cancellation (`internal/xds/server.go:443-518`). Close causes map to fixed gRPC statuses (`internal/xds/server.go:413-439`).
- **Registering only the SotW stream method.** The generated service also has unary and delta methods "which would decode a request outside this server's stream lifecycle", so CKO registers a hand-written `ServiceDesc` with one stream (`internal/xds/server.go:229-246`). The go-control-plane `Server` interface otherwise exposes every xDS service (`go-control-plane@v0.15.0/pkg/server/v3/server.go:45-59`). Test: `internal/xds/server_test.go:359`.
- **Authentication and authorization.** "Authentication, authorization, revalidation, and stream lifecycle remain CKO-owned" (`internal/xds/server.go:150-152`).
- **Node isolation.** The cache selects a snapshot by the client's node ID. CKO overwrites the node on every request with a server-chosen cache node (`internal/xds/server.go:785-804`, `server.go:806-827`).
- **NACK semantics.** The cache answers any request whose version differs from the snapshot's with the full resource (`internal/xds/server.go:600-604`, `server.go:639-640`; `go-control-plane@v0.15.0/pkg/cache/v3/simple.go:447-497`). CKO parks rejections under a node with no snapshot (`internal/xds/server.go:69-71`, `server.go:605`).
- **Watch preservation.** go-control-plane skips a request with a stale nonce (`go-control-plane@v0.15.0/pkg/server/sotw/v3/xds.go:112-119`) but otherwise closes and replaces the stream's watch on every request (`go-control-plane@v0.15.0/pkg/server/sotw/v3/xds.go:122-143`). CKO's `keepWatch` rewrites an ignored rejection so the replacement watch is equivalent to the old one (`internal/xds/server.go:939-952`).
- **Lazy, shared resource bytes.** A custom `cachetypes.Resource` (`tagResource`) renders in `ProtoReflect` and shares one rendering between overlapping responses through a weak pointer (`internal/xds/store.go:156-183`).
- **Response observation.** `onStreamResponse` records the version and nonce last sent; "go-control-plane calls this once per response, just before Send" (`internal/xds/server.go:1016-1032`).
- **Limits, transport, metrics.** All of `limits.go`, `listener.go`, `metrics.go`, `auth_limiter.go`, `delivery.go`.

Behaviour CKO relies on:
- A watch on a node with no snapshot is opened and not answered (`go-control-plane@v0.15.0/pkg/cache/v3/simple.go:481-484`).
- Nonces are a per-stream counter starting at "1" (`go-control-plane@v0.15.0/pkg/server/sotw/v3/server.go:146-147`).
- v0.15.0 changes: callbacks take `context.Context` first, and "a non-wildcard, empty subscription no longer returns all resources" (commit `bff097d`).

Currency check against upstream go-control-plane `main` (`bb8feea`, 2026-12-08, local read-only clone):
- These files are byte-identical to v0.15.0: `pkg/server/sotw/v3/xds.go`, `pkg/server/sotw/v3/server.go`, `pkg/server/sotw/v3/watches.go`, `pkg/server/v3/server.go`, `pkg/cache/v3/simple.go`, `pkg/cache/v3/snapshot.go` (compared with `diff -q`). So the stale-nonce skip, the watch replacement on every request, the "no snapshot means an open watch with no response" path and the callback set are unchanged on `main`.
- `main` still has no server-side stream close API: a search of `pkg/server` for close, cancel or terminate methods finds only the `OnStreamClosed` and `OnDeltaStreamClosed` callbacks (`pkg/server/v3/server.go:98`, `:114` at `bb8feea`).
- The one difference found in the files CKO touches is `pkg/server/stream/v3/subscription.go`. The change adds a resend rule for `resource_names_subscribe` and mentions `initial_resource_versions`, which are delta-xDS request fields. CKO serves SotW only and uses this package only in a test helper.

### Inferences
- Nothing CKO works around has been fixed upstream between v0.15.0 and `bb8feea`; a library built today needs the same workarounds.
- A library can keep go-control-plane as an internal detail: CKO exposes none of its types to the controller except `*corev3.TypedExtensionConfig` in `Snapshot.Resource` (`internal/xds/store.go:512`).
- The library must own its `ServiceDesc`, interceptor and request rewriting. A consumer that registers go-control-plane's server directly would bypass every control listed in section 5.

### Gaps
- I did not check whether go-control-plane's `LinearCache` or delta server would remove any of these workarounds; CKO does not use them.
- The upstream clone is shallow (one commit, no tags), so I could not list the commits between v0.15.0 and `bb8feea`; the comparison is file-by-file for the seven files named above, not a full changelog review.
- I read the `subscription.go` diff only far enough to see it concerns delta fields; that it has no SotW effect is my reading, not a tested fact.

## 3. Envoy and transport quirks the code works around

### Takeaway
The central quirk: Envoy stores the hash of the last ECDS config it received before building it, and accepts identical bytes without building, even bytes it rejected. CKO's `<epoch>-<generation>` tag, placed in the wire version and in the Wasm VM ID, exists to guarantee that a retry carries different bytes. Most other workarounds follow from Envoy's request state machine at stream start.

### Cited Findings

| # | Behaviour (CKO claim unless noted) | Mechanism in CKO | Code | Commit or design text |
|---|---|---|---|---|
| 1 | Envoy hashes the typed config of every response and stores the hash before building. Same hash: accepted without a build. A failed build leaves the hash stored, "so the same bytes are never built again" | Every delivery carries a tag `<epoch>-<generation>`. Wire version is `<content version>.<epoch>-<gen>`; the tag is also appended to the Wasm `vm_id`, so the config bytes differ. Epoch is 8 random bytes in hex per process; generation is per Engine | `internal/xds/proxymodel_test.go:55-59`; `internal/xds/store.go:45-63`, `store.go:66`, `store.go:145`, `store.go:254-259` | `design/002-ecds-rule-distribution.md:80`; `docs/content/reference/ecds-plugin-contract.md:277-288`; commits `600448b`, `39f9b1e`, `fc7dcb1` |
| 2 | The tag must change bytes, not only `version_info` | The tag goes into the resource (`VmId`), never into a content hash, status or readiness check | `internal/xds/store.go:49-51`, `store.go:139-154` | `docs/content/reference/ecds-plugin-contract.md:283-285` |
| 3 | A proxy with a cold Wasm code cache rejects the first push (`nack_on_code_cache_miss`), starts the fetch, and "never asks for that resource again on its own" | After a delay the stream is reset with a retryable status so the proxy resubscribes and gets the next tag | `internal/ecds/render/render.go:502-505`; `internal/xds/server.go:585-588`, `server.go:871-877` | `docs/content/reference/ecds-plugin-contract.md:215-221` |
| 4 | A NACK's `version_info` is the last version the proxy accepted, not the rejected one | The rejected response is identified by nonce: `answered` returns the last sent version only when the nonce matches | `internal/xds/server.go:606-609`, `server.go:1012-1015`, `server.go:1034-1045` | commit `fc7dcb1` |
| 5 | At stream start Envoy clears the nonce, keeps its last accepted version, and replays a rejection that was never sent. The NACK can be the first message, possibly without `resource_names` | Resolve the name from the stream, from the request, or from the single resource the identity is authorized for; authorize before any retry state changes | `internal/xds/proxymodel_test.go:63-67`; `internal/xds/server.go:588-599`, `server.go:853-869`; `internal/xds/authorize.go:466-485` | tests `internal/xds/server_test.go:597`, `server_test.go:621` |
| 6 | An empty successful SotW response could be read as removal of the filter | A missing snapshot produces no response at all. An unpublished Engine gets no cache snapshot; the watch stays open until `Replace` | `design/002-ecds-rule-distribution.md:78`; `internal/xds/store.go:389-397`; `internal/xds/server.go:69-71`, `server.go:820-823` | test `internal/xds/server_test.go:860-873` |
| 7 | A rendering failure must not yield a partial config | A failed rendering returns the resource without its typed config, "which a proxy rejects instead of applying part of one" | `internal/xds/store.go:135-154` | commit `39f9b1e` |
| 8 | Envoy treats `PermissionDenied` as terminal for a subscription, leaving the filter fail-closed for good | Authorization misses return `Unavailable` "authorization is not ready"; only a real revocation returns `PermissionDenied` | `internal/xds/server.go:632-636`, `server.go:421`, `server.go:725` | commit `87836c5` |
| 9 | The client node ID is untrusted, and the cache keys snapshots by it | First node ID is pinned for the stream and used only to partition delivery records. The request's node is reset and replaced by a server-chosen cache node | `internal/xds/server.go:785-804`; `internal/xds/delivery.go:31-33` | tests `internal/xds/server_test.go:700`, `internal/xds/request_test.go:205` |
| 10 | Envoy node metadata is about 47 KB on the first request and "almost all of every request" | `set_node_on_first_message_only: true` in the config source; server keeps only the pinned ID; request cap 256 KiB | `internal/controller/engine_controller_envoyfilter.go:403-405`; `internal/xds/limits.go:41-44`; `internal/xds/listener.go:191-193` | commit `be61a68` |
| 11 | One explicit resource per stream; no wildcard, no multi-resource | Exactly one valid name is accepted, later requests may omit it, names with `*` or `?` are refused, and the request is rewritten to the one authorized name | `internal/xds/server.go:622-630`, `server.go:638`, `server.go:705-709` | `design/002-ecds-rule-distribution.md:76`; test `internal/xds/server_test.go:645` |
| 12 | An ACK must not trigger a resend whatever version it claims | An ACK carrying the current nonce has its `version_info` overwritten with the version the server sent | `internal/xds/server.go:613-620` | commit `87836c5`; test `internal/xds/request_test.go:84` |
| 13 | A proxy may repeat its ACK | Acceptance is logged once per version | `internal/xds/server.go:663-668` | test `internal/xds/request_test.go:275` |
| 14 | Envoy echoes server versions and nonces (under 100 bytes) and truncates its rejection message to 4096 characters | Bounds: resource name 1 KiB, version 2 KiB, nonce 2 KiB, node ID 1 KiB; error message truncated to 8 KiB, details dropped | `internal/xds/server.go:674-698` | commit `87836c5` |
| 15 | Envoy keeps one ECDS stream per pod, has at most an ACK and a subscription change outstanding, and writes each request at once | 8 HTTP/2 streams per connection, 2 messages read ahead, 10 s per request message | `internal/xds/listener.go:70-72`, `listener.go:99-110` | commit `be61a68` |
| 16 | A stream revoked while a response is being written ends with `RST_STREAM`, not its status | Accepted: "Envoy retries and admission refuses the retry" | `internal/xds/server.go:446-450` | `docs/content/reference/ecds-plugin-contract.md:232-235` |
| 17 | GoogleGrpc's default credentials factory silently drops `from_plugin` call credentials | `credentials_factory_name: envoy.grpc_credentials.file_based_metadata` | `internal/controller/engine_controller_envoyfilter.go:75-77`, `engine_controller_envoyfilter.go:430-432` | none found |
| 18 | Envoy upstream TLS defaults to a TLS 1.2 maximum; the listener requires 1.3 | Asset cluster pins min and max to TLS 1.3 | `internal/controller/engine_controller_envoyfilter.go:306-314` | none found |
| 19 | Envoy's exact DNS SAN match applies wildcard semantics | Anchored, case-insensitive safe-regex of the escaped host; IP SAN stays exact | `internal/controller/engine_controller_envoyfilter.go:264-301` | none found |
| 20 | Another replica may send the same tag with the same bytes | A tag minted by another process is never reused for new content; its holders get this process's current tag. Such a tag is held per publication | `internal/xds/store.go:221-236`, `store.go:335-366` | tests `internal/xds/proxymodel_test.go:999`, `proxymodel_test.go:1057` |
| 21 | Versions from earlier releases (bare hashes, `.retry<N>`) | `parseWireVersion` accepts only the canonical form; anything else is served the current tag | `internal/xds/store.go:68-89` | `docs/content/reference/ecds-plugin-contract.md:301-304`; test `internal/xds/proxymodel_test.go:1110` |

Go, gRPC and Kubernetes quirks (verified in CKO comments, not in upstream source):
- `x/net/http2` applies `http.Server` read and write timeouts as per-stream deadlines, which would reset idle long-lived streams, so they are dropped for HTTP/2 (`internal/xds/listener.go:423-430`).
- Under `grpc.Server.ServeHTTP`, `SendMsg` returns once a write is handed over, so a write deadline must wrap the `ResponseWriter` (`internal/xds/listener.go:545-549`).
- grpc-go's `ServeHTTP` transport reads the body into pooled 16 KiB buffers kept until a message completes, so one-byte frames would hold about 16 KiB of heap per message byte; it also queues every message without waiting for the handler (`internal/xds/listener.go:651-661`).
- `grpc.Server.ServeHTTP` supplies a string-backed `host:port` peer address; the limiter must parse it or every peer shares one bucket (`internal/xds/auth_limiter.go:100-116`; commit `2f1dc34`).
- TLS gives its close alert a 5 s write deadline, which keeps a stalled connection longer (`internal/xds/listener.go:1097-1109`).
- The API server reports its own authenticator failures in the same shape as a rejected token (`internal/xds/auth.go:48-51`, `auth.go:281-290`).
- `certwatcher.New` rejects missing files, so creation is deferred until they exist (`internal/xds/listener.go:810-814`).

### Inferences
- Quirk 1 is resource-type-specific in its remedy. The version string alone cannot change the hash Envoy computes, so the library needs a consumer-supplied way to perturb the resource bytes per tag. For Wasm that is the VM ID; for another filter type it would be a different inert field. This is the hardest part of the extraction seam.
- Quirk 3 (cold code cache) is Wasm-specific as a cause, but the remedy (delay, reset, new bytes) is generic NACK handling.

### Gaps
- UNVERIFIED against Envoy source: all "CKO claim" rows. The only evidence is CKO's comments, design text and the test model. The model states that Envoy's unified mux "is not modelled" (`internal/xds/proxymodel_test.go:53`).
- No commit or design text explains rows 17 to 19; the code comments are the only source.

## 4. NACK retry algorithm in full

### Takeaway
A NACK is never answered. It is parked, the Engine's generation is advanced so the next delivery has other bytes, and the stream is reset after an exponential delay (2 s doubling to 30 s, unbounded attempts) so the proxy resubscribes. State lives in a bounded per-process, per-proxy delivery record; an ACK or new content resets the backoff.

### Cited Findings

State kept:
- **Per proxy (delivery record):** key, engine key, last sent `{content version, tag}`, `acked`, `attempts` (rejections in a row) (`internal/xds/delivery.go:45-55`). The key is `sha256(engineKey, identity "ns/name", ServiceAccount UID, pinned node ID)` (`internal/xds/delivery.go:34-37`).
- **Per stream:** `lastVersion`, `lastNonce`, `retryTimer`, `retryEngine`, `retryVersion`, `nackedNonce`, `lease`, `ackedVersion`, `closed` (`internal/xds/server.go:117-148`).
- **Per Engine (store):** current generation, publication counter `renders`, and a refcount per held tag (`internal/xds/store.go:204-217`).
- **Bound:** at most `4 × MaxStreams` records (2,048 by default), least recently written dropped first (`internal/xds/delivery.go:27-29`, `delivery.go:92-108`; `internal/xds/server.go:207`).
- **Who writes:** a record is written when a response is sent, "before the proxy can answer it", so a rejection that never arrives still leaves a record. Only a response writes one, so a stream sending only rejections under many node IDs evicts nothing (`internal/xds/delivery.go:57-63`; test `internal/xds/server_test.go:1792`).

Backoff parameters:
- Base `RetryDelay` 2 s (`internal/xds/server.go:162-164`, `server.go:205`).
- Delay doubles for each rejection in a row after the first, capped at 30 s (`internal/xds/server.go:996-1010`, `server.go:49-53`).
- No attempt or time limit, "because giving up strands a fail-closed proxy" (`internal/xds/server.go:49-53`, `server.go:888`).

Steps for a request with `error_detail`:
1. Validate and bound the request (`internal/xds/server.go:573-575`, `server.go:688-698`), then pin and park the node (`server.go:576`, `server.go:789-804`).
2. Decide whether to ignore it. A rejection whose nonce is not the last one sent is stale. A rejection while a retry already waits for the same last response is a repeat. Both are counted as `nacks{reason="ignored"}`, and the watch is preserved (`internal/xds/server.go:579-583`, `server.go:921-952`).
3. Otherwise count `nacks{reason="rejected"}`, resolve the resource name (`server.go:853-869`), and authorize it (`server.go:597-599`). The request stays under the parked node, so the cache sends nothing and no response budget is spent (`server.go:600-605`).
4. `resubscribeRejected` (`server.go:878-919`):
   - Needs a registered session and an Engine key, else returns.
   - Parses the version the nonce names; a replayed rejection names none and is taken as a rejection of what was last sent (`internal/xds/delivery.go:139-160`).
   - `deliveries.rejected` returns the attempt count. No record, or a rejection of content other than the last sent, counts as attempt 1 without incrementing (`delivery.go:150-157`).
   - If the Engine's current content is the rejected content, `Store.Advance(engineKey, rejectedTag)` moves the Engine to the next generation. Several proxies rejecting the same tag advance it once (`server.go:898-900`; `internal/xds/store.go:438-451`).
   - Any waiting retry is replaced; the timer is armed at `nackDelay(RetryDelay, attempts)` (`server.go:909-911`).
   - If the Engine already has other content than the rejected one, the timer fires at once (`server.go:912-918`).
5. When the timer fires, `ResetStream` cancels the stream with `ErrResubscribe`, mapped to `Unavailable` "stream must be re-established" and the close cause `resubscribe` (`server.go:954-964`, `server.go:427`; `internal/xds/auth.go:457-465`).
6. On resubscribe, `leaseFor` picks the tag to serve. It never serves a tag the proxy was sent and did not acknowledge: that lease is released, the Engine advanced, and the loop repeats. It also re-checks that the tag is still current, because another proxy's response can evict this proxy's record in between (`server.go:829-851`).

What resets or shortens the backoff:
- An ACK of exactly what was last sent sets `acked` and zeroes `attempts` (`internal/xds/delivery.go:123-137`; `internal/xds/server.go:656-662`).
- Sending other content zeroes `attempts`: "the back-off is for a configuration that stays rejected" (`delivery.go:110-121`).
- New content published while a retry waits fires the timer at once, via the store's `onChange` hook into `wakeRejected`. A stream that rejected the newly published content keeps its delay (`internal/xds/server.go:215`, `server.go:966-985`; `internal/xds/store.go:367-372`).
- Stream close cancels the timer (`server.go:1064`); the delivery record survives, so the count continues across streams (`server.go:888-892`).
- Record eviction restarts the backoff; if the dropped record held the Engine's current tag unacknowledged, the Engine advances (`delivery.go:98-106`).
- "A pending retry is left to run: only stream close or a newer rejection replaces it"; an ACK does not cancel it (`server.go:658-659`).

Across reconnects:
- The proxy's first request reports its last accepted version. If that is a tag of the Engine's current content, `Acquire` serves exactly those bytes again (one full response that Envoy skips building), so the proxy keeps its filter (`internal/xds/store.go:375-400`).
- A claim is honoured for any epoch, but for this process's own epoch only up to the generation it has reached (`store.go:402-416`).

Across replicas and restarts:
- Delivery records, generations and epochs are in-memory and per process; nothing is shared (`store.go:254-262`; `delivery.go:73-75`).
- A new process has a new random epoch, so its tags never collide with another's (`store.go:48-50`).
- A proxy that moves replicas after rejecting is sent the new process's bytes; one that did not reject is replayed its own (`internal/xds/proxymodel_test.go:772-775`).
- New content is never sent under another process's tag (`store.go:335-366`).

Isolation between proxies:
- Each stream holds a lease on its own tag snapshot and keeps watching it while its Engine key is unchanged, so advancing the Engine for one rejecting proxy sends nothing to proxies that acknowledged (`internal/xds/server.go:810-814`; `internal/xds/store.go:185-188`; test `internal/xds/server_test.go:467`). This replaced an earlier design where a retry bumped the Engine-wide version and VM ID and "one persistently rejecting proxy forces every other replica to rebuild the same WAF on every retry, forever" (commit `2f1dc34`, issue #575).

Cost control:
- A parked NACK costs no response. Each retry costs one new subscription, charged to a per-identity budget of 1 full response per second with a burst of 16, keyed by pod UID, or by ServiceAccount scaled by its pod count (`internal/xds/server.go:759-774`, `server.go:1073-1122`).
- A tag holds no config bytes; rendering happens at send time (`store.go:91-95`, `store.go:156-158`).

### Inferences
- The algorithm has no leader or shared state and tolerates lost NACKs by construction (record written at send time). That makes it portable to any consumer, provided the consumer can supply "content version" and "bytes for tag".
- The retry trigger is a stream reset rather than a push, because a push of the same subscription would require new bytes on an open watch; resetting also re-runs admission and authorization.

### Gaps
- The design says "Resolvable NACKs retry" (`design/002-ecds-rule-distribution.md:80`); a NACK whose resource cannot be resolved returns `InvalidArgument` and closes the stream (`internal/xds/server.go:593-596`). What Envoy does after that is not stated in the repo.
- An Engine-visible condition for persistent NACKs is "follow-up work" (`design/002-ecds-rule-distribution.md:82`).

## 5. Security controls: threat, control, location

### Takeaway
The listener has no client TLS authentication, so every control assumes any reachable peer can open connections and present arbitrary tokens. Controls are layered: bound the connection, authenticate from headers before reading the body, bound the review cost, then authorize and re-authorize every message.

### Cited Findings

Transport and connection layer (`internal/xds/listener.go`):

| Threat | Control | Location |
|---|---|---|
| Downgrade, plaintext | TLS 1.3 minimum, ALPN `h2` and `http/1.1`, server certificate only | `listener.go:362-368` |
| Slow or never-finishing handshake | 10 s handshake timeout | `listener.go:58`, `listener.go:407-413` |
| Connection flood from one source | Pool of connections without an admitted stream: global cap `MaxStreams`, per-source cap `MaxConnectionsPerSource`. A newcomer evicts from the source holding the most; idle first, then in-request, and protected ones (token under review, module download) last. IPv6 sources keyed by /64 | `listener.go:898-1018`, `listener.go:1035-1048` |
| Legitimate streams evicted for room | Connections with an admitted stream leave the pool and are never closed for room | `listener.go:1075-1095` |
| HTTP/2 stream and frame abuse | 8 concurrent streams per connection, 16 KiB max frame, 15 s idle timeout, 1 min read-idle ping with 15 s timeout | `listener.go:70-89`, `listener.go:180-196` |
| Unread upload buffering before auth | 64 KiB receive window per connection and per stream | `listener.go:84-85`, `listener.go:191-195` |
| Header abuse | 16 KiB max header bytes, 10 s header read timeout | `listener.go:63`, `listener.go:427-430` |
| TokenReview triggered by non-ECDS requests | Before any review: method must be POST, content type must be the gRPC media type alone or with `+subtype`/`;params`, path must equal the ECDS stream method, `grpc-timeout` and `-bin` metadata must parse as grpc-go would | `listener.go:448-462`, `listener.go:496-529` |
| Body read before authentication | `admit` runs on headers; a refusal is a trailers-only gRPC status and the body is never read | `listener.go:463-467`, `listener.go:531-540` |
| Oversized or fragmented request | Request body handed to gRPC as whole messages; the 5-byte header's length is checked against `MaxRequestBytes` before reading | `listener.go:651-730` |
| Slow request (slowloris) | 10 s read deadline from the first byte of each message; idle time between messages is unbounded on purpose | `listener.go:99-101`, `listener.go:704-720` |
| Request queue growth while handler is busy | At most 2 messages read ahead; the rest stay in the peer's flow-control window | `listener.go:107-110`, `listener.go:707-739` |
| Peer that stops reading responses | Write deadline per 256 KiB chunk and per flush; whole-message bound of timeout plus size at 64 KiB/s; `WriteByteTimeout` closes a connection whose writes make no progress | `listener.go:90-97`, `listener.go:184-188`, `listener.go:545-628` |
| Response left in flight after its stream ended | `abort` resets a stream that is mid-write; slots are held until the HTTP handler returns | `listener.go:630-641`; `internal/xds/server.go:388-401`, `server.go:455-461` |
| Stalled connection held by TLS close alert | After one write timeout every later write fails at once | `listener.go:1097-1109` |
| Message size | `grpc.MaxRecvMsgSize(MaxRequestBytes)`, `grpc.MaxSendMsgSize(MaxMessageBytes)` | `listener.go:169-173` |
| Accept loop dying on EMFILE | Temporary accept errors back off 5 ms to 1 s | `listener.go:370-398` |
| Path traversal on the asset route | Only `^[0-9a-f]{64}\.wasm$` under `/wasm/` matching the manifest digest; no filesystem access, GET and HEAD only | `listener.go:1168-1260` |

Authentication (`internal/xds/auth.go`, `internal/xds/server.go`, `internal/xds/auth_limiter.go`):

| Threat | Control | Location |
|---|---|---|
| Forged identity | Kubernetes TokenReview; optional audience must appear in the result; username must be `system:serviceaccount:<ns>:<name>` | `auth.go:223-229`, `auth.go:277-317` |
| Malformed credentials | Exactly one `authorization` header, `Bearer` scheme, token at most 64 KiB | `server.go:1124-1138`; `auth.go:42-44` |
| Token retained in memory or logs | Cache key is `sha256(token)|audience`; "Tokens are never logged and never used as metric labels" | `auth.go:81-92`, `auth.go:319-322` |
| Stale cached identity | Only successes cached. TTL is the minimum of the revalidation interval (2 min), stream lifetime, and JWT `exp` minus 1 min; unparseable `exp` caps at 1 min. `exp` "bounds the cache only" | `auth.go:124-147`, `auth.go:201-221`, `auth.go:324-342`; `internal/xds/deps.go:95-96` |
| API-server load from invalid tokens | Per-source-IP failure bucket (default 10/s, burst 1,024). Capacity is held provisionally during the review and consumed only for a rejected token, not for backend errors | `auth.go:132-140`; `auth_limiter.go:40-65`, `auth_limiter.go:118-141`; `internal/xds/limits.go:78-83` |
| Limiter memory growth | At most 4,096 buckets; overflow shares one bucket; idle buckets swept after 10 min | `auth_limiter.go:29-38`, `auth_limiter.go:143-185` |
| Reset-during-review to dodge the charge | The review call uses a context detached from the caller and still charges a rejected token | `auth.go:233-239`; test `internal/xds/admission_test.go:633` |
| Review concurrency exhaustion | Uncached tokens queue for one of `MaxStreams/4` authentication slots, then one of `MaxStreams/4` review permits, for at most the review timeout in total. Cached tokens take neither. A throttled source takes no slot | `server.go:63-66`, `server.go:209-210`, `server.go:274-335` |
| Hung or panicking TokenReview client | 5 s timeout per call, 2 retries with 100 ms doubling backoff capped at 1 s, panic recovered as an error | `auth.go:231-275`; `limits.go:73-77` |
| Revoked or rotated token on an open stream | Revalidation every 2 min for every distinct token, 8 workers; a successful review refreshes the cache, a rejection drops it | `auth.go:185-199`, `auth.go:497-512`, `auth.go:519-591`, `auth.go:609-610` |
| Closing every stream on an API-server blip | A transport or API error leaves the stream open; only two consecutive rejections close it | `auth.go:48-51`, `auth.go:568-579`, `auth.go:593-607` |
| ServiceAccount recreated under the same name | UID from revalidation compared with the UID at admission; mismatch revokes | `auth.go:581-585` |
| Long-lived stream with an old token | Stream lifetime 10 min plus up to 10% jitter, then forced reconnect | `auth.go:432`, `auth.go:556-560`, `auth.go:659-666`; `limits.go:64-66` |
| Stream that opens and never sends | 10 s deadline for the first request | `server.go:54-56`, `server.go:536-552` |
| Stream that bypassed the listener | A stream without an admission in its context is refused | `server.go:528-535` |

Admission and per-identity limits (`internal/xds/server.go:337-367`):

| Threat | Control | Location |
|---|---|---|
| One tenant taking all streams | Global `MaxStreams` (512); 4 per pod; per ServiceAccount `min(MaxStreamsPerIdentity, 4 × authorized pods + 16)`; per namespace `4 × counted pods + 16` | `server.go:57-62`, `server.go:344-367` |
| Authenticated identity that no resource grants | Refused at admission with `Unavailable`, "so it cannot hold slots a Gateway needs" | `server.go:342-349` |
| Forcing repeated full responses | Response budget: 1/s, burst 16, per pod or per ServiceAccount scaled by pod share | `server.go:759-774`, `server.go:1073-1122` |
| Registry slot before authorization | A stream is registered only after its subscription is authorized; the check is repeated after registration so a concurrent revocation is not missed | `server.go:719-746` |

Request validation and authorization:

| Threat | Control | Location |
|---|---|---|
| Watches for other xDS types | Type URL must be the ECDS type | `server.go:688-692` |
| Enumeration, wildcard, multi-resource | One name, bounded, with the expected prefix, no `*` or `?` | `server.go:622-630`, `server.go:705-709` |
| Authorization only at subscribe time | Every request is authorized | `server.go:635-637`; test `internal/xds/request_test.go:186` |
| Node metadata as identity | Node reset and pinned; never used to authorize | `server.go:785-804` |
| NACK used to bump another resource | The rejected resource is authorized before any retry state changes | `server.go:588-599`; test `internal/xds/server_test.go:743` |
| Detail leakage in errors | Fixed status strings for every refusal and close cause | `server.go:413-428`, `server.go:700-703`, `server.go:776-783` |

Authorization index (`internal/xds/authorize.go`):
- Maps resource name to the ServiceAccounts (with UIDs) of the pods backing the Engine's target Gateway, plus pod counts (`authorize.go:74-87`, `authorize.go:223-270`).
- A pod counts only if Running, not terminating, and controlled by an `apps/v1` ReplicaSet or Deployment, because the label is self-assertable (`authorize.go:281-307`).
- Entries expire after `AuthorizationMaxStaleness` (5 min); an expired entry denies (`authorize.go:378-392`, `authorize.go:461-464`).
- A failed refresh keeps the last good mapping until it is stale, then revokes (`authorize.go:529-551`).
- Revocation closes live streams at once through a callback (`authorize.go:89-92`, `authorize.go:487-497`); removing or recreating a ServiceAccount in the mapping also closes them (`authorize.go:273-278`, `authorize.go:309-322`).
- A per-resource revocation counter prevents a concurrent or stale refresh from resurrecting a revoked entry (`authorize.go:109-115`, `authorize.go:172-177`, `authorize.go:251-258`).
- A delete-and-recreate that coalesces into one event is caught by comparing the UID-bearing resource name (`authorize.go:354-364`).
- Startup validation requires the revalidation interval to be shorter than the staleness bound (`internal/xds/limits.go:219-221`).

TLS and CA handling:
- Leaf certificate reloads through controller-runtime's `certwatcher`; creation is retried every 5 s while files are missing (`internal/xds/listener.go:284-299`, `listener.go:810-892`).
- The CA bundle is read lazily and the first valid read is cached: "Rotation still needs a restart" (`internal/xds/ca.go:28-31`, `ca.go:52-72`).
- The same `CASource` feeds listener readiness and the proxy-side config (`internal/xds/listener.go:160-167`; `cmd/manager/main.go:388-401`).
- Expiry: gauges for the leaf and for the CA chain that verifies it, a verified gauge, a daily warning from 30 days out, and an error once expired. "readiness deliberately ignores it" (`internal/xds/certexpiry.go:32-45`, `certexpiry.go:103-125`, `certexpiry.go:198-210`).

Network isolation (consumer side): one NetworkPolicy per Engine in the operator namespace allows ingress to the listener port only from the target Gateway's pods in the Engine's namespace (`internal/controller/engine_controller_network_policy.go:235-288`).

Log and metric hygiene:
- "Labels never carry hashes, nonces, tokens, proxy IDs, rule bodies, or RuleData" (`internal/xds/metrics.go:29-30`).
- Unauthorized subscriptions log at V(1) without the client-supplied resource name, because "a peer can repeat the request at will" (`internal/xds/server.go:752-755`; test `internal/xds/request_test.go:259`).
- Periodic refresh failures log at V(1) (`internal/xds/authorize.go:371-376`).
- A failed rendering is logged once per content (`internal/xds/store.go:105-108`, `store.go:147-150`).

### Inferences
- The stream lifetime is enforced only on the revalidation tick (`internal/xds/auth.go:541`, `auth.go:556-560`), so a stream can live up to one tick (2 min by default) past its jittered lifetime.
- The authentication cache has no entry cap; it is bounded by TTL and by the fact that only tokens the API server accepted are stored (`internal/xds/auth.go:165-183`).
- `AuthzIndex.revocations` grows by one integer per resource ever revoked and is never pruned, by design (`internal/xds/authorize.go:109-115`).

### Gaps
- Stated residual risk: a principal who can create Pods in the Gateway's namespace can mimic a managed pod; "pod-create permission in the namespace must be treated as equivalent to 'may read this Engine's rules'" (`internal/xds/authorize.go:288-294`).
- Stated residual risk: authentication slots and review permits are shared by all sources, so one source with many invalid tokens can delay others until its failure budget is spent (`internal/xds/limits.go:258-259`).
- No mutual TLS: "the xDS listener has no TLS client authentication" (commit `2f1dc34`).

## 6. History of security findings and fixes

### Takeaway
The two audit documents in the repo predate ECDS and describe a deleted HTTP cache server; they are useful only as a list of problem classes the ECDS plane then solved by design. The real serving-plane findings are in the git history of `internal/xds`: seven fix commits between 2026-11-04 and 2026-11-24, each closing a distinct class of abuse.

### Cited Findings

Audit documents (stale subject, and local-only):
- Neither file exists upstream. Both are untracked in the local checkout and ignored by `.gitignore:37` (`*.md`); `git ls-files` lists neither, and `git log` has no history for them. They are cited below as local files, not as `cko@537838d`.
- `SECURITY_AUDIT.md` is dated 2026-04-14 and audits `internal/rulesets/cache/server.go` and a WasmPlugin token flow (`SECURITY_AUDIT.md:4`, `SECURITY_AUDIT.md:29`, `SECURITY_AUDIT.md:52`). That directory no longer exists in the checkout (verified by listing `internal/rulesets/`). `.findings-to-track.md` reviews the branch `add-auth-to-cacheserver` (`.findings-to-track.md:3`).

| Old finding | Class | How the ECDS plane handles the class |
|---|---|---|
| SEC-001 plain HTTP cache server (`SECURITY_AUDIT.md:22-41`) | Transport | TLS 1.3 listener (`internal/xds/listener.go:362-368`) |
| SEC-002 / FINDING-01 bearer token stored in a CR (`SECURITY_AUDIT.md:45-69`; `.findings-to-track.md:9-16`) | Credential distribution | Envoy reads the pod's projected ServiceAccount token from a file; no token in any resource (`internal/controller/engine_controller_envoyfilter.go:66-68`, `engine_controller_envoyfilter.go:369-375`; `design/002-ecds-rule-distribution.md:94`) |
| SEC-003 / FINDING-05 no rate limit, TokenReview flood (`SECURITY_AUDIT.md:73-93`; `.findings-to-track.md:33-38`) | Auth cost | Per-source failure limiter, review slots and permits, auth before body (commits `2f1dc34`, `f38ecf1`, `be61a68`) |
| SEC-007 / FINDING-02 cluster-wide ServiceAccount creation (`SECURITY_AUDIT.md:161-178`; `.findings-to-track.md:18-24`) | Privilege | Documented RBAC is `get` on ServiceAccounts and `create` on TokenReviews (`docs/content/explanation/security-model.md:20-22`) |
| SEC-008 full token as cache key (`SECURITY_AUDIT.md:182-199`) | Memory, secrecy | SHA-256 cache key (`internal/xds/auth.go:319-322`) |
| FINDING-04 unbounded per-identity map (`.findings-to-track.md:26-31`) | Memory | Bounded limiter buckets and delivery records (`internal/xds/auth_limiter.go:33-37`; `internal/xds/delivery.go:57-63`) |
| FINDING-07 no path cleaning (`.findings-to-track.md:40-45`) | Path handling | Regex-allowlisted digest path (`internal/xds/listener.go:1175`, `listener.go:1251-1260`) |
| SEC-012 all flags logged (`SECURITY_AUDIT.md:266-278`) | Log hygiene | Still present: `logFlags` logs every flag (`cmd/manager/main.go:418-424`) |
| Proactive: HTTP/2 rapid reset (`SECURITY_AUDIT.md:329`) | Transport | Metrics endpoint disables HTTP/2 (`cmd/manager/main.go:426-435`); the ECDS listener must serve HTTP/2 and bounds it instead (section 5) |

Serving-plane findings from git history (`git log -- internal/xds internal/ecds`, 17 commits):

| Commit | Date | Finding | Fix |
|---|---|---|---|
| `e4f5c2c` | 2026-11-03 | Initial ECDS distribution (#547) | Baseline |
| `440423e` | 2026-11-03 | Large payloads (#580) | Deterministic gzip+base64 envelope; rendering schema bump so no two versions share bytes |
| `cfe4e75` | 2026-11-04 | Reconcile could run before the startup list was applied (#548) | Reconcile awaits readiness initialization |
| `2f1dc34` | 2026-11-04 | (a) A retry bumped the Engine-wide version and VM ID, forcing every proxy to rebuild (#575). (b) Any reachable peer could drive TokenReview load at line rate (#552). (c) Review hardening: the limiter keyed every production peer into one bucket because the muxed path supplies a string address; unacknowledged retry snapshots were unbounded; resource lookup scanned under the store lock | Per-proxy retry isolation; per-peer failure limiter returning `ResourceExhausted`; address parsing; bounded snapshots; indexed lookup |
| `d411383` | 2026-11-23 | A rejected token (`authenticated=false` plus an error string) was treated as a backend error and not charged; a caller could leave mid-review to avoid the charge; one revalidation rejection closed streams although the API server reports its own failures in the same shape | Rejections charge the limiter even after the caller left; two consecutive rejections close and drop the cache entry; pod UID carried in the identity |
| `be61a68` | 2026-11-23 | Bodies were read and gRPC dispatched before authentication; no bound on request size or arrival time, on response write time, or on responses in flight after a stream ended | Method allowlist, header-only authentication, trailers-only refusals, framed bounded requests, chunk and message write deadlines, in-flight reset, stalled connection closed, node sent on first request only |
| `87836c5` | 2026-11-23 | One stream could keep watches for other types, force resends with a foreign version, hold a registry slot without authorization, and send unbounded strings and node metadata | Type URL check, single named subscription, authorize every message, rewrite to one resource, bounded strings, pinned node, ACK version normalization, registry after authorization, response budget |
| `f38ecf1` | 2026-11-23 | One peer could take the connections, memory, authentication capacity or streams other Gateways need | Connection pools per source with ranked eviction, 64 KiB unread buffer, authentication slots and review permits, per-pod, per-ServiceAccount and per-namespace caps, ungranted identities refused |
| `76261bb` | 2026-11-24 | No test could show that a Gateway ends with a built filter | Envoy ECDS client model for tests |
| `600448b` | 2026-11-24 | The cache answered a NACK with the rejected bytes, "which Envoy accepts without building" | Park rejections; new content ends the wait at once; a later rejection re-arms it |
| `39f9b1e` | 2026-11-24 | Per-retry snapshots copied megabytes of configuration | Tag snapshots rendered at send time; "A tag holds no copy of the configuration" |
| `fc7dcb1` | 2026-11-24 | A tag could be resent to a proxy that had not acknowledged it (including when the NACK was lost) | Delivery records; retire a tag before resending it unacknowledged; backoff derived from the record |
| `e379dac` | 2026-11-23 | Content too large to deliver was compiled and could withdraw what serves | Size bounds before assembly |
| `719f240`, `46ab74f` | 2026-11-23, 2026-11-30 | No early signal for certificate expiry or CA mismatch | Expiry and verification gauges, logs, alerts |
| `f08052c` | 2026-11-30 | No saturation or close-cause visibility (#615) | `max_streams`, `streams_admitted`, `responses_total`, `stream_closes_total{cause}`, TokenReview histogram |
| `bff097d` | 2026-12-07 | go-control-plane v0.15.0 API and subscription-scope change | Callback signatures and a test helper updated |

### Inferences
- The fix commits of 2026-11-23 and 2026-11-24 are the "do not re-implement" set: together they changed about 9,000 lines including tests, and each depends on the previous one (admission before request validation before per-peer limits before NACK parking).
- The ordering shows which controls are non-obvious: every one of them was missing from the initial, already-reviewed implementation.

### Gaps
- Issue bodies (#547, #548, #552, #554, #575, #579, #580, #581, #615) were not read; only their summaries in commit messages and the design document.
- No file in the repo records a security audit of the ECDS plane itself. The only audit documents are the two untracked local files above, and they cover the deleted cache server. The report writer should not present them as upstream CKO documentation.

## 7. Metrics inventory and cardinality rules

### Takeaway
The serving plane exports 23 metric families. All but one are label-free or use a fixed, enumerated label set; the single per-object family is an info gauge per published Engine. The stated rule is that client-controlled or secret values never become labels.

### Cited Findings

| Metric | Type | Labels | Measures | Class |
|---|---|---|---|---|
| `coraza_xds_streams_active` | gauge | none | Registered streams (authorized subscription) | Generic |
| `coraza_xds_streams_admitted` | gauge (scrape-time) | none | Streams holding a slot, read from the counter the limit is enforced on | Generic |
| `coraza_xds_max_streams` | gauge | none | Configured stream limit | Generic |
| `coraza_xds_stream_reconnects_total` | counter | none | Streams registered, reconnects included | Generic |
| `coraza_xds_stream_limit_rejections_total` | counter | none | Streams refused by a concurrency cap | Generic |
| `coraza_xds_stream_closes_total` | counter | `cause` ∈ {`lifetime_expired`, `revoked`, `revalidate_failed`, `resubscribe`, `other`} | Why registered streams ended; all exported at 0 | Generic |
| `coraza_xds_responses_total` | counter | none | Responses handed to a stream, counted before the write | Generic |
| `coraza_xds_acks_total` | counter | none | Acknowledged responses | Generic |
| `coraza_xds_nacks_total` | counter | `reason` ∈ {`rejected`, `ignored`} | Rejected responses | Generic |
| `coraza_xds_auth_successes_total` | counter | none | Streams authenticated and admitted | Generic |
| `coraza_xds_auth_failures_total` | counter | `result` ∈ {`error`, `unauthorized`} | Authentication and authorization failures | Generic |
| `coraza_xds_auth_throttled_total` | counter | none | Attempts refused by the per-peer failure budget | Generic |
| `coraza_xds_token_review_duration_seconds` | histogram, 10 buckets 5 ms to 5 s | `result` ∈ {`success`, `error`} | Each TokenReview attempt | Generic |
| `coraza_xds_refusals_total` | counter | `reason` ∈ {`method`, `request_size`, `slow_request`, `write_timeout`, `invalid_request`, `response_budget`, `connection_evicted`, `authentication_queue`, `unauthorized`} | Requests and streams the listener refused or reset | Generic |
| `coraza_xds_serving_cert_not_after_seconds` | gauge | none | Leaf expiry | Generic |
| `coraza_xds_ca_not_after_seconds` | gauge | none | Expiry of the CA chain that verifies the leaf | Generic |
| `coraza_xds_serving_cert_verified` | gauge | none | Whether the cached CA verifies the leaf | Generic |
| `coraza_xds_publication_lag_seconds` | gauge (scrape-time) | none | Age of the oldest accepted configuration not published | Consumer |
| `coraza_xds_hash_mismatch_total` | counter | none | Reconstructions that did not match the accepted record | Consumer |
| `coraza_xds_cold_reconstruction_failures_total` | counter | none | Accepted configurations not reconstructed by the readiness deadline | Consumer |
| `coraza_xds_snapshot_version_info` | gauge=1 | `namespace`, `engine` | A snapshot is served for an Engine | Consumer |
| `coraza_wasm_asset_requests_total` | counter | `code` (at most 7 values) | Asset requests by HTTP status | Consumer |
| `coraza_bundled_manifest_verified` | gauge | none | Bundled module matches its digest | Consumer |

- Definitions: `internal/xds/metrics.go:61-189`. Label sets: refusal reasons `metrics.go:258-282`, close causes `metrics.go:427-454`, TokenReview results `metrics.go:475-482`. Documentation: `docs/content/reference/metrics-cardinality.md:42-72`.
- Stated rules:
  - "Labels never carry hashes, nonces, tokens, proxy IDs, rule bodies, or RuleData" (`internal/xds/metrics.go:29-30`).
  - Label sets are fixed "so the label stays bounded" (`metrics.go:258`, `metrics.go:427`, `metrics.go:475`).
  - Close causes and TokenReview results are exported at 0 from the start "so rate() and absent() see 0 rather than no data" (`metrics.go:165-172`).
  - Successes are kept off the failures counter "so its rate stays alertable" (`metrics.go:241-242`).
  - Never use IP addresses, numeric counts or raw error messages as label values (`docs/content/reference/metrics-cardinality.md:123-139`).
  - The serving plane exports 67 fixed series per replica plus one per published Engine (`docs/content/reference/metrics-cardinality.md:70-72`).
- Every `Metrics` method is nil-safe (for example `metrics.go:192-198`), so components run without metrics in tests.
- The `stream_closes_total` `other` cause includes shutdown, because "the listener closes connections while the registry cancels streams, so neither cause wins reliably" (`metrics.go:437-442`).
- Alerts shipped with the chart reference the certificate gauges (`docs/content/howto/monitoring-prometheus.md:107`).

### Inferences
- The 17 "Generic" families map directly onto library responsibilities; a library needs a configurable metric prefix, since `coraza_` is hard-coded in every name.
- The per-Engine info gauge is the only place a consumer-controlled string becomes a label; a library should leave such a family to the consumer.

### Gaps
- `nacks` and `auth_failures` children are "Created on first use" (`docs/content/reference/metrics-cardinality.md:54-56`), unlike close causes; the repo does not say why they are not pre-registered.
- I did not read the PrometheusRule template, so alert expressions are not inventoried.

## 8. The `Limits` struct

### Takeaway
`Limits` has 17 fields: 13 generic transport, authentication and authorization bounds, 2 Coraza payload bounds, and 2 fields that are declared and defaulted but never read. Several important bounds are constants outside the struct.

### Cited Findings

| Field | Default | Flag | Protects | Class |
|---|---|---|---|---|
| `MaxMessageBytes` | 16 MiB | `--xds-max-message-bytes` | gRPC send size; must fit the largest plugin configuration plus framing, and not exceed 16 MiB | Generic bound, Coraza validation |
| `MaxRequestBytes` | 256 KiB | `--xds-max-request-bytes` | One request message from a proxy | Generic |
| `WriteTimeout` | 30 s | `--xds-write-timeout` | Per-chunk and per-flush write progress, connection write-byte timeout, asset writes | Generic |
| `MaxDecodedDataBytes` | 6 MiB | `--xds-max-decoded-data-bytes` | RuleData bytes per Engine (plugin cap 8 MiB) | Coraza |
| `MaxDataFiles` | 1024 | `--xds-max-data-files` | RuleData files per Engine (plugin cap 1024) | Coraza |
| `MaxStreams` | 512 | `--xds-max-streams` | Concurrent streams per replica; also sizes the unadmitted-connection pool, auth slots, review permits, delivery records | Generic |
| `MaxStreamsPerIdentity` | 0, meaning `MaxStreams` | `--xds-max-streams-per-identity` | Ceiling over the per-ServiceAccount cap derived from pod count | Generic |
| `MaxConnectionsPerSource` | 0, meaning `MaxStreams/16` (32) | `--xds-max-connections-per-source` | Connections without an admitted stream per source address | Generic |
| `MaxPendingWatches` | 1 | none | Not read anywhere outside `limits.go` | Unused |
| `MaxQueuedUpdates` | 1 | none | Not read anywhere outside `limits.go` | Unused |
| `StreamMaxLifetime` | 10 min | `--xds-stream-max-lifetime` | Forces a reconnect so a rotated token is re-read | Generic |
| `TokenReviewRevalidate` | 2 min | `--xds-token-review-revalidate` | Revalidation interval; also the auth cache TTL | Generic |
| `AuthorizationMaxStaleness` | 5 min | `--xds-authorization-max-staleness` | Maximum age of an authorization mapping | Generic |
| `TokenReviewTimeout` | 5 s | none | One TokenReview call; also the total wait for a slot and permit | Generic |
| `TokenReviewRetries` | 2 | none | Retries after the first failed call; zero is meaningful | Generic |
| `AuthFailureRate` | 10/s | `--xds-auth-failure-rate` | Failed authentications per second per peer IP | Generic |
| `AuthFailureBurst` | 1,024 (`2 × MaxStreams` default) | `--xds-auth-failure-burst` | Failure burst per peer IP; also bounds reviews in flight per peer | Generic |

- Struct `internal/xds/limits.go:123-141`; defaults `limits.go:38-84`, `limits.go:144-162`; zero-or-negative means default `limits.go:164-204`; validation `limits.go:206-244`; flags `limits.go:246-277`.
- Unused fields verified by search: `MaxPendingWatches` and `MaxQueuedUpdates` appear only in `internal/xds/limits.go` (lines 58-63, 132-133, 152-153, 193-194).
- Validation rules: rate finite and positive; burst positive; revalidation interval shorter than the staleness bound; message size between the plugin minimum and 16 MiB; data caps within plugin caps; data plus keys plus envelope must fit the message (`limits.go:208-243`).
- `MessageEnvelopeBytes` (1 KiB) reserves the `DiscoveryResponse` wrapper, because a resource that only fits without it "is Ready but undeliverable" (`limits.go:86-92`).

Bounds that are constants, not `Limits` fields:

| Constant | Value | Location |
|---|---|---|
| NACK backoff cap | 30 s | `internal/xds/server.go:53` |
| First-request deadline | 10 s | `server.go:56` |
| Streams per pod, identity slack | 4, 16 | `server.go:61-62` |
| Auth pool share | `MaxStreams/4` | `server.go:66` |
| Request string bounds | 1 to 8 KiB | `server.go:677-683` |
| Response budget | 1/s, burst 16, sweep 1 min | `server.go:1078-1083` |
| Retry base delay | 2 s (a `Server` field) | `server.go:205` |
| Delivery records per stream | 4 | `internal/xds/delivery.go:29` |
| Revalidation rejections to close, workers | 2, 8 | `internal/xds/auth.go:51`, `auth.go:610` |
| Bearer token maximum | 64 KiB | `auth.go:44` |
| Failure buckets, idle TTL | 4,096, 10 min | `internal/xds/auth_limiter.go:31-37` |
| Handshake, HTTP/2 and framing constants | see section 5 | `internal/xds/listener.go:52-111` |
| Certificate warning window | 30 days | `internal/xds/certexpiry.go:35` |
| Publication readiness deadline | 2 min | `internal/xds/readyz.go:56` |

### Inferences
- A library `Limits` would drop the two Coraza fields and the two unused fields, and should decide which constants become options. CKO made tunable only what an operator must size to a fleet (streams, sources, timeouts, failure budget).
- The message-size validation (`limits.go:222-243`) is consumer logic: it encodes the plugin's caps.

### Gaps
- Why `MaxPendingWatches` and `MaxQueuedUpdates` exist is not explained anywhere I read; they look like leftovers from "plan defaults" (`limits.go:143`).

## 9. Readiness model and multi-replica behaviour

### Takeaway
Three readiness checks gate a replica: assets verified, listener bound with certificate and CA loaded, and startup reconstruction of accepted configurations (bounded to two minutes). Every replica serves and publishes without leadership; only acceptance and attachment are leader work. Replicas share no serving state.

### Cited Findings
- Checks registered: `xds-assets`, `xds-server`, `xds-publication` (`cmd/manager/main.go:535-545`; `internal/xds/deps.go:150-163`).
- `xds-server`: listener bound, serving certificate loaded, CA bundle loaded; missing files are retried so readiness "recovers when a mounted Secret appears after startup" (`internal/xds/listener.go:334-349`, `listener.go:870-877`; `internal/xds/ca.go:74-80`).
- `NewListener` succeeds without a certificate; TLS handshakes fail until one is loaded (`internal/xds/listener.go:826-838`, `listener.go:858-868`).
- `xds-assets`: the bundled module's digest matches its manifest (`internal/xds/readyz.go:39-50`; `deps.go:103-113`).
- `xds-publication`:
  - At startup, after cache sync, the list of Engines with an accepted configuration of the current rendering schema becomes the pending set (`readyz.go:94-125`, `readyz.go:245-272`).
  - Reconciles wait for that initialization (`readyz.go:127-136`; `internal/controller/publication_controller.go:122-127`; commit `cfe4e75`).
  - The check fails while any are pending, until a 2-minute deadline; then stuck records are reported once, counted, and stop gating (`readyz.go:52-56`, `readyz.go:164-243`).
  - Reason for the deadline: one unreconstructable record would "keep every replica unready, which fails every Gateway closed" (`readyz.go:52-56`).
  - Failures after the initial sync do not flip readiness (`readyz.go:145-162`).
- Certificate expiry never affects readiness (`internal/xds/certexpiry.go:42-45`).
- Runs on every replica: `Listener` (`internal/xds/listener.go:314-317`), `StreamRegistry` revalidation (`internal/xds/auth.go:514-517`), `PublicationStartup` (`internal/xds/readyz.go:274-277`), the publication controller (`internal/controller/publication_controller.go:81`, `publication_controller.go:100-104`).
- Division of work: "The elected leader validates rules and records accepted hashes in Kubernetes status. Every operator replica reconstructs accepted configurations, verifies the hashes, and serves its own snapshots" (`design/002-ecds-rule-distribution.md:9`).
- A replica publishes only when its local rendering reproduces the accepted record; on mismatch it keeps the previous snapshot (`internal/controller/publication_controller.go:53-56`, `publication_controller.go:164-181`, `publication_controller.go:250-260`).
- "Snapshots are local to each replica"; readiness "does not guarantee identical snapshots across replicas" (`design/002-ecds-rule-distribution.md:125`).
- Failover: existing proxies keep their configuration and reconnect to another ready replica (`design/002-ecds-rule-distribution.md:127-135`). A proxy that reconnects reports its last accepted tag and is replayed the same bytes if the content is current (`internal/xds/store.go:375-383`).
- Shutdown: the registry cancels every stream with `ErrServerShutdown`, mapped to `Unavailable`; the listener closes connections, then stops gRPC gracefully with a 5 s limit (`internal/xds/auth.go:488-495`, `auth.go:503-507`; `internal/xds/listener.go:770-804`).
- Withdrawing a configuration deletes the snapshots and revokes the streams, because "ClearSnapshot orphans the proxy's open watch" (`internal/controller/publication_controller.go:155-162`, `publication_controller.go:412-418`).

### Inferences
- The generic readiness parts are: listener bound, certificate loaded, CA loaded. "All known resources have content" is a consumer notion, but the library needs a hook for it, because a replica that turns ready with no content makes fresh proxies wait while it answers nothing.
- Deterministic rendering across replicas is a consumer obligation that the tag scheme depends on: a foreign tag is replayed only when the content version matches (`internal/xds/store.go:406-416`; test `internal/xds/store_test.go:195`).

### Gaps
- "OpenShift image verification, mixed-release rollover, and full HA testing remain follow-up work" (`design/002-ecds-rule-distribution.md:21`).
- No file states how the Service load-balances long-lived streams across replicas.

## 10. Envoy-side contract rendered by CKO

### Takeaway
CKO renders one Istio `EnvoyFilter` per Engine with two patches: an HTTP filter whose configuration comes from ECDS over GoogleGrpc with a file-based bearer token and an inline CA, and a TLS cluster for fetching the Wasm module. A library consumer needs the first patch in some form; the second is Wasm-specific.

### Cited Findings

HTTP filter patch (`internal/controller/engine_controller_envoyfilter.go:206-231`, `engine_controller_envoyfilter.go:365-421`):
- Applied to `HTTP_FILTER`, context `GATEWAY`, `INSERT_BEFORE` the router inside the HTTP connection manager.
- Filter `name` equals the ECDS resource name and "must match the served resource".
- `config_discovery`:
  - `config_source.api_config_source`: `api_type: GRPC`, `transport_api_version: V3`, `set_node_on_first_message_only: true`, one `grpc_services` entry.
  - `config_source.resource_api_version: V3`.
  - `type_urls`: the Wasm HTTP filter and the RBAC HTTP filter (`engine_controller_envoyfilter.go:73-74`, `engine_controller_envoyfilter.go:415`).
  - `apply_default_config_without_warming: true`.
  - `default_config`: an RBAC filter with no policies. Action `ALLOW` denies everything (fail closed); action `DENY` allows everything (fail open) (`engine_controller_envoyfilter.go:380-389`; `internal/controller/engine_controller.go:467-472`; `design/002-ecds-rule-distribution.md:112-119`).

gRPC service (`engine_controller_envoyfilter.go:423-462`):
- Type `google_grpc`, not `envoy_grpc`. An EnvoyGrpc fallback cluster is deliberately omitted (`engine_controller_envoyfilter.go:190`).
- `target_uri`: the advertised operator address, default `<service>.<namespace>.svc.cluster.local` with port 18080 (`cmd/manager/main.go:272-275`; `internal/controller/manager.go:50-51`).
- `stat_prefix: coraza_ecds`.
- `credentials_factory_name: envoy.grpc_credentials.file_based_metadata`.
- `channel_args`: `grpc.max_receive_message_length` = 16,777,216.
- `channel_credentials.ssl_credentials.root_certs`: the CA PEM inline.
- `call_credentials[0].from_plugin`: `FileBasedMetadataConfig` with `secret_data.filename` `/var/run/secrets/kubernetes.io/serviceaccount/token`, `header_key: authorization`, `header_prefix: "Bearer "` (`engine_controller_envoyfilter.go:66-68`, `engine_controller_envoyfilter.go:369-375`).

Module fetch cluster (`engine_controller_envoyfilter.go:189-204`, `engine_controller_envoyfilter.go:303-363`):
- `STRICT_DNS` cluster `coraza_wasm`, 10 s connect timeout, one endpoint from the module URL's host and port.
- Upstream TLS: SNI, TLS 1.3 only, inline `trusted_ca`, SAN matcher for the URL host.
- "The binary-fetch cluster does not receive the ECDS token" (`design/002-ecds-rule-distribution.md:100`).

Object-level details:
- `targetRefs` to the Gateway; rendering fails closed when no target selector can be derived, because an untargeted EnvoyFilter could apply namespace- or mesh-wide (`engine_controller_envoyfilter.go:180-185`, `engine_controller_envoyfilter.go:242-248`).
- Annotations record configuration version, bootstrap policy and a CA hash; optional `istio.io/rev` label (`engine_controller_envoyfilter.go:166-178`).
- Typed protos are converted through protojson with proto field names into maps, for determinism (`engine_controller_envoyfilter.go:464-479`).
- No CA means no EnvoyFilter; the Engine reports `TLSNotConfigured` (`engine_controller_envoyfilter.go:146-148`; `cmd/manager/main.go:378-394`).

Served resource (consumer side): `TypedExtensionConfig` named `coraza.waf.<namespace>.<engine>.<uid>` holding a Wasm filter with `failure_policy`, `nack_on_code_cache_miss: true`, and a remote code source pinned by SHA-256 (`internal/ecds/render/render.go:483-540`, `render.go:611-617`; `docs/content/reference/ecds-plugin-contract.md:237-271`).

Server-side expectations the config must match:
- Same listener serves gRPC and the asset route; default bind `:18080` (`internal/xds/listener.go:53`, `listener.go:415-439`).
- Token audience: empty means the API server default; otherwise it must match (`cmd/manager/main.go:284-285`; `internal/xds/auth.go:292-297`).
- Statuses a proxy sees: `Unauthenticated`, `PermissionDenied` (revoked), `Unavailable` (retryable: not ready, lifetime, resubscribe, shutdown), `ResourceExhausted` (limits, budget, throttling, queue), `InvalidArgument` (bad subscription), `Unimplemented` (other method) (`internal/xds/server.go:413-428`, `server.go:331`, `server.go:358`, `server.go:702`, `server.go:773`, `server.go:779`; `internal/xds/listener.go:460`).

### Inferences
- The generic contract is the `config_discovery` block plus the GoogleGrpc service. The default config, the type URL list and the module cluster belong to the consumer.
- The 16 MiB receive limit in the proxy config and `MaxMessageBytes` on the server must agree; today they are two independent constants (`engine_controller_envoyfilter.go:71`; `internal/xds/limits.go:40`).
- The projected-token approach is what lets the server run beside Istio without any mesh identity integration: it needs only TokenReview permission.

### Gaps
- "The standard Kubernetes token mount was observed on an OpenShift Gateway, but that alone does not verify its proxy supports the required credential extension" (`design/002-ecds-rule-distribution.md:92`). GoogleGrpc availability in a given proxy build is therefore UNVERIFIED.
- The validation target was upstream Istio 1.31.1 on KIND (`design/002-ecds-rule-distribution.md:5`). Other meshes or Envoy Gateway are not addressed in the repo.

## 11. Test strategy and reusable test kit candidates

### Takeaway
The package has about 244 test functions, almost all running against the production TLS listener on loopback with a fake TokenReview. Three assets are directly reusable: the Envoy ECDS client model, the raw HTTP/2 abuse harness, and the listener fixture.

### Cited Findings

| File | Lines | Tests | Kind |
|---|---|---|---|
| `internal/xds/proxymodel_test.go` | 1165 | 19 | Envoy client model and convergence scenarios |
| `internal/xds/admission_test.go` | 1135 | 18 | Transport abuse: bodies before auth, one-byte frames, oversize, slow request, stalled readers, in-flight resets |
| `internal/xds/peer_limits_test.go` | 656 | 14 | Per-pod, per-identity, per-namespace caps, auth queue, reconnect storms |
| `internal/xds/request_test.go` | 349 | 13 | Discovery request validation and normalization |
| `internal/xds/server_test.go` | 1838 | 49 | Stream semantics, NACK retry, auth, lifecycle statuses |
| `internal/xds/store_test.go` | 815 | 26 | Tag store, claims, cross-process tags, memory |
| `internal/xds/listener_test.go` | 1043 | 22 | TLS, ALPN, asset route, connection pools |
| `internal/xds/auth_test.go` | 624 | 21 | Authenticator, cache, registry, revalidation |
| `internal/xds/authorize_test.go` | 923 | 18 | Authorization index, revocation races |
| `internal/xds/delivery_test.go` | 214 | 8 | Delivery records |
| `internal/xds/certexpiry_test.go` | 360 | 8 | Certificate expiry |
| `internal/xds/readyz_test.go` | 272 | 8 | Publication readiness |
| `internal/xds/metrics_test.go` | 242 | 7 | Metric set |
| `internal/xds/limits_test.go` | 157 | 6 | Limits validation |
| `internal/xds/auth_limiter_test.go` | 176 | 5 | Failure limiter |
| `internal/xds/ca_test.go` | 55 | 2 | CA source |

- **Envoy model.** `ecdsClient` reproduces the hash-before-build rule, the kept version, nonce and unsent rejection, and node-on-first-request; `wasmModule` reproduces the code-cache miss; `proxyModel` reconnects and can lose or refuse a send (`internal/xds/proxymodel_test.go:50-67`, `proxymodel_test.go:90-199`, `proxymodel_test.go:201-257`, `proxymodel_test.go:259-362`). It counts `unbuilt`: responses accepted whose bytes were never built, the invariant every scenario asserts is zero (`proxymodel_test.go:79-88`, `proxymodel_test.go:739-740`).
- Scenarios it drives: first rejection then convergence (`proxymodel_test.go:556`); never accepting unbuilt bytes (`:573`); new content during rejection (`:608`); backoff restart on content change (`:680`); stream ending during backoff (`:749`); moving to another server (`:775`); lost rejection (`:860`); forty proxies starting together (`:897`); distinct tags surviving restarts (`:933`); returning to a replica (`:999`); moving between replicas during publication (`:1057`); versions from an earlier release (`:1110`).
- **Fixtures.** `listenerFixture` starts the real listener on `127.0.0.1:0` with a CA and leaf generated per run (`internal/xds/listener_test.go:61-98`). `serverStack` wires a fake clientset whose TokenReview reactor can be made to reject or delay (`internal/xds/server_test.go:80-150`). `streamFixture` is "a gRPC client of the production TLS listener" (`server_test.go:171-172`). A `rawH2` client drives raw HTTP/2 frames with a chosen initial window (`internal/xds/admission_test.go:98`).
- **Admission tests** state their invariant in a comment: refused requests leave no stream and no body read (`admission_test.go:332-334`); one-byte frames hold no more than the message (`:392-395`); a stalled reader is reset while an idle stream survives (`:452-455`); a reset during review is still charged (`:630-633`); a 10 MiB response reaches a 2 MiB/s reader under a 2 s write timeout (`:598-600`).
- **Limit tests** include fleet-scale cases: 33 pods on one ServiceAccount (`internal/xds/peer_limits_test.go:77-79`); 128 ungranted identities cannot fill slots (`:118-121`); a 500-pod reconnect storm with uncached tokens converges under default limits, simulating Envoy's 500 ms to 30 s jittered backoff (`:262-265`).
- **Real API server.** One envtest records how a real API server answers TokenReviews for a pod-bound token, a garbage token and a deleted pod's token (`internal/controller/xds_tokenreview_test.go:33-37`).
- **Stated strategy.** "Use unit tests for hashing, rendering, authorization, and stream state; envtest for controllers and status; real Gateway integration and CRS conformance tests for dataplane behavior. A valid protobuf alone does not establish proxy behavior" (`design/002-ecds-rule-distribution.md:158`).
- The repo has no allocation-enforcing tests requirement for hot paths; `AGENTS.md` in the workspace asks for measurement instead (workspace instruction, not a CKO file).

### Inferences
Candidates for a library test kit, in order of value:
1. The Envoy ECDS client model with the "never accepts bytes it did not build" assertion. It is the only executable statement of the quirk the tag scheme exists for, and a consumer's resource-perturbation hook must be tested against it. It needs generalizing: `build` is already a function field, but `apply` decodes `wasmhttp.Wasm` (`proxymodel_test.go:158-167`).
2. A conformance suite of the admission and request tests, parameterized by the consumer's authorization decision, since they test only generic behaviour.
3. A fake authenticator and a loopback TLS fixture, so consumers can run the above without a cluster.
4. The scenario list above as named conformance cases for multi-replica behaviour.

### Gaps
- Tests were not executed; pass status at HEAD is UNVERIFIED.
- No end-to-end test against a real Envoy was found under `test/` for the ECDS path (only `test/integration/controller_metrics_test.go` and `test/e2e/README.md` mention ECDS). The design lists real-proxy campaigns as "acceptance goals, not a claim that the full campaign has passed" (`design/002-ecds-rule-distribution.md:147`).
- I read test names and doc comments, not every test body.

## 12. Known limitations and follow-ups stated in the repo

### Takeaway
The stated limits fall into four groups: protocol scope (SotW, one resource, no delta or ADS), trust rotation (CA cached until restart), revocation guarantees (informer-backed, not proven under watch partition), and observability (no resource-level NACK status).

### Cited Findings
- **Protocol scope.** Streaming SotW only; one explicit resource per stream; "wildcard and multi-resource subscriptions are not supported. Delta ECDS and ADS are not implemented. These are current implementation choices, not permanent exclusions"; tracked in issue #579 (`design/002-ecds-rule-distribution.md:76`; `docs/content/reference/ecds-plugin-contract.md:270-271`).
- **Delta would not help today.** Delta xDS updates named resources, not fields, so it would not reduce bytes for one large resource; it helps only with several resources per stream, which "require per-resource authorization, revocation, and ACK/NACK handling" (`design/002-ecds-rule-distribution.md:182-184`).
- **ADS.** "does not itself reduce payload size"; possibly useful if more xDS types are served (`design/002-ecds-rule-distribution.md:186`).
- **CA rotation.** The first valid CA read is cached; "Rotation still needs a restart" (`internal/xds/ca.go:28-31`). "leaf certificate reload alone is not seamless CA rotation"; overlapping trust is follow-up (`design/002-ecds-rule-distribution.md:106`). Each replica caches the CA it first reads and the proxy config carries the leader's cached CA (`docs/content/howto/monitoring-prometheus.md:107`). GitOps renderers regenerate the chart's self-signed CA on every render, breaking the inlined trust bundle (`docs/content/reference/helm-values.md:106-108`).
- **Revocation under watch partition.** Authorization reads use the informer cache; "An interrupted watch can therefore refresh a mapping from stale data; the bound alone does not guarantee revocation during a watch partition. Verify and strengthen this behavior before claiming that guarantee" (`design/002-ecds-rule-distribution.md:90`).
- **No ServiceAccount watch.** A rotated ServiceAccount is caught by the next refresh event or the staleness bound (`internal/controller/publication_controller.go:96-99`).
- **Pod impersonation.** Pod-create permission in the Gateway namespace equals read access to the resource (`internal/xds/authorize.go:288-294`).
- **Shared identity.** "Workloads sharing a ServiceAccount also share its Engine access" (`design/002-ecds-rule-distribution.md:86`).
- **Persistent NACK visibility.** NACKs are logged and counted; an Engine-visible condition is follow-up (`design/002-ecds-rule-distribution.md:82`). `Ready` does not mean a proxy acknowledged (`design/002-ecds-rule-distribution.md:58`).
- **Proxies without a node ID** share a delivery record by pod, or by identity when the token is not pod-bound (`internal/xds/server.go:793-796`).
- **Fairness caveats.** Connection-pool fairness depends on the number of source addresses; host-network pods on one node share an address and a failure budget (`internal/xds/limits.go:262-263`, `limits.go:272-276`). A scale-up beyond about three times the counted pods can see brief refusals (`limits.go:260-261`).
- **Shutdown close cause** is not reliably labelled (`internal/xds/server.go:424-426`).
- **No historical payloads.** A replica cannot serve content whose inputs are gone (`design/002-ecds-rule-distribution.md:125-133`).
- **Separate serving deployment** is an open decision, issue #581 (`design/002-ecds-rule-distribution.md:174-178`).
- **EnvoyGrpc fallback** is not rendered (`internal/controller/engine_controller_envoyfilter.go:190`).
- **Module downloads** are unauthenticated; custom hosts need a certificate trusted by the xDS CA and TLS 1.3; no destination allowlist (`design/002-ecds-rule-distribution.md:98-102`, `design/002-ecds-rule-distribution.md:192-198`).
- **`LIMITATIONS.md`** covers WAF rule behaviour under the previous plugin, not the serving plane (`LIMITATIONS.md:1-8`).

### Inferences
- A library that keeps "one resource per stream" inherits a clean authorization and revocation model. Multi-resource support would touch the registry (one `ResourceName` per session, `internal/xds/auth.go:362-365`), the response budget, the NACK resolver and the lease model.
- CA rotation is the limitation most likely to matter to every consumer, since the CA is inlined into proxy configuration that the server does not own.

### Gaps
- The repo states no plan or owner for the watch-partition and CA-rotation items beyond "follow-up".
- `docs/content/explanation/known-limitations.md` was only searched, not read in full; it showed no serving-plane entries in the search.

## 13. Proposed extraction seam (concepts and responsibilities only)

### Takeaway
The generic part needs five things from a consumer: resource content per key, a way to make the bytes differ per tag, an authorization decision with a capacity hint, change notifications (publish, withdraw, revoke), and the proxy-side configuration. Everything else in sections 3 to 9 can live in the library unchanged in behaviour.

### Cited Findings (what the existing code already isolates)
- **Content per key.** The store takes a key, a content version, a resource name and one resource, and keeps only metadata plus one decoded copy (`internal/xds/store.go:296-320`, `store.go:501-513`). The key is the stable `<namespace>/<name>`, deliberately not the resource name, so it "survives a UID change" (`store.go:296-300`).
- **Byte perturbation per tag.** The only resource-type knowledge in the store is decoding the Wasm config and appending the tag to the VM ID (`store.go:113-154`). A resource that "cannot carry a tag" is refused at publish time (`store.go:111-112`; test `internal/xds/store_test.go:552`).
- **Authorization decision.** The server asks four questions: may this identity have this resource; which content key does this resource belong to; how many pods does this identity and its namespace have, and is it granted anything; which single resource is this identity granted (`internal/xds/server.go:77`, `server.go:345`, `server.go:749`, `server.go:866`). The registry additionally asks for a full refresh before each revalidation pass (`internal/xds/auth.go:520-522`).
- **Revocation push.** The index calls one function with a resource name to close live streams (`internal/xds/authorize.go:89-92`; `internal/xds/deps.go:90-93`).
- **Lifecycle calls from the consumer.** `Replace`, `DeleteEngine`, `Authz.Refresh`, `Authz.RevokeEngine`, readiness success or failure, and two metric setters (`internal/controller/publication_controller.go:149`, `publication_controller.go:266-275`, `publication_controller.go:283`, `publication_controller.go:412-418`).
- **Identity.** A fixed struct of namespace, name, ServiceAccount UID and optional pod UID (`internal/xds/auth.go:61-69`); the pod UID keys the per-pod cap and the response budget (`internal/xds/server.go:356`, `server.go:763-768`).
- **Resource-name shape.** Validated by prefix and length before authorization (`internal/xds/server.go:705-709`); the name format is single-sourced because it is "load-bearing on both sides of the trust boundary" (`internal/ecds/render/render.go:611-617`).
- **Proxy-side configuration.** Rendered by the consumer from the advertised address, the CA and a default config (`internal/controller/engine_controller_envoyfilter.go:365-462`).

### Inferences

Smallest set a consumer would supply:
1. **Resource source.** For each content key: resource name, content version (an opaque string that is equal exactly when the bytes are equal on every replica), and the resource. Plus "this key is withdrawn".
2. **Tag carrier.** Given a resource and a tag string, return the resource with different bytes and the same meaning. Required because of quirk 1 in section 3. For a Wasm filter this is the VM ID; a consumer of another filter type must name an inert field or the library cannot guarantee NACK recovery.
3. **Authorization decision.** Identity plus resource name gives allow or deny, the content key, and optionally a capacity hint (how many proxies share this identity) for stream caps and the response budget. Without the hint the library must fall back to flat per-identity caps.
4. **Revocation signal.** "This resource's authorization changed" so the library closes live streams at once; and an optional "refresh now" the library calls before periodic revalidation.
5. **Proxy-side configuration.** The library can generate or document the `config_discovery` block and GoogleGrpc service; the consumer attaches it (EnvoyFilter or other) and supplies the default config and type URLs.

What stays in the library:
- TLS listener, ALPN dispatch, HTTP/2 hardening, connection pools, pre-body admission, request framing, write deadlines.
- TokenReview authentication, cache, failure limiter, slots and permits, revalidation, stream lifetime, close causes and statuses.
- Single-resource request validation, node pinning, ACK normalization, response budget.
- Tag store, leases, delivery records, NACK backoff and stream reset.
- Certificate watcher, CA source, expiry reporting.
- The generic metrics and the generic readiness checks.
- The Envoy client model and conformance tests.

What stays in the consumer:
- Who is authorized for what (CKO: Engine to Gateway to Pod to ServiceAccount, `internal/xds/authorize.go:161-279`).
- Rendering, content hashing and size budgeting (`internal/ecds/render`).
- Leader acceptance, deterministic reconstruction and its readiness gate (`internal/controller/publication_controller.go`, `internal/xds/readyz.go`).
- The asset route and module cluster (`internal/xds/listener.go:1168-1260`).
- NetworkPolicy and proxy attachment objects.
- Resource naming.

Design tensions to resolve when planning:
- **Authenticator pluggability.** CKO hard-wires TokenReview and ServiceAccount identity. "Any operator beside Istio" fits that, but the per-pod controls depend on pod-bound tokens exposing a pod UID (`internal/xds/auth.go:45-47`, `auth.go:313-315`).
- **controller-runtime dependency.** The generic code uses it only for `certwatcher` (`internal/xds/listener.go:47`) and the Runnable method shape; the `client.Reader` use is all in `authorize.go`.
- **Asset serving on the same port.** The connection pool's "protected" rank and `serveAsset` are woven into the listener (`internal/xds/listener.go:229-234`, `listener.go:1035-1048`); a library must either keep a generic "other HTTP handler" slot or drop HTTP/1.1 dispatch.
- **Metric prefix and logger names** are hard-coded (`internal/xds/metrics.go:64-149`; `internal/xds/deps.go:88-101`).
- **Hard-coded constants** (section 8) such as `podStreamCap` encode an Envoy-per-pod assumption.

### Gaps
- Whether one tag-carrier hook can be made safe for arbitrary filter types is UNVERIFIED: the repo only demonstrates it for Wasm, where changing the VM ID has runtime meaning beyond changing bytes. What that costs a proxy (for example a new VM per tag) is not documented in the repo.
- The repo contains no second consumer, so every "generic" classification above is a reading of one implementation, not a demonstrated reuse.
