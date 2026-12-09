# Common xDS serving library (ECDS and SDS): research outcome and plan inputs

**Summary:** A common library is feasible and does not exist yet. About 4,900 of the 6,038 non-test lines of the Coraza Kubernetes Operator's `internal/xds` package are generic, and no published library offers a hardened ECDS or SDS serving plane. The research produced thirteen proposed decisions, a requirements list, a copy-or-learn map and a threat model. Your decisions of 2026-12-08 are recorded below; the decision records themselves are still to be reviewed.

**This covers:** 1) where each document is 2) answers to the research questions 3) the proposed decisions 4) what you decided and what is still open 5) claims to verify by experiment 6) next steps.

Nothing here is implementation code. All findings are as of 2026-12-08, read from upstream `main` of each project on that day.

## 1/6 — Where each document is

| Document | What it is |
| --- | --- |
| [Research report](<reports/Common ECDS server library.md>) | Narrative findings with evidence, answering the research questions |
| [Decision records](adr/) | Thirteen proposed architecture decisions, each with alternatives and references |
| [Requirements](requirements.md) | What the library MUST, SHOULD and MUST NOT do, with stable IDs, plus an SDS addendum |
| [Reuse map](reuse-map.md) | Where to copy, where to learn, what to avoid, with licences |
| [Threat model](threat-model.md) | Actors, assets, threats by STRIDE, mitigations and residual risk, plus an SDS addendum |
| [Research notes](<research_notes/Common ECDS server library/>) | Seven raw evidence files with file-and-line references |

If you read only one thing after this page, then read the decision records in order; each is one page.

The research report and the notes were written before SDS moved into scope, so they still describe SDS as a later addition. The decision records, the requirements and the threat model are current.

## 2/6 — Answers to the research questions

**Can one library serve CKO, another Wasm plugin and a dynamic module?** Yes. All three are a `TypedExtensionConfig` with a different inner type, so a library that never interprets the payload covers them. The consumer supplies five things: content per key, an optional way to vary the content per retry, an authorization decision, change signals, and the proxy attachment. See [ADR-0004](adr/0004-consumer-contract.md).

**Does it exist already?** No. The full feature set exists once, in CKO's `internal/xds`, which Go forbids importing. At least seven projects rebuilt parts of it inside their own application, and go-control-plane declined NACK handling four times. For secrets, `smallstep/step-sds` is a networked SDS server, but it is an application for one relying party, not a library. See [ADR-0001](adr/0001-extract-a-new-library-from-cko.md) and [ADR-0013](adr/0013-secrets-as-second-kind.md).

**Which other use cases exist?** Fewer than hoped. Hard evidence of a third party running its own ECDS server beside another control plane exists for WAF rules only. Dynamic modules are the strongest second case, because their ABI has been frozen since Envoy 1.40. Lua, ext_proc and ext_authz configuration are mostly served first-class by the host control plane.

**Can it embody the best practices of Istio and CKO?** Yes, and it must add some that Istio lacks. From CKO: pre-body authentication, per-identity limits, write deadlines and the NACK retry algorithm. From Istio: identity bound to the credential, and the lessons of six 2026 security bulletins. Beyond Istio: panic recovery on every stream, which istiod does not have.

**Should it serve other xDS types?** Yes, one: SDS secrets, as a second resource kind on the same baseline. Envoy's SDS client has the same shape as its ECDS client, and SDS is the only way to keep a secret out of the proxy's `/config_dump`. A dynamic module can read such a secret from Envoy 1.40.0; a Wasm plugin cannot. LDS, CDS, RDS, EDS and RTDS have no attachment path beside a host control plane. See [ADR-0002](adr/0002-scope-ecds-and-sds.md).

**What is the weakest point of the idea?** Attachment, not the server. Only Istio's `EnvoyFilter` is proven, it is an alpha API, and the working credential path needs `google_grpc` and `file_based_metadata` compiled into the proxy. See [ADR-0010](adr/0010-attachment-fragments.md).

