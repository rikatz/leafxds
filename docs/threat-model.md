# Threat model: common ECDS server library

**Summary:** The library sits inside Envoy's trusted computing base and is reachable by every pod in a shared cluster, so its design adversary is a tenant workload that holds a valid service-account token, not only an anonymous peer. This document lists 53 threats by STRIDE, plus ten for secrets (SDS) in an addendum, the mitigation and owner of each, and what remains after mitigation. The largest residual risks are token replay in the default token mode, payload exposure on the proxy side, and everything that depends on the consumer's authorization data.

**This covers:** 1) scope and assumptions 2) system and trust boundaries 3) assets 4) actors 5) threats by STRIDE 6) deep dives on authentication, authorization, confidentiality, availability and integrity 7) lessons from published advisories 8) what the library cannot fix 9) security process 10) open security questions 11) conflicts with the decision records, and an addendum on secrets (SDS).

This is defensive design documentation. It contains no implementation code and no attack procedure. All evidence was read from sources on 2026-12-08; nothing was executed ([ADR-0011]).

## 1/11 — Scope: the model covers the serving plane from connection accept to response send, and leaves payload meaning to the consumer

### What is modelled

- **The proxy-facing listener.** The TLS listener and gRPC server that the library creates and owns ([ADR-0008]).
- **Authentication.** The authenticator interface and its first implementation, Kubernetes TokenReview with an explicit audience ([ADR-0006]).
- **Authorization.** The mandatory decision per verified identity and resource name ([ADR-0007]).
- **Delivery.** State-of-the-world ECDS with one named resource per stream, including rejection (NACK) handling ([ADR-0002], [ADR-0005]).
- **The library's own logs, metrics, audit events and error text** ([ADR-0009]).
- **The attachment fragment** that the library generates for the proxy side ([ADR-0010]).
- **Dependencies.** Go, grpc-go, `golang.org/x/net` and go-control-plane ([ADR-0003], [ADR-0008]).

### What is not modelled

- **Payload semantics.** The library does not read, validate, log or transform the payload, apart from calling the consumer's tag carrier ([ADR-0004]). What a payload does inside the proxy is the consumer's concern.
- **The host control plane.** Istio or another control plane is treated as a trusted platform component. Istio itself describes istiod as "a highly privileged component, similar to that of the Kubernetes API server itself" ([security notes][sec] section 8).
- **The proxy itself.** Envoy bugs, the proxy admin interface and proxy-side code loading are out of scope as targets. They appear only where they limit what the library can promise.
- **The consumer's controllers.** Rendering, acceptance, the wrapper object for attachment and any asset serving stay with the consumer ([ADR-0004], [ADR-0008], [ADR-0010]).
- **Protocol variants not in the first release.** Delta xDS and ADS were not analysed for their additional threats ([security notes][sec] section 10, gaps). If one is added, then it needs its own threat review first ([ADR-0002]). SDS moved into scope on 2026-12-08, and its threats are in the addendum at the end.

### Assumptions

| # | Assumption | Reference |
| --- | --- | --- |
| A-1 | Envoy treats its management server as trusted and does not defend against it | `envoy@b45fd5c: docs/root/intro/arch_overview/security/threat_model.rst:90-91` |
| A-2 | The cluster network is open by default: every pod can reach the listener, and traffic is unencrypted unless the server encrypts it | [Kubernetes multi-tenancy][k8s-mt] |
| A-3 | A NetworkPolicy may be absent or ignored, because it needs a CNI plugin that implements it | [Kubernetes multi-tenancy][k8s-mt] |
| A-4 | The Kubernetes API server answers TokenReview correctly; node information in pod-bound tokens is not verified by it | [Managing service accounts][k8s-sa-admin] |
| A-5 | Consumer code runs in the same process with the same privileges, so the library can guard against consumer mistakes but cannot contain a hostile consumer | [ADR-0003], [ADR-0004] |
| A-6 | Every stream carries exactly one explicitly named resource, because that is what Envoy's ECDS client sends | `envoy@b45fd5c: source/common/filter/config_discovery_impl.cc:112-117`; [ADR-0002] |
| A-7 | Tenants do not fully trust each other; for mutually hostile tenants the honest guidance is one server instance, or one cluster, per tenant | [security notes][sec] section 8 |

### Evidence conventions

Source references use the notes' form `project@commit: path:line`, from read-only clones taken on 2026-12-08 ([security notes][sec], header). `CKO@b008a6c` is the Coraza Kubernetes Operator checkout; its code lines are identical at upstream commit `537838d` ([CKO notes][cko], header).

Published advisories are cited by identifier with a link. **UNVERIFIED** marks a claim that the notes could not confirm in a primary source, and "inference" marks a conclusion drawn from code reading. Both labels are kept exactly as the notes give them.

Two audit files cited by the security notes are not upstream CKO files. They are untracked, git-ignored local files about a deleted HTTP cache server ([CKO notes][cko] section 6). This document does not cite them and does not reproduce their finding identifiers or text; it cites CKO source, the CKO design document and the fix commits instead. No threat in section 5 depends on them alone.

**Recap:** The model covers what the library owns (listener, authentication, authorization, delivery, observability, dependencies) and assumes an open network, a trusting proxy and a same-process consumer.

## 2/11 — System: seven trust boundaries, and the proxy trusts the server completely

```mermaid
flowchart LR
  subgraph TN["Tenant namespace"]
    TEN["Tenant"]
    PX["Gateway proxy (Envoy)"]
    ADM["Proxy admin interface"]
  end
  subgraph PL["Platform"]
    AO["Attachment object"]
    HCP["Host control plane"]
    API["Kubernetes API server (TokenReview)"]
  end
  subgraph OP["Operator namespace, one process"]
    LIB["Library server"]
    CC["Consumer code"]
    CS["Content source"]
    OBS["Logs and metrics"]
  end
  EXT["Remote code host"]
  TEN -->|"B1 creates or influences"| AO
  CC -->|"B1 renders fragment into"| AO
  AO -->|"B1 read by"| HCP
  HCP -->|"B1 listener config with config_discovery"| PX
  PX -->|"B2 gRPC over TLS with credential"| LIB
  LIB -->|"B3 TokenReview"| API
  LIB -->|"B4 authorize, delivery signals"| CC
  CS -->|"B4 resource, version, change signals"| LIB
  LIB -->|"B5 logs, metrics, audit events"| OBS
  PX -->|"B6 holds payload"| ADM
  PX -->|"B7 fetches code named in payload"| EXT
```

### The diagram in words

The diagram has eleven nodes in three zones plus one external host.

- **Tenant namespace:** the tenant, the gateway proxy (Envoy) and the proxy's admin interface.
- **Platform:** the attachment object, the host control plane and the Kubernetes API server.
- **Operator namespace, one process:** the library server, the consumer code, the content source, and the logs and metrics the process emits.
- **External:** a remote code host, present only when a payload names a URL to fetch code from.

The flows are: the consumer renders the library's fragment into an attachment object, and a tenant may create or influence that object. The host control plane reads the object and sends the proxy a listener configuration that contains `config_discovery`. The proxy then opens a gRPC stream over TLS to the library server and presents a credential. The library server asks the Kubernetes API server to review the credential, asks the consumer code for an authorization decision, takes the resource from the content source, and sends it to the proxy. The proxy keeps the payload, where its admin interface can show it, and may fetch code from a remote host that the payload names.

### Every boundary explained

| Boundary | Between | Who is trusted |
| --- | --- | --- |
| B1 | Tenant or consumer, attachment object, host control plane, proxy | The host control plane and whoever may write the attachment object |
| B2 | Proxy and library listener | The proxy trusts the server fully; the server trusts nothing from the proxy |
| B3 | Library and Kubernetes API server | The API server's TokenReview answer |
| B4 | Library and consumer code or content source | Same process; no isolation |
| B5 | Library and its logs, metrics and audit events | Whoever can read the sinks |
| B6 | Proxy and its admin interface | Whoever can reach the admin interface |
| B7 | Proxy and a remote code host | Whatever the payload names |

- **B1, the attachment path.** The proxy learns where the server is from an object that the host control plane turns into Envoy configuration. Only Istio's `EnvoyFilter` is proven for this, and it is an alpha API ([use-case notes][use] section 1). Whoever can write that object decides which server a proxy trusts, so attachment objects are privileged ([security notes][sec] section 8).
- **B2, the proxy-facing listener.** This is the main boundary. The listener has server-side TLS only in the token mode, so every control assumes that any reachable peer can open connections and present arbitrary tokens ([CKO notes][cko] section 5). In the other direction, the proxy applies whatever the server sends, because of assumption A-1.
- **B3, TokenReview.** The library sends the proxy's bearer token to the API server and receives an identity. The server therefore handles a credential that may be valid elsewhere (section 6a), and it can load a service that the whole cluster shares ([security notes][sec] section 6).
- **B4, the consumer contract.** The consumer supplies the authorization decision, the content and its version, an optional tag carrier, and change signals ([ADR-0004]). These calls run in the library's process, so a consumer mistake or panic happens inside the server.
- **B5, observability.** Logs, metric labels and audit events leave the process. Observability code is where tokens and tenant data leak in comparable servers ([ADR-0009]).
- **B6, the proxy admin interface.** Envoy prints ECDS configurations in `/config_dump` and redacts only fields annotated as sensitive ([Envoy notes][envoy] section 7). The library cannot protect this boundary.
- **B7, remote code fetch.** When a payload carries a fetch URL, the proxy contacts that host. The library never fetches remote bytes itself ([security notes][sec] section 5, inferences).

**Recap:** The listener (B2) is where the library defends itself, and the proxy side (B1, B6, B7) is where it can only inform the consumer.

## 3/11 — Assets: payloads, credentials, and the availability of three systems

| Asset | Why it matters | Reference |
| --- | --- | --- |
| Resource payloads | Extension configs carry secrets in practice: WAF rule data, Wasm image pull secrets, credentials in plugin configuration | `istio@a68857f: pilot/pkg/xds/ecds.go:112-113`; `CKO@b008a6c: design/002-ecds-rule-distribution.md:104` |
| Proxy bearer tokens | The server receives them on every new stream; with the default pod token they are also valid at the Kubernetes API server | [Managing service accounts][k8s-sa-admin]; [ADR-0006] |
| Server TLS private key and CA | Whoever holds them can impersonate the server to proxies that trust it fully | [security notes][sec] section 1 |
| Server's own service-account token | It can create TokenReviews, plus whatever the consumer's authorization reads | [security notes][sec] section 9 |
| Envoy's trust in the server | The proxy runs what the server sends; for Wasm and Lua, Envoy assumes loaded code is trusted | `envoy@b45fd5c: docs/root/intro/arch_overview/security/threat_model.rst:90-91,150` |
| Server availability | New or reconnecting proxies get no configuration while it is down | [CKO notes][cko] section 9 |
| Kubernetes API server availability | TokenReview load from this server affects every user of the cluster | [security notes][sec] section 6 |
| Proxy availability | Envoy returns HTTP 500 when an ECDS HTTP filter has no configuration | [Envoy extension configuration][envoy-ext] |
| Delivery state and authorization data | Wrong state means the wrong proxy gets the wrong content, or a revoked proxy keeps receiving | [ADR-0005], [ADR-0007] |
| Resource names and tenant metadata | Names can reveal which tenants and objects exist | [ADR-0007] |

## 4/11 — Actors: the default adversary is a tenant workload with a valid token

| ID | Actor | Starting position | Evidence that the position is real |
| --- | --- | --- | --- |
| A1 | Unauthenticated in-cluster peer | Network access to the listener, no credential | [CVE-2025-64323][GHSA-4766]; [CVE-2026-53714][GHSA-22xc]; [GHSA-5mxq-7xq4-3vx8][GHSA-5mxq] |
| A2 | Tenant workload with a valid service-account token | A pod in a tenant namespace, its own token, network access | [Istio security model][istio-sm]; [GHSA-635j-qv98-9275][GHSA-635j] |
| A3 | Tenant who can create attachment or reference objects | Write access to objects such as `EnvoyFilter`, or pod creation in a gateway namespace | [GHSA-gmx8-fhfh-mgjx][GHSA-gmx8]; `CKO@b008a6c: internal/xds/authorize.go:288-294` |
| A4 | Compromised proxy | A valid token, an open stream, and every payload it was authorized for | [Istio security model][istio-sm] |
| A5 | Malicious or buggy consumer code | Runs inside the server process; supplies payloads, authorization and limits | [CVE-2026-53714][GHSA-22xc]; [GHSA-qxh6-6qr5-cmv3][GHSA-qxh6] |
| A6 | On-path attacker | Can observe or alter traffic between proxy and server | [CVE-2026-52724][GHSA-wvmp]; [GHSA-vp65-6644-qpqj][GHSA-vp65] |
| A7 | Compromised server | Control of the server process, its memory or its logs | [security notes][sec] sections 1 and 2 |

**A2 is the design adversary.** A control that stops only unauthenticated peers leaves the multi-tenant problem unsolved, because any user who can create a pod can obtain a service-account token ([security notes][sec] section 1, inferences).

**A5 is mostly a source of mistakes.** More than half of the advisories read for this research are authorization or input-handling defects in code that the embedding project wrote around go-control-plane or grpc-go ([security notes][sec] section 7, inferences).

**A7 matters because of what the server receives.** A server that accepts replayable tokens turns its own compromise into a compromise of other systems (section 6a).

No public incident data was found for a third-party xDS server specifically. All evidence comes from control planes owned by a mesh or gateway project ([security notes][sec] section 1, gaps).

## 5/11 — Threats: 53 threats by STRIDE, most of them closed by library defaults and the rest owned by the consumer

Each table gives the stable ID, the threat, the asset, the owner and the covering ADR. The list under each table gives the mitigation, the residual risk and the evidence.

Owners use three labels from the notes' control list ([security notes][sec] section 10, list 2):

- **MUST**: the library must own the control.
- **SHOULD**: the library should offer the control.
- **consumer**: the control needs knowledge that only the consumer or the platform has.

