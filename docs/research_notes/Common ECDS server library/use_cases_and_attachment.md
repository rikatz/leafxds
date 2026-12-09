# Use cases and attachment mechanisms for a reusable third-party xDS (ECDS) server library

Research date: 2026-12-08. Research only; no implementation code.

**Source key.** Code is cited as `project@shortsha: path:line`. All clones were read-only.

| Key | Repository and commit read | Latest release on 2026-12-08 |
| --- | --- | --- |
| `envoy@b45fd5c1` | envoyproxy/envoy main (`VERSION.txt` = 1.41.0-dev) | v1.40.2 (GitHub releases API) |
| `istio@a68857f` | istio/istio master | 1.32.1 (GitHub releases API) |
| `istio-api@0b6d841` | istio.io/api `v1.32.0-alpha.0.0.20261130232941-0b6d841b7a80`, the version pinned by `istio@a68857f: go.mod:102` | n/a |
| `istio-proxy@82aba31` | istio/proxy master | n/a |
| `gateway@4b0f61c` | envoyproxy/gateway main | v1.10.0, 2026-11-06 (GitHub releases API) |
| `kgateway@bb9b486` | kgateway-dev/kgateway main | v2.5.2 (stated by the research coordinator; not re-checked) |
| `cilium@282a1186` | cilium/cilium main | v1.20.5 (stated by the research coordinator; not re-checked) |
| `cilium-proxy@0c9c33f` | cilium/proxy main, read through the GitHub contents API | n/a |
| `kuma@6d104cc` | kumahq/kuma master | not checked |
| `gcp@bb8feea` | envoyproxy/go-control-plane main | not checked |
| `cko@b008a6c` | coraza-kubernetes-operator (first consumer), 2026-12-08 | n/a |
| `agentgateway@6243c197` | agentgateway, 2026-12-02 | n/a |
| `waf-dynamic@2536932` | WAF dynamic-module wrapper, 2026-10-01. **Possibly outdated**; its reload document is a plan, not an implementation | n/a |
| `coraza-rs@28e766c` | WAF Wasm filter, 2026-12-07 (only the directory layout was read) | n/a |

**Labels.** DOCUMENTED = documented and supported by the project. POSSIBLE-UNSUPPORTED = the API permits it, but the project does not support or test it. SPECULATION = my reasoning, no evidence of anyone doing it. UNVERIFIED = I could not check it.

---

## 1. Attachment mechanisms: which API lets a third party insert a `config_discovery` filter and the means to reach its server

### Takeaway

Only Istio has a proven path today (an `EnvoyFilter`, as the first consumer does), and that API is alpha-versioned and explicitly unsupported in OpenShift Service Mesh and unusable in Google's managed mesh. Envoy Gateway and Kuma have raw-patch APIs that can express the same attachment but are unstable or untested for it; kgateway, Contour, Consul and agentgateway have no API that can do it; Cilium's proxy build lacks the credential extension the first consumer relies on.

### Cited Findings

**What Envoy itself requires (common to every control plane)**

