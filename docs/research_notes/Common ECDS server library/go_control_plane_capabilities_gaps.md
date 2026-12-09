# go-control-plane v0.15.0 as the foundation of a higher-level xDS (ECDS/SDS) server library: capabilities, gaps, sharp edges, stability

Research date: 2026-12-08. Primary source: local module source, cited as `gcp@v0.15.0: path:line` (= `go-control-plane@v0.15.0`, i.e. `github.com/envoyproxy/go-control-plane@v0.15.0`, released 2026-12-02 and the latest release). Main-only code is cited as `gcp@bb8feea8b6: path:line` (= `go-control-plane@bb8feea8b6`, upstream `main` cloned 2026-12-08). `envoy@v1.40.0` = the `github.com/envoyproxy/go-control-plane/envoy` sub-module. "CKO" = the example consumer `coraza-kubernetes-operator/internal/xds` (read-only, checkout 537838d). Other control planes are cited from read-only clones taken 2026-12-08 as `repo@rev: path:line`: `istio@a68857f046`, `cilium@282a1186b9`, `kuma@6d104ccd97`, `envoy-gateway@4b0f61cdba`, `kgateway@bb9b486bbd`, `envoy@b45fd5c1`. Contour and Consul had no local clone and are cited by URL. Remote facts come from the GitHub API on 2026-12-08; issue and PR numbers refer to `envoyproxy/go-control-plane` unless another repository is named. Anything not checked against a source is marked UNVERIFIED. Statements under "Inferences" are my reading of cited code, not behaviour I executed (no builds or tests were run).

**Currency of v0.15.0 against main (`diff -r pkg/`, v0.15.0 versus bb8feea8b6).** Only four non-test files differ: `pkg/cache/types/types.go`, `pkg/cache/v3/linear.go`, `pkg/cache/v3/resource.go`, `pkg/server/stream/v3/subscription.go`. `pkg/cache/v3/cache.go`, `simple.go`, `snapshot.go`, `status.go`, `mux.go`, all of `pkg/server/sotw`, `pkg/server/delta`, `pkg/server/rest`, `pkg/server/v3`, `pkg/server/config` and `pkg/log` are byte-identical, so every `gcp@v0.15.0` line reference to those files is also valid on main. The main-only changes are listed at the end of section 1.

## 1. What go-control-plane provides (features, each with code reference)

### Takeaway
go-control-plane is about 4,500 lines of non-generated library code that gives three things: a gRPC stream state machine for SotW and delta xDS (plus a unary Fetch handler), three in-memory caches (Snapshot, Linear, Mux), and nine synchronous callbacks. Everything about the gRPC server itself (listener, TLS, interceptors, service registration, limits) is left to the caller, and the server/cache never look at `error_detail`.

### Cited Findings

**Scope statement**
- The README says the project "does not attempt to be a full scale control plane"; it provides an "API Server" and a "Configuration Cache", and "It is the responsibility of the consumer of this library to populate the cache as well as invalidate it" — `gcp@v0.15.0: README.md` (Scope section); [README](https://github.com/envoyproxy/go-control-plane/blob/main/README.md).
- Library size: `pkg/cache/v3` + `pkg/server/**` + `pkg/log` + `pkg/resource` total roughly 4,500 non-test lines (file listing with `wc -l` over `gcp@v0.15.0: pkg/`).

**State-of-the-world (SotW) server**
- `sotw.NewServer(ctx, cw cache.ConfigWatcher, callbacks, opts...)` — needs only a `ConfigWatcher`, not a full cache — `gcp@v0.15.0: pkg/server/sotw/v3/server.go:52-61`.
- One goroutine per stream reads `Recv()` into a channel (`server.go:206-227`); the stream loop uses `reflect.Select` over `ctx.Done`, the request channel and one response channel per type URL (`pkg/server/sotw/v3/xds.go:66`, `pkg/server/sotw/v3/watches.go:43-61`).
- Each request creates a new buffered channel of capacity 1 and calls `cache.CreateWatch(req, subscription, responder)` — `xds.go:133-134`.
- The node is remembered from the first request and copied onto later requests that omit it — `xds.go:87-91`.
- Nonces are a per-stream counter formatted base-10 — `server.go:147`. A request whose `response_nonce` differs from the last nonce sent for that type is ignored — `xds.go:112-120`.
- Ordered ADS: `sotw.WithOrderedADS()` (`server.go:65-69`) switches ADS streams to a single shared response channel of capacity `types.UnknownType` (12) — `pkg/server/sotw/v3/ads.go:16`; the code comment says "there is no longer back pressure per resource" and a response can be dropped — `ads.go:18-24`.
- v0.15.0 drops a queued response whose resources no longer match the current subscription — `server.go:137-139,161-195`.

**Delta server**
- `delta.NewServer(ctx, config cache.ConfigWatcher, callbacks, opts...)` — `gcp@v0.15.0: pkg/server/delta/v3/server.go:79-92`.
- All types on a stream share one muxed response channel of capacity `2 × types.UnknownType` (24) — `pkg/server/delta/v3/watches.go:20-28`; the channel is closed when the stream ends — `watches.go:31-37`.
- The delta server does **not** compare `response_nonce`: the nonce is generated and stored (`server.go:123-124,145`) and never read again (grep for `nonce` in `pkg/server/delta/v3`).
- Per-type `stream.Subscription` tracks subscribe/unsubscribe and `initial_resource_versions` — `server.go:231-248`, `pkg/server/stream/v3/subscription.go:118-189`.

**REST / unary Fetch**
- `rest.NewServer(config cache.ConfigFetcher, callbacks)` and `Fetch` — `gcp@v0.15.0: pkg/server/rest/v3/server.go:38-65`.
- `HTTPGateway.ServeHTTP` maps `/v3/discovery:*` paths (including `:secrets` and `:extension_configs`) to Fetch, returns 304 on `SkipFetchError`, 500 on any other error — `pkg/server/v3/gateway.go:38-98`, paths at `pkg/resource/v3/resource.go:41-50`.
- docs call REST "*(This will soon be deprecated)*" — `gcp@v0.15.0: docs/server.md` ("Current support" list).
- `LinearCache.Fetch` is "not implemented" — `pkg/cache/v3/linear.go:653-655`.

**Combined server, ADS versus per-type, registering one service**
- `server.Server` embeds twelve generated service interfaces (EDS, LEDS, CDS, RDS, SRDS, VHDS, LDS, ADS, SDS, RTDS, ECDS, RLS-config) plus `rest.Server`, `sotw.Server`, `delta.Server` — `gcp@v0.15.0: pkg/server/v3/server.go:45-62`.
- `NewServer(ctx, cache.Cache, callbacks, opts...)` builds all three; `NewServerAdvanced(rest, sotw, delta)` composes caller-built ones — `server.go:169-178`.
- Per-type handlers only pass a default type URL: `StreamExtensionConfigs` → `StreamHandler(stream, resource.ExtensionConfigType)` (`server.go:222-224`), `StreamSecrets` (`214-216`), `DeltaExtensionConfigs` (`347-349`), `DeltaSecrets` (`339-341`), `FetchExtensionConfigs`/`FetchSecrets` (`293-299`, `277-283`). ADS passes `resource.AnyType` (`""`) (`190-192`, `315-317`).
- `StreamHandler(stream, typeURL)` and `DeltaStreamHandler(stream, typeURL)` are exported and accept any type URL — `server.go:186-188,311-313`.
- go-control-plane never creates or registers on a `grpc.Server`. Registration is the generated function, e.g. `RegisterExtensionConfigDiscoveryServiceServer(s grpc.ServiceRegistrar, srv ExtensionConfigDiscoveryServiceServer)` — `envoy@v1.40.0: service/extension/v3/config_discovery_grpc.pb.go:119`; `RegisterSecretDiscoveryServiceServer` — `envoy@v1.40.0: service/secret/v3/sds_grpc.pb.go:115`. Registering only ECDS or only SDS is therefore one call with the `server.Server` value.
- That generated registration exposes all three RPCs of the service (Stream, Delta, Fetch) — `envoy@v1.40.0: service/extension/v3/config_discovery_grpc.pb.go:88-92`. CKO needed a hand-written `grpc.ServiceDesc` to expose only `StreamExtensionConfigs` — `coraza-kubernetes-operator/internal/xds/server.go:225-251`.
- The only registration helper in the module, `test.RegisterServer`, registers ADS, EDS, CDS, RDS, SRDS, VHDS, LDS, SDS, RTDS and LEDS but **not** ECDS — `gcp@v0.15.0: pkg/test/v3/register.go:38-50`.
- On a per-type stream a request with a non-empty `type_url` is used as-is; only an empty one is replaced by the default — `pkg/server/sotw/v3/xds.go:93-100,108`; delta: `pkg/server/delta/v3/server.go:219-228`.

**Callbacks (every hook and what it receives)**
- `server.Callbacks` = `rest.Callbacks` + `sotw.Callbacks` + `delta.Callbacks`; "The callbacks are invoked synchronously" — `gcp@v0.15.0: pkg/server/v3/server.go:64-70`. `CallbackFuncs` lets a caller set only some — `server.go:73-166`. A nil `Callbacks` is tolerated (`sotw/v3/server.go:154`, `xds.go:34,102`).

| Hook | Receives | Can stop the stream | When / notes | Reference |
|---|---|---|---|---|
| `OnStreamOpen(ctx, streamID, typeURL) error` | gRPC stream context, per-protocol stream ID, default type URL (`""` for ADS) | yes (error ends stream; `OnStreamClosed` still runs) | before any request is read | `pkg/server/sotw/v3/server.go:39-41`, `xds.go:32-38` |
| `OnStreamRequest(ctx, streamID, *DiscoveryRequest) error` | stream context, the request **pointer later handed to the cache** | yes | after node/type-URL defaulting, **before** the stale-nonce check and before `CreateWatch` | `server.go:44-46`, `xds.go:102-134` |
| `OnStreamResponse(ctx, streamID, req, *DiscoveryResponse)` | the **response's** context (not the stream's), the watch's request, the response with nonce set | no (no return value) | immediately before `stream.Send` | `server.go:47-48,153-158` |
| `OnStreamClosed(ctx, streamID, *core.Node)` | stream context, last node seen (an empty `&core.Node{}` if no request arrived) | — | deferred on every exit; the returned error is not passed | `server.go:42-43,198-203`, `xds.go:25,32` |
| `OnDeltaStreamOpen(ctx, streamID, typeURL) error` | as SotW | yes | — | `pkg/server/delta/v3/server.go:27-29,170-174` |
| `OnStreamDeltaRequest(ctx, streamID, *DeltaDiscoveryRequest) error` | stream context, request pointer | yes | called **before** node and type URL are defaulted | `delta/v3/server.go:32-34,205-226` |
| `OnStreamDeltaResponse(ctx, streamID, req, resp)` | **stream** context | no | before `Send` | `delta/v3/server.go:35-36,125-129` |
| `OnDeltaStreamClosed(ctx, streamID, *core.Node)` | stream context, last node | — | deferred | `delta/v3/server.go:30-31,105-110` |
| `OnFetchRequest(ctx, req) error` | unary context | yes | — | `pkg/server/rest/v3/server.go:31-33,48-52` |
| `OnFetchResponse(req, resp)` | no context | no | — | `rest/v3/server.go:34-35,61-63` |

