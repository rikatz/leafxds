# Envoy-side mechanics of xDS and ECDS for a server implementer (as of 2026-12-08)

Sources and how to read the citations

- `envoy@b45fd5c1a6: path:line` = envoyproxy/envoy `main` at commit b45fd5c1a6 (2026-12-08, `VERSION.txt` = 1.41.0-dev). This is the primary source.
- `envoy@v1.39.2: path:line` = the v1.39.2 tree in the Go module cache. Used only to show what differs.
- "v1.40.2 (gh)" = file read at tag v1.40.2 through `gh api` (latest release, published 2026-10-27; 1.40.0 was published 2026-10-13: `gh api repos/envoyproxy/envoy/releases`).
- Version tags on findings: **[1.39, 1.40, main]** means verified in all three; **[1.39, main]** means both trees were read and agree, and no 1.40 changelog entry says otherwise; **[main only]** means unreleased.
- `changelogs/current/…` on main holds unreleased (1.41) notes; `changelogs/1.40.0.yaml` holds 1.40 notes.
- Anything marked **UNVERIFIED** was not confirmed in source or by a primary document. Anything under "Inferences" is my reading of the code, not a documented statement.

Changes between 1.39, 1.40 and main that matter to a server (summary)

| Behaviour | 1.39.2 | 1.40.x | main (1.41.0-dev) | Reference |
|---|---|---|---|---|
| Default gRPC mux | legacy (`unified_mux` false) | legacy | **unified mux on by default** | `envoy@v1.39.2: source/common/runtime/runtime_features.cc:172`; `envoy@b45fd5c1a6: source/common/runtime/runtime_features.cc:254`; `envoy@b45fd5c1a6: changelogs/current/behavior_changes/xds__enabled_envoy_reloadable_features_unified_mux.rst:1` |
| One rejected subscription blocks the others on the same stream | yes | yes | no, with `xds_continue_on_watch_update_error` (delta and unified mux) | `envoy@b45fd5c1a6: changelogs/current/minor_behavior_changes/config__continue-on-watch-update-error.rst:1-9` |
| ECDS "commit before apply" (rejected config stays cached) | yes | yes | yes (fix PRs open) | section "ECDS quirks" |
| ECDS HTTP filter stats prefix | `extension_config_discovery.http_filter.<name>.` | parent prefix (`http.<stat_prefix>.`) | same as 1.40 | `envoy@b45fd5c1a6: changelogs/1.40.0.yaml:1341-1349` |
| Upstream HTTP filters via ECDS: use-after-free | present | fixed in 1.40.0 | fixed | `envoy@b45fd5c1a6: changelogs/1.40.0.yaml:901-912` |
| ADS name reservation for ECDS, bootstrap dynamic-module ECDS | no | no | yes | `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:70-77`; `envoy@b45fd5c1a6: changelogs/current/new_features/dynamic_modules__bootstrap_ecds.rst:1-5` |
| `PathConfigSource.poll_interval` (filesystem xDS polling) | no | yes | yes | `envoy@b45fd5c1a6: changelogs/1.40.0.yaml:2519-2526` |
| Replay of cached SDS secret to a new watch | no | no | yes | `envoy@b45fd5c1a6: changelogs/current/minor_behavior_changes/config__replay-cached-xds-resources.rst:1-9` |
| `google_grpc` | available, build-time optional | same | same, not deprecated | section "Authentication" |

## 1. Which xDS protocol rules must a server obey?

### Takeaway
A server must treat ACK as "valid in isolation", detect NACK by `error_detail`, never resend unchanged resources, and remember every subscription. For ECDS specifically, state-of-the-world cannot remove a resource: only delta `removed_resources` or a TTL can.

### Cited Findings

Variants and transport
- Four variants exist: SotW or incremental (delta), each on per-type streams or on one aggregated stream (ADS). — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:126-158`; https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol
- A `ConfigSource` with a gRPC `ApiConfigSource` "will initiate an independent bidirectional gRPC stream for each xDS resource type, potentially to distinct management servers". — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:227-234`
- "A single ADS stream is available per Envoy instance." — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:835`
- `ApiConfigSource.api_type` values: `REST`, `GRPC` (SotW), `DELTA_GRPC`, and the hidden `AGGREGATED_GRPC` / `AGGREGATED_DELTA_GRPC`. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:57-75`
- At a point of use, `AGGREGATED_GRPC` and `AGGREGATED_DELTA_GRPC` inside `api_config_source` are rejected ("Unsupported config source AGGREGATED_GRPC"). ADS is selected with `ConfigSource.ads`. — `envoy@b45fd5c1a6: source/common/config/subscription_factory_impl.cc:88-91,112-113` **[1.39, main]**
- ECDS service methods: `StreamExtensionConfigs` (SotW), `DeltaExtensionConfigs` (delta), `FetchExtensionConfigs` (REST, `POST /v3/discovery:extension_configs`); resource type `envoy.config.core.v3.TypedExtensionConfig`. — `envoy@b45fd5c1a6: api/envoy/service/extension/v3/config_discovery.proto:44-60`
- Type URL constant in go-control-plane: `ExtensionConfigType = type.googleapis.com/envoy.config.core.v3.TypedExtensionConfig`. — `go-control-plane@bb8feea8b6: pkg/resource/v3/resource.go:26`

ACK and NACK
- The server's `version_info` is per resource type and per xDS server (a server is "identified by a unique ConfigSource"). — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:322-345`
- On a new stream the client sends the last version it saw. A server may skip resending only if it knows the client subscribes to exactly the same set. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:347-355`
- ACK: "ACKing simply means that the client considered each of the resources in the response to be valid when evaluated in isolation." — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:397-400`
- ACK "does not mean that the configuration has been applied successfully. After the client sends ACK, it can still fail to apply the resources." — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:447-451`
- NACK carries `error_detail` and the previous version; "a NACK does not necessarily mean that none of the resources were accepted". — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:405-411`
- "The preferred mechanism for a server to detect a NACK is to look for the presence of the error_detail field"; comparing version and nonce does not work for types other than LDS and CDS. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:427-435`
- Envoy fills `error_detail.code = INTERNAL` and a truncated exception message (legacy SotW mux). — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_mux_impl.cc:451-458` **[1.39, main]**
- Envoy answers every response immediately with an ACK or NACK that echoes `response_nonce`. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:443-446,466-468`

When to send
- A server "should only send updates … when the resources … have changed"; resending the same set "could have a severe performance impact". — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:465-471`
- A newer request for a type supersedes earlier ones; the server only answers the latest. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:473-476`
- A server should not answer a request that carries a stale nonce; Envoy "does not expect a DiscoveryResponse for every DiscoveryRequest". — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:692-705`
- In delta, the nonce "should *not* be used to reject stale requests"; subscription changes must be honoured even with a stale nonce. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:876-878`

Subscriptions
- The server must supply requested resources if they exist; "the client will silently ignore any supplied resources that were not explicitly requested"; newly requested names must be sent even if sent before. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:493-500`
- Wildcard (`*`, or the legacy "never named anything" form) exists for LDS and CDS; Envoy always uses it for those two. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:502-518,537-540`
- A response with the same resource name twice is an error and should be NACKed. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:565-569`
- "Management servers must remember the set of resources being requested by the client", and must send a resource that appears later. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:621-625`
- Delta: on reconnect the client lists all names again and may send `initial_resource_versions`; a server must still send any name in `resource_names_subscribe` even if it believes the client has it. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:887-891,924-929`
- Delta: a missing resource is signalled through `removed_resources`. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:966-974`
- Delta: a server need not answer a pure unsubscribe, except when a name is also covered by a wildcard. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:946-961`

