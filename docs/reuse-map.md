# Reuse map for the common ECDS server library

**Summary:** This document says, for each part of the library, which code to copy, which patterns to learn without copying, and what to avoid, with the licence of each source. CKO's generic serving-plane files are copied, because [ADR-0001][a1] decides an extraction; every other project is a source of patterns, with two small exceptions that can be adapted.

**This covers:** the reading rules, ten library areas (listener, authentication, authorization, delivery, limits, metrics and readiness, certificates, attachment, test kit, release process), licences and attribution, a list of anti-patterns with their consequences, and conflicts between the notes and the ADRs. An addendum at the end covers sources for secrets (SDS).

---

## 1/14 — How to read this map: "copy" means CKO, "learn" is the default for everyone else

**Four actions.**

| Action | Meaning |
| --- | --- |
| **copy** | Move the file or the lines, keep the copyright header, keep the tests green, then generalise. |
| **adapt** | Take a small piece and rewrite it to fit; record the origin in the file header. |
| **learn** | Read it for the design idea. Copy no code and no close paraphrase. |
| **avoid** | A counter-example. Section 13 gives the consequence it had. |

**The rule for CKO.** Every file-level "copy" for CKO follows [ADR-0001][a1], which decides to extract CKO's `internal/xds` package. The same ADR asks for a mechanical move of the files classified generic first, with their tests green, before any behaviour changes.

**The rule for every other project.** The default is "learn". The action is "adapt" only where the notes show a specific piece that is small, self-contained and Apache-2.0. Two pieces qualify: Kuma's panic-recovery interceptors (section 2) and Envoy Gateway's per-handshake TLS reload (section 8).

**Why "learn" and not "copy" for Istio.** The Istio notes label many findings [COPY]. That verdict is about the idea: the same notes say Istio's shared layer imports Istio packages and "is not a dependency-free library" (`istio@a68857f046: pkg/xds/server.go:27-30`, [Istio §1][istio]).

**Requirement IDs.** IDs such as `TRN-17` point to [requirements.md](requirements.md).

**References.** Each source cell keeps the notes' own form, `project@commit: path:line` or a URL. A bare CKO path means `cko@537838d:`, as in the CKO notes. Sizes of CKO files are non-test line counts from [CKO §1][cko].

**Licences.** The licence column gives the licence the notes record ([Prior Q4][prior]). "Not recorded" means the notes do not state the licence of that source. No legal review was done.

**Personal repositories.** A few small sources are personal GitHub repositories. This document names them by repository name only and omits the owner handle; the full paths are in [Prior Q1 and Q4][prior].

**Recap:** Copy from CKO, learn from the rest, adapt two small Apache-2.0 pieces, and copy nothing from BUSL-1.1 or unlicensed code.

---

## 2/14 — Listener and transport hardening: copy CKO's listener without its asset route, and add stream panic recovery

| Source | Action | What exactly | Licence |
| --- | --- | --- | --- |
| `cko@537838d: internal/xds/listener.go` (1,260 lines) | copy | TLS listener, HTTP/2 hardening, pre-body admission, request framing, write deadlines, connection pools. Leave out the asset handler (`listener.go:1168-1260`), the "protected" pool rank for module downloads (`listener.go:229-234`, `listener.go:1035-1048`) and the `internal/assets` import (`listener.go:49`). | Apache-2.0 |
| `cko@537838d: internal/xds/server.go` (1,138 lines), `server.go:229-246` and `server.go:413-552` | copy | The hand-written service descriptor with one stream method, the stream interceptor that closes a stream with a cause, the cause-to-status table, the admission check and the first-request deadline. | Apache-2.0 |
| `cko@537838d: internal/xds/server.go:57-62`, `server.go:73-80`, `server.go:707-709` | adapt | Concept leaks to rename while copying: "Engine key" naming, the `resourceNamePrefix` check, and the `podStreamCap` "Gateway pod" wording. | Apache-2.0 |
| `kuma@6d104cc: pkg/dp-server/server/recovery.go:16-52` | adapt | Unary and stream recovery interceptors that turn a panic into a gRPC error. The file is 57 lines and imports only the standard library and grpc-go (checked in the clone). CKO has no stream-level recovery, so `TRN-17` needs new code. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/grpc/grpc.go:132-183` | learn | Classify expected disconnects (EOF, `Canceled`, `DeadlineExceeded`, GOAWAY or RST_STREAM with NO_ERROR) apart from internal errors. The file imports Istio packages, so do not copy it. | Apache-2.0 |
| `istio@a68857f046: pkg/xds/server.go:62-106, 132-162, 221-294` | learn | The interface split between connection, stream loop and watcher. Do not depend on the package. | Apache-2.0 |
| `istio@a68857f046: pkg/keepalive/options.go:33-39, 69-77` | learn | Keepalive with `MinTime = Time/2`, so client pings are not answered with GOAWAY. Relevant only if the library uses grpc-go's own transport. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/bootstrap/server.go:715-773` | learn | Shutdown order: graceful stop, forced stop after a bound, recover if the graceful stop panics. | Apache-2.0 |
| `envoy-gateway@4b0f61cdba: internal/xds/runner/runner.go:75,128-131` | learn | Keepalive enforcement and a randomised `MaxConnectionAge` around the server. | Apache-2.0 |
| `grpc-go v1.85.0: server.go:189-192`; `internal/transport/defaults.go:48` | learn | The defaults an unconfigured server gets, so each one is set explicitly. See the table in [Sec §6][sec]. | Not recorded |
| `gcp@v0.15.0: pkg/test/server.go:21-118` | avoid | The only server helper in go-control-plane: plaintext, `MaxConcurrentStreams(1000000)`. It is a test helper, not a template. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/bootstrap/server.go:797-806, 843-853` | avoid | Unary interceptors only, so nothing recovers on the stream path; gRPC reflection registered on both servers (`server.go:805, 852`). | Apache-2.0 |
| `kuma@6d104cc: pkg/dp-server/server/server.go:34, :71`; kubewaf `internal/dataplane/ecds/server.go` at `6d4cabc1` | avoid | `MaxConcurrentStreams` set to 1,000,000. kubewaf also serves in plaintext with no callbacks. | Apache-2.0 |
| `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:371` | avoid | `MaxRecvMsgSize` set to `math.MaxInt32`. | Apache-2.0 |
| Contour `internal/xds/server.go#L24-L45` at `86bd3ae1` | learn | The smallest wiring of a go-control-plane server with TLS options. It has none of the hardening, so there is nothing to copy. | Apache-2.0 |
| Emissary `pkg/ambex/main.go#L214-L217` at `1d2efd69` | avoid | An ADS server started with a bare `grpc.NewServer()`. | Apache-2.0 |
| `cilium@282a118: pkg/envoy/xds_server.go:287-305` | learn | A Unix-domain-socket listener with mode 0660 and the proxy's group. Out of scope now; relevant only if a socket mode is ever added. | Apache-2.0 |

Notes for this area:

- **The asset route is an open question.** The CKO notes say a library "must either keep a generic 'other HTTP handler' slot or drop HTTP/1.1 dispatch" ([CKO §13][cko]). [ADR-0008][a8] drops asset serving from the library's listener in the first release, and it does not say whether the ALPN `http/1.1` dispatch stays. See section 14.
- **Why CKO's listener is not built from grpc-go options.** CKO serves gRPC through `golang.org/x/net/http2.Server` and `grpc.Server.ServeHTTP`, so grpc-go's keepalive and stream options do not apply there (`CKO@b008a6c: internal/xds/listener.go:180-196,421`, [Sec §6][sec]).
- **Quirks that the copied code already handles.** `x/net/http2` applies `http.Server` timeouts as per-stream deadlines, so CKO drops them for HTTP/2 (`listener.go:423-430`); under `ServeHTTP` a write deadline must wrap the `ResponseWriter` (`listener.go:545-549`). These are verified in CKO comments only, not in upstream source ([CKO §3][cko]).

**Recap:** The listener and the stream-close machinery are copied from CKO; panic recovery is the one transport control that CKO lacks, and Kuma's two interceptors are small enough to adapt.

---

## 3/14 — Authentication: copy CKO's TokenReview authenticator into the Kubernetes package, and make the audience mandatory