**What is the sharpest security problem?** Token replay. The default pod token has the API-server audience, so a server that receives it holds a credential it could replay against the Kubernetes API. See [ADR-0006](adr/0006-pluggable-authentication.md) and the [threat model](threat-model.md).

## 3/6 — The thirteen proposed decisions

All are in status **Proposed**. The points you decided on 2026-12-08 are written into them.

| ADR | Decision |
| --- | --- |
| [0001](adr/0001-extract-a-new-library-from-cko.md) | Build a new library by extracting CKO's serving plane; API unstable until CKO and a dynamic-module consumer run on it |
| [0002](adr/0002-scope-ecds-and-sds.md) | Two resource kinds on one baseline: ECDS extension configs and SDS secrets; one named resource per stream; the rest out |
| [0003](adr/0003-hide-go-control-plane.md) | Use go-control-plane internally; expose none of its Go types |
| [0004](adr/0004-consumer-contract.md) | A consumer supplies five things; the library never interprets the payload |
| [0005](adr/0005-nack-aware-delivery.md) | The library owns NACK detection and retry, using CKO's park, re-tag and reset algorithm |
| [0006](adr/0006-pluggable-authentication.md) | Authentication is an interface; TokenReview with an explicit audience comes first |
| [0007](adr/0007-mandatory-authorization.md) | Authorization is a mandatory consumer decision; the `Node` is never trusted |
| [0008](adr/0008-library-owns-listener-and-hardening.md) | The library owns the listener and every limit; secure by default; no asset route |
| [0009](adr/0009-observability-without-leaks.md) | Bounded metrics, delivery signals and readiness; no debug surface |
| [0010](adr/0010-attachment-fragments.md) | The library generates the Envoy-side fragment; the consumer wraps it |
| [0011](adr/0011-test-kit-and-envoy-matrix.md) | Ship a test kit; Envoy 1.38 is the floor, and 1.39, 1.40 and `main` are tested too |
| [0012](adr/0012-kubernetes-is-optional.md) | The core does not depend on Kubernetes; one Go module |
| [0013](adr/0013-secrets-as-second-kind.md) | Secrets are a second kind with stricter rules: no insecure mode, no retry, never observable |

## 4/6 — What you decided, and what is still open

### Decided on 2026-12-08

| Topic | Your decision | Recorded in |
| --- | --- | --- |
| Default pod token in the first release | Acceptable, as long as authentication stays an interface | [ADR-0006](adr/0006-pluggable-authentication.md) |
| Asset serving | Must be separated: not on the library's listener; CKO serves its module on a second listener | [ADR-0008](adr/0008-library-owns-listener-and-hardening.md) |
| Second consumer | A dynamic module | [ADR-0001](adr/0001-extract-a-new-library-from-cko.md) |
| Licence and home | Apache-2.0; the project is named `leafxds`, at `github.com/rikatz/leafxds`. The repository does not exist yet and its owner creates it | [ADR-0001](adr/0001-extract-a-new-library-from-cko.md) |
| Supported Envoy | 1.38 as the floor (Istio 1.30), after comparing 1.38, 1.39 and 1.40; `main` is tested as well | [ADR-0011](adr/0011-test-kit-and-envoy-matrix.md) |
| Targets | Istio is the declared target. OpenShift Service Mesh is withdrawn for now, and Kuadrant is not pursued as a consumer | [ADR-0010](adr/0010-attachment-fragments.md) |
| SDS | On the roadmap, on the same baseline | [ADR-0002](adr/0002-scope-ecds-and-sds.md), [ADR-0013](adr/0013-secrets-as-second-kind.md) |
| CKO adoption date | Undecided, and not important now | [ADR-0001](adr/0001-extract-a-new-library-from-cko.md) |
| Istio upstream | No approval sought; Istio is prior art | [ADR-0010](adr/0010-attachment-fragments.md) |

### Still open

1. **Status of the decision records.** They stay marked Proposed. You review them one by one after they are pushed.

## 5/6 — Claims to verify by experiment before they shape the plan