Removal in state-of-the-world
- LDS and CDS: a resource absent from a response is deleted; an empty response deletes all. Every other type: "the API provides no mechanism for the server to tell the client that resources have been deleted"; an empty response "is effectively a no-op". — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:578-590`
- SotW has no "does not exist" signal; clients use a timeout (15 s recommended). — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:597-619`
- ECDS on the legacy SotW mux: a watch with named resources is called only when the response contains one of its names, so a response that omits the ECDS resource changes nothing and is ACKed. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_mux_impl.cc:533-536` **[default in 1.39 and 1.40]**
- ECDS on the unified mux: a watch that previously held a resource is called with an empty list when a response omits it. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/watch_map.cc:365-378` **[default on main; opt-in before]**
- ECDS rejects any update that does not hold exactly one resource ("Unexpected number of resources in ExtensionConfigDS response"). — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:124-127` **[1.39, 1.40, main]**

Warming and `initial_fetch_timeout`
- Listeners and clusters warm until their RDS and EDS children arrive; Envoy-specific notes say listener warming completes with a previously received RouteConfiguration. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:712-738`
- `initial_fetch_timeout`: the timer starts with the subscription and is disarmed "on first config update or on error"; 0 means wait forever; "The default is 15s". — `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:260-267`; code default 15000 ms: `envoy@b45fd5c1a6: source/common/config/utility.cc:205-209`
- A connection failure does not call the subscription callbacks; only "fetch timed out" and "update rejected" do. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_subscription_impl.cc:179-196` **[1.39, main]**

TTL and heartbeats
- Without TTL, "the last known configuration received by Envoy will persist until the connection is reestablished". — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:783-789`
- A TTL is set per `Resource`; a heartbeat is a `Resource` with no body and the current version. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:791-802`
- TTL in SotW needs resources wrapped in `Resource` (client feature `xds.config.supports-resource-in-sotw`). — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:807-812`
- On expiry the mux calls the delta-style callback with the expired names as removals, also for SotW. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_mux_impl.cc:615-637` (legacy); `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/xds_mux/sotw_subscription_state.cc:214-219` (unified)
- "Support TTL removals for ECDS" was implemented. — https://github.com/envoyproxy/envoy/issues/15336 (closed as completed)

Other knobs
- `set_node_on_first_message_only`: the node is sent on the first request of a stream only. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:109-110`; `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_mux_impl.cc:192-197`
- `rate_limit_settings`: a token bucket on requests Envoy sends; defaults 100 tokens and 10 per second. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:105-107,143-155`; `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_stream.h:51,140`
- `config_validators`: client-side validators; a failure makes Envoy NACK. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:112-120`
- `xdstp://` and authorities: `ConfigSource.authorities` and bootstrap `config_sources` / `default_config_source` are still marked `[#not-implemented-hide:]`. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:224-228`; `envoy@b45fd5c1a6: api/envoy/config/bootstrap/v3/bootstrap.proto:373-379`
- Code does resolve `xdstp://` singleton names against bootstrap authorities, behind `envoy.reloadable_features.xdstp_based_config_singleton_subscriptions` (false by default). Authorities that are not in the bootstrap return "not yet supported". — `envoy@b45fd5c1a6: source/common/config/xds_manager_impl.cc:299-367`; `envoy@b45fd5c1a6: source/common/runtime/runtime_features.cc:373`
- Filter ECDS does not use that resolver; it calls `subscriptionFromConfigSource` directly. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:105`
- xDS failover: only for ADS, behind `envoy.restart_features.xds_failover_support` (false by default). — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_subscription_factory.cc:51`; `envoy@b45fd5c1a6: source/common/runtime/runtime_features.cc:350`
- Dynamic parameters: `Node.dynamic_parameters` exists; `ResourceLocator` and `resource_locators` in requests are `[#not-implemented-hide:]`. — `envoy@b45fd5c1a6: api/envoy/service/discovery/v3/discovery.proto:24-32,81-91`
- LDS update pauses requests for RDS, SRDS, VHDS, FCDS and SDS. ECDS is not in the list. — `envoy@b45fd5c1a6: source/common/config/dependent_type_urls.cc:33-38` (main); `envoy@v1.39.2: source/common/listener_manager/lds_api.cc:53-57` (1.39: RDS, SRDS, SDS)
- Unified delta mux on main subscribes to `*` explicitly next to names (`envoy.restart_features.xds_explicit_wildcard_interest`). — `envoy@b45fd5c1a6: changelogs/current/minor_behavior_changes/xds__unified-mux-explicit-wildcard.rst:1-12`

### Inferences
- What a server may conclude from an ECDS ACK: the main thread built the filter factory and queued it to the workers, or the content hash matched and nothing was built (section 4). It may not conclude that workers apply it, or that the plugin loaded.
- What a server may not do for ECDS in SotW: send a response without the resource to "delete" it. Up to 1.40 this is ignored. On main it is NACKed once ("Unexpected number of resources … 0").
- Across two management servers there is no sequencing guarantee; the "make before break" order in `xds_protocol.rst:759-768` can only be kept inside one ADS stream.

### Gaps
- The unified mux code path that builds `error_detail` was not read line by line; the NACK format there is assumed equal to the legacy mux.
- Client feature strings (`xds.config.supports-resource-ttl`) were found in docs only, not located in `source/`.

## 2. Which xDS resource types can be fetched from a second management server?

### Takeaway
Any type whose parent resource carries its own `ConfigSource` can be owned by another server: RDS, SRDS, VHDS, EDS, LEDS, SDS, ECDS, on-demand CDS and a few filter-specific types. The practical blocker is that a gRPC `api_config_source` must name a cluster that is static in the bootstrap, except for SDS.

### Cited Findings

Capability map (all references `envoy@b45fd5c1a6`)