- ECDS is accepted for downstream network filters, upstream network filters, listener filters, UDP session filters and HTTP filters; the resource name is the filter name. — `envoy@b45fd5c1: api/envoy/service/extension/v3/config_discovery.proto:20,33`; fields at `api/envoy/config/listener/v3/listener_components.proto:48,346`, `api/envoy/config/cluster/v3/filter.proto:39`, `api/envoy/extensions/filters/network/http_connection_manager/v3/http_connection_manager.proto:1428`, `api/envoy/extensions/filters/udp/udp_proxy/v3/udp_proxy.proto:71`
- The composite HTTP filter can also take a per-match-action ECDS source (`DynamicConfig`), and a `FilterChainConfiguration` may be the ECDS payload type. — `envoy@b45fd5c1: api/envoy/extensions/filters/http/composite/v3/composite.proto:78,83,92,110`
- `ExtensionConfigSource` carries the config source, a required list of permitted `type_urls`, an optional `default_config`, and `apply_default_config_without_warming`. — `envoy@b45fd5c1: api/envoy/config/core/v3/config_source.proto:286-302`
- A non-ADS config source cannot use the aggregated API types: Envoy returns "Unsupported config source AGGREGATED_GRPC" / "AGGREGATED_DELTA_GRPC". A third-party server is therefore reached with `GRPC` or `DELTA_GRPC`, never ADS. — `envoy@b45fd5c1: source/common/config/subscription_factory_impl.cc:89,91`
- The gRPC client is either `envoy_grpc` (needs a named cluster; TLS comes from the cluster's transport socket; offers `max_receive_message_length`) or `google_grpc` (needs no cluster; carries channel and call credentials and a `credentials_factory_name`). — `envoy@b45fd5c1: api/envoy/config/core/v3/grpc_service.proto:33-68,100,323`
- `GrpcService.initial_metadata` is a list of static header values; there is no file-backed source there. — `envoy@b45fd5c1: api/envoy/config/core/v3/grpc_service.proto:362`
- The Google gRPC client is a compile-time option (`--define google_grpc=disabled`), and `envoy.grpc_credentials.file_based_metadata` is a separately listed extension in the upstream build. — `envoy@b45fd5c1: bazel/README.md:626`, `source/extensions/extensions_build_config.bzl:60`

**How the first consumer attaches (reference pattern)**

- One `EnvoyFilter` per Engine with two patches: `applyTo: CLUSTER` (HTTPS cluster for the Wasm binary) and `applyTo: HTTP_FILTER` inserted before the router. — `cko@b008a6c: internal/controller/engine_controller_envoyfilter.go:196,213`
- The HTTP filter uses `config_discovery` with `google_grpc`, inline CA, `credentials_factory_name: envoy.grpc_credentials.file_based_metadata`, the pod's service-account token file as bearer token, a 16 MiB receive limit, `set_node_on_first_message_only`, two permitted type URLs (Wasm and RBAC) and an RBAC default applied without warming. — `cko@b008a6c: internal/controller/engine_controller_envoyfilter.go:68,71,77,405,415-416,426`
- An `envoy_grpc` fallback cluster for ECDS was deliberately not built. — `cko@b008a6c: internal/controller/engine_controller_envoyfilter.go:190`
- Validated only on upstream Istio 1.31.1 on KIND; OpenShift compatibility is explicitly not established, and the OpenShift proxy image's credential extension is unverified. — `cko@b008a6c: design/002-ecds-rule-distribution.md:5,92`

**Per control plane**

| Control plane | API that can express the attachment | Status in latest release | Can add the cluster? | Credential the proxy can present | Verdict |
| --- | --- | --- | --- | --- | --- |
| Istio 1.32 | `EnvoyFilter` (`HTTP_FILTER`, `CLUSTER`, `BOOTSTRAP` patches) | `networking.istio.io/v1alpha3`, release channel "extended" | Yes | Service-account token file; `file_based_metadata` compiled in | Works; proven by first consumer. POSSIBLE-UNSUPPORTED in the sense that Istio does not test this use |
| OpenShift Service Mesh 3.x | Same `EnvoyFilter` | Developer Preview; unsupported unless explicitly documented | Yes | UNVERIFIED for the Red Hat proxy image | POSSIBLE-UNSUPPORTED |
| Google Cloud Service Mesh (managed) | `EnvoyFilter` subset | Only `HTTP_FILTER`, four named filter types | No | n/a | Not possible |
| Envoy Gateway 1.10 | `EnvoyPatchPolicy` (JSONPatch on xDS); or an Extension Server | `v1alpha1`, disabled by default, documented as permanently unstable | Yes | No token by default; EG-audience token only in gateway-namespace mode; EG-issued client certificate | POSSIBLE-UNSUPPORTED |
| kgateway 2.5 | none | n/a | n/a | Projected token with audience `kgateway` | Not possible through a user API |
| Cilium 1.20 | `CiliumEnvoyConfig` (whole Listener/Cluster resources) | `cilium.io/v2`, "implementation detail", cluster-admin only | Yes | `file_based_metadata` not compiled in | POSSIBLE-UNSUPPORTED, UNVERIFIED end to end |
| Contour 1.33 | none | n/a | n/a | n/a | Not possible |
| Consul | none (`property-override` edits fields only) | n/a | No | n/a | Not possible |
| Kuma | `MeshProxyPatch` | `v1alpha1` policy | Yes | Dataplane token file; Kuma itself uses `file_based_metadata` | POSSIBLE-UNSUPPORTED, UNVERIFIED end to end |
| Agent Router (formerly Envoy AI Gateway) | inherits Envoy Gateway | see Envoy Gateway | see Envoy Gateway | see Envoy Gateway | Same as Envoy Gateway |
| agentgateway | none; not Envoy | n/a | n/a | n/a | Not applicable |

Evidence for each row:

*Istio*
- `EnvoyFilter` is `v1alpha3`, release channel `extended`, with `applyTo` values including `HTTP_FILTER`, `CLUSTER`, `EXTENSION_CONFIG` and `BOOTSTRAP`. — `istio-api@0b6d841: networking/v1alpha3/envoy_filter.proto:443,473,489,492,495`
- The API reference warns: "Some aspects of this API are deeply tied to the internal implementation in Istio networking subsystem ... any envoy configuration provided through this mechanism should be carefully monitored across Istio proxy version upgrades". — `istio-api@0b6d841: networking/v1alpha3/envoy_filter.proto:36-40`; [Istio EnvoyFilter reference](https://istio.io/latest/docs/reference/config/networking/envoy-filter/)
- `EnvoyFilter` `targetRefs` accepts Gateway, GatewayClass, Service (waypoints) and ServiceEntry. — [Istio EnvoyFilter reference](https://istio.io/latest/docs/reference/config/networking/envoy-filter/)
- `applyTo: EXTENSION_CONFIG` makes **istiod** serve the ECDS resource from the patch; it does not point Envoy at another server. — `istio@a68857f: pilot/pkg/networking/core/envoyfilter/extension_configuration_patch.go:28-34`
- `TrafficExtension` (introduced in Istio 1.30, alpha, "replaces `WasmPlugin` as the primary proxy extensibility mechanism") supports only Wasm and Lua; it has no field for an external config source. — [Istio blog, Introducing the TrafficExtension API](https://istio.io/latest/blog/2026/traffic-extension-api/); `istio-api@0b6d841: extensions/v1alpha1/traffic_extension.proto:289,296,373-378`
- The Istio agent rewrites Wasm ECDS resources that pass through it (istiod's ADS path); non-Wasm ECDS resources are passed through untouched. — `istio@a68857f: pkg/trafficextension/convert.go:124`
- The first consumer found no supported way to combine `WasmPlugin` (for the OCI module) with its own ECDS server. — `cko@b008a6c: design/002-ecds-rule-distribution.md:166-167`
- The Istio proxy build includes `envoy.grpc_credentials.file_based_metadata`, the Wasm, Lua, ext_proc, credential_injector and dynamic-module HTTP filters. Google gRPC is disabled only in the `compile-time-options` build configuration. — `istio-proxy@82aba31: bazel/extension_config/extensions_build_config.bzl:48,127,132,150,161,163`; `istio-proxy@82aba31: envoy.bazelrc:261`
- Istio has no first-class dynamic-module API. An open issue proposes one; a maintainer wrote that dynamic modules should be "configured by `EnvoyFilter` except for HTTP Filters, for which we could extend the new `TrafficExtension` API"; an RFC is in draft. — [istio/istio#59839](https://github.com/istio/istio/issues/59839) (opened 2026-04-11, open on 2026-12-08); no dynamic-module handling exists under `pilot/` in `istio@a68857f` (only the generated type list `pkg/config/xds/filter_types.gen.go`)

*OpenShift Service Mesh and managed meshes*
- Red Hat lists the `EnvoyFilter` API as Developer Preview in OSSM 3.0 through 3.3 and states it is unsupported except where explicitly documented. — [OSSM 3.3 feature support tables](https://docs.redhat.com/en/documentation/red_hat_openshift_service_mesh/3.3/html/release_notes/ossm-release-notes-feature-support-tables). **Caveat:** the page returned HTTP 403 to a direct fetch; this statement comes from the search-engine summary of that page and of the 3.0/3.1/3.2 equivalents, so the exact wording is UNVERIFIED.
- Google's managed mesh supports, for `EnvoyFilter`, "only `HTTP_FILTER`", only `INSERT_FIRST` and `INSERT_BEFORE`, no `targetRefs`, and four extension types (local rate limit, gRPC-Web, compressor, Lua preview). — [Cloud Service Mesh, data plane extensibility with EnvoyFilter](https://docs.cloud.google.com/service-mesh/docs/data-plane-extensibility)

*Envoy Gateway*
- `EnvoyExtensionPolicy` (`v1alpha1`) offers `wasm`, `extProc`, `lua`, `dynamicModule` and `backends`; none has an external config-source field. — `gateway@4b0f61c: api/v1alpha1/envoyextensionypolicy_types.go:45-107`
- Envoy Gateway's translator emits no `config_discovery` anywhere (search for `ConfigDiscovery` / `config_discovery` in non-test Go under `internal/xds/translator` returns nothing). — `gateway@4b0f61c: internal/xds/translator/`
- `EnvoyPatchPolicy` is disabled by default behind `extensionApis.enableEnvoyPatchPolicy`; the documentation says "this API is unstable and the outcome may change across versions. Use at your own risk" and "This API will always be an unstable API". — `gateway@4b0f61c: api/v1alpha1/envoygateway_types.go:430`; `gateway@4b0f61c: site/content/en/latest/tasks/extensibility/envoy-patch-policy.md:8,48,773`
- `EnvoyPatchPolicy` can patch Listener, RouteConfiguration, Cluster, ClusterLoadAssignment and Secret, and an `add` with an empty path adds a complete new resource. — `gateway@4b0f61c: api/v1alpha1/envoypatchpolicy_types.go:92`; `gateway@4b0f61c: internal/xds/translator/jsonpatch.go:84-86`
- The Extension Server is a single `extensionManager` in the static `EnvoyGateway` configuration, with hooks `VirtualHost`, `Route`, `HTTPListener`, `Cluster`, `Endpoints`, `Translation` and `Secret`. — `gateway@4b0f61c: api/v1alpha1/envoygateway_types.go:109`; `gateway@4b0f61c: api/v1alpha1/shared_types.go:437-443`
- Proxy pods have `automountServiceAccountToken: false`. A projected token exists only in gateway-namespace mode, at `/var/run/secrets/token/sa-token`, with the Envoy Gateway service as audience. The proxy's xDS client certificate is at `/certs/tls.crt`. — `gateway@4b0f61c: internal/infrastructure/kubernetes/proxy/resource_provider.go:42,45,281,564,789`; `gateway@4b0f61c: internal/infrastructure/kubernetes/proxy/resource.go:364-392`
- The default proxy image is the upstream Envoy distroless image. — `gateway@4b0f61c: api/v1alpha1/shared_types.go:29`
- A community member reports running a Coraza Go filter on Envoy Gateway "by using the contrib image and EnvoyPatchPolicy" (2025-10-01), which shows `EnvoyPatchPolicy` is used in practice to insert unsupported filters. — [envoyproxy/gateway#671](https://github.com/envoyproxy/gateway/issues/671)

*kgateway*
- The user APIs are `TrafficPolicy`, `ListenerPolicy`, `BackendConfigPolicy`, `GatewayExtension`, `GatewayParameters`, `DirectResponse`, `Backend`. `GatewayExtension` types are `ExtAuth;ExtProc;RateLimit;JWT;OAuth2`. No type mentions Wasm. — `kgateway@bb9b486: api/v1alpha1/kgateway/` (file list); `kgateway@bb9b486: api/v1alpha1/kgateway/gateway_extensions_types.go:52`; [kgateway custom resources](https://kgateway.dev/docs/envoy/latest/about/custom-resources/)
- No non-generated Go file under `pkg/` or `internal/` references `ConfigDiscovery`. — `kgateway@bb9b486`
- Extension is a compile-time plugin system "that allows users to add their own custom logic to the control plane". — `kgateway@bb9b486: devel/architecture/overview.md:13-18,37-42`
- Wasm requests were closed as not planned; maintainers pointed to ext_proc. — [kgateway#11454](https://github.com/kgateway-dev/kgateway/issues/11454), [kgateway#13450](https://github.com/kgateway-dev/kgateway/issues/13450)
- kgateway ships its own Envoy wrapper image with in-tree dynamic modules, and users reported that "the upstream envoy image does not seem to play nicely with kgateway". — `kgateway@bb9b486: internal/envoy_modules`, `internal/envoyinit`; [kgateway#14193](https://github.com/kgateway-dev/kgateway/issues/14193)
- Proxy pods have `automountServiceAccountToken: false` and a projected token `xds-token` with audience `kgateway` mounted at `/var/run/secrets/tokens`. — `kgateway@bb9b486: pkg/kgateway/helm/envoy/templates/serviceaccount.yaml:16`; `kgateway@bb9b486: pkg/kgateway/helm/envoy/templates/deployment.yaml:100-102,351-355`

*Cilium*
- `CiliumEnvoyConfig` accepts whole Listener, RouteConfiguration, Cluster, ClusterLoadAssignment and Secret resources. — `cilium@282a1186: pkg/k8s/apis/cilium.io/v2/cec_types.go:74-79`
- The docs say CEC has "only minimal validation", that CEC resources "are implementation details" to be "treated as cluster admin resources", and that the Cilium Envoy build "does not contain many of the Envoy extensions". — `cilium@282a1186: Documentation/network/servicemesh/l7-traffic-management.rst:29-40,77-83`
- In the Cilium proxy build, `envoy.grpc_credentials.file_based_metadata`, the Lua filter, `credential_injector` and every dynamic-module extension are commented out; the Wasm HTTP filter, Wasm runtimes, ext_authz, ext_proc, jwt_authn, oauth2 and RBAC are enabled. — `cilium-proxy@0c9c33f: envoy_build_config/extensions_build_config.bzl:11,60,184,189-190,208,218-219,225,233,434-437`
- Cilium's Envoy runs as a DaemonSet (`cilium-envoy`). — `cilium@282a1186: install/kubernetes/cilium/values.yaml:3170`

*Contour*
- Contour's alpha API has `ExtensionService` and configuration types only; there is no patch API. — [projectcontour/contour `apis/projectcontour/v1alpha1`](https://github.com/projectcontour/contour/tree/main/apis/projectcontour/v1alpha1)
- Requests for Wasm, generic Envoy filters and an extension strategy were all closed as not planned. — [contour#2385](https://github.com/projectcontour/contour/issues/2385), [contour#3006](https://github.com/projectcontour/contour/issues/3006), [contour#4276](https://github.com/projectcontour/contour/issues/4276), [contour#5123](https://github.com/projectcontour/contour/issues/5123)
- Contour is still maintained: latest release v1.33.8 on 2026-10-31, repository not archived. — GitHub API, `repos/projectcontour/contour`

*Consul*
- Built-in Envoy extensions are a fixed list (ext-authz, fault injection, Lua, Lambda, OpenTelemetry access logging, property override, Wasm; ext-proc in the v2.0.x docs). — [Consul Envoy extensions overview](https://developer.hashicorp.com/consul/docs/envoy-extension)
- `property-override` works on `cluster`, `cluster-load-assignment`, `route` and `listener` resources with `add` and `remove` on fields; "Consul returns an error if the target field does not exist in the corresponding schema". It is described as setting properties "on the Envoy resources Consul generates". — [Consul property-override reference](https://developer.hashicorp.com/consul/docs/reference/proxy/extensions/property-override)

*Kuma*
- `MeshProxyPatch` modifies clusters, listeners, network filters, HTTP filters and virtual hosts; clusters support `Add`, and HTTP filters support `AddFirst`/`AddBefore` and JSON patches. — `kuma@6d104cc: pkg/plugins/policies/meshproxypatch/api/v1alpha1/meshproxypatch.go:26-38,59-62,74,85-88`; [Kong Mesh MeshProxyPatch](https://developer.konghq.com/mesh/policies/meshproxypatch/)
- The docs warn "A patch can remove routing or security filters, overwrite a generated resource, or produce configuration Envoy rejects." — [Kong Mesh MeshProxyPatch](https://developer.konghq.com/mesh/policies/meshproxypatch/)
- Kuma's own bootstrap uses `google_grpc` with `envoy.grpc_credentials.file_based_metadata` reading the dataplane token file when a token path is set, so its Envoy build has both. — `kuma@6d104cc: pkg/xds/bootstrap/template_v3.go:367-382`

*Agent Router (formerly Envoy AI Gateway) and agentgateway*
- The GitHub API resolves `envoyproxy/ai-gateway` to `theagentrouter/agent-router`, and `aigateway.envoyproxy.io` answers with a 301 to `theagentrouter.ai`. Latest release v1.3.0 on 2026-11-18. — GitHub API `repos/envoyproxy/ai-gateway`; redirect observed on [aigateway.envoyproxy.io](https://aigateway.envoyproxy.io/docs/concepts/architecture/data-plane). The reason for the rename is UNVERIFIED.
- It runs on Envoy Gateway, uses the Envoy Gateway Extension Server "to fine-tune the Envoy configuration (xDS)", and inserts its ext_proc as a sidecar that talks to Envoy over a Unix domain socket. — [agent-router `site/docs/concepts/architecture/control-plane.md`](https://github.com/theagentrouter/agent-router/blob/main/site/docs/concepts/architecture/control-plane.md) (lines 79-80, 92-93, 105, 117-122 on 2026-12-08)
- agentgateway is not Envoy: "We use the XDS Transport Protocol, but do not use the Envoy types (Listener, Cluster, etc), and instead use purpose-built types." It takes one xDS address. — `agentgateway@6243c197: architecture/configuration.md:21-25`; `agentgateway@6243c197: crates/agentgateway/src/config.rs:140`
- kgateway main no longer carries the agentgateway API directory (`api/v1alpha1` contains only `kgateway` and `shared`). — `kgateway@bb9b486: api/v1alpha1/`

### Inferences

- The attachment fragment is the same protobuf on every control plane that allows patching: an `HttpFilter` with `config_discovery`, plus optionally a `Cluster`. Only the wrapper differs (`EnvoyFilter` patch, `EnvoyPatchPolicy` JSONPatch, `MeshProxyPatch` value, whole `Listener` in a CEC). A library can therefore offer control-plane-neutral builders for the fragment and leave wrappers to consumers.
- The credential is the least portable part. The service-account-token-file method needs three things at once: Google gRPC compiled in, `file_based_metadata` compiled in, and a readable token whose audience the server accepts. Istio and Kuma have all three. Envoy Gateway and kgateway mount no default token and their projected tokens carry the control plane's own audience, so a third-party server would have to accept that audience in TokenReview. Cilium lacks the credential extension. A second method (mutual TLS with a certificate the proxy already holds, through `envoy_grpc` and an added cluster) is needed for anything beyond Istio and Kuma.
- On Cilium the proxy is a per-node DaemonSet, so a per-gateway identity is not available from the proxy's own credentials. SPECULATION: per-gateway authorization would not be possible there.
- On Envoy Gateway the supported route for a vendor is the Extension Server, not ECDS; it is a single, admin-configured hook, so two vendors cannot both use it.

### Gaps

- I did not run any attachment outside what the first consumer already tested. Envoy Gateway, Kuma and Cilium rows are "the API can express it", not "it works".
- OpenShift Service Mesh: the exact support statement could not be read first-hand (HTTP 403), and whether the Red Hat proxy image contains Google gRPC and `file_based_metadata` is unknown (also open in `cko@b008a6c: design/002-ecds-rule-distribution.md:92,156`).
- Whether the Cilium proxy build includes the Google gRPC client was not checked. Whether Cilium rewrites or rejects an HCM filter that uses `config_discovery` was not checked.
- Kuma's latest release number and whether `MeshProxyPatch` applies to its built-in gateway were not checked.
- Consul: I did not confirm in source that no other extension can insert an arbitrary filter; the finding rests on the documentation.

---

## 2. Use cases with evidence of demand

### Takeaway

Hard evidence of a third party running its own ECDS server beside another control plane exists for one case only: WAF rules (the first consumer). The other candidates are either already served first-class by the host control plane (Lua, ext_proc, ext_authz, Wasm on Envoy Gateway), or are served by a different mechanism (files, remote JWKS, sidecar secrets), or are plausible but have no demonstrated demand. Dynamic modules are the strongest second case, and their maturity changed materially in Envoy 1.40.

### Cited Findings

**Catalogue.** Cells marked *(est.)* are my estimates, not sourced facts.

| # | Use case | Envoy extension | Who runs the server | Granularity | Payload size | Secret? | Update frequency | If server unreachable | Evidence of demand |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | WAF rules and data | Wasm HTTP filter (Coraza); RBAC as bootstrap default | WAF operator | One resource per Engine (per gateway) | Up to 16 MiB per gRPC message, 6 MiB rule data, 8 MiB decompressed plugin cap | Rule data yes; module no | On rule change *(est.: hours to days)* | Established proxy keeps its WAF; fresh proxy uses fail-closed or fail-open RBAC default | Strong: implemented |
| 2 | Configuration of another Wasm plugin | Wasm HTTP or network filter | Plugin vendor's operator | Per gateway or per workload | KB-scale *(est.)* unless it embeds data | Depends | On policy change *(est.)* | Wasm `failure_policy` plus ECDS default config | Weak: no second implementer found |
| 3 | Dynamic-module filter configuration | `envoy.filters.http.dynamic_modules` | Module vendor's operator | Per gateway; per route is possible only through the host's routes | Same as the equivalent Wasm case *(est.)* | Depends | On policy change *(est.)* | ECDS default config; remote module fetch is fail-open | Medium: demand for dynamic modules is clear; demand for ECDS delivery is not shown |
| 4 | Lua scripts | Lua HTTP filter | Platform team | Per gateway | KB-scale (Google caps 50 KB per script) | No | Rare *(est.)* | ECDS default | None for a third-party server; Istio and Envoy Gateway serve it first-class |
| 5 | ext_proc / ext_authz filter configuration | ext_proc, ext_authz | Vendor | Per gateway | Small *(est.)* | No | Rare *(est.)* | Filter's own failure mode | None for ECDS; control planes attach these first-class |
| 6 | Inline credentials (API keys, basic-auth users) | `api_key_auth`, `basic_auth` | Identity or API-management operator | Per gateway or per route | KB to MB *(est.)* | Yes | Minutes to hours *(est.)* | Should fail closed *(est.)* | None found; SPECULATION |
| 7 | JWT providers / JWKS | `jwt_authn` | n/a | n/a | n/a | No | n/a | n/a | None: Envoy fetches remote JWKS itself |
| 8 | Large data sets (IP reputation, bot signatures, geo) | `ip_tagging`, `geoip`, or WAF data | Security vendor | Per gateway or global | MB to hundreds of MB *(est.)* | Sometimes | Minutes to daily *(est.)* | Keep last data *(est.)* | Only as WAF rule data (case 1); Envoy's native filters take files, not xDS |
| 9 | Rate-limit configuration | `envoyproxy/ratelimit` service (not Envoy) | Control plane or operator | Global per rate-limit service | Small *(est.)* | No | On policy change | Client retries with exponential backoff; whether it keeps the last config is UNVERIFIED | Medium: documented upstream; Envoy Gateway does it for itself |
| 10 | AI gateway guardrails and model routing | ext_proc today; dynamic modules proposed | AI gateway controller | Per gateway, per route, per backend | Small config; credentials separate *(est.)* | Credentials yes | On policy change | ext_proc failure mode | None for ECDS today |
| 11 | Per-tenant policy in a shared gateway | Composite filter with `dynamic_config` | Platform operator | Per tenant or per match | Small, many resources *(est.)* | Depends | Per tenant change *(est.)* | 500 without default config | Weak: the Envoy mechanism exists and is exercised; no third-party server found |
| 12 | Gateway TLS certificates from an external store | TLS transport socket via SDS | Secret-store integrator | Per certificate | KB | Yes | Days to months; rotation | Listener not activated until first fetch | Strong: Istio has a first-class API (see section 3) |

Evidence by case:

*1. WAF rules*
- One ECDS resource per Engine named `coraza.waf.<namespace>.<engine-name>.<engine-uid>`; limits 16 MiB per gRPC message, 6 MiB of rule data, 1024 files, 8 MiB plugin cap; payload is gzip+base64 JSON. — `cko@b008a6c: design/002-ecds-rule-distribution.md:62-72`
- "The bundled asset is not secret; RuleData is." — `cko@b008a6c: design/002-ecds-rule-distribution.md:104`
- Failure behaviour: established proxies keep their configuration when all replicas fail; a proxy without one uses its bootstrap policy; a missing snapshot "must not produce an empty successful response that Envoy could interpret as removal". — `cko@b008a6c: design/002-ecds-rule-distribution.md:78,82,132`
- Reasons the consumer rejected Istio `WasmPlugin`: it "keeps payloads in Kubernetes extension objects and makes Istiod the serving control plane". — `cko@b008a6c: design/002-ecds-rule-distribution.md:166`
- etcd's default maximum request size is 1.5 MiB, which bounds any configuration held in a Kubernetes object. — [etcd system limits](https://etcd.io/docs/v3.5/dev-guide/limit/)
- Envoy Gateway has had an open "Add Support for WAF" issue since 2022-11-01 whose task list includes translating "into xds APIs, e.g. ECDS". Users report that the Coraza Wasm plugin's "performance, memory and cpu usage made it a non-starter" and that they moved to ext_proc or a Go filter. — [envoyproxy/gateway#671](https://github.com/envoyproxy/gateway/issues/671)
- Envoy Gateway's dynamic-module task uses the Coraza WAF from the Built On Envoy "composer" module as its example, with rules inline in the `EnvoyExtensionPolicy`. — [Envoy Gateway, Dynamic Modules task](https://gateway.envoyproxy.io/docs/tasks/extensibility/dynamic-modules/); `gateway@4b0f61c: site/content/en/latest/tasks/extensibility/dynamic-modules.md`
- Commercial WAFs attach to Istio through an `EnvoyFilter` carrying `HTTP_FILTER` and `CLUSTER` patches for ext_proc, not ECDS. — [Wallarm Istio connector](https://docs.wallarm.com/installation/connectors/istio-inline) (from the search summary of that page)

*2. Other Wasm plugins*
- The Wasm filter takes an opaque `configuration` and a `failure_policy` (`FAIL_RELOAD`, `FAIL_CLOSED`, ...). — `envoy@b45fd5c1: api/envoy/extensions/wasm/v3/wasm.proto:34,37,181,195`
- Istio delivers Wasm configuration itself: istiod serves ECDS and the agent fetches the module. Envoy Gateway serves Wasm through `EnvoyExtensionPolicy`. — [Istio blog, TrafficExtension](https://istio.io/latest/blog/2026/traffic-extension-api/); `gateway@4b0f61c: api/v1alpha1/envoyextensionypolicy_types.go:82`
- kgateway and Contour do not support Wasm at all. — [kgateway#13450](https://github.com/kgateway-dev/kgateway/issues/13450), [contour#2385](https://github.com/projectcontour/contour/issues/2385)

*3. Dynamic modules (maturity in late 2026)*
- Envoy main documents a "strict no-breaking-change policy": "Released ABI is frozen", growth "by addition, not by mutation", and superseded entries "deprecated for at least four Envoy release cycles". "A dynamic module built with the SDK for Envoy version X.Y keeps working with later Envoy versions". — `envoy@b45fd5c1: docs/root/intro/arch_overview/advanced/dynamic_modules.rst:88-126`; policy text at `envoy@b45fd5c1: source/extensions/dynamic_modules/abi/abi.h:41-104`
- The 1.40.0 changelog already refers to "the deprecation period in the ABI compatibility policy", so the policy applies from 1.40. — `envoy@b45fd5c1: changelogs/1.40.0.yaml:1172-1177`
- This replaces the 1.39 guarantee, which was only "forward compatibility within one version" and carried an "under active development" warning. — Envoy v1.39.2 module cache, `docs/root/intro/arch_overview/advanced/dynamic_modules.rst:6-10,57`
- Conflict in main: the API proto comment still says compatibility "is only guaranteed by an exact version match". — `envoy@b45fd5c1: api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:28-33`; contradicted by the architecture doc above. I treat the architecture doc and `abi.h` as authoritative because the changelog matches them.
- Official SDKs exist for C++, Go and Rust. — `envoy@b45fd5c1: docs/root/intro/arch_overview/advanced/dynamic_modules.rst:13`
- Extension status on main: the HTTP filter, bootstrap, listener filter, UDP listener filter, formatter, health checker, matcher, stats sink, tracer, transport socket, upstream HTTP and load-balancing extensions are `stable`; network filter, access logger, cluster and several newer ones are `alpha`. — `envoy@b45fd5c1: source/extensions/extensions_metadata.yaml:1,106,197,933,961,1141,1190,1264,1417,1685,1758,1866,1945,2419,2663`
- Modules are "fully trusted and have the same privilege level as the main Envoy program". — `envoy@b45fd5c1: docs/root/intro/arch_overview/advanced/dynamic_modules.rst:153`
- Binary delivery: by name from a search path, or `module` as an `AsyncDataSource` (local file or remote HTTP with SHA-256). "Only the HTTP filter supports remote module sources." A failed remote fetch leaves the filter uninstalled and traffic passes (fail-open). — `envoy@b45fd5c1: api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:88-96`; `envoy@b45fd5c1: docs/root/intro/arch_overview/advanced/dynamic_modules.rst:209`
- Under ECDS or per-route configuration a remote module **must** set `nack_on_cache_miss`: the first config is NACKed, a background fetch starts, and "the module will be available on the next config push". Added in 1.38 together with SHA-keyed caching of fetched modules. — `envoy@b45fd5c1: api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:98-114`; `envoy@b45fd5c1: changelogs/1.38.0.yaml:868-876`
- Configuration is an opaque `filter_config` (`Any`) passed to the module, with a separate per-route message. — `envoy@b45fd5c1: api/envoy/extensions/filters/http/dynamic_modules/v3/dynamic_modules.proto:73,102,141`
- Envoy Gateway supports dynamic modules first-class: an allow-list on `EnvoyProxy.spec.dynamicModules` with `Local` or `Remote` (URL + SHA-256) sources, and `EnvoyExtensionPolicy.spec.dynamicModule` with inline JSON `config`. — `gateway@4b0f61c: api/v1alpha1/dynamic_module_types.go:49,63,114,138`; `gateway@4b0f61c: api/v1alpha1/envoyproxy_types.go:240`. The published task documents only the `Local` source. — [Envoy Gateway, Dynamic Modules task](https://gateway.envoyproxy.io/docs/tasks/extensibility/dynamic-modules/)
- Built On Envoy (created 2026-01-19) is "a community-driven marketplace for Envoy Proxy extensions". — [tetratelabs/built-on-envoy](https://github.com/tetratelabs/built-on-envoy)
- Agent Router's "Migrate extproc to dynamic modules" issue is still open (updated 2026-12-01); its docs call dynamic modules "a future alternative". — [agent-router#90](https://github.com/theagentrouter/agent-router/issues/90)
- The WAF dynamic-module variant plans to bypass xDS: the module would poll a rule server over HTTPS with Go's `net/http`, present a projected service-account token, and swap the WAF atomically; the request "is not routed through an Envoy-managed cluster". — `waf-dynamic@2536932: docs/ruleserver-reload-plan.md` (sections "RuleServer client and bundle loading", "Service-account token mounting", "Networking constraint"). This is a plan dated 2026-10-01 and may be outdated.

*4. Lua*
- `TrafficExtension` gives Istio "first-class support for Lua extensibility"; Envoy Gateway has `lua` in `EnvoyExtensionPolicy`. — `istio@a68857f: releasenotes/notes/trafficextension.yaml`; `gateway@4b0f61c: api/v1alpha1/envoyextensionypolicy_types.go:96`
- Google's managed mesh caps Lua at 50 KB per script and 100 KB per cluster. — [Cloud Service Mesh, data plane extensibility](https://docs.cloud.google.com/service-mesh/docs/data-plane-extensibility)

*5. ext_proc / ext_authz configuration*
- First-class attachment exists in Envoy Gateway (`extProc`), kgateway (`GatewayExtension` `ExtAuth`/`ExtProc`) and Istio (ext_authz extension providers). — `gateway@4b0f61c: api/v1alpha1/envoyextensionypolicy_types.go:89`; `kgateway@bb9b486: api/v1alpha1/kgateway/gateway_extensions_types.go:52`; `istio-api@0b6d841: mesh/v1alpha1/config.proto` (`envoy_ext_authz_http`, `envoy_ext_authz_grpc`; read at lines 603-605 of the 2026-11-11 revision)

*6-8. Secrets and large data in filter configuration*
- `basic_auth` holds users in a `DataSource` marked sensitive; `api_key_auth` holds keys inline in `Credential.key`. — `envoy@b45fd5c1: api/envoy/extensions/filters/http/basic_auth/v3/basic_auth.proto:37`; `envoy@b45fd5c1: api/envoy/extensions/filters/http/api_key_auth/v3/api_key_auth.proto:85-87`
- `jwt_authn` supports `remote_jwks`, fetched by Envoy. — `envoy@b45fd5c1: api/envoy/extensions/filters/http/jwt_authn/v3/config.proto:231,250`
- `ip_tagging`: "Only filename based data source is currently supported for IP tags." The MaxMind geo provider takes local `.mmdb` paths. — `envoy@b45fd5c1: api/envoy/extensions/filters/http/ip_tagging/v3/ip_tagging.proto:110-113`; `envoy@b45fd5c1: api/envoy/extensions/geoip_providers/maxmind/v3/maxmind.proto:35`
- The first consumer already sees the cost of large inline data: a rule-only change retransmits all rule data, and "Delta xDS updates named resources, not fields within a `TypedExtensionConfig`". A manifest-plus-fetch design is listed as a future option. — `cko@b008a6c: design/002-ecds-rule-distribution.md:182-188`

*9. Rate-limit configuration*
- `envoyproxy/ratelimit` can load configuration from "an xDS Management Server" that "implements the Aggregated Discovery Service (ADS)" (`CONFIG_TYPE=GRPC_XDS_SOTW`), with client backoff and a maximum message size setting. — [envoyproxy/ratelimit README](https://github.com/envoyproxy/ratelimit#xds-management-server-based-configuration-loading)
- go-control-plane defines `RateLimitConfigType` and registers `RateLimitConfigDiscoveryServiceServer`. — `gcp@bb8feea: pkg/resource/v3/resource.go:31`; `gcp@bb8feea: pkg/server/v3/server.go:57`
- Envoy Gateway serves this type to its rate-limit service. — `gateway@4b0f61c: internal/globalratelimit/runner/runner.go:148,216`

*10. AI gateway*
- Agent Router delivers ext_proc "processing rules as well as credentials" through a Kubernetes Secret mounted into the sidecar. — [agent-router control-plane doc](https://github.com/theagentrouter/agent-router/blob/main/site/docs/concepts/architecture/control-plane.md) (lines 92-93)
- agentgateway implements ext_proc, ext_authz and guardrail policies natively in its own proxy. — `agentgateway@6243c197: crates/agentgateway/src/http/ext_proc.rs`, `crates/agentgateway/src/http/ext_authz.rs`, `crates/agentgateway/src/llm/policy/bedrock_guardrails.rs`

*11. Per-tenant policy*
- Envoy main carries a bug fix for the composite filter "when it is configured through `config_discovery` and an ECDS update replaces its configuration while a stream is paused", which shows composite-plus-ECDS is in real use. — `envoy@b45fd5c1: changelogs/current/bug_fixes/composite__ecds-update-while-stream-paused.rst`

### Inferences

- The reasons that pushed the first consumer off `WasmPlugin` generalise to any extension whose configuration is large (over the 1.5 MiB object limit), secret (should not sit in a custom resource or in the host control plane's memory), or produced by a validation pipeline the host control plane does not own. Extensions with small, non-secret configuration have no reason to leave the host control plane's own API.
- Because the ECDS payload is an opaque `TypedExtensionConfig`, "a different Wasm plugin" and "a dynamic module" need nothing type-specific from the server. The differences are operational: a dynamic module with a remote binary NACKs the first push by design, and a dynamic module can do its own network I/O, so its vendor can skip xDS and poll an HTTPS endpoint (as the `waf-dynamic` plan does).
- Dynamic modules became a credible long-term extension target with the 1.40 ABI policy. Before that, a module had to be rebuilt for every Envoy minor version, which made distribution by a third party to someone else's proxies fragile.
- The dynamic-module case shifts the hard problem from configuration to binary delivery: the `.so` must match the proxy's architecture and Envoy version, is fully trusted, and can only be fetched remotely by the HTTP filter.

### Gaps

- I found no second project that runs its own ECDS server beside another control plane. Searches of Envoy, Istio, Envoy Gateway and kgateway issues returned nothing beyond the WAF case.
- I found no public issue stating a size or secrecy limit of Istio `WasmPlugin.pluginConfig`; the limits above are derived from the etcd object limit and from the first consumer's design, not from user reports.
- How Kuadrant delivers configuration to its Wasm shim on Istio and Envoy Gateway was not confirmed (UNVERIFIED).
- Higress and other Istio-derived gateways were not examined.
- Payload sizes and update frequencies for cases 2 to 11 are estimates; no measurements were found.

---

## 3. Beyond ECDS: other xDS types with real third-party-server use beside an existing control plane

### Takeaway

SDS is the only other xDS type with demonstrated third-party use, in two distinct shapes: node-local workload identity (SPIRE, over a Unix socket) and gateway certificates from an external store (Istio's SDS extension provider, a first-class API). RTDS, EDS/LEDS and RDS/VHDS/SRDS have no evidence of third-party use and no attachment path short of changing the bootstrap or replacing host-owned resources.

### Cited Findings

**SDS**
- Envoy's SDS docs name SPIRE as an SDS server and say the SDS connection must be secured, by a local Unix domain socket or by TLS with mTLS or AWS SigV4. — `envoy@b45fd5c1: docs/root/configuration/security/secret.rst:16-21,34`
- A listener whose certificate comes from remote SDS "will NOT be marked as active" until the certificate is fetched; the same holds for a cluster's client certificate. — `envoy@b45fd5c1: docs/root/configuration/security/secret.rst:12-14`
- SPIRE Agent serves SDS on a Unix domain socket; the certificate resource name is the workload's SPIFFE ID and the validation context name is the trust domain's SPIFFE ID. — [SPIFFE, Using Envoy with SPIRE](https://spiffe.io/docs/latest/microservices/envoy/)
- Istio accepts a third-party workload SDS server: the agent uses "a custom SDS workload socket if one is found+healthy at the configured path" (`./var/run/secrets/workload-spiffe-uds/socket`). — `istio@a68857f: pkg/istio-agent/agent.go:377-400`; `istio@a68857f: pkg/security/security.go:52`; [Istio SPIRE integration](https://istio.io/latest/docs/ops/integrations/spire/)
- Istio has a first-class **SDS extension provider** for gateways: "configure an external SDS service to supply secrets for certain Gateways ... useful for scenarios where the secrets are stored in an external secret store like Vault. The secret should be configured with sds://provider-name format." Fields: name, service, port. — `istio-api@0b6d841: mesh/v1alpha1/config.proto:636-639,1419` (message read at lines 1418-1433 of the 2026-11-11 revision). Present in the `release-1.30`, `release-1.31` and `release-1.32` branches of istio/api (GitHub contents API).
- For an `sds://<resource-name>` credential, istiod emits an `SdsSecretConfig` with `api_type: GRPC`, `envoy_grpc` to the provider's cluster and `set_node_on_first_message_only`. Priority is: local credential socket, then extension provider, then istiod. "Currently only a single SDS extension provider is supported". — `istio@a68857f: pilot/pkg/security/model/authentication.go:96-128,142-165`
- A local credential SDS socket is also recognised at `./var/run/secrets/credential-uds/socket`. — `istio@a68857f: pkg/security/security.go:63-79`
- The provider is being actively fixed: release notes on master fix the gRPC authority and the resource name sent to the external SDS server (issue 57080). — `istio@a68857f: releasenotes/notes/external-sds-authority.yaml`, `releasenotes/notes/external-sds-gateway-fix.yaml`
- Generic (non-TLS) secrets are consumed through `SdsSecretConfig` by the OAuth2 filter, the credential-injector providers (generic and OAuth2), the generic-secret formatter and the QUIC-LB connection-ID generator. — `envoy@b45fd5c1: api/envoy/extensions/filters/http/oauth2/v3/oauth.proto`, `api/envoy/extensions/http/injected_credentials/generic/v3/generic.proto`, `api/envoy/extensions/http/injected_credentials/oauth2/v3/oauth2.proto`, `api/envoy/extensions/formatter/generic_secret/v3/generic_secret.proto`, `api/envoy/extensions/quic/connection_id_generator/quic_lb/v3/quic_lb.proto`
- `EnvoyPatchPolicy` and `CiliumEnvoyConfig` can add `Secret` resources, but those are static secrets served by the host control plane, not a pointer to another SDS server. — `gateway@4b0f61c: api/v1alpha1/envoypatchpolicy_types.go:92`; `cilium@282a1186: pkg/k8s/apis/cilium.io/v2/cec_types.go:79`
- An open Envoy bug affects SDS servers: "a TLS certificate that fails to load is still recorded as the current secret, so re-sending it is ACKed without loading". — [envoyproxy/envoy#48860](https://github.com/envoyproxy/envoy/issues/48860) (opened 2026-10-30)
- go-control-plane serves `SecretType`. — `gcp@bb8feea: pkg/resource/v3/resource.go:25`; `gcp@bb8feea: pkg/server/v3/server.go:54`

**RTDS**
- An RTDS layer is declared only in the bootstrap's layered runtime. — `envoy@b45fd5c1: api/envoy/config/bootstrap/v3/bootstrap.proto:761-769`
- go-control-plane serves `RuntimeType`. — `gcp@bb8feea: pkg/resource/v3/resource.go:27`; `gcp@bb8feea: pkg/server/v3/server.go:55`

**EDS/LEDS, RDS/VHDS/SRDS**
- go-control-plane serves all of them. — `gcp@bb8feea: pkg/server/v3/server.go:46-52`

### Inferences

- The two SDS shapes need different serving planes. Workload identity (SPIRE) is node-local, authenticated by socket peer attestation, and already owned by SPIRE; a networked library adds nothing there. Gateway certificates and generic secrets from a networked server face exactly the first consumer's problems (authenticate the proxy, authorise per resource, never return an empty success, rotate) and could reuse the same listener and authentication layer.
- Istio's SDS provider uses `envoy_grpc` to a cluster that istiod already knows, with no credential fields of its own, so the proxy's authentication to the SDS server is whatever the mesh gives that cluster. This is the opposite choice from the first consumer's `google_grpc` plus token. A shared library that wants to serve both must support a mutual-TLS or mesh-identity authenticator, not only TokenReview. (Inference from `istio@a68857f: pilot/pkg/security/model/authentication.go:142-165`.)
- ECDS plus SDS on the same server is a natural pair: a vendor that delivers a filter by ECDS controls that filter's configuration, including any `sds_config` inside it, so it can point generic-secret lookups at itself without any further attachment API. SPECULATION: no one was found doing this.
- RTDS needs a bootstrap change, which means changing pod templates or proxy configuration; it cannot be attached through a listener-level patch. EDS for a vendor-added cluster is expressible (the vendor already adds a cluster) but I found no one asking for it. RDS/VHDS/SRDS would replace routes the host control plane owns.

### Gaps

- No evidence of any third party serving RTDS, EDS/LEDS or RDS/VHDS/SRDS beside Istio, Envoy Gateway, kgateway, Cilium, Kuma or Consul. Absence of evidence after a limited search, not proof.
- Who implements Istio's SDS extension provider in production (Vault integrations or others) was not established.
- Whether SPIRE's SDS server or any Vault integration is built on go-control-plane was not checked.
- Envoy Gateway, kgateway and Kuma were not checked for an equivalent of Istio's SDS provider.

---

## 4. Beyond xDS: other Envoy gRPC services a vendor must host

### Takeaway

ext_proc, ext_authz, the rate-limit service and the access-log service use the same Envoy gRPC client block as xDS, so they share the "authenticate the proxy, bound the stream, count it" problem; but control planes attach them first-class and vendors often avoid the problem by running them as sidecars. A shared listener and authentication layer would help only if it is plain gRPC middleware that does not depend on the xDS cache.

### Cited Findings

- ext_proc, ext_authz, the rate-limit service and the gRPC access logger are each configured with a `core.v3.GrpcService`, the same message that xDS config sources use, so they have the same `envoy_grpc` versus `google_grpc` credential options. — `envoy@b45fd5c1: api/envoy/extensions/filters/http/ext_proc/v3/ext_proc.proto:129`; `api/envoy/extensions/filters/http/ext_authz/v3/ext_authz.proto:45`; `api/envoy/config/ratelimit/v3/rls.proto:30`; `api/envoy/extensions/access_loggers/grpc/v3/als.proto:71`
- Envoy defines further services a vendor could host: RLQS, tap, load reporting, CSDS, metrics, event reporting, network ext_proc and Redis auth. — `envoy@b45fd5c1: api/envoy/service/` (directory listing; identical set in v1.39.2)
- Load reporting is configured per cluster (`lrs_server`), so it belongs to whoever owns the cluster. — `envoy@b45fd5c1: api/envoy/config/cluster/v3/cluster.proto:1292`
- Control planes attach these first-class: Envoy Gateway `extProc`; kgateway `ExtAuth`, `ExtProc`, `RateLimit`; Istio ext_authz and OpenTelemetry access-log providers. — `gateway@4b0f61c: api/v1alpha1/envoyextensionypolicy_types.go:89`; `kgateway@bb9b486: api/v1alpha1/kgateway/gateway_extensions_types.go:52`; `istio-api@0b6d841: mesh/v1alpha1/config.proto` (provider list, lines 603-639 of the 2026-11-11 revision)
- Agent Router avoids network authentication by running ext_proc as a sidecar: "communication between Envoy Proxy and the ExtProc happens over a local Unix Domain Socket (UDS), not over the network". — [agent-router control-plane doc](https://github.com/theagentrouter/agent-router/blob/main/site/docs/concepts/architecture/control-plane.md) (line 122)
- Wallarm's Istio connector runs ext_proc against a remote node and requires a trusted TLS certificate on it. — [Wallarm Istio connector](https://docs.wallarm.com/installation/connectors/istio-inline) (from the search summary)
- Users of Envoy Gateway report writing their own ext_proc gRPC server around Coraza. — [envoyproxy/gateway#671](https://github.com/envoyproxy/gateway/issues/671) (comment quoted 2026-02-16)

### Inferences

- These services differ from xDS in ways that matter to a serving plane: they sit on the request path (latency and availability are per request), they have no resource cache, no ACK/NACK and no last-known-good on the proxy. Only the edge is common: TLS, proxy authentication, connection and message limits, metrics.
- The reusable part is therefore a gRPC server option set and interceptors (authenticator, per-source failure limits, stream lifetime, metrics). If the library builds its xDS hardening that way, an ext_proc or ext_authz vendor can reuse it at no extra cost to the library; adding service-specific support would be new scope.
- CSDS and load reporting are tied to the management server that owns the proxy's primary configuration, so a third-party server is the wrong host. SPECULATION, from the configuration shape only.

### Gaps

- No source was found in which an ext_proc or ext_authz vendor asks for a shared hardened listener. The need is inferred.
- RLQS, tap and metrics services were not examined beyond confirming they exist.

---

## 5. Derived requirements that differ from the first consumer's

### Takeaway

Most "new" protocol requirements (wildcards, several resources per stream, ADS) do not arise from Envoy's own ECDS client and can be deferred; the requirements that do differ are about authentication variety, tolerance of NACK-by-design, payload neutrality, many small resources, secret payloads, and running without Kubernetes.

### Cited Findings

- Envoy's ECDS subscription starts with exactly one resource name, the filter name. — `envoy@b45fd5c1: source/common/filter/config_discovery_impl.cc:112-116`
- Each non-ADS gRPC subscription creates its own mux (SotW or delta). — `envoy@b45fd5c1: source/extensions/config_subscription/grpc/grpc_subscription_factory.cc:67-69,128-130`
- Aggregated API types are rejected for non-ADS sources. — `envoy@b45fd5c1: source/common/config/subscription_factory_impl.cc:89,91`
- Envoy commits an ECDS config to its subscription cache before applying it and does not roll back on failure (`last_ = std::move(next)` precedes the apply). The open bug report states that a rejected config "poisons the subscription cache and freezes all subsequent LDS updates". — `envoy@b45fd5c1: source/common/filter/config_discovery_impl.cc:158-166`; [envoyproxy/envoy#48760](https://github.com/envoyproxy/envoy/issues/48760) (opened 2026-10-27, open)
- The first consumer works around this by changing the bytes on every retry (an `<epoch>-<generation>` tag) and by per-proxy backoff. — `cko@b008a6c: design/002-ecds-rule-distribution.md:80`
- Remote dynamic modules under ECDS NACK the first push by design. — `envoy@b45fd5c1: api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:98-114`
- Missing ECDS config has type-specific effects: HTTP filters answer 500; network and listener filters reject connections; UDP sessions are removed. Dynamic listener filter config "is only supported in TCP listeners". — `envoy@b45fd5c1: docs/root/configuration/overview/extension.rst:54-55,62,71,78`
- The dynamic-module filter has a separate per-route message (`per_route_config_name`, `filter_config`), distinct from the listener-level filter config that ECDS delivers. — `envoy@b45fd5c1: api/envoy/extensions/filters/http/dynamic_modules/v3/dynamic_modules.proto:102,141`
- The composite filter gives ECDS-per-match (`DynamicConfig`). — `envoy@b45fd5c1: api/envoy/extensions/filters/http/composite/v3/composite.proto:83-92,110`
- First consumer's current limits: SotW only, one explicit resource per stream, no wildcard, no delta, no ADS, Kubernetes TokenReview only. — `cko@b008a6c: design/002-ecds-rule-distribution.md:76,86`
- `envoy_grpc` exposes `max_receive_message_length`; with `google_grpc` the consumer sets a channel argument. — `envoy@b45fd5c1: api/envoy/config/core/v3/grpc_service.proto:68`; `cko@b008a6c: internal/controller/engine_controller_envoyfilter.go:71`
- go-control-plane's linear cache "supports collections of opaque resources" and has wildcard-watch handling; a delta server exists. — `gcp@bb8feea: pkg/cache/v3/linear.go:51-62`; `gcp@bb8feea: pkg/server/delta/v3/server.go`
- `envoyproxy/ratelimit` is an xDS client that uses ADS state-of-the-world. — [envoyproxy/ratelimit README](https://github.com/envoyproxy/ratelimit#xds-management-server-based-configuration-loading)

### Inferences

Requirements beyond the first consumer, with the use case that drives each:

| Requirement | Driven by | Needed from Envoy's side? |
| --- | --- | --- |
| Payload-neutral resources (any `TypedExtensionConfig`, including composite filter chains) | Other Wasm plugins, dynamic modules, Lua, RBAC | Yes |
| Tolerate a NACK that is expected, then resend; never resend identical bytes after a NACK | Remote dynamic modules; Envoy #48760 | Yes |
| A second proxy authenticator: mutual TLS / SPIFFE identity over `envoy_grpc` | Envoy Gateway, kgateway, Cilium, Istio's SDS-provider pattern, non-Kubernetes | Yes |
| Configurable accepted token audience | Envoy Gateway and kgateway projected tokens | Yes |
| Many small resources and many streams per proxy (one stream per filter name) | Per-tenant composite `dynamic_config`; several plugins on one gateway | Yes |
| Network-filter and listener-filter ECDS | TCP-level plugins | Same wire protocol; only failure semantics differ |
| Secret payloads: no payload logging, mandatory per-resource authorisation, no debug dumps | SDS generic secrets, inline credentials | Yes for SDS |
| Delta xDS | Large numbers of resources on one stream | No for Envoy ECDS (one resource per subscription); yes for SDS at scale and for non-Envoy clients |
| Wildcard subscriptions; several resources per stream; ADS | Non-Envoy clients such as `envoyproxy/ratelimit` | No for Envoy ECDS |
| Very large payloads (above tens of MiB) | Reputation or signature data sets | Better served out of band (files or HTTPS with digest) than through one xDS resource |
| Asset serving (Wasm or `.so` over HTTPS with SHA-256) next to the xDS listener | Wasm and remote dynamic modules | Optional helper; first consumer already does it |
| Non-Kubernetes deployment (no TokenReview, no informers) | Kuma universal mode, Consul, VM proxies | Authenticator and authoriser must be interfaces |

- Because Envoy opens one stream per filter name for a non-ADS source, "multiple resources per stream" is not something a third-party ECDS server will see from Envoy today. Delta ECDS buys nothing until that changes. This matches the first consumer's own analysis (`cko@b008a6c: design/002-ecds-rule-distribution.md:182-186`).
- Per-route resources cannot be delivered by a third-party ECDS server through ordinary per-route config, because routes belong to the host control plane. The only ECDS route to per-route or per-tenant behaviour is the composite filter, or a single resource whose payload the extension itself keys by route.

### Gaps

- Whether Envoy shares one gRPC stream between two filters that reference the same third-party config source was not verified in code; "one stream per filter name" is my reading of the factory code.
- Stream-count and memory behaviour with hundreds of ECDS subscriptions per proxy has not been measured by anyone I could find.
- That ordinary per-route filter configuration travels in the host control plane's routes (and so is out of a third-party ECDS server's reach) is my understanding of Envoy's route API; I did not cite a line for it.

---

## 6. Ranked scope recommendation

### Takeaway

First release: a payload-neutral, state-of-the-world ECDS server for one named resource per stream, with a pluggable proxy authenticator and per-resource authoriser, explicit NACK handling, and control-plane-neutral attachment fragments. Later: SDS for generic secrets and gateway certificates, a mutual-TLS authenticator, delta. Out: every xDS type the host control plane owns, RTDS, ADS, workload identity, and the data-path gRPC services.

### Cited Findings

The recommendation rests on findings cited in sections 1 to 5. The decisive ones:

- Envoy's ECDS client asks for one resource per subscription and cannot use ADS for a third-party source. — `envoy@b45fd5c1: source/common/filter/config_discovery_impl.cc:112-116`; `envoy@b45fd5c1: source/common/config/subscription_factory_impl.cc:89,91`
- The only proven attachment is Istio `EnvoyFilter` with `google_grpc` and a token file. — `cko@b008a6c: internal/controller/engine_controller_envoyfilter.go:196-213,426`; `cko@b008a6c: design/002-ecds-rule-distribution.md:5`
- Envoy Gateway and kgateway proxies have no default service-account token. — `gateway@4b0f61c: internal/infrastructure/kubernetes/proxy/resource_provider.go:281`; `kgateway@bb9b486: pkg/kgateway/helm/envoy/templates/serviceaccount.yaml:16`
- Dynamic modules have a frozen ABI from Envoy 1.40 and NACK-by-design remote loading under ECDS. — `envoy@b45fd5c1: docs/root/intro/arch_overview/advanced/dynamic_modules.rst:98-126`; `envoy@b45fd5c1: api/envoy/extensions/dynamic_modules/v3/dynamic_modules.proto:98-114`
- Istio has a first-class external SDS provider for gateways. — `istio-api@0b6d841: mesh/v1alpha1/config.proto:636-639`; `istio@a68857f: pilot/pkg/security/model/authentication.go:96-128`
- Open Envoy bugs make NACK handling a correctness matter for ECDS and SDS servers. — [envoy#48760](https://github.com/envoyproxy/envoy/issues/48760); [envoy#48860](https://github.com/envoyproxy/envoy/issues/48860)
- go-control-plane already serves ECDS, SDS, RTDS and the rate-limit config type, so adding a type later is a registration matter, not new protocol work. — `gcp@bb8feea: pkg/server/v3/server.go:46-57`

### Inferences

**First release (must)**

1. **ECDS, state-of-the-world gRPC, one explicitly named resource per stream, any filter kind.** This is exactly what Envoy sends. HTTP filters are the tested path; network and listener filters use the same wire protocol and should not be blocked.
2. **Payload neutrality.** The server handles `TypedExtensionConfig` with any inner type (Wasm, dynamic module, RBAC, Lua, composite chain). This alone covers the two named follow-on cases ("a different Wasm plugin", "an Envoy dynamic module") without type-specific code.
3. **Authentication and authorisation as interfaces**, with Kubernetes TokenReview (configurable audience) as the first implementation, and a per-resource authorisation callback. Reason: every control plane other than Istio and Kuma needs a different credential, and non-Kubernetes use needs a different verifier; fixing the interface now is cheap, retrofitting is not.
4. **NACK-aware delivery.** Callbacks for ACK and NACK, never resending identical bytes after a rejection, per-proxy backoff, and treating a first NACK as possibly expected. Reason: Envoy #48760 and remote dynamic modules both require it; the first consumer already built it.
5. **"No resource" is never an empty success.** Carry over the first consumer's rule.
6. **Serving-plane hardening as ordinary gRPC server options and interceptors**: TLS, message and stream limits, stream lifetime and re-validation, per-source failure limits, metrics. Building it this way lets ext_proc or ext_authz vendors reuse it later without the library taking on those services.
7. **Control-plane-neutral attachment fragments**: builders for the `HttpFilter` with `config_discovery` and for the optional cluster, in both `google_grpc`+token and `envoy_grpc` forms, plus the Istio `EnvoyFilter` wrapper as the one proven binding. Reason: the fragment is identical across Istio, Envoy Gateway, Kuma and Cilium; the wrapper is the only per-control-plane part.

**Later (when a consumer asks)**

1. **SDS for generic secrets and gateway certificates.** Highest-value addition: Istio already has a supported attachment API for it, Envoy has several generic-secret consumers, and it reuses the same listener, authentication and authorisation. It needs stricter rules for secret payloads, so it should not ride along in the first release.
2. **Mutual-TLS / SPIFFE authenticator and an `envoy_grpc` attachment variant.** Needed for Envoy Gateway, kgateway, Cilium and for Istio's SDS-provider pattern.
3. **Wrappers for Envoy Gateway `EnvoyPatchPolicy` and Kuma `MeshProxyPatch`**, after an end-to-end test on each. Both are unstable APIs; shipping them untested would be a liability.
4. **Asset serving helper** (Wasm or `.so` over HTTPS with digest), extracted from the first consumer once a second consumer needs it.
5. **Delta xDS and multi-resource streams**, when a client that actually multiplexes appears (SDS at scale, or a non-Envoy client).
6. **Many-resource scale work** for the composite per-tenant pattern.
7. **Rate-limit config type for `envoyproxy/ratelimit`.** Real, documented, and already in go-control-plane, but it is an ADS client that is not Envoy, so it exercises a different code path.

**Out of scope**

1. **LDS, CDS, RDS, VHDS, SRDS, EDS, LEDS.** The host control plane owns these; no attachment API points them elsewhere, and no demand was found.
2. **RTDS.** Bootstrap-only attachment and no demand found.
3. **ADS.** Envoy refuses it for third-party sources.
4. **Workload-identity SDS.** SPIRE owns it, over a node-local socket with a different trust model.
5. **ext_proc, ext_authz, rate-limit, RLQS, access-log, tap, load-reporting, CSDS servers.** Not xDS, on the data path, and attached first-class by control planes. The library should stay reusable for them (item 6 above) but not implement them.
6. **Control-plane operators or controllers** that create attachments for the user, OCI fetching, and module building. These are consumer responsibilities.
7. **agentgateway and other non-Envoy proxies.** Different resource types and a single control-plane address.

Why this order: the first release contains only what the one proven consumer uses, generalised along the two axes where a second consumer is certain to differ (payload type and proxy credential). Everything in "later" has either a supported attachment path but no committed consumer (SDS), or a consumer path that nobody has tested (Envoy Gateway, Kuma). Everything "out" lacks either an attachment path or evidence of demand.

### Gaps

- The recommendation assumes the second consumer will run on Istio. If it is on Envoy Gateway, the mutual-TLS authenticator and the `EnvoyPatchPolicy` wrapper move into the first release, and the instability of `EnvoyPatchPolicy` becomes a product risk that this research cannot remove.
- No user was interviewed and no usage data exists; "evidence of demand" means public issues, documentation and existing code.
- OpenShift Service Mesh support for the `EnvoyFilter` attachment remains an open commercial risk for the first consumer and, by extension, for the library's primary binding.