- The SotW `OnStreamResponse` context is whatever the cache stored on the response: `context.Background()` for a response produced inside `CreateWatch` (`pkg/cache/v3/simple.go:489`), or the context the caller passed to `SetSnapshot` (`simple.go:308,338,668`); for `LinearCache` it is `context.Background()` (`pkg/cache/v3/status.go:121`).
- Stream IDs come from two independent counters, one in the SotW server and one in the delta server — `pkg/server/sotw/v3/server.go:101-102`, `pkg/server/delta/v3/server.go:45-46`.
- There is no hook for: ACK, NACK, send failure, watch creation/cancellation, or the reason a stream ended (interface definitions above).

**Caches**
- Interfaces: `ConfigWatcher{CreateWatch(*Request, Subscription, chan Response) (cancel func(), err error); CreateDeltaWatch(...)}`, `ConfigFetcher{Fetch}`, `Cache` = both — `gcp@v0.15.0: pkg/cache/v3/cache.go:74-111`. Neither watch method receives a `context.Context`.
- `Subscription` (what the server tells the cache about the client): `ReturnedResources()`, `SubscribedResources()`, `SubscribedPrefixes()`, `IsWildcard()` — `cache.go:43-67`.
- `SnapshotCache`: one `ResourceSnapshot` per node key; `SetSnapshot(ctx, node, snapshot)`, `GetSnapshot`, `ClearSnapshot`, `GetStatusInfo`, `GetStatusKeys` — `pkg/cache/v3/simple.go:71-93`. Constructor `NewSnapshotCache(ads bool, hash NodeHash, logger, opts...)` — `simple.go:163-165`; nil logger becomes a no-op logger — `simple.go:168-170`. Option `WithReuseUnchangedResources()` (new in v0.15.0) — `simple.go:126-139`.
- `ResourceSnapshot` is an interface (`GetVersion`, `GetResourcesAndTTL`, `GetResources`, `ConstructVersionMap`, `GetVersionMap`), so a caller can supply its own snapshot type — `simple.go:35-58`. The stock `Snapshot` is a fixed array indexed by `types.ResponseType` — `pkg/cache/v3/snapshot.go:28-46`.
- `LinearCache`: one type URL, one shared collection for all nodes, an internal monotonically increasing version with optional prefix; `UpdateResource`, `DeleteResource`, `UpdateResources`, `SetResources` (returns `error` since v0.15.0), `GetResources`, `Num*` counters — `pkg/cache/v3/linear.go:60-92,102-142,397-475,659-701`. It rejects a request for another type URL — `linear.go:496-498,544-546`. It supports `prefix/*` glob subscriptions — `linear.go:147-157,218-245`.
- `MuxCache`: routes by a caller-supplied `Classify(*Request) string` / `ClassifyDelta`; returns an error when no cache matches — `pkg/cache/v3/mux.go:28-65`.
- No other cache implementation exists in v0.15.0 or on `main` (file list of `pkg/cache/v3`: `cache.go cached_resource.go linear.go mux.go order.go resource.go resources.go simple.go snapshot.go status.go` plus tests; `main` adds only `linear_wildcard_test.go`) — [pkg/cache/v3 on main](https://github.com/envoyproxy/go-control-plane/tree/main/pkg/cache/v3).
- Pre-built responses: `PassthroughResponse` and `DeltaPassthroughResponse` let a custom `ConfigWatcher` send a ready `DiscoveryResponse` — `cache.go:247-281`.
- Marshalled responses are memoised per `RawResponse` — `cache.go:314-340`.

**Node hashing**
- `NodeHash{ID(node *core.Node) string}`; `IDHash` returns `node.GetId()` (empty string for nil) — `gcp@v0.15.0: pkg/cache/v3/status.go:26-43`. The hash receives only the node message, no context and no peer.

**StatusInfo**
- Per node key: `GetNode()`, `GetNumWatches()`, `GetNumDeltaWatches()`, `GetLastWatchRequestTime()`, `GetLastDeltaWatchRequestTime()` — `pkg/cache/v3/status.go:45-61`. Nothing about versions sent, ACKed or NACKed.

**Server options**
- `config.Opts` has exactly: `Ordered bool`, `Logger`, and two unexported legacy-wildcard switches — `gcp@v0.15.0: pkg/server/config/config.go:7-18`. Options: `sotw.WithOrderedADS`, `sotw.WithLogger`/`delta.WithLogger`, `DeactivateLegacyWildcard`, `DeactivateLegacyWildcardForTypes` — `pkg/server/sotw/v3/server.go:63-94`, `pkg/server/delta/v3/server.go:53-76`.
- There is **no** "distinct resource types" option upstream (grep `distinct` in `pkg/server` and `pkg/cache` finds only prose). That option exists in Kuma's fork: its single extra commit is "fix(xds): force push EDS after CDS in delta and define distinctTypes" and touches `pkg/server/config/config.go` — [compare envoyproxy:v0.14.0...kumahq:v0.14.0-kong-1](https://github.com/kumahq/go-control-plane/compare/envoyproxy:v0.14.0...v0.14.0-kong-1).
- `delta.WithOrderedADS` is named in the package doc (`pkg/server/config/doc.go:15-17`) but no such function exists in `pkg/server/delta/v3/server.go`; delta ordering is driven by the cache's `ads` flag instead — `pkg/cache/v3/simple.go:401-413`.

**Resource TTL / heartbeat**
- `types.ResourceWithTTL{Resource, TTL *time.Duration}` — `gcp@v0.15.0: pkg/cache/types/types.go:14-18`; `NewSnapshotWithTTLs` — `pkg/cache/v3/snapshot.go:67-82`.
- SotW: a resource with a TTL is wrapped in `envoy.service.discovery.v3.Resource`; a heartbeat sends the wrapper without the body — `pkg/cache/v3/cache.go:458-498`.
- `NewSnapshotCacheWithHeartbeating(ctx, ads, hash, logger, interval, opts...)` runs a ticker that takes the cache-wide write lock and re-sends TTL resources to every open SotW watch — `pkg/cache/v3/simple.go:186-285`. Integration test: `pkg/integration/ttl_integration_test.go:36-117`.
- Delta responses carry no TTL (`discovery.Resource{Name, Resource, Version}` only) — `cache.go:364-382`; tracked by open issue [#421](https://github.com/envoyproxy/go-control-plane/issues/421) and open PR [#1605](https://github.com/envoyproxy/go-control-plane/pull/1605).

**`xdstp://`**
- No code parses `xdstp://` names (case-insensitive grep for `xdstp` over `gcp@v0.15.0: pkg/`, `docs/`, `README.md` returns nothing). The only related feature is a literal `"/*"` suffix treated as a prefix subscription — `pkg/server/stream/v3/subscription.go:6-7,86-88,151-154`; `LinearCache` honours it (`linear.go:218-245`), `simple.go` never reads `SubscribedPrefixes`.

**Wildcard handling (SotW and delta)**
- Legacy wildcard: an empty first request is wildcard until a name or `"*"` appears — `pkg/server/stream/v3/subscription.go:35-56,69-116,127-145`.
- Explicit `"*"` subscribe and unsubscribe — `subscription.go:147-162`.
- Unsubscribing a named resource while wildcard marks it with an empty version so the cache re-sends or removes it — `subscription.go:170-180`.
- The first wildcard delta request is answered even if empty — `pkg/cache/v3/simple.go:705`, `pkg/cache/v3/linear.go:550-552`.
- Legacy wildcard can be turned off per server or per type — `pkg/server/config/config.go:27-65`.

**Resource types, opaque and custom types**
- Twelve known types: Cluster, Endpoint, LbEndpoint, Listener, Route, ScopedRoute, VirtualHost, Secret, Runtime, ExtensionConfig, RateLimitConfig, FilterChain — `gcp@v0.15.0: pkg/cache/types/types.go:45-59`; type URLs at `pkg/resource/v3/resource.go:16-37`.
- A resource is any `proto.Message` — `types.go:9-12`. Its name is `GetClusterName()` for `ClusterLoadAssignment`, otherwise `GetName()` if present, otherwise `""` — `pkg/cache/v3/resource.go:97-107`. Marshalling is `proto.MarshalOptions{Deterministic: true}` — `resource.go:145-148`; the delta version is the SHA-256 of those bytes — `resource.go:300-306`.
- `TypedExtensionConfig` (ECDS) and `Secret` (SDS) are stored and sent as opaque messages: neither is inspected for references (`resource.go:160-205` handles Cluster, Listener, ScopedRoute, FilterChain only) and neither is a "referenced" type in `Snapshot.Consistent()` (`pkg/cache/v3/snapshot.go:100-104`).
- Neither type is "full state" in SotW; only Cluster and Listener are — `resource.go:109-125`.
- `NewSnapshot` rejects an unknown type URL ("unknown resource type") — `snapshot.go:55-59`. A request to make the stock snapshot accept custom types was closed as not planned on 2026-11-07 — [#1471](https://github.com/envoyproxy/go-control-plane/issues/1471).
- Custom type URLs do work through a custom `ResourceSnapshot` (`simple.go:35-58`), through `LinearCache` (any type URL, `linear.go:124`), or through a custom `ConfigWatcher`; Kuma uses `StreamHandler` this way — [#433](https://github.com/envoyproxy/go-control-plane/issues/433).
- CKO stores a custom `proto.Message` that renders the real `TypedExtensionConfig` lazily in `ProtoReflect()` — `coraza-kubernetes-operator/internal/xds/store.go:156-183,286-295`.

**Logging**
- `log.Logger{Debugf, Infof, Warnf, Errorf}` (printf-style), `LoggerFuncs`, no-op `DefaultLogger`, `NewTestLogger(testing.TB)` — `gcp@v0.15.0: pkg/log/log.go:19-66`, `pkg/log/default.go:7-26`, `pkg/log/test.go:5-38`.
- The cache logs the opening of every delta watch at Info — `pkg/cache/v3/simple.go:722-726`; `LinearCache` logs every tracked watch at Info — `linear.go:587,597`.

**Test helpers and integration harness**
- `pkg/test`: `RunManagementServer`, `RunManagementGateway`, `RunAccessLogServer` (plaintext `grpc.NewServer`, keepalive, `MaxConcurrentStreams(1000000)`, `GracefulStop` on context end) — `gcp@v0.15.0: pkg/test/server.go:21-118`.
- `pkg/test/v3`: counting `Callbacks` (`callbacks.go:13-110`), `RegisterServer` (`register.go:38-50`), an access-log service (`accesslog.go`).
- `pkg/test/resource/v3`: `MakeExtensionConfig` (`resource.go:573`), `MakeSecrets` (`secret.go:100`), `TestSnapshot.Generate` (`resource.go:767`).
- `pkg/test/main`: an end-to-end driver that starts a real `envoy` binary and pushes snapshots; modes `ADS, xDS, REST, DELTA, DELTA-ADS`, flags for `-tls` (SDS) and `-extension` — `pkg/test/main/main.go:71-157`, `pkg/test/main/README.md`.
- `pkg/client/sotw/v3`: a programmatic SotW ADS client with `InitConnect`, `Fetch`, `Ack`, `Nack(message)` — `pkg/client/sotw/v3/client.go:39-51,75,124-133`. No delta client.
- Constructors `cache.NewTestRawResponse` / `NewTestRawDeltaResponse` — `pkg/cache/v3/cache.go:283-312`.
- `goleak` is used in one server test — `pkg/server/v3/delta_test.go:16,397`.
- Integration with the xDS conformance test suite is an open issue since 2022 — [#605](https://github.com/envoyproxy/go-control-plane/issues/605).

**On main but not in v0.15.0 (bb8feea8b6, 26 commits after the release)**
- No interface change: `ConfigWatcher.CreateWatch`/`CreateDeltaWatch` are unchanged — `gcp@bb8feea8b6: pkg/cache/v3/cache.go:86,98`. No new server or cache option (the `config`, `sotw`, `delta` and `simple.go` files are identical).
- `types.ResponseType` is reordered: `ExtensionConfig` moves from ordinal 9 to ordinal 4, between `Listener` and `Route`, with the rule "A type goes after whatever makes Envoy subscribe to it … Place a new type by that rule rather than appending it here" — `gcp@bb8feea8b6: pkg/cache/types/types.go:45-64` versus `gcp@v0.15.0: pkg/cache/types/types.go:45-59` (#1566). This changes the ordered-ADS send order for ECDS and the index of ECDS in `Snapshot.Resources`.
- Delta re-subscription: a name, prefix or `"*"` listed in `resource_names_subscribe` on a later request now has its returned version cleared, so the cache sends it again even if unchanged; the first request of a stream is exempt — `gcp@bb8feea8b6: pkg/server/stream/v3/subscription.go:118-126,130-188` (#1593).
- `LinearCache`: wildcard watches that are in sync compare only the modified names (`wildcardWatch.synced`), and watch counting uses a map so `NumCacheWatches` cannot go negative — `gcp@bb8feea8b6: pkg/cache/v3/linear.go:51-57,94-97,283-306,685,801` (#1590, #1600).
- `Consistent()` reference collection ignores empty route names of scoped routes with inline route configuration — `gcp@bb8feea8b6: pkg/cache/v3/resource.go:279-296` (#1578, #1607).
- Module requirements move to `go 1.26.11` and `grpc v1.85.0` — `gcp@bb8feea8b6: go.mod:3,17` (#1601, #1582).
- `docs/` and `README.md` are identical to v0.15.0; `CHANGELOG.md` was rewritten in Keep-a-Changelog form with entries for 0.11.1 to 0.15.0 — `gcp@bb8feea8b6: CHANGELOG.md:1-16`.
- None of the main-only changes touches NACK handling, `ClearSnapshot`, the SnapshotCache response logic or any gap in section 2.

### Inferences
- The narrowest dependency a library can take is `sotw.NewServer`/`delta.NewServer` with its own `cache.ConfigWatcher` (two methods) and `PassthroughResponse`; the widest is `server.NewServer` + `SnapshotCache`. CKO took the wide one and then had to steer the cache by rewriting requests (section 3).
- Because a per-type stream accepts any `type_url`, an ECDS-only or SDS-only library must reject other type URLs itself (in `OnStreamRequest`/`OnStreamDeltaRequest`), otherwise a client of the ECDS service can open watches for arbitrary type-URL strings, each costing a channel, a select case and a cache watch (`xds.go:108,130-142`).
- A library that tracks streams by ID must key by (protocol, ID), since SotW and delta counters both start at 1.
- `OnStreamDeltaRequest` sees requests without the node filled in after the first one; `OnStreamRequest` sees it filled. A shared authorisation hook must not assume the node is present in delta.
- Exposing only the stream RPC (as CKO did) is the simplest way to avoid having to secure Fetch and Delta separately.

### Gaps
- I did not run the integration harness or any test; all behaviour statements are from reading code.
- `pkg/conversion`, `pkg/wellknown` and the `xdsmatcher` module were not reviewed (not relevant to serving ECDS/SDS).

## 2. Verified gaps: what go-control-plane leaves entirely to the user

### Takeaway
For every item on the list below, v0.15.0 has either nothing or only a narrow building block. The evidence is a grep of all non-test files under `pkg/` and `internal/` for `credentials`, `tls.`, `peer.`, `prometheus`, `otel`, `interceptor`, `MaxRecvMsgSize`, `MaxSendMsgSize`, `proto.Size`, `Validate()`, `health`, `GracefulStop`, `ErrorDetail`: the only hits are in `pkg/test/server.go`, `internal/example/server.go`, `pkg/test/main/main.go` and `pkg/client/sotw/v3/client.go`.

### Cited Findings

| Concern | What exists in v0.15.0 | Evidence |
|---|---|---|
| TLS and listener management | Nothing in the library. Only the test helper and the example create a plaintext `grpc.NewServer` and a TCP listener. | `gcp@v0.15.0: pkg/test/server.go:59-94`, `internal/example/server.go:84,129`; only `tls` reference is a test HTTP client with `InsecureSkipVerify` at `pkg/test/main/main.go:323` |
| Peer authentication | Nothing. The only place to reject a peer is `OnStreamOpen`/`OnDeltaStreamOpen`, which get the gRPC stream context. | `pkg/server/sotw/v3/xds.go:34-38`, `pkg/server/delta/v3/server.go:170-174` |
| Authorisation of resource names per client | Nothing. The cache key is `hash.ID(request.GetNode())`, a client-supplied value, and any name in that node's snapshot is returned. | `pkg/cache/v3/simple.go:448,631-638`, `pkg/cache/v3/status.go:35-41` |
| Stream admission limits, per-client quotas | Nothing. `streamCount` is only an ID generator. The test helper sets `MaxConcurrentStreams` to 1,000,000. | `pkg/server/sotw/v3/server.go:101-102`, `xds.go:23`, `pkg/test/server.go:25,66` |
| Rate limiting of requests or responses | Nothing. A maintainer wrote "there is no way to plug in server side rate limiter ATM" (2020) and in 2024 pointed to Envoy's client-side rate limiter instead. | [#46](https://github.com/envoyproxy/go-control-plane/issues/46), [#962](https://github.com/envoyproxy/go-control-plane/issues/962) |
| Metrics | Nothing (no Prometheus or OpenTelemetry import). Only `StatusInfo` and `LinearCache.Num*` getters. | `pkg/cache/v3/status.go:45-61`, `pkg/cache/v3/linear.go:657-701`; root `go.mod` has no metrics dependency |
| NACK detection surfaced to the user | Nothing. `ErrorDetail` is not read anywhere in `pkg/server` or `pkg/cache`. The question was raised and went stale; a PR adding `OnStreamResponseNacked` was closed unmerged. | grep; [#582](https://github.com/envoyproxy/go-control-plane/issues/582), [#794](https://github.com/envoyproxy/go-control-plane/pull/794) |
| NACK retry or backoff | Nothing. The snapshot cache re-sends at once (section 3). | `pkg/cache/v3/simple.go:604-638`; [#962](https://github.com/envoyproxy/go-control-plane/issues/962) |
| Resource validation before sending | Nothing. No call to the generated `Validate()` methods; a user asking how to validate before `SetSnapshot` got no answer. | grep; [#564](https://github.com/envoyproxy/go-control-plane/issues/564) |
| Message size checks | Nothing. No `proto.Size`, no gRPC size option in the library. | grep; CKO sets `grpc.MaxRecvMsgSize`/`MaxSendMsgSize` itself at `coraza-kubernetes-operator/internal/xds/listener.go:169-172` |
| Multi-tenancy isolation between node IDs | Nothing. `NodeHash` sees only the node message; a status entry is created for any node ID that sends a request. | `pkg/cache/v3/status.go:26-30`, `pkg/cache/v3/simple.go:453-457` |
| Graceful shutdown and draining | Only: cancelling the context given to `NewServer` makes every stream loop return `nil`. No drain, no per-stream close API. | `pkg/server/sotw/v3/xds.go:70-71`, `ads.go:47-48`, `pkg/server/delta/v3/server.go:178-179`; CKO comment "go-control-plane has no public close-stream API" at `coraza-kubernetes-operator/internal/xds/server.go:441-443` |
| Readiness | Nothing (no health service, no "cache populated" signal). `GetSnapshot` returning an error is the only probe. | `pkg/cache/v3/simple.go:424-434` |
| Snapshot consistency checks | `Snapshot.Consistent()` checks only EDS names against CDS and RDS names against LDS/SRDS/FCDS. It is not called by `SetSnapshot`. ECDS and SDS references are not checked. | `pkg/cache/v3/snapshot.go:84-131`, `pkg/cache/v3/resource.go:159-205`, `simple.go:288-317` |

- CKO's `internal/xds` package is about 6,900 non-test lines over 13 files (auth, authorize, limits, listener, metrics, readyz, delivery, certexpiry, store, server …), measured with `wc -l` — `coraza-kubernetes-operator/internal/xds/*.go`.
- kgateway built the same categories on top: xDS auth metrics (`auth_rq_total` …), authenticators passed to its gRPC options, a NACK-logging callback, and a cache wrapper — `kgateway@bb9b486bbd: pkg/kgateway/setup/controlplane.go:51,327,341`, `pkg/kgateway/setup/envoy_error.go:60,131`, `pkg/kgateway/setup/cache_watch_policy.go:39`.
- Envoy Gateway adds its own gRPC keepalive and randomised `MaxConnectionAge` around the server — `envoy-gateway@4b0f61cdba: internal/xds/runner/runner.go:75,128-131`.

### Inferences
- Unauthenticated clients can grow `cache.status` without bound by sending requests with fresh node IDs: entries are created in `CreateWatch` (`simple.go:453-457`) and removed only by `ClearSnapshot` (`simple.go:437-443`). A library must either authenticate before the first request reaches the cache or replace the node ID with a server-chosen key.
- `grpc.Server.GracefulStop` alone will not finish, because xDS streams are long-lived; a library must first cancel the server context (streams then end with an OK status) or cancel each stream itself.
- The gap list matches what CKO and kgateway each wrote independently, which is the strongest evidence that the list is the right scope for a shared library.

### Gaps
- grpc-go's default message size limits were not checked here (UNVERIFIED: commonly stated as 4 MiB receive, unlimited send).
- I did not check whether Envoy applies a default client-side rate limit to xDS requests; the maintainers' comments imply it must be configured.

## 3. SnapshotCache semantics a library must get right for a single resource type

### Takeaway
With `NewSnapshotCache(false, …)` in SotW, the cache decides purely on the equality of `request.version_info` and the snapshot's version string plus the per-stream "returned resources" map. It has no notion of ACK or NACK: a NACK is just a request with a different version, so the rejected resource is re-sent immediately, in a loop. A missing snapshot leaves the watch open silently; a missing name in an existing snapshot produces an empty response.

### Cited Findings

**Versioning rules**
- SotW version = the string given to `NewSnapshot(version, …)`, one per type — `gcp@v0.15.0: pkg/cache/v3/snapshot.go:50-65,161-171`. It is "opaque and should only be compared for equality" — `pkg/cache/v3/simple.go:36-39`.
- On `SetSnapshot`, an open SotW watch is answered only if the snapshot version differs from the **version in the watch's request** — `simple.go:321-326`. Content is not compared.
- When the version differs, all subscribed resources that exist are returned regardless of whether they changed; the code says "It is currently inefficient as not evaluating known resources intrisic versions, but only the snapshot one" — `simple.go:529-532,618-638`.
- Delta version = SHA-256 of each resource's deterministic encoding, computed lazily in `ConstructVersionMap` — `snapshot.go:178-232`, `pkg/cache/v3/resource.go:300-306`; the snapshot version is only `system_version_info` — `simple.go:805-811`.
- `WithReuseUnchangedResources` reuses a delta version when the same Go pointer is passed under the same name; a resource mutated in place "keeps its previous version, so delta clients don't receive the change" — `simple.go:126-134`, `snapshot.go:234-267`.

**No snapshot for the node**
- SotW: the watch is stored and nothing is sent; the stream stays open — `simple.go:473-476`. Delta: same — `simple.go:697-729`. Fetch: error `missing snapshot for %q`, which the HTTP gateway turns into 500 — `simple.go:852-855`, `pkg/server/v3/gateway.go:89`.

**Snapshot exists but the requested name is not in it**
- SotW, request version ≠ snapshot version (for example the first request, version `""`): a response **with zero resources** and the snapshot's version is sent — `simple.go:604-638,657-662` (no early return for an empty list).
- After the client ACKs that version, the next request has equal versions, nothing is "changed", and the watch is kept open — `simple.go:558-589`.
- If the name later appears under the **same** version string, an open watch is not answered — `simple.go:323-326`.
- Delta: nothing is sent for a non-wildcard subscription to a missing name; the watch stays open — `simple.go:774-803`.
- Envoy rejects an ECDS SotW update that does not contain exactly one resource: `if (resources.size() != 1) { throw … "Unexpected number of resources in ExtensionConfigDS response: {}"` — `envoy@b45fd5c1: source/common/filter/config_discovery_impl.cc:120-126`; [same file on main](https://github.com/envoyproxy/envoy/blob/main/source/common/filter/config_discovery_impl.cc).
- Delta on main only: re-listing a name in `resource_names_subscribe` forces that resource to be sent again — `gcp@bb8feea8b6: pkg/server/stream/v3/subscription.go:180-188`. In v0.15.0 it does not (`gcp@v0.15.0: pkg/server/stream/v3/subscription.go:147-162`).
- With `ads=true` only: if the snapshot has names the request does not list, the request is dropped without a watch ("ADS mode: not responding to request") — `simple.go:537-543,479-484`.

**How ACK and NACK requests are interpreted**
- Server level: only the nonce is checked; a request whose nonce is not the last one sent for that type is skipped — `pkg/server/sotw/v3/xds.go:112-120`. `OnStreamRequest` has already run for it — `xds.go:102-106`.
- The server records the returned resources on the subscription at **send** time, before any ACK — `pkg/server/sotw/v3/server.go:149-151`; delta: `pkg/server/delta/v3/server.go:147`.
- Cache level: `error_detail` is never read. ACK = request whose version equals the snapshot version → no response, watch kept — `simple.go:558-612,497`. NACK = request carrying the previously accepted version (or `""`), which differs → full response again, immediately — `simple.go:604-638,488-494`.
- Maintainers confirm this is intended: "Resource is constantly re-sent if NACKed" was closed as not planned; replies say managed control planes behave the same, that some NACKs succeed on retry, and suggest Envoy-side rate limiting — [#962](https://github.com/envoyproxy/go-control-plane/issues/962). The original report is from 2018 — [#46](https://github.com/envoyproxy/go-control-plane/issues/46).
- kgateway measured the effect as "thousands of responses per second per type" and wraps the cache to park NACKed watches with a retry delay doubling from 1 s to 1 min — `kgateway@bb9b486bbd: pkg/kgateway/setup/cache_watch_policy.go:39-52,133-137`.
- Envoy Gateway reads `req.ErrorDetail` in its own callbacks (SotW and delta) only to log the rejection — `envoy-gateway@4b0f61cdba: internal/xds/cache/snapshotcache.go:256,379`.
- CKO handles it by rewriting the request in `OnStreamRequest` (node ID, `VersionInfo`, `ResourceNames`) so that the cache parks or answers as CKO wants, and by recording the last nonce/version in `OnStreamResponse` — `coraza-kubernetes-operator/internal/xds/server.go:578-618,940-952,1012-1031`.
- Delta: because returned versions are recorded at send time and the cache compares per-resource hashes, a delta NACK produces no re-send; the resource is not sent again until its hash changes — `pkg/server/delta/v3/server.go:147`, `simple.go:751-766,800-803`. Open PR #1605 describes this as needing "NACK recovery" — [#1605](https://github.com/envoyproxy/go-control-plane/pull/1605).
- `LinearCache` SotW also compares against the returned-resources map, so a NACK does not loop, except that a request with an empty `version_info` (or one not starting with the cache's version prefix) always gets a reply, possibly empty — `pkg/cache/v3/linear.go:500-507,262-292`.

**When a response is (re-)sent — SotW, `ads=false`**
- `SetSnapshot` with a version different from the open watch's request version — `simple.go:321-344`.
- A new request whose version differs from the snapshot's (reconnect with a stale version, NACK, or first request) — `simple.go:478-494,604-638`.
- A new request with an equal version that subscribes to a name not yet returned on this stream — `simple.go:573-583,639-650`.
- A heartbeat tick, for resources with a TTL — `simple.go:223-285`.
- Not sent: `SetSnapshot` with an unchanged version string; and "an equal-version republish does not answer" a parked reconnect — `simple.go:323-326`; kgateway note at `kgateway@bb9b486bbd: pkg/kgateway/setup/cache_watch_policy.go:54-63`.
- Every answered watch is deleted; the next watch exists only after the client's next request — `simple.go:342-343`.

**Concurrency and locking of `SetSnapshot`**
- `SetSnapshot` holds the cache-wide write lock and the node's status lock for its whole duration, including the channel sends — `simple.go:288-317`. `CreateWatch` and `CreateDeltaWatch` take the same write lock — `simple.go:450-451,683-684`. Watch cancellation takes the read lock — `simple.go:505-516`.
- A send waits until the channel accepts or the caller's context ends, then returns `context.Canceled` — `simple.go:665-676`.
- On the first send error the loop returns; the snapshot is already stored and remaining watches are not notified — `simple.go:300,333-341,354-366`.
- In unordered SotW each watch has its own capacity-1 channel used once — `pkg/server/sotw/v3/xds.go:133`. In delta and ordered ADS the channel is shared and bounded (24 and 12) — `pkg/server/delta/v3/watches.go:26`, `pkg/server/sotw/v3/ads.go:16`.
- Open PR #1606 (by a maintainer) states two current defects: the delta server closes its shared channel at stream end and a late cache send "panics on the closed channel, and the control plane process stops"; and if the channel is full when a stream ends, `SetSnapshot` blocks holding the lock while the server waits for that lock, "and the whole cache deadlocks" — [#1606](https://github.com/envoyproxy/go-control-plane/pull/1606).
- `ClearSnapshot` deletes the node's status including its open watches without notifying them; "a subsequent SetSnapshot would not trigger any watches" — `simple.go:436-443,303`; open since 2021: [#505](https://github.com/envoyproxy/go-control-plane/issues/505).
- `LinearCache` sends with a plain blocking channel send under its lock, with no context — `pkg/cache/v3/status.go:133-135,176-178`, `linear.go:365-373`.

**Memory held per watch and per node**
- A watch record holds the request pointer (with the node), the response channel and the `Subscription` (maps of subscribed names and of returned name → version) — `pkg/cache/v3/status.go:92-105`, `pkg/server/stream/v3/subscription.go:11-32`.
- A status entry per node key holds the node message and the watch maps, and lives until `ClearSnapshot` — `status.go:63-85`, `simple.go:453-457,437-443`.
- A maintainer noted that the library "ends up keeping a copy of the node metadata per stream", which matters with one stream per resource and large node metadata — [#597](https://github.com/envoyproxy/go-control-plane/issues/597).
- Snapshots are kept until replaced or cleared ("The snapshots will not be cleaned from the cache if not explicitly removed") — [#597](https://github.com/envoyproxy/go-control-plane/issues/597).
- With `WithReuseUnchangedResources` the encoded bytes of every resource are also retained — `simple.go:126-130`, `snapshot.go:42-45,216-223`.
- Per stream, the server keeps one goroutine for `Recv`, the loop goroutine, a `reflect.SelectCase` slice and one watch entry per type URL — `pkg/server/sotw/v3/server.go:206-227`, `watches.go:14-61`.

### Inferences
- ECDS hot loop without any bad config: if a snapshot exists for the node key but lacks the requested name, the cache sends an empty response; Envoy's ECDS subscription rejects a response without exactly one resource; the NACK carries version `""`; the cache answers again with the same empty response. A library must never let a request reach a snapshot that lacks the requested name (CKO keys snapshots so that the name is always present, and parks unknown names under a node key that has no snapshot). Not reproduced by test; derived from `simple.go:604-662` and the Envoy source cited above.
- A library must change the version string on every content change, and should make the version a function of the content, so that a reconnecting proxy that already holds the content is not re-sent it and an equal-version republish is never needed.
- ACK tracking ("which proxy has accepted which version") has to be built by the library from `OnStreamResponse` (nonce, version) and `OnStreamRequest` (nonce, `error_detail`), including its own stale-nonce filter, because the callback fires before the server's nonce check.
- There are two workable seams for steering the cache: (a) mutate the request in `OnStreamRequest` (CKO), relying on the undocumented fact that the same pointer goes to `CreateWatch` (`xds.go:102-134`); (b) wrap the `cache.Cache` and adjust a copy of the request before delegating (kgateway). Seam (b) depends on `ConfigWatcher`, which changed in v0.14.0 and is proposed to change again (#1606); seam (a) depends on `Callbacks`, which changed in v0.15.0.
- With one SotW stream per type and `ads=false`, `SetSnapshot` cannot block on a watch channel (capacity 1, single use), so the deadlock described in #1606 mainly concerns delta and ordered ADS. Passing `context.Background()` to `SetSnapshot` is therefore safe only for unordered SotW.
- `ClearSnapshot` must not be used for a node key that may have open streams unless the library also closes those streams; otherwise they wait forever.

### Gaps
- The NACK loop rate for ECDS was not measured; kgateway's "thousands per second" figure is theirs.
- I did not verify how Envoy behaves when an ECDS SotW response is empty beyond the single source line cited.
- Delta panic/deadlock claims come from the text of an open PR, not from my own reproduction.

## 4. Known issues and pull requests a library must know about

### Takeaway
The NACK re-send loop, the `ClearSnapshot` orphaned watches and the channel-based watch API are long-known and unresolved; the tracker has no open or closed request for authentication, metrics or rate limiting as features, which confirms they are considered out of scope.

### Cited Findings

| # | State (2026-12-08) | Subject | Relevance |
|---|---|---|---|
| [#46](https://github.com/envoyproxy/go-control-plane/issues/46) | closed 2021 (stale) | "Avoid repeated push of rejected configuration" (2018) | Original NACK loop report; maintainer: no server-side rate limiter hook |
| [#962](https://github.com/envoyproxy/go-control-plane/issues/962) | closed 2024, not planned | "Resource is constantly re-sent if NACKed" (reported by gRPC-Go) | Confirms the loop and that maintainers keep it for compatibility |
| [#582](https://github.com/envoyproxy/go-control-plane/issues/582) | closed 2022 (stale, no reply) | "Should error_detail be used to detect NACK?" | NACK detection is absent by omission, never decided |
| [#794](https://github.com/envoyproxy/go-control-plane/pull/794) | PR closed 2023 unmerged | Add `OnStreamResponseNacked` callbacks | A NACK hook was proposed and not accepted |
| [#564](https://github.com/envoyproxy/go-control-plane/issues/564) | closed 2022 (stale, no reply) | How to roll back a rejected snapshot / validate before setting | No guidance exists |
| [#1605](https://github.com/envoyproxy/go-control-plane/pull/1605) | PR open (2026-12-05) | TTLs and NACK recovery for delta | Would add ACK-confirmed version tracking for delta only |
| [#1606](https://github.com/envoyproxy/go-control-plane/pull/1606) | PR open (2026-12-05), breaking | Give watches a context; adds `ctx` to `CreateWatch`/`CreateDeltaWatch` | Documents a delta panic and a `SetSnapshot` deadlock; next `ConfigWatcher` break |
| [#505](https://github.com/envoyproxy/go-control-plane/issues/505) | open since 2021 | "ClearSnapshot should clean up watches" | Orphaned watches after `ClearSnapshot` |
| [#509](https://github.com/envoyproxy/go-control-plane/issues/509) | open since 2021 | Move the watch API from channels to interfaces | Says the channel design "will deadlock if the buffer fills"; would "break everyone's code" |
| [#503](https://github.com/envoyproxy/go-control-plane/issues/503), [#530](https://github.com/envoyproxy/go-control-plane/issues/530) | closed (2022; 2026-12-02) | Deadlocks in the SotW server / with LinearCache | History of channel deadlocks; #530 was only closed last week |
| [#875](https://github.com/envoyproxy/go-control-plane/issues/875), [#876](https://github.com/envoyproxy/go-control-plane/pull/876) | closed 2024 not planned; PR declined | Delta deadlock when a snapshot has more types than the fixed channel size | Fixed-size muxed channel; Kuma kept a fork |
| [#913](https://github.com/envoyproxy/go-control-plane/issues/913), [#916](https://github.com/envoyproxy/go-control-plane/pull/916) | fixed in v0.13.0 | Goroutine leak in `DeltaStreamHandler` | Fixed; shows the class of bug |
| [#597](https://github.com/envoyproxy/go-control-plane/issues/597) | closed 2024 | Memory retained (node metadata per stream) | Per-stream node copy; snapshots never auto-removed |
| [#882](https://github.com/envoyproxy/go-control-plane/issues/882) | closed 2024 | Memory growth on frequent `SetSnapshot` | Maintainer: the cache "will resend all objects on any update" |
| [#1318](https://github.com/envoyproxy/go-control-plane/issues/1318), fixed by #1319 | closed 2025-10 | Regression: no response to an existing watch after a snapshot update | The v0.14 subscription rework introduced a regression found by gRPC-Go's tests |
| [#1356](https://github.com/envoyproxy/go-control-plane/pull/1356) | merged 2026-01, in v0.15.0 | "Simplify Snapshot cache responses" | Behaviour change: only changed resources for non-LDS/CDS types; announces further rework |
| [#612](https://github.com/envoyproxy/go-control-plane/issues/612) | closed 2023 | Delta ADS with the simple cache not working for ECDS | A race lost ECDS subscriptions; the first fix (#615) was itself reverted |
| [#1471](https://github.com/envoyproxy/go-control-plane/issues/1471) | closed 2026-11, not planned | Custom resource types in the snapshot cache | Stock `Snapshot` stays limited to the known types |
| [#1591](https://github.com/envoyproxy/go-control-plane/issues/1591) | open (2026-11) | Full-state SotW for other types | Deletions are not signalled in SotW for ECDS/SDS |
| [#421](https://github.com/envoyproxy/go-control-plane/issues/421), [#423](https://github.com/envoyproxy/go-control-plane/issues/423) | open since 2021 | Delta TTL; incremental snapshot updates | Being worked on in #1596, #1598, #1605 |
| [#1074](https://github.com/envoyproxy/go-control-plane/issues/1074) | closed 2025-01 | v0.13.2 module split broke dependency upgrades | Ambiguous-import breakage for downstream modules |
| [#500](https://github.com/envoyproxy/go-control-plane/issues/500) | open since 2021 | "What would a reference implementation control plane look like?" | No outcome; the project has no higher layer |

- Searches of the issue tracker on 2026-12-08 for `metrics`, `prometheus`, `authentication`, `authorization` returned only issues about Envoy filter protos or unrelated topics, none asking for server-side auth or metrics in the xDS server — [issue search](https://github.com/envoyproxy/go-control-plane/issues?q=is%3Aissue+metrics).
- Fixes already on `main` after v0.15.0 that affect ECDS: ordered ADS now sends `ExtensionConfig` after `Listener` and before `Route` (#1566) — `gcp@bb8feea8b6: pkg/cache/types/types.go:52-56`, `CHANGELOG.md:11`; "server: return resources listed in delta resource_names_subscribe" (#1593) — `gcp@bb8feea8b6: pkg/server/stream/v3/subscription.go:180-188`; [compare v0.15.0...main](https://github.com/envoyproxy/go-control-plane/compare/v0.15.0...main).
- None of the issues in the table above that are still open or were closed unresolved (#46/#962, #582, #505, #509, #875, #1471, #1591, #421, #423) is fixed on main: the files involved (`simple.go`, `cache.go`, the SotW and delta servers) are identical to v0.15.0 (`diff -r pkg/`).

### Inferences
- A library cannot wait for upstream to solve NACK handling for SotW: the only active work (#1605) is delta-only and still open.
- Staying on unordered SotW with one type per stream avoids most of the known deadlock and panic reports, which are in delta, ordered ADS and LinearCache.

### Gaps
- The GitHub search API rate limit cut off searches for `TLS`, `rate limit`, `validate`, `shutdown`, `backoff`, `tenant`, `leak`, `stuck` and `semver`; absence of issues on those terms is UNVERIFIED. The open-issue list (10 issues, all read) contains none on those topics.
- I read issue bodies and the last comments, not every comment thread.

## 5. Stability and dependency risk

### Takeaway
go-control-plane is pre-1.0 with no written compatibility policy, slow and irregular releases of the core module (13 months between v0.14.0 and v0.15.0), and a breaking change to `Callbacks` or `ConfigWatcher` in each of the last two releases with another proposed. Major users pin unreleased commits or keep a fork. A library should expose none of its Go types except the Envoy protobuf messages.

### Cited Findings

**Release cadence and versioning**
- Core module tags: v0.11.0 2023-01-30, v0.11.1 2023-05-29, v0.12.0 2024-01-02, v0.13.0 2024-08-15, v0.13.1 2024-10-16, v0.13.2 2024-12-23, v0.13.4 2025-01-06, v0.14.0 2025-11-04, v0.15.0 2026-12-02 — [releases](https://github.com/envoyproxy/go-control-plane/releases).
- Since v0.13.2 the repository releases separate modules: root (cache and server) with `xdsmatcher`; `envoy` with `contrib`; `ratelimit` — `gcp@v0.15.0: versions.yaml`, `CONTRIBUTING.md` ("Releasing"), [v0.13.2 notes](https://github.com/envoyproxy/go-control-plane/releases/tag/v0.13.2).
- `README.md`, `CONTRIBUTING.md` and `docs/` contain no API-stability, deprecation or semantic-versioning statement (grep for `semver|breaking|stab|deprecat` in `CONTRIBUTING.md` on main finds only the release procedure) — [CONTRIBUTING.md](https://github.com/envoyproxy/go-control-plane/blob/main/CONTRIBUTING.md).
- The in-tree `CHANGELOG.md` at the v0.15.0 tag jumps from "Unreleased" to "Release v0.11.0" — `gcp@v0.15.0: CHANGELOG.md:3,9`; it was rewritten on main the day after the release (#1597) — [CHANGELOG on main](https://github.com/envoyproxy/go-control-plane/blob/main/CHANGELOG.md).
- `docs/cache.md` still shows `cache.SetSnapshot("envoy-node-id", snapshot)` without the context argument required since v0.10.0 — `gcp@v0.15.0: docs/cache.md:57`, `pkg/cache/v3/simple.go:288`.
- Envoy Gateway and kgateway require pseudo-versions of main (`v0.14.1-0.20260927022543-fc8912c55e30`, `v0.14.1-0.20260702184136-1cd1226616f5`); Kuma replaces the module with its fork `github.com/kumahq/go-control-plane v0.14.0-kong-1` — `envoy-gateway@4b0f61cdba: go.mod:15`, `kgateway@bb9b486bbd: go.mod:20`, `kuma@6d104ccd97: go.mod:299`.

**Breaking and behaviour changes v0.13 → v0.14 → v0.15**
- v0.12.0: renamed `OnStreamDelatResponse` to `OnStreamDeltaResponse` — [CHANGELOG on main](https://github.com/envoyproxy/go-control-plane/blob/main/CHANGELOG.md).
- v0.13.4 signature: `CreateWatch(*Request, stream.StreamState, chan Response) (cancel func())` — [cache.go at v0.13.4](https://github.com/envoyproxy/go-control-plane/blob/v0.13.4/pkg/cache/v3/cache.go).
- v0.14.0: `CreateWatch(*Request, Subscription, chan Response) (cancel func(), err error)` ("Caches receive a `Subscription` for each type, instead of the stream state") — `go-control-plane@v0.14.0: pkg/cache/v3/cache.go:80,92`; also legacy-wildcard options, `MuxCache.Fetch`, Go 1.23 — [CHANGELOG on main](https://github.com/envoyproxy/go-control-plane/blob/main/CHANGELOG.md).
- v0.15.0 breaking: five callbacks gain `context.Context` (#1587); `LinearCache.SetResources` returns `error` (#1466); module requires Go 1.26 — [v0.15.0 notes](https://github.com/envoyproxy/go-control-plane/releases/tag/v0.15.0); local diff of `pkg/server/sotw/v3/server.go` and `pkg/server/v3/server.go` between v0.14.0 and v0.15.0.
- v0.15.0 not listed as breaking but source-visible: `cache.Subscription` gains `SubscribedPrefixes()` (`gcp@v0.15.0: pkg/cache/v3/cache.go:57-61`); `NewSnapshotCache` gains variadic options (`simple.go:163`); `types.ResponseType` gains `LbEndpoint` and `FilterChain`, shifting ordinals (`pkg/cache/types/types.go:45-59` versus v0.14.0).
- v0.15.0 behaviour: "For resource types other than listeners and clusters, the snapshot cache now returns only the changed resources in a SotW response" (#1356); ordered ADS drops stale responses (#1498) — [v0.15.0 notes](https://github.com/envoyproxy/go-control-plane/releases/tag/v0.15.0).
- On `main` six days after v0.15.0 the `ResponseType` order changed again (`ExtensionConfig` moved between `Listener` and `Route`) — `gcp@bb8feea8b6: pkg/cache/types/types.go:49-64`.
- `main` is 26 commits ahead of v0.15.0; `CreateWatch` on main still has the v0.15.0 signature — `gcp@bb8feea8b6: pkg/cache/v3/cache.go:86,98`; [compare](https://github.com/envoyproxy/go-control-plane/compare/v0.15.0...main).
- `main` already requires `go 1.26.11` and `grpc v1.85.0` — `gcp@bb8feea8b6: go.mod:3,17`.

**Announced refactors and roadmap**
- #1356 states further work will "support a new snapshot model, allowing per type updates and versions", "use per-resource version even in sotw", and "provide support for partial wildcard responses" — [#1356](https://github.com/envoyproxy/go-control-plane/pull/1356).
- Open PRs from 2026-12-02 to 12-05: native select for single-watch SotW streams (#1595), `Snapshot.WithChanges` (#1596), cheaper delta watches (#1598, #1603), delta TTL and NACK recovery (#1605), watch contexts with a breaking `ConfigWatcher` change (#1606) — [open PRs](https://github.com/envoyproxy/go-control-plane/pulls).
- Code comments mark planned removals: `TODO(valerian-roche): remove this check which is very likely no longer needed` on the ADS missing-resource path — `gcp@v0.15.0: pkg/cache/v3/simple.go:141-143,479-480`.

**Maintainers and activity**
- `OWNERS.md` at v0.15.0 lists 6 maintainers and 4 emeritus; main lists 7 (one added 2026-12-04, #1602) — `gcp@v0.15.0: OWNERS.md`, [OWNERS.md on main](https://github.com/envoyproxy/go-control-plane/blob/main/OWNERS.md).
- Commits touching `pkg/`: 16 between 2024-12-08 and 2025-12-08 (8 by one maintainer); about 25 between 2025-12-08 and 2026-12-08, of which 8 are lint-only by one contributor and 3 are dependency bumps — [commit history of pkg/](https://github.com/envoyproxy/go-control-plane/commits/main/pkg).
- Repository: 1,747 stars, not archived, pushed 2026-12-08, 10 open issues — [repo](https://github.com/envoyproxy/go-control-plane).
- Several of the December 2026 PRs state they were generated with an AI coding tool; the project added a generative-AI policy (#1502) — [#1606](https://github.com/envoyproxy/go-control-plane/pull/1606), [CONTRIBUTING.md](https://github.com/envoyproxy/go-control-plane/blob/main/CONTRIBUTING.md).

**The `envoy` API sub-module**
- Protos are "synced from the upstream Envoy repository … on every upstream commit" — `gcp@v0.15.0: README.md` ("Proto files"); main shows many "Mirrored from envoyproxy/envoy @ …" commits per day — [compare](https://github.com/envoyproxy/go-control-plane/compare/v0.15.0...main).
- Tags follow Envoy minors: `envoy/v1.37.0` 2026-02-16, `v1.38.0` and `v1.39.0` 2026-08-17, `v1.40.0` 2026-10-14 — [releases](https://github.com/envoyproxy/go-control-plane/releases).
- Root v0.15.0 requires `envoy v1.40.0`, `ratelimit v0.1.0`, `grpc v1.84.0`, `protobuf v1.36.12`, `go 1.26.0` — `gcp@v0.15.0: go.mod`.
- The `envoy` module itself requires the root module (`github.com/envoyproxy/go-control-plane v0.14.0`) with a comment pointing to #1074 — `envoy@v1.40.0: go.mod`.
- Generated gRPC code is `protoc-gen-go-grpc v1.5.1` with `grpc.SupportPackageIsVersion9` and generic stream types — `envoy@v1.40.0: service/extension/v3/config_discovery_grpc.pb.go:3,20,88-92`.
- Istio depends only on `envoy` and `contrib` pseudo-versions, not on the root module — `istio@a68857f046: go.mod:26-27`.

### Inferences
- What is safe to expose to library consumers: the Envoy protobuf messages they must build anyway (`corev3.TypedExtensionConfig`, `tlsv3.Secret`, `anypb.Any`) and plain strings for type URLs and resource names. Even these couple the consumer's `go.mod` to an `envoy` module version, which is unavoidable and already true for any operator generating Envoy config.
- What should be hidden behind the library's own types: `server.Callbacks`/`CallbackFuncs` (changed v0.12, v0.15), `cache.ConfigWatcher` and `cache.Subscription` (changed v0.14, v0.15, proposed #1606), `cache.SnapshotCache`/`ResourceSnapshot`/`Snapshot`, `types.ResponseType` values (reordered in v0.15 and again on main), `config.XDSOption`, `log.Logger`, stream IDs, and `cache.StatusInfo`.
- The library should contain the whole go-control-plane touch surface in one small internal adapter, so that a release like v0.15.0 costs one file. CKO's touch surface is small: `NewServer`, four callbacks, `NewSnapshotCache`, `NewSnapshot`, `SetSnapshot`, `ClearSnapshot` (`coraza-kubernetes-operator/internal/xds/server.go:217-222`, `store.go:258,287,363,432`).
- The `go 1.26.0` directive in v0.15.0 forces the library and all its consumers onto Go 1.26 or later; main already asks for 1.26.11 (#1601), so the minimum Go version will keep moving with upstream.
- Because behaviour (not only signatures) changes between minors (#1356, #1318), the library needs its own protocol-level tests against a real or simulated Envoy client rather than relying on upstream's tests, which contain no NACK case (grep for `ErrorDetail` in `pkg/**/_test.go` finds only the client test).
- The risk profile is "maintained, but by few people, with long quiet periods and occasional bursts"; the December 2026 burst of open PRs means the next release may differ substantially in cache internals.

### Gaps
- No public roadmap document or milestone was found; the roadmap above is assembled from PR descriptions.
- I did not read the v0.11 → v0.13 diffs in detail; the v0.12/v0.13 entries come from the rewritten changelog on main.
- Whether upstream intends a v1.0 is unknown (search for it was rate-limited; UNVERIFIED).

## 6. Security advisories against go-control-plane

### Takeaway
No published security advisory was found for go-control-plane itself.

### Cited Findings
- The repository security-advisories API returned an empty list on 2026-12-08 — [repository advisories](https://github.com/envoyproxy/go-control-plane/security/advisories).
- The GitHub Advisory Database query for the Go packages `github.com/envoyproxy/go-control-plane` and `github.com/envoyproxy/go-control-plane/envoy` returned no entries — [advisory database search](https://github.com/advisories?query=go-control-plane).
- The repository root has no `SECURITY.md` (API 404) — [repository root](https://github.com/envoyproxy/go-control-plane).
- The README carries an OpenSSF Scorecard badge and CodeQL was added in v0.13.0 (#846) — `gcp@v0.15.0: README.md:3`, [v0.13.0 notes](https://github.com/envoyproxy/go-control-plane/releases/tag/v0.13.0).

### Inferences
- The absence of advisories reflects scope more than hardness: the library has no authentication, limits or validation, so the resource-exhaustion paths noted in sections 1 to 3 (unbounded node status entries, arbitrary type URLs per stream, NACK loop) are treated as the integrator's responsibility, not as vulnerabilities.

### Gaps
- An organisation-level security policy (in `envoyproxy/.github`) may apply; not checked (UNVERIFIED).
- Advisories against dependencies (grpc-go, protobuf, x/net) were not reviewed.
- The API only shows published advisories visible to my token; draft or private ones cannot be seen.

## 7. Why major Go control planes did or did not use go-control-plane's cache and server

### Takeaway
Projects that generate configuration per proxy on demand or need delivery tracking (Istio, Consul, historically Cilium) wrote their own server; projects that use go-control-plane's server and cache (Contour, Envoy Gateway, kgateway, Kuma, Cilium's new code) each wrap, fork or patch it, most often for ACK/NACK handling, per-node bookkeeping and authentication.

### Cited Findings
- **Istio — own implementation.** Its `go.mod` requires only the `envoy` and `contrib` proto modules, not the root module, and no Go file imports `go-control-plane/pkg/` — `istio@a68857f046: go.mod:26-27` (recursive grep over the clone). Its own server lives in `pkg/xds` (`WatchedResource`, `Connection`, `ShouldRespond`) — `istio@a68857f046: pkg/xds/server.go:63,133,353`. Its design notes say requests, ACKs and NACKs "are not clearly distinguished in the API, so there is some logic to split these out (`shouldRespond`)" — `istio@a68857f046: architecture/networking/pilot.md:131`.
- **Cilium — own implementation by default, go-control-plane based one as an opt-in mode.** The default "split" mode uses Cilium's own `pkg/envoy/xds` server and cache with ACK-aware mutators ("`xds.NewAckingResourceMutatorWrapper`") — `cilium@282a1186b9: pkg/envoy/xds/doc.go:4-30`, `pkg/envoy/config/config.go:19-20`, `pkg/envoy/cell.go:131-153`. The ADS modes use go-control-plane: `envoy_server.NewServer(context.Background(), s.cache.GetSnapshotCache(), s.newCallbacks(), …)` — `cilium@282a1186b9: pkg/envoy/grpcnew.go:34`. That path needed a new package, `pkg/envoy/xdsnew`, which "extends go-control-plane's SnapshotCache" and "retains sparse rollback state for caller failures and Envoy NACKs", with an "Accepted" view of what Envoy acknowledged — `cilium@282a1186b9: pkg/envoy/xdsnew/design.md:5-8,20-24`, `pkg/envoy/xdsnew/cache.go:39-51`. It requires root module v0.14.0 — `cilium@282a1186b9: go.mod:37-38`. The package's first commit is dated 2026-05-25 — [commit](https://github.com/cilium/cilium/commit/4c5862a5cc805bec15f97932fce2edac36df9b5b).
- **Consul — own implementation.** `agent/xds/delta.go` implements `DeltaAggregatedResources` directly with its own resource hashing; `go-control-plane/pkg/server` and `pkg/cache` are imported only by a test SDS server (GitHub code search, no local clone) — [agent/xds/delta.go](https://github.com/hashicorp/consul/blob/main/agent/xds/delta.go), [test-sds-server/sds.go](https://github.com/hashicorp/consul/blob/main/test/integration/connect/envoy/test-sds-server/sds.go).
- **Kuma — uses the server and cache, through a fork.** `go.mod` replaces all four modules with `github.com/kumahq/go-control-plane …-kong-1` — `kuma@6d104ccd97: go.mod:18-19,299-302`; the fork is one commit ahead ("force push EDS after CDS in delta and define distinctTypes") — [fork diff](https://github.com/kumahq/go-control-plane/compare/envoyproxy:v0.14.0...v0.14.0-kong-1). It builds the delta server directly, `envoy_server_delta.NewServer(rt.AppContext(), xdsContext.Cache(), deltaCallbacks, func(o *config.Opts) { o.Ordered = true })`, and registers only ADS — `kuma@6d104ccd97: pkg/xds/server/v3/components.go:69-74`. It supplies its own `ResourceSnapshot` (`SingleTypeSnapshot`) for custom types, its own `NodeHash`, callback chains and tenancy callbacks — `kuma@6d104ccd97: pkg/util/xds/v3/single_type_snapshot.go:15-30`, `pkg/util/xds/v3/fallback_node_hash.go:8-17`, `pkg/kds/server/tenant_callback.go:17-55`. Historically it kept "a copy of SimpleCache with Snapshot as an interface" (no longer in the tree) and hit the delta deadlock with more than the fixed number of types; the upstream fix was declined — [#433](https://github.com/envoyproxy/go-control-plane/issues/433), [#875](https://github.com/envoyproxy/go-control-plane/issues/875), [#876](https://github.com/envoyproxy/go-control-plane/pull/876).
- **Contour — uses both, nearly as-is.** `envoy_server_v3.NewServer(ctx, snapshotHandler.GetCache(), NewRequestLoggingCallbacks(log))` over a `MuxCache` of a `SnapshotCache` and a `LinearCache` for EDS ("LinearCache mitigates the issue where all EDS streams are notified of any endpoint changes"); TLS comes from its own gRPC options (no local clone) — [cmd/contour/serve.go](https://github.com/projectcontour/contour/blob/main/cmd/contour/serve.go), [internal/xdscache/v3/snapshot.go](https://github.com/projectcontour/contour/blob/main/internal/xdscache/v3/snapshot.go).
- **Envoy Gateway — uses both, wrapped.** Its cache embeds `cachev3.NewSnapshotCache` and implements all stream callbacks to track nodes per stream, clearing a node's snapshot on stream close; the source calls this "a little bit hacky" and a "nasty wrapper hack", with a TODO to upstream it — `envoy-gateway@4b0f61cdba: internal/xds/cache/snapshotcache.go:42-50,144-147,172-209,293-331`. It pins a pseudo-version of main between releases — `envoy-gateway@4b0f61cdba: go.mod:15-18`. It needed ordered delta ADS upstream — [#752](https://github.com/envoyproxy/go-control-plane/pull/752).
- **kgateway — uses both, heavily wrapped.** A `watchPolicy` wraps the snapshot cache to stop the NACK spin, to answer reconnects against an empty cache and to force EDS re-sends — `kgateway@bb9b486bbd: pkg/kgateway/setup/cache_watch_policy.go:39-78`; plus one ADS and per-type snapshot caches, authenticators, auth metrics and a NACK-logging callback — `kgateway@bb9b486bbd: pkg/kgateway/setup/controlplane.go:51,104-110,136,327,341`, `pkg/kgateway/setup/envoy_error.go:60,131`. It pins pseudo-versions — `kgateway@bb9b486bbd: go.mod:20-23`.
- A go-control-plane maintainer stated that re-sending on NACK "is how the managed control planes work, too (e.g. Istio, TD)" — [#962](https://github.com/envoyproxy/go-control-plane/issues/962).

### Inferences
- Istio's reason is architectural (my inference from its design notes, not a quoted statement): it computes configuration per proxy when a request or push arrives and keeps its own response cache, which does not fit "set a full snapshot per node key in advance".
- Consul's reason was not found in the files read; the fact that it tracks per-resource hashes and child-resource re-sends itself suggests the same need for delivery-state control (UNVERIFIED as a stated reason).
- Every project that adopted the go-control-plane cache ended up writing the same three things: a per-stream/per-node bookkeeping layer in callbacks, a NACK policy, and transport security. That is the scope of the planned library.
- Cilium's 2026 move toward go-control-plane, and its need for an "accepted" view, shows that even a team with its own server sees value in the upstream stream machinery but not in its delivery semantics.
- Envoy Gateway, kgateway, Kuma and Cilium all still build against v0.14.x (release, pseudo-version or fork) on 2026-12-08, six days after v0.15.0; none has yet absorbed the v0.15.0 callback signature change (Envoy Gateway's `OnStreamClosed(streamID, node)` at `snapshotcache.go:182` is the v0.14 form).

### Gaps
- Historical statements of intent (design docs or issues explaining "why not go-control-plane") were not located for Istio, Consul or Cilium; reasons for those three are inferred from code structure.
- Contour's former in-house "contour" xDS server type was not investigated; only the current use on main was checked.
- Contour and Consul were read through the GitHub API only (no local clone); line numbers there may drift.
- The Cilium clone is at 282a1186b9 (2026-11-26); the GitHub API showed later commits to `pkg/envoy/xdsnew` up to 2026-12-02 that were not read.
