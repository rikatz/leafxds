# ADR-0011: The library ships a test kit and is tested against real Envoy versions

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will publish CKO's Envoy client model, transport abuse harness and loopback fixture as a test kit for consumers, and run the library against a matrix of real Envoy builds, because Envoy's behaviour differs between versions and nothing in this research was executed. The main trade-off is a heavier continuous-integration setup.

## Context

**The research read code; it did not run it.** All seven research tracks report behaviour from reading source. Several key claims are marked unverified, including the cache-miss rejection of remote modules through ECDS and the delta "missing resource" warming hang.

**Envoy changes under the library.** The unified mux became the default on `main`. As a result, a state-of-the-world response that omits the resource is ignored up to 1.40 and rejected on `main`. See [Envoy notes][envoy] section 1 and the version table at the top of that file.

**CKO's model does not cover that change.** Its Envoy client model states that the unified mux "is not modelled" (`cko@537838d: internal/xds/proxymodel_test.go:53`). The model therefore covers the default of Envoy 1.39 and 1.40, but not the default of `main`.

**Proxy builds differ.** `google_grpc` and `file_based_metadata` are build-time options. They are present in `istio/proxy`, absent in Cilium's proxy, and unverified for OpenShift's.

**CKO has the test assets already.** Its `internal/xds` package has about 244 test functions, almost all running against the production TLS listener on loopback with a fake TokenReview. Three assets are directly reusable. See [CKO notes][cko] section 11.

| Asset | What it checks |
| --- | --- |
| Envoy ECDS client model (`proxymodel_test.go`) | The hash-before-build rule, node-on-first-request, reconnects, lost and refused sends |
| Transport abuse harness (`admission_test.go`) | Bodies before authentication, one-byte frames, oversize messages, stalled readers |
| Listener fixture (`listener_test.go`) | Real listener on `127.0.0.1:0` with a CA and leaf generated per run |

**A consumer's tag carrier needs a test.** The client model is the only executable statement of the quirk the retry tag exists for. A consumer that writes a tag carrier for a new filter type has no other way to check it. See [ADR-0004](0004-consumer-contract.md).

**A valid protobuf does not establish proxy behaviour.** CKO's own strategy says so, and uses real gateway integration tests for data-plane behaviour.

**Request handling is the crash surface.** Most Istio bulletins in scope include a crash reachable by a low-privilege or unauthenticated party. The Istio notes name fuzzing of request handling as the highest-value control after panic recovery.

**Between Envoy 1.40 and `main` the wire protocol is the same; four client behaviours changed.** None of them is reached by a server that follows these decisions.

| Change on `main` | What the server would see | Why it does not affect the library |
| --- | --- | --- |
| Unified mux is the default | A response that omits the resource is rejected instead of ignored | The library never sends such a response ([ADR-0005](0005-nack-aware-delivery.md)) |
| One rejecting subscription no longer blocks the others on a stream | Only matters when one response serves several subscriptions | Each stream has one subscription ([ADR-0002](0002-scope-ecds-and-sds.md)) |
| A cached SDS secret is replayed to a new watch on the same mux | Fewer repeated requests for a secret | Client-side only |
| The unified delta mux subscribes to `*` explicitly | Delta requests change | The library serves state-of-the-world only |

Two points on `main` are unverified: the exact rejection message format on the unified mux, and whether CKO's retry algorithm converges there. The runtime flag `envoy.reloadable_features.unified_mux` set to `false` restores the 1.40 behaviour if a difference appears. See [Envoy notes][envoy], version table.

**Envoy 1.38 and 1.39 behave like 1.40 for everything this library relies on.** Twenty client source and API files were compared across `v1.38.0`, `v1.38.9`, `v1.39.0`, `v1.39.6`, `v1.40.0` and `v1.40.2`, together with the release notes of every version in between.

- **Identical in all six versions:** `grpc_subscription_factory.cc` (one stream per non-ADS subscription), `backoff_strategy.cc`, `subscription_factory.h`, the `file_based_metadata` credential (`config.cc`), and the API files `extension.proto`, `grpc_service.proto`, `file_based_metadata.proto` and `secret.proto`.
- **Changed by refactoring only:** `config_discovery_impl.cc`, `sds_api.cc`, `subscription_factory_impl.cc`, `utility.cc`, `grpc_mux_impl.cc`, `grpc_stream.h` and `watch_map.cc`. The changes are `absl::optional` to `std::optional`, a new resource-type helper, added log lines, stats tags and file polling for SDS.
- **Present in `v1.38.9`:** one resource with a matching name for ECDS (`config_discovery_impl.cc:115-121`), the hash recorded before the config is applied (`config_discovery_impl.cc:124-125`, `:148`), the same for secrets (`sds_api.cc:103-107`), the SDS exemption from the static-cluster rule (`subscription_factory_impl.cc:67-68`), rejection of aggregated sources (`subscription_factory_impl.cc:75-77`), and the unified mux off by default (`runtime_features.cc:157`).
- **Proxy builds:** `istio/proxy` builds Envoy `1.38.10-dev` on `release-1.30`, `1.39.7-dev` on `release-1.31` and `1.40.3-dev` on `release-1.32`. All three list `file_based_metadata` in the extension build configuration and disable `google_grpc` only under the `compile-time-options` build.

