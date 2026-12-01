"""campus.common.errors.base

Base error definitions, enums, and constants for Campus.
These errors are used to catch common API errors and return
standardised JSON responses.
"""

__all__ = (
    "APIError",
    "OAuthError",
    "ErrorConstant",
    "AUTH_RESPONSE_ERROR_TYPES",
    "TOKEN_RESPONSE_ERROR_TYPES",
)


from typing import Any, ClassVar, Literal

JsonValues = int | float | str | bool | None
JsonList = list[JsonValues]
JsonDict = dict[str, JsonValues]

AuthResponseErrorType = Literal[
    "invalid_request",
    "unauthorized_client",
    "access_denied",
    "unsupported_response_type",
    "invalid_scope",
    "server_error",
    "temporarily_unavailable",
]
TokenResponseErrorType = Literal[
    "invalid_request",
    "invalid_client",
    "invalid_grant",
    "unauthorized_client",
    "unsupported_grant_type",
    "invalid_scope",
    # Device Authorization Flow errors (RFC 8628)
    "authorization_pending",
    "slow_down",
    "expired_token",
    "access_denied",
]
AUTH_RESPONSE_ERROR_TYPES = (
    "invalid_request",
    "unauthorized_client",
    "access_denied",
    "unsupported_response_type",
    "invalid_scope",
    "server_error",
    "temporarily_unavailable",
)
TOKEN_RESPONSE_ERROR_TYPES = (
    "invalid_request",
    "invalid_client",
    "invalid_grant",
    "unauthorized_client",
    "unsupported_grant_type",
    "invalid_scope",
    # Device Authorization Flow errors (RFC 8628)
    "authorization_pending",
    "slow_down",
    "expired_token",
    "access_denied",
)

# Mapping of OAuth error strings to Campus error codes
# Used for envelope format conversion
_OAUTH_TO_CAMPUS_ERROR_CODES: dict[str, str] = {
    "unsupported_grant_type": "AUTH_UNSUPPORTED_GRANT",
    "unsupported_response_type": "AUTH_UNSUPPORTED_RESPONSE_TYPE",
}


class ErrorConstant(str):
    """Error enums.

    Error codes follow the API Error Handling Specification:
    - UPPER_SNAKE_CASE format
    - Stable across versions
    - Documented and machine-readable

    Reference: campus/api/docs/api-error-spec.md
    """
    # General API errors
    CONFLICT = "CONFLICT"
    FORBIDDEN = "FORBIDDEN"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    INVALID_REQUEST = "INVALID_REQUEST"
    NOT_FOUND = "NOT_FOUND"
    RATE_LIMITED = "RATE_LIMITED"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    UNAUTHORIZED = "UNAUTHORIZED"

    # Validation errors
    VALIDATION_FAILED = "VALIDATION_FAILED"

    # OAuth/Auth errors
    AUTH_INVALID_REQUEST = "AUTH_INVALID_REQUEST"
    AUTH_INVALID_CLIENT = "AUTH_INVALID_CLIENT"
    AUTH_INVALID_GRANT = "AUTH_INVALID_GRANT"
    AUTH_UNAUTHORIZED_CLIENT = "AUTH_UNAUTHORIZED_CLIENT"
    AUTH_UNSUPPORTED_GRANT = "AUTH_UNSUPPORTED_GRANT"
    AUTH_UNSUPPORTED_RESPONSE_TYPE = "AUTH_UNSUPPORTED_RESPONSE_TYPE"
    AUTH_INVALID_SCOPE = "AUTH_INVALID_SCOPE"
    AUTH_ACCESS_DENIED = "AUTH_ACCESS_DENIED"
    AUTH_SERVER_ERROR = "AUTH_SERVER_ERROR"
    AUTH_TEMPORARILY_UNAVAILABLE = "AUTH_TEMPORARILY_UNAVAILABLE"
    AUTH_TOKEN_INVALID = "AUTH_TOKEN_INVALID"
    AUTH_INSUFFICIENT_SCOPE = "AUTH_INSUFFICIENT_SCOPE"

    # Upstream-credential errors: the user's stored grant at an upstream
    # provider (e.g. the google.classroom vault) was revoked or expired at
    # the provider, so broker releases cannot proceed until the user
    # re-consents via the integration connect flow. Remediation is the
    # USER's (reconnect), not an operator's — clients key their reconnect
    # UX on this code; details carry provider/integration/user_id only.
    UPSTREAM_GRANT_REVOKED = "UPSTREAM_GRANT_REVOKED"

    # Additional specific error codes can be added here as needed


