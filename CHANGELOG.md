# Changelog

## 0.5.2 — 2026-12-01

**Standardized production detail policy** (fixes the missing-scopes
strip observed live 2026-12-01: a broker 403's `missing_scopes` was
stripped wholesale in production, so campus-classroom showed
"deployment configuration problem" for a plain re-consent situation
instead of its reconnect UX). Production error envelopes now keep the
error class's declared `production_safe_detail_keys` — a remediation
floor of stable identifiers and protocol codes (`oauth_error`,
provider/integration/user_id/client_id uids, scope-name lists,
`error_type`) — and strip everything else (internals, tracebacks, raw
values). `ValidationError` field entries keep only
field/code/message. All three JSON error handlers route through one
policy helper; token errors keep their stricter `oauth_error`-only
contract unchanged. Also adds the `UPSTREAM_GRANT_REVOKED` error
constant for upstream-credential revocations (consumed by campus.auth's
broker and campus-classroom's reconnect mapping).

## 0.5.0 — 2026-11-17

**Breaking**: `InternalError.from_exception` no longer embeds
`str(exception)` in the client-facing message (campus#1128;
environment-access-policy §4 — error messages are a student debug
surface and driver exceptions embed internals: pymongo
credential-bearing URIs, psycopg2 SQL fragments, boto endpoints). The
factory now returns the static INTERNAL_ERROR message with the driver
class name in `details.error_type`, and logs the exception text to the
server log (superadmin-only) at raise time. All 80+ `from_exception`
raise sites across campus.auth/api/audit are fixed by this one change;
the development traceback in the generic handler's 500s still carries
the exception text for debugging.

## 0.4.0 — 2026-11-17

**Breaking**: policy scrubs for client-facing error surfaces
(campus-common#8; environment-access-policy 2026-11-17 §4 — error
messages are a student debug surface in production and must not reveal
sensitive information).

- The generic 500 handler returns the static INTERNAL_ERROR message in
  production. It previously returned `str(exception)`, which leaked
  driver text (pymongo `InvalidURI` echoes credential-bearing
  connection URIs; psycopg2 errors carry SQL fragments; boto errors
  carry endpoints) into student-visible responses. Development keeps
  the exception text (plus the existing development traceback) for
  debugging; the full detail is always in the server log line.
- Unknown-route 404s return the standard NOT_FOUND envelope instead of
  a bare `{}` — error messages must be clear about what failed. The
  message stays static (no request-path echo).
- `env.get_flag` and `services._origin_var` configuration errors name
  the offending variable without echoing its value ("names yes, values
  no"), so a mis-pasted secret cannot reach an error message.

## 0.3.0 — 2026-11-02

**Breaking**: `campus.common.services` no longer ships a per-environment
`BASE_URLS` table. Campus is deployment-agnostic — the shared kernel
must not bake in deployment topology (college-pinned origins), so the
environment is the single source of truth: `CAMPUS_<SERVICE>_URL` /
`<SERVICE>_URL` / `CAMPUS_BASE_URL` / `BASE_URL`. An unconfigured
service now raises `ValueError` naming the variables to set (previously
it fell back to hardcoded development/staging/production origins).
Everything else a consumer needs to know about a service comes from its
OpenAPI description at the service's standard path.

- Removed the exported `BASE_URLS` symbol and the `testing`
  resolves-to-development fallback tier (client semantics: an
  unconfigured service errors in every environment).
- `get_base_url` / `resolve_base_url` behavior otherwise unchanged
  (precedence, bare-origin validation, testing/in-process canonical
  semantics).

## 0.2.2 — 2026-11-02


## 0.2.2 — 2026-11-02

- New `campus.common.services` module: the service URL registry. One
  resolver (`get_base_url` / `resolve_base_url`) owns where Campus
  services live, replacing the URL tables duplicated across
  campus.config, the campus_python SDK, and per-app resolvers.
  Resolution precedence: `CAMPUS_<SERVICE>_URL` > `<SERVICE>_URL` >
  `CAMPUS_BASE_URL` > `BASE_URL` > the per-environment `BASE_URLS`
  table. Override/base values must be bare origins and are validated
  like `PUBLIC_URL`. `get_base_url` keeps the deployment semantics
  (testing and in-process self-calls resolve to the canonical origin);
  `resolve_base_url` is the client semantics the SDK needs (no
  rewriting; `testing` resolves like development, matching the SDK's
  pre-registry behavior). Environment resolution reads `ENV` with the
  SDK's `CAMPUS_ENV` as fallback — the duality is unified here.
  Services outside the core table (e.g. `campus.profile`)
  resolve through overrides/base without registration.
- `env.py`: declared the service-URL override variables
  (`CAMPUS_BASE_URL`/`BASE_URL`, `CAMPUS_AUTH_URL`/`AUTH_URL`,
  `CAMPUS_API_URL`/`API_URL`, `CAMPUS_AUDIT_URL`/`AUDIT_URL`).

## 0.2.1 — 2026-10-28

- `utils` submodules other than `url` are now loaded lazily (module
  `__getattr__`), so a plain `import campus.common` no longer loads
  bcrypt — restores the lean-import contract guarded by the suite's
  `test_import_common_is_lean`. Public interface unchanged (same
  `__all__`; `from campus.common.utils import secret` works as before).

## 0.2.0 — 2026-10-28

First locked public-interface release. The interface is now
CI-enforced: closed-world `__all__` tests plus a checked-in manifest
(`tests/interface_manifest.json`) — an interface change is a deliberate
commit with a CHANGELOG entry and the version bump the diff dictates.

Promoted to the declared public interface (all previously worked via
undocumented submodule fallback):

- `campus.common.utils`: `uid`, `secret`, `utc_time`, `datacls`
  (`url` was already declared)
- `campus.common.errors`: `handlers` (the Flask integration surface —
  flask/werkzeug stay lazily imported, #861) and `base`
- `campus.common.validation`: `record`
- `campus.common.env`: full function/constant surface via a new
  `__all__`; the module-`__getattr__` variable lookup (`env.CLIENT_ID`)
  is documented as public interface
- `campus.common.schema`: `base`, `openapi` submodule declarations

Made private:

- `campus.common.utils.diff` → `campus.common.utils._diff` (zero
  consumers anywhere; rename, not deletion)

## 0.1.0 — 2026-10-28

Initial release: `campus.common` carved from the campus monorepo (env,
errors, introspect, schema, utils, validation). PEP 420 namespace
portion; stdlib + bcrypt only; flask stays lazy (#861).

## 0.3.1 — 2026-11-04

- New `campus.common.protocol` module: wire-protocol constants — journey/device
  cookie names with their TTLs and the trace/journey/device HTTP header names —
  as fixed, deployment-invariant vocabulary (campus#1041). This module is the
  single source of truth for the header names formerly kept in lockstep mirrors
  (`campus.flask_campus.propagation`, `campus.audit.middleware.tracing`,
  `campus_python.tracing`); those consumers re-source the names from here.
  Purely additive (patch): constants only, stdlib-free of third-party imports,
  so the lean-import contract is untouched.