Counts: Spoofing 11, Tampering 9, Repudiation 3, Information disclosure 10, Denial of service 13, Elevation of privilege 7.

### 5.1 Spoofing: identity must come only from the verified credential

| ID | Threat | Asset | Owner | ADR |
| --- | --- | --- | --- | --- |
| `S-01` | An unauthenticated peer opens a stream and reads configuration, because authentication is missing or off by default. | Payloads | MUST | [0006][ADR-0006], [0008][ADR-0008] |
| `S-02` | Authentication covers one RPC variant or one message type only, so another variant is served without it. | Payloads | MUST | [0002][ADR-0002], [0003][ADR-0003], [0008][ADR-0008] |
| `S-03` | Identity is taken from client-supplied values (node ID, node metadata), or the node-keyed cache picks the snapshot, so the client chooses whose configuration it gets. | Payloads | MUST | [0003][ADR-0003], [0007][ADR-0007] |
| `S-04` | Token replay to the Kubernetes API server: the default pod token has the API-server audience, so whoever obtains it from the server can act as the gateway's ServiceAccount. | Proxy tokens | consumer, MUST | [0006][ADR-0006] |
| `S-05` | Token replay to the mesh CA: accepting a token with the `istio-ca` audience moves the replay target to istiod. | Proxy tokens | consumer | [0006][ADR-0006] |
| `S-06` | A token issued for another audience is accepted, because the review names no audience or the reviewer is not audience-aware. | Payloads | MUST | [0006][ADR-0006] |
| `S-07` | Stale authentication: a token whose pod or ServiceAccount was deleted, or a long-lived stream with an old token, keeps working. | Payloads | MUST | [0006][ADR-0006] |
| `S-08` | A rogue server impersonates the library server to proxies, or a proxy sends its token over a connection it did not verify. | Envoy's trust, tokens | MUST, consumer | [0008][ADR-0008], [0010][ADR-0010] |
| `S-09` | A workload qualifies for a resource by mimicking a gateway pod, or by sharing the gateway's ServiceAccount. | Payloads | consumer | [0007][ADR-0007] |
| `S-10` | With a future mutual-TLS authenticator: an identity is forged in a client certificate through an extra SAN or a substituted chain. | Payloads | SHOULD | [0006][ADR-0006] |
| `S-11` | An insecure option (no authentication, plaintext) is enabled as if it were ordinary configuration, and nobody notices. | Payloads, tokens | MUST | [0006][ADR-0006], [0008][ADR-0008] |

- **`S-01`**
  - Mitigation: authentication is on by default, runs at admission on every registered method, and runs before the request body is read. Running without it needs an explicitly named insecure option (`S-11`).
  - Residual risk: none inside the library with defaults. A NetworkPolicy is defence in depth only, because it is ignored on a CNI without support and does not stop actor A2 ([security notes][sec] section 8).
  - Evidence: [CVE-2025-64323][GHSA-4766]; `CKO@b008a6c: internal/xds/server.go:253-257`.
- **`S-02`**
  - Mitigation: the library registers only the state-of-the-world ECDS stream method, with no Fetch and no delta method. It authenticates from transport headers, not from the message type, and checks the method against an allow-list before any token review.
  - Residual risk: every method added later (SDS, delta) reopens this threat, so each needs its own admission test in the conformance suite ([ADR-0011]).
  - Evidence: [CVE-2026-53714][GHSA-22xc]; `go-control-plane@bb8feea: pkg/server/v3/server.go:233-301`; `CKO@b008a6c: internal/xds/server.go:229-246`.
- **`S-03`**
  - Mitigation: identity comes only from the authenticator. The library pins and resets the client's node, and gives go-control-plane's cache a key that the server derives from the authenticated identity and the delivery tag.
  - Residual risk: the pinned node ID still partitions retry records, so a proxy that changes its node ID affects only its own retry state. Proxies without a node ID share a delivery record by pod, or by identity when the token is not pod-bound (`CKO@b008a6c: internal/xds/server.go:793-796`).
  - Evidence: [CVE-2026-145237][GHSA-gf6w]; [GHSA-qxh6-6qr5-cmv3][GHSA-qxh6]; [CVE-2026-18677][GHSA-744g]; `go-control-plane@bb8feea: pkg/cache/v3/simple.go:448,680,847`; `CKO@b008a6c: internal/xds/server.go:785-804`.
- **`S-04`**
  - Mitigation (library): the audience is mandatory configuration with no silent default, `status.audiences` is verified, tokens are never logged, cache keys are hashed, and the startup log states which replay class the configured audience has.
  - Mitigation (consumer): choose a dedicated audience where the consumer owns the pod template, and keep the gateway ServiceAccount's RBAC minimal.
  - Residual risk: with the default token, replay stays possible until the token expires (1 hour by default) or the pod is deleted. The library also holds the raw token per stream for revalidation, so process memory is a token store. [ADR-0006] accepts this as a stated trade-off.
  - Evidence: [Managing service accounts][k8s-sa-admin]; `CKO@b008a6c: design/002-ecds-rule-distribution.md:88`; `CKO@b008a6c: internal/xds/auth.go:366`.
- **`S-05`**
  - Mitigation: the consumer does not configure the mesh audience unless it accepts this replay class, and the startup log names the class.
  - Residual risk: the holder could authenticate to istiod's CA and xDS as the gateway's identity. This is an inference from code reading and was not tested ([security notes][sec] section 2, inferences).
  - Evidence: `istio@a68857f: security/pkg/server/ca/authenticate/kubeauth/kube_jwt.go:130`; `istio@a68857f: manifests/charts/istio-control/istio-discovery/files/gateway-injection-template.yaml:204,246-252`.
- **`S-06`**
  - Mitigation: the review sets `spec.audiences`, and the library requires the configured audience in `status.audiences`. Only ServiceAccount identities are accepted, and a missing claim fails closed.
  - Residual risk: a consumer may deliberately configure the API-server audience, which leads to `S-04`.
  - Evidence: [TokenReview v1][k8s-tr]; `CKO@b008a6c: internal/xds/auth.go:292-297`; [GHSA-2fvr-33wm-m245][GHSA-2fvr].
- **`S-07`**
  - Mitigation: TokenReview is used instead of offline JWT validation, because it invalidates tokens bound to deleted objects. The cache stores successes only and is bounded. Open streams are revalidated periodically and have a maximum lifetime with jitter. A ServiceAccount UID that changes between admission and revalidation revokes the stream.
  - Residual risk: latency is bounded, not zero. CKO's values are revalidation every 2 minutes and a stream lifetime of 10 minutes plus up to 10% jitter, and the lifetime is enforced only on the revalidation tick, so a stream can live one tick longer. The API server keeps authenticating a bound token for 60 seconds after `deletionTimestamp`.
  - Evidence: [Kubernetes service accounts][k8s-sa]; [Managing service accounts][k8s-sa-admin]; `CKO@b008a6c: internal/xds/limits.go:64-68`; `CKO@b008a6c: internal/xds/auth.go:497-591`.
- **`S-08`**
  - Mitigation: the listener requires TLS, and the attachment fragment is generated from the same configuration as the server, with the CA inline. A missing CA is an error, not a reason to skip verification.
  - Residual risk: whoever holds the CA key, or can edit the attachment object, can still redirect proxies (`T-08`). CA custody stays with the consumer.
  - Evidence: [CVE-2026-52724][GHSA-wvmp]; `envoy@b45fd5c: docs/root/intro/arch_overview/security/threat_model.rst:90-91`; `CKO@b008a6c: internal/controller/engine_controller_envoyfilter.go:146-148`.
- **`S-09`**
  - Mitigation (consumer): restrict pod creation in gateway namespaces through RBAC, and count only pods that are running and controlled by a ReplicaSet or Deployment.
  - Mitigation (library): use pod-bound claims when present, so that quotas can be per pod.
  - Residual risk: pod-create permission in the gateway namespace "must be treated as equivalent to 'may read this Engine's rules'", and workloads that share a ServiceAccount share its access. The library cannot fix either.
  - Evidence: `CKO@b008a6c: internal/xds/authorize.go:281-294`; `CKO@b008a6c: design/002-ecds-rule-distribution.md:86`.
- **`S-10`**
  - Mitigation: take the identity only from the URI SANs that the standard library parsed on the verified leaf, require exactly one URI SAN, and check the trust domain.
  - Residual risk: the authenticator is not in the first release. A mesh certificate authenticates the mesh, not the tenant, so per-resource authorization is still needed.
  - Evidence: [CVE-2026-145366][GHSA-jjv7]; [CVE-2026-83620][GHSA-33qq]; `istio@a68857f: pkg/spiffe/spiffe.go:319-353`.
- **`S-11`**
  - Mitigation: insecure modes exist only as explicitly named options, never as the zero value of an ordinary setting, and each one warns at startup. TLS is required for any bearer-token mode, and a supplied `*tls.Config` has its floor validated.
  - Residual risk: a consumer can still choose the option. The warning makes the choice visible; it does not prevent it.
  - Evidence: [CVE-2025-64323][GHSA-4766]; [Kuma data plane authentication][kuma-dp] (documented warning for its no-authentication mode); [security notes][sec] section 9.

### 5.2 Tampering: the server must never send content it did not intend to send

| ID | Threat | Asset | Owner | ADR |
| --- | --- | --- | --- | --- |
| `T-01` | An on-path attacker alters configuration in transit, because the transport is plaintext or downgraded. | Payloads | MUST | [0008][ADR-0008] |
| `T-02` | The server sends a response without the resource (a snapshot that lacks the requested name). Envoy's legacy mux ignores and ACKs it; the unified mux rejects it. | Delivery integrity | MUST | [0003][ADR-0003], [0005][ADR-0005] |
| `T-03` | A replica serves older or different content than was accepted (stale responses, cross-replica inconsistency). | Delivery integrity | consumer, SHOULD | [0004][ADR-0004], [0005][ADR-0005] |
| `T-04` | Envoy remembers a rejected config: it stores a hash of the last `typed_config` before building it, so the same content resent is acknowledged without being built. | Delivery integrity | MUST, consumer | [0004][ADR-0004], [0005][ADR-0005] |
| `T-05` | A client manipulates `version_info` or the nonce, or rejects a resource it does not own, to force resends or corrupt retry state. | Delivery state | MUST | [0005][ADR-0005], [0007][ADR-0007] |
| `T-06` | A payload carries a remote code fetch URL: without a pinned digest the proxy runs whatever the host returns, and a tenant-supplied URL enables server-side request forgery (SSRF). | Proxy integrity, internal network | consumer | [0004][ADR-0004] |
| `T-07` | Resource names collide across tenants, or a recreated object inherits its predecessor's resource. | Payloads | consumer, MUST | [0007][ADR-0007] |
| `T-08` | Confused deputy through a tenant-controlled attachment object: a tenant redirects another tenant's proxy, or an untargeted object applies namespace-wide or mesh-wide. | Proxy integrity | consumer | [0010][ADR-0010] |
| `T-09` | Dependency and supply-chain risk: the library inherits flaws and breaking changes from Go, grpc-go, `x/net` and go-control-plane, and passes its own flaws to every consumer. | All | MUST | [0001][ADR-0001], [0003][ADR-0003], [0008][ADR-0008] |

- **`T-01`**
  - Mitigation: TLS is required, with TLS 1.3 as the default and a floor that cannot go below TLS 1.2. There is no implicit plaintext mode.
  - Residual risk: a platform TLS profile or FIPS build may change the parameters through the `*tls.Config` hook. The OpenShift default profile is UNVERIFIED ([security notes][sec] section 4, gaps).
  - Evidence: [GHSA-vp65-6644-qpqj][GHSA-vp65]; [CVE-2026-52724][GHSA-wvmp]; `CKO@b008a6c: internal/xds/listener.go:362-367`.