class APIError(Exception):
    """Base class for all API errors.

    This class is used to catch common API errors and return
    standardised JSON responses.
    """
    status_code: int
    message: str
    error_code: ErrorConstant
    details: JsonDict
    headers: dict[str, str]

    # Detail keys that are safe to expose to clients in production
    # (the standardized detail-stripping policy, see
    # `production_safe_details`): stable identifiers and remediation
    # metadata only — no internals, no tracebacks, no raw values.
    # Error classes may narrow or widen this set for their own details.
    production_safe_detail_keys: ClassVar[frozenset[str]] = frozenset({
        "oauth_error",           # RFC 6749/8628 protocol code (fixed enum)
        "provider",              # upstream provider string (e.g. "google")
        "integration",           # integration slug (e.g. "classroom")
        "user_id",               # campus user id (the school email uid)
        "client_id",             # OAuth client id
        "missing_scopes",        # scope URLs the grant lacks (re-consent UX)
        "requested_scopes",      # scope URLs the caller asked for
        "disallowed_scopes",     # scope URLs beyond an allowlist/cap
        "error_type",            # exception class name (from_exception)
        "errors",                # field-error entries (scrubbed to
                                 # field/code/message by _scrub_detail_value)
    })

    def __init__(
            self,
            message: str,
            error_code: str,
            headers: dict[str, str] | None = None,
            **details
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = ErrorConstant(error_code)
        self.details = details
        # Optional response headers (e.g. Retry-After on 429s); emitted
        # by the flask error handler when non-empty.
        self.headers = dict(headers) if headers else {}

    def to_dict(self) -> dict[str, Any]:
        """Convert the error to a dictionary.

        Returns a spec-compliant error envelope:
        {
            "error": {
                "code": "ERROR_CODE",
                "message": "Human-readable explanation",
                "details": {},
                "request_id": null
            }
        }

        Reference: campus/api/docs/api-error-spec.md
        """
        error_obj: dict[str, Any] = {
            "code": str(self.error_code),
            "message": self.message,
        }

        # Only include details if non-empty
        if self.details:
            error_obj["details"] = dict(self.details)

        # Add traceback in development mode for server errors.
        # os.getenv is used directly rather than campus.common.env to
        # keep the error taxonomy dependency-light.
        if 500 <= self.status_code < 600:
            import os
            if os.getenv("ENV", "development") == "development":
                import traceback
                if not self.details:
                    error_obj["details"] = {}
                error_obj["details"]["traceback"] = traceback.format_exc()

        # request_id will contain a correlation ID once request tracing is implemented
        error_obj["request_id"] = None

        return {"error": error_obj}


def production_safe_details(err) -> JsonDict | None:
    """Production-safe view of an error's details (standardized policy).

    Production error envelopes must not echo raise-site details wholesale
    (they may carry internals or PII), but stripping details outright also
    strips the remediation payloads clients key their UX on — e.g. a broker
    403's ``missing_scopes``, without which a "reconnect to grant scopes"
    prompt degrades to a scary generic failure (observed live 2026-12-01:
    campus-classroom students saw "deployment configuration problem" for a
    plain re-consent situation).

    The policy is declarative and centralized: every error class declares
    the detail keys that are safe to expose via its
    ``production_safe_detail_keys`` attribute (APIError defaults to the
    remediation-safe floor above); this function keeps only those keys.
    Everything else — internals, tracebacks, raw values — stays in the
    server log line. Errors pass through ``_scrub_detail_value`` so even
    kept keys cannot smuggle raw field values (PII) through nested dicts.

    Returns None when nothing survives, so callers can omit ``details``
    from the envelope entirely.
    """
    keys = getattr(err, "production_safe_detail_keys", frozenset())
    details = getattr(err, "details", None) or {}
    safe: JsonDict = {}
    # The RFC 6749 protocol code is a first-class member of OAuthError
    # (err.error); OAuthError.to_dict(envelope_format=True) injects it
    # into the envelope's details — so the policy seeds it from the
    # object when the class declares it safe, and raw ``oauth_error``
    # detail kwargs never override the canonical enum value.
    if "oauth_error" in keys and getattr(err, "error", None):
        safe["oauth_error"] = err.error
    for key, value in details.items():
        if key in keys and key != "oauth_error":
            safe[key] = _scrub_detail_value(key, value)
    return safe or None


def _scrub_detail_value(key: str, value: Any) -> Any:
    """Scrub a kept detail value against embedded raw data (PII).

    ``errors`` arrays (field validation entries) keep only their
    descriptive members — field, code, message — never raw submitted
    values: field errors are for the client to fix their own input, and
    the offending value is exactly the PII the policy excludes.
    """
    if key == "errors" and isinstance(value, list):
        return [
            {
                k: entry[k]
                for k in ("field", "code", "message")
                if k in entry
            }
            if isinstance(entry, dict)
            else entry
            for entry in value
        ]
    return value


class OAuthError(Exception):
    """Base class for all OAuth errors.

    This class is used to catch common OAuth errors and return
    standardised JSON responses.
    Follows RFC 6749 Section 5.2
    https://datatracker.ietf.org/doc/html/rfc6749#section-5.2
    """
    status_code: int = 400
    error: AuthResponseErrorType | TokenResponseErrorType
    error_description: str
    error_uri: str | None
    details: JsonDict

    # Strict allowlist (narrower than APIError's floor): OAuth error
    # details may carry caller-supplied extras (token-endpoint requests
    # are unauthenticated), so only the fixed protocol code survives
    # production stripping — the long-standing token-endpoint contract.
    production_safe_detail_keys: ClassVar[frozenset[str]] = frozenset({
        "oauth_error",
    })

    def __init__(
            self,
            error_description: str,
            error_uri: str | None = None,
            **details
    ) -> None:
        super().__init__(error_description)
        self.error_description = error_description
        self.error_uri = error_uri
        self.details = details

    def to_dict(self, envelope_format: bool = False) -> dict[str, Any]:
        """Convert the error to a dictionary.

        This function is used to convert the error to a dictionary
        for JSON serialisation.

        Args:
            envelope_format: If True, use Campus error envelope.
                           If False, use RFC 6749 format (default).

        Returns:
            RFC 6749 format by default, Campus envelope when requested.
        """
        if envelope_format:
            # Campus envelope for API consistency
            # Map OAuth errors to Campus error codes following auth-error-spec.md
            campus_code = _OAUTH_TO_CAMPUS_ERROR_CODES.get(
                self.error,
                f"AUTH_{self.error.upper()}"
            )
            return {
                "error": {
                    "code": campus_code,
                    "message": self.error_description,
                    "details": {
                        "oauth_error": self.error,
                        "oauth_error_description": self.error_description,
                        **self.details
                    },
                    "request_id": None
                }
            }
        # RFC 6749 format (default for OAuth compliance)
        err_obj = {
            "error": self.error,
            "error_description": self.error_description,
            "error_uri": self.error_uri,
            "details": self.details,
        }
        return err_obj