| Type | Resource | Where its `ConfigSource` is set | Own source at point of use? | Notes |
|---|---|---|---|---|
| LDS | `Listener` | bootstrap `dynamic_resources.lds_config` (`api/envoy/config/bootstrap/v3/bootstrap.proto:76-78`) | No, bootstrap only | "provided by a single LDS configuration source" |
| CDS | `Cluster` | bootstrap `cds_config` (`bootstrap.proto:84-87`) | No, bootstrap only | |
| ADS | all | bootstrap `ads_config` (`bootstrap.proto:93-100`) | No | one ADS stream per Envoy |
| RDS | `RouteConfiguration` | `HttpConnectionManager.Rds.config_source` (`api/envoy/extensions/filters/network/http_connection_manager/v3/http_connection_manager.proto:1234`) | Yes | parent is the listener |
| SRDS | `ScopedRouteConfiguration` | `ScopedRds.scoped_rds_config_source` and `rds_config_source` (same file `:1390`, `:1364`) | Yes | |
| VHDS | `VirtualHost` | `Vhds.config_source` in `RouteConfiguration` (`api/envoy/config/route/v3/route.proto:205`) | Yes | delta only (`docs/root/api-docs/xds_protocol.rst:182-185`) |
| EDS | `ClusterLoadAssignment` | `Cluster.EdsClusterConfig.eds_config` (`api/envoy/config/cluster/v3/cluster.proto:206`) | Yes | parent is the cluster |
| LEDS | `LbEndpoint` | `LedsClusterLocalityConfig.leds_config` in an EDS response (`api/envoy/config/endpoint/v3/endpoint_components.proto:163`) | Yes | collection subscription (`source/extensions/clusters/eds/leds.cc`) |
| SDS | `Secret` | `SdsSecretConfig.sds_config` (`api/envoy/extensions/transport_sockets/tls/v3/secret.proto:42`) | Yes | exempt from the static-cluster check |
| On-demand SDS | `Secret` | cert selector `config_source` (`api/envoy/extensions/transport_sockets/tls/cert_selectors/on_demand_secret/v3/config.proto:30`) | Yes | fetch during TLS handshake |
| ECDS | `TypedExtensionConfig` | `ExtensionConfigSource.config_source` at each extension point (section 3) | Yes | |
| On-demand CDS | `Cluster` | `OnDemandCds.source` (`api/envoy/extensions/filters/http/on_demand/v3/on_demand.proto:31`), `tcp_proxy` `odcds_config` (`api/envoy/extensions/filters/network/tcp_proxy/v3/tcp_proxy.proto:217`) | Yes | |
| RTDS | `Runtime` | bootstrap `layered_runtime` `rtds_layer.rtds_config` (`bootstrap.proto:769`) | Own source, but bootstrap only | |
| FCDS | `FilterChain` | `Listener.fcds_config.config_source` (`api/envoy/config/listener/v3/listener.proto:164-177,227-228`) | Hidden API; "only supports AGGREGATED_GRPC" | not delegable to a non-ADS server |
| Thrift, Dubbo, generic-proxy routes | filter-specific | `config_source` in each network filter (`thrift_proxy.proto:69`, `dubbo_proxy.proto:41`, `generic_proxy.proto:62`) | Yes | |
| Access-log token bucket | `type.v3.TokenBucket` | `DynamicTokenBucket.config_source` (`api/envoy/extensions/access_loggers/filters/process_ratelimit/v3/process_ratelimit.proto:31`) | Yes | |
| Aggregate cluster resource | `ClusterConfig` | `AggregateClusterResource.config_source` (`api/envoy/extensions/clusters/aggregate/v3/cluster.proto:40`) | Hidden API, aggregated only | |
| LRS, HDS | not xDS resources | `Cluster.lrs_server` (`cluster.proto:1292`), bootstrap `load_stats_config` (`bootstrap.proto:579`), `hds_config` (`bootstrap.proto:201`) | — | |
| Istio workload discovery (contrib) | custom | `contrib/envoy/extensions/filters/common/workload_discovery/v3/extension.proto:16` | Yes | |

What the first control plane must configure to delegate
- It writes a `ConfigSource` with `api_config_source` (`GRPC` or `DELTA_GRPC`, one `grpc_services` entry) in the parent resource it owns. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:44-121,236-244`
- With `envoy_grpc`, the cluster must be in the primary set: "must have a statically defined non-EDS cluster: '…' does not exist, was added via api, or is an EDS cluster". — `envoy@b45fd5c1a6: source/common/config/utility.cc:123-134,136-167` **[1.39, main]**
- The primary set is filled only from `bootstrap.static_resources.clusters`. — `envoy@b45fd5c1a6: source/common/upstream/cluster_manager_impl.cc:395-405` **[1.39, main]**
- SDS skips that check, so an SDS cluster may come from CDS. — `envoy@b45fd5c1a6: source/common/config/subscription_factory_impl.cc:80-84` **[1.39, main]**
- With `google_grpc` there is no cluster to check (only `envoy_grpc` names are validated). — `envoy@b45fd5c1a6: source/common/config/utility.cc:159-167`
- Non-ADS gRPC sources accept one gRPC service (two only with the failover flag). — `envoy@b45fd5c1a6: source/common/config/utility.cc:146-148`
- Each non-ADS subscription creates its own mux and its own gRPC stream. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_subscription_factory.cc:37-74` **[1.39, main; file identical]**
- Filesystem sources (`path_config_source`) are an alternative that needs no cluster; "The path to the source must exist at config load time"; 1.40 added `poll_interval`. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:159-211`
- A documented limitation: xDS clusters should be listed first in `static_resources`, or initialization is slower. — `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:258-264`

### Inferences
- ECDS and SDS are the most practical types to delegate: they are leaf resources, the parent warms on them, and the delegating server only needs to emit a name and a `ConfigSource`.
- For ECDS over `envoy_grpc`, the operator of the second server must get a static cluster into the Envoy bootstrap. A control plane that owns the bootstrap (Istio, Cilium, Envoy Gateway) must cooperate. With Istio, a cluster added through CDS will not pass the check. How each control plane exposes bootstrap changes is **UNVERIFIED** here.
- With non-ADS ECDS, N filter names mean N gRPC streams to the second server, each with exactly one resource name.
- RDS and EDS delegation is possible but fragile: these types reference clusters and listeners owned by the first server, and nothing sequences the two servers.

### Gaps
- Whether Istio, Envoy Gateway, kgateway or Kuma let a user add a static bootstrap cluster or emit `config_discovery` with a custom `api_config_source` was not researched (out of scope).

## 3. How does ECDS behave in detail?

### Takeaway
ECDS swaps one named `TypedExtensionConfig` per subscription. The parent warms until the first answer, a rejection or the fetch timeout; after that a missing config fails closed (HTTP 500, connection close) unless `default_config` is set.

### Cited Findings

`ExtensionConfigSource` (identical field names in Go: `ConfigSource`, `DefaultConfig`, `ApplyDefaultConfigWithoutWarming`, `TypeUrls` — `go-control-plane@bb8feea8b6: envoy/config/core/v3/config_source.pb.go:762-774`)
- Message comment: the parent "is warmed until all the initial extension configurations are received, unless the flag to apply the default configuration is set. Subsequent extension updates are atomic on a per-worker basis. Once an extension configuration is applied to a request or a connection, it remains constant for the duration of processing." Without a default, "the extension is disabled … a filter chain with a disabled extension filter rejects all incoming streams." — `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:275-285`
- `config_source` (required), `default_config` (Any), `apply_default_config_without_warming` (bool, needs a default), `type_urls` (at least one). — `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:286-302`
- `TypedExtensionConfig.name` is "an opaque identifier"; the type URL selects the extension; `TypedStruct` is unwrapped. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/extension.proto:20-31`
- "The name field in the extension configuration acts as the resource identifier." — `envoy@b45fd5c1a6: docs/root/configuration/overview/extension.rst:39`
- Envoy docs position ECDS for "systems that are more appropriately split from the primary control plane such as WAF, fault testing, etc." — `envoy@b45fd5c1a6: docs/root/intro/arch_overview/operations/dynamic_configuration.rst:119-122`

Extension points with config discovery

