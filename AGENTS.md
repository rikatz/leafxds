# AGENTS.md

Instructions for AI coding agents and human contributors working in this repository.

## What this repository is

- `leafxds` (module path `github.com/rikatz/leafxds`) is a planned Go library for serving ECDS extension configs and SDS secrets beside a host control plane, built on `envoyproxy/go-control-plane`.
- The project is in the design phase. `go.mod` and a `doc.go` that only declares the package exist; there is no implementation yet.
- `docs/adr/` holds the architecture decisions. All are in status "Proposed" until the repository owner reviews them.
- Do not change the status of a decision record.
- Do not silently contradict a decision record. If code, a plan or a request conflicts with an ADR, say so, name the ADR, and stop.

## Where things are

- `docs/README.md`: the index; start here.
- `docs/adr/`: the decision records, read in numeric order.
- `docs/requirements.md`: requirements with stable IDs (`TRN-`, `AUN-`, `AUZ-`, `DLV-`, `LIM-`, `OBS-`, `API-`, `ATT-`, `TST-`, `REL-`, and `SDS-` in the addendum). Cite the IDs a change implements or affects.
- `docs/threat-model.md`: threats, mitigations and residual risk.
- `docs/reuse-map.md`: what to copy, what to learn from, what to avoid, and licence rules.

## Accuracy rules

- Do not invent APIs, flags, metric names, versions or CVE identifiers.
- Verify claims against source code or documentation before writing them down.
- When researching another project, read its current upstream code, not a stale local checkout.
- Label anything you could not verify as unverified.

## Go rules, for when code arrives

- Every blocking operation accepts and respects a `context.Context`.
- Log with structured key-value pairs. Messages start with a capital letter and have no trailing period.
- Never log tokens, headers or resource payloads. Bound client-supplied strings before logging them.
- Never use a client-controlled or secret value as a metric label. Label values come from fixed, enumerated sets.
- Errors returned to peers use fixed strings.
- Avoid avoidable heap allocations on per-request paths. Measure when the impact is unclear. Do not add tests that only enforce zero allocations.

## Security invariants

Each comes from a decision record. Do not weaken one without an ADR change approved by the owner.

- Identity comes only from the verified credential. Never read the xDS `Node` for any decision ([ADR-0006](docs/adr/0006-pluggable-authentication.md), [ADR-0007](docs/adr/0007-mandatory-authorization.md)).
- An authorization decision is mandatory: a server cannot be constructed without one, and it is asked on every request ([ADR-0007](docs/adr/0007-mandatory-authorization.md)).
- A stream names exactly one resource. Refuse a wildcard or a first request with no name ([ADR-0002](docs/adr/0002-scope-ecds-and-sds.md), [ADR-0007](docs/adr/0007-mandatory-authorization.md)).
- Never send an empty response for a missing resource ([ADR-0003](docs/adr/0003-hide-go-control-plane.md), [ADR-0005](docs/adr/0005-nack-aware-delivery.md)).
- Recover panics on every stream handler and interceptor; close only that stream and count the event ([ADR-0008](docs/adr/0008-library-owns-listener-and-hardening.md)).
- Expose no debug, reflection, pprof or channelz surface on the proxy-facing listener ([ADR-0008](docs/adr/0008-library-owns-listener-and-hardening.md), [ADR-0009](docs/adr/0009-observability-without-leaks.md)).
- Do not expose go-control-plane Go types in the public API; only Envoy protobuf messages may appear ([ADR-0003](docs/adr/0003-hide-go-control-plane.md)).
- Never transform, log or retry a secret ([ADR-0013](docs/adr/0013-secrets-as-second-kind.md)).

## Commits

- Every commit message follows [Conventional Commits v1.0.0](https://www.conventionalcommits.org/en/v1.0.0/): `<type>(optional-scope)!: <description>`.
- Allowed types: `feat`, `fix`, `build`, `chore`, `ci`, `docs`, `perf`, `refactor`, `revert`, `style`, `test`.
- Commit or push only when a human asks.

## Housekeeping

- Never write to `/tmp` or any system temp directory.
- Put scratch material in `.research-scratch/`, which is git-ignored.
- Do not create, rename or modify anything on GitHub.
