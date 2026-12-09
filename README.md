# leafxds

**Summary:** `leafxds` is a planned Go library for running a hardened xDS server for the two "leaf" resource kinds, ECDS extension configs and SDS secrets, beside a host control plane such as Istio. The project is in the design phase: no code exists yet, and every decision below is a proposal under review.

## The project is in the design phase and has no code yet

This repository holds research and planning documents. The Go module exists with a single `doc.go` that declares the package and contains no code, so there is nothing useful to import yet, and there is no release.

Every statement about behaviour in this file describes what is planned. Each points to the architecture decision record (ADR) that proposes it, and all thirteen ADRs are in status "Proposed".

The intended module path is `github.com/rikatz/leafxds`, and the licence is Apache-2.0 ([ADR-0001](docs/adr/0001-extract-a-new-library-from-cko.md)).

## The library will let an operator serve extension configs and secrets without building its own serving plane

An operator that wants to deliver its own filter configuration to Envoy proxies managed by another control plane needs a second xDS server. Today each project that does this rebuilds TLS, proxy authentication, authorization, limits, NACK handling and metrics on top of `envoyproxy/go-control-plane`, inside its own application ([ADR-0001](docs/adr/0001-extract-a-new-library-from-cko.md)).

The full feature set exists once, in the `internal/xds` package of the Coraza Kubernetes Operator (CKO), which Go does not allow other modules to import. `leafxds` will be built by extracting and generalising that code ([ADR-0001](docs/adr/0001-extract-a-new-library-from-cko.md)).

The consumer will supply resources and an authorization decision. The library will own the listener, TLS, proxy authentication, limits, NACK-aware delivery, metrics and readiness ([ADR-0004](docs/adr/0004-consumer-contract.md), [ADR-0008](docs/adr/0008-library-owns-listener-and-hardening.md)).

go-control-plane will be used internally, and none of its Go types will appear in the public API. Consumers will see the library's own types plus Envoy protobuf messages such as `TypedExtensionConfig` and `Secret` ([ADR-0003](docs/adr/0003-hide-go-control-plane.md)).

## The planned scope is two resource kinds, one named resource per stream, state-of-the-world only

The library will serve two resource kinds on one baseline ([ADR-0002](docs/adr/0002-scope-ecds-and-sds.md)):

- **Extension configs (ECDS):** `type.googleapis.com/envoy.config.core.v3.TypedExtensionConfig`.
- **Secrets (SDS):** `type.googleapis.com/envoy.extensions.transport_sockets.tls.v3.Secret`, with stricter rules than extension configs ([ADR-0013](docs/adr/0013-secrets-as-second-kind.md)).

Each kind will be served over its state-of-the-world gRPC stream method only, with exactly one explicitly named resource per stream. This matches what Envoy's ECDS and SDS clients send to a non-ADS source ([ADR-0002](docs/adr/0002-scope-ecds-and-sds.md)).

The library will not interpret either payload. The list of kinds is closed and internal, with no plug-in API for further resource types ([ADR-0002](docs/adr/0002-scope-ecds-and-sds.md)).

The serving core is planned to have no Kubernetes dependency. The TokenReview authenticator and a file-watching certificate source will live in separate packages of the same Go module ([ADR-0012](docs/adr/0012-kubernetes-is-optional.md)).

## These items are out of scope

The following are excluded on purpose ([ADR-0002](docs/adr/0002-scope-ecds-and-sds.md)):

- the other xDS types: LDS, CDS, RDS, VHDS, SRDS, EDS, LEDS and RTDS;
- ADS and delta xDS;
- workload-identity SDS over a node-local socket;
- data-path gRPC services: ext_proc, ext_authz, rate limit, RLQS, access log, tap, load reporting and CSDS.

State-of-the-world cannot remove a resource from a proxy. Withdrawing a resource will mean that the server stops distributing it; proxies keep what they already hold ([ADR-0002](docs/adr/0002-scope-ecds-and-sds.md)).

Serving assets such as Wasm modules is not part of the library's listener ([ADR-0008](docs/adr/0008-library-owns-listener-and-hardening.md)). Wrappers for a specific control plane's attachment object are left to the consumer ([ADR-0010](docs/adr/0010-attachment-fragments.md)).

## A consumer will supply five things

The proposed boundary between library and consumer has five inputs ([ADR-0004](docs/adr/0004-consumer-contract.md)):

1. **Resource source:** for each content key, the resource name, an opaque content version that is identical on every replica for identical bytes, and one resource of a stated kind, plus a signal that a key is withdrawn.
2. **Tag carrier (optional, extension configs only):** a way to produce different content with the same meaning, so that a retry after a transient rejection is actually rebuilt by Envoy ([ADR-0005](docs/adr/0005-nack-aware-delivery.md)).
3. **Authorization decision:** given a verified identity, a resource kind and a resource name, allow or deny, the content key, and optionally a capacity hint ([ADR-0007](docs/adr/0007-mandatory-authorization.md)).
4. **Change signals:** publish, withdraw, and "authorization for this resource changed", so the library can close affected streams at once.
5. **Attachment:** the consumer creates the object that points proxies at the server, wrapping Envoy configuration fragments that the library will generate ([ADR-0010](docs/adr/0010-attachment-fragments.md)).

