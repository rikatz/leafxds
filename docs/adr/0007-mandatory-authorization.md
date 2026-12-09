# ADR-0007: Authorization is a mandatory consumer decision per identity and resource name, and the `Node` is never trusted

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will require every consumer to supply an authorization decision for each pair of verified identity and resource name, deny by default, and never use the client's `Node` for any decision, because authorizing on client-supplied identity is the most common root cause of vulnerabilities in comparable servers. The main trade-off is that a consumer cannot start a server without writing this decision.

## Context

**Authorization fails more often than authentication.** Across 43 advisories in xDS and SDS serving planes, the recurring root cause is a server that authenticates one value and then authorizes on another that the client supplied: a node ID, node metadata, an in-band identifier or a label. See [security notes][sec] sections 3 and 7.

**go-control-plane's cache is keyed by the client.** `SnapshotCache` selects what to send by node hash. If the node comes from the request, the client chooses its own snapshot. See [go-control-plane notes][gcp] section 3.

**Istio binds identity to the claim, and learned why.** istiod checks the authenticated identity against the namespace and service account the node claims, and returns `PermissionDenied` on a mismatch (`PILOT_ENABLE_XDS_IDENTITY_CHECK`, default true). Its SDS path enforces same-namespace access plus a SubjectAccessReview. Several 2026 bulletins came from generators that skipped such checks. See [Istio notes][istio] sections 3, 5 and 9.

**CKO asks four questions of its consumer code.** May this identity have this resource; which content key does the resource belong to; how many pods share this identity; and which single resource is this identity granted. It re-authorizes every message. See [CKO notes][cko] section 13.

**Error responses can leak existence.** If "unknown resource" and "not allowed" differ in status, message or log content, a tenant can enumerate other tenants' resources.

**Informer-backed authorization goes stale silently.** CKO's mapping has a freshness bound, but an interrupted watch can refresh it from stale data. Revocation during a watch partition is not guaranteed.

**Extension payloads often carry secrets.** WAF rule data and credentials inside plugin configuration are delivered through this path.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Mandatory decision per identity and resource name, default deny | Closes the dominant vulnerability class by construction | Every consumer must implement it |
| B. Optional authorizer, allow-all when absent | Easy to start | The unsafe configuration is the default one |
| C. Library ships a Kubernetes model (namespace equals namespace) | Nothing to write for simple cases | Wrong for cross-namespace gateways; the library cannot know who owns what |

## Decision

We will take option A, with these rules:

- **The decision is required.** A server cannot be constructed without one.
- **The question includes the resource kind**, extension config or secret, so access to one never implies access to the other.
- **It is asked on every request**, including subscription changes and rejections, not only when the stream opens.
- **Identity comes only from the authenticator.** No code path reads `Node` for a decision. The node value given to go-control-plane's cache is derived by the library.
- **Resource names are validated before authorization**: bounded length and a consumer-declared shape.
- **A stream names exactly one resource.** A wildcard, or a first request with no name, is refused. A later request without a name, including a replayed rejection, is bound to the resource the stream already named, as CKO does today.
- **Unknown and unauthorized are indistinguishable** to the peer: same status, same fixed message.
- **The consumer states a maximum staleness** for its authorization data, and the library fails closed when the data is older.
- **Revocation is immediate.** The consumer signals "authorization for this resource changed" and the library closes the affected streams.

The decision may also return a capacity hint (how many proxies share this identity). Without one, the library uses flat per-identity limits.

## Consequences

- **Positive:** a compromised tenant workload with a valid token cannot read another tenant's resource by changing its node ID or the requested name.
- **Positive:** the authorization model stays where the knowledge is. CKO keeps its Engine, Gateway, Pod and ServiceAccount mapping.
- **Negative:** workloads that share a ServiceAccount share access. The library cannot fix this; pod-bound checks and per-pod quotas narrow it.
- **Negative:** a proxy that already holds a config keeps enforcing it after revocation. The server stops delivery; it cannot erase what a proxy holds.
- **Follow-up work:** if a revocation guarantee under watch partition is claimed, then verify it with a test first. CKO lists this as unproven.
- **Follow-up work:** response timing as an existence oracle was not examined in any source. If the payloads are sensitive, then measure it.

## References

- [Security notes][sec], sections 3, 7, 8 and 10.
- [CKO serving-plane notes][cko], sections 5 and 13.
- [Istio notes][istio], sections 3, 5 and 9.
- [go-control-plane notes][gcp], section 3.
- [Threat model](../threat-model.md).

[sec]: <../research_notes/Common ECDS server library/security_threat_model_inputs.md>
[cko]: <../research_notes/Common ECDS server library/cko_serving_plane.md>
[istio]: <../research_notes/Common ECDS server library/istio_xds_practices.md>
[gcp]: <../research_notes/Common ECDS server library/go_control_plane_capabilities_gaps.md>