| Source | Action | What exactly | Licence |
| --- | --- | --- | --- |
| `cko@537838d: internal/xds/auth.go` (666 lines) | copy | TokenReview authenticator, success-only cache with hashed keys, cache bound from the token's `exp`, stream registry, revalidation loop, close causes. It goes to the Kubernetes package of [ADR-0012][a12]. | Apache-2.0 |
| `cko@537838d: internal/xds/auth.go:292-306`, `auth.go:522`, `auth.go:586` | adapt | Three changes while copying: the audience becomes mandatory ([ADR-0006][a6]); the ServiceAccount identity becomes the authenticator's output behind an interface; the calls to `AuthzIndex.RefreshAll` and `Authorize` become the consumer's decision. | Apache-2.0 |
| `cko@537838d: internal/xds/auth_limiter.go` (185 lines) | copy | Per-source failed-authentication token bucket with provisional permits, bounded bucket map and overflow bucket. | Apache-2.0 |
| `cko@537838d: internal/xds/server.go:274-335`, `server.go:1124-1138` | copy | Authentication slots and review permits; bearer parsing (one header, `Bearer` scheme, bounded length). | Apache-2.0 |
| `cko@537838d: internal/controller/xds_tokenreview_test.go:33-37` | adapt | The envtest that records how a real API server answers TokenReviews for a pod-bound token, a garbage token and a deleted pod's token. | Apache-2.0 |
| `istio@a68857f046: security/pkg/server/ca/authenticate/kubeauth/kube_jwt.go:109-146, 170-185` | learn | TokenReview with a dedicated audience, the group `system:serviceaccounts` and a 4-part username. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/bootstrap/server.go:389-422` | learn | An ordered authenticator chain where the first success wins. The library ships one authenticator first. | Apache-2.0 |
| `istio@a68857f046: pkg/security/authentication.go:54-61` | learn | One generic failure text to the peer; details in the server log only. | Apache-2.0 |
| `istio@a68857f046: security/pkg/server/ca/authenticate/cert_authenticator.go:56-87`; `istio@a68857f: pkg/spiffe/spiffe.go:319-353` | learn | For the later mutual-TLS authenticator: identities from the URI SANs that `crypto/x509` parsed on the verified leaf; exactly one URI SAN; root pool chosen by trust domain. | Apache-2.0 |
| `istio@a68857f046: security/pkg/server/ca/authenticate/xfcc_authenticator.go:43-56, 81-94`; `pkg/security/authentication.go:28-52`; `pilot/pkg/features/security.go:36-37` | avoid | Header-based identity trusted from loopback; a plaintext path that yields no caller and no error; a switch that detaches authentication. | Apache-2.0 |
| `envoy-gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:37-76`; `jwtinterceptor.go:47-125` | learn | TokenReview with a dedicated audience, the pod name read from `user.extra` with a guard for a missing entry (`tokenreview.go:66`), and both stream and unary interceptors after CVE-2026-53714. | Apache-2.0 |
| `kgateway@bb9b486: pkg/kgateway/setup/authn.go:10-11, :23`; `controlplane.go:372-389` | learn | A stream interceptor with the dedicated audience `kgateway`. It imports Istio's authenticator packages, which the library must not do. | Apache-2.0 |
| `kuma@6d104cc: pkg/xds/auth/interfaces.go:11-15`; `pkg/xds/auth/callbacks.go:47, :132, :200` | learn | An authentication interface. It is bound to Kuma's resource model, so it is a design reference, not a dependency. | Apache-2.0 |
| `kuma@6d104cc: pkg/xds/auth/k8s/authenticator.go:67-71` | avoid | TokenReview without `spec.audiences`, so the API-server audience is accepted. CKO does the same by default today. | Apache-2.0 |
| `apiserver v0.37.2: pkg/authentication/token/cache/cached_token_authenticator.go:78-82,112-119` | learn | The reference cache design: keys by HMAC-SHA-256 with a random key, errors not cached, concurrent lookups de-duplicated, a sized cache. | Not recorded |
| SPIRE `pkg/agent/endpoints/endpoints.go#L125-L136` at `7b3b507a` | learn | Unix-socket peer credentials plus workload attestation. A different trust model; not usable for a network listener. | Apache-2.0 |
| step-sds `sds/service.go#L57-L75, #L251-L262` at `5b41bf91` | learn | A request check of the TLS peer against an authorized identity or fingerprint. | Apache-2.0 |
| Consul `agent/xds/server.go#L311-L338` at `f0d9b47d` | avoid | ACL-token authentication. Ideas only; the source is BUSL-1.1 and must not be copied or closely paraphrased. | BUSL-1.1 |

Notes for this area:

- **The recipe converges.** Four projects use the same recipe: ServiceAccount token, TokenReview, then bind the token's identity to what the proxy may request ([Prior Q2][prior] Inferences).
- **The dedicated audience is the difference.** Istio, kgateway and Envoy Gateway use an audience of their own, delivered by a projected volume they inject into the pod template; a third-party server cannot do that without touching the pod template ([Sec §2][sec]).
- **The cache key.** CKO keys by SHA-256 of the token and audience (`cko@537838d: internal/xds/auth.go:319-322`). The API server uses a keyed hash "to prevent precomputation and length extension attacks" ([Sec §4][sec]). The notes give this as a reference design, not as a recommendation.

**Recap:** CKO's authenticator, cache, limiter and revalidation loop move as they are; the interface, the mandatory audience and the later mutual-TLS rules come from the ADRs and from Istio's and Envoy Gateway's published fixes.

---

## 4/14 — Authorization: copy CKO's request path, leave CKO's Engine model in CKO

| Source | Action | What exactly | Licence |
| --- | --- | --- | --- |
| `cko@537838d: internal/xds/server.go:573-755`, `server.go:785-827` | copy | Request validation, one named resource per stream, authorization of every message, node pinning and overwrite, registration after authorization, fixed statuses. | Apache-2.0 |
| `cko@537838d: internal/xds/authorize.go` (595 lines) | learn | It stays in CKO, because it holds the Engine, Gateway and Pod model ([ADR-0007][a7]). Learn its shape: the five calls the server makes, the staleness bound (`authorize.go:378-392`), the revoke callback (`authorize.go:89-92`), the revocation counter (`authorize.go:109-115`). | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/xds/auth.go:43-91` | learn | Bind the verified identity to what the client claims, store it once (`auth.go:60`), and bind every client-supplied scope attribute to the credential (`auth.go:55-59, 65-74`). | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/xds/sds.go:245-324`; `pilot/pkg/credentials/kube/secrets.go:198-231` | learn | A consumer-side pattern: same-namespace access plus a Kubernetes SubjectAccessReview, with authorization before the cache lookup (`sds.go:139, 151-158`). | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/model/push_context.go:2251-2275` | learn | Authorize each requested ECDS resource name against the client identity. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/xds/xdsgen.go:95-106` | avoid | An unknown type URL falls through to another generator. A narrow library rejects type URLs it does not serve. | Apache-2.0 |
| `kgateway@bb9b486: pkg/krtcollections/uniqueclients.go:170-171, :263-270, :710-713` | learn | The proxy's role comes from the authenticated namespace and ServiceAccount, not from node metadata; unary fetches are refused when authentication is on. | Apache-2.0 |
| `envoy-gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:62-73` | learn | The token's pod name must equal the node ID. The library goes further and never reads the node. | Apache-2.0 |
| diderot `server.go#L444-L475` at `2f8065ae` | learn | A consumer interface per stream, type and resource name, which is a natural place for per-resource authorization. | BSD-2-Clause |
| `kuma@6d104cc: pkg/kds/server/tenant_callback.go:17-55` | learn | Tenancy as a callback in the chain. | Apache-2.0 |
| `gcp@v0.15.0: pkg/cache/v3/simple.go:448,631-638`; `pkg/cache/v3/status.go:26-43` | avoid | The stock node hash returns the client's node ID, so the client chooses its snapshot. The library overwrites the node first. | Apache-2.0 |
| kubewaf `internal/dataplane/ecds/server.go` at `6d4cabc1` | avoid | A constant hasher so "every Envoy shares one snapshot". | Apache-2.0 |
| Consul `agent/xds/delta.go#L203-L215` at `f0d9b47d` | avoid | ACL recheck on every request and response. The idea matches `AUZ-02`; the code is BUSL-1.1 and must not be copied. | BUSL-1.1 |

**Recap:** The path from a verified identity to a resource name is copied from `server.go`; the mapping itself is consumer code, and the other projects show which bindings were missing when their advisories were published.

---

## 5/14 — Delivery, tags and NACK retry: copy CKO's store and delivery records, replace one function pair with the tag carrier

