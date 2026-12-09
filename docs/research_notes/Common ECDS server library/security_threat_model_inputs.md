# Security threat-model inputs for a third-party xDS (ECDS/SDS) server library

Research date: 2026-12-08. Scope: defensive design input only. No implementation or exploit detail.

Source conventions used in every citation below:

- Upstream code is cited as `project@shortsha: path:line` from read-only clones taken 2026-12-08 under `/home/rpchevuz/codes/work/waf/ecds-server/.research-scratch/upstream/`: `istio@a68857f` (istio/istio master, latest release 1.32.1), `kgateway@bb9b486` (main, latest release v2.5.2), `envoy-gateway@4b0f61c` (main, latest release v1.10.0), `cilium@282a118` (main, latest release v1.20.5), `kuma@6d104cc` (master), `envoy@b45fd5c` (main, 1.41.0-dev), `go-control-plane@bb8feea` (main, latest release v0.15.0).
- `CKO@b008a6c` = `/home/rpchevuz/codes/work/waf/coraza-kubernetes-operator` (local HEAD observed 2026-12-08; the existing implementation of such a server).
- `grpc-go v1.85.0` = `/home/rpchevuz/go/pkg/mod/google.golang.org/grpc@v1.85.0`. This is the latest grpc-go release (v1.85.0, published 2026-10-27, checked with `gh api repos/grpc/grpc-go/releases/latest`), so the module-cache copy matches upstream latest.
- `apiserver v0.37.2` = `/home/rpchevuz/go/pkg/mod/k8s.io/apiserver@v0.37.2`.
- Go toolchain supported releases on 2026-12-08: go1.27.5 and go1.26.12 (https://go.dev/dl/?mode=json). Latest `golang.org/x/net`: v0.63.0 (https://proxy.golang.org/golang.org/x/net/@latest). grpc-go v1.85.0 requires `golang.org/x/net v0.60.0` (`grpc-go v1.85.0: go.mod:21`).
- Advisories were opened through the GitHub repository-advisory API (`gh api /repos/OWNER/REPO/security-advisories/GHSA-…`); the public URL is `https://github.com/OWNER/REPO/security/advisories/GHSA-…`. Go vulnerability records were opened through OSV (`https://api.osv.dev/v1/vulns/GO-…`, same data as `https://pkg.go.dev/vuln/GO-…`).
- UNVERIFIED marks anything not confirmed in a primary source.

## 1. Actors and assets

### Takeaway
The library sits inside Envoy's trusted computing base (Envoy treats its management server as trusted) while being reachable, by default, from every pod in a shared cluster; so the realistic attacker is a tenant workload holding a valid service-account token, not only an anonymous peer. The assets are the payloads (often carrying secrets), the proxy credentials the server receives, the server's own keys, and the availability of three things: the server, the Kubernetes API server behind TokenReview, and the proxies.

### Cited Findings

Attacker positions (each with evidence that the position is real):

- **A1 Unauthenticated in-cluster network peer.** "By default, all pods in a Kubernetes cluster are allowed to communicate with each other, and all network traffic is unencrypted." — [Kubernetes multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/). Real-world hits from this position: kgateway xDS without authentication (CVE-2025-64323, [GHSA-4766-x535-jw3r](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-4766-x535-jw3r)); Envoy Gateway xDS bypass (CVE-2026-53714, [GHSA-22xc-xg2r-9j7v](https://github.com/envoyproxy/gateway/security/advisories/GHSA-22xc-xg2r-9j7v)); Kuma control-plane crash from one malformed token ([GHSA-5mxq-7xq4-3vx8](https://github.com/kumahq/kuma/security/advisories/GHSA-5mxq-7xq4-3vx8)).
- **A2 Compromised or malicious tenant workload with its own service-account token.** A pod "may have access to its service account token"; if so "a workload compromise can move laterally from a single pod to compromising the entire service account" — [Istio security model](https://istio.io/latest/docs/ops/deployment/security-model/). Istio's own advisory states the bar for a mesh identity is low: "a workload certificate or a service account token with audience `istio-ca`, which any user who can create a pod can obtain" — [GHSA-635j-qv98-9275](https://github.com/istio/istio/security/advisories/GHSA-635j-qv98-9275).
- **A3 Tenant who can create attachment or reference objects** (EnvoyFilter, Engine, EnvoyExtensionPolicy, EnvoyProxy, Pods in the gateway namespace). Examples: namespace admin to cluster-wide Secret reader through a tenant-authored `EnvoyProxy` ([GHSA-gmx8-fhfh-mgjx](https://github.com/envoyproxy/gateway/security/advisories/GHSA-gmx8-fhfh-mgjx)); CKO documents that "a principal allowed to create Pods in the Gateway's namespace can still mimic a managed pod" and therefore "pod-create permission in the namespace must be treated as equivalent to 'may read this Engine's rules'" — `CKO@b008a6c: internal/xds/authorize.go:288-294`.
- **A4 Compromised proxy.** In Istio sidecar mode a compromised application "can tamper with the proxy", including "exfiltration of private key material" — [Istio security model](https://istio.io/latest/docs/ops/deployment/security-model/). A compromised proxy holds a valid token, an open stream, and every payload it was authorized for.
- **A5 Malicious or buggy library consumer** (the embedding operator feeds payloads, authorization mappings and limits). Evidence that embedder mistakes are the common failure: interceptor registered for streams but not unary RPCs (CVE-2026-53714 above); kgateway SDS server whose `ID()` ignored the caller ([GHSA-qxh6-6qr5-cmv3](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3)); `grpc.MaxRecvMsgSize(math.MaxInt32)` in a production control plane (`kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:371`).
- **A6 On-path attacker.** Kuma data plane sent its token over an unverified TLS connection when no CA was configured (CVE-2026-52724, [GHSA-wvmp-6r4v-j6cv](https://github.com/kumahq/kuma/security/advisories/GHSA-wvmp-6r4v-j6cv)); Envoy Gateway's OCI fetcher retried over plaintext HTTP with registry credentials ([GHSA-vp65-6644-qpqj](https://github.com/envoyproxy/gateway/security/advisories/GHSA-vp65-6644-qpqj)). kgateway still ships xDS TLS disabled by default: `XdsTLS bool … default:"false"` — `kgateway@bb9b486: api/settings/settings.go:275-277`, while authentication is by bearer token (`kgateway@bb9b486: pkg/kgateway/setup/authn.go:23,76`).
- **A7 Compromise of the server itself** (relevant because the server receives replayable credentials; see section 2).

Assets:

- **Resource payloads.** Extension configs carry secrets in practice: Istio inserts Wasm image pull secrets into the ECDS response ("Inserts Wasm pull secrets in ECDS response… Before forwarding to Envoy, xds proxy will remove the secret") — `istio@a68857f: pilot/pkg/xds/ecds.go:112-113`; CKO's earlier design put a bearer token in `pluginConfig` (SEC-002, `CKO@b008a6c: SECURITY_AUDIT.md:45-69`); CKO states "The bundled asset is not secret; RuleData is" — `CKO@b008a6c: design/002-ecds-rule-distribution.md:104`.
- **Proxy bearer tokens presented to the server**, the server's TLS private key and CA, and the server's own service-account token (which can create TokenReviews).
- **Server availability; Kubernetes API server availability** (TokenReview amplification, `CKO@b008a6c: SECURITY_AUDIT.md:73-93`); **proxy availability** (Envoy returns HTTP 500 when an ECDS HTTP filter config is missing — [Envoy extension configuration](https://www.envoyproxy.io/docs/envoy/latest/configuration/overview/extension)).
- **Envoy's trust in the server.** "The control plane management server is generally trusted. We do not consider wire-level exploits against the xDS transport protocol to be a concern as a result." — `envoy@b45fd5c: docs/root/intro/arch_overview/security/threat_model.rst:90-91`; for Wasm and Lua "we assume that the dynamically loaded code is trusted" — same file, line 150.

### Inferences
- Because Envoy does not defend against its management server, any party able to impersonate the library-based server to a proxy (A6) or to make it serve attacker-chosen bytes (A3, A5) gains code execution inside the proxy when the extension type is Wasm or a dynamic module. Server authentication to the proxy (TLS with a pinned CA) is therefore as important as proxy authentication to the server.
- A2 is the default adversary for design purposes: every control that only stops unauthenticated peers leaves the multi-tenant problem unsolved.

### Gaps
- No public incident data was found for a third-party (non-mesh-owner) xDS server specifically; all evidence is from mesh/gateway-owned control planes.

## 2. Proxy authentication options, compared with evidence

### Takeaway
Every surveyed Kubernetes control plane that authenticates proxies with service-account tokens validates them with TokenReview, and the ones designed recently use a dedicated audience delivered by a projected volume they inject into the pod template. A third-party server cannot get a dedicated-audience token without touching the pod template, so it must choose between accepting a token that is replayable against another system (the API server, or istiod when the audience is `istio-ca`), or mutual TLS with the mesh workload certificate, or changing the pod template.

### Cited Findings

Kubernetes facts:

- Recommended validation: "The Kubernetes project recommends that you use the TokenReview API, because this method invalidates tokens that are bound to API objects such as Secrets, ServiceAccounts, Pods or Nodes when those objects are deleted… If you use OIDC validation instead, your clients continue to treat the token as valid until the token reaches its expiration timestamp." and "Your application should always define the audience that it accepts, and should check that the token's audiences match the audiences that the application expects." — [Kubernetes service accounts](https://kubernetes.io/docs/concepts/security/service-accounts/).
- The default mounted token: "A token served for a TokenRequest expires either when the pod is deleted or after a defined lifespan (by default, that is 1 hour)… The token is bound to the specific Pod and has the kube-apiserver as its audience." — [Managing service accounts](https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/).
- Audience and lifetime "are _not_ configurable on the default ServiceAccount token"; a different audience needs a `serviceAccountToken` projected volume in the Pod `spec` — [Configure service accounts](https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/). Projected-volume `audience`: "A recipient of the token must identify itself with an identifier specified in the audience of the token, and otherwise should reject the token. This field is optional and it defaults to the identifier of the API server."; `expirationSeconds` "defaults to 1 hour and must be at least 10 minutes" — [Projected volumes](https://kubernetes.io/docs/concepts/storage/projected-volumes/).
- Kubelet rotation: "proactively requests rotation for the token if it is older than 80% of its total time-to-live (TTL), or if the token is older than 24 hours"; "The application is responsible for reloading the token when it rotates." — [Configure service accounts](https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/).
- TokenReview audience semantics: `spec.audiences` — "If no audiences are provided, the audience will default to the audience of the Kubernetes apiserver."; `status.audiences` — "A client of the TokenReview API that sets the spec.audiences field should validate that a compatible audience identifier is returned in the status.audiences field to ensure that the TokenReview server is audience aware." — [TokenReview v1](https://kubernetes.io/docs/reference/kubernetes-api/authentication-resources/token-review-v1/).
- Bound-object checks done by the API server: if the bound object or ServiceAccount is pending deletion, authentication fails 60 seconds after `deletionTimestamp`; "If the referenced object no longer exists (or its `metadata.uid` does not match), the request will not be authenticated." Node info in pod-bound tokens "is **not** verified by the kube-apiserver". TokenReview returns `pod-name`, `pod-uid`, `node-name`, `node-uid` and `credential-id` (JTI) in `user.extra` — [Managing service accounts](https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/).
- Revocation: "There is no specific mechanism to invalidate a token issued via TokenRequest. If you no longer trust a bound service account token for a Pod, you can delete that Pod."; deleting and re-creating the ServiceAccount changes its UID and invalidates all its tokens — same page.
- Offline validation caveat: "Services that verify JWTs in this way **do not verify** the claims embedded in the JWT token to be current and still valid… Clients that require assurance that a token's bound claims are still valid **MUST** use the TokenReview API" — same page.
- Issuer discovery: the API server publishes `/.well-known/openid-configuration` and `/openid/v1/jwks`; the default `system:service-account-issuer-discovery` ClusterRole is bound to `system:serviceaccounts`; the documents are "OIDC compatible, but not strictly OIDC compliant" — [Configure service accounts](https://kubernetes.io/docs/tasks/configure-pod-container/configure-service-account/).

What each project does (current upstream):

| Project | Transport | Proxy credential | Validation | Audience | Reference |
|---|---|---|---|---|---|
| Istio (istiod 15012) | TLS, `ClientAuth: tls.VerifyClientCertIfGiven`, min TLS 1.2 by default | Projected token `istio-token`, 43200 s, or workload client cert | TokenReview (`ValidateK8sJwt`), no result cache, `context.TODO()`; or cert identities from verified chain | `istio-ca` (dedicated to istiod; env `TOKEN_AUDIENCES`) | `istio@a68857f: pilot/pkg/bootstrap/server.go:823,832`; `pkg/security/security.go:145`; `security/pkg/k8s/tokenreview/k8sauthn.go:45-54`; `security/pkg/server/ca/authenticate/kubeauth/kube_jwt.go:130`; `manifests/charts/istio-control/istio-discovery/files/gateway-injection-template.yaml:246-252`; `manifests/charts/istio-control/istio-discovery/values.yaml:544` |
| Istio (istiod 15010) | plaintext | none | none: "The plaintext xDS port 15010 requires no authentication" | n/a | [GHSA-r567-vfff-9c27](https://github.com/istio/istio/security/advisories/GHSA-r567-vfff-9c27) |
| kgateway | TLS optional, **off by default**; min TLS 1.2 when on | Projected token `xds-token`, 43200 s | TokenReview via Istio's `ValidateK8sJwt`; auth on by default | `kgateway` (dedicated) | `kgateway@bb9b486: api/settings/settings.go:271-277`; `pkg/kgateway/setup/authn.go:23,76`; `pkg/kgateway/setup/controlplane.go:371-410`; `pkg/kgateway/helm/envoy/templates/deployment.yaml:355-357` |
| Envoy Gateway, controller-namespace mode (default) | mutual TLS, TLS 1.3, `RequireAndVerifyClientCert`, cert reloaded per handshake | client certificate from the project's own CA | X.509 chain | n/a | `envoy-gateway@4b0f61c: internal/crypto/cert_load.go:35-56`; `internal/xds/runner/runner.go:216` |
| Envoy Gateway, GatewayNamespaceMode | server TLS | Projected token `sa-token`, 3600 s | TokenReview; pod name from `user.extra` must equal the xDS node ID; stream and unary interceptors | `envoy-gateway.<ns>.svc.<domain>` (dedicated) | `envoy-gateway@4b0f61c: internal/xds/runner/runner.go:225-243`; `internal/xds/server/kubejwt/tokenreview.go:37-76`; `internal/xds/server/kubejwt/jwtinterceptor.go:47-125`; `internal/infrastructure/kubernetes/proxy/resource.go:390-394` |
| Kuma on Kubernetes | TLS, CA injected into sidecars by the webhook (per [GHSA-wvmp-6r4v-j6cv](https://github.com/kumahq/kuma/security/advisories/GHSA-wvmp-6r4v-j6cv)) | pod service-account token | TokenReview **without** `spec.audiences` (so the API-server audience); token namespace and name compared with the Pod looked up from the proxy's name | none (API server audience) | `kuma@6d104cc: pkg/xds/auth/k8s/authenticator.go:67-71,96-108` |
| Kuma Universal | TLS | Kuma-issued JWT bound to mesh/name/tags/workload | signature check; revocation list of `jti`; "Authentication between the control plane and data planes is only checked at connection start" | n/a | [Kuma dp-auth](https://kuma.io/docs/latest/production/secure-deployment/dp-auth/) |
| Consul on Kubernetes | gRPC to servers | Consul ACL token obtained by logging in with the pod's service-account JWT | Consul leader "uses the TokenReview API to validate the provided JWT"; trusts `serviceaccount.namespace/name/uid` | docs do not mention audiences | [Consul Kubernetes auth method](https://developer.hashicorp.com/consul/docs/secure/acl/auth-method/k8s); [Consul dataplane](https://developer.hashicorp.com/consul/docs/architecture/control-plane/dataplane) |
| Cilium | Unix domain socket, mode 0660, group = proxy GID; `grpc.NewServer()` with no options | filesystem permission only | none | n/a | `cilium@282a118: pkg/envoy/xds_server.go:287-305`; `pkg/envoy/grpc.go:40`; [Cilium Envoy docs](https://docs.cilium.io/en/stable/security/network/proxy/envoy/) |
| Contour | TLS with client and server certificates from a shared CA (`contourcert`, `envoycert`) | client certificate | X.509 chain | n/a | [Contour gRPC TLS how-to](https://projectcontour.io/docs/main/grpc-tls-howto/) |
| SPIRE (SDS only) | Unix domain socket | none; "the Agent attests Envoy" | workload attestation | n/a | [SPIFFE Envoy guide](https://spiffe.io/docs/latest/microservices/envoy/) |
| CKO (existing implementation) | server TLS 1.3 | pod's default token read from `/var/run/secrets/kubernetes.io/serviceaccount/token` by Envoy's Google gRPC `file_based_metadata` credential | TokenReview with success-only cache keyed by SHA-256 of the token, periodic revalidation, per-source failure limiter | API-server audience by default; optional configured audience must appear in `status.audiences` | `CKO@b008a6c: design/002-ecds-rule-distribution.md:86-88`; `internal/xds/auth.go:92,124-147,223-230,292-297`; `internal/xds/listener.go:362-367` |

(a) Token replay when the audience belongs to someone else:

- A TokenReview with no `spec.audiences` validates the token for the API server audience (TokenReview reference above), and the default pod token "has the kube-apiserver as its audience". A server that accepts this token therefore receives, on every new stream, a credential that the API server will also accept for that ServiceAccount until it expires or the pod is deleted. CKO does this by default (`CKO@b008a6c: design/002-ecds-rule-distribution.md:88`) and Kuma does it on Kubernetes (`kuma@6d104cc: pkg/xds/auth/k8s/authenticator.go:67-71`).
- Istio gateway pods also carry a second token with audience `istio-ca` at `/var/run/secrets/tokens/istio-token` (`istio@a68857f: manifests/charts/istio-control/istio-discovery/files/gateway-injection-template.yaml:204,246-252`). istiod's CA and xDS authenticate with exactly that audience (`istio@a68857f: security/pkg/server/ca/authenticate/kubeauth/kube_jwt.go:130`, `pkg/security/security.go:145`).
- Reading a token from a file for an xDS gRPC stream is available in Envoy only through the Google gRPC client's `FileBasedMetadataConfig` (`envoy@b45fd5c: api/envoy/config/grpc_credential/v3/file_based_metadata.proto:21-27`); the Envoy-gRPC call-credential equivalent is marked `[#not-implemented-hide:]` (`envoy@b45fd5c: api/envoy/extensions/grpc_service/call_credentials/file_based_metadata/v3/file_based_metadata_credentials.proto:18`). CKO notes that a mounted token "alone does not verify its proxy supports the required credential extension" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:92`).

(b) Offline JWT (OIDC/JWKS) versus TokenReview: see the Kubernetes quotes above (no bound-object or deletion check offline; TokenReview recommended). Lessons from JWKS fetchers in the same ecosystem: unbounded response read crashed istiod (CVE-2026-145370, [GHSA-7vw6-2xxx-fch6](https://github.com/istio/istio/security/advisories/GHSA-7vw6-2xxx-fch6)); a JWKS fetch failure exposed hard-coded default keys (CVE-2026-31837, [GHSA-v75c-crr9-733c](https://github.com/istio/istio/security/advisories/GHSA-v75c-crr9-733c)); Kuma's token validator panicked on a non-string `kid` before any signature check ([GHSA-5mxq-7xq4-3vx8](https://github.com/kumahq/kuma/security/advisories/GHSA-5mxq-7xq4-3vx8)).

(c) Mutual TLS with mesh workload certificates (SPIFFE):

- SPIFFE rules: "An X.509 SVID MUST contain exactly one URI SAN"; "Validators encountering an SVID containing more than one URI SAN MUST reject the SVID"; leaf must have `cA` false and must not set `keyCertSign`/`cRLSign`; path validation "MUST follow RFC 5280" — [X509-SVID standard](https://github.com/spiffe/spiffe/blob/main/standards/X509-SVID.md).
- Istio's own verifier selects the root pool by the trust domain in the single URI SAN and rejects certificates without exactly one URI SAN or with an unknown trust domain — `istio@a68857f: pkg/spiffe/spiffe.go:319-353` (checks at 338 and 346).
- Root distribution: istiod writes the root into a ConfigMap named `istio-ca-root-cert` in each namespace (`istio@a68857f: pilot/pkg/features/experimental.go:217`, `pilot/pkg/serviceregistry/kube/controller/namespacecontroller.go:46`); a ClusterTrustBundle alternative exists but is off by default (`istio@a68857f: pilot/pkg/features/pilot.go:326-327`).
- The workload certificate and root are served to the proxy by the Istio agent over a Unix socket under SDS resource names `default` and `ROOTCA` (`istio@a68857f: pkg/security/security.go:52,108,112`).
- A mesh certificate authenticates the mesh, not the tenant: istiod "Port 15012 requires mTLS but accepts any valid workload identity in the mesh" — [GHSA-r567-vfff-9c27](https://github.com/istio/istio/security/advisories/GHSA-r567-vfff-9c27).
- Parsing identities out of certificates is itself a vulnerability class: Istio's SAN extractor matched the tag number alone and returned extra identities from a mis-encoded SAN (CVE-2026-145366, [GHSA-jjv7-h974-mjch](https://github.com/istio/istio/security/advisories/GHSA-jjv7-h974-mjch)); Cilium mutual auth accepted another identity's public certificate appended to the chain (CVE-2026-83620, [GHSA-33qq-jq9c-6gcc](https://github.com/cilium/cilium/security/advisories/GHSA-33qq-jq9c-6gcc)).
- Kubernetes-native alternative: the `podCertificate` projected volume is "Stable since Kubernetes v1.37" (first available v1.34); the kubelet provisions and rotates a key and chain; it is declared in the pod spec and "signers may… refuse to issue certificates to your pod" — [Projected volumes](https://kubernetes.io/docs/concepts/storage/projected-volumes/).
- Rotation without restart in Go servers: Envoy Gateway rebuilds the `tls.Config` (certificate and client CA pool) inside `GetConfigForClient` on each handshake (`envoy-gateway@4b0f61c: internal/crypto/cert_load.go:49-56`); kgateway and CKO use a certificate watcher through `GetCertificate` (`kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:402-407`; `CKO@b008a6c: internal/xds/listener.go:366,852-867`). CKO notes the gap: "leaf certificate reload alone is not seamless CA rotation" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:106`).

(d) Combinations in use: Istio accepts either a client certificate or a JWT on the same TLS port (`VerifyClientCertIfGiven`, `istio@a68857f: pilot/pkg/bootstrap/server.go:823`; authenticator chain at `pilot/pkg/xds/auth.go:35-41`); Envoy Gateway namespace mode and CKO pair server-authenticated TLS with a bearer token (rows above).

### Inferences
- **Replay to the API server.** With the default token, a compromise of the library-based server (A7), or of its logs or memory, yields live API-server credentials for every connected gateway ServiceAccount, valid for up to the token lifetime and reusable until the pod is deleted. This follows from the two Kubernetes statements above; no project was found documenting it for an xDS server.
- **Replay to istiod.** Accepting the `istio-ca` token instead moves the replay target to istiod: the holder could authenticate to istiod's CA and xDS as the gateway's identity. This follows from `kube_jwt.go:130` plus the template; it was not tested. It is arguably worse than API-server replay for a gateway whose ServiceAccount has little RBAC.
- **Dedicated audience without pod-template change is not available.** Envoy reads a file; it cannot call the TokenRequest API. A dedicated-audience token therefore needs either a projected volume (pod template change, which kgateway and Envoy Gateway can do because they own the Deployment) or a component with `serviceaccounts/token` create permission that mints tokens and delivers them some other way (CKO's earlier design did this and stored the result in a CR: SEC-002 and SEC-007, `CKO@b008a6c: SECURITY_AUDIT.md:45-69,161-178`).
- **mTLS with the Istio workload certificate avoids both the replay and the pod-template change** (the private key never leaves the pod, and the SDS secret `default` is already present), at the cost of coupling to one mesh, needing the root from `istio-ca-root-cert` with rotation, and still needing authorization by namespace and service account because any mesh workload holds a valid certificate. That an EnvoyFilter-defined cluster can reference SDS secret `default` for the ECDS connection is an inference from the Istio constants above: UNVERIFIED end to end.
- Offline JWT validation is a poor default for this library: it removes API-server load but loses pod-deletion revocation, and it adds a JWKS fetch-and-cache component that has produced three advisories in comparable code. It is reasonable only as an explicit opt-in with a short maximum token age.
- The library should treat "audience" as mandatory configuration with no silent default, and report at startup which replay class the chosen mode has.

### Gaps
- Consul: whether the Kubernetes auth method supports or enforces a token audience was not found in the fetched page; consul-dataplane transport details (ports, TLS) were not on the fetched page.
- Whether OpenShift's gateway proxy image supports the Google gRPC file-based credential is open in CKO's own design (`design/002-ecds-rule-distribution.md:92,156`).
- No measurement of TokenReview latency or API-server cost per call was found.
- One unverified observation about how a third-party project handles a missing binding claim was removed from these notes pending private verification with that project. The design lesson stands either way: a missing binding claim must fail closed.

## 3. Authorization

### Takeaway
Authentication failures are rarer in the advisory record than authorization failures: the recurring root cause is a server that authenticates one value and then authorizes on another, client-supplied one (node ID, node metadata, an in-band identifier, a label). The library must bind the verified identity to an explicit allow-list of resource names and must never let go-control-plane's node-keyed cache decide who gets what.

### Cited Findings
- go-control-plane selects the snapshot by a hash of the client-supplied node: `nodeID := cache.hash.ID(request.GetNode())` — `go-control-plane@bb8feea: pkg/cache/v3/simple.go:448,680,847`; the default hash "uses ID field as the node hash" — `pkg/cache/v3/status.go:27-35`. The library has no authentication or authorization hook other than the callbacks interface (`pkg/server/v3/server.go:66-70`).
- It also exposes unary `Fetch*` methods for every type, including `FetchSecrets` and `FetchExtensionConfigs` — `go-control-plane@bb8feea: pkg/server/v3/server.go:233-301`. Envoy Gateway's bypass came from protecting streams only and from checking one request message type only (CVE-2026-53714, [GHSA-22xc-xg2r-9j7v](https://github.com/envoyproxy/gateway/security/advisories/GHSA-22xc-xg2r-9j7v)); the fix authenticates both message types and adds a unary interceptor (`envoy-gateway@4b0f61c: internal/xds/server/kubejwt/jwtinterceptor.go:74-125`; `internal/xds/runner/runner.go:242-243`). kgateway refuses unary fetches when authentication is on (`kgateway@bb9b486: pkg/krtcollections/uniqueclients.go:710-713`). CKO registers a hand-written service descriptor with only the stream method (`CKO@b008a6c: internal/xds/server.go:229-246`).
- Client-supplied identity used after authentication:
  - Istio multicluster: token validated against the cluster in a gRPC header, then the node-metadata `CLUSTER_ID` used for secret lookup; "The two were never compared" (CVE-2026-145237, [GHSA-gf6w-6mxv-5fj4](https://github.com/istio/istio/security/advisories/GHSA-gf6w-6mxv-5fj4)). Fix visible at `istio@a68857f: pilot/pkg/xds/auth.go:55-58,65-74`.
  - kgateway SDS: `ID()` "ignores the caller's Node identity and always maps to the single populated snapshot" ([GHSA-qxh6-6qr5-cmv3](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3)); still a fixed key at `kgateway@bb9b486: pkg/sds/server/server.go:65-67`, now mitigated by a loopback-only default bind (`pkg/sds/run.go:27`).
  - Kuma: a label on the dataplane resource became the SPIFFE ID without being bound to the token (CVE-2026-18677, [GHSA-744g-c785-x65q](https://github.com/kumahq/kuma/security/advisories/GHSA-744g-c785-x65q)); a zone's in-band identifier was trusted over the authenticated zone ([GHSA-m58j-fjmc-h3g4](https://github.com/kumahq/kuma/security/advisories/GHSA-m58j-fjmc-h3g4)).
  - Consul: any `service:write` token could register a proxy for any other service (CVE-2021-38698, [HCSEC-2021-24](https://discuss.hashicorp.com/t/hcsec-2021-24-consul-missing-authorization-check-on-txn-apply-endpoint/29026)).
  - SPIRE: the legacy Node API issued an SVID for a SPIFFE ID the agent was not authorized for (CVE-2021-27098, [GHSA-h746-rm5q-8mgq](https://github.com/spiffe/spire/security/advisories/GHSA-h746-rm5q-8mgq)).
- How current code binds identity to resources:
  - Istio compares the verified SPIFFE identity with the proxy's claimed namespace and service account (`istio@a68857f: pilot/pkg/xds/auth.go:76-90`), then authorizes secrets by the *verified* namespace: "Unverified cross namespace. Never allowed." and "cross namespace secret reference requires ReferenceGrant" (`istio@a68857f: pilot/pkg/xds/sds.go:111-112,246-317`).
  - Envoy Gateway requires the token's pod name to equal the node ID (`envoy-gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:62-73`).
  - CKO: "Node metadata and the requested resource name are not proof of identity" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:78`); the node ID is used "only to partition proxy retries, never to authorize" (`internal/xds/server.go:785-788`); each resource name maps to the ServiceAccounts of the pods actually backing the target Gateway (`internal/xds/authorize.go:94-96`), with ServiceAccount UID comparison (`internal/xds/auth.go:581-585`) and the resource name carrying the owner object's UID so "a recreated Engine [cannot inherit] its predecessor's resource" (`design/002-ecds-rule-distribution.md:62-68`).
- Wildcards and empty names. xDS: wildcard is triggered by the name `*`, and a client that "has never explicitly subscribed to any names" with an empty list is treated as wildcard; for wildcard the server uses "site-specific business logic to determine the full set of resources" — [xDS protocol](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol). go-control-plane's cache implements wildcard subscriptions (`go-control-plane@bb8feea: pkg/cache/v3/simple.go:248,539-560`). CKO accepts exactly one name with a fixed prefix and rejects `*` and `?` (`CKO@b008a6c: internal/xds/server.go:622-630,705-709`).
- Existence oracles. CKO's authorizer returns the same answer for "unknown, expired, and unauthorized resources" (`CKO@b008a6c: internal/xds/authorize.go:378-380`) and the server maps all of them to one status and message (`internal/xds/server.go:348,650,725,743`), and logs without the client-supplied name (`internal/xds/server.go:753-755`). By contrast, peer-visible error text elsewhere includes internal detail: istiod returns the authenticator error string (`istio@a68857f: pilot/pkg/xds/ads.go:224`), which can contain the list of known clusters (`security/pkg/server/ca/authenticate/kubeauth/kube_jwt.go:126`); kgateway returns all authenticator failure messages (`kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:390-391`); Envoy Gateway returns the TokenReview error and the token's pod name (`envoy-gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:51,71`).
- Confused deputy through tenant-controlled attachment or reference objects:
  - Gateway API: "Implementations that support ReferenceGrant MUST NOT permit cross-namespace references which have no grant, and MUST respond to the removal of a grant by revoking the access that the grant allowed." — [gateway-api `apis/v1beta1/referencegrant_types.go`](https://github.com/kubernetes-sigs/gateway-api/blob/main/apis/v1beta1/referencegrant_types.go); "every time we allow a namespace boundary to be crossed, we require a handshake between namespaces" — [Gateway API security model](https://gateway-api.sigs.k8s.io/concepts/security-model/).
  - Violations: kgateway rendered another namespace's OAuth2 client secret into SDS output without a grant (CVE-2026-102688, [GHSA-36fr-64g3-wqx4](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-36fr-64g3-wqx4)); Envoy Gateway custom backendRef (CVE-2026-53718, [GHSA-fcrp-7gc2-93g7](https://github.com/envoyproxy/gateway/security/advisories/GHSA-fcrp-7gc2-93g7)); Consul let a service owner patch remote proxies through an Envoy extension (CVE-2023-2816, [HCSEC-2023-16](https://discuss.hashicorp.com/t/hcsec-2023-16-consul-envoy-extension-downstream-proxy-configuration-by-upstream-service-owner/54525)); Cilium synced-secret name collisions let one namespace overwrite another's SDS object (CVE-2026-77531, [GHSA-xqhm-7xhv-6ppj](https://github.com/cilium/cilium/security/advisories/GHSA-xqhm-7xhv-6ppj)); istiod served any cached credential to any authorized client (CVE-2021-34824, [ISTIO-SECURITY-2021-007](https://istio.io/latest/news/security/istio-security-2021-007/)).
- Revocation latency. Cilium kept using secrets after a ReferenceGrant was revoked because the change was "not being immediately propagated" (CVE-2024-42486, [GHSA-vwf8-q6fw-4wcm](https://github.com/cilium/cilium/security/advisories/GHSA-vwf8-q6fw-4wcm)). Kuma checks authentication only at connection start ([Kuma dp-auth](https://kuma.io/docs/latest/production/secure-deployment/dp-auth/)). CKO bounds it three ways: revalidation every 2 minutes, mapping staleness limit 5 minutes, stream lifetime 10 minutes with jitter (`CKO@b008a6c: internal/xds/limits.go:64-72`), immediate revoke callbacks (`internal/xds/authorize.go:89-92,487-527`), and is explicit about the residual: "An interrupted watch can therefore refresh a mapping from stale data; the bound alone does not guarantee revocation during a watch partition" (`design/002-ecds-rule-distribution.md:90`). It also notes "an active WAF is not remotely erased" (`design/002-ecds-rule-distribution.md:134`).

### Inferences
- The library should own the request path from verified identity to resource name and expose authorization to the consumer as a narrow, mandatory function `(identity, resource name) -> allow/deny`, with no code path that reads `Node` for a decision. Using go-control-plane's `SnapshotCache` keyed by node hash is safe only if the library overwrites the node with a value it derived itself (CKO does this: `internal/xds/server.go:652,670`).
- Only the stream method(s) the library implements should be registered; unary Fetch and unimplemented variants must be absent rather than rejected late.
- Wildcard and empty-name subscriptions should be refused for secret-bearing types; "everything this identity may read" is a consumer policy the library cannot guess.
- Unauthorized and nonexistent must be indistinguishable in status code, message and log content. Response timing was not examined anywhere in the sources; treat it as an open risk.
- Because informer-backed authorization is eventually consistent, the library should require the consumer to state a maximum staleness and should fail closed when the mapping is older than that.

### Gaps
- CKO's comment that Envoy treats `PermissionDenied` as terminal for a subscription (`internal/xds/server.go:632-634`) was not verified against Envoy source: UNVERIFIED.
- No source discussed timing side channels on xDS authorization.
- The Gateway API security-model page does not describe revocation timing; only the type documentation carries the MUST.

## 4. Confidentiality

### Takeaway
Extension configs are not treated as secrets by Envoy: the Wasm plugin configuration field has no `sensitive` annotation, so whatever the library delivers appears in `/config_dump` on every proxy that receives it, and admin-interface exposure is one of the most frequent advisory classes. The library can protect the transport and its own logs, errors and metrics, but it must tell consumers that anything placed in an extension config is readable by whoever can reach the proxy admin interface.

### Cited Findings
- Secrets that reach extension configs in practice: Wasm image pull secrets (`istio@a68857f: pilot/pkg/xds/ecds.go:112-113`); bearer tokens in plugin config (`CKO@b008a6c: SECURITY_AUDIT.md:45-69`, `.findings-to-track.md:9-16`); WAF rule data (`CKO@b008a6c: design/002-ecds-rule-distribution.md:104`); OAuth2 client secrets rendered into gateway output ([GHSA-36fr-64g3-wqx4](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-36fr-64g3-wqx4)).
- Envoy redaction: "Envoy will attempt to redact the `private_key` and `password` fields from any certificates it finds. This relies on the configuration being a strongly-typed protobuf message" — `envoy@b45fd5c: docs/root/operations/admin.rst:165-166`. Fields are redacted when annotated `(udpa.annotations.sensitive) = true`: TLS private key and password (`envoy@b45fd5c: api/envoy/extensions/transport_sockets/tls/v3/common.proto:269,310`), generic secrets (`api/envoy/extensions/transport_sockets/tls/v3/secret.proto:27,31`). The Wasm `PluginConfig.configuration` and `VmConfig.configuration` fields carry no such annotation (`envoy@b45fd5c: api/envoy/extensions/wasm/v3/wasm.proto:117,181`).
- Admin interface: access must be "only allowed via a secure network" (`envoy@b45fd5c: docs/root/operations/admin.rst:18`). Exposures: Envoy Gateway path traversal from the metrics endpoint to `/config_dump` (CVE-2025-24030, [GHSA-j777-63hf-hx76](https://github.com/envoyproxy/gateway/security/advisories/GHSA-j777-63hf-hx76)); Kuma readiness port forwarding the admin API ([GHSA-r9pv-x3pm-4r2w](https://github.com/kumahq/kuma/security/advisories/GHSA-r9pv-x3pm-4r2w)); Cilium world-accessible admin socket "Exposing TLS secrets" (CVE-2026-49445, [GHSA-3fcv-jvfp-m4q9](https://github.com/cilium/cilium/security/advisories/GHSA-3fcv-jvfp-m4q9)); Contour ExternalName service reaching the admin interface (CVE-2021-32783, [GHSA-5ph6-qq5x-7jwc](https://github.com/projectcontour/contour/security/advisories/GHSA-5ph6-qq5x-7jwc)).
- Control-plane debug surfaces: istiod's xDS debug type returned other namespaces' proxy config (CVE-2026-31838, [GHSA-974c-2wxh-g4ww](https://github.com/istio/istio/security/advisories/GHSA-974c-2wxh-g4ww)) and crashed on a malformed name (CVE-2026-145238, [GHSA-635j-qv98-9275](https://github.com/istio/istio/security/advisories/GHSA-635j-qv98-9275)). Istio defaults: `ENABLE_DEBUG_ON_HTTP` true ("recommended for production" to set false), `ENABLE_DEBUG_ENDPOINT_AUTH` true, unsafe admin endpoints false (`istio@a68857f: pilot/pkg/features/pilot.go:97-104`). Kuma leaked an admin token through permissive CORS plus localhost-is-admin (CVE-2026-45021, [GHSA-3vcp-chfh-f6r2](https://github.com/kumahq/kuma/security/advisories/GHSA-3vcp-chfh-f6r2)). grpc-go ships reflection, channelz and an `admin` package as opt-in registrations, all marked experimental (`grpc-go v1.85.0: reflection/serverreflection.go:86-146`, `channelz/service/service.go:19`, `admin/admin.go:19-28`).
- Logs: grpc-go 1.64.0 printed all metadata, including authorization headers, when a context was logged ([GHSA-xr7q-jx4m-x55m](https://github.com/grpc/grpc-go/security/advisories/GHSA-xr7q-jx4m-x55m)); Cilium debug mode logged TLS private keys (CVE-2023-29002, [GHSA-pg5p-wwp8-97g8](https://github.com/cilium/cilium/security/advisories/GHSA-pg5p-wwp8-97g8)); Envoy Gateway returns the Kubernetes API client error text to the peer when the TokenReview call itself fails (`envoy-gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:47`). CKO: "Tokens are never logged and never used as metric labels" (`CKO@b008a6c: internal/xds/auth.go:81-82`), metric "Labels never carry hashes, nonces, tokens, proxy IDs, rule bodies, or RuleData" (`internal/xds/metrics.go:29-30`), client strings are length-bounded before being kept or logged (`internal/xds/server.go:674-698`), and a startup routine that logs all flags is flagged as a future leak (SEC-012, `SECURITY_AUDIT.md:266-278`).
- Error text to peers: CKO returns fixed strings such as "authentication failed" (`CKO@b008a6c: internal/xds/server.go:261,534,560,782`) and "never leak[s] the underlying detail" (`internal/xds/auth.go:54-56`); counter-examples are in section 3.
- TLS policy observed: CKO minimum TLS 1.3 with ALPN `h2` and `http/1.1` (`CKO@b008a6c: internal/xds/listener.go:362-367`); Envoy Gateway TLS 1.3 (`envoy-gateway@4b0f61c: internal/crypto/cert_load.go:40,50`); kgateway TLS 1.2 minimum and optional (`kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:404,410`); istiod TLS 1.2 minimum, configurable (`istio@a68857f: pilot/pkg/bootstrap/server.go:832-836`).
- Platform TLS profiles (OpenShift): Old = TLS 1.0 minimum; Intermediate = TLS 1.2 minimum with ECDHE AES-GCM and ChaCha20 suites; Modern = TLS 1.3 minimum; Custom = operator-defined. "TLS 1.3 cipher suites… are not configurable". Profiles follow Mozilla's server-side TLS guidelines v5.8; "Go-based components use Go's internal preference order and treat this list as a filter"; the hybrid group X25519MLKEM768 "is not FIPS-approved and should be ignored by components running in FIPS mode" — [openshift/api `config/v1/types_tlssecurityprofile.go`](https://github.com/openshift/api/blob/master/config/v1/types_tlssecurityprofile.go).
- Certificate rotation without restart: see section 2(c).
- Persistent stores: a token in a CR "is persisted in etcd (not encrypted at rest by default) and readable by any principal with `wasmplugins:get`" (`CKO@b008a6c: SECURITY_AUDIT.md:55`); CKO keeps payloads in memory only: "Snapshots are local to each replica; Kubernetes stores accepted metadata, not historical payloads" (`design/002-ecds-rule-distribution.md:125`). An in-memory token cache keyed by the raw token was flagged (SEC-008, `SECURITY_AUDIT.md:182-199`); the current code keys by SHA-256 (`internal/xds/auth.go:319-322`) but still holds the raw token per stream for revalidation (`internal/xds/auth.go:366`). The Kubernetes API server's token cache keys with "HMAC with SHA-256 and a random key… to prevent precomputation and length extension attacks" (`apiserver v0.37.2: pkg/authentication/token/cache/cached_token_authenticator.go:80-82`).

### Inferences
- Delivering secrets inside `TypedExtensionConfig` is a design smell the library should document loudly: Envoy will not redact them. The safer pattern is to deliver secrets by SDS (annotated sensitive, redacted in dumps) and reference them by name from the extension config, which is one reason to consider SDS in scope.
- The library should register no reflection, channelz, admin or pprof service and should offer no helper that does, so a consumer has to do it deliberately on a different listener.
- The library must hold the bearer token in memory only if it revalidates open streams; that makes process memory (core dumps, heap profiles) a token store. This is a further argument for a dedicated audience or mTLS.
- Minimum TLS 1.3 is compatible with every surveyed proxy-facing server except kgateway's and Istio's 1.2 floor; a consumer-supplied `*tls.Config` hook is needed for OpenShift profiles and FIPS builds, but the library should refuse a nil or plaintext transport unless an explicitly named insecure option is set.

### Gaps
- Whether Envoy logs ECDS payload fragments on NACK was not checked in Envoy source. CKO truncates the proxy's rejection message to 8 KiB before use (`internal/xds/server.go:681,693-696`), which suggests rejection text can be large: content UNVERIFIED.
- The OpenShift default profile (commonly Intermediate) was not confirmed in the fetched type file: UNVERIFIED. The product documentation page returned HTTP 403.

## 5. Integrity

### Takeaway
xDS gives the server full control over what the proxy runs and almost no protocol-level integrity signals: an ACK is not proof of application, state-of-the-world has no "resource does not exist" message, and nonces are per stream. Integrity therefore depends on the server never emitting an unintended empty or older resource, on every replica serving the same accepted content, and on digest pinning plus egress control for any code the config tells the proxy to fetch.

### Cited Findings
- Protocol rules: nonces are "valid only in the context of an individual xDS stream"; "The management server should not send a DiscoveryResponse for any DiscoveryRequest that has a stale nonce"; an ACK "does not mean that the configuration has been applied successfully"; a NACK "is indicated by the presence of the error_detail field"; "The SotW protocol variants do not provide any explicit mechanism to determine when a requested resource does not exist"; only the first request is guaranteed to carry the node — [xDS protocol](https://www.envoyproxy.io/docs/envoy/latest/api-docs/xds_protocol).
- go-control-plane ignores stale-nonce requests (`go-control-plane@bb8feea: pkg/server/sotw/v3/xds.go:118`, `pkg/server/sotw/v3/ads.go:93`).
- Missing ECDS config fails closed in Envoy for HTTP filters: "a local HTTP response with '500' status code will be returned" — [Envoy extension configuration](https://www.envoyproxy.io/docs/envoy/latest/configuration/overview/extension).
- CKO's integrity rules: "A missing snapshot must not produce an empty successful response that Envoy could interpret as removal" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:78`); a single acceptance authority, with every replica reconstructing and publishing "only when the identities and hashes match" (`design/002-ecds-rule-distribution.md:9,54-56`); versions are content hashes, so "Identical content can reproduce an older version; versions are not sequence numbers" (`design/002-ecds-rule-distribution.md:70`); "`Ready`… does **not** mean that a proxy ACKed it" (`design/002-ecds-rule-distribution.md:58`); "readiness does not guarantee identical snapshots across replicas" (`design/002-ecds-rule-distribution.md:125`); an ACK of the last response cannot be turned into a resend by a client-chosen `version_info` (`internal/xds/server.go:613-620`).
- Envoy re-accepts identical bytes without rebuilding, which forced CKO to add a per-process epoch and generation tag to the wire version so "a retry always carries other bytes" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:80`).
- Digest pinning: Envoy's `RemoteDataSource.sha256` is required to be non-empty (`envoy@b45fd5c: api/envoy/config/core/v3/base.proto:618`). Envoy Gateway's fetcher treated the digest as optional and checked it after decompression (CVE-2026-53716, [GHSA-cxpq-8v7q-cg56](https://github.com/envoyproxy/gateway/security/advisories/GHSA-cxpq-8v7q-cg56)). CKO requires URL and SHA-256 together and has Envoy verify (`CKO@b008a6c: design/002-ecds-rule-distribution.md:100`), and serves its bundled module at a digest-addressed path (`design/002-ecds-rule-distribution.md:98`).
- SSRF and egress when config carries fetch URLs: istiod fetched a tenant-supplied URL "without filtering out localhost or link local ips", and the result reached proxies through xDS (CVE-2026-41413, [GHSA-fgw5-hp8f-xfhc](https://github.com/istio/istio/security/advisories/GHSA-fgw5-hp8f-xfhc)). CKO chose not to fetch at all ("CKO does not fetch, cache, or proxy them") and states the remaining exposure: it "does not enforce a destination allowlist or block private and cluster-internal destinations… TLS and digest verification do not replace those controls" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:100-102`); the URL "cannot contain userinfo, a query, or a fragment" (line 100).
- Supply chain of fetchers: plaintext fallback with credentials ([GHSA-vp65-6644-qpqj](https://github.com/envoyproxy/gateway/security/advisories/GHSA-vp65-6644-qpqj)); attacker-declared tar entry size used for allocation (CVE-2026-53717, [GHSA-h7pq-86h8-rp5x](https://github.com/envoyproxy/gateway/security/advisories/GHSA-h7pq-86h8-rp5x)); a lock held across registry I/O stalled translation for all tenants ([GHSA-4q5v-c23h-2v6h](https://github.com/envoyproxy/gateway/security/advisories/GHSA-4q5v-c23h-2v6h)).
- Envoy assumes loaded Wasm and Lua code is trusted (`envoy@b45fd5c: docs/root/intro/arch_overview/security/threat_model.rst:150`), and expects only that it be resilient to unsanitized configuration "from a confidentiality, integrity and availability perspective" (lines 92-96).

### Inferences
- The library should make "no resource available" a distinct internal state that never serializes to an empty response, and should make rollback an explicit consumer action rather than a side effect of a replica restarting with older inputs.
- The library should not fetch remote bytes at all. If the consumer puts fetch URLs in payloads, digest presence, URL shape and destination policy are consumer checks; the library can offer a validator for the Envoy `RemoteDataSource` shape (digest present, https only, no userinfo).
- Cross-replica consistency cannot be guaranteed by the library alone; it can require a content-derived version and expose the version each replica serves so the consumer can detect skew.
- For delta xDS (not implemented in CKO) the removed-resources signal makes accidental deletion an explicit message; that changes the risk and needs its own review before the library offers it.

### Gaps
- No public advisory was found where an xDS server served a rolled-back config because of replica skew; the risk is argued from design documents only.
- Signature verification of Wasm modules (beyond a SHA-256 digest) by Envoy was not researched.

## 6. Availability and denial of service

### Takeaway
A single uncaught panic on a stream handler is the dominant real-world outage cause (istiod, Kuma, grpc-go and Envoy Gateway all shipped one in 2026), followed by unbounded reads and per-peer work done before authentication. grpc-go's defaults are permissive (unlimited concurrent streams, 16 MiB header list, no connection age), so a hardened server has to set every limit explicitly and keep Go, `x/net` and grpc-go current.

### Cited Findings

Panics take the whole process down:

- "Since the per-RPC goroutine does not recover from panics, the entire server process would terminate" — grpc-go CVE-2026-84445, [GHSA-2v4p-qf9q-27wj](https://github.com/grpc/grpc-go/security/advisories/GHSA-2v4p-qf9q-27wj).
- "Nothing on the xDS stream path recovers the panic — istiod registers gRPC interceptors for unary calls only" — CVE-2026-145368, [GHSA-r567-vfff-9c27](https://github.com/istio/istio/security/advisories/GHSA-r567-vfff-9c27) (a NACK for a type the stream never subscribed to). Still unary-only at `istio@a68857f: pilot/pkg/grpc/grpc.go:41`; no `recover()` exists under `pilot/pkg/xds`, `pilot/pkg/grpc` or `pkg/xds`.
- Kuma: "The dataplane (xDS) gRPC server has no panic recovery around its stream handlers" — [GHSA-5mxq-7xq4-3vx8](https://github.com/kumahq/kuma/security/advisories/GHSA-5mxq-7xq4-3vx8); fixed with unary and stream recovery interceptors (`kuma@6d104cc: pkg/dp-server/server/recovery.go:16-52`, `pkg/dp-server/server/server.go:82-83`).
- Envoy Gateway indexed an absent TokenReview `extra` entry ([GHSA-2fvr-33wm-m245](https://github.com/envoyproxy/gateway/security/advisories/GHSA-2fvr-33wm-m245)); fixed at `envoy-gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:66`.
- go-control-plane has no `recover()` in `pkg/server` (`go-control-plane@bb8feea`, grep on 2026-12-08). CKO recovers around the TokenReview client call (`CKO@b008a6c: internal/xds/auth.go:266-275`).

grpc-go v1.85.0 defaults (what an unconfigured server gets):

| Setting | Default | Reference |
|---|---|---|
| Max concurrent streams per connection | `math.MaxUint32` | `grpc-go v1.85.0: server.go:189` |
| Max receive message | 4 MiB | `server.go:61,190` |
| Max send message | `math.MaxInt32` | `server.go:62,191` |
| Connection (handshake) timeout | 120 s | `server.go:192,580-589` |
| Max header list size | 16 MiB (8 KiB only behind an experimental env var) | `internal/transport/defaults.go:48`; `internal/envconfig/envconfig.go:126-133` |
| Keepalive time / timeout | 2 h / 20 s | `keepalive/keepalive.go:81,85` |
| Max connection idle / age / grace | infinity; age gets ±10% jitter when set | `keepalive/keepalive.go:69-77` |
| Enforcement `MinTime` / `PermitWithoutStream` | 5 min / false | `keepalive/keepalive.go:94,98` |
| Ping strikes before GOAWAY | 2 | `internal/transport/http2_server.go:881,928` |
| Queued control-frame throttle | 10000 in source (env `GRPC_GO_EXPERIMENTAL_CONTROL_BUFFER_THROTTLE_LIMIT`) | `internal/envconfig/envconfig.go:145-154`; `internal/transport/controlbuf.go:101-117` |
| Handler goroutines | bounded by max concurrent streams through a handler quota | `server.go:1089-1094` |

Values chosen by control planes:

| Project | Concurrent streams | Max receive | Keepalive / enforcement | Connection age | Reference |
|---|---|---|---|---|---|
| Istio | 100000 | 4 MiB | time 30 s, timeout 10 s, `MinTime` = time/2 | infinity by default, 10 s grace; flag exists | `istio@a68857f: pilot/pkg/features/tuning.go:27-28,34-35`; `pilot/pkg/grpc/grpc.go:36-55`; `pkg/keepalive/options.go:35,38,74-75` |
| Envoy Gateway | not set | 32 MiB default, configurable | `MinTime` 15 s, `PermitWithoutStream` true | random 10, 11 or 12 h, 2 min grace | `envoy-gateway@4b0f61c: internal/xds/runner/runner.go:75,130-131,165-167,199-211` |
| Kuma | 1000000 | not set here | time and timeout 15 s, `MinTime` 15 s, `PermitWithoutStream` true | not set | `kuma@6d104cc: pkg/dp-server/server/server.go:34-35,71-83` |
| kgateway | not set (default unlimited) | `math.MaxInt32` | not set | not set | `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:370-372` |
| Cilium | none (`grpc.NewServer()`), Unix socket only | default | default | default | `cilium@282a118: pkg/envoy/grpc.go:40` |
| CKO | 8 per connection; 512 streams per replica; per-identity, per-namespace and per-pod caps | 256 KiB request, 16 MiB response | HTTP/2 idle 15 s, read-idle ping 1 min, ping timeout 15 s | stream lifetime 10 min + up to 10% jitter | `CKO@b008a6c: internal/xds/listener.go:70-111,169-196`; `internal/xds/limits.go:38-84`; `internal/xds/server.go:337-359`; `internal/xds/auth.go:659-666` |

Note: CKO serves gRPC through `golang.org/x/net/http2.Server` and `grpc.Server.ServeHTTP` rather than grpc-go's own transport (`CKO@b008a6c: internal/xds/listener.go:180-196,421`), so grpc-go keepalive and stream options do not apply there and it sets `MaxConcurrentStreams`, `MaxReadFrameSize`, `WriteByteTimeout`, `ReadIdleTimeout`, `PingTimeout` and upload buffers on the HTTP/2 server instead.

HTTP/2 protocol attacks, identifiers and fixed versions (all verified in the Go vulnerability database through OSV unless stated):

| Attack | Identifier | Go / x/net fix | grpc-go fix | Reference |
|---|---|---|---|---|
| Ping flood, reset flood | CVE-2019-9512, CVE-2019-9514 | Go 1.11.13, 1.12.8; x/net `0.0.0-20190813141303-74dc4d7220e7` | not researched | [GO-2022-0536](https://pkg.go.dev/vuln/GO-2022-0536) |
| Settings flood | CVE-2019-9515 | no Go record found under `golang.org/x/net` | grpc-go throttles queued PING/SETTINGS responses (`controlbuf.go:101-117`); fixed version UNVERIFIED | — |
| Rapid Reset | CVE-2023-44487 (Go's own id CVE-2023-39325) | Go 1.20.10, 1.21.3; x/net 0.17.0 (handlers capped at `MaxConcurrentStreams`, default 250 per connection) | 1.56.3, 1.57.1, 1.58.3, 1.59.0; "users should also ensure they are using the `grpc.MaxConcurrentStreams` server option" | [GO-2023-2102](https://pkg.go.dev/vuln/GO-2023-2102); [GHSA-m425-mq94-257g](https://github.com/grpc/grpc-go/security/advisories/GHSA-m425-mq94-257g) |
| CONTINUATION flood | CVE-2023-45288 (CERT/CC VU#421644) | Go 1.21.9, 1.22.2; x/net 0.23.0 | CERT/CC lists gRPC status "Unknown"; no grpc-go advisory found | [GO-2024-2687](https://pkg.go.dev/vuln/GO-2024-2687); [VU#421644](https://kb.cert.org/vuls/id/421644) |
| MadeYouReset | CVE-2025-8671 (CERT/CC VU#767506) | Go: "Not Affected" ("I do not believe Go's net/http package is affected") | CERT/CC lists gRPC "Affected", no vendor statement | [VU#767506](https://kb.cert.org/vuls/id/767506) |
| Rapid Reset mitigation bypass (HEADERS then RST_STREAM not counted against the frame threshold) | no CVE | n/a | 1.82.1 | [GHSA-hrxh-6v49-42gf](https://github.com/grpc/grpc-go/security/advisories/GHSA-hrxh-6v49-42gf) |
| DATA-frame fragmentation OOM | CVE-2026-84304 | n/a | 1.83.1 (receive-buffer compaction, on by default) | [GHSA-vp52-pcj8-j9qc](https://github.com/grpc/grpc-go/security/advisories/GHSA-vp52-pcj8-j9qc) |
| Server panic on frame types 0x0a-0x0f | CVE-2026-27141 | x/net 0.51.0 | n/a | [GO-2026-4559](https://pkg.go.dev/vuln/GO-2026-4559) |
| Trailer-header memory exhaustion | CVE-2026-78659 | Go 1.26.9, 1.27.2; x/net 0.60.0 | n/a | [GO-2026-6603](https://pkg.go.dev/vuln/GO-2026-6603) |
| Double flow-control refund | CVE-2026-78663 | Go 1.26.9, 1.27.2; x/net 0.60.0 | n/a | [GO-2026-6612](https://pkg.go.dev/vuln/GO-2026-6612) |
| HPACK encoder race crash | CVE-2026-97032 | Go 1.26.9, 1.27.2; x/net 0.60.0 | n/a | [GO-2026-6617](https://pkg.go.dev/vuln/GO-2026-6617) |
| Missing `:authority` panic (xDS-enabled grpc servers) | CVE-2026-84445 | n/a | 1.82.2, 1.83.2, 1.84.0 | [GHSA-2v4p-qf9q-27wj](https://github.com/grpc/grpc-go/security/advisories/GHSA-2v4p-qf9q-27wj) |
| `:path` without leading slash bypasses path-based interceptors | CVE-2026-33186 | n/a | 1.79.3 | [GHSA-p77j-4mvh-x3m3](https://github.com/grpc/grpc-go/security/advisories/GHSA-p77j-4mvh-x3m3) |

Currency check: all fixes above are contained in grpc-go v1.85.0, x/net v0.60.0 and later, and Go 1.26.12 / 1.27.5, the current releases on 2026-12-08. CKO pins grpc v1.85.0, x/net v0.63.0 and Go 1.27.4 (`CKO@b008a6c: go.mod:3,15,17`).

- grpc-go release note conflict: the v1.82.1 notes say the control-frame limit default "is 100 frames, excluding DATA and HEADERS" ([v1.82.1 release](https://github.com/grpc/grpc-go/releases/tag/v1.82.1)), while v1.85.0 source sets the default to 10000 (`grpc-go v1.85.0: internal/envconfig/envconfig.go:154`).

Cost before authentication and TokenReview amplification:

- "Each unauthenticated or cache-miss request triggers a TokenReview API call… An attacker… could flood the server with requests using unique invalid tokens", loading both the server and the API server; "Failed authentications are NOT cached (good — prevents cache poisoning, but means every invalid token hits the API server)" — `CKO@b008a6c: SECURITY_AUDIT.md:73-93`; follow-ups FINDING-04 (unbounded map of identities) and FINDING-05 (no failed-auth rate limit) — `.findings-to-track.md:26-38`.
- CKO's current answer: authenticate from headers "before any of its body is read" (`CKO@b008a6c: internal/xds/server.go:253-257`); token length cap 64 KiB (`internal/xds/auth.go:42-44`); success-only cache whose lifetime is min(configured, JWT `exp` minus 1 min, stream lifetime), with `exp` used only for cache bounding (`internal/xds/auth.go:201-221,324-342`); per-source-IP failure bucket (10/s after a burst) with provisional permits held during review and a hard cap of 4096 buckets with a shared overflow bucket (`internal/xds/auth_limiter.go:29-38,67-69,143-160`; `internal/xds/limits.go:78-83`); fixed pools of authentication slots and review permits (`internal/xds/server.go:274-321`); TokenReview timeout 5 s, 2 retries with capped backoff (`internal/xds/limits.go:73-77`; `internal/xds/auth.go:231-261`); revalidation with 8 workers and one review per distinct token (`internal/xds/auth.go:609-649`); TLS handshake timeout 10 s (`internal/xds/listener.go:58,407-408`); a connection pool that evicts connections without an admitted stream, per source (`internal/xds/listener.go:899-1000`; `internal/xds/limits.go:189-192`).
- Documented residuals in CKO: the failure budget is per source address, so gateways behind one address (host network, NAT) share it and "a client on that address that sends many invalid tokens can delay those Gateways' reconnects" (`CKO@b008a6c: internal/xds/limits.go:272-276`); authentication slots "are shared by all sources" (`internal/xds/limits.go:258-259`).
- Revalidation failure handling must not amplify an API-server outage: CKO closes a stream only after two consecutive rejections because "the API server reports its own authenticator failures in the same shape as a rejected token", and leaves streams open on transport errors so that it does not "reconnect them all into the recovering API server" (`CKO@b008a6c: internal/xds/auth.go:48-51,568-579`).
- Reference cache design: the Kubernetes API server's delegating token authenticator caches for 10 s by default (`apiserver v0.37.2: pkg/server/options/authentication.go:254`), is built with `cacheErrs=false` (`pkg/authentication/authenticatorfactory/delegating.go:104`), de-duplicates concurrent lookups with singleflight and sizes the cache for "5k nodes and 10k namespaces" (`pkg/authentication/token/cache/cached_token_authenticator.go:78,112-119`).
- istiod calls TokenReview with `context.TODO()` and no cache (`istio@a68857f: security/pkg/k8s/tokenreview/k8sauthn.go:54`), and rate-limits new xDS requests globally with one limiter (`istio@a68857f: pilot/pkg/xds/discovery.go:110-111,179,646-654`, env `PILOT_MAX_REQUESTS_PER_SECOND` at `pilot/pkg/features/tuning.go:60`).

Slow readers, large payloads, NACK loops, quotas:

- CKO bounds writes: per-chunk write deadline, a minimum response rate of 64 KiB/s, and connection close when a write makes no progress (`CKO@b008a6c: internal/xds/listener.go:90-97,184-190`); request read deadline 10 s and at most 2 messages read ahead (`internal/xds/listener.go:99-110`); one pending watch and one queued update per stream, latest wins (`internal/xds/limits.go:58-63`).
- NACK handling: retries "with exponential backoff per proxy, starting at two seconds and capped at 30 seconds" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:80`); full-resource responses are charged to a per-pod or per-ServiceAccount budget (`internal/xds/server.go:759-774`); rejection text is truncated and its details dropped (`internal/xds/server.go:693-696`).
- Payload size checked at acceptance, not at send time, including the response envelope: "a resource that only fits without the wrapper is Ready but undeliverable" (`CKO@b008a6c: internal/xds/limits.go:86-92`).
- Unbounded reads and decompression in shared controllers: gzip without output limit (CVE-2026-53716), tar header size (CVE-2026-53717), unbounded JWKS body (CVE-2026-145370) — links in sections 2 and 5. Oversized request crashing istiod on an unauthenticated TLS port (CVE-2022-23635, [GHSA-856q-xv3c-7f2f](https://github.com/istio/istio/security/advisories/GHSA-856q-xv3c-7f2f); CVE-2022-24726, [GHSA-8w5h-qr4r-2h6g](https://github.com/istio/istio/security/advisories/GHSA-8w5h-qr4r-2h6g)).
- Noisy neighbours: "Quotas cannot protect against all kinds of resource sharing, such as network traffic" — [Kubernetes multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/). One tenant's unresponsive registry blocked translation for all tenants ([GHSA-4q5v-c23h-2v6h](https://github.com/envoyproxy/gateway/security/advisories/GHSA-4q5v-c23h-2v6h)).

### Inferences
- Mandatory in the library: a recovery interceptor on every registered method that converts a panic into a stream error (and a metric), because the consumer's payload source, the authorizer and the library's own request handling all run on that goroutine.
- Sensible library defaults, derived from the tables: a small `MaxConcurrentStreams` (one long-lived stream per proxy and type; CKO uses 8), `MaxRecvMsgSize` in the hundreds of kilobytes (CKO measured about 47 KB for an Istio gateway's first request, `internal/xds/limits.go:41-44`), an explicit `MaxSendMsgSize`, a header-list limit far below 16 MiB, `ConnectionTimeout` near 10 s, keepalive enforcement compatible with Envoy's client keepalive, and a bounded connection or stream age with jitter. The exact header-list value and Envoy's keepalive interval were not measured: UNVERIFIED.
- Authentication must happen before the first request body is read, and the cache must be success-only with bounded size; any negative cache needs a key the attacker cannot vary freely, otherwise it is an eviction or memory tool. A per-source limiter is weak against host-network and NAT topologies and has to be combined with global concurrency limits.
- MadeYouReset on grpc-go is unresolved from primary sources: CERT/CC says "Affected" without a statement; GHSA-hrxh fixes a related bypass. Treat ">= 1.82.1" as the floor and re-check.
- Serving through `x/net/http2` (CKO) versus grpc-go's transport is a real design fork: different CVE streams apply to each. The library should pick one and document which advisories to track.

### Gaps
- No primary grpc-go statement on CVE-2025-8671 or CVE-2023-45288 was found.
- grpc-go fixed versions for the 2019 flood CVEs were not verified.
- No public numbers for memory per idle xDS stream in grpc-go were found.
- Envoy's default xDS client keepalive and reconnect backoff were not looked up, so the interaction between enforcement `MinTime` and Envoy pings is not evidenced here.

## 7. Vulnerability catalogue with lessons

### Takeaway
Forty-three advisories whose root cause is in an xDS/SDS serving plane, proxy-to-control-plane authentication, or a directly adjacent component were opened and verified. They reduce to eight lessons: authenticate every RPC variant; never authorize on client-supplied identity; recover panics; bound every read; fail closed when a dependency or claim is missing; keep debug and admin surfaces off the proxy-facing listener; treat tenant-supplied URLs as hostile; and require owner consent for cross-namespace references.

### Cited Findings

Every row was opened at the primary advisory on 2026-12-08. "Fix" is the patched version stated there.

| Project | Identifier | Root cause (1-2 sentences) | Fix | Lesson for the library |
|---|---|---|---|---|
| Envoy Gateway | CVE-2026-53714, [GHSA-22xc-xg2r-9j7v](https://github.com/envoyproxy/gateway/security/advisories/GHSA-22xc-xg2r-9j7v) | JWT auth was a stream interceptor only, so unary Fetch RPCs were unauthenticated; the interceptor validated only `DeltaDiscoveryRequest`, so state-of-the-world streams skipped it. Any pod could read SDS private keys and all xDS. | 1.7.4, 1.8.1 | Authenticate at connection or stream admission, independent of message type; register only the methods you serve; default-deny unknown message types. |
| Envoy Gateway | [GHSA-2fvr-33wm-m245](https://github.com/envoyproxy/gateway/security/advisories/GHSA-2fvr-33wm-m245) | Indexing a missing `pod-name` entry in TokenReview `extra` panicked and crashed the xDS server. | 1.8.5, 1.9.2 | Treat TokenReview output as untrusted input; missing claims are an authentication failure, not a crash and not a skip. |
| Envoy Gateway | CVE-2025-24030, [GHSA-j777-63hf-hx76](https://github.com/envoyproxy/gateway/security/advisories/GHSA-j777-63hf-hx76) | Path traversal from the proxy metrics endpoint reached the Envoy admin interface and `/config_dump`. | 1.2.6 | Payloads are readable from the proxy admin interface; do not assume delivery confidentiality ends at the stream. |
| Envoy Gateway | [GHSA-gmx8-fhfh-mgjx](https://github.com/envoyproxy/gateway/security/advisories/GHSA-gmx8-fhfh-mgjx) | A tenant-authored CR made the controller run a tenant-controlled pod with the controller's own ServiceAccount. | 1.8.5, 1.9.2 | Tenant-controlled objects must not be able to select the identity the server authorizes; classic confused deputy. |
| Envoy Gateway | CVE-2026-53718, [GHSA-fcrp-7gc2-93g7](https://github.com/envoyproxy/gateway/security/advisories/GHSA-fcrp-7gc2-93g7) | Cross-namespace backendRef accepted without a ReferenceGrant. | 1.7.4, 1.8.1 | Cross-namespace references need target-namespace consent. |
| Envoy Gateway | CVE-2026-53716, [GHSA-cxpq-8v7q-cg56](https://github.com/envoyproxy/gateway/security/advisories/GHSA-cxpq-8v7q-cg56) | Wasm HTTP fetch decompressed gzip with no output bound; digest optional and checked after decompression. | 1.7.4, 1.8.1 | Do not fetch in the serving process; if a consumer does, bound output and verify the digest first. |
| Envoy Gateway | CVE-2026-53717, [GHSA-h7pq-86h8-rp5x](https://github.com/envoyproxy/gateway/security/advisories/GHSA-h7pq-86h8-rp5x) | Allocation sized from an attacker-controlled tar header. | 1.7.4, 1.8.1 | Never allocate from a peer-declared size. |
| Envoy Gateway | [GHSA-vp65-6644-qpqj](https://github.com/envoyproxy/gateway/security/advisories/GHSA-vp65-6644-qpqj) | HTTPS fetch silently retried over HTTP with the same registry credentials. | 1.8.4, 1.9.1 | No plaintext fallback, ever, on a path that carries credentials. |
| Envoy Gateway | [GHSA-4q5v-c23h-2v6h](https://github.com/envoyproxy/gateway/security/advisories/GHSA-4q5v-c23h-2v6h) | A lock held across remote I/O let one tenant's slow registry stall all tenants. | 1.8.4, 1.9.1 | No lock shared across tenants may be held during I/O (including TokenReview). |
| kgateway | CVE-2025-64323, [GHSA-4766-x535-jw3r](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-4766-x535-jw3r) | The xDS interface had no authentication; any client with network access could read certificates and routing. | 2.0.5, 2.1.0 | Authentication must be on by default and impossible to forget. |
| kgateway | [GHSA-qxh6-6qr5-cmv3](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3) | SDS server bound to all interfaces with no TLS or auth; `ID()` ignored the caller and returned the one snapshot containing a private key. | 2.3.8, 2.4.4 | Never bind a secret-serving listener without transport credentials; a node-hash that ignores the caller is an authorization bypass. |
| kgateway | CVE-2026-102688, [GHSA-36fr-64g3-wqx4](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-36fr-64g3-wqx4) | Cross-namespace reference to a credential-bearing object without a ReferenceGrant; secret rendered into SDS output. | 2.2.7, 2.3.4 | Same consent rule; applies to whatever feeds the library. |
| Istio | CVE-2026-145368, [GHSA-r567-vfff-9c27](https://github.com/istio/istio/security/advisories/GHSA-r567-vfff-9c27) | A NACK for a type the stream never subscribed to dereferenced nil; no panic recovery on streams; reachable unauthenticated on the plaintext port. | 1.30.9, 1.31.5, 1.32.1 | Recover panics on stream handlers; validate every request against stream state; no unauthenticated listener. |
| Istio | CVE-2026-145238, [GHSA-635j-qv98-9275](https://github.com/istio/istio/security/advisories/GHSA-635j-qv98-9275) | Debug xDS type parsed a resource name, ignored the parse error and dereferenced nil before the authorization check. | 1.30.8, 1.31.4 | Authorize before parsing; resource names are hostile input; no debug types on the proxy listener. |
| Istio | CVE-2026-145237, [GHSA-gf6w-6mxv-5fj4](https://github.com/istio/istio/security/advisories/GHSA-gf6w-6mxv-5fj4) | Token validated against one cluster, secrets served by the client-claimed `CLUSTER_ID` in node metadata. | 1.30.8, 1.31.4 | Every attribute used for authorization must come from the validated credential. |
| Istio | CVE-2026-31838, [GHSA-974c-2wxh-g4ww](https://github.com/istio/istio/security/advisories/GHSA-974c-2wxh-g4ww) | Debug handler over xDS did not set the caller namespace, so `config_dump` for other namespaces was returned. | 1.27.8, 1.28.5, 1.29.1 | Alternative entry points to the same data must pass the same authorization context. |
| Istio | CVE-2021-34824, [ISTIO-SECURITY-2021-007](https://istio.io/latest/news/security/istio-security-2021-007/) | An authorized client could retrieve any TLS key cached in istiod's xDS cache, across namespaces. | 1.9.6, 1.10.2 | A shared response cache must be keyed by, or checked against, the requester's authorization. |
| Istio | CVE-2026-145366, [GHSA-jjv7-h974-mjch](https://github.com/istio/istio/security/advisories/GHSA-jjv7-h974-mjch) | Custom SAN parser returned identities that Go's `crypto/x509` and the signer did not see. | 1.30.9, 1.31.5, 1.32.1 | For mTLS use the standard library's parsed URI SANs and require exactly one; do not hand-parse extensions. |
| Istio | CVE-2026-31837, [GHSA-v75c-crr9-733c](https://github.com/istio/istio/security/advisories/GHSA-v75c-crr9-733c) | JWKS resolver failure exposed hard-coded default keys. | 1.27.8, 1.28.5, 1.29.1 | A failed key or identity lookup must deny, never substitute a default. |
| Istio | CVE-2026-145370, [GHSA-7vw6-2xxx-fch6](https://github.com/istio/istio/security/advisories/GHSA-7vw6-2xxx-fch6) | Unbounded read of a remote JWKS response; background refresher re-fetched after restart, causing a crash loop. | 1.30.9, 1.31.5, 1.32.1 | Bound every remote read; a poisoned input that is re-read at startup turns a crash into a persistent outage. |
| Istio | CVE-2026-41413, [GHSA-fgw5-hp8f-xfhc](https://github.com/istio/istio/security/advisories/GHSA-fgw5-hp8f-xfhc) | Control plane fetched a tenant-supplied URL without filtering loopback and link-local; result distributed over xDS. | 1.28.6, 1.29.2 (first attempt incomplete) | Server-side fetch of tenant URLs is SSRF; avoid it. |
| Istio | CVE-2022-23635, [GHSA-856q-xv3c-7f2f](https://github.com/istio/istio/security/advisories/GHSA-856q-xv3c-7f2f) | Crafted message crashed istiod on TLS port 15012 without authentication. | 1.11.7, 1.12.4, 1.13.1 | TLS is not authentication; request processing before auth is attack surface. |
| Istio | CVE-2022-39388, [GHSA-6c6p-h79f-g6p4](https://github.com/istio/istio/security/advisories/GHSA-6c6p-h79f-g6p4) | Localhost access to istiod allowed impersonating any workload identity. | 1.15.3 | Do not grant trust by source address (loopback included). |
| Kuma | [GHSA-5mxq-7xq4-3vx8](https://github.com/kumahq/kuma/security/advisories/GHSA-5mxq-7xq4-3vx8) | Unchecked type assertion on JWT `kid` panicked before signature validation; no stream panic recovery. | 2.7.29, 2.9.19, 2.11.18, 2.12.14, 2.13.10, 2.14.2 | Token pre-parsing is unauthenticated attack surface; recover panics. |
| Kuma | CVE-2026-18677, [GHSA-744g-c785-x65q](https://github.com/kumahq/kuma/security/advisories/GHSA-744g-c785-x65q) | A label became the workload identity without being bound to the token. | 2.13.10, 2.14.2 | Optional bindings are bypasses; bind identity inputs to the credential or reject. |
| Kuma | CVE-2026-52724, [GHSA-wvmp-6r4v-j6cv](https://github.com/kumahq/kuma/security/advisories/GHSA-wvmp-6r4v-j6cv) | Data plane skipped server certificate verification when no CA was configured, then sent its token. | 2.7.26, 2.9.16, 2.11.14, 2.12.11, 2.13.7 | Any client configuration the library helps generate must pin the CA; missing CA must be an error. |
| Kuma | [GHSA-m58j-fjmc-h3g4](https://github.com/kumahq/kuma/security/advisories/GHSA-m58j-fjmc-h3g4) | Synced resources attributed by an in-band sender identifier instead of the authenticated identity. | 2.7.29 … 2.14.2 | Same as CVE-2026-145237. |
| Kuma | [GHSA-r9pv-x3pm-4r2w](https://github.com/kumahq/kuma/security/advisories/GHSA-r9pv-x3pm-4r2w) | Readiness port forwarded nearly the whole Envoy admin API unauthenticated. | 2.14.2 | Health endpoints must expose only health. |
| Consul | CVE-2021-38698, [HCSEC-2021-24](https://discuss.hashicorp.com/t/hcsec-2021-24-consul-missing-authorization-check-on-txn-apply-endpoint/29026) | Any `service:write` token could register a proxy for another service and receive its traffic. | 1.8.15, 1.9.9, 1.10.2 | Authorization must name the specific resource, not a class of permission. |
| Consul | CVE-2023-2816, [HCSEC-2023-16](https://discuss.hashicorp.com/t/hcsec-2023-16-consul-envoy-extension-downstream-proxy-configuration-by-upstream-service-owner/54525) | Envoy extension config from one service owner was applied to other owners' proxies. | 1.15.3 | Extension config scope must follow ownership of the target proxy. |
| Cilium | CVE-2026-77531, [GHSA-xqhm-7xhv-6ppj](https://github.com/cilium/cilium/security/advisories/GHSA-xqhm-7xhv-6ppj) | Name collisions between synced objects let one namespace overwrite another's SDS resource. | 1.17.18, 1.18.12, 1.19.6 | Resource names must be collision-free across tenants (include namespace and UID, unambiguous separators). |
| Cilium | CVE-2026-83620, [GHSA-33qq-jq9c-6gcc](https://github.com/cilium/cilium/security/advisories/GHSA-33qq-jq9c-6gcc) | Identity taken from a certificate other than the verified leaf in the presented chain. | 1.17.18, 1.18.12, 1.19.6 | Take identity only from `VerifiedChains[0][0]`. |
| Cilium | CVE-2026-49445, [GHSA-3fcv-jvfp-m4q9](https://github.com/cilium/cilium/security/advisories/GHSA-3fcv-jvfp-m4q9) | World-accessible Envoy admin socket exposed TLS secrets. | 1.17.14, 1.18.8, 1.19.2 | Unix-socket deployments need explicit file permissions. |
| Cilium | CVE-2024-42486, [GHSA-vwf8-q6fw-4wcm](https://github.com/cilium/cilium/security/advisories/GHSA-vwf8-q6fw-4wcm) | Revoked ReferenceGrants were not propagated; secrets kept being used. | 1.15.8, 1.16.1 | Revocation needs its own trigger and a bounded latency. |
| Cilium | CVE-2023-29002, [GHSA-pg5p-wwp8-97g8](https://github.com/cilium/cilium/security/advisories/GHSA-pg5p-wwp8-97g8) | Debug logging wrote TLS private keys and header values. | 1.11.16, 1.12.9, 1.13.2 | No log level may print payloads or credentials. |
| Contour | CVE-2021-32783, [GHSA-5ph6-qq5x-7jwc](https://github.com/projectcontour/contour/security/advisories/GHSA-5ph6-qq5x-7jwc) | Tenant-defined ExternalName service routed to the Envoy admin interface. | 1.14.2, 1.15.2, 1.16.1, 1.17.1 | Tenant-controlled destinations can reach loopback admin surfaces. |
| SPIRE | CVE-2021-27098, [GHSA-h746-rm5q-8mgq](https://github.com/spiffe/spire/security/advisories/GHSA-h746-rm5q-8mgq) | An authenticated agent could obtain an SVID for an identity it was not authorized to distribute. | 0.8.5, 0.9.4, 0.10.2, 0.11.3, 0.12.1 | Authenticated is not authorized for a specific name. |
| grpc-go | CVE-2026-84445, [GHSA-2v4p-qf9q-27wj](https://github.com/grpc/grpc-go/security/advisories/GHSA-2v4p-qf9q-27wj) | Interceptor indexed an empty authority slice; per-RPC goroutines do not recover. | 1.82.2, 1.83.2, 1.84.0 | Interceptors are part of the unauthenticated surface. |
| grpc-go | CVE-2026-33186, [GHSA-p77j-4mvh-x3m3](https://github.com/grpc/grpc-go/security/advisories/GHSA-p77j-4mvh-x3m3) | Non-canonical `:path` routed correctly but did not match deny rules in path-based interceptors. | 1.79.3 | Use allow-lists, not deny-lists, when deciding by method name. |
| grpc-go | [GHSA-hrxh-6v49-42gf](https://github.com/grpc/grpc-go/security/advisories/GHSA-hrxh-6v49-42gf), CVE-2026-84304 ([GHSA-vp52-pcj8-j9qc](https://github.com/grpc/grpc-go/security/advisories/GHSA-vp52-pcj8-j9qc)), CVE-2023-44487 ([GHSA-m425-mq94-257g](https://github.com/grpc/grpc-go/security/advisories/GHSA-m425-mq94-257g)) | HTTP/2 resource exhaustion in the transport (see section 6). | 1.82.1; 1.83.1; 1.56.3/1.57.1/1.58.3 | Pin a minimum grpc-go version; set `MaxConcurrentStreams`. |
| grpc-go | [GHSA-xr7q-jx4m-x55m](https://github.com/grpc/grpc-go/security/advisories/GHSA-xr7q-jx4m-x55m) | Logging a context printed all metadata including tokens (1.64.0 only). | 1.64.1 | Never log a request context or metadata map. |
| go-control-plane | none | No repository advisories and no Go vulnerability database records exist (GitHub advisory API and OSV query, 2026-12-08). | — | Absence of advisories is not assurance: the library has no authentication, no authorization and no panic recovery of its own (section 3 and 6 citations). |

### Inferences
- More than half of the rows are authorization or input-handling defects in code written by the embedding project around go-control-plane or grpc-go, not in those libraries. A shared library that owns admission, authorization plumbing, limits and recovery removes the classes that recur most.
- The projects with the most recent advisories also changed their authentication design within the last 18 months (kgateway added auth in 2.0.5/2.1.0; Envoy Gateway added a token mode). New authentication paths are where the defects are.

### Gaps
- An Envoy Gateway advisory titled "OIDC issuer URL fetched without host allowlist enables blind SSRF…" appears in the repository advisory list but could not be opened by identifier, so it is not listed as a row.
- HashiCorp bulletin HCSEC-2026-25 (eight Consul vulnerabilities, one about custom Envoy listeners) and a Red Hat entry for CVE-2026-105608 appeared in search results but were not opened at the primary source: not listed.
- `hashicorp/consul` and `solo-io/gloo` return no repository advisories through the GitHub API; Consul was covered through two HashiCorp bulletins only.
- CVE-2020-15127 (Contour shutdown-manager endpoint) was opened but is a data-plane deployment issue, so it is omitted from the table.

## 8. Multi-tenancy guidance

### Takeaway
Kubernetes offers no hard tenancy for a shared cluster-scoped service: the network is open by default and namespace isolation does not cover cluster-scoped objects. The library can be opinionated about per-tenant isolation inside the server (identity-to-resource binding, quotas, no cross-tenant shared state) but only the consumer can decide who is a tenant, which objects express consent, and whether NetworkPolicy exists.

### Cited Findings
- "'hard' multi-tenancy is often used to describe cases where the tenants do not trust each other… (e.g. guarding against attacks such as data exfiltration or DoS)"; hardness "is better understood as a broad spectrum" — [Kubernetes multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/).
- Network: default-allow and unencrypted (quote in section 1); "starting with a default policy that denies communication between pods is recommended"; "Network policies require a CNI plugin that supports the implementation of network policies. Otherwise, NetworkPolicy resources will be ignored." — same page.
- Namespace isolation "doesn't apply to Kubernetes resources that can't be namespaced, such as Custom Resource Definitions, Storage Classes, and Webhooks" — same page.
- Operators in multi-tenant clusters "should follow a stricter set of guidelines", including creating resources in tenant namespaces and setting requests and limits — same page.
- "the kubelet and (unless using virtual control planes) the API service are still shared services" — same page.
- Service meshes "provide OSI Layer 7 policies based on workload identity… However, they can be significantly more complex to manage" — same page.
- Gateway API roles: Infrastructure Provider, Cluster Operator, Application Developer; creating a Gateway "should be considered as a privileged permission"; cross-namespace use always needs a handshake; grants should be "as minimal as possible"; selecting namespaces by arbitrary labels is risky because "anyone that is able to label namespaces… would effectively be able to change the set" — [Gateway API security model](https://gateway-api.sigs.k8s.io/concepts/security-model/).
- ReferenceGrant MUST rules: section 3.
- Istio: "It is recommended to restrict creation of Gateway resources to trusted cluster administrators"; "Istio policies can be layered with Kubernetes Network Policies" — [Istio security best practices](https://istio.io/latest/docs/ops/best-practices/security/). Istiod "is considered a highly privileged component, similar to that of the Kubernetes API server itself" — [Istio security model](https://istio.io/latest/docs/ops/deployment/security-model/).
- NetworkPolicy as the standard workaround in advisories: kgateway CVE-2025-64323 ("NetworkPolicies can be used to block access to kgateway's xDS port"), Istio CVE-2026-145368, Kuma GHSA-r9pv (links above). CKO provisions a NetworkPolicy per Engine and lists it only as a mitigating control (`CKO@b008a6c: SECURITY_AUDIT.md:36-39,88-91`; `design/002-ecds-rule-distribution.md:54`).
- Shared identities weaken tenancy: "Workloads sharing a ServiceAccount also share its Engine access" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:86`); Kuma warns that with the `default` ServiceAccount authentication is "bound to a Namespace" ([Kuma dp-auth](https://kuma.io/docs/latest/production/secure-deployment/dp-auth/)).
- Attachment objects are privileged: CKO audit — "Engine creation should be restricted via RBAC to trusted users" (`CKO@b008a6c: SECURITY_AUDIT.md:290-291`).

### Inferences
- Where the library should be opinionated: the unit of isolation is the verified identity (namespace, ServiceAccount, UID, optionally pod UID); one identity never observes another's resource names, errors, timing-relevant behaviour or quota consumption; all in-process caches are keyed by resource and checked per request; there is no "trusted network" mode.
- What only the consumer can decide: the mapping from identities to resource names; whether cross-namespace attachment is allowed and which object expresses consent (a ReferenceGrant-like handshake is the established model); which principals may create attachment objects; NetworkPolicy and CNI; whether tenants are teams (soft) or mutually hostile customers (hard). For hard tenancy the honest guidance is one server instance, or one cluster, per tenant.
- NetworkPolicy must be documented as defence in depth and never as the authentication substitute: it is ignored on CNIs without support and does not help against A2 inside an allowed namespace.

### Gaps
- No Kubernetes or Gateway API document addresses a third-party server attached to another project's proxies; the guidance above is extrapolated from general multi-tenancy and Gateway API material.
- NIST SP 800-204A ("Building Secure Microservices-based Applications Using Service-Mesh Architecture", May 2020, https://csrc.nist.gov/pubs/sp/800/204/a/final) was located but its recommendations on proxy-to-control-plane communication were not extracted (PDF not read). No OWASP document was consulted.

## 9. Operational security

### Takeaway
The server needs very little Kubernetes privilege (create TokenReviews plus whatever the consumer's authorizer reads), and each control has an obvious fail-closed behaviour that existing implementations have sometimes got wrong. The main operational risks are privilege creep in the embedding operator, logs that leak tokens or enable log injection, and insecure options that look like normal configuration.

### Cited Findings
- RBAC for TokenReview: Consul's documented setup grants its validator the `system:auth-delegator` role plus `get` on `serviceaccounts` — [Consul Kubernetes auth method](https://developer.hashicorp.com/consul/docs/secure/acl/auth-method/k8s). CKO's future split publisher "would need TokenReview permission as well as resource reads" (`CKO@b008a6c: design/002-ecds-rule-distribution.md:176`).
- Privilege creep examples: cluster-wide ServiceAccount and token creation was needed only because the operator minted its own audience-scoped tokens (SEC-007, FINDING-02: `CKO@b008a6c: SECURITY_AUDIT.md:161-178`, `.findings-to-track.md:18-24`); cluster-wide ConfigMap watch (`SECURITY_AUDIT.md:293-294`). CKO reads ServiceAccount UIDs with an uncached reader "so the operator does not cache every ServiceAccount in the cluster" and filters the Pod informer by label with a transform (`CKO@b008a6c: internal/xds/authorize.go:45-63,122-127`).
- Audit logging without leaking: CKO logs identity key and UID, not the token or the client-supplied resource name, at a reduced verbosity because "a peer can repeat the request at will" (`CKO@b008a6c: internal/xds/server.go:753-755`); authentication metrics use a fixed label set (`internal/xds/metrics.go:258,427,475`); TokenReview duration is recorded by result only (`internal/xds/metrics.go:145-147`). kgateway logs the full list of authenticator failure reasons at error level for every failed attempt (`kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:390`), which a peer can trigger at will.
- Log injection through attacker-controlled strings in structured logs: Envoy Gateway CVE-2025-25294, [GHSA-mf24-chxh-hmvj](https://github.com/envoyproxy/gateway/security/advisories/GHSA-mf24-chxh-hmvj).
- FIPS in Go: native FIPS 140-3 mode since Go 1.24 (`GOFIPS140` at build time, `GODEBUG=fips140=on` at run time); in that mode `crypto/tls` "will ignore and not negotiate any protocol version, cipher suite, signature algorithm, or key exchange mechanism that is not FIPS 140-3 approved"; `fips140=only` "is not intended to be used in production"; Go Cryptographic Module v1.0.0 holds CMVP certificate #5247 and v1.26.0 holds #5581; Go+BoringCrypto "is incompatible with the native FIPS 140-3 mode"; using a validated module "may not—on its own—satisfy all relevant regulatory requirements" — [Go FIPS 140-3](https://go.dev/doc/security/fips140).
- Secure defaults versus switches that exist today: kgateway auth default true, TLS default false, and a warning log when either is off (`kgateway@bb9b486: api/settings/settings.go:271-277`; `pkg/kgateway/setup/controlplane.go:393,410`); Istio `XDS_AUTH` default true and identity check default true (`istio@a68857f: pilot/pkg/features/security.go:36-43`), but a plaintext unauthenticated port exists ([GHSA-r567-vfff-9c27](https://github.com/istio/istio/security/advisories/GHSA-r567-vfff-9c27)); Kuma offers `KUMA_DP_SERVER_AUTH_TYPE=none` with the warning that "any data plane proxy will be able to impersonate any service" ([Kuma dp-auth](https://kuma.io/docs/latest/production/secure-deployment/dp-auth/)).
- Fail-closed behaviour in CKO, control by control: TLS handshakes fail until a certificate is loaded (`CKO@b008a6c: internal/xds/listener.go:858-860`); unknown identity or stale mapping is refused (`internal/xds/server.go:344-349`; `internal/xds/authorize.go:461-463,529-551`); a mapping refresh failure keeps the last good mapping only until the staleness bound, then revokes (`internal/xds/authorize.go:529-535`); pods whose ownership cannot be established are not counted as authorized (`internal/xds/authorize.go:281-286`); limits are validated at startup and inconsistent combinations are rejected (`internal/xds/limits.go:206-244`); the proxy's bootstrap policy defaults to deny traffic until a config arrives (`design/002-ecds-rule-distribution.md:112-117`). Deliberate exception: a TokenReview transport error during revalidation leaves the stream open, bounded by stream lifetime (`internal/xds/auth.go:568-579`).
- Fail-open defects elsewhere: Istio default keys (CVE-2026-31837); grpc-go silently ignored unsupported RBAC fields ("policy evaluation decisions could fail open", [GHSA-hrxh-6v49-42gf](https://github.com/grpc/grpc-go/security/advisories/GHSA-hrxh-6v49-42gf)); a missing CA disabling verification (CVE-2026-52724).
- Readiness as a security signal: CKO gates readiness on certificate and CA load and exports certificate expiry (`CKO@b008a6c: internal/xds/listener.go:157-167`).

### Inferences
- Least privilege for the library itself: `create` on `tokenreviews.authentication.k8s.io` and nothing else; it should take an interface for TokenReview so the consumer supplies the client and the RBAC. It should not need `serviceaccounts/token`, Secrets or cluster-wide list/watch.
- Audit events should be structured, rate-limited, and carry: decision, reason code from a fixed set, verified identity (namespace, name, UID), resource name only after it has been validated against the allowed shape, and source address. Never the token, the authorization header, the request context, or free text from the peer.
- Insecure choices should be separate, explicitly named constructors or options (for example an option whose name contains "Insecure"), never zero values of ordinary settings, and each should emit a startup warning and a metric.
- Fail-closed table the library should document: TLS material missing → do not listen; TokenReview error on a new stream → `Unavailable`, no cache entry; TokenReview rejects → `Unauthenticated`; audience missing from `status.audiences` → reject; authorizer error or stale → deny; payload source has no resource → hold the stream, send nothing; limit exceeded → `ResourceExhausted`; panic → close that stream only.

### Gaps
- The exact rules of the `system:auth-delegator` ClusterRole were not opened in Kubernetes documentation; the citation is Consul's description.
- No source was found on audit-log retention or tamper resistance for control-plane authentication events.
- FIPS-approved TLS parameter lists for Go were not on the fetched page.

## 10. Output lists

### Takeaway
List 1 groups threats by STRIDE with the mitigation and its evidence; list 2 classifies controls as library MUST own, library SHOULD offer, or consumer's responsibility. Citations are short pointers to the sections above, where the full references are.

### Cited Findings

**List 1 — Threats by STRIDE category**

Spoofing

| # | Threat | Mitigation | Source |
|---|---|---|---|
| S1 | Unauthenticated peer opens a stream and reads config | Authentication mandatory, default on, at admission, for every registered method | CVE-2025-64323; CVE-2026-53714 (section 7) |
| S2 | Authentication applied to one RPC variant or message type only | Register only served methods; authenticate from transport/headers, not message type | CVE-2026-53714; `CKO@b008a6c: internal/xds/server.go:229-257` |
| S3 | Token stolen from the server (memory, logs) replayed to the API server or istiod | Dedicated audience or mTLS; never log tokens; hash cache keys; minimise in-memory lifetime | Kubernetes service-account docs (section 2); `istio@a68857f: …/kube_jwt.go:130` |
| S4 | Token for another audience accepted | Set `spec.audiences`; require the audience in `status.audiences` | TokenReview reference (section 2); `CKO@b008a6c: internal/xds/auth.go:292-297` |
| S5 | Stale token from a deleted pod accepted | TokenReview (not offline JWT); periodic revalidation; bounded stream lifetime | Kubernetes docs (section 2); `CKO@b008a6c: internal/xds/limits.go:64-68` |
| S6 | Identity forged in a client certificate (extra SAN, chain substitution) | Standard-library URI SANs from the verified leaf only; exactly one URI SAN; trust-domain check | CVE-2026-145366; CVE-2026-83620; X509-SVID |
| S7 | Rogue server impersonates the library to proxies | Server TLS with CA pinned in the proxy config; no "no CA means no verification" | CVE-2026-52724; `envoy@b45fd5c: …/threat_model.rst:90-91` |
| S8 | Node ID or node metadata used as identity | Ignore `Node` for decisions; overwrite it before the cache | CVE-2026-145237; GHSA-qxh6; `go-control-plane@bb8feea: pkg/cache/v3/simple.go:847` |
| S9 | Pod mimics a gateway pod (labels, owner references) to qualify its ServiceAccount | Consumer RBAC on pod creation; document equivalence | `CKO@b008a6c: internal/xds/authorize.go:281-294` |

Tampering

| # | Threat | Mitigation | Source |
|---|---|---|---|
| T1 | On-path modification of config in transit | TLS 1.3 server-authenticated at minimum; no plaintext mode by default | `kgateway@bb9b486: api/settings/settings.go:275-277` (counter-example) |
| T2 | Empty or missing snapshot interpreted as removal | Distinct "no resource" state; never send an empty success | `CKO@b008a6c: design/002-ecds-rule-distribution.md:78` |
| T3 | Replica serves older or different content (rollback, skew) | Content-derived versions; single acceptance authority; expose served version | `CKO@b008a6c: design/002-ecds-rule-distribution.md:54-56,70,125` |
| T4 | Client manipulates version/nonce to force resends or confuse state | Server-tracked version and nonce per stream; ignore stale nonces; bound string lengths | xDS protocol; `CKO@b008a6c: internal/xds/server.go:613-620,674-698` |
| T5 | Malicious module fetched by the proxy | Mandatory SHA-256 digest; https only; no userinfo/query; egress policy | `envoy@b45fd5c: api/envoy/config/core/v3/base.proto:618`; CVE-2026-53716 |
| T6 | Cross-tenant overwrite through resource-name collision | Names include namespace and UID with unambiguous structure | CVE-2026-77531; `CKO@b008a6c: design/002-ecds-rule-distribution.md:62-68` |
| T7 | Tenant-controlled attachment object redirects another tenant's proxy to chosen config | Owner-consent handshake for cross-namespace attachment; RBAC on attachment objects | CVE-2023-2816; ReferenceGrant type docs |

Repudiation

| # | Threat | Mitigation | Source |
|---|---|---|---|
| R1 | No record of who was served or refused | Structured audit events with verified identity and fixed reason codes | `CKO@b008a6c: internal/xds/server.go:753-755`; `internal/xds/metrics.go:258,427` |
| R2 | Log injection through peer-controlled strings | Structured logging; bound and sanitise peer strings; never log unvalidated names | CVE-2025-25294; `CKO@b008a6c: internal/xds/server.go:674-698` |
| R3 | ACK treated as proof that config is enforced | Document that ACK is not enforcement; keep readiness and ACK separate | xDS protocol; `CKO@b008a6c: design/002-ecds-rule-distribution.md:58` |

Information disclosure

| # | Threat | Mitigation | Source |
|---|---|---|---|
| I1 | Authenticated tenant reads another tenant's resource | Per-request authorization of (identity, resource name); cache checked per requester | CVE-2021-34824; CVE-2026-31838 |
| I2 | Wildcard or empty-name subscription returns everything | Reject wildcard and empty names for these types | xDS protocol; `CKO@b008a6c: internal/xds/server.go:622-630,705-709` |
| I3 | Resource-existence oracle via status codes or messages | Identical status and text for unknown and unauthorized | `CKO@b008a6c: internal/xds/authorize.go:378-380`; `internal/xds/server.go:725` |
| I4 | Internal detail in errors to unauthenticated peers | Fixed error strings; detail only in server logs | `istio@a68857f: pilot/pkg/xds/ads.go:224`; `kgateway@bb9b486: …/controlplane.go:391` (counter-examples) |
| I5 | Secrets in extension config visible in `/config_dump` | Document; prefer SDS references; consumer secures admin interface | `envoy@b45fd5c: api/envoy/extensions/wasm/v3/wasm.proto:181`; `docs/root/operations/admin.rst:165-166`; CVE-2025-24030 |
| I6 | Tokens or payloads in logs, metrics labels, debug output | No payload or token logging at any level; bounded label sets | GHSA-xr7q; CVE-2023-29002; `CKO@b008a6c: internal/xds/metrics.go:29-30` |
| I7 | Debug, reflection, channelz, pprof on the proxy-facing listener | Register none; no helper to add them | CVE-2026-145238; CVE-2026-31838 |
| I8 | Bearer token sent over plaintext or unverified TLS | Refuse to serve token auth without TLS | CVE-2026-52724; `kgateway@bb9b486: api/settings/settings.go:275-277` |
| I9 | Payloads or tokens persisted (etcd, CRs, status) | In-memory payloads only; never write tokens to API objects | `CKO@b008a6c: SECURITY_AUDIT.md:45-69`; `design/002-ecds-rule-distribution.md:125` |
| I10 | Revoked identity keeps receiving updates | Revocation callbacks, staleness bound, stream lifetime | CVE-2024-42486; `CKO@b008a6c: internal/xds/limits.go:64-72` |

Denial of service

| # | Threat | Mitigation | Source |
|---|---|---|---|
| D1 | Panic in a handler or interceptor kills the process | Recovery interceptor on all methods; treat all peer and TokenReview data as untrusted | CVE-2026-145368; GHSA-5mxq; CVE-2026-84445; GHSA-2fvr |
| D2 | TokenReview flood against the API server | Pre-auth limits, success-only bounded cache, concurrency permits, per-source failure budget, timeouts | `CKO@b008a6c: SECURITY_AUDIT.md:73-93`; `internal/xds/auth_limiter.go:29-38`; `internal/xds/server.go:274-321` |
| D3 | Cache or limiter state exhaustion | Hard caps with overflow bucket; hashed fixed-size keys | `CKO@b008a6c: internal/xds/auth_limiter.go:33-38`; `apiserver v0.37.2: …/cached_token_authenticator.go:112-119` |
| D4 | HTTP/2 floods (reset, CONTINUATION, ping/settings, fragmentation) | Minimum grpc-go/x/net/Go versions; explicit stream, header and frame limits | Section 6 table |
| D5 | Connection exhaustion and slow TLS handshakes | Handshake timeout; per-source and global connection caps; idle timeouts | `CKO@b008a6c: internal/xds/listener.go:58,81-89,899-1000`; `grpc-go v1.85.0: server.go:192` |
| D6 | Oversized requests or unbounded reads | Small `MaxRecvMsgSize`; bounded reads everywhere | CVE-2022-23635; CVE-2026-145370; `kgateway@bb9b486: …/controlplane.go:371` (counter-example) |
| D7 | Slow reader pins large responses in memory | Write deadlines, minimum rate, one queued update per stream | `CKO@b008a6c: internal/xds/listener.go:90-97,184-190`; `internal/xds/limits.go:58-63` |
| D8 | NACK or reconnect hot loop | Per-proxy backoff; response budget per identity; jittered lifetimes | `CKO@b008a6c: design/002-ecds-rule-distribution.md:80`; `internal/xds/server.go:759-774` |
| D9 | One tenant consumes all streams | Per-identity, per-namespace, per-pod quotas | `CKO@b008a6c: internal/xds/server.go:337-359` |
| D10 | API-server outage cascades into mass disconnect and reconnect storm | Do not close streams on review transport errors; bound by lifetime; jitter | `CKO@b008a6c: internal/xds/auth.go:568-579,659-666` |
| D11 | Tenant-supplied slow or huge remote dependency stalls shared process | No remote fetch in the server; no shared lock across I/O | GHSA-4q5v; CVE-2026-53716 |
| D12 | Missing config makes proxies fail closed with HTTP 500 for all traffic | Consumer chooses bootstrap policy; library never withdraws a served resource implicitly | Envoy extension docs; `CKO@b008a6c: design/002-ecds-rule-distribution.md:112-117` |

Elevation of privilege

| # | Threat | Mitigation | Source |
|---|---|---|---|
| E1 | Server compromise yields API credentials of every connected gateway | Dedicated audience or mTLS (section 2) | Kubernetes docs; `kuma@6d104cc: pkg/xds/auth/k8s/authenticator.go:67-71` (same exposure) |
| E2 | Server compromise yields code execution in every proxy (Wasm, dynamic modules) | Digest pinning by an authority separate from the serving replica; minimal server privileges; isolate serving from writing | `envoy@b45fd5c: …/threat_model.rst:150`; `CKO@b008a6c: design/002-ecds-rule-distribution.md:174-178` |
| E3 | Tenant object causes the operator to grant its own identity or secrets | Validate tenant-authored objects against controller-owned names and identities | GHSA-gmx8 |
| E4 | Server's ServiceAccount is over-privileged | Only `tokenreviews` create for the library; consumer scopes the rest | `CKO@b008a6c: SECURITY_AUDIT.md:161-178` |
| E5 | Path- or method-based deny rule bypassed by non-canonical input | Allow-list of exact methods; grpc-go >= 1.79.3 | CVE-2026-33186 |
| E6 | Trust by source address (loopback, pod IP) | No address-based trust | CVE-2022-39388; CVE-2026-45021 |

**List 2 — Controls by owner**

Library MUST own

| Control | Rationale | Source |
|---|---|---|
| Authentication on every registered method, on by default, performed before the request body is processed | The most frequent critical defect is a method or message type left outside authentication | CVE-2026-53714; CVE-2025-64323 |
| Register only the xDS methods it implements (no unary Fetch, no unimplemented variants) | go-control-plane exposes Fetch for all types | `go-control-plane@bb8feea: pkg/server/v3/server.go:233-301` |
| TLS required for any bearer-token mode; minimum TLS 1.2 floor with TLS 1.3 default; no implicit plaintext | Tokens over plaintext are stolen credentials | `kgateway@bb9b486: api/settings/settings.go:275-277`; CVE-2026-52724 |
| TokenReview with explicit audience and verification of `status.audiences`; ServiceAccount-only identities; missing claims fail closed | Kubernetes guidance; audience-unaware reviewers | TokenReview reference; GHSA-2fvr |
| Identity taken only from the validated credential; `Node` never used for decisions | Recurring authorization-bypass root cause | CVE-2026-145237; GHSA-qxh6; CVE-2026-18677 |
| Mandatory per-request authorization callback `(identity, resource name)`, default deny, including on subscription changes | Authenticated is not authorized | CVE-2021-34824; CVE-2021-27098 |
| Reject wildcard and empty-name subscriptions unless explicitly enabled per type | Wildcard semantics hand the decision to "site-specific business logic" | xDS protocol |
| Uniform status and message for unknown and unauthorized resources; fixed error strings to peers | Existence oracle and information leak | `CKO@b008a6c: internal/xds/authorize.go:378-380` |
| Panic recovery on all handlers and interceptors | One panic is a full outage in grpc-go | CVE-2026-84445; CVE-2026-145368; GHSA-5mxq |
| Explicit gRPC/HTTP/2 limits: concurrent streams, receive and send size, header list, handshake timeout, keepalive enforcement, bounded age with jitter | grpc-go defaults are unlimited or very large | `grpc-go v1.85.0: server.go:189-192`; `internal/transport/defaults.go:48` |
| Bounded, success-only authentication cache with hashed keys; concurrency limit and timeout on TokenReview | Amplification against the API server and cache exhaustion | `CKO@b008a6c: SECURITY_AUDIT.md:73-93,182-199` |
| Bounds on every client-supplied string; one pending update per stream; write deadlines | Memory and slow-reader exhaustion | `CKO@b008a6c: internal/xds/server.go:674-698`; `internal/xds/listener.go:90-97` |
| Never log or label with tokens, headers, contexts or payloads | Tokens in logs | GHSA-xr7q; CVE-2023-29002 |
| Never serialize "no resource" as an empty response; server-owned version and nonce state | Accidental removal and forced resends | `CKO@b008a6c: design/002-ecds-rule-distribution.md:78` |
| No reflection, channelz, admin, pprof or debug xDS types | Debug surfaces repeatedly bypass authorization | CVE-2026-31838; CVE-2026-145238 |
| Minimum dependency versions (grpc-go >= 1.84.0 or patched 1.82.2/1.83.2, x/net >= 0.60.0, Go >= 1.26.9/1.27.2) and a stated advisory-tracking policy | Transport fixes land frequently | Section 6 table |
| Insecure modes only through explicitly named options that warn at startup | Misconfiguration must be visible | `kgateway@bb9b486: …/controlplane.go:393,410` |

Library SHOULD offer as an option

| Control | Rationale | Source |
|---|---|---|
| mTLS authenticator for SPIFFE/Istio workload certificates with trust-domain and exactly-one-URI-SAN checks, and a reloadable root pool | Removes token replay; no pod-template change in a mesh | `istio@a68857f: pkg/spiffe/spiffe.go:319-353`; X509-SVID |
| Pod-bound token check (pod UID/name from `user.extra`) and per-pod quotas | Narrows a stolen ServiceAccount token to one pod | `envoy-gateway@4b0f61c: …/tokenreview.go:62-73`; `CKO@b008a6c: internal/xds/auth.go:313-315` |
| Periodic revalidation of open streams, maximum stream lifetime with jitter, immediate revoke API | Bounded revocation latency | `CKO@b008a6c: internal/xds/auth.go:497-591` |
| Authorization staleness bound that fails closed | Informer caches go stale silently | `CKO@b008a6c: internal/xds/limits.go:69-72` |
| Per-source failure limiter and per-identity, per-namespace stream and response budgets | Noisy neighbours and floods | `CKO@b008a6c: internal/xds/auth_limiter.go`; `internal/xds/server.go:337-359,759-774` |
| Certificate and CA hot reload (`GetCertificate` / `GetConfigForClient`) with expiry metrics | Rotation without restart; CA overlap | `envoy-gateway@4b0f61c: internal/crypto/cert_load.go:49-56`; `CKO@b008a6c: internal/xds/listener.go:157-167` |
| Hook to supply a `*tls.Config` policy (platform profiles, FIPS) with validation of the floor | OpenShift profiles, FIPS builds | openshift/api TLS profile types; Go FIPS 140-3 |
| Offline JWT validation as explicit opt-in with bounded JWKS fetch and maximum token age | Lower API-server load at the cost of revocation | Kubernetes docs; CVE-2026-145370 |
| NACK backoff and a consumer-visible NACK/ACK signal | Hot loops; ACK is not health | `CKO@b008a6c: design/002-ecds-rule-distribution.md:80-82` |
| Structured audit events and bounded metrics | Repudiation | Section 9 |
| Validator for `RemoteDataSource` shape (digest present, https, no userinfo) | Common consumer mistake | `envoy@b45fd5c: api/envoy/config/core/v3/base.proto:618`; CVE-2026-53716 |
| SDS serving so secrets are delivered in redaction-annotated types instead of inside extension configs | Extension configs are not redacted | `envoy@b45fd5c: …/tls/v3/secret.proto:27,31`; `…/wasm/v3/wasm.proto:181` |
| Unix-domain-socket listener mode with enforced file mode | Node-local deployments | `cilium@282a118: pkg/envoy/xds_server.go:287-305`; CVE-2026-49445 |

Consumer's responsibility

| Control | Rationale | Source |
|---|---|---|
| The identity-to-resource mapping and its source of truth | Only the consumer knows which gateway owns which resource | `CKO@b008a6c: internal/xds/authorize.go:94-96` |
| Choice of token audience and how the proxy obtains the token (pod template, mesh token, or mTLS) | Depends on who owns the proxy Deployment | Section 2 |
| RBAC on attachment objects and on pod creation in gateway namespaces; cross-namespace consent model | Attachment and pod-create are privileged | `CKO@b008a6c: internal/xds/authorize.go:288-294`; Gateway API security model |
| NetworkPolicy and CNI support | Defence in depth outside the process | Kubernetes multi-tenancy |
| What goes into payloads (secrets, fetch URLs), digest pinning, egress allow-lists for proxies | The library does not interpret payloads | `CKO@b008a6c: design/002-ecds-rule-distribution.md:100-102` |
| Proxy admin-interface exposure and `/config_dump` access | Outside the server | `envoy@b45fd5c: docs/root/operations/admin.rst:18` |
| Proxy bootstrap/failure policy when no config is available | Availability versus enforcement trade-off | `CKO@b008a6c: design/002-ecds-rule-distribution.md:112-117` |
| Certificate issuance, CA custody and rotation schedule | Deployment-specific PKI | `CKO@b008a6c: design/002-ecds-rule-distribution.md:106` |
| Payload validation, acceptance authority and cross-replica consistency | Content semantics belong to the consumer | `CKO@b008a6c: design/002-ecds-rule-distribution.md:48-56` |
| The server pod's ServiceAccount RBAC beyond TokenReview, resource limits, replicas, separation of serving from writing | Deployment decisions | `CKO@b008a6c: design/002-ecds-rule-distribution.md:174-178` |
| Any debug or profiling endpoint, on a separate authenticated listener | Must be a deliberate act | Section 4 |
| Tenancy model (soft or hard) and whether one instance may serve mutually hostile tenants | Risk acceptance | Kubernetes multi-tenancy |

### Inferences
- The MUST list is the set of controls whose absence produced a published advisory in at least one comparable system; the SHOULD list is the set where the right setting depends on topology; the consumer list is everything that requires knowledge the library cannot have.
- The single highest-leverage decision still open is the default authentication mode: API-server-audience token (works everywhere, replayable), mesh token (replayable to the mesh CA), dedicated audience (needs pod-template ownership), or mesh mTLS (no replay, mesh-specific).

### Gaps
- Recommended numeric defaults for header-list size and keepalive enforcement are not evidenced by measurement against Envoy.
- Delta xDS and ADS were not analysed for their additional threats (per-resource authorization on multi-resource streams, removed-resources semantics).
- OWASP and NIST guidance were not used beyond locating SP 800-204A.
