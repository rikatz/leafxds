# Requirements for the common ECDS server library

**Summary:** This document lists what the library MUST do, SHOULD do and MUST NOT do, what stays with the consumer, and what the first release leaves out. An addendum at the end holds the 15 requirements for secrets (SDS), added when SDS moved into scope. Every requirement has a stable ID, a reason, evidence from the research notes and the decision record (ADR) that owns it. A later implementation plan is checked against this list.

**This covers:** reading conventions, library MUST, library SHOULD, library MUST NOT, consumer responsibilities, first-release exclusions, CKO defaults, generic metrics, gRPC status codes, requirements that rest on unverified claims, conflicts between the notes and the ADRs, and the SDS addendum.

---

## 1/11 — How to read this document: IDs are stable, ADRs are binding, notes are evidence

**Keywords.** The words MUST, MUST NOT, SHOULD and MAY have the meaning given in [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119).

**Binding order.** The thirteen ADRs under `adr/` are binding, so every requirement follows them. The research notes are evidence only. Where a note disagrees with an ADR, the requirement follows the ADR and the disagreement is listed in section 11.

**ID scheme.** Each ID is a group prefix plus a number. The number range tells the class, so an ID never changes when a requirement moves inside its table.

| Range | Class | Section |
| --- | --- | --- |
| `01` to `39` | Library MUST | 2 |
| `40` to `59` | Library SHOULD | 3 |
| `60` to `79` | Library MUST NOT | 4 |
| `80` to `99` | Consumer responsibility | 5 |

**Group prefixes.**

| Prefix | Group |
| --- | --- |
| `TRN-` | Transport and listener |
| `AUN-` | Authentication |
| `AUZ-` | Authorization |
| `DLV-` | Delivery, versioning and NACK handling |
| `LIM-` | Limits and quotas |
| `OBS-` | Observability |
| `API-` | Consumer contract and API stability |
| `ATT-` | Attachment fragments |
| `TST-` | Testing |
| `REL-` | Release, dependency and security process |

**Evidence form.** Each evidence cell gives a pointer to a notes file and section, then the primary reference that the notes give. Primary references keep the notes' own form, `project@commit: path:line` or a URL. Commit prefixes differ in length between notes files (for example `envoy@b45fd5c1a6` and `envoy@b45fd5c`), because each reference is copied as its notes file writes it.

| Short name | Notes file | How sections are named |
| --- | --- | --- |
| CKO | [cko_serving_plane.md][cko] | `§1` to `§13` |
| Envoy | [envoy_xds_ecds_mechanics.md][envoy] | `§1` to `§9` |
| GCP | [go_control_plane_capabilities_gaps.md][gcp] | `§1` to `§7` |
| Istio | [istio_xds_practices.md][istio] | `§1` to `§10` |
| Prior | [prior_art_survey.md][prior] | `Q1` to `Q4` (its four questions) |
| Sec | [security_threat_model_inputs.md][sec] | `§1` to `§10` |
| Use | [use_cases_and_attachment.md][use] | `§1` to `§6` |

**Labels kept from the notes.**

- **UNVERIFIED** means the notes could not confirm the claim in a primary source.
- **Inference** means the notes derived the claim by reasoning from cited code, and did not find it stated or tested.
- **CKO claim** means the only evidence for an Envoy behaviour is CKO's own comments, design text or test model.
- **New** means CKO does not do this today, so the library adds it.

**No test was run.** All seven research tracks read code and documents, and none executed code ([ADR-0011][a11], Context). Section 10 therefore lists the requirements to test first.

**Values.** Requirements say "bounded" and do not repeat numbers, because every default value is in Appendix A (section 7).

**Recap:** An ID's prefix gives the group and its number range gives the class; each row points to a notes section, a primary reference and the owning ADR.

---

## 2/11 — The library MUST own transport, authentication plumbing, authorization plumbing, NACK-aware delivery, limits and bounded observability

This section has one table per group. Evidence that does not fit in a cell is in the list under the table.