| Source | Action | What exactly | Licence |
| --- | --- | --- | --- |
| `cko@537838d: internal/xds/delivery.go` (172 lines) | copy | Per-proxy delivery records and their bounded LRU. No change needed. | Apache-2.0 |
| `cko@537838d: internal/xds/store.go` (521 lines) | copy | Tagged snapshot store on `SnapshotCache`, leases, the wire-version format, lazy rendering through a custom resource type. | Apache-2.0 |
| `cko@537838d: internal/xds/store.go:113-154` | adapt | The one hard coupling: the function pair that decodes a Wasm filter and appends the tag to `VmId`. It becomes the consumer's tag carrier ([ADR-0004][a4]). | Apache-2.0 |
| `cko@537838d: internal/xds/store.go:32`, `:40`, `:42`, `:499`, `:505-513`, `:519-521` | adapt | Remove while copying: the Wasm proto import, `k8s.io/apimachinery/pkg/types`, the `internal/ecds/render` import, the prefix `"coraza.waf."`, the `Snapshot` fields `EngineName`, `EngineUID` and `RuleSetHash`, and the `ResourceName` delegation. | Apache-2.0 |
| `cko@537838d: internal/xds/server.go:573-668`, `server.go:829-1045` | copy | The rejection path: park, ignore stale and repeated rejections, advance the tag, arm the timer, reset the stream, pick the lease on resubscribe, normalise ACKs. | Apache-2.0 |
| `cko@537838d: internal/ecds/render/render.go`, `render/size.go` | learn | They stay in CKO: rendering, content hashing and size budgeting are consumer work. | Apache-2.0 |
| `gcp@v0.15.0: pkg/server/sotw/v3`, `pkg/cache/v3`, `pkg/resource/v3` | learn | Imported as a dependency and hidden behind the library's API ([ADR-0003][a3]). Nothing is copied. | Apache-2.0 |
| `gcp@v0.15.0: pkg/cache/v3/simple.go:604-638`; `simple.go:436-443` | avoid | The cache's default answers: re-send on a rejection, an empty response for a missing name, and `ClearSnapshot` that drops open watches without notice. | Apache-2.0 |
| `kgateway@bb9b486bbd: pkg/kgateway/setup/cache_watch_policy.go:39-78, 133-141` | learn | Park a watch whose rejected version is still current, and retry from 1 s doubling to 1 min. It wraps the cache, which is the other seam; CKO rewrites the request in the callback. | Apache-2.0 |
| `cilium@282a1186b9: pkg/envoy/xdsnew/design.md:5-8,20-24`; `pkg/envoy/xdsnew/cache.go:39-51` | learn | A different policy on the same cache: keep an "accepted" view and roll back on a rejection. | Apache-2.0 |
| `istio@a68857f046: pkg/xds/server.go:353-453, 464-488` | learn | Nonce-based ACK detection, rejection by `error_detail`, the nil guard for a rejection without prior state (`server.go:363-372`), and recording the nonce only after a successful send. | Apache-2.0 |
| `envoy-gateway@4b0f61cdba: internal/xds/cache/snapshotcache.go:256,379` | learn | Read `error_detail` in the callbacks to count and log. No retry policy. | Apache-2.0 |
| `kuma@6d104cc: pkg/xds/server/callbacks/nack_backoff.go:19-46` | avoid | A fixed sleep before the next response. It re-sends identical content. | Apache-2.0 |
| `envoy-gateway@4b0f61cdba: internal/xds/cache/snapshotcache.go:42-50,144-147,172-209,293-331` | avoid | A cache wrapper that tracks nodes per stream and clears a node's snapshot on stream close; its own source calls it a "nasty wrapper hack". | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/xds/delta.go:44-150, 180-231` | avoid | A second, hand-copied receive loop for delta. | Apache-2.0 |
| `kuma@6d104cc: pkg/util/xds/v3/single_type_snapshot.go:15-30`; `pkg/util/xds/v3/callbacks_chain.go:12` | learn | A snapshot type for a server with one resource type, and a callback chain. Both expose go-control-plane types, which [ADR-0003][a3] hides. | Apache-2.0 |
| diderot `server.go#L411-L425`; `stats/server/server_stats.go#L22-L30` at `2f8065ae` | learn | A rejection is logged and reported as `IsNACK`; no retry policy. It is not built on go-control-plane. | BSD-2-Clause |
| `go-envoy-xds` (personal repository, [Prior Q1][prior]) | learn | A rejection freezes the stream, and a resync waits an initial delay that doubles up to a maximum. New, with no users recorded. | Apache-2.0 |
| `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:124-167` | learn | The client behaviour the whole tag scheme answers: exactly one resource, hash compared before build, `last_` replaced before the factory is built. | Apache-2.0 (per `envoy@b45fd5c1a6: NOTICE`, read in the clone) |

Notes for this area:

- **Five retry policies exist.** Kuma sleeps, kgateway parks and retries, CKO backs off and resets the stream, Cilium rolls back, and the personal library freezes the stream ([Prior Q2][prior] NACK table). [ADR-0005][a5] takes CKO's.
- **Two seams exist for steering the cache.** Rewriting the request in the request callback (CKO) relies on the undocumented fact that the same pointer goes to `CreateWatch`; wrapping the cache (kgateway) depends on `ConfigWatcher`, which changed in `v0.14.0` and is proposed to change again ([GCP §3][gcp] Inferences).
- **The empty response.** With Envoy's legacy mux an empty state-of-the-world response is ignored; with the unified mux, default on `main`, ECDS rejects it ([Envoy §1][envoy]). The re-send loop the GCP notes derive from it is an inference that was not reproduced.

**Recap:** `delivery.go` moves unchanged, `store.go` moves with one function pair turned into the consumer's tag carrier, and no other project's retry code is copied because each one implements a different policy on a different seam.

---

## 6/14 — Limits: copy CKO's generic fields and pools, and treat every other project's values as a warning

| Source | Action | What exactly | Licence |
| --- | --- | --- | --- |
| `cko@537838d: internal/xds/limits.go` (277 lines) | copy | The generic fields, their defaults, the zero-means-default rule and the generic validation rules. | Apache-2.0 |
| `cko@537838d: internal/xds/limits.go:31`, `limits.go:102-119`, `limits.go:222-242` | adapt | Remove while copying: the `internal/ecds/render` import, the Coraza fields `MaxDecodedDataBytes` and `MaxDataFiles`, and the message-size validation against the plugin's caps. | Apache-2.0 |
| `cko@537838d: internal/xds/limits.go:58-63`, `:132-133`, `:152-153`, `:193-194` | avoid | `MaxPendingWatches` and `MaxQueuedUpdates`: declared and defaulted, never read. Do not carry them over, and do not treat them as working limits. | Apache-2.0 |
| `cko@537838d: internal/xds/server.go:337-367` | copy | Admission caps: global, per pod, per ServiceAccount, per namespace; refusal of identities that nothing grants. | Apache-2.0 |
| `cko@537838d: internal/xds/server.go:759-774`, `server.go:1073-1122` | copy | The response budget per identity. | Apache-2.0 |
| `cko@537838d: internal/xds/listener.go:898-1095` | copy | Pools of connections without an admitted stream, per-source caps, ranked eviction. Drop the rank for module downloads with the asset route. | Apache-2.0 |
| diderot `server.go#L84-L127` at `2f8065ae` | learn | Option names and shapes for a request rate limit, global and granular response rate limits, and a maximum delta response size. | BSD-2-Clause |
| `istio@a68857f046: pilot/pkg/xds/discovery.go:110-111, 179, 645-655`; `pilot/pkg/features/tuning.go:58-75` | learn | A token bucket on new streams: a stream waits at most 1 s and then fails, so the client can try another replica. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/xds/pushqueue.go:23-119` | learn | At most one pending entry per connection, merged. Useful only if the library ever queues pushes. | Apache-2.0 |
| `envoy-gateway@4b0f61c: internal/xds/runner/runner.go:130, :165-167, :209-211` | learn | Message size, keepalive enforcement and a randomised connection age as the three limits it sets. | Apache-2.0 |
| `kuma@6d104cc: pkg/dp-server/server/server.go:34, :71`; `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:371` | avoid | A stream limit of 1,000,000 and a receive limit of `math.MaxInt32`. | Apache-2.0 |
| `istio@a68857f046: releasenotes/notes/envoyfilter-proxyversion-length.yaml` | learn | Cap the size of every user field processed on the push path (the fix capped one at 1,024 characters). | Apache-2.0 |
| Consul `agent/xds/server.go#L311-L338` at `f0d9b47d` | avoid | A session limiter. Idea only; BUSL-1.1. | BUSL-1.1 |

**Recap:** Limits are the weakest area in existing code, because two projects effectively disable the stream limit and one disables the message size limit ([Prior Q2][prior] Inferences), so CKO's values are the only ones carried over.

---

## 7/14 — Metrics and readiness: copy CKO's 17 generic families and the listener check, leave publication readiness in CKO

| Source | Action | What exactly | Licence |
| --- | --- | --- | --- |
| `cko@537838d: internal/xds/metrics.go` (494 lines) | copy | The 17 generic families, the fixed label sets (`metrics.go:258-282`, `:427-454`, `:475-482`), the nil-safe methods. | Apache-2.0 |
| `cko@537838d: internal/xds/metrics.go:64-149`; `metrics.go:100-119`, `:154-157` | adapt | Make the hard-coded `coraza_` prefix a consumer choice; leave the six Coraza families in CKO. | Apache-2.0 |
| `cko@537838d: internal/xds/listener.go:334-349`; `internal/xds/ca.go:74-80` | copy | The generic readiness check: listener bound, serving certificate loaded, CA loaded. | Apache-2.0 |
| `cko@537838d: internal/xds/deps.go` (163 lines) | adapt | Wiring only. Keep the `xds-server` check; the `xds-assets` and `xds-publication` checks and the hard-coded logger names (`deps.go:88-101`) stay in CKO or become options. | Apache-2.0 |
| `cko@537838d: internal/xds/readyz.go` (277 lines) | learn | It stays in CKO: bundled-manifest check and publication readiness are Coraza-specific. | Apache-2.0 |
| `cko@537838d: docs/content/reference/metrics-cardinality.md:42-72, 123-139` | adapt | The cardinality rules as library documentation. | Apache-2.0 |
| `istio@a68857f046: pkg/xds/monitoring.go:33-41, 67-93` | learn | Families CKO does not have: internal errors, expired nonces, write timeouts, the largest request received, send time. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/xds/monitoring.go:107-115` | learn | A response-size histogram with buckets chosen around the receive limit. | Apache-2.0 |
| `istio@a68857f046: pkg/trafficextension/monitoring.go:76-147` | learn | Publish old and new names side by side during a metric rename. Useful for CKO when the prefix changes. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/xds/ads.go:199-209` | learn | Return `Unavailable` until the server is ready, so reconnecting proxies do not receive empty config. | Apache-2.0 |
| `istio@a68857f046: pkg/xds/monitoring.go:43-65, 97-106` | avoid | Reject gauges with labels `node` and `err`: cardinality grows with the number of proxies. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/xds/debug.go:182-241`; `pilot/pkg/xds/debuggen.go:85-106, 135-179` | avoid | HTTP debug endpoints and a debug xDS type. [ADR-0009][a9] forbids any debug surface in the library. | Apache-2.0 |
| `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:48-65`; `pkg/kgateway/setup/envoy_error.go:29-41`; `pkg/kgateway/setup/cache_watch_policy.go:26-34` | learn | Authentication request counters, a gauge of active rejections (`rejects_active`), a counter of suppressed re-sends. | Apache-2.0 |
| `kuma@6d104cc: pkg/util/xds/stats_callbacks.go:105-169` | learn | Sent bytes and a "likely window depletion" counter per stream type. The file imports Kuma core packages, so do not copy it. | Apache-2.0 |
| `gateway@4b0f61c: internal/xds/cache/metrics.go:11-35` | learn | A rejection counter (`xds_nack_total`) with snapshot and stream metrics. | Apache-2.0 |
| `cilium@282a1186: pkg/envoy/xds/ack.go:668`; `pkg/envoy/xdsnew/callbacks/nack.go:105` | learn | ACK and rejection counters next to an acceptance tracker. | Apache-2.0 |
| diderot `server.go#L115` at `2f8065ae` | learn | Metrics through a stats-handler interface the consumer implements. [ADR-0009][a9] chose a fixed metric set instead. | BSD-2-Clause |