Authentication will be an interface that returns a verified identity. The first planned implementation is Kubernetes TokenReview with a mandatory, explicitly configured audience; a mutual-TLS authenticator for SPIFFE identities is planned next ([ADR-0006](docs/adr/0006-pluggable-authentication.md)).

The library will provide bounded metrics on a Prometheus registerer the consumer supplies, an event for each ACK and rejection, generic readiness checks and audit events ([ADR-0009](docs/adr/0009-observability-without-leaks.md)). It will also publish a test kit with an Envoy client model, a fake authenticator, a loopback TLS fixture and a conformance suite ([ADR-0011](docs/adr/0011-test-kit-and-envoy-matrix.md)).

The public API is planned to stay unstable (`v0`) until two consumers run on it: CKO and a dynamic-module consumer ([ADR-0001](docs/adr/0001-extract-a-new-library-from-cko.md)).

## The security design rests on three rules and secure defaults

The library sits inside Envoy's trusted computing base, and its design adversary is a tenant workload holding a valid service-account token. The [threat model](docs/threat-model.md) lists the threats, mitigations and residual risks.

The three central rules are:

- **Identity only from the verified credential.** The xDS `Node` is never used for any decision ([ADR-0006](docs/adr/0006-pluggable-authentication.md), [ADR-0007](docs/adr/0007-mandatory-authorization.md)).
- **A mandatory authorization decision.** A server cannot be constructed without one; it is deny by default and asked on every request ([ADR-0007](docs/adr/0007-mandatory-authorization.md)).
- **Panic recovery on every stream.** A panic closes only that stream and is counted ([ADR-0008](docs/adr/0008-library-owns-listener-and-hardening.md)).

The library will own the TLS listener and set every transport limit explicitly. It will register only the stream methods it implements and expose no reflection, channelz, pprof or debug surface ([ADR-0008](docs/adr/0008-library-owns-listener-and-hardening.md), [ADR-0009](docs/adr/0009-observability-without-leaks.md)).

Secrets will get stricter rules: no insecure mode, a separate authorization question, no transformation, no retry of rejected content, and no appearance in logs, metric labels, audit events or error text ([ADR-0013](docs/adr/0013-secrets-as-second-kind.md)).

One known residual risk is token replay. With the default pod token, whose audience is the Kubernetes API server, a compromise of the server exposes credentials valid against that API. The library is planned to state this in its documentation and startup log ([ADR-0006](docs/adr/0006-pluggable-authentication.md)).

## Envoy 1.38 is the proposed floor, with three features needing a newer Envoy

The proposed supported floor is Envoy `1.38`, which is the Envoy inside Istio `1.30`. The planned test matrix holds Envoy `1.38`, `1.39`, `1.40` and `main`, plus the `istio/proxy` builds of Istio `1.30`, `1.31` and `1.32` ([ADR-0011](docs/adr/0011-test-kit-and-envoy-matrix.md)).

The floor rests on a comparison of source and release notes; nothing has been run yet. The first matrix run is what confirms it ([ADR-0011](docs/adr/0011-test-kit-and-envoy-matrix.md)).

| Feature | Needs Envoy | Reason |
| --- | --- | --- |
| Generic secrets over SDS | `1.38.7`, `1.39.4` or `1.40.0` | A client race on shared generic-secret providers was fixed there |
| Upstream HTTP filters through ECDS | `1.40.0` | A use-after-free was fixed there |
| A dynamic-module consumer | `1.40.0` | The module ABI is frozen from `1.40`, and modules can subscribe to generic secrets from `1.40.0` |

Istio is the declared target, and Istio `EnvoyFilter` is the only attachment path proven today ([ADR-0010](docs/adr/0010-attachment-fragments.md)).

## The documentation lives in `docs/` and is best read in this order

1. [`docs/README.md`](docs/README.md): the index, answers to the research questions, decisions taken so far and open experiments.
2. [`docs/adr/`](docs/adr/): the thirteen proposed decisions, in numeric order; each is one page.
3. [`docs/requirements.md`](docs/requirements.md): what the library MUST, SHOULD and MUST NOT do, with stable requirement IDs.
4. [`docs/threat-model.md`](docs/threat-model.md): actors, assets, threats by STRIDE, mitigations and residual risk.
5. [`docs/reuse-map.md`](docs/reuse-map.md): which code to copy, which to learn from, what to avoid, and licences.

The [research report](<docs/reports/Common ECDS server library.md>) and the [research notes](<docs/research_notes/Common ECDS server library/>) hold the evidence. They were written before SDS moved into scope, so they still describe SDS as a later addition; the decision records, requirements and threat model are current.

## Next come the decision review, experiments and an implementation plan

The planned sequence, from [`docs/README.md`](docs/README.md), is:

1. The decision records are reviewed one by one while they stay "Proposed".
2. The first experiments run: those that need only released Envoy binaries and CKO's own tests.
3. An implementation plan is written against [`docs/requirements.md`](docs/requirements.md): extract generic files with their tests, remove Coraza coupling, add the consumer contract with both kinds, add the dynamic-module consumer, then migrate CKO when that is scheduled.

ECDS will not wait for SDS if the SDS experiments take longer ([ADR-0013](docs/adr/0013-secrets-as-second-kind.md)).

## Licence

`leafxds` is licensed under the Apache License, Version 2.0. See [`LICENSE.md`](LICENSE.md).