### Transport and listener (`TRN-`)

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `TRN-01` | The library MUST create and own the TLS listener and the gRPC server. | Pre-body admission, write deadlines and connection bounds cannot be expressed as interceptors on a consumer's server. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:448-467` | [0008][a8] |
| `TRN-02` | The library MUST require TLS for any bearer-token mode, default to a TLS 1.3 minimum, and refuse a floor below TLS 1.2. | A token sent over plaintext or unverified TLS is a stolen credential. | [Sec §4, §10][sec]; `cko@537838d: internal/xds/listener.go:362-368`; CVE-2026-52724 ([GHSA-wvmp-6r4v-j6cv](https://github.com/kumahq/kuma/security/advisories/GHSA-wvmp-6r4v-j6cv)) | [0008][a8] |
| `TRN-03` | The library MUST accept a platform-supplied `*tls.Config` and validate its floor. (New) | OpenShift TLS profiles and FIPS builds restrict versions and algorithms. | [Sec §4, §9][sec]; [openshift/api `config/v1/types_tlssecurityprofile.go`](https://github.com/openshift/api/blob/master/config/v1/types_tlssecurityprofile.go); [Go FIPS 140-3](https://go.dev/doc/security/fips140) | [0008][a8] |
| `TRN-04` | The library MUST reload the serving certificate without a restart. | Certificates rotate while streams are open. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:284-299`, `listener.go:810-892` | [0008][a8] |
| `TRN-05` | The library MUST reload the CA bundle without a restart. (New) | CKO caches the first valid CA read, so rotation needs a restart there. | [CKO §5, §12][cko]; `cko@537838d: internal/xds/ca.go:28-31`, `ca.go:52-72` | [0008][a8] |
| `TRN-06` | The library MUST fail TLS handshakes until a certificate is loaded, and MUST retry while the files are missing. | A listener without key material must not serve, and it must recover when a mounted Secret appears. | [CKO §9][cko]; `cko@537838d: internal/xds/listener.go:826-838`, `listener.go:858-868`, `listener.go:870-877` | [0008][a8] |
| `TRN-07` | The library MUST register only the state-of-the-world ECDS stream method, through its own service descriptor. | The generated registration also exposes Fetch and delta, and an RPC variant left outside authentication caused a published bypass. | [CKO §2][cko]; `cko@537838d: internal/xds/server.go:229-246`; CVE-2026-53714 ([GHSA-22xc-xg2r-9j7v](https://github.com/envoyproxy/gateway/security/advisories/GHSA-22xc-xg2r-9j7v)) | [0003][a3], [0008][a8] |
| `TRN-08` | The library MUST bound the TLS handshake time. | A slow or never-finishing handshake holds a connection. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:58`, `listener.go:407-413` | [0008][a8] |
| `TRN-09` | The library MUST set explicit HTTP/2 limits: streams per connection, frame size, idle timeout, a liveness ping with a timeout, and the receive window. | grpc-go's defaults are unlimited or very large, so every limit has to be set. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:70-89`, `listener.go:180-196`; `grpc-go v1.85.0: server.go:189` | [0008][a8] |
| `TRN-10` | The library MUST bound header size and header read time. | grpc-go's default header list limit is 16 MiB. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:63`, `listener.go:427-430`; `grpc-go v1.85.0: internal/transport/defaults.go:48` | [0008][a8] |
| `TRN-11` | Before any credential check, the library MUST verify the method, the gRPC content type, the exact stream path and the `grpc-timeout` and `-bin` metadata, and MUST refuse anything else without reading the body. | A request that is not an ECDS stream must not trigger a token review or a body read. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:448-467`, `listener.go:496-540` | [0008][a8] |
| `TRN-12` | The library MUST set explicit receive and send message limits, and MUST check a message's declared length before reading it. | One-byte frames and oversized messages otherwise hold memory before authentication finishes. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:169-173`, `listener.go:651-730` | [0008][a8] |
| `TRN-13` | The library MUST bound the time one request message takes to arrive, and MUST leave the idle time between messages unbounded. | A slow request holds resources, but an idle long-lived stream is normal for xDS. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:99-101`, `listener.go:704-720` | [0008][a8] |
| `TRN-14` | The library MUST bound how many request messages a stream reads ahead of its handler. | The rest stays in the peer's flow-control window, so the queue cannot grow. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:107-110`, `listener.go:707-739` | [0008][a8] |
| `TRN-15` | The library MUST apply write deadlines per chunk and per flush, a bound on the whole message, and MUST close a connection whose writes make no progress. | A peer that stops reading must not pin a large response in memory. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:90-97`, `listener.go:184-188`, `listener.go:545-628` | [0008][a8] |
| `TRN-16` | The library MUST reset a stream that ends while a response is being written, and MUST hold its slot until the handler returns. | A response must not stay in flight after its stream ended. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:630-641`; `internal/xds/server.go:388-401`, `server.go:455-461` | [0008][a8] |
| `TRN-17` | The library MUST recover panics on every handler and interceptor, close only that stream, and count the event. (New) | One unrecovered panic ends the whole process in grpc-go. | [Sec §6][sec]; CVE-2026-145368 ([GHSA-r567-vfff-9c27](https://github.com/advisories/GHSA-r567-vfff-9c27)); CVE-2026-84445 ([GHSA-2v4p-qf9q-27wj](https://github.com/grpc/grpc-go/security/advisories/GHSA-2v4p-qf9q-27wj)) | [0008][a8] |
| `TRN-18` | The library MUST keep accepting connections after temporary accept errors, with a backoff. | The accept loop must not die when file descriptors run out. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:370-398` | [0008][a8] |
| `TRN-19` | The library MUST be able to close a stream from the server side with a cause, and MUST map each cause to a fixed gRPC status. | go-control-plane has no close-stream API, and revocation, lifetime and retry all need one. | [CKO §2][cko]; `cko@537838d: internal/xds/server.go:413-439`, `server.go:441-518` | [0003][a3], [0008][a8] |
| `TRN-20` | The library MUST refuse a stream that did not pass listener admission. | A stream that bypassed the listener has no verified identity. | [CKO §5][cko]; `cko@537838d: internal/xds/server.go:528-535` | [0008][a8] |
| `TRN-21` | The library MUST bound the wait for the first request on a stream. | A stream that opens and never sends must not hold a slot. | [CKO §5][cko]; `cko@537838d: internal/xds/server.go:54-56`, `server.go:536-552` | [0008][a8] |
| `TRN-22` | The library MUST bound the age of every stream with jitter, and MUST detect a peer that stops answering. | A bounded age limits any stuck stream and forces a rotated token to be read again. | [CKO §5][cko]; `cko@537838d: internal/xds/auth.go:432`, `auth.go:556-560`, `auth.go:659-666`; `internal/xds/listener.go:84-89` | [0008][a8], [0006][a6] |
| `TRN-23` | The library MUST start through a plain function that takes a `context.Context` and returns when the context ends. | This fits a controller-runtime manager without importing it. | [CKO §13][cko]; `cko@537838d: internal/xds/auth.go:497-517` | [0012][a12] |
| `TRN-24` | On shutdown the library MUST cancel every stream with a retryable status, close connections, and stop gRPC with a bounded wait. | A graceful stop alone does not finish, because xDS streams are long-lived (inference in the GCP notes). | [CKO §9][cko]; `cko@537838d: internal/xds/auth.go:488-495`, `auth.go:503-507`; `internal/xds/listener.go:770-804`; [GCP §2][gcp] | [0008][a8], [0012][a12] |
| `TRN-25` | The library MUST offer insecure modes only through explicitly named options that warn at startup. (New) | A misconfiguration must be visible, and never the zero value of an ordinary setting. | [Sec §9][sec]; `kgateway@bb9b486: pkg/kgateway/setup/controlplane.go:393,410` | [0006][a6], [0008][a8] |

More evidence for this group:

- `TRN-07`: go-control-plane exposes unary `Fetch*` methods for every type, including `FetchExtensionConfigs` (`go-control-plane@bb8feea: pkg/server/v3/server.go:233-301`, [Sec §3][sec]).
- `TRN-09` to `TRN-12`: the full table of grpc-go defaults is in [Sec §6][sec] (`grpc-go v1.85.0: server.go:61-62,189-192`, `keepalive/keepalive.go:69-98`).
- `TRN-17`: CKO recovers a panic only around the TokenReview client call (`CKO@b008a6c: internal/xds/auth.go:266-275`), and go-control-plane has no `recover()` in `pkg/server` ([Sec §6][sec]). Kuma's fix is a pair of unary and stream recovery interceptors (`kuma@6d104cc: pkg/dp-server/server/recovery.go:16-52`).
- `TRN-22`: CKO enforces a **stream** lifetime. [ADR-0008][a8] first worded the control as a connection age and was revised to match. See section 11.

### Authentication (`AUN-`)

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `AUN-01` | Authentication MUST be a library interface that receives the transport-level credential and returns a verified identity or an error. (New) | Envoy Gateway, kgateway, Cilium and non-Kubernetes proxies each need a different credential. | [Use §1, §5][use]; [CKO §13][cko]; `cko@537838d: internal/xds/auth.go:299-306` | [0006][a6] |
| `AUN-02` | The library MUST authenticate every registered method, by default, from headers, before the request body is read. | The most frequent critical defect is a method or message type left outside authentication. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:463-467`, `listener.go:531-540`; CVE-2025-64323 ([GHSA-4766-x535-jw3r](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-4766-x535-jw3r)) | [0006][a6] |
| `AUN-03` | The first authenticator MUST validate ServiceAccount tokens with the Kubernetes TokenReview API. | TokenReview invalidates tokens when the bound pod or ServiceAccount is deleted; offline validation does not. | [Sec §2][sec]; [Kubernetes service accounts](https://kubernetes.io/docs/concepts/security/service-accounts/); `cko@537838d: internal/xds/auth.go:223-229` | [0006][a6] |
| `AUN-04` | The TokenReview authenticator MUST take the audience as mandatory configuration, MUST send it in `spec.audiences`, and MUST require it in `status.audiences`. (New as mandatory) | A review without audiences validates the token for the API server audience. | [Sec §2][sec]; [TokenReview v1](https://kubernetes.io/docs/reference/kubernetes-api/authentication-resources/token-review-v1/); `cko@537838d: internal/xds/auth.go:292-297` | [0006][a6] |
| `AUN-05` | The TokenReview authenticator MUST accept ServiceAccount identities only, and a missing claim MUST fail closed. | A missing entry in the review result crashed another server; a missing claim is a failure, not a skip. | [CKO §5][cko]; `cko@537838d: internal/xds/auth.go:277-317`; [GHSA-2fvr-33wm-m245](https://github.com/envoyproxy/gateway/security/advisories/GHSA-2fvr-33wm-m245) | [0006][a6] |
| `AUN-06` | The TokenReview authenticator MUST carry the pod-bound claim (pod UID) in the identity when the token has one. | The pod UID keys the per-pod stream cap and the response budget. | [CKO §13][cko]; `cko@537838d: internal/xds/auth.go:45-47`, `auth.go:313-315`; [Managing service accounts](https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/) | [0006][a6] |
| `AUN-07` | The library MUST accept exactly one `authorization` header with the `Bearer` scheme and a bounded token length. | Malformed credentials must be refused before any review. | [CKO §5][cko]; `cko@537838d: internal/xds/server.go:1124-1138`; `internal/xds/auth.go:42-44` | [0006][a6] |
| `AUN-08` | The authentication cache MUST be bounded, MUST store successes only, and MUST key entries by a hash of the token and audience. | A cache of failures is a memory tool for an attacker, and a raw token as key keeps the secret in memory. | [CKO §5][cko]; `cko@537838d: internal/xds/auth.go:81-92`, `auth.go:124-147`, `auth.go:319-322` | [0006][a6] |
| `AUN-09` | A cache entry MUST expire at the earliest of the revalidation interval, the stream lifetime and the token's `exp` minus a margin, and `exp` MUST be used for this bound only. | A cached identity must not outlive the credential. | [CKO §5][cko]; `cko@537838d: internal/xds/auth.go:201-221`, `auth.go:324-342`; `internal/xds/deps.go:95-96` | [0006][a6] |
| `AUN-10` | The library MUST bound the cost of reviews: a concurrency limit, a per-call timeout, bounded retries, and recovery of a panicking review client as an error. | Any reachable peer can otherwise drive TokenReview load against the API server. | [CKO §5][cko]; `cko@537838d: internal/xds/server.go:274-335`; `internal/xds/auth.go:231-275`; `internal/xds/limits.go:73-77` | [0006][a6] |
| `AUN-11` | The library MUST revalidate every distinct token of an open stream periodically, and MUST close a stream only after consecutive rejections. | A revoked or rotated token must stop working, but the API server reports its own failures in the same shape as a rejected token. | [CKO §5][cko]; `cko@537838d: internal/xds/auth.go:48-51`, `auth.go:519-591`, `auth.go:593-610` | [0006][a6] |
| `AUN-12` | On revalidation the library MUST compare the ServiceAccount UID with the UID at admission, and MUST revoke on a mismatch. | A ServiceAccount recreated under the same name is a different identity. | [CKO §5][cko]; `cko@537838d: internal/xds/auth.go:581-585` | [0006][a6] |
| `AUN-13` | The library MUST create one verified identity at admission and use that object for every later decision. | Three published bugs authorized against something other than the verified identity. | [Istio §9][istio] (inference); `cko@537838d: internal/xds/auth.go:61-69`; `istio@a68857f046: pilot/pkg/xds/auth.go:60` | [0006][a6], [0007][a7] |
| `AUN-14` | The library MUST answer an authentication failure with a fixed string, and keep the detail in the server log only. | Detail in a peer-visible error leaks internal state. | [Sec §4][sec]; `CKO@b008a6c: internal/xds/server.go:261,534,560,782`; `internal/xds/auth.go:54-56` | [0006][a6], [0009][a9] |
| `AUN-15` | At startup the library MUST log which replay class the configured audience has. (New) | With the default pod token, a compromise of the server exposes API-server credentials of every connected gateway ServiceAccount. | [Sec §2][sec] (inference); [Kubernetes: managing service accounts](https://kubernetes.io/docs/reference/access-authn-authz/service-accounts-admin/) | [0006][a6] |
| `AUN-16` | The library MUST allow running without authentication only through an explicitly named insecure option that warns at startup. (New) | Authentication must be on by default and impossible to forget. | [Sec §7][sec]; CVE-2025-64323 ([GHSA-4766-x535-jw3r](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-4766-x535-jw3r)) | [0006][a6] |

More evidence for this group:

- `AUN-02`: the bypass in Envoy Gateway came from protecting streams only and one message type only (CVE-2026-53714, [GHSA-22xc-xg2r-9j7v](https://github.com/envoyproxy/gateway/security/advisories/GHSA-22xc-xg2r-9j7v), [Sec §3][sec]).
- `AUN-04`: CKO treats an empty audience as "the API server default" (`cko@537838d: cmd/manager/main.go:284-285`, [CKO §10][cko]). [ADR-0006][a6] removes that default, so this is a behaviour change for CKO.
- `AUN-08`: the notes infer that CKO's cache has **no entry cap** and is bounded by its TTL only (`cko@537838d: internal/xds/auth.go:165-183`, [CKO §5][cko] Inferences). See section 11.
- `AUN-10`: the pools are `MaxStreams/4` authentication slots and `MaxStreams/4` review permits, and cached tokens take neither (`cko@537838d: internal/xds/server.go:63-66`, `server.go:209-210`).
- `AUN-11`: revalidation runs with a fixed number of workers and one review per distinct token (`cko@537838d: internal/xds/auth.go:609-610`).
- `AUN-13`: the three bugs are CVE-2021-34824, CVE-2026-145237 and CVE-2026-145366 ([Istio §9][istio] Inferences).

### Authorization (`AUZ-`)

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `AUZ-01` | The library MUST refuse to construct a server without an authorization decision, and MUST deny by default. | Authorizing on client-supplied identity is the most common root cause in comparable servers. | [Sec §3, §7][sec]; CVE-2021-27098 ([GHSA-h746-rm5q-8mgq](https://github.com/spiffe/spire/security/advisories/GHSA-h746-rm5q-8mgq)) | [0007][a7] |
| `AUZ-02` | The library MUST ask the decision on every request, including subscription changes and rejections. | Authorization at subscribe time only misses later changes. | [CKO §5][cko]; `cko@537838d: internal/xds/server.go:635-637`; test `internal/xds/request_test.go:186` | [0007][a7] |
| `AUZ-03` | The library MUST overwrite the request's node with a cache key it derives itself before the request reaches the go-control-plane cache. | `SnapshotCache` selects the snapshot by a hash of the client-supplied node. | [GCP §2, §3][gcp]; `gcp@v0.15.0: pkg/cache/v3/simple.go:448,631-638`; `cko@537838d: internal/xds/server.go:785-804`, `server.go:806-827` | [0003][a3], [0007][a7] |
| `AUZ-04` | The library MUST validate a resource name before authorization: bounded length and a consumer-declared shape. | Resource names are hostile input. | [CKO §13][cko]; `cko@537838d: internal/xds/server.go:705-709`; CVE-2026-145238 ([GHSA-635j-qv98-9275](https://github.com/advisories/GHSA-635j-qv98-9275)) | [0007][a7] |
| `AUZ-05` | The library MUST accept exactly one named resource per stream, and MUST refuse wildcard, empty and multi-resource subscriptions. | Wildcard semantics hand the decision to "site-specific business logic", and Envoy's ECDS client asks for one name. | [CKO §3, §5][cko]; `cko@537838d: internal/xds/server.go:622-630`, `server.go:705-709`; `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:112-117` | [0007][a7], [0002][a2] |
| `AUZ-06` | The library MUST refuse a request whose type URL is not the ECDS type. | A per-type stream in go-control-plane accepts any type URL, and each one costs a channel and a watch (inference). | [GCP §1][gcp]; `gcp@v0.15.0: pkg/server/sotw/v3/xds.go:93-100,108`; `cko@537838d: internal/xds/server.go:688-692` | [0007][a7], [0003][a3] |
| `AUZ-07` | The library MUST answer unknown, expired and unauthorized resources with the same status and the same fixed message. | A difference lets a tenant enumerate other tenants' resources. | [Sec §3][sec]; `CKO@b008a6c: internal/xds/authorize.go:378-380`; `internal/xds/server.go:348,650,725,743` | [0007][a7] |
| `AUZ-08` | The library MUST take a maximum staleness for the consumer's authorization data, and MUST deny when the data is older. | Informer-backed authorization goes stale silently. | [CKO §5][cko]; `cko@537838d: internal/xds/authorize.go:378-392`, `authorize.go:461-464`, `authorize.go:529-551` | [0007][a7] |
| `AUZ-09` | On the signal "authorization for this resource changed", the library MUST close the affected streams at once. | Revocation needs its own trigger and a bounded latency. | [CKO §5][cko]; `cko@537838d: internal/xds/authorize.go:89-92`, `authorize.go:487-497`; CVE-2024-42486 ([GHSA-vwf8-q6fw-4wcm](https://github.com/cilium/cilium/security/advisories/GHSA-vwf8-q6fw-4wcm)) | [0007][a7], [0004][a4] |
| `AUZ-10` | The library MUST register a stream only after its subscription is authorized, and MUST repeat the check after registration. | A stream must not hold a registry slot without authorization, and a concurrent revocation must not be missed. | [CKO §5][cko]; `cko@537838d: internal/xds/server.go:719-746` | [0007][a7] |
| `AUZ-11` | The library MUST authorize the rejected resource before any retry state changes. | A rejection must not be usable to advance another tenant's resource. | [CKO §5][cko]; `cko@537838d: internal/xds/server.go:588-599`; test `internal/xds/server_test.go:743` | [0007][a7], [0005][a5] |
| `AUZ-12` | The library MUST answer "authorization is not ready" with a retryable `Unavailable`, and MUST reserve `PermissionDenied` for a real revocation. | CKO claim, UNVERIFIED: Envoy treats `PermissionDenied` as terminal for a subscription. | [CKO §3][cko] row 8; `cko@537838d: internal/xds/server.go:632-636`, `server.go:421`, `server.go:725`; commit `87836c5` | [0007][a7] |
| `AUZ-13` | The library MUST refuse at admission an authenticated identity that no resource grants. | Such an identity must not hold slots a granted proxy needs. | [CKO §5][cko]; `cko@537838d: internal/xds/server.go:342-349` | [0007][a7] |
| `AUZ-14` | The decision MUST be able to return the content key and an optional capacity hint, and the library MUST use flat per-identity limits when there is no hint. | The hint (how many proxies share this identity) sizes stream caps and the response budget. | [CKO §13][cko]; `cko@537838d: internal/xds/server.go:77`, `server.go:345`, `server.go:749`, `server.go:866` | [0007][a7], [0004][a4] |
| `AUZ-15` | The library MUST authorize before it reads any cached content for the request. | An authorized client once read any cached key because the cache lookup came first. | [Istio §5][istio]; `istio@a68857f046: pilot/pkg/xds/sds.go:139, 151-158`; CVE-2021-34824 ([ISTIO-SECURITY-2021-007](https://istio.io/latest/news/security/istio-security-2021-007/)) | [0007][a7] |

More evidence for this group:

- `AUZ-03`: the pinned first node ID is used only to partition delivery records, never to authorize (`cko@537838d: internal/xds/delivery.go:31-33`). Published cases of node data used as identity: CVE-2026-145237 ([GHSA-gf6w-6mxv-5fj4](https://github.com/advisories/GHSA-gf6w-6mxv-5fj4)) and [GHSA-qxh6-6qr5-cmv3](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3).
- `AUZ-05`: CKO lets later requests on a stream omit the name, and it resolves a rejection that arrives without `resource_names` (see `DLV-12`). [ADR-0007][a7] was revised to say the same: only a first request with no name is refused. See section 11.
- `AUZ-07`: CKO also logs these refusals without the client-supplied name (`CKO@b008a6c: internal/xds/server.go:753-755`).
- `AUZ-08`: startup validation requires the revalidation interval to be shorter than the staleness bound (`cko@537838d: internal/xds/limits.go:219-221`).

### Delivery, versioning and NACK handling (`DLV-`)

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `DLV-01` | The library MUST serve `type.googleapis.com/envoy.config.core.v3.TypedExtensionConfig` over the state-of-the-world stream, for HTTP, network and listener filters alike. | This is exactly what Envoy's ECDS client sends to a non-ADS source. | [Envoy §1, §2][envoy]; `envoy@b45fd5c1a6: api/envoy/service/extension/v3/config_discovery.proto:44-60`; `source/common/config/subscription_factory_impl.cc:88-91,112-113` | [0002][a2] |
| `DLV-02` | The library MUST build on go-control-plane's state-of-the-world server and `SnapshotCache`, behind its own API. | go-control-plane is required, and its callback or cache interface broke in each of the last two releases. | [GCP §5][gcp]; `gcp@v0.15.0: pkg/cache/v3/cache.go:74-111`; `cko@537838d: internal/xds/store.go:258` | [0003][a3] |
| `DLV-03` | The library MUST treat a request with `error_detail` as a rejection, MUST validate, bound and count it, and MUST send no response for it. | go-control-plane never reads `error_detail` and re-sends the rejected resource in a loop. | [GCP §3][gcp]; `gcp@v0.15.0: pkg/cache/v3/simple.go:604-638`; `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:427-435` | [0005][a5] |
| `DLV-04` | The library MUST count a stale or repeated rejection as ignored, and MUST keep the stream's watch equivalent to the old one. | go-control-plane replaces the stream's watch on every request. | [CKO §2, §4][cko]; `cko@537838d: internal/xds/server.go:579-583`, `server.go:921-952` | [0005][a5] |
| `DLV-05` | The library MUST identify the rejected response by its nonce, from the version and nonce it recorded at send time. | CKO claim: a rejection's `version_info` is the last version the proxy accepted, not the rejected one. | [CKO §3][cko] row 4; `cko@537838d: internal/xds/server.go:606-609`, `server.go:1012-1045` | [0005][a5] |
| `DLV-06` | For a counted rejection the library MUST advance the content key to the next tag, once per rejected tag, and MUST arm a retry timer. | Envoy skips content whose hash it has already stored, so the next delivery must differ. | [Envoy §4][envoy]; `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:136-167`; `cko@537838d: internal/xds/server.go:878-919` | [0005][a5] |
| `DLV-07` | The retry delay MUST start at a base, double for each rejection in a row, and stop at a cap; base and cap MUST be configuration. | A persistently rejected configuration needs a steady retry cadence, not a hot loop. | [CKO §4][cko]; `cko@537838d: internal/xds/server.go:49-53`, `server.go:162-164`, `server.go:996-1010` | [0005][a5] |
| `DLV-08` | When the timer fires, the library MUST reset the stream with `Unavailable`, so the proxy resubscribes through admission and authorization again. | A push on the open watch would need new content there; a reset also re-runs the checks. | [CKO §4][cko]; `cko@537838d: internal/xds/server.go:954-964`, `server.go:427` | [0005][a5] |
| `DLV-09` | An ACK of exactly what was last sent, or the publication of new content, MUST end the backoff. | The backoff is for a configuration that stays rejected. | [CKO §4][cko]; `cko@537838d: internal/xds/delivery.go:110-137`; `internal/xds/server.go:966-985` | [0005][a5] |
| `DLV-10` | The library MUST record each delivery when the response is sent, and MUST keep the records bounded. | A rejection that never arrives must still leave a record, and a stream of rejections must not grow memory. | [CKO §4][cko]; `cko@537838d: internal/xds/delivery.go:27-29`, `delivery.go:57-63`, `delivery.go:92-108` | [0005][a5] |
| `DLV-11` | A retry for one proxy MUST send nothing to proxies that acknowledged. | An earlier design made one rejecting proxy force every other proxy to rebuild on each retry. | [CKO §4][cko]; `cko@537838d: internal/xds/server.go:810-814`; `internal/xds/store.go:185-188`; commit `2f1dc34` | [0005][a5] |
| `DLV-12` | The library MUST resolve the resource of a rejection from the stream, the request, or the single resource the identity is granted, and MUST close the stream with `InvalidArgument` when it cannot. | CKO claim: at stream start Envoy replays a rejection that was never sent, possibly without `resource_names`. | [CKO §3][cko] row 5; `cko@537838d: internal/xds/server.go:588-599`, `server.go:853-869` | [0005][a5] |
| `DLV-13` | When a key has no content, the library MUST hold the stream open and send nothing. | With the legacy mux (default in Envoy 1.39 and 1.40) an empty response changes nothing and is ACKed; with the unified mux (default on `main`) the ECDS subscription rejects it. | [Envoy §1][envoy]; `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:124-127`; `cko@537838d: internal/xds/store.go:389-397` | [0005][a5], [0003][a3] |
| `DLV-14` | A request MUST never reach a snapshot that lacks the requested name. | That case makes go-control-plane send an empty response. The notes infer a re-send loop from it; the loop was not reproduced and applies only to the unified mux. | [GCP §3][gcp]; `gcp@v0.15.0: pkg/cache/v3/simple.go:604-662`; `cko@537838d: internal/xds/server.go:69-71`, `server.go:820-823` | [0003][a3] |
| `DLV-15` | On withdraw the library MUST delete the snapshots and close the affected streams. | `ClearSnapshot` alone orphans the proxy's open watch. | [CKO §9][cko]; `cko@537838d: internal/controller/publication_controller.go:155-162`; [go-control-plane #505](https://github.com/envoyproxy/go-control-plane/issues/505) | [0003][a3], [0004][a4] |
| `DLV-16` | The wire version MUST be the content version plus a tag `<epoch>-<generation>`, with a random epoch per process. | Tags from two processes must never collide, and a retry must be distinguishable. | [CKO §3][cko] row 1; `cko@537838d: internal/xds/store.go:45-63`, `store.go:254-259` | [0005][a5], [0004][a4] |
| `DLV-17` | The library MUST call the consumer's tag carrier so that the tag changes the resource content, not only `version_info`. | Envoy hashes `typed_config` only; `name` and `version_info` are not hashed. | [Envoy §4][envoy]; `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:136`; `cko@537838d: internal/xds/store.go:139-154` | [0004][a4], [0005][a5] |
| `DLV-18` | The library MUST overwrite the `version_info` of an ACK that carries the current nonce with the version it sent. | An ACK must not trigger a resend, whatever version it claims. | [CKO §3][cko] row 12; `cko@537838d: internal/xds/server.go:613-620`; test `internal/xds/request_test.go:84` | [0005][a5] |
| `DLV-19` | On reconnect the library MUST serve the same content again when the proxy reports a tag of the current content, so the proxy keeps its filter. | Envoy skips building equal content, so a reconnect costs no rebuild. | [CKO §4][cko]; `cko@537838d: internal/xds/store.go:375-416` | [0005][a5] |
| `DLV-20` | The library MUST never use another process's tag for new content, and MUST serve the current tag to any version it cannot parse. | Another replica may have sent the same tag, and older releases used other version forms. | [CKO §3][cko] rows 20, 21; `cko@537838d: internal/xds/store.go:68-89`, `store.go:221-236`, `store.go:335-366` | [0005][a5] |
| `DLV-21` | A consumer without a tag carrier MUST get rejection detection and the rejection signal, and no retry. | Retrying identical content is acknowledged without being built. | [Envoy §4][envoy]; [envoy #48760](https://github.com/envoyproxy/envoy/issues/48760) | [0004][a4], [0005][a5] |
| `DLV-22` | With a tag carrier, the library MUST refuse at publish time a resource that cannot carry a tag. | Without a tag the library cannot guarantee recovery from a rejection. | [CKO §13][cko]; `cko@537838d: internal/xds/store.go:111-112`; test `internal/xds/store_test.go:552` | [0004][a4] |
| `DLV-23` | A failed tagging or rendering MUST NOT produce a partial config; the library MUST send a resource the proxy rejects as a whole. | A proxy must reject, not apply part of a config. | [CKO §3][cko] row 7; `cko@537838d: internal/xds/store.go:135-154`; commit `39f9b1e` | [0005][a5] |
| `DLV-24` | A tag MUST hold no copy of the configuration; the library MUST produce the tagged bytes at send time. | Per-retry snapshots copied megabytes of configuration. | [CKO §4, §6][cko]; `cko@537838d: internal/xds/store.go:91-95`, `store.go:156-183`; commit `39f9b1e` | [0005][a5] |

More evidence for this group:

- `DLV-03`: the maintainers closed "Resource is constantly re-sent if NACKed" as not planned ([go-control-plane #962](https://github.com/envoyproxy/go-control-plane/issues/962)); kgateway measured the loop as "thousands of responses per second per type" (`kgateway@bb9b486bbd: pkg/kgateway/setup/cache_watch_policy.go:39-52`).
- `DLV-06`: several proxies that reject the same tag advance the key once (`cko@537838d: internal/xds/store.go:438-451`). The upstream bug is open, and two fixes are open and unmerged ([envoy #49096](https://github.com/envoyproxy/envoy/pull/49096), [envoy #49640](https://github.com/envoyproxy/envoy/pull/49640)).
- `DLV-07`: there is deliberately no attempt limit; see `DLV-63`.
- `DLV-09`: new content fires a waiting timer at once, except for a stream that rejected the newly published content (`cko@537838d: internal/xds/server.go:966-985`, `internal/xds/store.go:367-372`). An ACK does not cancel a pending retry (`server.go:658-659`).
- `DLV-10`: on resubscribe the library never serves a tag the proxy was sent and did not acknowledge (`cko@537838d: internal/xds/server.go:829-851`; commit `fc7dcb1`).
- `DLV-13`: the legacy mux calls a named watch only when the response contains one of its names, so an omitted resource changes nothing (`envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_mux_impl.cc:533-536`). The unified mux, default on `main` (1.41.0-dev), calls the watch with an empty list (`envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/watch_map.cc:365-378`), and ECDS then rejects it with "Unexpected number of resources". [Envoy §1][envoy] is the authority on this point.
- `DLV-14`: the GCP notes describe the loop without the mux distinction ([GCP §3][gcp] Inferences). It is kept here as an inference that was not reproduced.

### Limits and quotas (`LIM-`)

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `LIM-01` | The library MUST cap concurrent streams per replica. | One tenant must not take all streams. | [CKO §5, §8][cko]; `cko@537838d: internal/xds/server.go:344-367`; `internal/xds/limits.go:123-141` | [0008][a8] |
| `LIM-02` | The library MUST cap streams per pod, per identity and per namespace, sized from the capacity hint. | Workloads that share a ServiceAccount share access, so per-pod and per-identity caps narrow the damage. | [CKO §5][cko]; `cko@537838d: internal/xds/server.go:57-62`, `server.go:344-367` | [0008][a8], [0007][a7] |
| `LIM-03` | The library MUST bound connections that have no admitted stream, globally and per source, and MUST evict from the source that holds the most. | A connection flood from one source must not exhaust the listener. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:898-1018`, `listener.go:1035-1048` | [0008][a8] |
| `LIM-04` | The library MUST never close a connection that has an admitted stream to make room. | Legitimate streams must not be evicted by newcomers. | [CKO §5][cko]; `cko@537838d: internal/xds/listener.go:1075-1095` | [0008][a8] |
| `LIM-05` | The library MUST limit failed authentications per source, and MUST charge only tokens the reviewer rejected. | Invalid tokens otherwise reach the API server at line rate, and a backend error must not lock out a source. | [CKO §5, §6][cko]; `cko@537838d: internal/xds/auth_limiter.go:40-65`, `auth_limiter.go:118-141`; commit `d411383` | [0008][a8] |
| `LIM-06` | The failure limiter MUST still charge a rejected token when the caller left during the review. | A caller could otherwise reset mid-review to avoid the charge. | [CKO §5][cko]; `cko@537838d: internal/xds/auth.go:233-239`; test `internal/xds/admission_test.go:633` | [0008][a8] |
| `LIM-07` | The failure limiter MUST key sources from the parsed peer address, and MUST bound its bucket map with a shared overflow bucket. | A string `host:port` address put every peer in one bucket, and an unbounded map is a memory tool. | [CKO §3, §5][cko]; `cko@537838d: internal/xds/auth_limiter.go:29-38`, `auth_limiter.go:100-116`, `auth_limiter.go:143-185` | [0008][a8] |
| `LIM-08` | The library MUST charge every full response to a budget per identity. | A proxy must not force repeated full responses. | [CKO §4, §5][cko]; `cko@537838d: internal/xds/server.go:759-774`, `server.go:1073-1122` | [0008][a8] |
| `LIM-09` | The library MUST bound every client-supplied string, and MUST truncate the rejection message and drop its details. | Unbounded strings and node metadata hold memory and reach logs. | [CKO §3][cko] row 14; `cko@537838d: internal/xds/server.go:674-698`; commit `87836c5` | [0008][a8] |
| `LIM-10` | The library MUST validate its limits at startup and reject inconsistent combinations. | An inconsistent pair, such as a revalidation interval longer than the staleness bound, defeats a control silently. | [CKO §8][cko]; `cko@537838d: internal/xds/limits.go:206-244` | [0008][a8] |
| `LIM-11` | The library MUST refuse with `ResourceExhausted` when a limit, budget or queue is exceeded. | The proxy and the operator need one consistent signal for saturation. | [CKO §10][cko]; `cko@537838d: internal/xds/server.go:331`, `server.go:358`, `server.go:773` | [0008][a8] |
| `LIM-12` | The library MUST expose every carried-over limit as configuration with the CKO default. | An operator must size streams, sources, timeouts and the failure budget to a fleet. | [CKO §8][cko]; `cko@537838d: internal/xds/limits.go:38-84`, `limits.go:144-162` | [0001][a1], [0008][a8] |

More evidence for this group:

- `LIM-03`: the eviction order is idle first, then in-request, and connections with a token under review last; IPv6 sources are keyed by `/64` ([CKO §5][cko]). The rank "module download" in CKO belongs to the asset route, which the library does not carry (`TRN-62`).
- `LIM-05`: stated residual risk in CKO: the budget is per source address, so gateways behind one address share it (`cko@537838d: internal/xds/limits.go:272-276`).
- `LIM-08`: the budget is keyed by pod UID, or by ServiceAccount scaled by its pod count ([CKO §4][cko], Cost control).
- `LIM-12`: Appendix A lists each field and constant, and which ones are Coraza-specific or unused.

### Observability (`OBS-`)

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `OBS-01` | The library MUST register its metrics on a Prometheus registerer the consumer supplies, with a consumer-chosen prefix. (New) | CKO hard-codes the `coraza_` prefix in every name. | [CKO §7, §13][cko]; `cko@537838d: internal/xds/metrics.go:64-149` | [0009][a9] |
| `OBS-02` | The library MUST export the generic metric families of Appendix B, with label values from fixed, enumerated sets only. | One dashboard and one alert set can then serve every consumer, and cardinality stays bounded. | [CKO §7][cko]; `cko@537838d: internal/xds/metrics.go:61-189`, `metrics.go:258-282` | [0009][a9] |
| `OBS-03` | The library MUST give the consumer an event for each ACK and each rejection, with the verified identity and the resource name. (New) | A rejection is otherwise invisible, and for a security filter that means stale rules until the next change. | [CKO §12][cko]; `cko@537838d: design/002-ecds-rule-distribution.md:82`; [Istio §2][istio] (inference) | [0009][a9], [0005][a5] |
| `OBS-04` | The library MUST provide generic readiness: listener bound, serving certificate loaded, CA loaded. | Only this part of CKO's three checks is generic. | [CKO §9][cko]; `cko@537838d: internal/xds/listener.go:334-349`; `internal/xds/ca.go:74-80` | [0009][a9] |
| `OBS-05` | Certificate expiry MUST be reported and MUST NOT change readiness. | CKO's readiness "deliberately ignores" expiry; the notes do not record the reason. | [CKO §5, §9][cko]; `cko@537838d: internal/xds/certexpiry.go:32-45`, `certexpiry.go:103-125` | [0008][a8], [0009][a9] |
| `OBS-06` | The library MUST emit audit events for authentication and authorization decisions, without tokens or payloads. (New) | Without a record nobody can show who was served or refused. | [Sec §9, §10][sec] (R1); `CKO@b008a6c: internal/xds/server.go:753-755` | [0009][a9] |
| `OBS-07` | The library MUST write structured logs through a logger the consumer supplies. (New) | CKO hard-codes its logger names. | [CKO §13][cko]; `cko@537838d: internal/xds/deps.go:88-101` | [0009][a9] |
| `OBS-08` | The library MUST bound every client-supplied string before it is kept or logged. | Peer-controlled strings in logs allowed log injection elsewhere. | [Sec §9][sec]; `CKO@b008a6c: internal/xds/server.go:674-698`; CVE-2025-25294 ([GHSA-mf24-chxh-hmvj](https://github.com/envoyproxy/gateway/security/advisories/GHSA-mf24-chxh-hmvj)) | [0009][a9] |
| `OBS-09` | The library MUST use fixed status strings for every refusal and close cause. | Detail in errors leaks state to an unauthenticated peer. | [CKO §5][cko]; `cko@537838d: internal/xds/server.go:413-428`, `server.go:700-703`, `server.go:776-783` | [0009][a9] |
| `OBS-10` | The documentation MUST state that payloads are visible in the proxy's `/config_dump`, and that secrets belong in SDS-typed resources. | Envoy redacts only fields annotated `sensitive`, and the Wasm configuration fields have no such annotation. | [Envoy §7][envoy]; [Sec §4][sec]; `envoy@b45fd5c: api/envoy/extensions/wasm/v3/wasm.proto:117,181` | [0009][a9] |
| `OBS-11` | The documentation MUST state that an ACK is not proof that the filter is running. | The protocol says an ACK means "valid when evaluated in isolation". | [Envoy §1][envoy]; `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:397-400, 447-451` | [0005][a5], [0009][a9] |

More evidence for this group:

- `OBS-02`: CKO's stated rule is "Labels never carry hashes, nonces, tokens, proxy IDs, rule bodies, or RuleData" (`cko@537838d: internal/xds/metrics.go:29-30`).
- `OBS-04`: the consumer adds its own content gates ([ADR-0009][a9]); CKO's `xds-assets` and `xds-publication` checks stay in CKO ([CKO §9][cko]).
- `OBS-05`: CKO exports gauges for the leaf and the CA chain, a verified gauge, a daily warning from 30 days out and an error once expired (`cko@537838d: internal/xds/certexpiry.go:198-210`).
- `OBS-06`: the notes propose these fields as an inference: decision, a reason code from a fixed set, verified identity, the resource name only after shape validation, and the source address ([Sec §9][sec] Inferences). See `OBS-41`.

### Consumer contract and API stability (`API-`)

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `API-01` | The public API MUST consist of the library's own types plus Envoy protobuf messages such as `TypedExtensionConfig`. | A go-control-plane upgrade must not break consumers. | [GCP §5][gcp]; `cko@537838d: internal/xds/store.go:512` | [0003][a3] |
| `API-02` | The consumer contract MUST be five inputs: resource source, optional tag carrier, authorization decision, change signals, attachment. | This is the seam CKO's code already isolates. | [CKO §13][cko]; `cko@537838d: internal/xds/server.go:77`, `server.go:345`, `server.go:749`, `server.go:866` | [0004][a4] |
| `API-03` | The resource source MUST supply, per content key: the resource name, an opaque content version and one `TypedExtensionConfig`; plus the signal "this key is withdrawn". | The store keeps only metadata and one decoded copy per key. | [CKO §13][cko]; `cko@537838d: internal/xds/store.go:296-320`, `store.go:501-513` | [0004][a4] |
| `API-04` | The content key MUST be distinct from the resource name. | A stable key survives a change of the object's UID, which the resource name carries. | [CKO §13][cko]; `cko@537838d: internal/xds/store.go:296-300` | [0004][a4] |
| `API-05` | The tag carrier MUST be an optional consumer function: given a resource and a tag string, it returns a resource with different content and the same meaning. | Which inert field can carry a tag depends on the payload type. | [CKO §3, §13][cko]; `cko@537838d: internal/xds/store.go:113-154` | [0004][a4] |
| `API-06` | The library MUST accept three change signals: publish, withdraw, and "authorization for this resource changed". | The library must close affected streams at once and wake waiting retries. | [CKO §13][cko]; `cko@537838d: internal/controller/publication_controller.go:149`, `publication_controller.go:266-275`, `publication_controller.go:412-418` | [0004][a4] |
| `API-07` | The public API MUST be declared unstable (`v0`) until two consumers run on it: CKO and one consumer that is not a Wasm filter. | Every "generic" classification is a reading of one implementation. | [CKO §13][cko] Gaps | [0001][a1] |
| `API-08` | The library MUST be one Go module, with the TokenReview authenticator and the file-watching certificate source in their own packages. | A multi-module split broke dependency upgrades for go-control-plane's users. | [go-control-plane #1074](https://github.com/envoyproxy/go-control-plane/issues/1074); [GCP §4][gcp] | [0012][a12] |
| `API-09` | The listener, authentication, authorization and limit code MUST stay free of ECDS-specific logic. | SDS secrets, the second kind, reuse them. | [Use §3, §6][use]; `cko@537838d: internal/xds/server.go:19-43` | [0002][a2] |
| `API-10` | The library MUST serve correctly when every replica serves from its own memory, with no shared state. | Multi-replica serving then needs no leader election in the library. | [CKO §9][cko]; `cko@537838d: internal/xds/store.go:254-262`; `internal/xds/delivery.go:73-75` | [0004][a4], [0012][a12] |

More evidence for this group:

- `API-01`: the go-control-plane types to hide are listed in [GCP §5][gcp] Inferences (`Callbacks`, `ConfigWatcher`, `Subscription`, `SnapshotCache`, `ResourceSnapshot`, `types.ResponseType`, `log.Logger`, stream IDs, `StatusInfo`).
- `API-02`: `server.go` and `delivery.go` already depend on the authorization index through five calls only ([CKO §1][cko] Inferences).
- `API-05`: whether one tag-carrier hook is safe for arbitrary filter types is UNVERIFIED ([CKO §13][cko] Gaps). See section 10.

### Attachment fragments (`ATT-`)

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `ATT-01` | The library MUST build, as Envoy protobuf messages, the `config_discovery` block and the gRPC service definition. (New) | The fragment is the same protobuf on every control plane that allows patching (inference). | [Use §1][use] Inferences; `envoy@b45fd5c1: api/envoy/config/core/v3/config_source.proto:286-302` | [0010][a10] |
| `ATT-02` | The fragment MUST be built from the same configuration object that configures the server. (New) | In CKO the proxy's and the server's message limits are two independent constants today. | [CKO §10][cko] Inferences; `cko@537838d: internal/controller/engine_controller_envoyfilter.go:71`; `internal/xds/limits.go:40` | [0010][a10] |
| `ATT-03` | The first release MUST produce the `google_grpc` form with a token file. | `envoy_grpc` needs a cluster that is static in the bootstrap, which a third party beside Istio cannot add. | [Envoy §2, §6][envoy]; `envoy@b45fd5c1a6: source/common/config/utility.cc:123-134` | [0010][a10], [0006][a6] |
| `ATT-04` | The filter `name` in the fragment MUST equal the served resource name. | The name is the resource identifier and "must match the served resource". | [CKO §10][cko]; `cko@537838d: internal/controller/engine_controller_envoyfilter.go:365-421`; `envoy@b45fd5c1a6: docs/root/configuration/overview/extension.rst:39` | [0010][a10] |
| `ATT-05` | The fragment's `grpc.max_receive_message_length` MUST equal the server's send limit. | A response larger than the proxy accepts is undeliverable. | [CKO §10][cko]; `cko@537838d: internal/controller/engine_controller_envoyfilter.go:423-462` | [0010][a10] |
| `ATT-06` | The fragment MUST carry the CA, the authority and the credential source that match the listener. | A proxy config without a pinned CA once sent its token over unverified TLS. | [CKO §10][cko]; CVE-2026-52724 ([GHSA-wvmp-6r4v-j6cv](https://github.com/kumahq/kuma/security/advisories/GHSA-wvmp-6r4v-j6cv)) | [0010][a10] |
| `ATT-07` | The fragment MUST set `set_node_on_first_message_only: true`. | CKO claim: node metadata is about 47 KB and "almost all of every request". | [CKO §3][cko] row 10; `cko@537838d: internal/controller/engine_controller_envoyfilter.go:403-405`; commit `be61a68` | [0010][a10] |
| `ATT-08` | The fragment MUST set `credentials_factory_name: envoy.grpc_credentials.file_based_metadata`. | CKO claim, no other source: the default credentials factory silently drops `from_plugin` call credentials. | [CKO §3][cko] row 17; `cko@537838d: internal/controller/engine_controller_envoyfilter.go:75-77`, `engine_controller_envoyfilter.go:430-432` | [0010][a10] |
| `ATT-09` | The fragment MUST take the default config, the accepted type URLs and the failure policy from the consumer. | Whether to fail open or closed is a product choice. | [CKO §10][cko]; `cko@537838d: internal/controller/engine_controller_envoyfilter.go:380-389` | [0010][a10] |
| `ATT-10` | The documentation MUST give the Istio `EnvoyFilter` wrapping with CKO as the worked example, including the rule that an attachment without a target is refused. | An untargeted `EnvoyFilter` could apply namespace-wide or mesh-wide. | [CKO §10][cko]; `cko@537838d: internal/controller/engine_controller_envoyfilter.go:180-185`, `engine_controller_envoyfilter.go:242-248` | [0010][a10] |

More evidence for this group:

- `ATT-03`: the working fragment is in [CKO §10][cko]: `api_type: GRPC`, `transport_api_version: V3`, `resource_api_version: V3`, one `grpc_services` entry, `target_uri`, inline `root_certs`, and a `from_plugin` credential with `header_key: authorization` and `header_prefix: "Bearer "`.
- `ATT-03`: `file_based_metadata` re-reads the token file on each call (`envoy@b45fd5c1a6: source/extensions/grpc_credentials/file_based_metadata/config.cc:66-79`).
- `ATT-05`: the value in CKO is 16,777,216. The gRPC C-core receive limit for `google_grpc` without this channel argument is UNVERIFIED ([Envoy §5][envoy] Gaps).
- `ATT-09`: Envoy rejects `apply_default_config_without_warming` without a `default_config` (`envoy@b45fd5c1a6: source/common/http/filter_chain_helper.h:177-181`).

### Testing (`TST-`)

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `TST-01` | The library MUST publish a test package with the Envoy ECDS client model, a fake authenticator, the loopback TLS fixture and a conformance suite. | A consumer can then prove its tag carrier and authorization decision without a cluster. | [CKO §11][cko]; `cko@537838d: internal/xds/proxymodel_test.go:50-67`; `internal/xds/listener_test.go:61-98` | [0011][a11] |
| `TST-02` | The conformance suite MUST be built from CKO's admission and request tests, parameterised by the consumer's authorization decision. | Those tests check generic behaviour only. | [CKO §11][cko] Inferences; `cko@537838d: internal/xds/admission_test.go:332-334` | [0011][a11] |
| `TST-03` | The client model MUST keep the invariant that a proxy never accepts content it did not build, and MUST be generalised beyond Wasm. | It is the only executable statement of the quirk the retry tag exists for. | [CKO §11][cko]; `cko@537838d: internal/xds/proxymodel_test.go:79-88`, `proxymodel_test.go:158-167` | [0011][a11] |
| `TST-04` | The library's CI MUST run end-to-end tests against real Envoy: the latest release, `main`, and the proxy build of each supported control plane, starting with `istio/proxy`. | The unified mux became the default on `main`, and proxy builds differ in compiled extensions. | [Envoy][envoy] version table; `envoy@b45fd5c1a6: source/common/runtime/runtime_features.cc:254` | [0011][a11] |
| `TST-05` | Request parsing MUST have fuzz tests. | Most Istio bulletins in scope include a crash reachable by a low-privilege or unauthenticated party. | [Istio §9][istio] Inferences | [0011][a11] |
| `TST-06` | The NACK algorithm MUST keep its model-based tests. | It is the hardest part of the code to change safely. | [CKO §11][cko]; `cko@537838d: internal/xds/proxymodel_test.go:556`, `:860`, `:999` | [0005][a5], [0011][a11] |
| `TST-07` | Extraction MUST begin with a mechanical move of the generic files with their tests green, before any behaviour change. | The code already passed review and about 244 tests. | [CKO §1, §11][cko] | [0001][a1] |
| `TST-08` | When the matrix first runs, a result MUST be recorded for each unverified item in section 10. | The research read code and did not run it. | [CKO §11][cko] Gaps; [Envoy §4][envoy] Gaps | [0011][a11] |

More evidence for this group:

- `TST-01`: the transport abuse harness drives raw HTTP/2 frames with a chosen initial window (`cko@537838d: internal/xds/admission_test.go:98`), and the stack wires a fake TokenReview that can reject or delay (`internal/xds/server_test.go:80-150`).
- `TST-04`: `google_grpc` and `file_based_metadata` are build-time options, present in `istio/proxy` (`istio-proxy@82aba31a60: bazel/extension_config/extensions_build_config.bzl:48`) and commented out in Cilium's proxy build (`cilium-proxy@0c9c33f: envoy_build_config/extensions_build_config.bzl:11`).
- `TST-06`: the model states that Envoy's unified mux "is not modelled" (`cko@537838d: internal/xds/proxymodel_test.go:53`). See `TST-41`.
- `TST-07`: pass status of CKO's tests at HEAD is UNVERIFIED, because the tests were read and not run ([CKO §11][cko] Gaps).

### Release, dependency and security process (`REL-`)

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `REL-01` | The library MUST be a new, separately versioned Go module whose first content is CKO's generic serving-plane code. | Go forbids importing CKO's `internal/` package from another module. | [CKO §1][cko]; [Prior Q1][prior] | [0001][a1] |
| `REL-02` | The library MUST have its own security policy and release discipline. | A library flaw becomes a flaw in every consumer. | [Sec §7][sec] Inferences | [0001][a1] |
| `REL-03` | The library MUST declare minimum versions: grpc-go 1.84.0 or patched 1.82.2 and 1.83.2, `golang.org/x/net` 0.60.0, and Go 1.26.9 or 1.27.2. | Transport fixes land often. | [Sec §6, §10][sec]; [GO-2026-6603](https://pkg.go.dev/vuln/GO-2026-6603); [GHSA-2v4p-qf9q-27wj](https://github.com/grpc/grpc-go/security/advisories/GHSA-2v4p-qf9q-27wj) | [0008][a8] |
| `REL-04` | The library MUST state a policy for tracking transport advisories. | The status of grpc-go for two HTTP/2 attacks was not confirmed from a primary source. | [Sec §6][sec] Gaps; [VU#767506](https://kb.cert.org/vuls/id/767506); [VU#421644](https://kb.cert.org/vuls/id/421644) | [0008][a8] |
| `REL-05` | Release notes MUST record the minimum supported go-control-plane version whenever the library adapts to an upstream change. | go-control-plane is pre-1.0 with no written compatibility policy. | [GCP §5][gcp]; [go-control-plane #1606](https://github.com/envoyproxy/go-control-plane/pull/1606) | [0003][a3] |
| `REL-06` | Code moved from CKO MUST keep its copyright headers and Apache-2.0 attribution. | CKO is Apache-2.0, so its code can be moved with attribution. | [Prior Q4][prior]; `https://github.com/networking-incubator/coraza-kubernetes-operator/blob/537838dc/internal/xds/server.go#L1-L15` | [0001][a1] |
| `REL-07` | The documentation MUST state the RBAC footprint: one rule, `create` on `tokenreviews`, needed only with the TokenReview authenticator. | The server needs very little privilege, and privilege creep is a recorded risk. | [Sec §9][sec] | [0012][a12] |
| `REL-08` | A design difference between CKO and the second consumer MUST be resolved in the library before `v1` is tagged. | The generic boundary is proven by one consumer only. | [CKO §13][cko] Gaps | [0001][a1] |
| `REL-09` | A support claim for a control plane MUST be backed by a CI job on that control plane's proxy build. | Envoy Gateway, Kuma and Cilium attachment is "the API can express it", not "it works". | [Use §1][use] Gaps | [0011][a11], [0010][a10] |

More evidence for this group:

- `REL-03`: go-control-plane `v0.15.0` itself requires `go 1.26.0` and `grpc v1.84.0`, and its `main` already requires `go 1.26.11` and `grpc v1.85.0` (`gcp@v0.15.0: go.mod`; `gcp@bb8feea8b6: go.mod:3,17`).
- `REL-03`: the fix for CVE-2026-84304 is listed as grpc-go 1.83.1 only ([GHSA-vp52-pcj8-j9qc](https://github.com/grpc/grpc-go/security/advisories/GHSA-vp52-pcj8-j9qc)). The notes do not record whether the patched 1.82.2 line contains it. See section 10.
- `REL-04`: CKO serves gRPC through `golang.org/x/net/http2.Server` and `grpc.Server.ServeHTTP`, so a different advisory stream applies than for grpc-go's own transport (`CKO@b008a6c: internal/xds/listener.go:180-196,421`, [Sec §6][sec]).

**Recap:** The MUST list carries CKO's hardened behaviour over unchanged and adds what the ADRs decided on top: pluggable authentication, a mandatory audience, panic recovery on streams, CA reload, delivery signals, a configurable metric prefix, attachment fragments and a published test kit.

---

## 3/11 — The library SHOULD add these refinements, because the notes recommend them but no ADR makes them binding

Most rows rest on an inference in the notes or on an ADR follow-up item. The ADR column names the nearest owning decision.

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `TRN-40` | The library SHOULD classify expected disconnects (EOF, `Canceled`, `DeadlineExceeded`, GOAWAY or RST_STREAM with NO_ERROR) apart from internal errors. | Expected disconnects must not hide real stream errors in metrics. | [Istio §1][istio]; `istio@a68857f046: pilot/pkg/grpc/grpc.go:132-183` | [0009][a9] |
| `TRN-41` | The library SHOULD turn the hard-coded transport constants of Appendix A into options where they encode a deployment assumption, with the CKO value as default. | Extraction surfaces hidden coupling, such as constants that assume one Envoy per pod. | [CKO §8, §13][cko]; `cko@537838d: internal/xds/listener.go:52-111` | [0001][a1] |
| `TRN-42` | The library SHOULD confirm each numeric default against real Envoy in the version matrix. | Defaults for header list size and keepalive enforcement are not backed by measurement against Envoy. | [Sec §6, §10][sec] Gaps | [0008][a8] |
| `AUN-40` | The library SHOULD add a mutual-TLS authenticator for SPIFFE identities as the next implementation. | Mutual TLS removes token replay, and Envoy Gateway, kgateway and Cilium have no usable token. | [Sec §2, §10][sec]; [Use §1, §5][use]; `istio@a68857f: pkg/spiffe/spiffe.go:319-353` | [0006][a6] |
| `AUN-41` | That authenticator SHOULD take the identity only from the URI SAN that `crypto/x509` parsed on the verified leaf, require exactly one URI SAN, and check the trust domain. | Hand-parsed SANs and identities taken from another certificate in the chain both produced advisories. | [Sec §2][sec]; CVE-2026-145366 ([GHSA-jjv7-h974-mjch](https://github.com/advisories/GHSA-jjv7-h974-mjch)); CVE-2026-83620 ([GHSA-33qq-jq9c-6gcc](https://github.com/cilium/cilium/security/advisories/GHSA-33qq-jq9c-6gcc)) | [0006][a6] |
| `AUN-42` | The TokenReview authenticator SHOULD take the review client as an interface, so the consumer supplies the client and the RBAC. | The library then needs no privilege of its own (inference). | [Sec §9][sec] Inferences | [0012][a12], [0006][a6] |
| `AUN-43` | The library SHOULD enforce the stream lifetime with its own timer, or document that a stream can outlive its jittered lifetime by up to one revalidation interval. | CKO enforces the lifetime only on the revalidation tick (inference). | [CKO §5][cko] Inferences; `cko@537838d: internal/xds/auth.go:541`, `auth.go:556-560` | [0006][a6] |
| `AUZ-40` | The library SHOULD call an optional consumer "refresh now" hook before each periodic revalidation pass. | CKO's registry asks its index for a full refresh before each pass. | [CKO §13][cko]; `cko@537838d: internal/xds/auth.go:520-522` | [0007][a7] |
| `AUZ-41` | The documentation SHOULD state that a proxy keeps enforcing a config it already holds after revocation. | The server stops delivery; it cannot erase what a proxy holds. | [Sec §3][sec]; `CKO@b008a6c: design/002-ecds-rule-distribution.md:134` | [0007][a7] |
| `AUZ-42` | If payloads are sensitive, the project SHOULD measure response timing as an existence oracle. | No source examined timing side channels on xDS authorization. | [Sec §3][sec] Gaps | [0007][a7] |
| `DLV-40` | The library SHOULD log an acceptance once per version. | CKO claim: a proxy may repeat its ACK. | [CKO §3][cko] row 13; `cko@537838d: internal/xds/server.go:663-668`; test `internal/xds/request_test.go:275` | [0005][a5] |
| `DLV-41` | The library SHOULD expose the content version each replica serves. | Cross-replica consistency cannot be guaranteed by the library alone, so the consumer needs to detect skew (inference). | [Sec §5][sec] Inferences | [0004][a4] |
| `DLV-42` | If go-control-plane ships NACK-aware state-of-the-world handling, the project SHOULD re-evaluate how much of the NACK algorithm can be delegated. | The only active upstream work is delta-only and still open. | [GCP §4][gcp]; [go-control-plane #1605](https://github.com/envoyproxy/go-control-plane/pull/1605) | [0003][a3] |
| `DLV-43` | If Envoy merges a fix for issue #48760, the library SHOULD keep the tag for older proxies and document from which Envoy version it is unnecessary. | Two fixes are open and unmerged. | [Envoy §4][envoy]; [envoy #49096](https://github.com/envoyproxy/envoy/pull/49096); [envoy #49640](https://github.com/envoyproxy/envoy/pull/49640) | [0004][a4] |
| `LIM-40` | The library SHOULD expose the largest deliverable resource size: the send limit minus a reserve for the response envelope. | A resource that only fits without the wrapper "is Ready but undeliverable". | [CKO §8][cko]; `cko@537838d: internal/xds/limits.go:86-92` | [0008][a8] |
| `LIM-41` | The documentation SHOULD state the fairness caveats of per-source limits. | Sources behind one address share a pool and a failure budget, and a large scale-up can see brief refusals. | [CKO §12][cko]; `cko@537838d: internal/xds/limits.go:260-263`, `limits.go:272-276` | [0008][a8] |
| `LIM-42` | The library SHOULD spend shared budgets only after authentication, or keep separate budgets before and after it. | A per-source limiter is weak behind host networking and NAT, so it must be combined with global limits (inference). | [Sec §6][sec] Inferences; [Istio §1][istio] Inferences | [0008][a8] |
| `OBS-40` | The library SHOULD export every enumerated label child at 0 from the start. | Then `rate()` and `absent()` see 0 and not "no data". | [CKO §7][cko]; `cko@537838d: internal/xds/metrics.go:165-172` | [0009][a9] |
| `OBS-41` | Audit events SHOULD be rate-limited and SHOULD carry: decision, a reason code from a fixed set, verified identity, the validated resource name and the source address. | A peer can repeat a refused request at will (inference for the field list). | [Sec §9][sec] Inferences; `CKO@b008a6c: internal/xds/server.go:753-755` | [0009][a9] |
| `OBS-42` | The library SHOULD offer a hook for the consumer's content-readiness gates. | A replica that turns ready with no content makes fresh proxies wait (inference). | [CKO §9][cko] Inferences | [0009][a9] |
| `OBS-43` | Every metric method SHOULD stay nil-safe. | Components can then run without metrics in tests. | [CKO §7][cko]; `cko@537838d: internal/xds/metrics.go:192-198` | [0009][a9] |
| `OBS-44` | Each insecure option in use SHOULD emit a metric as well as the startup warning. | A misconfiguration should stay visible after startup (inference). | [Sec §9][sec] Inferences | [0008][a8] |
| `OBS-45` | The project SHOULD consider a gauge of proxies currently in a rejected state and a time-to-ACK measure. | The notes name both as missing from Istio and useful (inference). | [Istio §7][istio] Inferences; `kgateway@bb9b486: pkg/kgateway/setup/envoy_error.go:29-41` | [0009][a9] |
| `OBS-46` | The documentation SHOULD give a fail-closed table, control by control. | Each control has an obvious fail-closed behaviour that other implementations sometimes got wrong (inference). | [Sec §9][sec] Inferences | [0008][a8] |
| `API-40` | The whole go-control-plane touch surface SHOULD sit in one small internal adapter. | A release like `v0.15.0` then costs one file (inference). | [GCP §5][gcp] Inferences; `cko@537838d: internal/xds/server.go:217-222` | [0003][a3] |
| `API-41` | The certificate source SHOULD use a small file watcher or the standard library in place of controller-runtime's `certwatcher`. | `certwatcher` is the generic code's only controller-runtime import. | [CKO §13][cko]; `cko@537838d: internal/xds/listener.go:47` | [0012][a12] |
| `ATT-40` | The fragment SHOULD convert to a deterministic generic form for wrapping. | CKO converts typed protos through protojson with proto field names, for determinism. | [CKO §10][cko]; `cko@537838d: internal/controller/engine_controller_envoyfilter.go:464-479` | [0010][a10] |
| `ATT-41` | The documentation SHOULD list the proxy build prerequisites and their status per control plane. | The Google gRPC client and `file_based_metadata` are build-time options. | [Use §1][use]; `envoy@b45fd5c1a6: bazel/README.md:626` | [0010][a10] |
| `ATT-42` | The library SHOULD add the `envoy_grpc` form of the fragment together with the mutual-TLS authenticator. | With `envoy_grpc` the credential is the cluster's TLS socket. | [Envoy §6][envoy]; `envoy@b45fd5c1a6: api/envoy/config/core/v3/grpc_service.proto:37-40` | [0010][a10] |
| `TST-40` | The test kit SHOULD name CKO's multi-replica scenarios as conformance cases. | The scenario list already exists in the client-model tests. | [CKO §11][cko] Inferences; `cko@537838d: internal/xds/proxymodel_test.go:775`, `:999`, `:1057` | [0011][a11] |
| `TST-41` | The client model SHOULD cover Envoy's unified mux, or the documentation SHOULD state that only the real-Envoy tests cover it. | The model does not cover the unified mux, which is the default on Envoy `main`. | [CKO §3][cko] Gaps; `cko@537838d: internal/xds/proxymodel_test.go:53` | [0011][a11] |
| `TST-42` | The library SHOULD offer a test-only option that turns protocol-state inconsistencies into panics. | istiod uses such a switch in tests. | [Istio §1][istio]; `istio@a68857f046: pilot/pkg/features/pilot.go:212-217` | [0011][a11] |
| `TST-43` | The library SHOULD carry over CKO's fleet-scale limit tests. | They show that a reconnect storm converges under the default limits. | [CKO §11][cko]; `cko@537838d: internal/xds/peer_limits_test.go:77-79`, `:118-121`, `:262-265` | [0011][a11] |
| `TST-44` | When a hot path gains an allocation, the project SHOULD measure before optimising. | Allocation-free behaviour is a goal, not a tested guarantee. | [CKO §11][cko] | [0011][a11] |
| `TST-45` | Before a payload-neutral tag carrier is offered, the project SHOULD run an experiment against real Envoy. | Whether one exists for arbitrary filter types is UNVERIFIED. | [CKO §13][cko] Gaps | [0004][a4] |
| `REL-40` | The documentation SHOULD state which gRPC transport serves the streams, and which advisories apply to it. | Serving through `x/net/http2` or through grpc-go's transport means different advisory streams (inference). | [Sec §6][sec] Inferences | [0008][a8] |
| `REL-41` | Every go-control-plane upgrade SHOULD pass the library's own protocol-level tests. | Behaviour, not only signatures, changes between minor versions, and upstream's tests contain no NACK case. | [GCP §5][gcp] Inferences; [go-control-plane #1318](https://github.com/envoyproxy/go-control-plane/issues/1318) | [0003][a3] |
| `REL-42` | The Kubernetes packages SHOULD move to their own module only if a non-Kubernetes consumer objects to the dependency graph. | One module keeps releases simple. | [GCP §4][gcp]; [go-control-plane #1074](https://github.com/envoyproxy/go-control-plane/issues/1074) | [0012][a12] |
| `REL-43` | Each release SHOULD re-check the grpc-go status for CVE-2025-8671 and CVE-2023-45288. | CERT/CC lists gRPC as "Affected" or "Unknown" with no vendor statement. | [Sec §6][sec]; [VU#767506](https://kb.cert.org/vuls/id/767506); [VU#421644](https://kb.cert.org/vuls/id/421644) | [0008][a8] |

**Recap:** The SHOULD list is where the notes give advice that no ADR made binding; most of it is documentation, measurement or a refinement of a carried-over control.

---

## 4/11 — The library MUST NOT weaken its defaults, trust the client, interpret payloads or expose upstream types

| ID | Requirement | Reason | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `TRN-60` | The library MUST NOT register Fetch, the delta method, reflection, channelz, pprof, an admin service or a debug xDS type, and MUST NOT offer a helper that does. | Debug surfaces and unimplemented RPC variants repeatedly bypass authorization. | [Sec §4, §10][sec]; CVE-2026-31838 ([GHSA-974c-2wxh-g4ww](https://github.com/istio/istio/security/advisories/GHSA-974c-2wxh-g4ww)); CVE-2026-145238 ([GHSA-635j-qv98-9275](https://github.com/advisories/GHSA-635j-qv98-9275)) | [0008][a8], [0009][a9] |
| `TRN-61` | The library MUST NOT listen in plaintext or without authentication unless an explicitly named insecure option is set. | An xDS interface without authentication let any client with network access read certificates and routing. | [Sec §7][sec]; CVE-2025-64323 ([GHSA-4766-x535-jw3r](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-4766-x535-jw3r)) | [0008][a8] |
| `TRN-62` | The library MUST NOT serve assets on its listener in the first release. | CKO's asset route weaves an unauthenticated route into the hardened listener. | [CKO §13][cko]; `cko@537838d: internal/xds/listener.go:1168-1260` | [0008][a8] |
| `TRN-63` | The library MUST NOT grant trust by source address, loopback included. | Localhost access once allowed impersonating any workload identity. | [Sec §7][sec]; CVE-2022-39388 ([GHSA-6c6p-h79f-g6p4](https://github.com/advisories/GHSA-6c6p-h79f-g6p4)) | [0006][a6] |
| `AUN-60` | The library MUST NOT fall back to a default audience. | The default pod token has the API server as its audience, so a silent default hides the replay class. | [Sec §2][sec]; [TokenReview v1](https://kubernetes.io/docs/reference/kubernetes-api/authentication-resources/token-review-v1/) | [0006][a6] |
| `AUN-61` | The library MUST NOT cache failed authentications. | A negative cache needs a key the attacker cannot vary, or it becomes an eviction or memory tool (inference). | [Sec §6][sec] Inferences; `cko@537838d: internal/xds/auth.go:124-147` | [0006][a6] |
| `AUN-62` | The library MUST NOT close a stream because of a transport or API error during revalidation. | An API-server outage must not turn into a mass reconnect into the recovering API server. | [Sec §6][sec]; `CKO@b008a6c: internal/xds/auth.go:48-51,568-579` | [0006][a6] |
| `AUN-63` | The library MUST NOT substitute a default identity or key when a lookup fails. | A failed key lookup that fell back to default keys allowed forged tokens. | [Sec §7][sec]; CVE-2026-31837 ([GHSA-v75c-crr9-733c](https://github.com/istio/istio/security/advisories/GHSA-v75c-crr9-733c)) | [0006][a6] |
| `AUN-64` | The library MUST NOT take an identity from a header, from the `Node` or from the peer address. | Identity comes only from the authenticator. | [Istio §3][istio]; `istio@a68857f046: security/pkg/server/ca/authenticate/xfcc_authenticator.go:43-56, 81-94` | [0006][a6], [0007][a7] |
| `AUZ-60` | The library MUST NOT read the client's `Node` ID or metadata for any decision. | Every attribute used for authorization must come from the validated credential. | [Sec §3][sec]; CVE-2026-145237 ([GHSA-gf6w-6mxv-5fj4](https://github.com/advisories/GHSA-gf6w-6mxv-5fj4)); CVE-2026-18677 ([GHSA-744g-c785-x65q](https://github.com/kumahq/kuma/security/advisories/GHSA-744g-c785-x65q)) | [0007][a7] |
| `AUZ-61` | The library MUST NOT allow all requests when no authorization decision is supplied. | The unsafe configuration would then be the default one. | [Sec §7][sec] | [0007][a7] |
| `AUZ-62` | The library MUST NOT ship a built-in Kubernetes authorization model. | The library cannot know who owns what; "namespace equals namespace" is wrong for cross-namespace gateways. | [Sec §8][sec] Inferences; `cko@537838d: internal/xds/authorize.go:161-279` | [0007][a7] |
| `AUZ-63` | The library MUST NOT log the client-supplied resource name of an unauthorized request. | A peer can repeat the request at will, and the log would become an existence oracle. | [CKO §5][cko]; `cko@537838d: internal/xds/server.go:752-755`; test `internal/xds/request_test.go:259` | [0007][a7] |
| `DLV-60` | The library MUST NOT answer a rejection with a response. | A rejecting proxy could otherwise drive a hot loop. | [CKO §4][cko]; `cko@537838d: internal/xds/server.go:600-605` | [0005][a5] |
| `DLV-61` | The library MUST NOT serialise "no resource" as an empty successful response. | CKO's design forbids it because Envoy "could interpret" it as removal; Envoy's unified mux rejects it. | [Sec §5][sec]; [Envoy §1][envoy]; `CKO@b008a6c: design/002-ecds-rule-distribution.md:78` | [0005][a5] |
| `DLV-62` | The library MUST NOT serve a tag to a proxy that was sent it and did not acknowledge it. | Envoy acknowledges identical content without building it. | [CKO §4, §6][cko]; `cko@537838d: internal/xds/server.go:829-851`; commit `fc7dcb1` | [0005][a5] |
| `DLV-63` | The library MUST NOT stop retrying after a number of attempts or an amount of time. | Giving up strands a proxy that fails closed. | [CKO §4][cko]; `cko@537838d: internal/xds/server.go:49-53`, `server.go:888` | [0005][a5] |
| `DLV-64` | The library MUST NOT read, validate, log or transform the payload, apart from calling the tag carrier. | Payload semantics need knowledge the library cannot have. | [CKO §13][cko]; [Use §6][use] | [0004][a4] |
| `DLV-65` | The library MUST NOT need leader election or state shared between replicas. | Every replica serves from its own memory. | [CKO §9][cko]; `cko@537838d: design/002-ecds-rule-distribution.md:125` | [0004][a4], [0012][a12] |
| `DLV-66` | The library MUST NOT call `ClearSnapshot` for a key that may have open streams without closing those streams. | The cleared watches would wait forever (inference). | [GCP §3][gcp]; `gcp@v0.15.0: pkg/cache/v3/simple.go:436-443` | [0003][a3] |
| `DLV-67` | The library MUST NOT persist payloads or tokens outside process memory. | CKO keeps payloads in memory only and puts no token in any resource. | [Sec §4, §10][sec] (I9); `CKO@b008a6c: design/002-ecds-rule-distribution.md:125`; `cko@537838d: design/002-ecds-rule-distribution.md:94` | [0004][a4] |
| `DLV-68` | The library MUST NOT fetch remote bytes in the serving process. | Server-side fetching brought SSRF, unbounded reads and plaintext fallback in other projects (inference for the rule). | [Sec §5][sec] Inferences; CVE-2026-41413 ([GHSA-fgw5-hp8f-xfhc](https://github.com/istio/istio/security/advisories/GHSA-fgw5-hp8f-xfhc)) | [0004][a4] |
| `LIM-60` | The library MUST NOT hold a lock shared across identities during I/O, a token review included. | A lock held across remote I/O let one tenant stall all tenants. | [Sec §7][sec]; [GHSA-4q5v-c23h-2v6h](https://github.com/envoyproxy/gateway/security/advisories/GHSA-4q5v-c23h-2v6h) | [0008][a8] |
| `LIM-61` | The library MUST NOT allocate from a peer-declared size before checking it against the limit. | An allocation sized from an attacker-controlled header exhausted memory elsewhere. | [Sec §7][sec]; CVE-2026-53717 ([GHSA-h7pq-86h8-rp5x](https://github.com/envoyproxy/gateway/security/advisories/GHSA-h7pq-86h8-rp5x)) | [0008][a8] |
| `LIM-62` | The library MUST NOT let state keyed by a client-chosen value grow without a bound. | go-control-plane creates a status entry for every node ID that sends a request (inference for the growth). | [GCP §2][gcp] Inferences; `gcp@v0.15.0: pkg/cache/v3/simple.go:453-457` | [0003][a3], [0008][a8] |
| `LIM-63` | The library's limits MUST NOT include CKO's two Coraza payload fields or its two unused fields. | They encode the Coraza plugin's caps, or are never read. | [CKO §8][cko]; `cko@537838d: internal/xds/limits.go:102-119`, `limits.go:58-63` | [0001][a1], [0004][a4] |
| `OBS-60` | The library MUST NOT use an identity, node ID, requested resource name, token, hash, nonce, IP address, numeric count or raw error message as a label value. | Client-controlled labels grow without bound and leak tenant data. | [CKO §7][cko]; `cko@537838d: internal/xds/metrics.go:29-30`; `docs/content/reference/metrics-cardinality.md:123-139` | [0009][a9] |
| `OBS-61` | The library MUST NOT log tokens, headers, a request context, a metadata map or payloads at any level. | Logging a context once printed all metadata, authorization headers included. | [Sec §4][sec]; [GHSA-xr7q-jx4m-x55m](https://github.com/grpc/grpc-go/security/advisories/GHSA-xr7q-jx4m-x55m); CVE-2023-29002 ([GHSA-pg5p-wwp8-97g8](https://github.com/cilium/cilium/security/advisories/GHSA-pg5p-wwp8-97g8)) | [0009][a9] |
| `OBS-62` | The library MUST NOT offer a debug or status endpoint for per-proxy state. | This is the surface that produced advisories elsewhere. | [Istio §8][istio]; [ISTIO-SECURITY-2026-001](https://istio.io/latest/news/security/istio-security-2026-001/) | [0009][a9] |
| `OBS-63` | The generic metric set MUST NOT include CKO's per-object info gauge. | Its label values are consumer objects. | [CKO §7][cko]; `cko@537838d: internal/xds/metrics.go:100-119` | [0009][a9] |
| `API-60` | The library MUST NOT expose go-control-plane Go types, raw callbacks or a custom cache. | Those are the seams through which authorization gets bypassed. | [GCP §5][gcp]; [CKO §2][cko] Inferences | [0003][a3] |
| `API-61` | The core packages MUST NOT import any `k8s.io` or controller-runtime package. | Kuma universal mode, Consul and VM proxies have no Kubernetes API. | [Use §5][use]; [CKO §13][cko] | [0012][a12] |
| `API-62` | The library MUST NOT contain code for a specific filter type, such as built-in Wasm or dynamic-module tagging. | The library would have to track every filter schema. | [CKO §13][cko]; `cko@537838d: internal/xds/store.go:113-133` | [0004][a4] |
| `API-63` | The first release MUST NOT add a resource-type plug-in API. | The kinds are a closed list of two: extension configs and secrets. | [Use §3, §6][use] | [0002][a2] |
| `API-64` | The first release MUST NOT implement any item listed in section 6. | The first release contains only behaviour that one production consumer already exercises. | [Use §6][use] | [0002][a2] |
| `ATT-60` | The library MUST NOT ship wrappers for Istio, Envoy Gateway or Kuma, and MUST NOT depend on their API modules. | Two of the three wrappers are untested and their APIs are unstable. | [Use §1][use]; `gateway@4b0f61c: site/content/en/latest/tasks/extensibility/envoy-patch-policy.md:8,48,773` | [0010][a10] |
| `ATT-61` | The library MUST NOT produce a fragment when no CA is configured. | A missing CA must be an error, never "no verification". | [CKO §10][cko]; `cko@537838d: internal/controller/engine_controller_envoyfilter.go:146-148`; CVE-2026-52724 ([GHSA-wvmp-6r4v-j6cv](https://github.com/kumahq/kuma/security/advisories/GHSA-wvmp-6r4v-j6cv)) | [0010][a10] |
| `ATT-62` | The library MUST NOT let the resource name, message limit, authority, CA or credential source be set separately for the server and for the fragment. | The two sides must agree on values that are security-relevant. | [CKO §10][cko] Inferences | [0010][a10] |
| `TST-60` | The project MUST NOT add tests solely to enforce zero allocations. | The workspace instruction asks for measurement instead. | [CKO §11][cko] (workspace `AGENTS.md`, not a CKO file) | [0011][a11] |
| `REL-60` | The first release MUST NOT be split into several Go modules. | go-control-plane's own module split broke dependency upgrades downstream. | [GCP §4][gcp]; [go-control-plane #1074](https://github.com/envoyproxy/go-control-plane/issues/1074) | [0012][a12] |
| `REL-61` | The library MUST NOT depend on a fork of go-control-plane or on a `replace` directive. | Go does not inherit `replace` directives from dependencies, so every consumer would have to repeat it (inference). | [Prior Q1][prior] Inferences; `kuma@6d104cc: go.mod:299-302` | [0001][a1], [0003][a3] |
| `REL-62` | The library MUST NOT contain code copied from a BUSL-1.1 or unlicensed repository. | Those licences do not allow copying into an Apache-2.0 library. | [Prior Q4][prior]; `https://github.com/hashicorp/consul/blob/f0d9b47d/LICENSE` | [0001][a1] |

More evidence for this section:

- `TRN-60`: grpc-go ships reflection, channelz and an `admin` package as opt-in registrations (`grpc-go v1.85.0: reflection/serverreflection.go:86-146`, `channelz/service/service.go:19`, `admin/admin.go:19-28`).
- `AUZ-60`: CKO pins the first node ID for the stream and uses it only to partition delivery records (`cko@537838d: internal/xds/server.go:785-804`).
- `DLV-66`: the upstream issue is open since 2021 ([go-control-plane #505](https://github.com/envoyproxy/go-control-plane/issues/505)).
- `OBS-60`: the counter-example is istiod's legacy reject gauges with labels `node` and `err` (`istio@a68857f046: pkg/xds/monitoring.go:43-65, 97-106`).
- `OBS-62`: the 2026 fixes to Istio's debug surfaces are listed one by one in [Istio §8][istio]; the [reuse map](reuse-map.md) carries them as anti-patterns.

**Recap:** Every MUST NOT closes a path that produced a published advisory or an upstream breakage elsewhere, or protects payload neutrality and the hidden go-control-plane boundary.

---

## 5/11 — The consumer keeps everything that needs knowledge the library cannot have

The library deliberately leaves these out. Each row is a duty of the consumer, so an implementation plan must not move it into the library.

| ID | The consumer is responsible for | Why the library leaves it out | Evidence | ADR |
| --- | --- | --- | --- | --- |
| `API-80` | A content version that is equal exactly when the bytes are equal on every replica. | The tag scheme replays a foreign tag only when the content version matches. | [CKO §9][cko] Inferences; `cko@537838d: internal/xds/store.go:406-416` | [0004][a4] |
| `API-81` | Rendering, validation, size budgeting and the decision that content is accepted. | These need knowledge of the payload. | [CKO §13][cko]; `cko@537838d: internal/xds/limits.go:222-243` | [0004][a4] |
| `API-82` | A tag carrier for its payload type, and a test of it against the client model. | The inert field differs per filter type; for Wasm it is the VM ID. | [CKO §3, §13][cko]; `cko@537838d: internal/xds/store.go:139-154` | [0004][a4], [0011][a11] |
| `API-83` | Resource names that are collision-free across tenants. | Name collisions let one namespace overwrite another's resource elsewhere. | [Sec §7][sec]; CVE-2026-77531 ([GHSA-xqhm-7xhv-6ppj](https://github.com/cilium/cilium/security/advisories/GHSA-xqhm-7xhv-6ppj)) | [0004][a4], [0007][a7] |
| `API-84` | Content readiness gates and any per-object metric. | "All known resources have content" is a consumer notion. | [CKO §9][cko]; `cko@537838d: internal/xds/readyz.go:94-125` | [0009][a9] |
| `API-85` | Showing "this gateway keeps rejecting" in its own status, built on the delivery signals. | Only the consumer owns a status object. | [CKO §12][cko]; `cko@537838d: design/002-ecds-rule-distribution.md:82` | [0005][a5], [0009][a9] |
| `API-86` | Deployment: replicas, resource limits, lifecycle wiring, and whether serving is separated from writing. | These are deployment decisions. | [Sec §10][sec]; `CKO@b008a6c: design/002-ecds-rule-distribution.md:174-178` | [0012][a12] |
| `AUN-80` | The token audience, and how the proxy obtains the token. | It depends on who owns the proxy Deployment. | [Sec §2, §10][sec]; [Use §1][use] | [0006][a6] |
| `AUN-81` | The RBAC of the server pod's ServiceAccount. | The library needs only `create` on `tokenreviews`; the rest depends on what the authorizer reads. | [Sec §9][sec] | [0012][a12] |
| `AUZ-80` | The mapping from identities to resource names, its source of truth, its staleness value and its revocation signal. | Only the consumer knows which gateway owns which resource. | [Sec §10][sec]; `CKO@b008a6c: internal/xds/authorize.go:94-96` | [0007][a7] |
| `AUZ-81` | RBAC on attachment objects and on pod creation in gateway namespaces, and the cross-namespace consent model. | Pod-create permission in the gateway namespace equals read access to the resource. | [CKO §5][cko] Gaps; `cko@537838d: internal/xds/authorize.go:288-294` | [0007][a7] |
| `AUZ-82` | The tenancy model, and whether one instance may serve mutually hostile tenants. | For hard tenancy the notes advise one server instance, or one cluster, per tenant (inference). | [Sec §8][sec] | [0007][a7] |
| `TRN-80` | Certificate issuance, CA custody and the rotation schedule. | PKI is deployment-specific. | [Sec §10][sec]; `CKO@b008a6c: design/002-ecds-rule-distribution.md:106` | [0008][a8] |
| `TRN-81` | NetworkPolicy and a CNI that enforces it. | It is defence in depth outside the process, and never a substitute for authentication. | [Sec §8][sec]; [Kubernetes multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/) | [0008][a8] |
| `TRN-82` | Serving a module or other asset, on its own listener. | Asset serving is not part of the library's listener in the first release. | [CKO §13][cko]; `cko@537838d: internal/xds/listener.go:1168-1260` | [0008][a8] |
| `TRN-83` | Any debug or profiling endpoint, on a separate authenticated listener. | It must be a deliberate act. | [Sec §4, §10][sec] | [0009][a9] |
| `TRN-84` | The platform TLS policy it passes to the library. | OpenShift profiles and FIPS builds are platform facts. | [Sec §4][sec]; [openshift/api `config/v1/types_tlssecurityprofile.go`](https://github.com/openshift/api/blob/master/config/v1/types_tlssecurityprofile.go) | [0008][a8] |
| `DLV-80` | What goes into a payload: secrets, fetch URLs, digest pinning, and egress allow-lists for proxies. | The library does not interpret payloads. | [Sec §5, §10][sec]; `CKO@b008a6c: design/002-ecds-rule-distribution.md:100-102` | [0004][a4] |
| `DLV-81` | Cross-replica consistency and a single acceptance authority. | Readiness "does not guarantee identical snapshots across replicas". | [CKO §9][cko]; `cko@537838d: design/002-ecds-rule-distribution.md:9`, `:125` | [0004][a4] |
| `DLV-82` | Removing a filter config from proxies, through the host control plane's attachment. | State-of-the-world ECDS cannot remove a resource. | [Envoy §1][envoy]; `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:578-590` | [0002][a2] |
| `DLV-83` | Validating a config before publishing it, ideally against the exact Envoy version. | A bad config can crash or freeze a proxy, and a rejection alone is not a safety net (inference). | [Envoy §8][envoy] Inferences | [0004][a4] |
| `ATT-80` | Creating the object that points proxies at the server, with a target, and refusing an untargeted one. | Only the consumer knows its control plane and its gateway. | [CKO §10][cko]; `cko@537838d: internal/controller/engine_controller_envoyfilter.go:242-248` | [0010][a10] |
| `ATT-81` | The default config, the accepted type URLs and the failure policy. | Fail open or fail closed is a product choice. | [CKO §10][cko]; `cko@537838d: design/002-ecds-rule-distribution.md:112-119` | [0010][a10] |
| `ATT-82` | Confirming that its proxy build has the Google gRPC client and `file_based_metadata`. | Both are build-time options, and the OpenShift proxy image is UNVERIFIED. | [Use §1][use] Gaps; `cko@b008a6c: design/002-ecds-rule-distribution.md:92,156` | [0006][a6], [0010][a10] |
| `ATT-83` | Any second patch its payload needs, such as a cluster for fetching a module. | The module fetch cluster is Wasm-specific. | [CKO §10][cko]; `cko@537838d: internal/controller/engine_controller_envoyfilter.go:303-363` | [0010][a10] |
| `OBS-80` | Securing the proxy admin interface and access to `/config_dump`. | It is outside the server. | [Sec §4][sec]; `envoy@b45fd5c: docs/root/operations/admin.rst:18` | [0009][a9] |
| `OBS-81` | A view of which version each proxy holds, built from the delivery signals. | The library offers no per-proxy introspection. | [CKO §12][cko] | [0009][a9] |

**Recap:** The consumer owns payload meaning, the authorization model, the attachment object, the credential choice and the deployment; the library owns the path between a verified identity and a delivered resource.

---

## 6/11 — The library serves state-of-the-world ECDS and SDS only; everything below is out of scope

### Out of scope by ADR-0002

[ADR-0002][a2] states these exclusions explicitly. `API-64` forbids implementing them in the first release.

| # | Item | Why it is out | Evidence | Revisit when |
| --- | --- | --- | --- | --- |
| O1 | LDS and CDS | They are bootstrap-only. | [Envoy §2][envoy]; `envoy@b45fd5c1a6: api/envoy/config/bootstrap/v3/bootstrap.proto:76-78`, `:84-87` | Not planned |
| O2 | RDS, VHDS, SRDS, EDS, LEDS | They reference objects the host control plane owns, and nothing sequences two servers. | [Envoy §2][envoy] Inferences; [Use §6][use] | Not planned |
| O3 | RTDS | It attaches only through the bootstrap, and no demand was found. | [Use §3][use]; `envoy@b45fd5c1: api/envoy/config/bootstrap/v3/bootstrap.proto:761-769` | Not planned |
| O4 | ADS | Envoy rejects aggregated API types for a non-ADS source. | [Envoy §1][envoy]; `envoy@b45fd5c1a6: source/common/config/subscription_factory_impl.cc:88-91,112-113` | Not planned |
| O5 | Workload-identity SDS | SPIRE owns it, over a node-local socket with a different trust model. | [Use §3, §6][use]; [SPIFFE, Using Envoy with SPIRE](https://spiffe.io/docs/latest/microservices/envoy/) | Not planned |
| O6 | Data-path gRPC services: ext_proc, ext_authz, rate limit, RLQS, access log, tap, load reporting, CSDS | They are not xDS, sit on the request path, and control planes attach them first-class. | [Use §4, §6][use]; `envoy@b45fd5c1: api/envoy/extensions/filters/http/ext_proc/v3/ext_proc.proto:129` | Not planned |
| O7 | Delta xDS | Envoy sends one resource per stream, so delta adds nothing but removal. | [Use §5][use]; `envoy@b45fd5c1: source/common/filter/config_discovery_impl.cc:112-116` | Envoy starts multiplexing ECDS names on one stream |
| O8 | Wildcard and multi-resource streams | Envoy's ECDS client never sends them. | [Envoy §4][envoy]; `envoy@b45fd5c1a6: source/common/filter/config_discovery_impl.cc:112-117` | A client that multiplexes appears |
| O9 | (No longer out of scope) SDS for generic secrets and gateway certificates | Moved into scope on 2026-12-08 and placed on the roadmap; see the addendum. | [Use §3, §6][use]; `istio-api@0b6d841: mesh/v1alpha1/config.proto:636-639,1419` | Not applicable |
| O10 | A resource-type plug-in API, or a generic multi-type xDS framework | It would re-create go-control-plane's scope, and most types have no attachment path. | [Use §6][use]; `gcp@bb8feea: pkg/server/v3/server.go:46-57` | With O9 |
| O11 | Removing a filter config through the server | State-of-the-world ECDS has no removal; only delta `removed_resources` or a TTL removes a config. | [Envoy §1, §3][envoy]; `envoy@b45fd5c1a6: docs/root/api-docs/xds_protocol.rst:578-590` | With O7 |
| O12 | Per-route resources | Routes belong to the host control plane; the alternatives are the composite filter or a payload the extension keys by route. | [Use §5][use] Inferences (no line cited there) | Not planned |

### Also deferred by other ADRs

| # | Item | Why it is deferred | Evidence | ADR |
| --- | --- | --- | --- | --- |
| O13 | Mutual-TLS authenticator | No verified way exists to configure it beside Istio without bootstrap changes (UNVERIFIED end to end). | [Sec §2][sec] Inferences | [0006][a6] |
| O14 | Offline JWT validation | It loses revocation on pod deletion and adds a JWKS fetcher, a known vulnerability class. | [Sec §2][sec]; CVE-2026-145370 ([GHSA-7vw6-2xxx-fch6](https://github.com/istio/istio/security/advisories/GHSA-7vw6-2xxx-fch6)) | [0006][a6] |
| O15 | The `envoy_grpc` form of the fragment | It arrives with the mutual-TLS authenticator. | [Envoy §6][envoy] | [0010][a10] |
| O16 | Wrappers for Envoy Gateway `EnvoyPatchPolicy` and Kuma `MeshProxyPatch` | Both are untested for this use and unstable. | [Use §1][use] | [0010][a10] |
| O17 | Asset serving on the library listener, or an asset helper | A second consumer has to need it first. | [CKO §13][cko] | [0008][a8] |
| O18 | Attaching to a gRPC server the consumer already runs, or an interceptor-only mode | Pre-body controls cannot be expressed that way. | [CKO §5][cko] | [0008][a8] |
| O19 | OpenTelemetry metrics | It is added when a consumer asks, behind the same bounded-label rule. | [Prior Q2][prior] | [0009][a9] |
| O20 | A separate Go module for the Kubernetes packages | It is split only if a non-Kubernetes consumer objects. | [GCP §4][gcp] | [0012][a12] |
| O21 | A pluggable retry-policy interface | It would be an abstraction with one implementation. | [Prior Q2][prior] | [0005][a5] |

The notes list further items as out of scope that no ADR names: the rate-limit config type for `envoyproxy/ratelimit`, non-Envoy proxies such as agentgateway, and controllers that create attachments, fetch OCI images or build modules ([Use §6][use]).

**Recap:** The library serves one named resource per state-of-the-world stream, of one of two kinds: a `TypedExtensionConfig` or, since the 2026-12-08 revision, a `Secret`. ECDS does not wait for SDS.

---

## 7/11 — Appendix A: Defaults carried over from CKO — 13 generic `Limits` fields move, 2 Coraza fields and 2 unused fields stay behind

**Source of the values.** Every value below is copied from [CKO §3, §4, §5, §8][cko]. A value the notes do not give is marked "not recorded".

**Source of the names.** Field names come from the notes. Constant names were confirmed by reading the local read-only CKO checkout on 2026-12-08; the notes name only some of them.

**The last column is a proposal.** The notes say only that a library `Limits` "would drop the two Coraza fields and the two unused fields, and should decide which constants become options" ([CKO §8][cko] Inferences). The column names an ADR where one decides the point.

### A.1 — The 17 fields of CKO's `Limits` struct

Struct at `cko@537838d: internal/xds/limits.go:123-141`; defaults at `limits.go:38-84` and `limits.go:144-162`; flags at `limits.go:246-277`.

| Field (flag) | Default | What it protects | Class | Becomes configuration? |
| --- | --- | --- | --- | --- |
| `MaxMessageBytes` (`--xds-max-message-bytes`) | 16 MiB | gRPC send size; must fit the largest plugin configuration plus framing, and not exceed 16 MiB | Generic bound, Coraza validation | Yes; the Coraza validation stays in CKO |
| `MaxRequestBytes` (`--xds-max-request-bytes`) | 256 KiB | One request message from a proxy | Generic | Yes |
| `WriteTimeout` (`--xds-write-timeout`) | 30 s | Per-chunk and per-flush write progress, the connection write-byte timeout, asset writes | Generic | Yes; the asset part stays in CKO |
| `MaxDecodedDataBytes` (`--xds-max-decoded-data-bytes`) | 6 MiB | RuleData bytes per Engine (plugin cap 8 MiB) | Coraza | No; stays in CKO (`LIM-63`) |
| `MaxDataFiles` (`--xds-max-data-files`) | 1024 | RuleData files per Engine (plugin cap 1024) | Coraza | No; stays in CKO (`LIM-63`) |
| `MaxStreams` (`--xds-max-streams`) | 512 | Concurrent streams per replica; also sizes the unadmitted-connection pool, authentication slots, review permits and delivery records | Generic | Yes |
| `MaxStreamsPerIdentity` (`--xds-max-streams-per-identity`) | 0, meaning `MaxStreams` | Ceiling over the per-ServiceAccount cap derived from the pod count | Generic | Yes |
| `MaxConnectionsPerSource` (`--xds-max-connections-per-source`) | 0, meaning `MaxStreams/16` (32) | Connections without an admitted stream, per source address | Generic | Yes |
| **`MaxPendingWatches`** (no flag) | 1 | Nothing: it is not read anywhere outside `limits.go` | **Unused** | No; drop (`LIM-63`) |
| **`MaxQueuedUpdates`** (no flag) | 1 | Nothing: it is not read anywhere outside `limits.go` | **Unused** | No; drop (`LIM-63`) |
| `StreamMaxLifetime` (`--xds-stream-max-lifetime`) | 10 min | Forces a reconnect so a rotated token is read again | Generic | Yes |
| `TokenReviewRevalidate` (`--xds-token-review-revalidate`) | 2 min | Revalidation interval; also the authentication cache TTL | Generic (Kubernetes authenticator) | Yes |
| `AuthorizationMaxStaleness` (`--xds-authorization-max-staleness`) | 5 min | Maximum age of an authorization mapping | Generic | Yes ([ADR-0007][a7]: the consumer states it) |
| `TokenReviewTimeout` (no flag) | 5 s | One TokenReview call; also the total wait for a slot and a permit | Generic (Kubernetes authenticator) | Yes |
| `TokenReviewRetries` (no flag) | 2 | Retries after the first failed call; zero is meaningful | Generic (Kubernetes authenticator) | Yes |
| `AuthFailureRate` (`--xds-auth-failure-rate`) | 10/s | Failed authentications per second per peer IP | Generic | Yes |
| `AuthFailureBurst` (`--xds-auth-failure-burst`) | 1,024 (`2 × MaxStreams` default) | Failure burst per peer IP; also bounds reviews in flight per peer | Generic | Yes |

**The two unused fields.** `MaxPendingWatches` and `MaxQueuedUpdates` are declared and defaulted, and appear only in `cko@537838d: internal/xds/limits.go` (lines 58-63, 132-133, 152-153, 193-194). They are not working limits, so no requirement in this document relies on them.

**Rules that travel with the struct.**

- A zero or negative value means "use the default" (`cko@537838d: internal/xds/limits.go:164-204`).
- Validation: the rate is finite and positive, the burst is positive, and the revalidation interval is shorter than the staleness bound (`limits.go:208-221`). These rules are generic.
- Validation of message size against the plugin's caps is consumer logic (`limits.go:222-243`, [CKO §8][cko] Inferences).

### A.2 — Bounds that are constants or formulas, not `Limits` fields

| Bound (constant) | Value | What it protects | Class | Becomes configuration? |
| --- | --- | --- | --- | --- |
| Retry base delay (`RetryDelay`, a server field) | 2 s | First wait after a rejection | Generic | Yes ([ADR-0005][a5]) |
| Retry backoff cap (`nackRetryMaxDelay`) | 30 s | Steady retry cadence for a config that stays rejected | Generic | Yes ([ADR-0005][a5]) |
| Retry attempt limit | none | Not giving up on a proxy that fails closed | Generic | No (`DLV-63`) |
| First-request deadline (`authenticationDeadline`) | 10 s | A stream that opens and never sends | Generic | Proposal: yes |
| Streams per pod (`podStreamCap`) | 4 | One tenant taking all streams; assumes one Envoy ECDS stream per pod | Generic, with an Envoy-per-pod assumption | Proposal: yes ([ADR-0001][a1] names it as hidden coupling) |
| Identity slack (`identityStreamSlack`) | 16 | Pods the authorization data has not counted yet | Generic | Proposal: yes |
| Per-ServiceAccount cap | `min(MaxStreamsPerIdentity, 4 × authorized pods + 16)` | One identity taking all streams | Generic | Follows the two rows above |
| Per-namespace cap | `4 × counted pods + 16` | One namespace taking all streams | Generic | Follows the two rows above |
| Authentication pool share (`authenticationShare`) | `MaxStreams/4` slots and `MaxStreams/4` review permits | Review concurrency against the API server | Generic | Proposal: yes |
| Bearer token maximum (`maxBearerTokenLen`) | 64 KiB | Token size before it is hashed and reviewed | Generic | Proposal: no |
| Cache margin before `exp` | 1 min; an unparseable `exp` caps the entry at 1 min | A cached identity outliving its token | Generic | Proposal: no |
| Authentication cache entry cap | not recorded (the notes infer there is none) | Cache memory | Generic | Open; see section 11 |
| Review retry backoff | 100 ms doubling, capped at 1 s | A hung or failing review client | Generic (Kubernetes authenticator) | Proposal: no |
| Revalidation rejections to close (`revalidationRejectionsToClose`) | 2 | Closing every stream on an API-server blip | Generic | Proposal: no |
| Revalidation workers (`revalidationConcurrency`) | 8 | Review concurrency during revalidation | Generic | Proposal: yes |
| Stream lifetime jitter | up to 10% | Synchronised reconnects | Generic | Proposal: no |
| Failure buckets (`maxAuthFailureBuckets`) | 4,096; overflow shares one bucket | Limiter memory | Generic | Proposal: yes |
| Failure bucket idle TTL (`authFailureBucketIdleTTL`) | 10 min | Limiter memory | Generic | Proposal: no |
| Per-source key for IPv6 | `/64` | One host using many addresses | Generic | Proposal: no |
| Response budget (`responseBudgetRate`, `responseBudgetBurst`, `responseBudgetSweep`) | 1/s, burst 16, sweep 1 min | Forced repeated full responses | Generic | Proposal: yes |
| Response budget bucket cap | not recorded | Budget memory | Generic | Open |
| Delivery records per stream (`recordsPerStream`) | 4, so `4 × MaxStreams` records (2,048 by default) | Delivery-record memory | Generic | Proposal: no |
| Resource name bound (`maxResourceNameBytes`) | 1 KiB | Client-supplied string | Generic | Proposal: no |
| Version bound (`maxVersionInfoBytes`) | 2 KiB | Client-supplied string | Generic | Proposal: no |
| Nonce bound (`maxNonceBytes`) | 2 KiB | Client-supplied string | Generic | Proposal: no |
| Node ID bound (`maxNodeIDBytes`) | 1 KiB | Client-supplied string | Generic | Proposal: no |
| Rejection message bound (`maxErrorMessageBytes`) | truncated to 8 KiB, details dropped | Client-supplied string | Generic | Proposal: no |
| Response envelope reserve (`MessageEnvelopeBytes`) | 1 KiB | A resource that is "Ready but undeliverable" | Generic | Proposal: no (`LIM-40`) |
| Handshake timeout (`handshakeTimeout`) | 10 s | Slow or never-finishing handshake | Generic | Proposal: yes |
| HTTP/2 streams per connection (`h2MaxConcurrentStreams`) | 8 | Stream abuse on one connection | Generic, with an Envoy-per-pod assumption | Proposal: yes |
| HTTP/2 maximum frame (`h2MaxReadFrameSize`) | 16 KiB | Frame abuse | Generic | Proposal: no |
| HTTP/2 idle timeout (`h2IdleTimeout`) | 15 s | A connection that carries no stream | Generic | Proposal: yes |
| Read-idle ping and ping timeout (`h2ReadIdleTimeout`, `h2PingTimeout`) | 1 min, 15 s | A peer that stops answering | Generic | Proposal: yes |
| Receive window (`h2UploadBuffer`) | 64 KiB per connection and per stream | Unread upload buffering before authentication | Generic | Proposal: no |
| Maximum header bytes | 16 KiB | Header abuse | Generic | Proposal: yes |
| Header read timeout | 10 s | Header abuse | Generic | Proposal: yes |
| Request read deadline (`requestReadTimeout`) | 10 s from the first byte of each message | Slow request | Generic | Proposal: yes |
| Messages read ahead (`messagesAhead`) | 2 | Request queue growth | Generic, from Envoy's request pattern | Proposal: no |
| Write chunk (`writeChunk`) | 256 KiB per armed write deadline | A peer that stops reading | Generic | Proposal: no |
| Minimum response write rate (`minResponseWriteRate`) | 64 KiB/s | A peer that reads just fast enough | Generic | Proposal: yes |
| Accept error backoff | 5 ms to 1 s | Accept loop dying when descriptors run out | Generic | Proposal: no |
| Graceful stop limit (`shutdownTimeout`) | 5 s | Shutdown that never finishes | Generic | Proposal: yes |
| Certificate creation retry (`certificateRetryInterval`) | 5 s | Missing certificate files at startup | Generic | Proposal: no |
| Certificate warning window (`certificateExpiryWarning`) | 30 days, with a daily warning | Late notice of expiry | Generic | Proposal: yes |
| Default bind address (`defaultBindAddress`) | `:18080` | Not a limit; the proxy config must match it | Generic | Yes |
| Proxy-side `grpc.max_receive_message_length` | 16,777,216 | Must equal `MaxMessageBytes` | Generic | Derived (`ATT-05`) |
| Tag epoch | 8 random bytes, in hex, per process | Tags of two processes colliding | Generic | No |
| TokenReview histogram buckets | 10 buckets, 5 ms to 5 s | Not a limit; metric shape | Generic (Kubernetes authenticator) | Proposal: no |
| Publication readiness deadline | 2 min | One unreconstructable record keeping every replica unready | Coraza | No; stays in CKO |
| Asset path pattern | `^[0-9a-f]{64}\.wasm$` under `/wasm/`, GET and HEAD only | Path traversal on the asset route | Coraza-adjacent | No; stays in CKO (`TRN-62`) |
| Module fetch cluster connect timeout | 10 s | Module fetch by the proxy | Coraza (Wasm) | No; stays in CKO |

References for A.2, all `cko@537838d`:

- Retry, first request, per-pod and pool constants: `internal/xds/server.go:49-66`, `server.go:205`, `server.go:996-1010`.
- String bounds: `internal/xds/server.go:674-698`. Response budget: `server.go:1073-1122`.
- Stream caps: `internal/xds/server.go:344-367`.
- Authentication: `internal/xds/auth.go:42-51`, `auth.go:124-147`, `auth.go:231-275`, `auth.go:609-610`, `auth.go:659-666`; `internal/xds/auth_limiter.go:29-38`.
- Delivery records: `internal/xds/delivery.go:27-29`. Envelope: `internal/xds/limits.go:86-92`.
- Listener constants: `internal/xds/listener.go:52-111`, `listener.go:370-398`, `listener.go:770-804`, `listener.go:1168-1260`.
- Certificates: `internal/xds/certexpiry.go:32-45`. Readiness deadline: `internal/xds/readyz.go:52-56`.
- Proxy side: `internal/controller/engine_controller_envoyfilter.go:303-363`, `engine_controller_envoyfilter.go:423-462`.

**Seen in the source, not in the notes.** While confirming constant names in the local CKO checkout (HEAD `cf53ff0`, 2026-12-08), four more bounds appeared in the same blocks. The notes do not list them, so they are recorded here without a class.

| Constant | Value | Location in the local checkout |
| --- | --- | --- |
| `connectionQueueCapacity` | 64 | `internal/xds/listener.go:65` |
| `assetReadTimeout`, `assetWriteTimeout`, `assetIdleTimeout` | 15 s, 60 s, 2 min | `internal/xds/listener.go:60-62` |
| `authFailureBucketSweepPeriod` | 1 min | `internal/xds/auth_limiter.go:32` |

**Recap:** Thirteen `Limits` fields and about 45 constants and formulas are generic and move to the library with their CKO values; the two Coraza fields, the two unused fields and three Coraza-only bounds stay behind.

---

## 8/11 — Appendix B: Generic metrics to carry over — 17 families move with a configurable prefix, 6 stay in CKO

**The prefix becomes configurable.** Every name below carries CKO's hard-coded `coraza_` prefix. In the library the consumer chooses the prefix (`OBS-01`), so `coraza_xds_streams_active` becomes `<prefix>_xds_streams_active`. Whether the `xds_` segment is kept is not decided in the notes or the ADRs.

**The inventory.** CKO exports 23 metric families: 17 generic and 6 consumer-specific ([CKO §7][cko]). Definitions are at `cko@537838d: internal/xds/metrics.go:61-189`.

### B.1 — Generic families that move to the library

| Name in CKO | Type | Labels | Meaning |
| --- | --- | --- | --- |
| `coraza_xds_streams_active` | gauge | none | Registered streams (authorized subscription) |
| `coraza_xds_streams_admitted` | gauge (scrape-time) | none | Streams holding a slot, read from the counter the limit is enforced on |
| `coraza_xds_max_streams` | gauge | none | Configured stream limit |
| `coraza_xds_stream_reconnects_total` | counter | none | Streams registered, reconnects included |
| `coraza_xds_stream_limit_rejections_total` | counter | none | Streams refused by a concurrency cap |
| `coraza_xds_stream_closes_total` | counter | `cause`: `lifetime_expired`, `revoked`, `revalidate_failed`, `resubscribe`, `other` | Why registered streams ended; all exported at 0 |
| `coraza_xds_responses_total` | counter | none | Responses handed to a stream, counted before the write |
| `coraza_xds_acks_total` | counter | none | Acknowledged responses |
| `coraza_xds_nacks_total` | counter | `reason`: `rejected`, `ignored` | Rejected responses |
| `coraza_xds_auth_successes_total` | counter | none | Streams authenticated and admitted |
| `coraza_xds_auth_failures_total` | counter | `result`: `error`, `unauthorized` | Authentication and authorization failures |
| `coraza_xds_auth_throttled_total` | counter | none | Attempts refused by the per-peer failure budget |
| `coraza_xds_token_review_duration_seconds` | histogram, 10 buckets from 5 ms to 5 s | `result`: `success`, `error` | Each TokenReview attempt |
| `coraza_xds_refusals_total` | counter | `reason`: `method`, `request_size`, `slow_request`, `write_timeout`, `invalid_request`, `response_budget`, `connection_evicted`, `authentication_queue`, `unauthorized` | Requests and streams the listener refused or reset |
| `coraza_xds_serving_cert_not_after_seconds` | gauge | none | Leaf expiry |
| `coraza_xds_ca_not_after_seconds` | gauge | none | Expiry of the CA chain that verifies the leaf |
| `coraza_xds_serving_cert_verified` | gauge | none | Whether the cached CA verifies the leaf |

Notes on the generic set:

- **Label sets are fixed.** Refusal reasons are at `cko@537838d: internal/xds/metrics.go:258-282`, close causes at `metrics.go:427-454`, TokenReview results at `metrics.go:475-482`.
- **Shutdown is counted as `other`**, because "the listener closes connections while the registry cancels streams, so neither cause wins reliably" (`metrics.go:437-442`).
- **Two families create their children on first use.** `nacks` and `auth_failures` are not pre-registered at 0, and the repository does not say why ([CKO §7][cko] Gaps). `OBS-40` asks to pre-register them.
- **Successes stay off the failures counter** "so its rate stays alertable" (`metrics.go:241-242`).
- **One family belongs to the Kubernetes authenticator.** `token_review_duration_seconds` measures TokenReview, so it belongs in the TokenReview package of [ADR-0012][a12].
- **A panic counter is new.** `TRN-17` requires counting recovered panics, and CKO has no such family. Its name is not decided.
- **Fixed series.** CKO's serving plane exports 67 fixed series per replica plus one per published Engine (`cko@537838d: docs/content/reference/metrics-cardinality.md:70-72`). The count for the library was not derived in the notes.

### B.2 — Coraza-specific families that stay in CKO

| Name in CKO | Type | Labels | Meaning |
| --- | --- | --- | --- |
| `coraza_xds_publication_lag_seconds` | gauge (scrape-time) | none | Age of the oldest accepted configuration not published |
| `coraza_xds_hash_mismatch_total` | counter | none | Reconstructions that did not match the accepted record |
| `coraza_xds_cold_reconstruction_failures_total` | counter | none | Accepted configurations not reconstructed by the readiness deadline |
| `coraza_xds_snapshot_version_info` | gauge, value 1 | `namespace`, `engine` | A snapshot is served for an Engine |
| `coraza_wasm_asset_requests_total` | counter | `code` (at most 7 values) | Asset requests by HTTP status |
| `coraza_bundled_manifest_verified` | gauge | none | Bundled module matches its digest |

`coraza_xds_snapshot_version_info` is the only family where a consumer-controlled string becomes a label, so [ADR-0009][a9] drops it from the generic set (`OBS-63`).

**Recap:** The library takes the 17 label-free or fixed-label families under a consumer-chosen prefix, and CKO keeps the six families about publication, assets and per-Engine state.

---

## 9/11 — Appendix C: gRPC status codes a proxy sees — only `PermissionDenied` is meant to be final, and that rests on an unverified claim

**What the server sends.** The statuses come from [CKO §10][cko] (`cko@537838d: internal/xds/server.go:413-428`, `server.go:331`, `server.go:358`, `server.go:702`, `server.go:773`, `server.go:779`; `internal/xds/listener.go:460`). Every status carries a fixed string (`OBS-09`).

**What Envoy does on any close.** Envoy arms its retry timer on a remote close and on a failure to open a stream, and there is no retry limit (`envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_stream.h:71-76,112-123,173-175`). The delay is jittered and exponential, 500 ms to 30 s by default, and the interval resets when any message is received (`envoy/config/subscription_factory.h:34-35`; `source/common/common/backoff_strategy.cc:13-21`; `grpc_stream.h:95-97`).

| Status | When the server sends it | Does Envoy retry? |
| --- | --- | --- |
| `Unauthenticated` | The credential is malformed or the reviewer rejects the token. | Yes, with the backoff above. Envoy warns at once for this code. |
| `PermissionDenied` | A real revocation only. | **Unclear.** CKO claims Envoy treats it as terminal for the subscription (UNVERIFIED against Envoy source). The Envoy notes show the stream retry timer armed on every remote close. |
| `Unavailable` | Authorization is not ready, or the resource is unknown, expired or unauthorized (same message). The identity is granted nothing at admission. The stream lifetime expired. A retry after a rejection is due ("stream must be re-established"). The server shuts down. | Yes. Envoy logs this code at debug level at first. |
| `ResourceExhausted` | A stream cap, the response budget, the per-peer failure budget or the authentication queue is exceeded. | Yes. Envoy logs this code at debug level at first. |
| `InvalidArgument` | The subscription is invalid, or the resource of a rejection cannot be resolved. | Yes by the general rule above. What Envoy does after this specific case "is not stated in the repo" ([CKO §4][cko] Gaps). |
| `Unimplemented` | Any method other than the ECDS stream method, refused before the body is read. | Not recorded: a real Envoy ECDS client does not call another method. |
| No status (`RST_STREAM`) | A stream is revoked while a response is being written. | Yes; CKO accepts this because "Envoy retries and admission refuses the retry" (CKO claim). |

Details behind the table:

- **Log level by code.** A close with `DeadlineExceeded`, `ResourceExhausted` or `Unavailable` is logged at debug at first; other codes warn at once (`envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_stream.h:236-247`).
- **Retry with `google_grpc`.** `GrpcService.retry_policy` is ignored by `google_grpc` (`envoy@b45fd5c1a6: api/envoy/config/core/v3/grpc_service.proto:369-372`). That the Envoy-level backoff keeps its defaults and the gRPC library adds its own channel backoff is UNVERIFIED ([Envoy §6][envoy] Inferences).
- **Refusals before the body.** A refusal at admission is a trailers-only gRPC status, and the body is never read (`cko@537838d: internal/xds/listener.go:463-467`, `listener.go:531-540`).
- **Close causes and statuses.** `ErrResubscribe` maps to `Unavailable` with the close cause `resubscribe` (`cko@537838d: internal/xds/server.go:954-964`, `server.go:427`). `ErrServerShutdown` maps to `Unavailable` (`internal/xds/auth.go:488-495`). The status for the cause `revalidate_failed` is not recorded in the notes.
- **A proposed row.** The notes propose, as an inference, that a TokenReview backend error on a new stream returns `Unavailable` with no cache entry ([Sec §9][sec] Inferences). The notes do not record which status CKO returns in that case.
- **The proxy can also end the stream itself.** With `envoy_grpc`, a response over `max_receive_message_length` ends the stream with `RESOURCE_EXHAUSTED` (`envoy@b45fd5c1a6: api/envoy/config/core/v3/grpc_service.proto:64-68`; `source/common/grpc/async_client_impl.cc:58-59,155`).
- **A connection failure is silent for the filter.** It does not call the subscription callbacks; only "fetch timed out" and "update rejected" do (`envoy@b45fd5c1a6: source/extensions/config_subscription/grpc/grpc_subscription_impl.cc:179-196`).

**Recap:** Every status except `PermissionDenied` is chosen so that the proxy comes back, and the one exception depends on an Envoy behaviour that nobody verified.

---

## 10/11 — These requirements rest on unverified claims or inferences, so they are tested first

No test was run during the research. Each row names the claim, its label in the notes, the requirements that depend on it, and the first check to make. `TST-08` requires a recorded result for each row.

| # | Claim | Label in the notes | Requirements | First check |
| --- | --- | --- | --- | --- |
| U1 | Envoy stores a hash of `typed_config` before it builds the config, so a config rejected while building is ACKed unbuilt when resent. | Code reading plus [envoy #48760](https://github.com/envoyproxy/envoy/issues/48760); "no test was run" ([Envoy §4][envoy] Gaps) | `DLV-06`, `DLV-17`, `DLV-21`, `DLV-62`, `API-05`, `TST-03` | Real Envoy, each matrix version: reject, resend equal content, check the build counter |
| U2 | A remote Wasm or dynamic module through ECDS rejects the first push on a cache miss, and an identical resend is then ACKed without loading. | Inference, **UNVERIFIED** by test ([Envoy §5][envoy]) | `DLV-07`, `DLV-08`, `API-82` | Real Envoy with a cold code cache |
| U3 | One tag-carrier hook can be made safe for arbitrary filter types; the cost of changing a Wasm VM ID per tag is undocumented. | **UNVERIFIED** ([CKO §13][cko] Gaps) | `API-05`, `DLV-22`, `TST-45` | Experiment with a second filter type |
| U4 | Envoy treats `PermissionDenied` as terminal for a subscription. | CKO claim, **UNVERIFIED** ([Sec §3][sec] Gaps) | `AUZ-12`, Appendix C | Real Envoy: close with each status, observe the reconnect |
| U5 | A state-of-the-world response without the resource is ignored by the legacy mux and rejected by the unified mux; a re-send loop can follow with the unified mux. | Envoy behaviour from code reading ([Envoy §1][envoy]); the loop is an inference, not reproduced ([GCP §3][gcp]) | `DLV-13`, `DLV-14`, `DLV-61` | Real Envoy 1.40 and `main` against a snapshot without the name |
| U6 | The rows of CKO's quirk table: a rejection carries the last accepted version; at stream start Envoy clears the nonce and replays an unsent rejection, possibly without `resource_names`; a proxy may repeat its ACK. | "CKO claim", **UNVERIFIED** against Envoy source ([CKO §3][cko] Gaps) | `DLV-05`, `DLV-12`, `DLV-18`, `DLV-40` | Compare the client model with real Envoy, row by row |
| U7 | The CKO client model matches real Envoy; it was written "from Envoy 1.37 and 1.40" and does not model the unified mux. | Stated in the model ([CKO §3][cko]) | `TST-03`, `TST-06`, `TST-41` | Run the model scenarios against Envoy `main` |
| U8 | CKO's tests pass at HEAD. | **UNVERIFIED**; tests were read, not run ([CKO §11][cko] Gaps) | `TST-07` | Run the suite before the mechanical move |
| U9 | Envoy keeps one ECDS stream per pod, has at most an ACK and a subscription change outstanding, and writes each request at once. | CKO claim ([CKO §3][cko] row 15) | `TRN-09`, `TRN-13`, `TRN-14`, `LIM-02` | Real Envoy with several filter names on one proxy |
| U10 | Each filter name opens its own stream; whether two filters that share a config source share a stream is unknown. | Reading of factory code; not verified ([Use §5][use] Gaps) | `AUZ-05`, `LIM-02`, `TRN-09` | Real Envoy with two filters on one source |
| U11 | Node metadata is about 47 KB on the first request, and Envoy echoes versions and nonces under 100 bytes and truncates its message to 4096 characters. | CKO claim ([CKO §3][cko] rows 10, 14) | `TRN-12`, `LIM-09`, `ATT-07` | Measure on each proxy build in the matrix |
| U12 | The numeric defaults for header list size, keepalive enforcement and message size suit Envoy. | **UNVERIFIED** ([Sec §6, §10][sec] Gaps) | `TRN-09`, `TRN-10`, `TRN-42`, `LIM-12` | Matrix run with default limits |
| U13 | The default credentials factory of `google_grpc` silently drops `from_plugin` call credentials. | CKO claim; "no commit or design text explains" it ([CKO §3][cko] Gaps) | `ATT-08` | Real Envoy without `credentials_factory_name` |
| U14 | Without the channel argument, the `google_grpc` receive limit is commonly 4 MiB. | **UNVERIFIED** ([Envoy §5][envoy] Gaps) | `ATT-05` | Real Envoy with a response above 4 MiB |
| U15 | Released `istio/proxy` images link the Google gRPC client and `file_based_metadata`. | Build-file reading; **UNVERIFIED** from a binary ([Envoy §6][envoy] Gaps; [Istio §6][istio] Gaps) | `ATT-03`, `ATT-82`, `TST-04` | Matrix job on a released `istio/proxy` image |
| U16 | The OpenShift gateway proxy image supports the same credential extension. | **UNVERIFIED** ([CKO §10][cko] Gaps) | `ATT-82`, `REL-09` | Check the image before any support claim |
| U17 | The Istio agent does not touch an ECDS subscription that names another gRPC service. | Inference from structure; not tested on a running proxy ([Istio §6][istio]) | `ATT-01`, `ATT-10` | End-to-end test on Istio |
| U18 | Envoy Gateway, Kuma and Cilium can carry the attachment. | "The API can express it", untested ([Use §1][use] Gaps) | `REL-09`, `ATT-60` | One end-to-end test per control plane before any claim |
| U19 | Revocation holds during a watch partition. | Unproven; CKO says "Verify and strengthen this behavior before claiming that guarantee" ([CKO §12][cko]) | `AUZ-08`, `AUZ-09`, `AUZ-80` | Partition test on the consumer's informer |
| U20 | Response timing does not reveal whether a resource exists. | Not examined in any source ([Sec §3][sec] Gaps) | `AUZ-07`, `AUZ-42` | Timing measurement of the three refusal cases |
| U21 | Rewriting the request in the request callback steers the cache, because the same pointer goes to `CreateWatch`. | Inference; "undocumented fact" ([GCP §3][gcp]) | `AUZ-03`, `DLV-04`, `DLV-18`, `API-40` | Protocol test on every go-control-plane upgrade (`REL-41`) |
| U22 | A per-type stream accepts any type URL, and fresh node IDs grow the cache's status map without bound. | Inferences from code ([GCP §1, §2][gcp]) | `AUZ-06`, `AUZ-03`, `LIM-62` | Unit tests with foreign type URLs and many node IDs |
| U23 | A graceful stop alone does not finish while streams are open. | Inference ([GCP §2][gcp]) | `TRN-24` | Shutdown test with open streams |
| U24 | The authentication cache has no entry cap, and a stream can outlive its lifetime by one revalidation tick. | Inferences ([CKO §5][cko]) | `AUN-08`, `AUN-43`, `TRN-22` | Read the code during the move; add tests |
| U25 | The patched grpc-go 1.82.2 line contains every transport fix the floor is meant to cover; grpc-go's status for CVE-2025-8671 and CVE-2023-45288 is unknown. | Not recorded; no primary vendor statement ([Sec §6][sec] Gaps) | `REL-03`, `REL-04`, `REL-43` | Check each advisory's fixed versions before declaring the floor |
| U26 | Mutual TLS beside Istio works with the SDS secret `default` on a cluster added by an `EnvoyFilter`. | Inference, **UNVERIFIED** end to end ([Sec §2][sec]) | `AUN-40`, `ATT-42`, O13 | Experiment before the authenticator is designed |
| U27 | The OpenShift default TLS profile is Intermediate, and the `EnvoyFilter` API is Developer Preview in OpenShift Service Mesh. | **UNVERIFIED**; both pages returned HTTP 403 ([Sec §4][sec] Gaps; [Use §1][use]) | `TRN-03`, `TRN-84` | Read the product documentation first-hand |
| U28 | The rejection text Envoy sends can be large and may contain payload fragments. | Content **UNVERIFIED** ([Sec §4][sec] Gaps) | `LIM-09`, `OBS-08`, `OBS-61` | Inspect rejection messages in the matrix run |

**Recap:** The retry tag, the choice of `Unavailable` over `PermissionDenied`, the attachment credential and every numeric default depend on Envoy behaviour that was read and not run, so the real-Envoy matrix of [ADR-0011][a11] is the first piece of work.

---

## 11/11 — Conflicts with the decision records: this document follows the ADR in each case, and three ADRs were revised as a result

### Notes that contradict an ADR

| # | The notes say | The ADR says | This document |
| --- | --- | --- | --- |
| C1 | Build the hardening "as ordinary gRPC server options and interceptors", so ext_proc and ext_authz vendors can reuse it ([Use §4, §6][use] Inferences). | The library owns the listener and the gRPC server; the interceptor-only option was rejected ([ADR-0008][a8]). | Follows the ADR: `TRN-01`, O18 |
| C2 | The first release has fragment builders "in both `google_grpc`+token and `envoy_grpc` forms, plus the Istio `EnvoyFilter` wrapper" ([Use §6][use]). | The first release produces the `google_grpc` form only, and ships no wrapper; the Istio wrapping is documentation ([ADR-0010][a10]). | Follows the ADR: `ATT-03`, `ATT-10`, `ATT-60`, O15 |
| C3 | "A library should make NACK policy configurable and not hard-code one answer" ([Prior Q2][prior] Inferences). | CKO's algorithm is the default, a pluggable policy was rejected, and only the base delay and the cap are configuration ([ADR-0005][a5]). | Follows the ADR: `DLV-07`, O21 |
| C4 | These controls are "SHOULD offer as an option": revalidation, stream lifetime and immediate revoke; the staleness bound; the per-source limiter and per-identity budgets; certificate and CA reload; the `*tls.Config` hook; NACK backoff and the ACK or rejection signal; audit events; the pod-bound token check ([Sec §10][sec] list 2). | Each is part of a decision: [ADR-0005][a5], [ADR-0006][a6], [ADR-0007][a7], [ADR-0008][a8], [ADR-0009][a9]. | Follows the ADRs: all are MUST in section 2 |
| C5 | Reject wildcard and empty-name subscriptions "unless explicitly enabled per type" ([Sec §10][sec] list 2). | They are refused, with no switch ([ADR-0007][a7]). | Follows the ADR: `AUZ-05` |
| C6 | CKO lets later requests omit the name, and resolves a replayed rejection that has no `resource_names` ([CKO §3][cko] rows 5, 11). | "Wildcard and empty-name subscriptions are refused" ([ADR-0007][a7]). | `AUZ-05` refuses a subscription that names no resource; `DLV-12` keeps CKO's resolution of a rejection. [ADR-0007][a7] was revised afterwards and now states this reading. |
| C7 | Everything in sections 3 to 9 "can live in the library unchanged in behaviour" ([CKO §13][cko]); CKO caches the first valid CA read, so rotation needs a restart. | The library reloads the serving certificate **and the CA** without a restart ([ADR-0008][a8]). | Follows the ADR: `TRN-05` is new behaviour |
| C8 | The same "unchanged" statement; in CKO an empty audience means the API server default ([CKO §10][cko]). | The audience is mandatory with no silent default ([ADR-0006][a6]). The security notes agree with the ADR ([Sec §2][sec] Inferences). | Follows the ADR: `AUN-04`, `AUN-60` |
| C9 | CKO's authentication cache "has no entry cap; it is bounded by TTL" ([CKO §5][cko] Inferences). | "The cache is bounded and success-only" ([ADR-0006][a6]). | `AUN-08` says bounded. [ADR-0006][a6] was revised afterwards: an entry cap is required as well, which is new work. |
| C10 | CKO bounds the **stream** lifetime, and serves through `x/net/http2` with `ServeHTTP`, where "grpc-go keepalive and stream options do not apply" ([Sec §6][sec]). | The library sets "keepalive enforcement" and "connection age with jitter" ([ADR-0008][a8]). | `TRN-22` asks for a bounded stream age and dead-peer detection; `REL-40` asks to document the transport. [ADR-0008][a8] was revised afterwards: it keeps the `x/net/http2` transport and names limits per layer. |
| C11 | Verdicts [ADAPT] for a minimal read-only debug subset and [COPY] for CSDS status shapes and for NACK state exposed for debugging ([Istio §2, §8][istio]). | No reflection, channelz, pprof, admin or debug xDS type; any debug endpoint is the consumer's act ([ADR-0009][a9]). | Follows the ADR: `OBS-62`, `TRN-83` |
| C12 | The library should offer a "validator for `RemoteDataSource` shape" ([Sec §10][sec] list 2). | The library does not read or validate the payload ([ADR-0004][a4]). | Follows the ADR: `DLV-64`; no validator is required |
| C13 | Verdict [COPY]: requests for unknown or denied names are ignored or omitted, "not errors" ([Istio §4, §5][istio]). | Unknown and unauthorized get the same status and the same fixed message ([ADR-0007][a7]). | Follows the ADR: `AUZ-07` |
| C14 | Verdict [COPY] for a connected-clients gauge labelled by proxy `version` ([Istio §7][istio]). The notes do not record whether that value is client-supplied. | Label values come only from fixed, enumerated sets ([ADR-0009][a9]). | Follows the ADR: `OBS-02`, `OBS-60` |
| C15 | SDS serving, a Unix-domain-socket listener mode and offline JWT validation are "SHOULD offer" ([Sec §10][sec] list 2). | SDS was first deferred and is now in scope, on the roadmap ([ADR-0002][a2], revised); offline JWT was not chosen ([ADR-0006][a6]). No ADR covers a Unix-socket mode. | Follows the ADRs: O9, O14. A Unix-socket mode is not a requirement here. |
| C16 | CKO's `internal/xds` is "about 6,900 non-test lines" ([GCP §2][gcp]). | 6,038 non-test lines ([ADR-0001][a1]; [CKO][cko] header). | Follows the ADR. A line count of the local read-only CKO checkout gives 6,038. |

### Notes that disagree with each other on a point a requirement uses

- **Unused limits cited as active.** The security notes cite "one pending watch and one queued update per stream" as a working control ([Sec §6, §10][sec]). The CKO notes show that `MaxPendingWatches` and `MaxQueuedUpdates` are never read ([CKO §8][cko]). This document treats them as unused (Appendix A).
- **Empty responses.** The GCP notes describe a re-send loop without naming the mux ([GCP §3][gcp]). The Envoy notes show that the legacy mux ignores the response and only the unified mux rejects it ([Envoy §1][envoy]). This document follows the Envoy notes (`DLV-13`, U5).
- **`PermissionDenied`.** The CKO notes record CKO's claim that it is terminal ([CKO §3][cko] row 8). The Envoy notes show a retry timer armed on every remote close ([Envoy §6][envoy]). This document keeps the claim as UNVERIFIED (U4).
- **Local audit files.** The security notes cite two CKO files, `SECURITY_AUDIT.md` and `.findings-to-track.md`, as `CKO@b008a6c`. The CKO notes show that both are untracked local files about a deleted HTTP cache server and do not exist upstream ([CKO §6][cko]). This document cites neither; it uses CKO source, the CKO design document and the fix commits.

**Recap:** Sixteen points in the notes differ from an ADR; three of them (C6, C9, C10) exposed a mismatch between the extracted code and the ADR wording, and the three ADRs were revised to settle them.

## Addendum — Secrets (SDS) are in scope: 15 requirements, added on 2026-12-08 when ADR-0002 was revised

SDS moved from "later" into scope as a second resource kind, on the roadmap ([ADR-0002][a2], [ADR-0013](adr/0013-secrets-as-second-kind.md)). Every requirement in sections 2 to 4 applies to both kinds unless it names the tag carrier. The requirements below apply to secrets only, and [ADR-0013](adr/0013-secrets-as-second-kind.md) owns all of them.

The Envoy and Istio references in this addendum were read on upstream `main` for the ADR revision; they are not in the research notes.

### The library MUST

| ID | Requirement | Reason | Evidence |
| --- | --- | --- | --- |
| `SDS-01` | The library MUST serve `Secret` over the SDS state-of-the-world stream method only, with exactly one named secret per stream. | Envoy's SDS client subscribes to one name and rejects any other count or name. | `envoy@b45fd5c1a6: source/common/secret/sds_api.cc:104-119`, `sds_api.cc:206-224`, `sds_api.cc:234` |
| `SDS-02` | The library MUST use the same listener, authenticator, authorization path, limits and metrics for secrets as for extension configs. | One baseline is the point of serving both kinds. | [ADR-0002][a2] |
| `SDS-03` | The library MUST refuse to start with any insecure option when the secret kind is enabled. | A secret-serving listener without TLS or authentication was a published vulnerability. | [GHSA-qxh6-6qr5-cmv3](https://github.com/kgateway-dev/kgateway/security/advisories/GHSA-qxh6-6qr5-cmv3) |
| `SDS-04` | The library MUST pass the resource kind to the authorization decision, and MUST complete authorization before any content lookup. | A shared cache read before the authorization check exposed other tenants' TLS keys. | [CVE-2021-34824](https://istio.io/latest/news/security/istio-security-2021-007/) |
| `SDS-05` | The library MUST accept any `Secret` variant and MUST NOT interpret it. | Payload neutrality applies to both kinds. | [ADR-0004](adr/0004-consumer-contract.md) |
| `SDS-06` | The library MUST surface a rejected secret to the consumer, and MUST wait for new content. | Envoy records a secret before loading it, so the same content sent again is acknowledged without loading. | `sds_api.cc:121-126`, `sds_api.cc:163-166`; Envoy issue [#48860](https://github.com/envoyproxy/envoy/issues/48860) |
| `SDS-07` | The library MUST never send an empty response for a missing or withdrawn secret. | Envoy treats an update with no resource as an error, "Missing SDS resources". | `sds_api.cc:206-212` |
| `SDS-08` | On withdrawal or an authorization change, the library MUST stop distribution and close the affected streams. | Delivery must end as soon as the right to read ends. | [ADR-0007](adr/0007-mandatory-authorization.md) |
| `SDS-09` | The library MUST build the `SdsSecretConfig` fragment from the same configuration object as the server. | Name, authority, CA and credential source must not drift between proxy and server. | [ADR-0010](adr/0010-attachment-fragments.md) |
| `SDS-10` | The test kit MUST include an SDS client model that reproduces Envoy's record-before-load behaviour, and admission tests for the SDS method. | Every method added reopens the "unauthenticated variant" threat. | [ADR-0011](adr/0011-test-kit-and-envoy-matrix.md) |
| `SDS-11` | The documentation MUST state which Envoy extensions can reference an SDS secret, that Wasm filter configuration cannot while a dynamic module can from Envoy 1.40.0, that revocation means rotating the secret at its source, and that a listener waits for its secret. | Consumers otherwise assume protections the library cannot give. | `envoy@b45fd5c1: docs/root/configuration/security/secret.rst:12-14`; [Use §3][use] |

### The library SHOULD

| ID | Requirement | Reason | Evidence |
| --- | --- | --- | --- |
| `SDS-40` | The library SHOULD support Istio's SDS extension provider once the mutual-TLS authenticator exists. | That path uses `envoy_grpc` with no token, so it needs a different credential. | `istio@a68857f: pilot/pkg/security/model/authentication.go:96-128,142-165` |

### The library MUST NOT

| ID | Requirement | Reason | Evidence |
| --- | --- | --- | --- |
| `SDS-60` | The library MUST NOT log, label, audit or echo a secret payload or any part of it. Events carry the identity, the name and the opaque version only. | Logs and metrics are the usual leak path. | [Sec §4, §9][sec] |
| `SDS-61` | The library MUST NOT transform a secret, MUST NOT apply a tag carrier to it, and MUST NOT resend rejected content. | A rejected secret cannot succeed unchanged, and key material must reach the proxy exactly as published. | [ADR-0005](adr/0005-nack-aware-delivery.md) |
| `SDS-62` | The library MUST NOT keep more than one copy of a secret in memory, MUST NOT write secrets to disk, and MUST NOT share cached content between identities. | Each extra copy is another place to leak from. | [CVE-2021-34824](https://istio.io/latest/news/security/istio-security-2021-007/) |
| `SDS-63` | The first release MUST NOT serve node-local workload identity or listen on a Unix-domain socket. | SPIRE owns that shape, with a different trust model. | [Use §3][use] |

### The consumer keeps

- **Unique, tenant-scoped secret names.** Names that collide across tenants let one namespace overwrite another's secret ([GHSA-xqhm-7xhv-6ppj](https://github.com/cilium/cilium/security/advisories/GHSA-xqhm-7xhv-6ppj)).
- **The source of each secret and its rotation.** The server cannot make a proxy forget a secret it holds.
- **The decision of who may read which secret.**
- **Protection of the server process**: no core dumps, restricted debug access. Go cannot guarantee that memory holding a secret is wiped.

### These SDS requirements rest on unverified claims, so they are tested first

| # | Claim | Status | Affects |
| --- | --- | --- | --- |
| US1 | `google_grpc` with a token file works inside an `SdsSecretConfig` on `istio/proxy`. | **UNVERIFIED**; same client code path as ECDS, not run | `SDS-09` |
| US2 | Which identity an Istio gateway presents to an SDS extension provider's cluster. | Not established | `SDS-40` |
| US3 | Envoy acknowledges a resent, previously rejected secret without loading it. | Read in source and in issue #48860; not run | `SDS-06`, `SDS-61` |
| US4 | The order in which Envoy applies a filter configuration and the secret it references, when both are published together. | Not researched | `SDS-11` |
| US5 | go-control-plane's `SnapshotCache` behaves for `Secret` as it does for `TypedExtensionConfig` with a single name. | Inferred from shared code; not checked | `SDS-01`, `SDS-07` |

---

**Key takeaways:**

- **The MUST list is CKO's behaviour plus the additions the ADRs decided**, among them pluggable authentication, a mandatory audience, stream panic recovery, CA reload, delivery signals, a consumer-chosen metric prefix and logger, attachment fragments, and a published test kit with a real-Envoy matrix.
- **The library never trusts the client and never reads the payload**, so identity comes only from the authenticator, the `Node` is overwritten, and the only payload operation is the consumer's tag carrier.
- **Defaults are copied, not invented**: 13 generic `Limits` fields and about 45 constants and formulas keep their CKO values, and `MaxPendingWatches` and `MaxQueuedUpdates` are dropped because nothing reads them.
- **Test before you build on it**: 28 claims in section 10 were read from code and never run, and the retry tag, the `PermissionDenied` rule and the attachment credential all depend on them.
- **Three conflicts need an owner's decision** (C6, C9, C10); in every other conflict this document follows the ADR.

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