- **`T-02`**
  - Mitigation: "no resource available" is a distinct internal state. The library holds the stream and sends nothing, never lets a request reach a snapshot that lacks the requested name, and never clears a snapshot under open streams without closing them.
  - Residual risk: Envoy's reaction depends on its mux, so the test matrix must cover both ([ADR-0011]). With the legacy mux (the default in 1.39 and 1.40) the response changes nothing and is ACKed, so the server may wrongly believe it delivered or removed something. With the unified mux (the default on `main`, 1.41.0-dev) the ECDS subscription is called with an empty list and rejects it ("Unexpected number of resources").
  - Residual risk: the notes infer that go-control-plane would then answer that rejection with the same empty response, in a loop. This is an inference, it applies only to the unified mux, and it was not reproduced by test ([go-control-plane notes][gcp] section 3, inferences).
  - Evidence: [Envoy notes][envoy] section 1; `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_mux_impl.cc:533-536`; `envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/watch_map.cc:365-378`; `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:124-127`; `go-control-plane@bb8feea: pkg/cache/v3/simple.go:604-638,657-662`; `CKO@b008a6c: design/002-ecds-rule-distribution.md:78`; go-control-plane issue [#505][gcp-505].
- **`T-03`**
  - Mitigation: the consumer supplies an opaque content version that is equal exactly when the bytes are equal on every replica. The library never rolls back by itself, and its delivery signals show what each proxy acknowledged.
  - Residual risk: "readiness does not guarantee identical snapshots across replicas". The library alone cannot guarantee consistency. No public advisory was found for this risk; it is argued from design documents only ([security notes][sec] section 5, gaps).
  - Evidence: `CKO@b008a6c: design/002-ecds-rule-distribution.md:54-56,70,125`.
- **`T-04`**
  - Mitigation: the library detects a rejection by `error_detail`, never answers it directly, and retries after a backoff with content that differs through the consumer's tag carrier. Every ACK and rejection is surfaced to the consumer.
  - Residual risk: a consumer without a tag carrier gets reporting only, so the proxy keeps its previous or default config until the content changes. Envoy's `config_dump` also shows the rejected config as the current one. The behaviour rests on code reading and Envoy issue #48760; no test was run ([Envoy notes][envoy] section 4, gaps).
  - Evidence: `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:136-167,306-324`; Envoy issue [#48760][envoy-48760].
- **`T-05`**
  - Mitigation: the server tracks version and nonce per stream, ignores stale nonces, overwrites the version of an ACK with the version it sent, and authorizes the rejected resource before any retry state changes. Every client-supplied string is bounded.
  - Residual risk: a proxy can always reject its own resource and so drive its own backoff. `D-08` bounds the cost.
  - Evidence: `CKO@b008a6c: internal/xds/server.go:588-599,613-620,674-698`; `go-control-plane@bb8feea: pkg/server/sotw/v3/xds.go:118`; [xDS protocol][xds-proto].
- **`T-06`**
  - Mitigation: the library never fetches remote bytes and never interprets the payload. The consumer requires a SHA-256 digest together with the URL, allows `https` only, forbids userinfo, query and fragment, and applies a destination policy and proxy egress allow-lists.
  - Residual risk: the library cannot check any of this. CKO states that TLS and digest verification "do not replace" destination controls. Signature verification of Wasm modules beyond a digest was not researched.
  - Evidence: [CVE-2026-53716][GHSA-cxpq]; [CVE-2026-41413][GHSA-fgw5]; `envoy@b45fd5c: api/envoy/config/core/v3/base.proto:618`; `CKO@b008a6c: design/002-ecds-rule-distribution.md:100-102`.
- **`T-07`**
  - Mitigation: the consumer builds names that include the namespace and the owner's UID with an unambiguous structure. The library validates each name against a bounded length and a consumer-declared shape before authorization.
  - Residual risk: the library cannot check that names are unique across tenants.
  - Evidence: [CVE-2026-77531][GHSA-xqhm]; `CKO@b008a6c: design/002-ecds-rule-distribution.md:62-68`.
- **`T-08`**
  - Mitigation (consumer): RBAC on attachment objects, an owner-consent handshake for any cross-namespace attachment, and refusal to render an attachment without a target.
  - Mitigation (library): the fragment's values come from the server's configuration, and authorization binds each resource to a verified identity, so a redirected proxy still needs a grant.
  - Residual risk: whoever may write a raw patch object can point a proxy at any server, and the proxy will trust it (assumption A-1). That is platform RBAC.
  - Evidence: [CVE-2023-2816][HCSEC-2023-16]; [CVE-2026-53718][GHSA-fcrp]; `CKO@b008a6c: internal/controller/engine_controller_envoyfilter.go:180-185,242-248`; [ReferenceGrant type][gwapi-rg].
- **`T-09`**
  - Mitigation: the library declares minimum dependency versions and an advisory-tracking policy, keeps go-control-plane behind its own API so that an upgrade is an internal change, and has its own security policy (section 9).
  - Residual risk: go-control-plane is pre-1.0, broke its callback or cache interface in each of the last two releases, has no repository `SECURITY.md`, and has no published advisories, which "is not assurance". grpc-go's status for two HTTP/2 attacks is unconfirmed (`D-05`).
  - Evidence: [go-control-plane notes][gcp] sections 5 and 6; [security notes][sec] section 6.

### 5.3 Repudiation: decisions need a record that a peer cannot forge or flood

| ID | Threat | Asset | Owner | ADR |
| --- | --- | --- | --- | --- |
| `R-01` | There is no record of who was served or refused. | Auditability | SHOULD | [0009][ADR-0009] |
| `R-02` | A peer injects content into logs through strings it controls. | Logs | MUST | [0009][ADR-0009] |
| `R-03` | An ACK is treated as proof that the configuration is enforced. | Delivery integrity | SHOULD, consumer | [0005][ADR-0005], [0009][ADR-0009] |

- **`R-01`**
  - Mitigation: structured audit events for authentication and authorization decisions, with the verified identity, a reason code from a fixed set, and the resource name only after it passed shape validation. Events never contain tokens or payloads.
  - Residual risk: retention and tamper resistance of the audit sink are the consumer's. No source on either was found ([security notes][sec] section 9, gaps).
  - Evidence: `CKO@b008a6c: internal/xds/server.go:753-755`; `CKO@b008a6c: internal/xds/metrics.go:258,427`.
- **`R-02`**
  - Mitigation: logs are structured, client-supplied strings are bounded before logging, and unvalidated names are not logged. Refusals log at reduced verbosity because "a peer can repeat the request at will".
  - Residual risk: how the consumer's log sink renders values is outside the library.
  - Evidence: [CVE-2025-25294][GHSA-mf24]; `CKO@b008a6c: internal/xds/server.go:674-698,753-755`.
- **`R-03`**
  - Mitigation: the documentation states that an ACK means the config was valid in isolation, not that the filter runs. Readiness and ACK stay separate, and the consumer receives an event for each ACK and each rejection.
  - Residual risk: together with `T-04`, an ACK can follow a config that was never built, so the consumer must observe enforcement on the proxy side.
  - Evidence: [xDS protocol][xds-proto]; `CKO@b008a6c: design/002-ecds-rule-distribution.md:58`.

### 5.4 Information disclosure: one identity must never observe another's content, names or errors

| ID | Threat | Asset | Owner | ADR |
| --- | --- | --- | --- | --- |
| `I-01` | An authenticated tenant requests another tenant's resource and receives it. | Payloads | MUST, consumer | [0007][ADR-0007] |
| `I-02` | A wildcard or empty-name subscription returns everything the cache holds. | Payloads | MUST | [0002][ADR-0002], [0007][ADR-0007] |
| `I-03` | Resource-existence oracle: "unknown" and "not allowed" differ in status, message or log, so a tenant can enumerate names. | Resource names | MUST | [0007][ADR-0007] |
| `I-04` | Stale authorization and revocation latency: a revoked identity keeps its stream and keeps receiving updates. | Payloads | MUST, consumer | [0004][ADR-0004], [0007][ADR-0007] |
| `I-05` | Secrets placed in extension configs are readable through the proxy admin `/config_dump`, because Envoy does not redact them. | Payloads | consumer | [0009][ADR-0009] |
| `I-06` | Tokens or payloads are written to logs. | Tokens, payloads | MUST | [0009][ADR-0009] |
| `I-07` | Metric labels carry identities, resource names or hashes, which leaks tenant data and grows without bound. | Tenant metadata | MUST | [0009][ADR-0009] |
| `I-08` | Error text sent to peers reveals internal detail. | Internal state | MUST | [0007][ADR-0007], [0009][ADR-0009] |
| `I-09` | A debug surface on the proxy-facing listener (reflection, channelz, pprof, debug xDS type) bypasses authorization. | Payloads, internal state | MUST | [0008][ADR-0008], [0009][ADR-0009] |
| `I-10` | Tokens and payloads at rest: process memory, core dumps, heap profiles, or values persisted into API objects. | Tokens, payloads | MUST, consumer | [0004][ADR-0004], [0006][ADR-0006] |

- **`I-01`**
  - Mitigation: a server cannot be constructed without an authorization decision. The decision is asked for every request, denies by default, and takes only the authenticator's identity. The cache key is derived from that identity, so a shared cache cannot answer for another requester.
  - Residual risk: the correctness of the consumer's mapping from identities to resource names.
  - Evidence: [CVE-2021-34824][ISTIO-2021-007]; [CVE-2026-31838][GHSA-974c]; [CVE-2021-27098][GHSA-h746]; [CVE-2021-38698][HCSEC-2021-24].
- **`I-02`**
  - Mitigation: exactly one name is accepted, and `*`, `?` and empty names are refused.
  - Residual risk: none in the first release, because Envoy's ECDS client never sends a wildcard.
  - Evidence: [xDS protocol][xds-proto]; `go-control-plane@bb8feea: pkg/cache/v3/simple.go:248,539-560`; `CKO@b008a6c: internal/xds/server.go:622-630,705-709`.
- **`I-03`**
  - Mitigation: unknown and unauthorized resources produce the same status and the same fixed message, and the log line omits the client-supplied name.
  - Residual risk: response timing as an oracle was not examined in any source ([security notes][sec] section 3, gaps).
  - Evidence: `CKO@b008a6c: internal/xds/authorize.go:378-380`; `CKO@b008a6c: internal/xds/server.go:348,650,725,743`.
- **`I-04`**
  - Mitigation: the consumer states a maximum staleness for its authorization data, and the library fails closed when the data is older. The consumer's "authorization changed" signal closes the affected streams at once. Every request is authorized again, not only the first.
  - Residual risk: an interrupted watch can refresh a mapping from stale data, so revocation during a watch partition is not guaranteed; CKO lists this as unproven. A proxy that already holds a config keeps enforcing it, because the server cannot erase what a proxy holds.
  - Evidence: [CVE-2024-42486][GHSA-vwf8]; `CKO@b008a6c: internal/xds/limits.go:64-72`; `CKO@b008a6c: internal/xds/authorize.go:89-92,487-527`; `CKO@b008a6c: design/002-ecds-rule-distribution.md:90,134`.
- **`I-05`**
  - Mitigation: the documentation warns consumers. The consumer keeps secrets out of `TypedExtensionConfig`, references them through SDS-typed resources that Envoy does redact, and restricts the proxy admin interface.
  - Residual risk: the library cannot fix this for filters that cannot reference SDS, such as Wasm ([ADR-0013](adr/0013-secrets-as-second-kind.md)). A payload sent as `TypedStruct` or as an unknown `Any` is never redacted.
  - Evidence: `envoy@b45fd5c: api/envoy/extensions/wasm/v3/wasm.proto:117,181`; `envoy@b45fd5c: docs/root/operations/admin.rst:165-166`; [CVE-2025-24030][GHSA-j777]; [GHSA-r9pv-x3pm-4r2w][GHSA-r9pv]; [CVE-2026-49445][GHSA-3fcv]; [CVE-2021-32783][GHSA-5ph6].
- **`I-06`**
  - Mitigation: tokens, headers, request contexts and payloads are never logged at any level.
  - Residual risk: the consumer's own code can still log secrets; CKO's startup routine that logs every flag is still present (`CKO@b008a6c: cmd/manager/main.go:418-424`). Whether a proxy's rejection text contains payload fragments is UNVERIFIED ([security notes][sec] section 4, gaps).
  - Evidence: [GHSA-xr7q-jx4m-x55m][GHSA-xr7q]; [CVE-2023-29002][GHSA-pg5p]; `CKO@b008a6c: internal/xds/auth.go:81-82`.
- **`I-07`**
  - Mitigation: label values come only from fixed, enumerated sets. No identity, node ID, requested resource name, token or hash is a label. The metric prefix is chosen by the consumer.
  - Residual risk: delivery signals carry the verified identity and resource name to the consumer, which may export them on its own.
  - Evidence: `CKO@b008a6c: internal/xds/metrics.go:29-30,258,427,475`; [Istio notes][istio] section 7 (through [ADR-0009]).
- **`I-08`**
  - Mitigation: peers receive fixed error strings, and detail goes to the server log only.
  - Residual risk: the gRPC status code still distinguishes classes such as `Unauthenticated`, `ResourceExhausted` and `Unavailable`, by design.
  - Evidence: `CKO@b008a6c: internal/xds/server.go:261,534,560,782`; `CKO@b008a6c: internal/xds/auth.go:54-56`.
- **`I-09`**
  - Mitigation: the library registers no reflection, channelz, admin, pprof or debug xDS type, and offers no helper that does. Any debug endpoint is the consumer's deliberate act on a separate authenticated listener.
  - Residual risk: endpoints that a consumer adds are outside this control.
  - Evidence: [CVE-2026-145238][GHSA-635j]; [CVE-2026-31838][GHSA-974c]; `grpc-go v1.85.0: reflection/serverreflection.go:86-146`.
- **`I-10`**
  - Mitigation: cache keys are hashes of the token, payloads are kept in memory only, and tokens are never written to API objects.
  - Residual risk: the raw token stays in memory per stream while the stream is revalidated, so core dumps and heap profiles can contain tokens. The notes call this "a further argument for a dedicated audience or mTLS".
  - Evidence: `CKO@b008a6c: internal/xds/auth.go:319-322,366`; `CKO@b008a6c: design/002-ecds-rule-distribution.md:125`; `apiserver v0.37.2: pkg/authentication/token/cache/cached_token_authenticator.go:80-82`.

### 5.5 Denial of service: every limit is explicit, because the defaults are permissive

| ID | Threat | Asset | Owner | ADR |
| --- | --- | --- | --- | --- |
| `D-01` | An unrecovered panic in a handler, interceptor or callback ends the process and disconnects every proxy. | Server availability | MUST | [0008][ADR-0008] |
| `D-02` | Unbounded reads and pre-authentication work: bodies are read, parsed or queued before the peer is authenticated. | Server availability | MUST | [0006][ADR-0006], [0008][ADR-0008] |
| `D-03` | TokenReview amplification: every unique invalid token triggers a review, which loads the shared API server. | API server availability | MUST | [0006][ADR-0006], [0008][ADR-0008] |
| `D-04` | State exhaustion: limiter buckets, delivery records or cache entries grow with values the peer chooses. | Server memory | MUST | [0003][ADR-0003], [0005][ADR-0005] |
| `D-05` | HTTP/2 protocol attacks: rapid reset, CONTINUATION flood, ping and settings floods, DATA fragmentation, MadeYouReset. | Server availability | MUST | [0008][ADR-0008] |
| `D-06` | Connection exhaustion and slow TLS handshakes. | Server availability | MUST | [0008][ADR-0008] |
| `D-07` | Slow readers: a peer stops reading, and large responses stay in memory. | Server memory | MUST | [0008][ADR-0008] |
| `D-08` | NACK storms and reconnect loops: a rejecting proxy drives repeated full responses. | Server CPU and bandwidth | MUST | [0005][ADR-0005] |
| `D-09` | Per-tenant noisy neighbours: one identity takes the streams, responses or authentication capacity that others need. | Other tenants' availability | MUST, SHOULD | [0007][ADR-0007], [0008][ADR-0008] |
| `D-10` | An API-server outage cascades: revalidation failures close every stream, and all proxies reconnect at once. | Server and API server availability | MUST | [0006][ADR-0006] |
| `D-11` | Buggy or malicious consumer code blocks, or does remote I/O under a shared lock, and stalls all tenants. | Server availability | MUST, consumer | [0004][ADR-0004], [0008][ADR-0008] |
| `D-12` | No configuration is available, so proxies return HTTP 500 for all traffic, or run without the filter if the consumer chose to fail open. | Proxy availability or enforcement | consumer | [0002][ADR-0002], [0010][ADR-0010] |
| `D-13` | Certificate and CA rotation: the serving certificate expires, or the CA changes while proxy configuration still carries the old CA. | Server reachability | SHOULD, consumer | [0008][ADR-0008], [0010][ADR-0010] |

- **`D-01`**
  - Mitigation: panics are recovered on every handler and interceptor; only that stream closes, and the event is counted. All peer data and all TokenReview output are treated as untrusted input. Request handling gets fuzz tests ([ADR-0011]).
  - Residual risk: a panic in a goroutine that the library did not start is outside this control (our inference).
  - Evidence: [CVE-2026-84445][GHSA-2v4p]; [CVE-2026-145368][GHSA-r567]; [GHSA-5mxq-7xq4-3vx8][GHSA-5mxq]; [GHSA-2fvr-33wm-m245][GHSA-2fvr]; [security notes][sec] section 6 (no `recover()` in go-control-plane's `pkg/server`).
- **`D-02`**
  - Mitigation: admission runs on headers, and a refusal is sent without reading the body. Method, content type and path are checked before any review. The length in each message header is checked against the request limit before the message is read, and the bearer token is capped (64 KiB in CKO).
  - Residual risk: the TLS handshake and header parsing still run before authentication; timeouts and header limits bound them. The numeric default for the header list size is not backed by measurement against Envoy ([ADR-0008]).
  - Evidence: [CVE-2022-23635][GHSA-856q]; [CVE-2026-145370][GHSA-7vw6]; [GHSA-5mxq-7xq4-3vx8][GHSA-5mxq]; `CKO@b008a6c: internal/xds/listener.go:448-467,531-540,651-730`; CKO commit `be61a68`.
- **`D-03`**
  - Mitigation: the authentication cache stores successes only and is bounded. A per-source failure budget charges rejected tokens, even when the caller leaves during the review. Fixed pools of authentication slots and review permits bound concurrency, and each review has a timeout.
  - Residual risk: the failure budget is per source address, so gateways behind one address share it. Slots are shared by all sources, so one source can delay others until its budget is spent. No measurement of TokenReview cost was found ([security notes][sec] section 2, gaps).
  - Evidence: `CKO@b008a6c: internal/xds/auth_limiter.go:29-38,67-69,143-160`; `CKO@b008a6c: internal/xds/server.go:274-321`; `CKO@b008a6c: internal/xds/limits.go:258-259,272-276`; CKO commit `2f1dc34`.
- **`D-04`**
  - Mitigation: hard caps with a shared overflow bucket for limiter state (4,096 buckets in CKO), a bounded number of delivery records (at most `4 × MaxStreams`), a server-derived cache key, and bounds on every client-supplied string.
  - Residual risk: CKO's revocation counter grows by one integer per resource ever revoked and is never pruned, by design ([CKO notes][cko] section 5, inferences).
  - Evidence: `go-control-plane@bb8feea: pkg/cache/v3/simple.go:453-457,437-443` (a status entry per node key, removed only by `ClearSnapshot`); `CKO@b008a6c: internal/xds/auth_limiter.go:33-38`; `CKO@b008a6c: internal/xds/delivery.go:57-63`.
- **`D-05`**
  - Mitigation: minimum versions of Go, `x/net` and grpc-go (section 9), plus explicit limits on concurrent streams, header size and frame size. CKO allows 8 streams per connection.
  - Residual risk: no primary grpc-go statement was found for MadeYouReset (CVE-2025-8671) or the CONTINUATION flood (CVE-2023-45288). Which HTTP/2 stack serves the listener decides which advisories apply, and that choice is not recorded (section 11).
  - Evidence: [GO-2023-2102]; [GHSA-m425-mq94-257g][GHSA-m425]; [GO-2024-2687]; [VU#421644][VU-421644]; [VU#767506][VU-767506]; [GHSA-hrxh-6v49-42gf][GHSA-hrxh]; [CVE-2026-84304][GHSA-vp52]; [GO-2026-4559]; [GO-2026-6603]; [GO-2026-6612]; [GO-2026-6617].
- **`D-06`**
  - Mitigation: a handshake timeout (10 s in CKO), a pool of connections without an admitted stream that has a global and a per-source cap with ranked eviction, and idle timeouts. Connections with an admitted stream are never closed to make room.
  - Residual risk: fairness depends on the number of source addresses; host-network pods on one node share an address.
  - Evidence: `CKO@b008a6c: internal/xds/listener.go:58,81-89,899-1000`; `grpc-go v1.85.0: server.go:192` (default 120 s).
- **`D-07`**
  - Mitigation: a write deadline per chunk and per flush, a minimum response rate (64 KiB/s in CKO), and connection close when writes make no progress. A response still in flight is reset when its stream ends.
  - Residual risk: each stalled stream can hold one response until its deadline (our inference from the limits). `Limits.MaxPendingWatches` and `Limits.MaxQueuedUpdates` in CKO are declared and defaulted to 1 but never read by other non-test code, so they are not working controls (`CKO@b008a6c: internal/xds/limits.go:58-63,132-133,152-153,193-194`; [CKO notes][cko] section 8). The only bound the notes evidence is go-control-plane's capacity-1, single-use watch channel in unordered state-of-the-world mode (`go-control-plane@bb8feea: pkg/server/sotw/v3/xds.go:133`).
  - Evidence: `CKO@b008a6c: internal/xds/listener.go:90-97,184-190,545-628`.
- **`D-08`**
  - Mitigation: a rejection never costs a response. The library parks it, backs off per proxy from 2 s doubling to 30 s, and then resets the stream with `Unavailable`. Stale and repeated rejections are counted and ignored. Full responses are charged to a per-pod or per-identity budget, and one rejecting proxy does not cause sends to others.
  - Residual risk: there is no attempt limit, by decision, so a proxy that always rejects reconnects at the capped interval indefinitely. Each reset re-runs admission and authorization. With `google_grpc`, the proxy's extra channel backoff is UNVERIFIED ([Envoy notes][envoy] section 6).
  - Evidence: go-control-plane issues [#46][gcp-46] and [#962][gcp-962]; `go-control-plane@bb8feea: pkg/cache/v3/simple.go:604-638`; `CKO@b008a6c: internal/xds/server.go:759-774`; `CKO@b008a6c: design/002-ecds-rule-distribution.md:80`.
- **`D-09`**
  - Mitigation: limits on connections, streams, authentication failures and responses, each per source, per identity and globally. The consumer's decision may return a capacity hint; without one the library uses flat per-identity limits. An authenticated identity that no resource grants is refused at admission.
  - Residual risk: "Quotas cannot protect against all kinds of resource sharing". A scale-up beyond about three times the counted pods can see brief refusals in CKO. For mutually hostile tenants, one instance per tenant remains the answer.
  - Evidence: `CKO@b008a6c: internal/xds/server.go:337-367`; `CKO@b008a6c: internal/xds/limits.go:260-263`; [GHSA-4q5v-c23h-2v6h][GHSA-4q5v]; [Kubernetes multi-tenancy][k8s-mt].
- **`D-10`**
  - Mitigation: a transport or API error during revalidation leaves the stream open, and only two consecutive rejections close it. Stream lifetimes carry jitter. A new stream that cannot be reviewed gets `Unavailable` and no cache entry.
  - Residual risk: this is a deliberate fail-open exception. A revoked token survives an API-server outage until the stream's maximum lifetime (10 minutes plus jitter in CKO).
  - Evidence: `CKO@b008a6c: internal/xds/auth.go:48-51,568-579,659-666`.
- **`D-11`**
  - Mitigation: the library does not fetch remote data, holds no lock shared across tenants during I/O (TokenReview included), and recovers panics from consumer callbacks (`D-01`).
  - Residual risk: the decision records state no deadline for consumer callbacks, so a callback that blocks holds its stream. A hostile consumer cannot be contained (assumption A-5).
  - Evidence: [GHSA-4q5v-c23h-2v6h][GHSA-4q5v]; [CVE-2026-53716][GHSA-cxpq]; CKO commit `2f1dc34` (resource lookup under the store lock).
- **`D-12`**
  - Mitigation: the consumer chooses the default config and the failure policy in the attachment. The library never withdraws a served resource implicitly, and readiness covers listener and certificate state.
  - Residual risk: fail open or fail closed is a product choice. Proxies that already hold a config keep it while the server is down.
  - Evidence: [Envoy extension configuration][envoy-ext]; `CKO@b008a6c: design/002-ecds-rule-distribution.md:112-117,127-135`.
- **`D-13`**
  - Mitigation: the serving certificate and the CA reload without restart, their expiry is reported, and readiness requires both to be loaded. The fragment takes the CA from the same source as the listener.
  - Residual risk: the CA is inlined into proxy configuration that the server does not own, so a CA change needs the consumer to re-render the attachment with overlapping trust. CKO today caches the first CA it reads ("Rotation still needs a restart") and states that "leaf certificate reload alone is not seamless CA rotation".
  - Evidence: `CKO@b008a6c: internal/xds/ca.go:28-31`; `CKO@b008a6c: design/002-ecds-rule-distribution.md:106`; `CKO@b008a6c: internal/xds/certexpiry.go:32-45`; `envoy-gateway@4b0f61c: internal/crypto/cert_load.go:49-56`.

### 5.6 Elevation of privilege: a server flaw must not become cluster access or proxy code execution

| ID | Threat | Asset | Owner | ADR |
| --- | --- | --- | --- | --- |
| `E-01` | A compromised server yields a live API credential for every connected gateway ServiceAccount (default token mode). | Cluster | consumer | [0006][ADR-0006] |
| `E-02` | A compromised server, or hostile content from consumer code, yields code execution in every proxy when the payload is Wasm or a dynamic module. | All proxies | consumer | [0004][ADR-0004] |
| `E-03` | A tenant-authored object makes the consumer's controller grant its own identity or another namespace's secrets (confused deputy in the operator). | Payloads, operator identity | consumer | [0007][ADR-0007], [0010][ADR-0010] |
| `E-04` | The server's ServiceAccount is over-privileged, so any server flaw becomes cluster access. | Cluster | MUST, consumer | [0012][ADR-0012] |
| `E-05` | A method or path deny rule is bypassed by non-canonical input. | Listener | MUST | [0008][ADR-0008] |
| `E-06` | Trust is granted by source address (loopback, pod IP, CIDR). | Identity | MUST | [0006][ADR-0006], [0009][ADR-0009] |
| `E-07` | Consumer code bypasses the library's authorization through raw go-control-plane seams (callbacks, custom cache, node hash). | Payloads | MUST | [0003][ADR-0003] |

- **`E-01`**
  - Mitigation: a dedicated audience or mutual TLS removes the replayable credential. Otherwise the consumer keeps gateway ServiceAccount RBAC and server privileges minimal.
  - Residual risk: accepted in the default mode, and stated in the documentation and the startup log ([ADR-0006]).
  - Evidence: [security notes][sec] section 2, inferences; [Managing service accounts][k8s-sa-admin].
- **`E-02`**
  - Mitigation: code digests are pinned by an authority separate from the serving replica, the server runs with minimal privileges, and serving is separated from writing where the consumer can.
  - Residual risk: inherent, because the library is inside Envoy's trusted computing base (assumption A-1).
  - Evidence: `envoy@b45fd5c: docs/root/intro/arch_overview/security/threat_model.rst:90-96,150`; `CKO@b008a6c: design/002-ecds-rule-distribution.md:174-178`.
- **`E-03`**
  - Mitigation: the consumer validates tenant-authored objects against controller-owned names and identities, requires target-namespace consent for cross-namespace references, and revokes access when consent is removed.
  - Residual risk: entirely in the consumer's controllers.
  - Evidence: [GHSA-gmx8-fhfh-mgjx][GHSA-gmx8]; [CVE-2026-102688][GHSA-36fr]; [CVE-2026-53718][GHSA-fcrp].
- **`E-04`**
  - Mitigation: the library needs one RBAC rule, `create` on `tokenreviews`, and only when the TokenReview authenticator is used. It takes the review client as an interface, so the consumer supplies client and RBAC.
  - Residual risk: whatever the consumer's authorization decision reads is added on top.
  - Evidence: [security notes][sec] section 9; [ADR-0012].
- **`E-05`**
  - Mitigation: an allow-list of the exact method, never a deny-list, and a grpc-go version at or above the floor in section 9.
  - Residual risk: none identified.
  - Evidence: [CVE-2026-33186][GHSA-p77j]; `CKO@b008a6c: internal/xds/listener.go:448-462`.
- **`E-06`**
  - Mitigation: no code path grants trust by address. A source address is used only as a rate-limit key.
  - Residual risk: none identified in the library.
  - Evidence: [CVE-2022-39388][GHSA-6c6p] (code-level root cause UNVERIFIED, [Istio notes][istio] section 9); [CVE-2026-45021][GHSA-3vcp].
- **`E-07`**
  - Mitigation: the public API contains no go-control-plane Go types, and a stream without an admission record in its context is refused.
  - Residual risk: this guards against mistakes, not against a hostile consumer (assumption A-5).
  - Evidence: [GHSA-qxh6-6qr5-cmv3][GHSA-qxh6]; [CVE-2026-53714][GHSA-22xc]; `CKO@b008a6c: internal/xds/server.go:528-535`.

**Recap:** Of the 53 threats, the library closes most by construction, and the ones it cannot close are the choice of credential, the authorization data, the payload content and the proxy side.

## 6/11 — Deep dives: five areas where one table or one ordered list carries the argument

### 6a. Authentication: no mode is free, so the first release accepts a replayable token and says so

**Conclusion:** without changing the pod template or the proxy bootstrap, a third-party server can only accept a token that is also valid somewhere else. The first release therefore ships TokenReview with a mandatory, explicit audience, and it states the replay class at startup instead of hiding it ([ADR-0006]).

**Why the choice is forced.** Envoy reads a token from a file; it cannot call the TokenRequest API. A token with a dedicated audience therefore needs a projected volume, which means changing the pod template ([security notes][sec] section 2, inferences). A third party beside Istio does not own that template.

| Mode | Replay target | Pod-template change | Revocation behaviour | Where usable |
| --- | --- | --- | --- | --- |
| Default pod token, API-server audience | Kubernetes API server, as the gateway's ServiceAccount | None | TokenReview fails after pod deletion or ServiceAccount re-creation; no other mechanism | Istio (proven by CKO); Kuma (UNVERIFIED end to end) |
| Token with the host control plane's audience, for example `istio-ca` | The control plane that the audience names; for `istio-ca`, istiod's CA and xDS (inference, not tested) | None on Istio gateway pods | Same as above | Istio; Envoy Gateway gateway-namespace mode (untested) |
| Dedicated-audience projected token | None outside this server, as long as other recipients check the audience | Yes: a `serviceAccountToken` projected volume | Same as above; lifetime at least 10 minutes | Where the consumer or platform owns the pod template |
| Mesh mutual TLS (SPIFFE workload certificate) | None: the private key never leaves the pod | None in the pod template; needs a way to present the certificate (UNVERIFIED beside Istio) | Not researched in the notes | Mesh-specific; next implementation after TokenReview |
| Offline JWT validation (OIDC/JWKS) | Same as the token it validates | Not applicable | Token stays valid until expiry; no pod-deletion check | Not adopted; the notes see it only as an explicit opt-in |

References for the table:

- Default token: [Managing service accounts][k8s-sa-admin]; `CKO@b008a6c: design/002-ecds-rule-distribution.md:88`; [use-case notes][use] section 1.
- Control-plane audience: `istio@a68857f: security/pkg/server/ca/authenticate/kubeauth/kube_jwt.go:130`; [use-case notes][use] section 1, inferences.
- Dedicated audience: [Projected volumes][k8s-pv]; [Configure service accounts][k8s-sa-cfg].
- Mutual TLS: [security notes][sec] section 2(c); [ADR-0006], follow-up work.
- Offline validation: [Managing service accounts][k8s-sa-admin]; [CVE-2026-145370][GHSA-7vw6]; [CVE-2026-31837][GHSA-v75c]; [GHSA-5mxq-7xq4-3vx8][GHSA-5mxq].

**The trade-off in the default mode.** The default pod token "has the kube-apiserver as its audience" and expires after one hour by default or when the pod is deleted. So a compromise of the server, its memory or its logs yields a credential that the API server accepts for every connected gateway ServiceAccount ([security notes][sec] section 2, inferences). CKO and Kuma accept this today ([ADR-0006]).

**Why not the mesh token.** Accepting the `istio-ca` token moves the replay target to istiod. The notes call this "arguably worse" for a gateway whose ServiceAccount has little RBAC. It was not tested.

**Why not mutual TLS first.** It avoids replay, but no verified way exists to configure it beside Istio without bootstrap changes ([ADR-0006]). The notes disagree with each other on how hard this is; see section 11.

**What the proxy build must contain.** The token-file path needs the Google gRPC client and `envoy.grpc_credentials.file_based_metadata` compiled into the proxy. Both are present in `istio/proxy`, the credential extension is absent from Cilium's proxy build, and OpenShift's build is UNVERIFIED ([use-case notes][use] section 1).

**Rules that hold in every token mode.** The audience is checked in `status.audiences`, only ServiceAccount identities are accepted, a missing claim fails closed, authentication precedes the request body, and open streams are revalidated and have a maximum lifetime ([ADR-0006]).

**Recap:** The default mode works beside Istio today and is replayable against the API server; a dedicated audience or mutual TLS removes the replay but needs control of the pod template or the bootstrap.

### 6b. Authorization and multi-tenancy: the library enforces the decision, and only the consumer can make it

**Conclusion:** the library guarantees that a decision is asked for every request, with an identity that only the authenticator produced, and that a denial reveals nothing. Who owns which resource is a decision that only the consumer can make ([ADR-0007]).

**Why authorization gets its own mandatory seam.** In the advisory record, authorization fails more often than authentication. The recurring root cause is a server that authenticates one value and then authorizes on another, client-supplied one ([security notes][sec] section 3).

What the library enforces:

- **The decision is required.** A server cannot be constructed without one, and the default is deny.
- **It is asked on every request**, including subscription changes and rejections.
- **Identity comes only from the authenticator.** No code path reads `Node` for a decision.
- **Names are validated first**: bounded length and a consumer-declared shape.
- **Wildcard and empty names are refused.**
- **Unknown and unauthorized look the same** to the peer.
- **Stale data fails closed**, at the staleness the consumer states.
- **A change signal closes affected streams at once.**
- **The unit of isolation is the verified identity.** One identity never observes another's resource names, errors or quota consumption, and there is no "trusted network" mode ([security notes][sec] section 8, inferences).

What only the consumer can decide ([security notes][sec] section 8):

- **The mapping** from identities to resource names, and its source of truth.
- **Cross-namespace attachment**: whether it is allowed, and which object expresses the owner's consent. A ReferenceGrant-like handshake is the established model.
- **Who may create attachment objects** and pods in gateway namespaces.
- **NetworkPolicy and CNI support.**
- **The tenancy model**: teams that cooperate (soft) or mutually hostile customers (hard).

**Kubernetes gives no hard tenancy for a shared cluster-scoped service.** The network is open by default, and namespace isolation does not cover cluster-scoped objects ([Kubernetes multi-tenancy][k8s-mt]). So for hard tenancy the guidance is one server instance, or one cluster, per tenant.

**Shared identities weaken every control.** Workloads that share a ServiceAccount share its access, and pod-create permission in a gateway namespace equals read access to that gateway's resources (`CKO@b008a6c: internal/xds/authorize.go:288-294`). Pod-bound claims and per-pod quotas narrow this; they do not remove it.

**Recap:** The library makes the unsafe configuration impossible to express, and the consumer remains responsible for the truth of its own authorization data.

### 6c. Confidentiality: the library protects the wire and its own output, and the payload is readable at both ends

**Conclusion:** a payload can be read in at least seven places between the content source and the proxy. The library controls three of them. The proxy side, where Envoy prints extension configs unredacted, is the one it cannot protect ([ADR-0009]).

| Place | Who can read it | Protection | Owner |
| --- | --- | --- | --- |
| Content source and consumer memory | The server process and whoever can inspect it | Minimal server privileges | consumer |
| Kubernetes objects, if the consumer persists payloads | Anyone with read access to those objects | Do not persist; keep payloads in memory only | consumer |
| Library memory (cache, queued response) | The server process; core dumps and heap profiles | No pprof or debug surface | library |
| The wire between server and proxy | An on-path attacker, if TLS is absent | TLS required; TLS 1.3 default | library |
| Library logs, metric labels, error text, audit events | Whoever reads the sinks; the peer for error text | Never log or label payloads or tokens; fixed error strings | library |
| Proxy memory and `/config_dump` | Whoever reaches the proxy admin interface; a compromised proxy | None from the server | consumer, platform |
| Remote code host named in the payload | The host sees the proxy's fetch; anyone who can alter it controls the code | Digest pinning; egress policy | consumer |

References for the table: `CKO@b008a6c: design/002-ecds-rule-distribution.md:125`; [ADR-0008]; [ADR-0009]; [Envoy notes][envoy] section 7; [security notes][sec] sections 4 and 5.

**Envoy redacts by annotation, and extension configs have none.** `config_dump` replaces only fields annotated `udpa.annotations.sensitive`. The Wasm `PluginConfig.configuration` and `VmConfig.configuration` fields carry no such annotation, and none exists in the Lua, ext_proc or dynamic-module protos (`envoy@b45fd5c: api/envoy/extensions/wasm/v3/wasm.proto:117,181`; [Envoy notes][envoy] section 7).

**Admin-interface exposure is a frequent advisory class.** Four published advisories in the notes reach the admin interface or its dump from a less privileged position: [CVE-2025-24030][GHSA-j777], [GHSA-r9pv-x3pm-4r2w][GHSA-r9pv], [CVE-2026-49445][GHSA-3fcv] and [CVE-2021-32783][GHSA-5ph6].

**The safer pattern needs SDS.** Secrets delivered as SDS-typed resources are annotated sensitive and redacted in dumps, and an extension config can reference them by name ([security notes][sec] section 4, inferences). The library does not serve SDS in the first release ([ADR-0002]), so until then the consumer must keep secrets out of payloads or accept the exposure.

**Tokens are the second confidential asset.** The library never logs them and hashes its cache keys, but it holds the raw token per stream for revalidation (`CKO@b008a6c: internal/xds/auth.go:366`). Process memory is therefore a token store, which is one more reason to prefer a dedicated audience (section 6a).

**Recap:** The library keeps payloads and tokens out of the wire, logs, labels and errors; what the proxy holds is visible to whoever reaches its admin interface.

### 6d. Availability: twelve ordered layers, each of which bounds the work the next one can be asked to do

**Conclusion:** the defence is a sequence. Each layer runs before the peer can cause more expensive work, and a recovery wrapper surrounds all of them. The order is the lesson of CKO's fix commits: every one of these controls was missing from an implementation that had already been reviewed ([CKO notes][cko] section 6, inferences).

| Order | Layer | What it bounds | CKO reference |
| --- | --- | --- | --- |
| 1 | Accept and connection pool | Connections without an admitted stream, globally and per source; accept errors back off | `internal/xds/listener.go:370-398,898-1018` |
| 2 | TLS handshake | Time to finish the handshake (10 s) | `internal/xds/listener.go:58,407-413` |
| 3 | HTTP/2 settings | Streams per connection (8), frame size, idle and ping timeouts, receive window | `internal/xds/listener.go:70-89,180-196` |
| 4 | Header checks | Header bytes and read time; method, content type and path allow-list before any review | `internal/xds/listener.go:427-430,448-462` |
| 5 | Pre-body authentication | Token shape, per-source failure budget, authentication slots, review permits, review timeout | `internal/xds/auth_limiter.go:40-65`; `internal/xds/server.go:274-335` |
| 6 | Admission | Streams globally, per pod, per identity and per namespace; identities that nothing grants | `internal/xds/server.go:337-367` |
| 7 | Request read | First-request deadline, message size, read deadline, messages read ahead (2) | `internal/xds/listener.go:651-739`; `internal/xds/server.go:536-552` |
| 8 | Request validation | Type URL, exactly one name, bounds on every string | `internal/xds/server.go:674-709` |
| 9 | Authorization | Asked on every request; registry slot only after authorization | `internal/xds/server.go:635-637,719-746` |
| 10 | Delivery | Response budget; rejections parked with backoff and never answered | `internal/xds/server.go:759-774,1073-1122` |
| 11 | Response write | Write deadline per chunk, minimum rate, stalled connection closed | `internal/xds/listener.go:90-97,545-628` |
| 12 | Stream lifetime | Periodic revalidation; maximum lifetime with jitter | `internal/xds/auth.go:497-591,659-666` |

All references in the table are `CKO@b008a6c`. The values are CKO's, not decided library defaults; [ADR-0008] decides that every limit is set explicitly and that defaults are confirmed against real Envoy first.

**Around every layer: panic recovery.** One unrecovered panic ends the process in grpc-go, and four comparable projects shipped one in 2026 ([security notes][sec] section 6). The library recovers on every handler and interceptor and closes only that stream ([ADR-0008]).

**Why the library must own the listener.** Layers 1 to 5 and 11 run before gRPC sees the request, or wrap the response writer, so they cannot be expressed as interceptors on a server that the consumer builds ([ADR-0008]).

**grpc-go's defaults protect none of this.** An unconfigured server allows `math.MaxUint32` concurrent streams per connection, a 16 MiB header list, a 120 s handshake and no connection age (`grpc-go v1.85.0: server.go:189-192`; `grpc-go v1.85.0: internal/transport/defaults.go:48`).

**Two bounds protect other systems.** Layer 5 protects the Kubernetes API server from review floods. Layer 12 deliberately keeps streams open on review transport errors, so that an API-server outage does not become a reconnect storm (`CKO@b008a6c: internal/xds/auth.go:568-579`).

**Known weak spots.** The per-source failure budget is shared by all gateways behind one address, and authentication slots are shared by all sources (`CKO@b008a6c: internal/xds/limits.go:258-259,272-276`). Global concurrency limits are the backstop.

**Recap:** Availability comes from ordering cheap checks before expensive work, from the connection pool down to the stream lifetime, with panic recovery around all of it.

### 6e. Integrity of delivery: the server controls what the proxy runs, and the protocol gives almost no signal back

**Conclusion:** xDS has no reliable signal that a config was applied. Integrity therefore depends on four server-side rules: never send an unintended empty or older resource, never trust an ACK as proof, always retry a rejection with different content, and keep every replica's content derived from the same accepted input ([ADR-0004], [ADR-0005]).

**What the protocol does not give.** An ACK "does not mean that the configuration has been applied successfully", state-of-the-world has no "resource does not exist" message, and nonces are valid only within one stream ([xDS protocol][xds-proto]).

The rules, each with its reason:

1. **Never serialise "no resource" as an empty success.** go-control-plane sends a response with zero resources when the snapshot lacks the requested name. Envoy's legacy mux (the default in 1.39 and 1.40) ignores and ACKs such a response, and the unified mux (the default on `main`) passes an empty list to the ECDS subscription, which rejects it. Neither outcome is a removal, so the library must hold the stream instead (`go-control-plane@bb8feea: pkg/cache/v3/simple.go:604-638,657-662`; [Envoy notes][envoy] section 1; `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:124-127`).
2. **Never answer a rejection directly.** go-control-plane treats a rejection as a version mismatch and re-sends the same resource at once, in a loop (go-control-plane issue [#962][gcp-962]).
3. **Retry with different content, not only a different version.** Envoy stores the hash of the last `typed_config` before building the filter, so identical content is acknowledged without a build (`envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:136-167`; Envoy issue [#48760][envoy-48760]).
4. **Own version and nonce state on the server.** An ACK of the last response cannot be turned into a resend by a client-chosen `version_info` (`CKO@b008a6c: internal/xds/server.go:613-620`).
5. **Derive versions from content.** Replicas share no state, so the version must be equal exactly when the bytes are equal on every replica ([ADR-0004]).
6. **Make rollback an explicit consumer action.** It must never be a side effect of a replica restarting with older inputs ([security notes][sec] section 5, inferences).
7. **Never withdraw implicitly.** State-of-the-world ECDS cannot remove a resource, so "withdraw" means the server stops distributing; proxies keep what they hold ([ADR-0002]).

**What stays outside the library.** A config that is valid as a protobuf can still crash or freeze a proxy, because Envoy fixes config-driven crashes in the open as bugs, in line with its threat model ([Envoy notes][envoy] section 8). Validation against the exact Envoy version and gradual rollout are the consumer's ([ADR-0004]).

**Code that the proxy fetches.** Envoy requires `RemoteDataSource.sha256` to be non-empty, and CKO requires URL and digest together (`envoy@b45fd5c: api/envoy/config/core/v3/base.proto:618`; `CKO@b008a6c: design/002-ecds-rule-distribution.md:100`). The library does not inspect either, because it does not interpret payloads.

**Recap:** The library guarantees that it sends only intended content and retries rejections correctly; it cannot guarantee that a proxy runs what it acknowledged.

## 7/11 — Lessons: published advisories reduce to eight recurring root causes

The security notes opened 43 advisories at the primary source on 2026-12-08 ([security notes][sec] section 7). The table lists the 24 most relevant. Rows marked with an asterisk have one caveat, explained under the table.

| Advisory | Project | Root cause | Lesson | Maps to |
| --- | --- | --- | --- | --- |
| [CVE-2026-53714][GHSA-22xc] | Envoy Gateway | Authentication was a stream interceptor for one message type; unary Fetch was open | Authenticate at admission, whatever the message type; register only served methods | [ADR-0008], `S-02` |
| [CVE-2025-64323][GHSA-4766] | kgateway | The xDS interface had no authentication | Authentication on by default and impossible to forget | [ADR-0006], `S-01` |
| [GHSA-qxh6-6qr5-cmv3][GHSA-qxh6] | kgateway | SDS listener without TLS or authentication; the node hash ignored the caller | A node hash that ignores the caller is an authorization bypass | [ADR-0003], `S-03` |
| [CVE-2026-145237][GHSA-gf6w] | Istio | Token validated against one cluster; secrets served by a client-claimed cluster ID | Every attribute used for authorization comes from the validated credential | [ADR-0007], `S-03` |
| [CVE-2026-18677][GHSA-744g] | Kuma | A label became the workload identity without being bound to the token | Optional bindings are bypasses | [ADR-0007], `S-03` |
| [CVE-2021-34824][ISTIO-2021-007] | Istio | An authorized client could fetch any cached TLS key across namespaces | A shared cache is keyed by, or checked against, the requester | [ADR-0007], `I-01` |
| [CVE-2026-145368][GHSA-r567] | Istio | A NACK for a never-subscribed type hit a nil value; no stream panic recovery | Recover panics; validate each request against stream state | [ADR-0008], `D-01` |
| [GHSA-5mxq-7xq4-3vx8][GHSA-5mxq] | Kuma | Unchecked type assertion on a token field before the signature check | Token pre-parsing is unauthenticated attack surface | [ADR-0008], `D-02` |
| [GHSA-2fvr-33wm-m245][GHSA-2fvr] | Envoy Gateway | Indexing a missing entry in TokenReview output caused a panic | TokenReview output is untrusted; a missing claim is a failed authentication | [ADR-0006], `S-06` |
| [CVE-2026-84445][GHSA-2v4p] | grpc-go | An interceptor indexed an empty slice; per-RPC goroutines do not recover | Interceptors are part of the unauthenticated surface | [ADR-0008], `D-01` |
| [CVE-2026-145238][GHSA-635j] | Istio | A debug xDS type ignored a parse error before its authorization check | Authorize before parsing; no debug types on the proxy listener | [ADR-0009], `I-09` |
| [CVE-2026-31838][GHSA-974c]* | Istio | A debug handler over xDS did not set the caller's namespace | Every entry point to the same data passes the same authorization | [ADR-0009], `I-09` |
| [CVE-2026-31837][GHSA-v75c]* | Istio | A failed key lookup exposed hard-coded default keys | A failed lookup denies; it never substitutes a default | [ADR-0006], section 9 |
| [CVE-2026-52724][GHSA-wvmp] | Kuma | The data plane skipped certificate verification when no CA was set, then sent its token | Generated client config pins the CA; a missing CA is an error | [ADR-0010], `S-08` |
| [CVE-2024-42486][GHSA-vwf8] | Cilium | Revoked ReferenceGrants were not propagated | Revocation needs its own trigger and a bounded latency | [ADR-0007], `I-04` |
| [CVE-2025-24030][GHSA-j777] | Envoy Gateway | Path traversal from the metrics endpoint to the admin `/config_dump` | Payloads are readable from the proxy admin interface | [ADR-0009], `I-05` |
| [CVE-2026-53716][GHSA-cxpq] | Envoy Gateway | Unbounded decompression; digest optional and checked late | Do not fetch in the serving process; digest first | [ADR-0004], `T-06` |
| [CVE-2026-41413][GHSA-fgw5] | Istio | The control plane fetched a tenant-supplied URL without filtering internal addresses | Server-side fetch of tenant URLs is SSRF | [ADR-0004], `T-06` |
| [GHSA-4q5v-c23h-2v6h][GHSA-4q5v] | Envoy Gateway | A lock held across remote I/O let one tenant stall all | No shared lock across I/O, TokenReview included | [ADR-0008], `D-11` |
| [CVE-2026-77531][GHSA-xqhm] | Cilium | Name collisions let one namespace overwrite another's resource | Names include namespace and UID | [ADR-0007], `T-07` |
| [CVE-2023-2816][HCSEC-2023-16] | Consul | One owner's extension config was applied to other owners' proxies | Extension scope follows ownership of the target proxy | [ADR-0010], `T-08` |
| [CVE-2026-145366][GHSA-jjv7] | Istio | A custom SAN parser returned identities the standard library did not see | Use standard-library URI SANs; require exactly one | [ADR-0006], `S-10` |
| [CVE-2026-33186][GHSA-p77j] | grpc-go | A non-canonical `:path` did not match path-based deny rules | Allow-lists, not deny-lists, for methods | [ADR-0008], `E-05` |
| [GHSA-xr7q-jx4m-x55m][GHSA-xr7q] | grpc-go | Logging a context printed all metadata, tokens included | Never log a request context or metadata map | [ADR-0009], `I-06` |

\* The security notes list these two rows as opened at the primary advisory. The Istio notes add that the same two identifiers returned 404 from the GitHub global advisory API, and that their details rest on the istio.io bulletin and release notes ([Istio notes][istio] section 9, gaps).

The eight lessons, as the notes summarise them ([security notes][sec] section 7):

1. Authenticate every RPC variant.
2. Never authorize on client-supplied identity.
3. Recover panics.
4. Bound every read.
5. Fail closed when a dependency or claim is missing.
6. Keep debug and admin surfaces off the proxy-facing listener.
7. Treat tenant-supplied URLs as hostile.
8. Require owner consent for cross-namespace references.

**go-control-plane has no advisories, and that is not assurance.** Its repository advisory list and the Go vulnerability database were both empty on 2026-12-08. The notes read this as a matter of scope: the library has no authentication, limits or validation, so those gaps are treated as the integrator's responsibility ([go-control-plane notes][gcp] section 6).

**Recap:** Most relevant advisories are authorization or input-handling defects in code written around go-control-plane or grpc-go, which is exactly the code this library takes over.

## 8/11 — Limits: fourteen risks stay with the consumer or the platform, whatever the library does

1. **The proxy trusts the server.** Whoever controls the server or its content controls every proxy that is attached, including code execution for Wasm and dynamic modules (`envoy@b45fd5c: docs/root/intro/arch_overview/security/threat_model.rst:90-91,150`).
2. **Token replay in the default mode.** A server that accepts the default pod token holds a credential that the Kubernetes API server also accepts ([ADR-0006]).
3. **The proxy side of confidentiality.** Extension configs appear unredacted in `/config_dump`, and a compromised proxy holds its token, its stream and every payload it was authorized for ([security notes][sec] sections 1 and 4).
4. **Delivered configuration cannot be erased.** After revocation the server stops delivery; the proxy keeps enforcing what it holds, and state-of-the-world ECDS cannot remove a resource ([ADR-0002], [ADR-0007]).
5. **Shared identities.** Workloads that share a ServiceAccount share its access, and pod-create permission in a gateway namespace equals read access (`CKO@b008a6c: internal/xds/authorize.go:288-294`).
6. **The truth of the authorization data.** The library fails closed on stale data, but it cannot detect a wrong mapping or guarantee revocation during a watch partition (`CKO@b008a6c: design/002-ecds-rule-distribution.md:90`).
7. **Attachment objects.** Who may write them, and whether cross-namespace attachment needs consent, is platform RBAC and consumer policy. On Istio the object is an alpha API ([ADR-0010]).
8. **Payload content.** Secrets, fetch URLs, digest pinning, egress policy and whether a config is safe for the proxy's Envoy version are all outside a payload-neutral library ([ADR-0004]).
9. **The proxy's failure policy.** Fail open or fail closed when no config is available is a product choice in the attachment ([ADR-0010]).
10. **Cross-replica consistency.** The library can require a content-derived version; it cannot make two replicas render the same bytes ([ADR-0004]).
11. **CA custody and rotation schedule.** The CA is inlined into proxy configuration that the server does not own (`CKO@b008a6c: design/002-ecds-rule-distribution.md:106`).
12. **The network.** NetworkPolicy and CNI support are outside the process, and a policy does not stop a tenant inside an allowed namespace ([security notes][sec] section 8).
13. **Hard multi-tenancy.** Per-identity limits reduce noisy neighbours, but the API server and the kubelet stay shared, and quotas "cannot protect against all kinds of resource sharing" ([Kubernetes multi-tenancy][k8s-mt]).
14. **The consumer's own process.** Consumer code runs with the library's privileges, adds its own RBAC, and may add debug endpoints or log secrets ([ADR-0003], [ADR-0009]).

**Recap:** The library removes the mistakes that recur in serving-plane code; it does not change what Envoy, Kubernetes or the consumer's own design make possible.

## 9/11 — Process: the library needs its own security policy, stated version floors and a fail-closed default for every control

### Reporting and release discipline

- **Private reporting.** The repository needs a `SECURITY.md` with a private channel from the first release, because a library flaw is a flaw in every consumer ([ADR-0001]). The channel depends on where the repository lives, which is an open decision.
- **Upstream findings.** go-control-plane has no repository `SECURITY.md`, and whether an organisation-level policy applies is UNVERIFIED ([go-control-plane notes][gcp] section 6). If the library's work finds a flaw upstream, then the report goes to that project privately and is not written into this repository first.
- **No unverified claims about others.** An observation about another project that is not confirmed in a primary source stays out of the library's documents until it is verified and reported ([security notes][sec] section 2, gaps).

### Advisory tracking and minimum versions

| Dependency | Minimum in the notes | Reason | Where to track |
| --- | --- | --- | --- |
| Go toolchain | 1.26.9 or 1.27.2 | HTTP/2 fixes [GO-2026-6603], [GO-2026-6612], [GO-2026-6617] | Go vulnerability database |
| `golang.org/x/net` | 0.60.0 | The same three fixes; earlier floors 0.51.0 ([GO-2026-4559]) and 0.23.0 ([GO-2024-2687]) | Go vulnerability database |
| grpc-go | 1.84.0, or patched 1.82.2 or 1.83.2 | [CVE-2026-84445][GHSA-2v4p]; also 1.82.1 ([GHSA-hrxh-6v49-42gf][GHSA-hrxh]) and 1.79.3 ([CVE-2026-33186][GHSA-p77j]) | grpc-go repository advisories; CERT/CC notes for HTTP/2 |
| go-control-plane | None given | No advisories exist; `v0.15.0` is the latest release and the one CKO builds on | Repository advisories (empty on 2026-12-08) |

References: [security notes][sec] section 6 and section 10, list 2; [go-control-plane notes][gcp] section 6; [ADR-0008].

**The floors are behind current releases.** On 2026-12-08 the supported Go releases were 1.27.5 and 1.26.12, the latest `x/net` was 0.63.0 and the latest grpc-go was 1.85.0, which contains every fix in the notes' table ([security notes][sec], header and section 6).

**One floor needs a check.** The notes give 1.83.1 as the only fixed version for [CVE-2026-84304][GHSA-vp52], and they also allow 1.82.2 as a floor. Whether 1.82.2 contains that fix is not stated (section 10, item 12).

**The HTTP/2 stack decides the advisory stream.** CKO serves gRPC through `golang.org/x/net/http2.Server` and `grpc.Server.ServeHTTP`, not through grpc-go's own transport, so different advisories apply to each path (`CKO@b008a6c: internal/xds/listener.go:180-196,421`). The library should pick one and document which advisories to track ([security notes][sec] section 6, inferences).

**go-control-plane upgrades are internal.** The minimum supported go-control-plane version is recorded in the release notes ([ADR-0003]).

### Testing as a security control

- **Fuzzing of request handling.** Request parsing gets fuzz tests, because most in-scope Istio bulletins include a crash reachable by a low-privilege or unauthenticated party ([ADR-0011]; [Istio notes][istio] section 9, inferences).
- **Conformance suite.** CKO's admission and request tests are published and parameterised by the consumer's authorization decision, so each consumer can prove its own inputs ([ADR-0011]).
- **Real-Envoy matrix.** The latest release, `main`, and each supported proxy build run in CI, because Envoy's behaviour differs between versions ([ADR-0011]).

### Insecure options

- **Explicitly named.** An insecure mode exists only as a separate, explicitly named option, never as the zero value of an ordinary setting ([ADR-0008]; [security notes][sec] section 9, inferences).
- **Warns at startup.** Each insecure option logs a warning when the server starts ([ADR-0006], [ADR-0008]).
- **Replay class is logged.** At startup the library logs which replay class the configured audience has ([ADR-0006]).

### Fail-closed default for each control

| Control | Failure | Behaviour |
| --- | --- | --- |
| TLS material | Certificate or CA missing | No handshake succeeds; the server is not ready |
| Transport security | Bearer-token mode without TLS | Refuse to serve, unless an explicitly named insecure option is set |
| Supplied `*tls.Config` | Floor below TLS 1.2 | Rejected at validation |
| Method | Any method other than the registered stream | Refused before any token review |
| Authentication | TokenReview call fails for a new stream | `Unavailable`; no cache entry |
| Authentication | TokenReview rejects the token | `Unauthenticated`; charged to the failure budget |
| Audience | Configured audience absent from `status.audiences` | Reject |
| Identity claims | Not a ServiceAccount, or a binding claim is missing | Reject; never a panic and never a skip |
| Revalidation | Two consecutive rejections | Close the stream; drop the cache entry |
| Revalidation | TokenReview transport error | **Exception:** the stream stays open, bounded by its maximum lifetime |
| Request validation | Other type URL, wildcard, empty or malformed name, oversized string | Refuse with a fixed message |
| Authorization | Decision errors, or data older than the stated staleness | Deny |
| Authorization | Consumer signals a change | Close affected streams at once |
| Content | No resource for the key | Hold the stream; send nothing |
| Rejection (NACK) | Proxy rejects a response | No response; park, back off, then reset with `Unavailable` |
| Limits | Any limit exceeded | `ResourceExhausted` |
| Limit configuration | Inconsistent combination at startup | Refuse to start |
| Handler or callback | Panic | Close that stream only; count the event |
| Attachment fragment | No CA available | Do not produce a fragment |

References: [security notes][sec] section 9 (fail-closed findings and inferences); [CKO notes][cko] sections 5 and 10; [ADR-0005], [ADR-0006], [ADR-0007], [ADR-0008], [ADR-0010].

**The one exception is deliberate.** The API server reports its own authenticator failures in the same shape as a rejected token, and closing every stream on an API-server error would reconnect all proxies into a recovering API server (`CKO@b008a6c: internal/xds/auth.go:48-51,568-579`).

**Recap:** The process is a private reporting channel, version floors with a named tracking source, fuzzing and a real-Envoy matrix, visible insecure options, and one documented fail-open exception.

## 10/11 — Open questions: twenty-six items to test or decide before the related default is fixed

Each row is an item that the notes mark UNVERIFIED, or a gap that affects a security decision. The first column of results says what to do if the test confirms the claim; the second says what to do otherwise.

| # | Open item | What to test | If confirmed, then | If not, then |
| --- | --- | --- | --- | --- |
| 1 | Envoy treats `PermissionDenied` as terminal for a subscription (CKO claim, UNVERIFIED). Envoy arms its retry timer on any remote close (`envoy@b45fd5c: source/extensions/config_subscription/grpc/grpc_stream.h:112-123`) | Close a stream with each status against real Envoy, on both gRPC client types | Keep `Unavailable` for authorization misses and reserve `PermissionDenied` for real revocation | Choose one denial status for all cases and re-check `I-03` |
| 2 | Envoy acknowledges a resent, previously rejected config without building it (code reading and issue #48760; not run) | Resend a rejected config on 1.40.2 and `main` | Keep the retry tag of [ADR-0005] | Simplify the retry and revisit `T-04` |
| 3 | A remote Wasm module or dynamic module through ECDS rejects the first push on a cache miss (UNVERIFIED by test) | Push a remote-code config to a proxy with a cold cache | Document that such payloads need a tag carrier | Remove the note from [ADR-0005] |
| 4 | A payload-neutral tag carrier exists for arbitrary filter types (UNVERIFIED; proven for Wasm only) | Try one inert field per filter type against real Envoy | Offer it as a library default | Keep it a consumer input; report-only without it |
| 5 | An Istio-managed proxy can present its workload certificate to a third-party server without bootstrap changes (UNVERIFIED end to end) | Attach with `envoy_grpc` and the workload certificate on Istio | Plan the mutual-TLS authenticator for Istio | Treat mutual TLS as usable only where the consumer owns the bootstrap |
| 6 | An `istio-ca` token received by the server would be accepted by istiod's CA and xDS (inference, not tested) | Confirm from Istio documentation or with its maintainers what that audience authorizes | Name the mesh-token mode as a distinct replay class and do not recommend it | Record the result in [ADR-0006] |
| 7 | OpenShift's proxy build includes `google_grpc` and `file_based_metadata` (UNVERIFIED) | Inspect the proxy build or run the attachment | Declare the token path supported there | Document it as unsupported until another credential path exists |
| 8 | Released Istio proxy binaries link the Google gRPC client (not confirmed from a binary, UNVERIFIED) | Run the attachment on each supported Istio release | Keep `istio/proxy` in the matrix as supported | Record the affected versions |
| 9 | The OpenShift default TLS profile (commonly Intermediate, UNVERIFIED) and the FIPS-approved parameter list for Go (not on the fetched page) | Read the platform documentation and test the `*tls.Config` hook under both | Keep TLS 1.3 default with a validated TLS 1.2 floor | Adjust the floor validation for the platform |
| 10 | grpc-go's status for MadeYouReset (CVE-2025-8671) and the CONTINUATION flood (CVE-2023-45288): no primary statement found | Re-check grpc-go advisories and the CERT/CC notes | Keep the stated minimum versions | Raise the minimum or add a listener-level guard |
| 11 | grpc-go fixed versions for the 2019 flood CVEs, including the settings flood, are UNVERIFIED | Look them up in the grpc-go release history | Record them with the floors | Rely on the listener's own frame limits and note the gap |
| 12 | Whether grpc-go 1.82.2 contains the fix for [CVE-2026-84304][GHSA-vp52], listed as fixed in 1.83.1 | Check the advisory's patched versions | Keep 1.82.2 as an allowed floor | Allow only 1.83.2 or 1.84.0 and later |
| 13 | grpc-go's control-frame limit default: release notes say 100, the `v1.85.0` source says 10000 | Read the source at the pinned version | Set the limit explicitly either way | Set the limit explicitly either way |
| 14 | Which HTTP/2 stack serves the listener: `x/net/http2` through `ServeHTTP`, or grpc-go's transport ([ADR-0008] now proposes the first) | Confirm the proposal, then list the advisories for that path | Track `x/net` and Go advisories first | Track grpc-go transport advisories first |
| 15 | Defaults for header list size and keepalive enforcement are not measured against Envoy; Envoy's xDS client keepalive was not looked up | Measure a real first request and Envoy's ping interval | Fix the defaults and record the Envoy version | Keep them configurable with a conservative value |
| 16 | Response timing as a resource-existence oracle was not examined | Compare timing for unknown and unauthorized names | Accept and document | Equalise the two paths before claiming `I-03` closed |
| 17 | Revocation under a watch partition is unproven | Interrupt the consumer's watch and revoke | Claim the guarantee in documentation | State the staleness bound as the only guarantee |
| 18 | Whether a proxy's rejection text carries payload fragments (UNVERIFIED) | Inspect `error_detail` for rejected configs on real Envoy | Never log or forward it beyond a bounded, flagged field | Keep truncation only |
| 19 | No measurement of TokenReview latency or API-server cost per call | Measure under load in a test cluster | Size review permits and the failure budget from the result | Keep CKO's values and mark them unmeasured |
| 20 | No public number for memory per idle stream in grpc-go | Measure with the chosen transport | Derive the default stream cap | Keep CKO's 512 and mark it unmeasured |
| 21 | go-control-plane sends an empty response when the snapshot lacks the requested name, and with Envoy's unified mux this becomes a rejection loop (inferred from code reading, not reproduced; not applicable to the legacy mux) | Reproduce in a unit test, then against Envoy with each mux | Keep the "never empty" guard as a tested requirement | Record the real behaviour and keep the guard |
| 22 | How queued updates per stream are bounded: the two CKO limit fields the notes cite are never read | Read the delivery path and add a test | Document the structural bound | Add an explicit bound |
| 23 | With `google_grpc`, Envoy's reconnect backoff and receive-size default are UNVERIFIED | Observe reconnect timing and a large response | Size reconnect handling from Envoy's 500 ms to 30 s backoff | Size it from the measured behaviour |
| 24 | Attachment through Envoy Gateway, Kuma and Cilium is UNVERIFIED end to end; Envoy's unified mux is not in CKO's client model | Run one end-to-end test per claimed control plane and on `main` | Add the build to the matrix | Do not claim support |
| 25 | Delta xDS and ADS were not analysed for threats (SDS is covered by the addendum); Wasm signature verification beyond a digest was not researched | Write a threat review before adding any of them | Extend this document first | Keep them out of scope |
| 26 | CKO's tests were read, not run; their pass status is UNVERIFIED | Run them at CKO's current head | Start extraction from a green baseline | Fix the baseline in CKO first |

Three smaller gaps do not change a default but should be closed before a compliance claim: the exact rules of the `system:auth-delegator` ClusterRole were not opened, no source was found on audit-log retention or tamper resistance, and NIST SP 800-204A was located but not read, with no OWASP document consulted ([security notes][sec] sections 8 and 9, gaps).

**Recap:** Nothing in the research was executed, so each default that rests on an UNVERIFIED claim needs its test before the first release.

## 11/11 — Conflicts with the decision records: six contradictions, four places where the ADRs ask more than the extracted code does, and five note-internal inconsistencies

This document follows the ADRs in every case below. Nothing here was resolved silently.

### Notes that contradict an ADR

| # | The notes say | The ADR says | Effect here |
| --- | --- | --- | --- |
| C-1 | Reject wildcard and empty-name subscriptions "unless explicitly enabled per type" ([security notes][sec] section 10, list 2) | Wildcard and empty-name subscriptions are refused, with no opt-in ([ADR-0007]) | `I-02` has no opt-in |
| C-2 | The library can offer a validator for the `RemoteDataSource` shape ([security notes][sec] sections 5 and 10) | The library does not read or validate the payload ([ADR-0004]) | `T-06` is owned by the consumer alone |
| C-3 | A library "should make NACK policy configurable and not hard-code one answer" ([prior-art notes][prior], second question) | One algorithm; only base delay and cap are configuration; a pluggable policy was rejected ([ADR-0005]) | `D-08` describes the fixed algorithm |
| C-4 | Mutual TLS with the Istio workload certificate "avoids both the replay and the pod-template change", through `envoy_grpc` and an added cluster ([security notes][sec] section 2; [use-case notes][use] section 1) | With `envoy_grpc` the cluster must be static in the bootstrap, so a third party beside Istio cannot add one ([ADR-0006]; [Envoy notes][envoy] section 2) | Section 6a lists mutual TLS as UNVERIFIED beside Istio |
| C-5 | A minimal read-only debug subset, on a separate loopback or authenticated listener, with CSDS message shapes for status ([Istio notes][istio] section 8) | No debug surface at all in the library ([ADR-0009]) | `I-09` allows none |
| C-6 | For unauthorized names, "omit rather than fail", as Istio's SDS does ([Istio notes][istio] section 5) | Never send an empty response; unknown and unauthorized get the same status ([ADR-0005], [ADR-0007]) | `I-03` and `T-02` refuse instead of omitting |

### Controls in the notes that no ADR adopts

- **SDS as the place for secrets.** The notes list SDS serving as a control the library should offer, and [ADR-0009] tells consumers that secrets belong in SDS-typed resources. [ADR-0002] first deferred SDS; it was revised on 2026-12-08 and the library now serves it, so this point is settled (`I-05`, and the addendum).
- **Offline JWT validation as an opt-in**, and a **Unix-domain-socket listener mode** with an enforced file mode. Both are in the notes' "should offer" list ([security notes][sec] section 10, list 2) and in no ADR.
- **A metric for each insecure option.** The notes ask for a startup warning and a metric ([security notes][sec] section 9, inferences). [ADR-0008] decides the warning only (`S-11`).
- **A per-namespace stream cap.** CKO has one (`CKO@b008a6c: internal/xds/server.go:344-367`). [ADR-0008] names limits per source, per identity and globally (`D-09`).

### Places where an ADR requires more than the code being extracted does today

| # | The ADR requires | CKO today |
| --- | --- | --- |
| G-1 | The authentication cache is bounded ([ADR-0006]) | The cache has no entry cap; it is bounded by TTL and by storing accepted tokens only ([CKO notes][cko] section 5, inferences) |
| G-2 | The serving certificate and the CA reload without restart ([ADR-0008]) | The first valid CA read is cached: "Rotation still needs a restart" (`CKO@b008a6c: internal/xds/ca.go:28-31`) |
| G-3 | The audience is mandatory configuration with no silent default ([ADR-0006]) | An empty audience means the API-server default (`CKO@b008a6c: internal/xds/auth.go:292-297`) |
| G-4 | Every transport limit is set explicitly at the layer where it applies ([ADR-0008]) | CKO serves through `x/net/http2` and `ServeHTTP`, where grpc-go keepalive and stream options do not apply ([security notes][sec] section 6). [ADR-0008] was revised after this model was drafted and now keeps that transport, which settles item 14 of section 10; some HTTP/2 limits in CKO are still unnamed constants |

If extraction is a mechanical move first ([ADR-0001]), then these four are the first behaviour changes the library must make after it.

### Inconsistencies inside the notes

- **Citation anchors for CKO.** The security notes cite two audit files as if they were part of the CKO commit. The CKO notes state that both are untracked, git-ignored local files about a deleted component. This document does not cite them.
- **Peer-visible error text of one third-party server.** The security notes and the Istio notes describe it differently. This document relies on neither for `I-08`.
- **The port affected by CVE-2022-24726.** The security notes group it with an xDS-port crash; the Istio notes place it on a webhook port. This document cites only CVE-2022-23635 for `D-02`.
- **Queued updates per stream.** The security notes cite two CKO limit fields that the CKO notes show are never read (section 10, item 22).
- **Envoy and an empty response.** The go-control-plane notes describe a rejection loop without naming the mux. The Envoy notes, section 1, are the authority: the legacy mux ignores and ACKs the response, and only the unified mux rejects it (`T-02`).

**Recap:** Where the notes and the decision records disagree, the decision records govern this document, and each disagreement is listed so that the ADR owner can confirm or revise it.

## Addendum — Secrets (SDS): ten more threats, added on 2026-12-08 when ADR-0002 was revised

SDS moved into scope as a second resource kind, on the roadmap ([ADR-0002], [ADR-0013](adr/0013-secrets-as-second-kind.md)). Every threat in section 5 applies to both kinds. The threats below exist only because the server now holds and delivers secret material.

The Envoy and Istio source references here were read on upstream `main` for the ADR revision; they are not in the research notes.

| ID | Threat | Mitigation | Owner | Evidence |
| --- | --- | --- | --- | --- |
| `S-12` | The secret kind is served on a listener without TLS or authentication. | Insecure options are refused when the secret kind is enabled. | Library MUST | [GHSA-qxh6-6qr5-cmv3][GHSA-qxh6] |
| `S-13` | A compromised server yields key material and, with the default pod token, replayable tokens as well. | Dedicated audience or mutual TLS; least privilege for the server pod. | Consumer | [ADR-0006] |
| `T-10` | Secret names collide across tenants, so one tenant's secret replaces another's. | The consumer scopes names; the library never merges content keys. | Consumer | [GHSA-xqhm-7xhv-6ppj][GHSA-xqhm] |
| `I-11` | A shared cache or a lookup before the authorization check discloses another identity's secret. | Authorization completes before any lookup; no cached content is shared between identities. | Library MUST | [CVE-2021-34824][ISTIO-2021-007] |
| `I-12` | Secret material appears in server logs, events, metric labels or error text. | Payloads are never observable; events carry identity, name and opaque version only. | Library MUST | [security notes][sec] sections 4 and 9 |
| `I-13` | Secret material is read from server memory, a heap dump or a core dump. | One copy in memory, nothing on disk. | Library MUST, then consumer | [ADR-0013](adr/0013-secrets-as-second-kind.md) |
| `I-14` | A proxy keeps a secret after it was withdrawn or the proxy lost its authorization. | Distribution stops and streams close; the secret is rotated at its source. | Consumer | [ADR-0007] |
| `E-08` | A right to read a filter configuration is used to read a secret. | The authorization question includes the resource kind. | Library MUST | [ADR-0007] |
| `D-14` | The server is unreachable while a gateway starts, so a listener that takes its certificate from it never becomes active. | Replicas and readiness; a consumer may keep certificates on the host control plane instead. | Consumer | `envoy@b45fd5c1: docs/root/configuration/security/secret.rst:12-14` |
| `D-15` | A rotated secret is rejected, the proxy keeps the old one, and the old certificate expires. | The rejection is surfaced to the consumer at once; the library never resends rejected content. | Library MUST, then consumer | `envoy@b45fd5c1a6: source/common/secret/sds_api.cc:121-126,163-166`; Envoy issue [#48860](https://github.com/envoyproxy/envoy/issues/48860) |

**Residual risks that stay after mitigation:**

- `I-13`: Go cannot guarantee that memory holding a secret is wiped, so a memory disclosure in the server process exposes every secret it serves.
- `I-14`: the server cannot make a proxy forget. Workloads that share a ServiceAccount also share its secrets.
- `S-13`: the first authenticator sends a bearer token over server-authenticated TLS. Envoy's own SDS documentation names a Unix socket, or TLS with mutual TLS or AWS SigV4 (`envoy@b45fd5c1: docs/root/configuration/security/secret.rst:16-21,34`), so this is weaker than what Envoy recommends for secrets.
- `D-14`: adopting SDS for gateway certificates puts this server on the gateway's startup path.

**What remains unanalysed:** delta xDS and ADS, which stay out of scope. For SDS, four items are unverified and listed as experiments 11 to 14 in the [index](README.md).

**Recap:** Serving secrets adds no new attack surface on the wire, because the stream shape is the same, but it raises the value of the server and adds four risks the library cannot remove.

**Key takeaways:**

- The design adversary is a tenant workload with a valid token, so identity comes only from the verified credential and every request is authorized by a mandatory consumer decision.
- The sharpest accepted risk is token replay: in the default mode the server holds credentials that the Kubernetes API server also accepts, and only a dedicated audience or mutual TLS removes that.
- Availability rests on ordered layers from connection accept to response send, with panic recovery around all of them and explicit limits instead of grpc-go's defaults.
- The library cannot protect the proxy side: payloads are readable in `/config_dump`, delivered configuration cannot be erased, and attachment objects decide which server a proxy trusts.
- Twenty-six open items and six conflicts with the decision records need a test or a decision before the first release.

[ADR-0001]: adr/0001-extract-a-new-library-from-cko.md
[ADR-0002]: adr/0002-scope-ecds-and-sds.md
[ADR-0003]: adr/0003-hide-go-control-plane.md
[ADR-0004]: adr/0004-consumer-contract.md
[ADR-0005]: adr/0005-nack-aware-delivery.md
[ADR-0006]: adr/0006-pluggable-authentication.md
[ADR-0007]: adr/0007-mandatory-authorization.md
[ADR-0008]: adr/0008-library-owns-listener-and-hardening.md
[ADR-0009]: adr/0009-observability-without-leaks.md
[ADR-0010]: adr/0010-attachment-fragments.md
[ADR-0011]: adr/0011-test-kit-and-envoy-matrix.md
[ADR-0012]: adr/0012-kubernetes-is-optional.md

[sec]: <research_notes/Common ECDS server library/security_threat_model_inputs.md>
[cko]: <research_notes/Common ECDS server library/cko_serving_plane.md>
[istio]: <research_notes/Common ECDS server library/istio_xds_practices.md>
[envoy]: <research_notes/Common ECDS server library/envoy_xds_ecds_mechanics.md>
[gcp]: <research_notes/Common ECDS server library/go_control_plane_capabilities_gaps.md>
[use]: <research_notes/Common ECDS server library/use_cases_and_attachment.md>
[prior]: <research_notes/Common ECDS server library/prior_art_survey.md>

[k8s-mt]: https://kubernetes.io/docs/concepts/security/multi-tenancy/
[k8s-sa]: https://kubernetes.io/docs/concepts/security/service-accounts/
[k8s-sa-admin]: https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/
[k8s-sa-cfg]: https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/
[k8s-pv]: https://kubernetes.io/docs/concepts/storage/projected-volumes/
[k8s-tr]: https://kubernetes.io/docs/reference/kubernetes-api/authentication-resources/token-review-v1/
[xds-proto]: https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol
[envoy-ext]: https://www.envoyproxy.io/docs/envoy/latest/configuration/overview/extension
[envoy-48760]: https://github.com/envoyproxy/envoy/issues/48760
[istio-sm]: https://istio.io/latest/docs/ops/deployment/security-model/
[kuma-dp]: https://kuma.io/docs/latest/production/secure-deployment/dp-auth/
[gwapi-rg]: https://github.com/kubernetes-sigs/gateway-api/blob/main/apis/v1beta1/referencegrant_types.go
[gcp-46]: https://github.com/envoyproxy/go-control-plane/issues/46
[gcp-505]: https://github.com/envoyproxy/go-control-plane/issues/505
[gcp-962]: https://github.com/envoyproxy/go-control-plane/issues/962

[GHSA-22xc]: https://github.com/envoyproxy/gateway/security/advisories/GHSA-22xc-xg2r-9j7v
[GHSA-2fvr]: https://github.com/envoyproxy/gateway/security/advisories/GHSA-2fvr-33wm-m245
[GHSA-j777]: https://github.com/envoyproxy/gateway/security/advisories/GHSA-j777-63hf-hx76
[GHSA-gmx8]: https://github.com/envoyproxy/gateway/security/advisories/GHSA-gmx8-fhfh-mgjx
[GHSA-fcrp]: https://github.com/envoyproxy/gateway/security/advisories/GHSA-fcrp-7gc2-93g7
[GHSA-cxpq]: https://github.com/envoyproxy/gateway/security/advisories/GHSA-cxpq-8v7q-cg56
[GHSA-vp65]: https://github.com/envoyproxy/gateway/security/advisories/GHSA-vp65-6644-qpqj
[GHSA-4q5v]: https://github.com/envoyproxy/gateway/security/advisories/GHSA-4q5v-c23h-2v6h
[GHSA-mf24]: https://github.com/envoyproxy/gateway/security/advisories/GHSA-mf24-chxh-hmvj
[GHSA-4766]: https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-4766-x535-jw3r
[GHSA-qxh6]: https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3
[GHSA-36fr]: https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-36fr-64g3-wqx4
[GHSA-r567]: https://github.com/istio/istio/security/advisories/GHSA-r567-vfff-9c27
[GHSA-635j]: https://github.com/istio/istio/security/advisories/GHSA-635j-qv98-9275
[GHSA-gf6w]: https://github.com/istio/istio/security/advisories/GHSA-gf6w-6mxv-5fj4
[GHSA-974c]: https://github.com/istio/istio/security/advisories/GHSA-974c-2wxh-g4ww
[GHSA-jjv7]: https://github.com/istio/istio/security/advisories/GHSA-jjv7-h974-mjch
[GHSA-v75c]: https://github.com/istio/istio/security/advisories/GHSA-v75c-crr9-733c
[GHSA-7vw6]: https://github.com/istio/istio/security/advisories/GHSA-7vw6-2xxx-fch6
[GHSA-fgw5]: https://github.com/istio/istio/security/advisories/GHSA-fgw5-hp8f-xfhc
[GHSA-856q]: https://github.com/istio/istio/security/advisories/GHSA-856q-xv3c-7f2f
[GHSA-6c6p]: https://github.com/istio/istio/security/advisories/GHSA-6c6p-h79f-g6p4
[ISTIO-2021-007]: https://istio.io/latest/news/security/istio-security-2021-007/
[GHSA-5mxq]: https://github.com/kumahq/kuma/security/advisories/GHSA-5mxq-7xq4-3vx8
[GHSA-744g]: https://github.com/kumahq/kuma/security/advisories/GHSA-744g-c785-x65q
[GHSA-wvmp]: https://github.com/kumahq/kuma/security/advisories/GHSA-wvmp-6r4v-j6cv
[GHSA-r9pv]: https://github.com/kumahq/kuma/security/advisories/GHSA-r9pv-x3pm-4r2w
[GHSA-3vcp]: https://github.com/kumahq/kuma/security/advisories/GHSA-3vcp-chfh-f6r2
[GHSA-xqhm]: https://github.com/cilium/cilium/security/advisories/GHSA-xqhm-7xhv-6ppj
[GHSA-33qq]: https://github.com/cilium/cilium/security/advisories/GHSA-33qq-jq9c-6gcc
[GHSA-3fcv]: https://github.com/cilium/cilium/security/advisories/GHSA-3fcv-jvfp-m4q9
[GHSA-vwf8]: https://github.com/cilium/cilium/security/advisories/GHSA-vwf8-q6fw-4wcm
[GHSA-pg5p]: https://github.com/cilium/cilium/security/advisories/GHSA-pg5p-wwp8-97g8
[GHSA-5ph6]: https://github.com/projectcontour/contour/security/advisories/GHSA-5ph6-qq5x-7jwc
[GHSA-h746]: https://github.com/spiffe/spire/security/advisories/GHSA-h746-rm5q-8mgq
[HCSEC-2021-24]: https://discuss.hashicorp.com/t/hcsec-2021-24-consul-missing-authorization-check-on-txn-apply-endpoint/29026
[HCSEC-2023-16]: https://discuss.hashicorp.com/t/hcsec-2023-16-consul-envoy-extension-downstream-proxy-configuration-by-upstream-service-owner/54525
[GHSA-2v4p]: https://github.com/grpc/grpc-go/security/advisories/GHSA-2v4p-qf9q-27wj
[GHSA-p77j]: https://github.com/grpc/grpc-go/security/advisories/GHSA-p77j-4mvh-x3m3
[GHSA-hrxh]: https://github.com/grpc/grpc-go/security/advisories/GHSA-hrxh-6v49-42gf
[GHSA-vp52]: https://github.com/grpc/grpc-go/security/advisories/GHSA-vp52-pcj8-j9qc
[GHSA-m425]: https://github.com/grpc/grpc-go/security/advisories/GHSA-m425-mq94-257g
[GHSA-xr7q]: https://github.com/grpc/grpc-go/security/advisories/GHSA-xr7q-jx4m-x55m
[GO-2023-2102]: https://pkg.go.dev/vuln/GO-2023-2102
[GO-2024-2687]: https://pkg.go.dev/vuln/GO-2024-2687
[GO-2026-4559]: https://pkg.go.dev/vuln/GO-2026-4559
[GO-2026-6603]: https://pkg.go.dev/vuln/GO-2026-6603
[GO-2026-6612]: https://pkg.go.dev/vuln/GO-2026-6612
[GO-2026-6617]: https://pkg.go.dev/vuln/GO-2026-6617
[VU-421644]: https://kb.cert.org/vuls/id/421644
[VU-767506]: https://kb.cert.org/vuls/id/767506