**Three features need more than the floor.**

| Feature | Needs Envoy | Why |
| --- | --- | --- |
| Generic secrets over SDS | 1.38.7, 1.39.4 or 1.40.0 | A race that could destroy a shared generic-secret provider on a worker thread was fixed there (`changelogs/1.38.7.yaml:26`, `changelogs/1.39.4.yaml:39`, `changelogs/1.40.0.yaml:936`) |
| Upstream HTTP filters through ECDS | 1.40.0 | A use-after-free was fixed (`changelogs/1.40.0.yaml:901`); the 1.38 and 1.39 patch notes do not list it |
| A dynamic-module consumer | 1.40.0 | The module ABI is frozen from 1.40, and modules can subscribe to generic secrets from 1.40.0 (`changelogs/1.40.0.yaml:1869`) |

One 1.39.0 change is worth knowing: extensions are no longer looked up by name, only by the type URL of their typed config (`changelogs/1.39.0.yaml:608`). A payload with a proper typed config works on every version.

This comparison is a reading of source and release notes at the tags named, in `envoy@b45fd5c1a6: changelogs/` for the notes. Nothing was run. The upstream support windows of Envoy 1.38 and Istio 1.30 were not checked.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Public test kit, plus a real-Envoy matrix in the library's CI | Consumers can test their own inputs; version drift is caught | More CI time; container images to maintain |
| B. Unit tests against the model only | Fast | The model can be wrong, and it was written from one Envoy version |
| C. Leave integration testing to each consumer | Smallest library | Every consumer rediscovers the same Envoy quirks |

## Decision

We will take option A. The library publishes a test package with the Envoy ECDS client model, a fake authenticator, the loopback TLS fixture, and a conformance suite built from CKO's admission and request tests, parameterised by the consumer's authorization decision. The library's own CI also runs end-to-end tests against real Envoy. The supported floor is Envoy 1.38, which is the Envoy inside Istio 1.30. The matrix holds Envoy 1.38, 1.39, 1.40 and `main`, plus the `istio/proxy` build of Istio 1.30, 1.31 and 1.32. Three features need a newer Envoy than the floor; the table in the context lists them. Request parsing gets fuzz tests. Every test class covers both resource kinds; the client model gains an SDS counterpart that reproduces the hash-before-load behaviour of Envoy issue #48860.

## Consequences

- **Positive:** the unverified claims in the research notes become tests with a recorded result.
- **Positive:** a consumer can prove its tag carrier and authorization decision without a cluster.
- **Positive:** a behaviour change in a new Envoy release fails CI in the library, not in production at a consumer.
- **Negative:** the client model must be generalised, because today it knows about Wasm module caching.
- **Negative:** a support claim for a control plane now costs a CI job, and the matrix has four Envoy versions.
- **Negative:** the 1.38 floor rests on a source comparison, so the first matrix run is what confirms it.
- **Follow-up work:** if the model and real Envoy disagree, then fix the model and record the Envoy version where they diverged.
- **Follow-up work:** when the matrix first runs, then record a result for each unverified item listed in the [open questions](../README.md).
- **Follow-up work:** if a hot path such as per-request validation gains an allocation, then measure before optimising; allocation-free behaviour is a goal, not a tested guarantee.

## References

- [CKO serving-plane notes][cko], section 11.
- [Envoy mechanics notes][envoy], sections 1 and 4, and the version table.
- [Istio notes][istio], section 9.
- [Use-case and attachment notes][use], section 1.

[cko]: <../research_notes/Common ECDS server library/cko_serving_plane.md>
[envoy]: <../research_notes/Common ECDS server library/envoy_xds_ecds_mechanics.md>
[istio]: <../research_notes/Common ECDS server library/istio_xds_practices.md>
[use]: <../research_notes/Common ECDS server library/use_cases_and_attachment.md>
