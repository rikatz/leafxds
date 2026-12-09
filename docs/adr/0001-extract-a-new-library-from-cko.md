# ADR-0001: Build a new library by extracting CKO's serving plane

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will create a new Go library by extracting and generalising the `internal/xds` package of the Coraza Kubernetes Operator (CKO), because no reusable hardened ECDS serving plane exists anywhere else. The main trade-off is that the "generic" boundary is proven by one consumer only, so the public API stays unstable until a second consumer runs on it.

## Context

**The code already exists, but nobody can import it.** CKO's `internal/xds` holds 6,038 non-test lines, of which about 4,900 are generic serving-plane code. Go forbids importing an `internal/` package from another module, so every other operator has to start again. See [CKO notes][cko] section 1.

**No published library covers this.** The prior-art survey found no reusable library that provides TLS, proxy authentication, per-resource authorization, stream limits, NACK backoff, metrics and readiness for ECDS or any single xDS type. See [prior-art notes][prior], first question.

**The problem recurs.** Envoy Gateway, kgateway, Kuma, Cilium, Contour, Clutch and CKO each rebuilt authentication, NACK handling, metrics or limits on top of go-control-plane, inside their own application. NACK backoff alone has five independent implementations with different delays. See [prior-art notes][prior], second question.

**Without a library, operators ship unhardened servers.** One operator found in the survey (kubewaf) serves ECDS in plaintext, with no authentication and one snapshot for all proxies.

**Upstream is not going to absorb it.** NACK handling was proposed to go-control-plane four times since 2018 (issues #46, #582, #962 and PR #794) and never merged. No proposal for authentication, authorization, TLS, limits or metrics was found, and issue #500 ("what would a reference implementation control plane look like?") has been open since 2021 with no outcome. See [go-control-plane notes][gcp] section 4.

**There is no second consumer yet.** Every "generic" classification in the CKO inventory is a reading of one implementation, not a demonstrated reuse. See [CKO notes][cko] section 13, gaps.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. New library, extracted from CKO | Starts from code that already passed security review and about 244 tests; CKO becomes the first consumer | Generic boundary unproven until a second consumer exists |
| B. Contribute the pieces to go-control-plane | One upstream home | Maintainers declined NACK handling four times; 13 months between the last two releases; no interest shown in auth or metrics |
| C. Depend on Kuma's `pkg/util/xds` and callbacks | Public path, has auth, stats and NACK callbacks | Pulls in Kuma core; needs Kuma's `replace` of go-control-plane, which Go does not inherit from dependencies |
| D. Adopt `linkedin/diderot` | A real library with rate limits and stats | Not built on go-control-plane, ADS only, no authentication |
| E. Move CKO's package to a public path inside CKO | No new repository | Consumers import a WAF operator and its dependency graph; Coraza types stay entangled |

## Decision

We will take option A: a new, separately versioned Go module whose first content is CKO's generic serving-plane code with the Coraza coupling removed. CKO then replaces `internal/xds` with the library. The public API is declared unstable (`v0`) until two consumers run on it: CKO, and a dynamic-module consumer, chosen on 2026-12-08. A consumer that serves secrets ([ADR-0013](0013-secrets-as-second-kind.md)) is a further proof, not a replacement. The library is licensed Apache-2.0, like CKO. The project is named `leafxds`, at `github.com/rikatz/leafxds`, decided on 2026-12-08: ECDS and SDS are the leaf xDS resources that a second server can own, and the name states that scope.

## Consequences

- **Positive:** the seven security-fix commits made in CKO between 2026-11-04 and 2026-11-24 are carried over once and inherited by every consumer.
- **Positive:** CKO shrinks to the Coraza-specific parts: the authorization model, rendering, acceptance and the asset route.
- **Negative:** a library flaw becomes a flaw in every consumer, so the library needs its own security policy and release discipline. See the [threat model](../threat-model.md).
- **Negative:** when CKO adopts the library is undecided, so the library and CKO's `internal/xds` can drift apart until it does.
- **Negative:** extraction will surface hidden coupling, such as the hard-coded metric prefix, logger names and constants like `podStreamCap`.
- **Follow-up work:** if extraction starts, then begin with a mechanical move of the files classified generic in [CKO notes][cko] section 1, keeping their tests green, before changing any behaviour.
- **Follow-up work:** after the mechanical move, then make the four changes where these decisions ask more than CKO does today: cap the authentication cache, reload the CA without restart, make the token audience mandatory, and name every transport limit. See the [threat model](../threat-model.md), section 11.
- **Follow-up work:** if a design choice differs between CKO and the second consumer, then resolve it in the library before tagging `v1`.

## References

- [CKO serving-plane notes][cko], sections 1, 6 and 13.
- [Prior-art survey][prior], all four questions.
- [go-control-plane notes][gcp], sections 4 and 7.
- Licence: CKO is Apache-2.0, so its code can be moved with attribution. See the [reuse map](../reuse-map.md).

[cko]: <../research_notes/Common ECDS server library/cko_serving_plane.md>
[prior]: <../research_notes/Common ECDS server library/prior_art_survey.md>
[gcp]: <../research_notes/Common ECDS server library/go_control_plane_capabilities_gaps.md>
