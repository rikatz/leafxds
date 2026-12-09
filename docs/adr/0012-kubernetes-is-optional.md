# ADR-0012: The core does not depend on Kubernetes; Kubernetes support lives in separate packages of one module

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will keep the serving core free of Kubernetes imports and put the TokenReview authenticator and the certificate file watcher in their own packages, inside a single Go module, because some realistic consumers have no Kubernetes API and the generic code barely uses it. The main trade-off is that non-Kubernetes consumers still see Kubernetes modules in the dependency graph, though not in their binaries.

## Context

**The generic code uses Kubernetes in few places.** In CKO, `auth.go` uses `k8s.io/api/authentication/v1` and client-go for TokenReview. The generic listener uses controller-runtime only for `certwatcher` and for the Runnable method shape. The `client.Reader` use is all in `authorize.go`, which is Coraza-specific. See [CKO notes][cko] sections 1 and 13.

**Some consumers have no Kubernetes.** Kuma universal mode, Consul and VM proxies need a different verifier and no informers. See [use-case notes][use] section 5.

**Authentication and authorization are interfaces already.** [ADR-0006](0006-pluggable-authentication.md) and [ADR-0007](0007-mandatory-authorization.md) make both pluggable, so nothing in the core needs to know where an identity comes from.

**The first consumers are all Kubernetes operators.** CKO uses controller-runtime, and wants the library to start and stop with its manager.

**Multiple Go modules have a known cost.** go-control-plane's own module split in `v0.13.2` broke dependency upgrades for downstream users (issue #1074).

**The server needs very little privilege.** It needs permission to create TokenReviews, plus whatever the consumer's authorization decision reads. See [security notes][sec] section 9.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. One module; Kubernetes pieces in separate packages | Simple releases; core imports stay clean | Kubernetes modules appear in every consumer's `go.mod` graph |
| B. Separate modules for core and Kubernetes | Clean dependency graph for non-Kubernetes users | Multi-module releases; the failure mode go-control-plane hit |
| C. Kubernetes-only library | Least design work | Contradicts the pluggable authenticator; excludes universal-mode users |

## Decision

We will take option A. The core packages import no `k8s.io` or controller-runtime package. The TokenReview authenticator, and a certificate source that watches files, live in their own packages. The server's lifecycle is a plain start function that takes a `context.Context` and returns when the context ends, which fits a controller-runtime manager without importing it. The library does no leader election; every replica serves.

## Consequences

- **Positive:** a non-Kubernetes consumer implements two interfaces and uses the core unchanged.
- **Positive:** CKO can add the server to its manager as a runnable with a one-line adapter.
- **Positive:** the library's RBAC footprint is one rule, `create` on `tokenreviews`, and only when the TokenReview authenticator is used.
- **Negative:** a non-Kubernetes consumer still downloads Kubernetes modules when resolving dependencies.
- **Follow-up work:** if a non-Kubernetes consumer objects to the dependency graph, then split the Kubernetes packages into their own module at that point.
- **Follow-up work:** when extracting, then replace the `certwatcher` import with a small file watcher or the standard library, so the core loses its only controller-runtime dependency.

## References

- [CKO serving-plane notes][cko], sections 1, 9 and 13.
- [Use-case and attachment notes][use], section 5.
- [Security notes][sec], section 9.
- go-control-plane issue [#1074](https://github.com/envoyproxy/go-control-plane/issues/1074).

[cko]: <../research_notes/Common ECDS server library/cko_serving_plane.md>
[use]: <../research_notes/Common ECDS server library/use_cases_and_attachment.md>
[sec]: <../research_notes/Common ECDS server library/security_threat_model_inputs.md>
