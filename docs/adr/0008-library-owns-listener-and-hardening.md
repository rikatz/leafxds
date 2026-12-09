# ADR-0008: The library owns the listener and every transport limit, and is secure by default

**Status:** Proposed

**Date:** 2026-12-08

**Summary:** We will have the library create and own the TLS listener and the gRPC server, set every limit explicitly, and recover panics on every stream, because the controls that matter most cannot be expressed as interceptors on a server the consumer builds, and because one unrecovered panic was the leading cause of control-plane outages in 2026. The main trade-off is that consumers cannot attach the library to a gRPC server they already run.

## Context

**grpc-go's defaults are permissive.** Concurrent streams are unlimited, the header list limit is 16 MiB, and connections have no maximum age. Two projects in the survey set `MaxConcurrentStreams` to 1,000,000 and one set the receive size to `math.MaxInt32`. See [security notes][sec] section 6 and [prior-art notes][prior], limits.

**One panic is a full outage.** istiod, Kuma, grpc-go and Envoy Gateway each shipped an unrecovered stream panic in 2026. istiod installs only unary interceptors, so nothing recovers on the xDS path; CVE-2026-145368 crashed it with a rejection for a type the stream never subscribed to. See [Istio notes][istio] sections 1 and 9.

**The important controls run before gRPC sees the request.** CKO bounds the connection, authenticates from headers before reading the body, bounds the cost of a token review, and applies write deadlines so that a peer that stops reading cannot hold resources. These live in a custom listener, not in interceptors. See [CKO notes][cko] section 5.

**CKO does not use grpc-go's own HTTP/2 transport.** Its listener serves each connection with `golang.org/x/net/http2` (`http2.Server.ServeConn`) and hands requests to `grpc.Server.ServeHTTP` (`internal/xds/listener.go:180-189`, `listener.go:421`, `listener.go:493`). The limits therefore sit on the HTTP/2 server: `MaxConcurrentStreams` 8, `MaxReadFrameSize` 16 KiB, `IdleTimeout` 15 s, `ReadIdleTimeout` 1 min. grpc-go's keepalive and connection-age options do not apply on this path, so the HTTP/2 advisories that matter most are those of Go and `x/net`, not of grpc-go's transport.

**Unimplemented RPC variants are an attack surface.** go-control-plane exposes a unary Fetch handler for all types. Envoy Gateway CVE-2026-53714 came from one RPC variant left outside authentication.

**Debug surfaces repeatedly bypass authorization.** Istio tightened its debug endpoints and debug xDS types several times in 2026, after vulnerabilities.

**Transport fixes land often.** The security notes give minimum versions: grpc-go 1.84.0 or patched 1.82.2 and 1.83.2, `x/net` 0.60.0, and Go 1.26.9 or 1.27.2. grpc-go's status for the MadeYouReset and CONTINUATION-flood attacks was not confirmed.

**Platforms impose TLS policy.** OpenShift has cluster TLS profiles, and FIPS builds restrict algorithms. The OpenShift default profile was not verified in this research.

**CKO serves a Wasm module on the same port.** Its listener dispatches HTTP/1.1 and HTTP/2 asset requests next to gRPC, with a "protected" rank in the connection pool. That weaves an unauthenticated route into the hardened listener.

## Options considered

| Option | Pros | Cons |
| --- | --- | --- |
| A. Library owns listener and gRPC server | Pre-body admission, write deadlines and connection bounds are possible; one secure default | Cannot share a consumer's existing gRPC server |
| B. Library provides interceptors and server options only | Composes with any server; reusable for ext_proc vendors | Cannot express pre-body controls; a consumer can forget one option |
| C. Both | Flexible | Two code paths to secure; the weaker one will be used |

## Decision

We will take option A for the first release. The library:

- **Requires TLS** for any bearer-token mode, with TLS 1.3 as the default, a floor that cannot go below TLS 1.2, and a hook for a platform-supplied `*tls.Config` whose floor is validated.
- **Reloads the serving certificate and CA without restart**, and reports their expiry.
- **Registers only the stream method it implements.** No Fetch, no delta, no reflection, no channelz, no pprof, no debug xDS type.
- **Keeps CKO's transport**: `x/net/http2` per connection, with gRPC served through `ServeHTTP`, because pre-body admission and write deadlines depend on it.
- **Sets every limit explicitly** at the layer where it applies: concurrent streams, frame size, header size, idle and read-idle timeouts and handshake timeout on the HTTP/2 server; receive and send message size on the gRPC server; stream lifetime with jitter, write deadlines, and bounds on every client-supplied string in the library's own code.
- **Limits per source, per identity, per identity group (for Kubernetes, the namespace) and globally**: connections, streams, authentication failures and responses.
- **Recovers panics** on every handler and interceptor, closes only that stream, and counts the event.
- **Offers insecure modes only through explicitly named options** that warn at startup.
- **Declares minimum dependency versions** and a policy for tracking transport advisories.

Asset serving is not part of the library's listener. Without that route the listener negotiates `h2` only, so CKO's HTTP/1.1 dispatch is not carried over. This was decided on 2026-12-08: asset serving must be separated from this listener, so CKO serves its module on a second listener.

## Consequences

- **Positive:** a consumer gets the hardened configuration by doing nothing.
- **Positive:** the seven CKO fix commits, each closing a distinct class of abuse, are inherited by every consumer.
- **Negative:** vendors of ext_proc or ext_authz servers cannot reuse the hardening yet. Keeping authentication and limits free of xDS-specific logic leaves that door open.
- **Negative:** CKO must move its asset route to a second listener before it can adopt the library.
- **Negative:** numeric defaults for header size and idle timeouts are not backed by measurement against Envoy.
- **Negative:** the serving certificate reloads in CKO today, but the CA is cached until restart (`internal/xds/ca.go:28-31`), so CA reload is new work, not extraction.
- **Follow-up work:** if a default limit is chosen, then confirm it against real Envoy in the version matrix of [ADR-0011](0011-test-kit-and-envoy-matrix.md).
- **Follow-up work:** if a second consumer needs to serve a module, then extract CKO's asset handler as an optional helper on its own listener.

## References

- [CKO serving-plane notes][cko], sections 5, 6 and 8.
- [Security notes][sec], sections 6, 7, 9 and 10.
- [Istio notes][istio], sections 1, 8 and 9.
- [Prior-art survey][prior], limits.
- [Threat model](../threat-model.md).

[cko]: <../research_notes/Common ECDS server library/cko_serving_plane.md>
[sec]: <../research_notes/Common ECDS server library/security_threat_model_inputs.md>
[istio]: <../research_notes/Common ECDS server library/istio_xds_practices.md>
[prior]: <../research_notes/Common ECDS server library/prior_art_survey.md>