| Extension point | API field | Added in | Reference |
|---|---|---|---|
| HTTP filters (HCM) | `HttpFilter.config_discovery` (`http_connection_manager.proto:1428`) | 1.16.0 | `envoy@b45fd5c1a6: changelogs/1.16.0.yaml:546-549` |
| TCP listener filters | `ListenerFilter.config_discovery` (`listener_components.proto:346`) | 1.23.0 | `envoy@b45fd5c1a6: changelogs/1.23.0.yaml:304-307` |
| Downstream network filters | `listener.v3.Filter.config_discovery` (`listener_components.proto:48`) | 1.28.0 | `envoy@b45fd5c1a6: changelogs/1.28.0.yaml:279-281` |
| Upstream network filters | `cluster.v3.Filter.config_discovery` (`api/envoy/config/cluster/v3/filter.proto:39`) | 1.28.0 | `envoy@b45fd5c1a6: changelogs/1.28.0.yaml:317-319` |
| QUIC listener filters | same `ListenerFilter` field | 1.28.0 | `envoy@b45fd5c1a6: changelogs/1.28.0.yaml:306-309` |
| Upstream HTTP filters (cluster or router `upstream_http_filters`) | `HttpFilter.config_discovery` | before 1.28 (exact release **UNVERIFIED**); crash fixes in 1.28.0 and 1.40.0 | `envoy@b45fd5c1a6: changelogs/1.28.0.yaml:160-162`; `changelogs/1.40.0.yaml:901-912`; provider manager `source/common/filter/config_discovery_impl.h:716-741` |
| Composite filter action | `DynamicConfig.config_discovery` (`api/envoy/extensions/filters/http/composite/v3/composite.proto:83-92`) | 1.29.0 | `envoy@b45fd5c1a6: changelogs/1.29.0.yaml:209-212` |
| UDP session filters (`udp_proxy`) | `SessionFilter.config_discovery` (`udp_proxy.proto:71`) | 1.32.0 | `envoy@b45fd5c1a6: changelogs/1.32.0.yaml:400-403` |
| Bootstrap dynamic modules | module calls `subscribe_ecds` | main only (PR #49225, merged 2026-11-21) | `envoy@b45fd5c1a6: docs/root/configuration/other_features/bootstrap_extensions/dynamic_modules.rst:302-347` |
| UDP listener filters | — | **not supported**: "is configured with unsupported dynamic configuration" | `envoy@b45fd5c1a6: source/common/listener_manager/listener_manager_impl.cc:230-234` |
| Access loggers, other bootstrap extensions | — | not supported (open requests) | https://github.com/envoyproxy/envoy/issues/12893 ; https://github.com/envoyproxy/envoy/issues/18011 |

- All call sites of `createDynamicFilterConfigProvider`: HTTP helper, listener manager (network, TCP listener, QUIC listener), upstream cluster, composite action, UDP proxy. — `envoy@b45fd5c1a6: source/common/http/filter_chain_helper.h:192`; `source/common/listener_manager/listener_manager_impl.cc:126,193,280`; `source/common/upstream/upstream_impl.cc:1673`; `source/extensions/filters/http/composite/action.h:123`; `source/extensions/filters/udp/udp_proxy/config.cc:198`

Warming and the first config
- Without `apply_default_config_without_warming`, the subscription's init target joins the parent's init manager. With it, only a provider target that starts the subscription and is ready at once. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.h:608-613,634-637`; `source/common/filter/config_discovery_impl.cc:38-45`
- `apply_default_config_without_warming` without `default_config` rejects the parent. — `envoy@b45fd5c1a6: source/common/http/filter_chain_helper.h:177-181`
- The init target is released on an accepted config, on a rejected update and on fetch timeout. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:168-171,195-202`
- Since 1.26 the target is released only after the factory is built and posted to workers ("Delay listener activation until after the new ECDS filter configuration is created"). — `envoy@b45fd5c1a6: changelogs/1.26.0.yaml:165-168`; background: https://github.com/envoyproxy/envoy/issues/25946
- A new provider first tries the subscription's last config, else the default config. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:248-287`
- HCM doc: "Extension configs delivered through this mechanism are not expected to require warming". — `envoy@b45fd5c1a6: api/envoy/extensions/filters/network/http_connection_manager/v3/http_connection_manager.proto:1420-1422`; https://github.com/envoyproxy/envoy/issues/12061 (open)

Traffic while a config is missing
- HTTP: a `MissingConfigFilter` sends a local 500 and sets the `NoFilterConfigFound` response flag. — `envoy@b45fd5c1a6: source/common/http/filter_chain_helper.cc:37-43`; `source/common/http/filter_chain_helper.h:29-38`
- Network filters: the connection is closed and `network_extension_config_missing` is incremented. — `envoy@b45fd5c1a6: source/common/listener_manager/listener_impl.cc:1208-1213`
- TCP and QUIC listener filters: the socket is closed and `extension_config_missing` is incremented. — `envoy@b45fd5c1a6: source/common/listener_manager/listener_impl.cc:1220-1244`
- UDP session filters: the session is removed (`session_filter_config_missing`). — `envoy@b45fd5c1a6: source/extensions/filters/udp/udp_proxy/udp_proxy_filter.cc:306`
- Composite dynamic config: 500. — `envoy@b45fd5c1a6: source/extensions/filters/http/composite/action.cc:34`; `api/envoy/extensions/filters/http/composite/v3/composite.proto:89-91`
- Docs state the same per type. — `envoy@b45fd5c1a6: docs/root/configuration/overview/extension.rst:54-78`

Validation of an update (in order)
1. Exactly one resource, and its `name` equals the subscribed name. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:124-134`
2. Content hash equal to the last one: return OK, nothing else happens. — `:135-141`
3. The (TypedStruct-unwrapped) type must be in every provider's `type_urls`. — `:145-151`, `:21-29`; unwrap: `envoy@b45fd5c1a6: source/common/config/utility.h:290-318`
4. A factory must exist and the Any must translate to its proto. — `:152-153`; `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.h:650-658`
5. Terminal-filter rule per provider. — `:154-156`
6. The cache `last_` is replaced, then each provider builds the factory. — `:157-167`
- For HTTP, each `type_urls` entry must map to a registered factory when the listener is created. — `envoy@b45fd5c1a6: source/common/http/filter_chain_helper.h:182-190`
- Terminal rule: a terminal filter must be last, and the last filter must be terminal. — `envoy@b45fd5c1a6: source/common/config/utility.cc:390-411`; HTTP and downstream network check it (`config_discovery_impl.h:207-215,271-280`); upstream network, listener and UDP session filters do not (`:290-294,314-315,369-372`)
- The default config is validated the same way when the parent is created. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.h:668-684`

Applying an update
- The factory is built on the main thread, then posted to every worker's thread-local slot; a completion callback runs on the main thread. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.h:113-119,150-163`
- `config_reload` increments when all workers have applied it; `config_fail` on rejection or timeout; `config_conflict` when a new parent cannot reuse the cached config. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:195-207,263-274`; `docs/root/configuration/overview/extension.rst:97-99`
- Network filters: "the new configuration will only apply to new connections". — `envoy@b45fd5c1a6: docs/root/configuration/overview/extension.rst:63-64`
- HTTP: the provider is read when each stream's filter chain is created. — `envoy@b45fd5c1a6: source/common/http/filter_chain_helper.cc:22-35`
- Stats root: `extension_config_discovery.<category>.<name>.` with category `http_filter`, `upstream_http_filter`, `network_filter`, `upstream_network_filter`, `tcp_listener_filter`, `udp_session_filter`, `quic_listener_filter`. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.h:593-594,696-842`

Delta and removal
- Delta callback: a removal resets the cache and applies the default config or nothing; an add calls the normal path with the resource's own version. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:175-193`; `source/common/filter/config_discovery_impl.h:121-130`
- A removal is applied at once, so HTTP 500s follow unless a default exists. This differs from RDS, EDS and SDS. — https://github.com/envoyproxy/envoy/issues/32823 (closed "not planned", stale)

### Inferences
- Per-route configuration (`typed_per_filter_config`, `envoy@b45fd5c1a6: api/envoy/config/route/v3/route_components.proto:180,376,580`) lives in RDS. ECDS delivers only the listener-level filter config, so the second server cannot own per-route overrides.
- `default_config` is the only fail-open lever a delegating control plane has; without it, an unreachable second server at first load means 500s after `initial_fetch_timeout`.

### Gaps
- The release that first accepted ECDS for upstream HTTP filters was not pinned down (commit c25f4d18c, 2022-07-25, refactored for it; https://github.com/envoyproxy/envoy/pull/22358).

## 4. What are the ECDS quirks, and is the "remembers rejected bytes" claim true?

### Takeaway
The claim is true in substance for 1.26 through 1.40.2 and main: Envoy stores a hash of the last config before building it, so a config rejected while building is ACKed without building when resent. The comparison uses a 64-bit hash of the parsed `typed_config`, not the bytes.

### Cited Findings

The mechanism (line numbers for main; subtract 10 for 1.39.2 and v1.40.2)
- A new `ConfigVersion` (`next`) gets `config_hash_ = MessageUtil::hash(filter_config.typed_config())`. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:136`
- If it equals `last_->config_hash_`, the function returns OK. Comment: "Initial hash is 0, so this branch happens only after a config was already applied". — `:137-141`
- The hash lives in the heap record `ConfigVersion`, next to the parsed message, type URL, version and factory name. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.h:457-466,484`
- Type URL check, `getMessage` and terminal check run next; a failure returns or throws **before** `last_` changes. — `:145-156`
- `last_ = std::move(next)` runs **before** the providers build the filter factory. — `:157-167`
- The factory build can fail by status (`RETURN_IF_NOT_OK`) or by exception; nothing restores `last_`. — `:161-167`; `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.h:113-119`
- Same order at v1.40.2 (gh: lines 126-162) and in v1.39.2 (`envoy@v1.39.2: source/common/filter/config_discovery_impl.cc:126-162`).
- Upstream bug report, open, labelled `bug`, `area/ecds`: "rejected filter config is committed to the subscription cache and never rolled back, freezing all subsequent LDS updates"; it says the ordering "was introduced by #25974" and reproduces on 1.36. — https://github.com/envoyproxy/envoy/issues/48760
- #25974 is "ecds: delay readiness until the worker update is complete" (2023-03-27), released in 1.26.0. — https://github.com/envoyproxy/envoy/pull/25974; `envoy@b45fd5c1a6: changelogs/1.26.0.yaml:165-168`
- Two fixes are open and unmerged on 2026-12-08: "ecds: roll back rejected subscription configs" and "ecds: prepare shared filter updates before publishing". — https://github.com/envoyproxy/envoy/pull/49096 ; https://github.com/envoyproxy/envoy/pull/49640

Verdict on each part of the claim
- "Remembers the bytes": refuted in detail. It keeps the parsed message and a 64-bit hash of `typed_config`; `name` and `version_info` are not hashed. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:136`; `source/common/filter/config_discovery_impl.h:457-466`
- "Including one it rejected": confirmed for rejections during factory construction (after line 160); refuted for rejections at steps 1 to 5 above.
- "Accepts the same bytes again without building them": confirmed (`:137-141` returns OK, which the mux turns into an ACK).

Consequences shown in code or in the issue
- A new listener that references the subscription re-applies the cached config and throws when it fails, so the LDS update is rejected. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:257-281`; `source/common/filter/config_discovery_impl.h:638`; https://github.com/envoyproxy/envoy/issues/48760
- `config_dump` prints `last_` with its `version_info`, so a rejected config appears as the current ECDS config. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:306-324`
- With several providers on one subscription, earlier ones may already have applied the config when a later one fails. — `envoy@b45fd5c1a6: source/common/common/containers.h:22-33` (loop returns on first error); PR #49640 description

Other quirks
- Subscription sharing: the key is `hash(ConfigSource) + "." + name`, per provider-manager category; a hash collision would alias subscriptions (TODO in code). — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:226-246`; https://github.com/envoyproxy/envoy/issues/11967 (open)
- Each category (HTTP, upstream HTTP, network, …) is its own singleton manager with its own subscription map. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.h:572,580-583`
- A subscription always asks for exactly one name; there is no wildcard. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:112-117`
- Extra resources in a SotW response are dropped by the mux before ECDS sees them. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_mux_impl.cc:512-536`; `source/extensions/config_subscription/grpc/watch_map.cc:343-352`
- Legacy SotW mux: any exception calls `onConfigUpdateFailed(UpdateRejected)` on every watch of that type on the stream. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_mux_impl.cc:451-455`
- Main changes that: "Subscriptions with no resource in the rejected response are no longer notified of the rejection, so one that is still waiting for its first resource keeps waiting". — `envoy@b45fd5c1a6: changelogs/current/minor_behavior_changes/config__continue-on-watch-update-error.rst:6-9`
- Delta removal branch does not mark the init target ready and has a debug-only `ASSERT(removed_resources.size() == 1)`. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:178-188`
- The gRPC subscription disables the initial-fetch timer before calling the delta callback. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_subscription_impl.cc:151-155`
- A user report of delta ECDS keeping Envoy from becoming ready (init dump shows "FilterConfigSubscription init …" unready) was closed stale without a fix. — https://github.com/envoyproxy/envoy/issues/30379
- Legacy mux TTL expiry passes every expired name to every watch of the type. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_mux_impl.cc:627-637`
- ECDS requests are not paused during an LDS update, so with ADS each new filter name is its own request. — `envoy@b45fd5c1a6: source/common/config/dependent_type_urls.cc:33-38`; https://github.com/envoyproxy/envoy/issues/32795
- Main only: with `config_source.ads`, the name is reserved in a process-wide registry; filter subscriptions share a name with each other but conflict with a bootstrap-module subscription of the same name. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:70-77`; `docs/root/configuration/overview/extension.rst:41-47`
- 1.31 fixed "a crash when reloading the HTTP Connection Manager via ECDS"; main fixes a use-after-free in the composite filter on ECDS update while a stream is paused. — `envoy@b45fd5c1a6: changelogs/1.31.0.yaml:213-215`; `changelogs/current/bug_fixes/composite__ecds-update-while-stream-paused.rst:1-7`

### Inferences
- Rejections that poison the cache include most real ones: proto constraint violations checked inside the factory, Wasm `on_configure` failure, and the Wasm or dynamic-module "NACK on cache miss". Type-URL mismatch, unknown factory and terminal-rule failures do not.
- A hash-equal resend is ACKed with the new `version_info`, but `last_` keeps the old version, so `config_dump` shows an older version than the server believes was ACKed.
- A server that wants a rejected config retried must change the `typed_config` content (the version alone is not enough), or send a different valid config first.
- Before a first good config the delta "does not exist" answer can leave a listener warming forever (timer disabled, target not released). Code reading only; **UNVERIFIED** by test.
- The legacy TTL expiry loop looks like it removes the config of every ECDS watch on a shared (ADS) SotW stream when any one TTL expires. Code reading only; **UNVERIFIED** by test. It cannot happen with one stream per subscription.

### Gaps
- Behaviour before 1.26 (where the hash was stored relative to validation) was not read.
- No test was run; all of section 4 rests on reading code plus issue #48760.

## 5. What can be delivered through ECDS, and with which constraints?

### Takeaway
Anything registered as a filter of the right category can be swapped, including code-carrying filters (Wasm, Lua, dynamic modules). Remote code fetch through ECDS only works in "NACK on cache miss" mode, which collides with the hash quirk above.

### Cited Findings

Wasm (`envoy.filters.http.wasm`, status alpha, security posture unknown — `envoy@b45fd5c1a6: source/extensions/extensions_metadata.yaml:836-842`)
- Code is an `AsyncDataSource` (`local` or `remote` with `http_uri` and required `sha256`). — `envoy@b45fd5c1a6: api/envoy/extensions/wasm/v3/wasm.proto:110-111`
- Remote fetch logs "Wasm remote code fetch is unstable and may cause a crash" on every use. — `envoy@b45fd5c1a6: source/extensions/common/wasm/wasm.cc:337-340`; https://github.com/envoyproxy/envoy/issues/25052 (open)
- Code cache is process-wide, keyed by `sha256`; entries unused for 24 h are evicted; a failed fetch is cached negatively for 10 s. — `envoy@b45fd5c1a6: source/extensions/common/wasm/wasm.cc:55-56,348-357,373-381`
- `nack_on_code_cache_miss`: "NACK the configuration update and do a background fetch to fill the cache, otherwise fetch the code asynchronously and enter warming state". — `envoy@b45fd5c1a6: api/envoy/extensions/wasm/v3/wasm.proto:126-129`
- In that mode a miss starts the fetch, returns false, and the plugin constructor throws "Unable to create Wasm plugin". — `envoy@b45fd5c1a6: source/extensions/common/wasm/wasm.cc:479-491,700-707`
- Without it, the fetch is tied to an init manager (`RemoteAsyncDataProvider`). — `envoy@b45fd5c1a6: source/extensions/common/wasm/wasm.cc:492-495`
- Failure policy: `FAIL_CLOSED` (default, HTTP 503), `FAIL_OPEN`, `FAIL_RELOAD`; `fail_open` is deprecated. — `envoy@b45fd5c1a6: api/envoy/extensions/wasm/v3/wasm.proto:23-42,183-198`
- "When on_start or on_configure return false during xDS updates the xDS configuration will be rejected". — `envoy@b45fd5c1a6: api/envoy/extensions/wasm/v3/wasm.proto:187-189`
- 1.40 changed VM and plugin identity (whole plugin config, runtime and capability restrictions are part of it). — `envoy@b45fd5c1a6: changelogs/1.40.0.yaml:1143-1150,1644-1651`
- A field report: Envoy "NACKs the configuration the first time", so a control plane must retry. — https://issues.redhat.com/browse/OSSM-992

Dynamic modules (`envoy.filters.http.dynamic_modules`, status stable, "requires trusted downstream and upstream" — `envoy@b45fd5c1a6: source/extensions/extensions_metadata.yaml:2663-2669`)
- The binary comes from `name` (search path) or `module` (`AsyncDataSource`: local file or remote HTTP). — `envoy@b45fd5c1a6: api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:88-96`
- Remote fetch was added in 1.38 with SHA-256 check, a temp file, `dlopen`, and a cache by SHA-256. — `envoy@b45fd5c1a6: changelogs/1.38.0.yaml:860-870`
- A failed remote fetch means "the filter is **not installed** and requests pass through unfiltered (fail-open)". — `envoy@b45fd5c1a6: api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:91-93`
- "When using module.remote with ECDS or per-route configurations, [nack_on_cache_miss] must be set to true"; warming mode "is not available in ECDS". — `envoy@b45fd5c1a6: api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:98-114`
- "Only the HTTP filter supports remote" module sources (stat description). — `envoy@b45fd5c1a6: docs/root/intro/arch_overview/advanced/dynamic_modules.rst:209`
- Bootstrap extensions reject a remote module source (1.40.0 fix). — `envoy@b45fd5c1a6: changelogs/1.40.0.yaml:251-256`
- Main: a bootstrap module can subscribe to one ECDS name; "Rejecting an update keeps the previous configuration and NACKs the response"; "Identical resends and empty state-of-the-world updates do not invoke the hook". — `envoy@b45fd5c1a6: docs/root/configuration/other_features/bootstrap_extensions/dynamic_modules.rst:307-332`

Other filters
- Lua: code is inline or a `DataSource` (`inline_code`, `source_codes`, `default_source_code`); status stable. — `envoy@b45fd5c1a6: api/envoy/extensions/filters/http/lua/v3/lua.proto:40,60,64`; `source/extensions/extensions_metadata.yaml:690-696`
- Golang filter (contrib): needs a shared object already on disk (`library_path`). — `envoy@b45fd5c1a6: api/contrib/envoy/extensions/filters/http/golang/v3alpha/golang.proto:42-48`
- ext_proc and ext_authz: config embeds a `GrpcService` (cluster name or `google_grpc` target). — `envoy@b45fd5c1a6: api/envoy/extensions/filters/http/ext_proc/v3/ext_proc.proto:129`
- Composite and matchers: ECDS works with `ExtensionWithMatcher` "for both the default filter configuration as well as for filters provided via the API". — `envoy@b45fd5c1a6: api/envoy/extensions/filters/network/http_connection_manager/v3/http_connection_manager.proto:1424-1427`
- A whole chain can be one ECDS resource: `FilterChainConfiguration` "can be used as the type inside of an ECDS TypedExtensionConfig … the types of all filters in the chain must be present in ExtensionConfigSource.type_urls". — `envoy@b45fd5c1a6: api/envoy/extensions/filters/http/composite/v3/composite.proto:72-80`
- Threat model: "Envoy currently has two dynamic filter extensions that support loadable code; WASM and Lua. In both cases, we assume that the dynamically loaded code is trusted." — `envoy@b45fd5c1a6: docs/root/intro/arch_overview/security/threat_model.rst:149-152`

Message size
- `envoy_grpc.max_receive_message_length`: "Defaults to 0, which means unlimited"; over the limit the stream ends with `RESOURCE_EXHAUSTED`. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/grpc_service.proto:64-68`; `source/common/grpc/async_client_impl.cc:58-59,155`

### Inferences
- Remote Wasm or a remote dynamic module through ECDS: the first push is NACKed on a cache miss, and by section 4 the rejected config is cached. An identical resend is then ACKed without loading the plugin. The retry must differ in content, or the code must be in the cache before the first push. This is the most important operational trap for a third-party server. Derived from `wasm.cc:479-491,700-707` plus `config_discovery_impl.cc:136-167`; **UNVERIFIED** by test.
- RBAC, rate limit, ext_authz, ext_proc and Lua need no code fetch, so they are the low-risk ECDS payloads. Filters that name clusters depend on the first control plane to provide those clusters. Whether a missing cluster is rejected at ECDS time is **UNVERIFIED**.
- Inline Wasm in `vm_config.code.local.inline_bytes` makes responses megabytes large. Envoy's own client does not cap it by default, but the server side and `config_dump` output grow with it.

### Gaps
- The gRPC C-core receive limit for `google_grpc` (commonly 4 MiB unless `channel_args` sets `grpc.max_receive_message_length`) was not verified in source: **UNVERIFIED**.
- Per-filter behaviour of RBAC, rate limit and ext_authz under ECDS was not tested.

## 6. How does Envoy authenticate to a management server, and how does it reconnect?

### Takeaway
With `envoy_grpc`, authentication is the cluster's TLS transport socket plus static `initial_metadata`; there is no first-class rotating bearer token. `google_grpc` has call credentials, including a file-based plugin that re-reads the file, but it is a build-time option. Reconnect uses jittered exponential backoff, 500 ms to 30 s by default.

### Cited Findings

`envoy_grpc`
- "SSL credentials will be supplied in the Cluster transport_socket". — `envoy@b45fd5c1a6: api/envoy/config/core/v3/grpc_service.proto:37-40`
- `authority` sets `:authority` only; SNI comes from the cluster's transport socket. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/grpc_service.proto:42-46`
- `GrpcService.initial_metadata`: "additional ad hoc authorization headers", with the custom request header syntax. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/grpc_service.proto:357-362`
- The metadata parser is built once from `initial_metadata` and evaluated when each stream starts. — `envoy@b45fd5c1a6: source/common/grpc/async_client_impl.cc:65-67,222`
- `%FILE_CONTENT(path)%` and `%SECRET(name)%` formatters exist since 1.38 but are extensions that "must be explictly configured" in a formatter list. — `envoy@b45fd5c1a6: docs/root/configuration/advanced/substitution_formatter.rst:1921-1943`; `changelogs/1.38.0.yaml:765`
- The Envoy gRPC client "does not include advanced gRPC features such as OAuth2". — `envoy@b45fd5c1a6: docs/root/intro/arch_overview/other_protocols/grpc.rst:70-72`
- File-based SDS (`path_config_source`) watches or polls the certificate and key files, which gives rotating client certificates for the xDS cluster. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/config_source.proto:160-163,198-211`
- Async-client streams run the cluster's upstream HTTP filter chain. — `envoy@b45fd5c1a6: source/common/router/upstream_request.cc:174`; `source/common/http/async_client_impl.h:317`; confirmed indirectly by `changelogs/1.40.0.yaml:414-418` ("when the filter runs in an upstream filter chain driven by the async client")
- `envoy.filters.http.credential_injector` is registered as an upstream HTTP filter (alpha). — `envoy@b45fd5c1a6: source/extensions/extensions_metadata.yaml:503-509`

`google_grpc`
- Channel credentials (`ssl_credentials` with root certs, private key, cert chain; Google default; local) and call credentials (access token, GCE, refresh token, service-account JWT, IAM, `from_plugin`, `sts_service`). — `envoy@b45fd5c1a6: api/envoy/config/core/v3/grpc_service.proto:105-256,290-302`
- `envoy.grpc_credentials.file_based_metadata` (alpha): `secret_data`, `header_key` (default `authorization`), `header_prefix`. — `envoy@b45fd5c1a6: api/envoy/config/grpc_credential/v3/file_based_metadata.proto:21-36`; `source/extensions/extensions_metadata.yaml:1238-1242`
- It reads the data source inside `GetMetadata`, that is per call. — `envoy@b45fd5c1a6: source/extensions/grpc_credentials/file_based_metadata/config.cc:66-79`
- Build availability: can be compiled out with `--define google_grpc=disabled`; then config fails with "Google C++ gRPC client is not linked". — `envoy@b45fd5c1a6: bazel/README.md:626`; `source/common/grpc/async_client_manager_impl.cc:95-101`
- Not deprecated: no `deprecated` option on the field in main. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/grpc_service.proto:339-350`
- Docs: "It is recommended to use the Envoy gRPC client in most cases". — `envoy@b45fd5c1a6: docs/root/intro/arch_overview/other_protocols/grpc.rst:82-85`
- `GrpcService.retry_policy` is ignored by `google_grpc`. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/grpc_service.proto:369-372`
- istio/proxy sets `google_grpc=disabled` only under its `compile-time-options` config and builds `envoy.grpc_credentials.file_based_metadata`. — `istio-proxy@82aba31a60: envoy.bazelrc:261`; `istio-proxy@82aba31a60: bazel/extension_config/extensions_build_config.bzl:48`

Reconnect and backoff (same in 1.39.2 and main; `backoff_strategy.cc` and `grpc_subscription_factory.cc` are byte-identical)
- Defaults: base 500 ms, cap 30 000 ms. — `envoy@b45fd5c1a6: envoy/config/subscription_factory.h:34-35`
- Each delay is `random % current_interval`; the interval then doubles up to the cap. — `envoy@b45fd5c1a6: source/common/common/backoff_strategy.cc:13-21`
- The interval resets when any message is received. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_stream.h:95-97`
- The timer is armed on remote close and on failure to open a stream; there is no retry limit. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_stream.h:71-76,112-123,173-175`
- Configurable only through `envoy_grpc.retry_policy.retry_back_off`; if `max_interval` is unset it is 10 × base. — `envoy@b45fd5c1a6: api/envoy/config/core/v3/grpc_service.proto:48-62`; `source/common/config/utility.h:486-523`
- Close with `DeadlineExceeded`, `ResourceExhausted` or `Unavailable` is logged at debug at first; other codes warn at once. — `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_stream.h:236-247`

### Inferences
- `GrpcService.initial_metadata` has no place to register formatter extensions (`HeaderParser::configure` gets only the header list), so `%FILE_CONTENT%` cannot be used there. A rotating bearer token with `envoy_grpc` therefore needs an upstream HTTP filter on the static xDS cluster (credential injector with a file-backed generic secret). Both halves are code reading; the end-to-end setup is **UNVERIFIED**.
- mTLS with file-based SDS on the static cluster is the best-supported way to authenticate Envoy to a second server.
- With `google_grpc` the Envoy-level backoff keeps its defaults (no `retry_policy` is read), and the gRPC library adds its own channel backoff: **UNVERIFIED**.

### Gaps
- Whether released Istio proxy binaries link the Google gRPC client was not confirmed from a binary: **UNVERIFIED**.
- No GitHub issue proposing deprecation of `google_grpc` was found with title searches; absence is not proof.

## 7. What does Envoy say about trust, and what does `/config_dump` expose?

### Takeaway
Envoy treats the management server as trusted and does not harden the xDS wire protocol. `config_dump` redacts only fields annotated `sensitive`, so secrets embedded in ECDS filter configs are usually printed in clear.

### Cited Findings
- "The control plane management server is generally trusted. We do not consider wire-level exploits against the xDS transport protocol to be a concern as a result. However, the configuration delivered to Envoy over xDS may originate from untrusted sources and may not be fully sanitized." — `envoy@b45fd5c1a6: docs/root/intro/arch_overview/security/threat_model.rst:90-96`; https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/security/threat_model
- A new feature whose config "always results in a data plane crash … might be classified as something the trusted control plane should disallow, and be fixed in the clear". — `envoy@b45fd5c1a6: docs/root/intro/arch_overview/security/threat_model.rst:98-106`
- Side-call services (ext_authz, rate limit, credential suppliers) are assumed trusted. — `envoy@b45fd5c1a6: docs/root/intro/arch_overview/security/threat_model.rst:108-110`
- New on main: "Issues that can only be exploited via Envoy's admin interface are not covered by the threat model". — `envoy@b45fd5c1a6: docs/root/intro/arch_overview/security/threat_model.rst:73-78` (absent in `envoy@v1.39.2`)
- Subscription sharing uses a weak hash; the maintainers note this is acceptable only because the control plane is trusted, and name the two-control-plane case as the risk. — https://github.com/envoyproxy/envoy/issues/11967
- `config_dump` redaction: the whole dump passes through `MessageUtil::redact`. — `envoy@b45fd5c1a6: source/server/admin/config_dump_handler.cc:178`
- Redaction replaces fields annotated `udpa.annotations.sensitive` with `[redacted]`; `Any` and `TypedStruct` are unpacked first. — `envoy@b45fd5c1a6: source/common/protobuf/utility.cc:485-540,596-654`
- Limitation: it fails for `Struct`-encoded messages and for an `Any` whose type "isn't registered with the binary". — `envoy@b45fd5c1a6: source/common/protobuf/utility.h:613`; `source/common/protobuf/utility.cc:516-522`
- Admin docs: Envoy "will attempt to redact the private_key and password fields from any certificates it finds". — `envoy@b45fd5c1a6: docs/root/operations/admin.rst:164-169`
- SDS secrets: `GenericSecret.secret` and `secrets`, `TlsCertificate.private_key`, `pkcs12`, `password`, private key provider config and session ticket keys are annotated sensitive; the secret manager redacts each dumped secret. — `envoy@b45fd5c1a6: api/envoy/extensions/transport_sockets/tls/v3/secret.proto:27,31`; `api/envoy/extensions/transport_sockets/tls/v3/common.proto:243,269,284,310,369`; `source/common/secret/secret_manager_impl.cc:218-387`
- ECDS dump: one section per category (`ecds_filter_http`, `ecds_filter_upstream_http`, `ecds_filter_network`, `ecds_filter_upstream_network`, `ecds_filter_tcp_listener`, `ecds_filter_udp_listener`, `ecds_filter_udp_session`, `ecds_filter_quic_listener`), each entry with the full config, `version_info` and `last_updated`. — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.h:712-845`; `source/common/filter/config_discovery_impl.cc:306-324`
- Only subscriptions that hold a config are dumped (since 1.30). — `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:311`; `changelogs/1.30.0.yaml:229-231`
- `name_regex` matches the ECDS filter name. — `envoy@b45fd5c1a6: docs/root/operations/admin.rst:225-227`
- No `sensitive` annotation exists in the Wasm, Lua, ext_proc or dynamic-module protos, nor on `HeaderValue` in `base.proto` (grep of `api/envoy` on main: 29 annotated fields, none in those files).

### Inferences
- Credentials placed in a Wasm plugin `configuration`, in Lua source, or in `GrpcService.initial_metadata` of an ECDS-delivered filter are visible to anyone who can read `/config_dump`. A server should deliver such values through SDS references where the filter supports them.
- A payload sent as `TypedStruct` or as an unknown `Any` is never redacted.

### Gaps
- Not every filter proto was checked for `sensitive` fields; only the list above.

## 8. Which CVEs or advisories come from the xDS client, ECDS or Wasm config handling?

### Takeaway
No published Envoy advisory has its root cause in the ECDS client. Config-driven crashes are usually fixed in the open as bugs, in line with the threat model, so a server must assume that a bad config can crash or freeze a proxy.

### Cited Findings
- The published advisory list (133 entries on 2026-12-08, `gh api repos/envoyproxy/envoy/security-advisories`) has no entry naming ECDS or the xDS subscription code. — https://github.com/envoyproxy/envoy/security/advisories
- CVE-2022-23606: "Crash when a cluster is deleted via Cluster Discovery Service"; recursion while closing idle connections exhausts the stack. — https://github.com/envoyproxy/envoy/security/advisories/GHSA-9vp2-4cp7-vvxf
- CVE-2024-23323: "Excessive CPU usage when URI template matcher is configured using regex" (config-driven). — https://github.com/envoyproxy/envoy/security/advisories/GHSA-x278-4w4x-r7ch
- CVE-2024-39305: use-after-free "when route hash policy is configured with cookie attributes" (config-driven). — https://github.com/envoyproxy/envoy/security/advisories/GHSA-fp35-g349-h66f
- CVE-2026-73552: "HTTP RBAC safe_regex can fail open on RFC-valid obs-text header values". — https://github.com/envoyproxy/envoy/security/advisories/GHSA-23xh-2qxr-3xv8
- CVE-2025-62504 and CVE-2023-27492: Lua filter crashes on large bodies. — https://github.com/envoyproxy/envoy/security/advisories/GHSA-gcxr-6vrp-wff3 ; https://github.com/envoyproxy/envoy/security/advisories/GHSA-wpc2-2jp6-ppg2
- CVE-2026-47207 and CVE-2025-30157: ext_proc crashes. — https://github.com/envoyproxy/envoy/security/advisories/GHSA-68cv-hq5f-g6xv ; https://github.com/envoyproxy/envoy/security/advisories/GHSA-cf3q-gqg7-3fm9
- ECDS memory-safety bugs fixed without a CVE: upstream HTTP filters via ECDS (1.28.0 crash, 1.40.0 use-after-free), HCM reload via ECDS (1.31.0), composite filter on ECDS update (main). — `envoy@b45fd5c1a6: changelogs/1.28.0.yaml:160-162`; `changelogs/1.40.0.yaml:901-912`; `changelogs/current/bug_fixes/composite__ecds-update-while-stream-paused.rst:1-7`
- Older reports: "Segfault from ECDS update", "Segmentation fault during file-based ECDS update". — https://github.com/envoyproxy/envoy/issues/14930 ; https://github.com/envoyproxy/envoy/issues/33801
- Remote Wasm fetch can crash the proxy; the issue is open since 2023. — https://github.com/envoyproxy/envoy/issues/25052

### Inferences
- Lessons for a server: validate configs before pushing (ideally against the exact Envoy version), roll out gradually, watch `update_rejected` and `config_fail`, and never rely on NACK alone as a safety net because of the cache-poisoning bug.
- ECDS on upstream HTTP filters and on the composite filter has the youngest and most bug-prone code paths.

### Gaps
- CVE descriptions were read only for CVE-2022-23606; the others are cited by title.

## 9. Which other xDS clients exist, and could they consume ECDS or SDS?

### Takeaway
None of the non-Envoy clients checked speaks ECDS. Only Envoy-based data planes (including Cilium's embedded Envoy) can consume an ECDS or SDS server.

### Cited Findings
- gRPC proxyless: "LDS->RDS->CDS->EDS flow" over an ADS stream (gRFC A27); "only ADS is supported" and child `ConfigSource`s must be `ads`. — https://github.com/grpc/grpc/blob/master/doc/grpc_xds_features.md ; `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:266-270`
- gRPC security "uses certificate providers instead of SDS" (gRFC A29). — https://github.com/grpc/grpc/blob/master/doc/grpc_xds_features.md ; https://github.com/grpc/proposal/blob/master/A29-xds-tls-security.md
- The gRPC feature table has no ECDS or extension-config-discovery row (text search of the file on 2026-12-08); it does list xDS federation (A47) and xDS fallback (A71). — https://github.com/grpc/grpc/blob/master/doc/grpc_xds_features.md
- Cilium: the agent's xDS server defines type URLs for Listener, RouteConfiguration, Cluster, ClusterLoadAssignment, Secret, plus `cilium.NetworkPolicy` and `cilium.NetworkPolicyHosts`; no `TypedExtensionConfig`. — https://github.com/cilium/cilium/blob/main/pkg/envoy/resources.go (lines 30-55 at fetch time)
- Istio ztunnel: a delta ADS client for `istio.workload.Address` and `istio.security.Authorization`; certificates come from `IstioCertificateService`, not SDS. — https://github.com/istio/ztunnel/blob/master/src/xds/types.rs (lines 44-46); https://github.com/istio/ztunnel/blob/master/src/xds/client.rs (line 425: "AdsClient provides a (mostly) generic DeltaAggregatedResources XDS client"); https://github.com/istio/ztunnel/blob/master/src/identity/caclient.rs
- agentgateway (local checkout at commit 6243c197, 2026-12-02): a delta ADS client (`crates/xds/src/client.rs:439,642`) for three types: `istio.workload.Address`, `istio.security.Authorization`, `agentgateway.dev.resource.Resource` (`crates/agentgateway/src/state_manager.rs:27-31`); it has its own CA client (`crates/agentgateway/src/lib.rs:13,56`).
- agentgateway speaks Envoy's side-call protocols as a client: ext_proc, ext_authz and rate limit (`crates/agentgateway/src/http/ext_proc.rs:524`, `ext_authz.rs:567`, `remoteratelimit.rs:446`).

### Inferences
- gRPC proxyless: cannot use a second server per resource (ADS only), has no SDS, and shows no ECDS. Not a consumer.
- Cilium: the proxy is Envoy, so the client code exists, but the agent owns the bootstrap and serves xDS over a local socket; an external ECDS server would need a static cluster in that bootstrap. Not a practical consumer today.
- ztunnel and agentgateway: custom resource types over delta ADS, no Envoy filter model. Not consumers of ECDS or SDS. agentgateway could be reached by a policy server through ext_proc or ext_authz instead.

### Gaps
- No search was made for in-progress gRFCs on ECDS for gRPC: **UNVERIFIED** that none exists.
- Whether cilium-envoy compiles in the ECDS-capable extensions a third party would want was not checked.