Nothing in the research was executed. Each item below is unverified.

| # | Claim to test | If it holds, then | If it fails, then |
| --- | --- | --- | --- |
| 1 | Envoy acknowledges a resent, previously rejected config without building it (issue #48760), on 1.40 and `main` | Keep the retry tag as designed in [ADR-0005](adr/0005-nack-aware-delivery.md) | Simplify the retry and drop the tag carrier |
| 2 | A payload-neutral tag carrier exists for arbitrary filter types | Make the tag carrier a library default | Keep it a consumer input, as in [ADR-0004](adr/0004-consumer-contract.md) |
| 3 | A remote dynamic module through ECDS rejects the first push on a cache miss | Document dynamic modules as needing a tag carrier | Remove that note from ADR-0005 |
| 4 | An Istio-managed proxy can present its workload certificate to a third-party server without bootstrap changes | Plan the mutual-TLS authenticator for Istio | Treat mutual TLS as usable only where the consumer owns the bootstrap |
| 5 | The library behaves the same on real Envoy 1.38, 1.39 and 1.40, as the source comparison in [ADR-0011](adr/0011-test-kit-and-envoy-matrix.md) indicates | Keep 1.38 as the floor | Raise the floor to the first version that passes |
| 6 | go-control-plane sends an empty response when the snapshot lacks the requested name | Keep the "never empty" guard as a tested requirement | Record the real behaviour and keep the guard anyway |
| 7 | Envoy treats `PermissionDenied` as terminal for a subscription | Keep CKO's status mapping | Change which status the library returns on revocation |
| 8 | grpc-go and `x/net` are patched for MadeYouReset and the CONTINUATION flood at the minimum versions in the requirements | Keep the stated minimum versions | Raise the minimum or add a listener-level guard |
| 9 | CKO's `internal/xds` tests pass unchanged at its current head | Start extraction from a green baseline | Fix the baseline in CKO first |
| 10 | CKO's retry algorithm converges against Envoy's unified mux, the default on `main`, which CKO's test model does not cover | State that `main` works | Extend the model and the algorithm, or document `unified_mux=false` |
| 11 | `google_grpc` with a token file works inside an `SdsSecretConfig` on `istio/proxy` | Deliver SDS on the token path | SDS waits for the mutual-TLS authenticator |
| 12 | Envoy acknowledges a resent, previously rejected secret without loading it (issue #48860) | Keep "no retry" for secrets in [ADR-0013](adr/0013-secrets-as-second-kind.md) | Revisit the secret delivery rules |
| 13 | The identity an Istio gateway presents to an SDS extension provider's cluster is a mesh workload certificate | Design the mutual-TLS authenticator around it | Find which credential that path carries first |
| 14 | A filter configuration and the secret it references apply in a safe order when published together | Document the pairing as supported | Publish the secret first and document the order |

Attachment through Envoy Gateway `EnvoyPatchPolicy` and Kuma `MeshProxyPatch` is also untested. Test those only if a consumer makes them a target.

## 6/6 — Next steps

1. The decision records are pushed as Proposed and reviewed one by one.
2. After that, experiments 1, 5, 9 and 12 run first, because they need only released Envoy binaries and CKO's own tests.
3. After the experiments, the implementation plan is written against [requirements.md](requirements.md), in the order: extract generic files with their tests, remove Coraza coupling, add the consumer contract with both kinds, add the dynamic-module consumer, then CKO migration when it is scheduled.

One item is deliberately not in these documents: an unverified observation about another project's token handling was removed from the notes. If it is worth pursuing, then verify it and report it privately to that project.

**Key takeaways:**

- The library is feasible, justified, and mostly already written inside CKO.
- It serves two resource kinds, extension configs and secrets, with one stream method each and one resource per stream.
- Security rests on three rules: identity only from the credential, a mandatory authorization decision, and panic recovery on every stream.
- Attachment and credentials on the proxy side limit where the library can be used, more than anything in the server.
- A review of the decision records and fourteen experiments stand between this research and an implementation plan.