Notes for this area:

- **Stream-level metrics are the library's job.** go-control-plane has no metrics at all ([GCP §2][gcp]), and istiod's Prometheus interceptors are unary-only, so they do not cover xDS streams (`istio@a68857f046: pilot/pkg/bootstrap/server.go:798-801`).
- **Health endpoints expose only health.** A readiness port that forwarded the proxy admin API produced an advisory ([GHSA-r9pv-x3pm-4r2w](https://github.com/kumahq/kuma/security/advisories/GHSA-r9pv-x3pm-4r2w)).

**Recap:** CKO's bounded metric set and its listener readiness check are copied; Istio, kgateway and Kuma suggest a few extra families, and Istio's per-node gauges and debug surfaces are the patterns to avoid.

---

## 8/14 — Certificate and CA handling: copy the expiry reporting, rewrite the CA loader so it reloads

| Source | Action | What exactly | Licence |
| --- | --- | --- | --- |
| `cko@537838d: internal/xds/certexpiry.go` (210 lines) | copy | Expiry gauges for the leaf and the CA chain, the verified gauge, the warning window and the error once expired. | Apache-2.0 |
| `cko@537838d: internal/xds/ca.go` (80 lines) | adapt | A lazy CA loader that caches the first valid read: "Rotation still needs a restart" (`ca.go:28-31`). [ADR-0008][a8] requires CA reload without restart, so the caching rule changes. | Apache-2.0 |
| `cko@537838d: internal/xds/listener.go:284-299`, `listener.go:810-892` | adapt | Leaf reload and the retry while files are missing. Replace the controller-runtime `certwatcher` import (`listener.go:47`) with a small file watcher or the standard library ([ADR-0012][a12]). | Apache-2.0 |
| `envoy-gateway@4b0f61c: internal/crypto/cert_load.go:49-56` | adapt | Rebuild the `tls.Config`, certificate and CA pool, inside `GetConfigForClient` on each handshake. The file is 88 lines, imports only the standard library and carries an SPDX header (checked in the clone). | Apache-2.0 |
| `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:402-407` | learn | A certificate watcher through `GetCertificate`, as CKO does. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/bootstrap/server.go:821-841` | learn | A TLS config with `VerifyClientCertIfGiven` and a custom peer verification. The library defaults to TLS 1.3 and decides explicitly whether certificate-less clients are allowed. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/xds/sds.go:221-243` | learn | Check certificates for expiry and validity window, and only record a metric and a log on failure. | Apache-2.0 |
| [openshift/api `config/v1/types_tlssecurityprofile.go`](https://github.com/openshift/api/blob/master/config/v1/types_tlssecurityprofile.go) | learn | The four TLS profiles a platform can impose. They are the reason for the `*tls.Config` hook. | Not recorded |
| [Go FIPS 140-3](https://go.dev/doc/security/fips140) | learn | In FIPS mode `crypto/tls` does not negotiate anything that is not approved, so the floor check must accept a stricter config. | Not applicable (documentation) |
| [Contour gRPC TLS how-to](https://projectcontour.io/docs/main/grpc-tls-howto/) | learn | Client and server certificates from one shared CA, as a reference for the later mutual-TLS mode. | Apache-2.0 |
| controller-runtime `certwatcher` | avoid | In the core packages only: it is the generic code's single controller-runtime import. `certwatcher.New` also rejects missing files, which is why CKO defers its creation (`cko@537838d: internal/xds/listener.go:810-814`). | Not recorded |

Notes for this area:

- **Leaf reload is not CA rotation.** CKO's design says "leaf certificate reload alone is not seamless CA rotation", and overlapping trust is follow-up work there (`cko@537838d: design/002-ecds-rule-distribution.md:106`).
- **The CA is also in the proxy config.** The same CA source feeds listener readiness and the proxy-side fragment (`cko@537838d: internal/xds/listener.go:160-167`), so a CA change reaches proxies only when the consumer re-renders its attachment.
- **A renderer that regenerates the CA breaks the pinned bundle.** GitOps renderers regenerate CKO's chart-made self-signed CA on every render (`cko@537838d: docs/content/reference/helm-values.md:106-108`).

**Recap:** Expiry reporting is copied, the CA loader and the certificate watcher are rewritten, and Envoy Gateway's per-handshake reload is the one outside piece small enough to adapt.

---

## 9/14 — Attachment fragments: adapt CKO's `config_discovery` builder, and write no wrapper for any control plane

| Source | Action | What exactly | Licence |
| --- | --- | --- | --- |
| `cko@537838d: internal/controller/engine_controller_envoyfilter.go:365-462` | adapt | The `config_discovery` block and the `google_grpc` service with file-based token and inline CA. This file is outside `internal/xds`, so it is adapted into a new builder, not moved. | Apache-2.0 |
| `cko@537838d: internal/controller/engine_controller_envoyfilter.go:464-479` | adapt | Conversion of typed protos through protojson with proto field names, for a deterministic generic form. | Apache-2.0 |
| `cko@537838d: internal/controller/engine_controller_envoyfilter.go:166-231`, `:242-248` | learn | The Istio `EnvoyFilter` wrapper: `HTTP_FILTER` patch before the router, `targetRefs`, annotations, and the refusal to render without a target. It stays in CKO and becomes the documented worked example ([ADR-0010][a10]). | Apache-2.0 |
| `cko@537838d: internal/controller/engine_controller_envoyfilter.go:189-204`, `:303-363` | learn | The module fetch cluster. Wasm-specific; it stays in CKO. | Apache-2.0 |
| `go-control-plane@bb8feea8b6: envoy/config/core/v3/config_source.pb.go:762-774` | learn | The generated Go types the builder fills (`ConfigSource`, `DefaultConfig`, `ApplyDefaultConfigWithoutWarming`, `TypeUrls`). Imported, not copied. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/networking/core/extension/extensionfilter.go:112-123, 143-153` | learn | Declare a safe fallback type (RBAC) in `type_urls` next to the real filter type. | Apache-2.0 |
| `istio@a68857f046: pkg/trafficextension/convert.go:128-196` | learn | A deny-all or allow-all RBAC filter as placeholder when the real config cannot be built. A third party gets the same effect with `default_config`. | Apache-2.0 |
| `kuma@6d104cc: pkg/xds/bootstrap/template_v3.go:367-382` | learn | A second production use of `google_grpc` with `envoy.grpc_credentials.file_based_metadata` reading a token file. | Apache-2.0 |
| `istio@a68857f046: pilot/pkg/security/model/authentication.go:96-128, 142-165`; `tools/packaging/common/envoy_bootstrap.json:766-800` | learn | For the later `envoy_grpc` form and SDS: an `SdsSecretConfig` with `api_type: GRPC`, `envoy_grpc` and `set_node_on_first_message_only`, and the `sds_config` shape for the workload certificate. | Apache-2.0 |
| `istio@a68857f046: manifests/charts/istio-control/istio-discovery/files/injection-template.yaml:455-456, 509-515` | avoid | The `istio-token` (audience `istio-ca`) as a third-party credential: istiod's CA accepts that audience, so the replay target moves to istiod. | Apache-2.0 |
| `gateway@4b0f61c: api/v1alpha1/envoypatchpolicy_types.go:92`; `kuma@6d104cc: pkg/plugins/policies/meshproxypatch/api/v1alpha1/meshproxypatch.go:26-38` | learn | Two raw-patch APIs that can express the same fragment. Both are untested for this use, so the library ships no wrapper for them. | Apache-2.0 |
| `cilium@282a1186: pkg/k8s/apis/cilium.io/v2/cec_types.go:74-79`; `cilium-proxy@0c9c33f: envoy_build_config/extensions_build_config.bzl:11` | learn | A whole-resource API that could carry the fragment, on a proxy build where `file_based_metadata` is commented out. | Apache-2.0 for `cilium/cilium`; not recorded for `cilium/proxy` |
| Kuadrant `internal/controller/istio_extension_reconciler.go#L43, #L119` at `e014132a`; `gateway@4b0f61c: internal/wasm/httpserver.go:26, :35, :62` | learn | How two other operators inject a filter through the host control plane and serve the module themselves. Asset serving stays with the consumer. | Apache-2.0 |
| built-on-envoy `extensions/manifest.schema.json#L279-L315` at `97761dbb` | learn | A manifest schema that lets a filter entry carry `config_discovery`; its ECDS is file-based, not a gRPC server. | Apache-2.0 |

Notes for this area:

- **Only one wrapper is proven.** Istio `EnvoyFilter` works and is proven by CKO; Envoy Gateway, Kuma and Cilium are "the API can express it", not "it works" ([Use §1][use] Gaps).
- **`EnvoyFilter` caveats to repeat in the documentation.** Always scope with `targetRefs`; "the behavior is undefined if multiple EnvoyFilter configurations conflict with each other" ([EnvoyFilter reference](https://istio.io/latest/docs/reference/config/networking/envoy-filter/), [Istio §6][istio]).
- **What bypassing the Istio agent costs.** No remote-to-local Wasm rewrite, no pull-secret handling and no automatic RBAC substitution on fetch failure ([Istio §6][istio] Inferences).

**Recap:** The fragment builder is adapted from one CKO controller file; every wrapper stays outside the library, and Istio's and Kuma's code confirm the same credential mechanism.

---

## 10/14 — Test kit: copy CKO's client model, abuse harness and fixtures, and learn the real-Envoy driver from go-control-plane

| Source | Action | What exactly | Licence |
| --- | --- | --- | --- |
| `cko@537838d: internal/xds/proxymodel_test.go` (1,165 lines, 19 tests) | copy | The Envoy ECDS client model and its convergence scenarios. Generalise `apply`, which decodes a Wasm filter (`proxymodel_test.go:158-167`), and the Wasm code-cache model (`proxymodel_test.go:201-257`). | Apache-2.0 |
| `cko@537838d: internal/xds/admission_test.go` (1,135 lines, 18 tests) | copy | The transport abuse harness with the raw HTTP/2 client (`admission_test.go:98`): bodies before authentication, one-byte frames, oversize, slow request, stalled readers. | Apache-2.0 |
| `cko@537838d: internal/xds/listener_test.go:61-98`; `internal/xds/server_test.go:80-150`, `:171-172` | copy | The loopback TLS listener fixture, the stack with a fake TokenReview that can reject or delay, and the gRPC client fixture of the production listener. | Apache-2.0 |
| `cko@537838d: internal/xds/request_test.go`, `peer_limits_test.go`, `server_test.go`, `store_test.go`, `delivery_test.go`, `auth_test.go`, `auth_limiter_test.go`, `certexpiry_test.go`, `ca_test.go`, `metrics_test.go`, `limits_test.go`, `listener_test.go` | copy | The tests move with the files they test, and stay green through the mechanical move ([ADR-0001][a1]). | Apache-2.0 |
| `cko@537838d: internal/xds/authorize_test.go`, `readyz_test.go` | learn | They stay in CKO with the files they test. | Apache-2.0 |
| `gcp@v0.15.0: pkg/test/main/main.go:71-157` | learn | An end-to-end driver that starts a real `envoy` binary and pushes snapshots, with flags for TLS and for extension configs. A model for the real-Envoy matrix of [ADR-0011][a11]. | Apache-2.0 |
| `gcp@v0.15.0: pkg/client/sotw/v3/client.go:39-51,75,124-133` | learn | A programmatic state-of-the-world client with `Ack` and `Nack(message)`. It is an ADS client, so it does not replace the ECDS model. | Apache-2.0 |
| `gcp@v0.15.0: pkg/test/resource/v3/resource.go:573` | learn | `MakeExtensionConfig`, a ready ECDS test resource. Imported from the dependency if needed. | Apache-2.0 |
| `gcp@v0.15.0: pkg/server/v3/delta_test.go:16,397` | learn | `goleak` in a server test, to catch leaked goroutines. | Apache-2.0 |
| `gcp@v0.15.0: pkg/test/v3/register.go:38-50` | avoid | The registration helper registers ten services and not ECDS, and it registers every RPC variant. | Apache-2.0 |
| `istio_proxy@82aba31: test/envoye2e/driver/xds.go:60`; `test/envoye2e/driver/extensionserver.go:48` | learn | A test driver that serves ECDS to a real `istio/proxy` build. | Not recorded |
| `istio@a68857f046: pilot/pkg/features/pilot.go:212-217`; `pkg/xds/server.go:398-402` | learn | A test-only switch that turns protocol-state inconsistencies into panics. | Apache-2.0 |
| `kuma@6d104cc: pkg/dp-server/server/recovery.go:16-52` and its tests beside it | adapt | Tests travel with the adapted recovery interceptors (test files `recovery_test.go` and `recovery_wiring_test.go` are in the same directory of the clone). | Apache-2.0 |

Notes for this area:

- **The model is the executable statement of the quirk.** It counts `unbuilt`, responses accepted whose bytes were never built, and every scenario asserts that it is zero (`cko@537838d: internal/xds/proxymodel_test.go:79-88`, `proxymodel_test.go:739-740`).
- **The model has known limits.** It was written "from Envoy 1.37 and 1.40" and does not model the unified mux (`proxymodel_test.go:50-53`), and no end-to-end test against a real Envoy was found for the ECDS path in CKO ([CKO §11][cko] Gaps).
- **Upstream has no conformance suite to reuse.** Integration with the xDS conformance test suite is an open go-control-plane issue since 2022 ([#605](https://github.com/envoyproxy/go-control-plane/issues/605)), and upstream's tests contain no rejection case ([GCP §5][gcp] Inferences).

**Recap:** Most of CKO's about 244 test functions move with the code, three assets become the public test kit, and go-control-plane's end-to-end driver is the pattern for the real-Envoy matrix.

---

## 11/14 — Release and security process: learn from go-control-plane's breakages, and start a security policy the library owns

| Source | Action | What exactly | Licence |
| --- | --- | --- | --- |
| CKO `LICENSE` and file headers (`https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/server.go#L1-L15`) | copy | The Apache-2.0 header stays on every moved file. | Apache-2.0 |
| CKO `SECURITY.md` | adapt | A tracked security policy with a private reporting channel (confirmed with `git ls-files` in the local checkout; the notes did not review it). A starting point for the library's own policy, which [ADR-0001][a1] requires. | Apache-2.0 |
| CKO fix commits `2f1dc34`, `d411383`, `be61a68`, `87836c5`, `f38ecf1`, `600448b`, `39f9b1e`, `fc7dcb1` ([CKO §6][cko]) | learn | The order of the fixes shows which controls are non-obvious: each one was missing from the first, already-reviewed implementation. Keep their tests as regression tests. | Apache-2.0 |
| CKO `SECURITY_AUDIT.md`, `.findings-to-track.md` | avoid | Untracked, git-ignored local files about a deleted HTTP cache server. They are not upstream documentation, so do not cite or copy them ([CKO §6][cko]). | Not applicable |
| `gcp@v0.15.0: versions.yaml`; [go-control-plane #1074](https://github.com/envoyproxy/go-control-plane/issues/1074) | avoid | A multi-module release that broke dependency upgrades downstream. [ADR-0012][a12] keeps one module. | Apache-2.0 |
| `gcp@v0.15.0: README.md:3`; [v0.13.0 notes](https://github.com/envoyproxy/go-control-plane/releases/tag/v0.13.0) | learn | An OpenSSF Scorecard badge and CodeQL in CI. | Apache-2.0 |
| `gcp@bb8feea8b6: CHANGELOG.md:1-16` | learn | A changelog in Keep-a-Changelog form with breaking changes named per release. | Apache-2.0 |
| go-control-plane repository root (no `SECURITY.md`, no compatibility policy) | avoid | No written API-stability, deprecation or security-reporting statement ([GCP §5, §6][gcp]). The library states all three. | Apache-2.0 |
| `kuma@6d104ccd97: go.mod:18-19,299-302` | avoid | A `replace` of go-control-plane with a fork. Go does not inherit `replace` directives from dependencies, so every consumer would have to repeat it ([Prior Q1][prior] Inferences). | Apache-2.0 |
| `envoy-gateway@4b0f61cdba: go.mod:15`; `kgateway@bb9b486bbd: go.mod:20` | avoid | Pinning pseudo-versions of go-control-plane `main` between releases. A library that does so passes unreleased code to every consumer. | Apache-2.0 |
| [Istio security bulletins](https://istio.io/latest/news/security/); `istio@a68857f046: releasenotes/notes/` | learn | One bulletin per release with identifiers, fixed versions and a mitigation, and one release note per fix in the tree. | Apache-2.0 |
| `istio@a68857f046: pkg/trafficextension/monitoring.go:76-147` | learn | A deprecation period for renamed metrics and settings, with the old names kept as aliases. | Apache-2.0 |
| [grpc-go security advisories](https://github.com/grpc/grpc-go/security/advisories); [Go vulnerability database](https://pkg.go.dev/vuln/) | learn | The two advisory streams to track for the transport, with the fixed versions listed in [Sec §6][sec]. | Not recorded |
| `kgateway@80f5050: pkg/kgateway/agentgatewaysyncer/krtxds/xds.go:1` | learn | An attribution header for derived files: "This file is derived from … (Apache 2.0)". Read in an older checkout; the directory no longer exists on `main` ([Prior Q4][prior]). | Apache-2.0 |

**Recap:** The process is new work: CKO gives headers and a policy to start from, and go-control-plane, Kuma and the pinned pseudo-versions show the release habits that hurt downstream users.

---

## 12/14 — Licences: Apache-2.0 sources may be copied with attribution, BSD-2-Clause with its notice, and BUSL-1.1 and unlicensed code never

**Scope of this section.** The licences are the declared ones from [Prior Q4][prior]. The notes did not read the NOTICE files, and no legal review was done. The presence of NOTICE files was checked in the local clones on 2026-12-08 and is recorded below.

### Which projects' code may be copied

| Source | Licence | Copy into an Apache-2.0 library? | Attribution it needs |
| --- | --- | --- | --- |
| networking-incubator/coraza-kubernetes-operator | Apache-2.0 | Yes | Keep the file header ("Copyright Coraza Kubernetes Operator contributors"). No NOTICE file in the local checkout. |
| envoyproxy/go-control-plane | Apache-2.0 | Yes; used as a dependency | No NOTICE file in the clone (`bb8feea8b6`). |
| kumahq/kuma | Apache-2.0 | Yes | The clone has a NOTICE file (`kuma@6d104ccd97: NOTICE`, 3 lines), so its attribution is carried over. The recovery file has no per-file header. |
| envoyproxy/gateway | Apache-2.0 | Yes | Keep the per-file SPDX header (`gateway@4b0f61c: internal/wasm/httpserver.go:1-4`). No NOTICE file in the clone. |
| kgateway-dev/kgateway | Apache-2.0 | Yes | No NOTICE file in the clone (`bb9b486bbd`). |
| cilium/cilium | Apache-2.0 | Yes | Keep the per-file SPDX header (`cilium@282a1186: pkg/envoy/xds/doc.go:1`). No NOTICE file at the root of the clone. |
| istio/istio | Apache-2.0 | Yes | Keep the per-file header. The clone has a `LICENSE` file and a `licenses` directory, and no NOTICE file at its root. |
| SPIRE, Contour, Emissary, aeraki, step-sds, Clutch, kubewaf, solo-kit, `go-envoy-xds`, java-control-plane, built-on-envoy | Apache-2.0 | Yes | Not checked; the licence comes from the GitHub API licence field. |
| linkedin/diderot | BSD-2-Clause | Yes | Keep the copyright notice and the licence text (`https://github.com/linkedin/diderot/blob/2f8065ae/LICENSE`). |

### Attribution rules

**Apache-2.0.** The licence text sets four conditions for redistribution ([Apache License 2.0, section 4](https://www.apache.org/licenses/LICENSE-2.0)). The notes did not read that text, so confirm these in a legal review.

- Give recipients a copy of the licence.
- Mark modified files with a prominent notice that they were changed.
- Keep the copyright, patent, trademark and attribution notices of the source.
- If the source has a NOTICE file, include a readable copy of its attribution notices.

**In practice for this library.** Keep the original header on every copied file, add a line such as "This file is derived from …" on every adapted file (the practice kgateway uses, section 11), and add a NOTICE entry for each project whose code is copied or adapted ([Prior Q4][prior] Inferences).

**BSD-2-Clause.** Source redistributions keep the copyright notice, the list of conditions and the disclaimer, and binary redistributions reproduce them in the documentation ([BSD-2-Clause](https://opensource.org/license/bsd-2-clause)). Nothing in this map is copied from diderot, so no notice is needed today.

### Do not copy

| Source | Licence | Why not |
| --- | --- | --- |
| hashicorp/consul `agent/xds` | BUSL-1.1 ("Consul Version 1.17.0 or later") | The source files carry `SPDX-License-Identifier: BUSL-1.1` (`https://github.com/hashicorp/consul/blob/f0d9b47d/agent/xds/server.go#L1-L2`). Its ACL recheck and session limiter can inform the design as ideas; no code or close paraphrase may be taken. |
| Consul sources before 1.17 | Not checked | Whether older sources under another licence could be used was not checked (UNVERIFIED), so treat Consul as off limits. |
| `rust-control-plane`, `ecds-fault-poc`, `envoyadmin`, and a small repository named `xds` (personal repositories, [Prior Q4][prior]) | None declared | The GitHub API licence field is null, so no permission to copy exists. |
| proxyconf/proxyconf | MPL-2.0 | Copied files would have to stay under MPL-2.0 (UNVERIFIED against the licence text). It is not a candidate anyway. |
| tetratelabs/wasmxds | Apache-2.0, repository gone | The upstream repository returns 404; only a third-party copy exists, from 2020 on go-control-plane `v0.9.7`. Nothing in it is worth copying. |
| CKO `SECURITY_AUDIT.md`, `.findings-to-track.md` | Not applicable | Untracked local files, not part of upstream CKO. |

**Licence not recorded.** The notes do not state the licence of grpc-go, `k8s.io/apiserver`, controller-runtime, `istio/proxy`, `cilium/proxy` or `openshift/api`. This map only learns from them or imports them as dependencies, so check their licences before any copy.

**Recap:** Everything worth copying is Apache-2.0 and comes from CKO, plus two small adapted pieces from Kuma and Envoy Gateway; Consul and four unlicensed repositories are off limits.

---

## 13/14 — Avoid: anti-patterns found in other projects, each with the consequence it had

Rows with an advisory identifier are published advisories. Rows without one are design facts read in code or in upstream issues; the notes record no advisory for them.

| # | Anti-pattern | Where it was found | Consequence |
| --- | --- | --- | --- |
| 1 | Authentication as a stream interceptor only, checking one request message type. | Envoy Gateway; fix at `envoy-gateway@4b0f61c: internal/xds/server/kubejwt/jwtinterceptor.go:74-125` | Unary Fetch and state-of-the-world streams were unauthenticated: CVE-2026-53714 ([GHSA-22xc-xg2r-9j7v](https://github.com/envoyproxy/gateway/security/advisories/GHSA-22xc-xg2r-9j7v)) |
| 2 | An xDS interface with no authentication. | kgateway | Any client with network access could read certificates and routing: CVE-2025-64323 ([GHSA-4766-x535-jw3r](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-4766-x535-jw3r)) |
| 3 | A node hash that ignores the caller, on a secret-serving listener without TLS or authentication. | kgateway SDS server | The one snapshot with a private key went to any caller: [GHSA-qxh6-6qr5-cmv3](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3) |
| 4 | No panic recovery on stream handlers. | istiod (`istio@a68857f046: pilot/pkg/bootstrap/server.go:797-806, 843-853`); Kuma; grpc-go interceptors | One request ended the process: CVE-2026-145368 ([GHSA-r567-vfff-9c27](https://github.com/advisories/GHSA-r567-vfff-9c27)); [GHSA-5mxq-7xq4-3vx8](https://github.com/kumahq/kuma/security/advisories/GHSA-5mxq-7xq4-3vx8); CVE-2026-84445 ([GHSA-2v4p-qf9q-27wj](https://github.com/grpc/grpc-go/security/advisories/GHSA-2v4p-qf9q-27wj)) |
| 5 | A per-type state update that assumes a prior subscription. | istiod NACK path, before the fix at `istio@a68857f046: pkg/xds/server.go:363-372` | Nil dereference on a rejection for a never-subscribed type: CVE-2026-145368 |
| 6 | Two hand-copied stream loops (state-of-the-world and delta). | `istio@a68857f046: pilot/pkg/xds/delta.go:44-150, 180-231` | The 2026 NACK crash had to be fixed twice ([Istio §1][istio]) |
| 7 | Indexing a field of the TokenReview result without checking that it exists. | Envoy Gateway; fix at `envoy-gateway@4b0f61c: internal/xds/server/kubejwt/tokenreview.go:66` | Server crash: [GHSA-2fvr-33wm-m245](https://github.com/envoyproxy/gateway/security/advisories/GHSA-2fvr-33wm-m245) |
| 8 | Parsing a token field before the signature check, with an unchecked type assertion. | Kuma token validator | Crash from one malformed token: [GHSA-5mxq-7xq4-3vx8](https://github.com/kumahq/kuma/security/advisories/GHSA-5mxq-7xq4-3vx8) |
| 9 | Validating the credential against one value and authorizing on another that the client supplied. | Istio multicluster (`CLUSTER_ID` in node metadata); Kuma (a label; an in-band zone identifier) | Other tenants' secrets or identities: CVE-2026-145237 ([GHSA-gf6w-6mxv-5fj4](https://github.com/advisories/GHSA-gf6w-6mxv-5fj4)); CVE-2026-18677 ([GHSA-744g-c785-x65q](https://github.com/kumahq/kuma/security/advisories/GHSA-744g-c785-x65q)); [GHSA-m58j-fjmc-h3g4](https://github.com/kumahq/kuma/security/advisories/GHSA-m58j-fjmc-h3g4) |
| 10 | Reading a shared cache before the authorization check. | istiod SDS | Any authorized client could read any cached TLS key: CVE-2021-34824 ([ISTIO-SECURITY-2021-007](https://istio.io/latest/news/security/istio-security-2021-007/)) |
| 11 | Authenticated treated as authorized for any name. | SPIRE legacy Node API; Consul | An identity or proxy registration for a name the caller did not own: CVE-2021-27098 ([GHSA-h746-rm5q-8mgq](https://github.com/spiffe/spire/security/advisories/GHSA-h746-rm5q-8mgq)); CVE-2021-38698 ([HCSEC-2021-24](https://discuss.hashicorp.com/t/hcsec-2021-24-consul-missing-authorization-check-on-txn-apply-endpoint/29026)) |
| 12 | Debug endpoints and debug xDS types on the proxy-facing server, shipped open and closed later. | istiod (`istio@a68857f046: pilot/pkg/xds/debuggen.go:85-106, 135-179`) | Cross-namespace config access and a crash: CVE-2026-31838 ([GHSA-974c-2wxh-g4ww](https://github.com/istio/istio/security/advisories/GHSA-974c-2wxh-g4ww)); CVE-2026-145238 ([GHSA-635j-qv98-9275](https://github.com/advisories/GHSA-635j-qv98-9275)) |
| 13 | Ignoring a parse error on a resource name, before the authorization check. | istiod debug type; fix at `istio@a68857f046: pilot/pkg/xds/debuggen.go:146-151` | Crash loop reachable by any mesh identity: CVE-2026-145238 |
| 14 | An unknown type URL that falls through to another generator. | `istio@a68857f046: pilot/pkg/xds/xdsgen.go:95-106` | A generator without its own authorization rule could read config across namespaces (release note `xds-api-generator-auth.yaml`; bulletin mapping UNVERIFIED, [Istio §9][istio]) |
| 15 | Hand-parsed certificate SANs; identity taken from a certificate other than the verified leaf. | Istio; Cilium | A hidden second identity, or another identity's certificate accepted: CVE-2026-145366 ([GHSA-jjv7-h974-mjch](https://github.com/advisories/GHSA-jjv7-h974-mjch)); CVE-2026-83620 ([GHSA-33qq-jq9c-6gcc](https://github.com/cilium/cilium/security/advisories/GHSA-33qq-jq9c-6gcc)) |
| 16 | A fallback to default key material when a lookup fails. | Istio JWKS resolver | Forged tokens: CVE-2026-31837 ([GHSA-v75c-crr9-733c](https://github.com/istio/istio/security/advisories/GHSA-v75c-crr9-733c)) |
| 17 | Trust by source address, loopback included; header-based identity. | Istio (`istio@a68857f046: security/pkg/server/ca/authenticate/xfcc_authenticator.go:92-93`); Kuma | Impersonation of any workload identity; a leaked admin token: CVE-2022-39388 ([GHSA-6c6p-h79f-g6p4](https://github.com/advisories/GHSA-6c6p-h79f-g6p4)); CVE-2026-45021 ([GHSA-3vcp-chfh-f6r2](https://github.com/kumahq/kuma/security/advisories/GHSA-3vcp-chfh-f6r2)) |
| 18 | A missing CA that disables server verification on the proxy side. | Kuma data plane | The token went over an unverified TLS connection: CVE-2026-52724 ([GHSA-wvmp-6r4v-j6cv](https://github.com/kumahq/kuma/security/advisories/GHSA-wvmp-6r4v-j6cv)) |
| 19 | Unbounded reads of remote or peer data; allocation from a peer-declared size. | Istio JWKS fetch; Envoy Gateway Wasm fetch | Out-of-memory and a crash loop: CVE-2026-145370 ([GHSA-7vw6-2xxx-fch6](https://github.com/istio/istio/security/advisories/GHSA-7vw6-2xxx-fch6)); CVE-2026-53716 ([GHSA-cxpq-8v7q-cg56](https://github.com/envoyproxy/gateway/security/advisories/GHSA-cxpq-8v7q-cg56)); CVE-2026-53717 ([GHSA-h7pq-86h8-rp5x](https://github.com/envoyproxy/gateway/security/advisories/GHSA-h7pq-86h8-rp5x)) |
| 20 | Fetching a tenant-supplied URL in the control plane and distributing the result over xDS. | istiod | SSRF and data leak through pushed config: CVE-2026-41413 ([GHSA-fgw5-hp8f-xfhc](https://github.com/istio/istio/security/advisories/GHSA-fgw5-hp8f-xfhc)) |
| 21 | A silent retry over plaintext on a path that carries credentials. | Envoy Gateway OCI fetcher | Registry credentials sent over HTTP: [GHSA-vp65-6644-qpqj](https://github.com/envoyproxy/gateway/security/advisories/GHSA-vp65-6644-qpqj) |
| 22 | A lock held across remote I/O. | Envoy Gateway | One tenant's slow registry stalled all tenants: [GHSA-4q5v-c23h-2v6h](https://github.com/envoyproxy/gateway/security/advisories/GHSA-4q5v-c23h-2v6h) |
| 23 | Logging a request context, metadata or key material. | grpc-go 1.64.0; Cilium debug mode | Authorization headers and TLS private keys in logs: [GHSA-xr7q-jx4m-x55m](https://github.com/grpc/grpc-go/security/advisories/GHSA-xr7q-jx4m-x55m); CVE-2023-29002 ([GHSA-pg5p-wwp8-97g8](https://github.com/cilium/cilium/security/advisories/GHSA-pg5p-wwp8-97g8)) |
| 24 | Peer-controlled strings written into structured logs unbounded. | Envoy Gateway | Log injection: CVE-2025-25294 ([GHSA-mf24-chxh-hmvj](https://github.com/envoyproxy/gateway/security/advisories/GHSA-mf24-chxh-hmvj)) |
| 25 | A deny-list on method paths. | grpc-go path-based interceptors | A non-canonical `:path` bypassed the deny rule: CVE-2026-33186 ([GHSA-p77j-4mvh-x3m3](https://github.com/grpc/grpc-go/security/advisories/GHSA-p77j-4mvh-x3m3)) |
| 26 | A health or readiness port that exposes more than health. | Kuma readiness port | Nearly the whole proxy admin API unauthenticated: [GHSA-r9pv-x3pm-4r2w](https://github.com/kumahq/kuma/security/advisories/GHSA-r9pv-x3pm-4r2w) |
| 27 | Revocation that waits for the next unrelated event. | Cilium | Secrets kept being used after a grant was revoked: CVE-2024-42486 ([GHSA-vwf8-q6fw-4wcm](https://github.com/cilium/cilium/security/advisories/GHSA-vwf8-q6fw-4wcm)) |
| 28 | Resource names that can collide across tenants. | Cilium synced secrets | One namespace overwrote another's SDS object: CVE-2026-77531 ([GHSA-xqhm-7xhv-6ppj](https://github.com/cilium/cilium/security/advisories/GHSA-xqhm-7xhv-6ppj)) |
| 29 | Re-sending a rejected resource at once. | `gcp@v0.15.0: pkg/cache/v3/simple.go:604-638`; issues [#46](https://github.com/envoyproxy/go-control-plane/issues/46), [#962](https://github.com/envoyproxy/go-control-plane/issues/962) | A hot loop; kgateway measured "thousands of responses per second per type" (`kgateway@bb9b486bbd: pkg/kgateway/setup/cache_watch_policy.go:39-52`). No advisory. |
| 30 | A fixed sleep, then the same content again. | `kuma@6d104cc: pkg/xds/server/callbacks/nack_backoff.go:19-46` | Envoy acknowledges identical content without building it ([ADR-0005][a5], option C). No advisory. |
| 31 | `ClearSnapshot` on a node with open watches. | `gcp@v0.15.0: pkg/cache/v3/simple.go:436-443`; issue [#505](https://github.com/envoyproxy/go-control-plane/issues/505) | The watches are orphaned and a later `SetSnapshot` does not trigger them. No advisory. |
| 32 | Delta or ordered-ADS streams on the shared response channel. | go-control-plane; described in open PR [#1606](https://github.com/envoyproxy/go-control-plane/pull/1606) | A late send can panic on a closed channel, and a full channel can deadlock the cache (from the PR text, not reproduced). No advisory. |
| 33 | Stream and message limits set to effectively unlimited. | `kuma@6d104cc: pkg/dp-server/server/server.go:34, :71`; kubewaf at `6d4cabc1`; `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:371` | The limit no longer bounds anything. No consequence is recorded in the notes. |
| 34 | A metric label per node. | `istio@a68857f046: pkg/xds/monitoring.go:43-65, 97-106` | Cardinality grows with the number of proxies. No advisory. |
| 35 | A secret carried inside an ECDS resource. | istiod pull secrets (`istio@a68857f046: pilot/pkg/xds/ecds.go:102-118`) | It is safe there only because the Istio agent strips it; a third-party server talks to Envoy directly, and `/config_dump` would show it ([Istio §4][istio] Inferences). No advisory. |
| 36 | Rewriting ECDS responses asynchronously without per-resource versions. | istio-agent | Stale ECDS after slow pulls and out-of-order forwarding ([istio#59911](https://github.com/istio/istio/issues/59911), [istio#53865](https://github.com/istio/istio/issues/53865)). No advisory. |
| 37 | A plaintext, unauthenticated xDS port beside the secure one; a setting that turns authentication off. | istiod port 15010; Kuma `KUMA_DP_SERVER_AUTH_TYPE=none` | CVE-2026-145368 was reachable without credentials on the plaintext port ([GHSA-r567-vfff-9c27](https://github.com/advisories/GHSA-r567-vfff-9c27)); Kuma's documentation warns that any proxy can then impersonate any service ([Kuma dp-auth](https://kuma.io/docs/latest/production/secure-deployment/dp-auth/)). |
| 38 | Accepting a token whose audience belongs to another system, without saying so. | Kuma on Kubernetes (`kuma@6d104cc: pkg/xds/auth/k8s/authenticator.go:67-71`); CKO by default | A compromise of the server yields credentials valid at the API server (inference in [Sec §2][sec]). No advisory. |
| 39 | A fork of go-control-plane behind a `replace` directive. | `kuma@6d104ccd97: go.mod:299-302` | Consumers must repeat the `replace` ([Prior Q1][prior] Inferences). |
| 40 | A multi-module split of one repository. | go-control-plane `v0.13.2` | Ambiguous-import breakage for downstream modules ([#1074](https://github.com/envoyproxy/go-control-plane/issues/1074)). |
| 41 | A cache wrapper that clears a node's snapshot on stream close. | `envoy-gateway@4b0f61cdba: internal/xds/cache/snapshotcache.go:144-147,172-209` | Its own source calls it "a little bit hacky", with a TODO to upstream it. No advisory. |
| 42 | One shared snapshot for every proxy, in plaintext, with no callbacks. | kubewaf `internal/dataplane/ecds/server.go` at `6d4cabc1` | Every proxy receives the same config with no authentication ([Prior Q1][prior]). No advisory. |

**Recap:** Twenty-seven of the forty-two rows carry a published identifier, and almost all of them are authorization, input-handling or recovery defects in code that an embedding project wrote around go-control-plane or grpc-go.

---

## 14/14 — Conflicts with the decision records: this map follows the ADR, and three points led to ADR revisions

| # | The notes say | The ADR says | This map |
| --- | --- | --- | --- |
| R1 | Build the hardening "as ordinary gRPC server options and interceptors" ([Use §6][use]). | The library owns the listener; an interceptor-only design was rejected ([ADR-0008][a8]). | `listener.go` is copied as a listener. Only the panic-recovery interceptors are adapted. |
| R2 | A library "must either keep a generic 'other HTTP handler' slot or drop HTTP/1.1 dispatch" ([CKO §13][cko]). | Asset serving is not part of the library's listener in the first release; the ADR does not mention the ALPN `http/1.1` dispatch ([ADR-0008][a8]). | The asset handler is left out. [ADR-0008][a8] was revised afterwards: the listener negotiates `h2` only, so the HTTP/1.1 dispatch is not copied unless the asset question brings it back. |
| R3 | Ship the Istio `EnvoyFilter` wrapper and both fragment forms in the first release ([Use §6][use]). | `google_grpc` only, and no wrapper in the library ([ADR-0010][a10]). | The wrapper stays in CKO as the worked example (section 9). |
| R4 | Make the NACK policy configurable ([Prior Q2][prior] Inferences). | CKO's algorithm only; a pluggable policy was rejected ([ADR-0005][a5]). | No other project's retry code is copied or adapted (section 5). |
| R5 | Sections 3 to 9 of CKO "can live in the library unchanged in behaviour" ([CKO §13][cko]). | The CA reloads without restart ([ADR-0008][a8]) and the audience is mandatory ([ADR-0006][a6]). | `ca.go` and the audience handling in `auth.go` are "adapt", not "copy". |
| R6 | CKO's authentication cache has no entry cap ([CKO §5][cko] Inferences). | The cache is "bounded" ([ADR-0006][a6]). | `auth.go` is copied. [ADR-0006][a6] was revised afterwards: an entry cap is added, so `auth.go` is "adapt" for the cache. |
| R7 | CKO bounds stream lifetime on `x/net/http2`, where grpc-go keepalive options do not apply ([Sec §6][sec]). | "Keepalive enforcement" and "connection age with jitter" ([ADR-0008][a8]). | Istio's and Envoy Gateway's keepalive code is "learn" only. [ADR-0008][a8] was revised afterwards: it keeps the `x/net/http2` transport of the copied listener. |
| R8 | Verdicts [ADAPT] and [COPY] for a read-only debug subset and CSDS status shapes ([Istio §8][istio]). | No debug surface ([ADR-0009][a9]). | Istio's debug code is "avoid" (section 7). |
| R9 | Verdict [COPY] for a gauge labelled by proxy `version` ([Istio §7][istio]). | Fixed, enumerated label sets only ([ADR-0009][a9]). | Not carried over. |
| R10 | "Copying from coraza-kubernetes-operator, Kuma, kgateway, Envoy Gateway and Cilium is legally straightforward" ([Prior Q4][prior] Inferences). | Only CKO is extracted ([ADR-0001][a1]); depending on Kuma's packages was rejected. | Copy from CKO only; the default elsewhere is "learn". |

Two more points come from the notes disagreeing with each other, not with an ADR:

- **The audit files.** The security notes cite CKO's `SECURITY_AUDIT.md` and `.findings-to-track.md`; the CKO notes show they are untracked local files ([CKO §6][cko]). This map uses neither.
- **The unused limits.** The security notes treat one pending watch and one queued update per stream as active limits; the CKO notes show the two fields are never read ([CKO §8][cko]). This map marks them "avoid" (section 6).

**Recap:** Ten points differ between the notes and the ADRs; R2, R6 and R7 change what is copied from `listener.go` and `auth.go`, and the ADRs were revised to settle each of them.

---

## Addendum — Secrets (SDS): learn from four projects, copy from none; added on 2026-12-08

SDS moved into scope as a second resource kind ([ADR-0002][a2], [ADR-0013](adr/0013-secrets-as-second-kind.md)). The serving baseline is the one extracted from CKO, so nothing below is copied. The step-sds and Envoy references were read on upstream for the ADR revision; they are not in the research notes.

| Source | Action | What exactly | Licence |
| --- | --- | --- | --- |
| `step-sds@5b41bf91: commands/run.go:163-166` | learn | A networked SDS server with mutual TLS: `tls.RequireAndVerifyClientCert`, minimum TLS 1.2. Reference shape for the mutual-TLS authenticator. | Apache-2.0 |
| `step-sds@5b41bf91: examples/docker/envoy-sds/server.yaml` | learn | Envoy-side configuration: `SdsSecretConfig` with `envoy_grpc` to a cluster, for a certificate and for a validation context. | Apache-2.0 |
| `step-sds@5b41bf91: sds/service.go:178-182` | learn | Rotation is a server push on the open stream before expiry. | Apache-2.0 |
| `step-sds@5b41bf91: sds/service.go:251-290` | avoid for this library | One authorized client for the whole server, identified by certificate common name or fingerprint. It suits one relying party; a shared server needs a decision per identity and name, with identity from URI SANs. | Apache-2.0 |
| `step-sds@5b41bf91: sds/service.go:157-165` | avoid for this library | The requested resource name becomes the certificate subject, so the client chooses what it gets. | Apache-2.0 |
| `step-sds@5b41bf91: sds/service.go:223-249` | avoid | Unary `FetchSecrets` is implemented; this library registers stream methods only. | Apache-2.0 |
| `istio@a68857f: pilot/pkg/security/model/authentication.go:96-128,142-165` | learn | How Istio's SDS extension provider points a gateway at an external SDS server with `envoy_grpc` and no credential fields. | Apache-2.0 |
| istiod SDS, [CVE-2021-34824](https://istio.io/latest/news/security/istio-security-2021-007/) | avoid | Reading a shared cache before the authorization check. | Apache-2.0 |
| kgateway SDS, [GHSA-qxh6-6qr5-cmv3](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3) | avoid | A secret-serving listener without TLS or authentication, and a node hash that ignores the caller. | Apache-2.0 |
| Cilium synced secrets, [GHSA-xqhm-7xhv-6ppj](https://github.com/cilium/cilium/security/advisories/GHSA-xqhm-7xhv-6ppj) | avoid | Secret names that can collide across tenants. | Apache-2.0 |
| SPIRE agent SDS ([Use §3][use]) | learn, out of scope | Node-local SDS over a Unix socket with peer attestation. A different trust model, which this library does not serve. | Apache-2.0 |

`step-sds` is an application that mints certificates from a `step-ca` provisioner. Its last release is `v0.2.1` from 2022-09-15, and later commits are dependency updates. It hand-writes the SDS stream loop on go-control-plane's generated types (`sds/service.go:98-220`), so it is one more project that rebuilt a serving plane for a single xDS type.

---

**Key takeaways:**

- **Copy from one place.** CKO's `listener.go`, `server.go`, `store.go`, `delivery.go`, `auth.go`, `auth_limiter.go`, `limits.go`, `metrics.go` and `certexpiry.go` move with their tests; `authorize.go`, `readyz.go` and `internal/ecds/render` stay in CKO.
- **Adapt very little.** One function pair in `store.go` becomes the tag carrier, `ca.go` gains reload, one CKO controller file becomes the fragment builder, and two small outside pieces are adapted: Kuma's recovery interceptors and Envoy Gateway's per-handshake TLS reload.
- **Learn from the rest.** Istio, kgateway, Envoy Gateway, Cilium, Kuma, diderot, SPIRE and go-control-plane give patterns and counter-examples, and none of their serving code is copied.
- **Licences are simple but unreviewed.** Everything copied is Apache-2.0; Consul (BUSL-1.1) and four unlicensed repositories are off limits; the NOTICE obligations were checked in clones only, not by a lawyer.
- **The avoid list is the threat history.** The published advisories behind 27 of its 42 rows map to a small set of habits: authenticate every method, never authorize on client data, recover panics, bound every read, and keep debug surfaces off the listener.

[cko]: <research_notes/Common ECDS server library/cko_serving_plane.md>
[envoy]: <research_notes/Common ECDS server library/envoy_xds_ecds_mechanics.md>
[gcp]: <research_notes/Common ECDS server library/go_control_plane_capabilities_gaps.md>
[istio]: <research_notes/Common ECDS server library/istio_xds_practices.md>
[prior]: <research_notes/Common ECDS server library/prior_art_survey.md>
[sec]: <research_notes/Common ECDS server library/security_threat_model_inputs.md>
[use]: <research_notes/Common ECDS server library/use_cases_and_attachment.md>
[a1]: adr/0001-extract-a-new-library-from-cko.md
[a2]: adr/0002-scope-ecds-and-sds.md
[a3]: adr/0003-hide-go-control-plane.md
[a4]: adr/0004-consumer-contract.md
[a5]: adr/0005-nack-aware-delivery.md
[a6]: adr/0006-pluggable-authentication.md
[a7]: adr/0007-mandatory-authorization.md
[a8]: adr/0008-library-owns-listener-and-hardening.md
[a9]: adr/0009-observability-without-leaks.md
[a10]: adr/0010-attachment-fragments.md
[a11]: adr/0011-test-kit-and-envoy-matrix.md
[a12]: adr/0012-kubernetes-is-optional.md
