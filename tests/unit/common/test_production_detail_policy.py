"""Tests for the standardized production detail policy (campus-common#13).

Production error envelopes keep an error's declared
``production_safe_detail_keys`` (remediation floor: oauth_error,
provider/integration/user_id/client_id uids, scope-name lists,
error_type) and strip everything else. Before this policy the three
JSON handlers stripped details wholesale in production, which deleted
remediation payloads clients key their UX on — the live case was a
broker 403's ``missing_scopes`` never reaching campus-classroom, so a
re-consent situation rendered as "deployment configuration problem".

Covers:
- production_safe_details: floor keys survive, unknown keys stripped,
  empty result → None.
- handle_api_error in production: 403 with missing_scopes survives;
  internal junk does not.
- handle_token_error in production: only oauth_error survives (strict
  TokenError allowlist — unchanged contract).
- handle_authorization_error API path in production: oauth_error kept.
- ValidationError field entries keep field/code/message only.
- Development keeps details as raised (no policy application).
"""

import os
import unittest

from campus.common.errors import api_errors, auth_errors, handlers, token_errors
from campus.common.errors.base import production_safe_details


def _restore_env(original):
    if original is not None:
        os.environ["ENV"] = original
    elif "ENV" in os.environ:
        del os.environ["ENV"]


class TestProductionSafeDetails(unittest.TestCase):
    """The policy function itself: declared keys survive, junk does not."""

    def test_floor_keys_survive_unknown_keys_stripped(self):
        err = api_errors.ForbiddenError(
            "grant does not cover requested scopes",
            missing_scopes=["https://www.googleapis.com/auth/classroom.coursework.me"],
            provider="google",
            integration="classroom",
            user_id="student_2026@nyjc.edu.sg",
            internal_stack="pymongo://user:hunter2@db.internal",  # must strip
            sql_fragment="SELECT * FROM secrets",  # must strip
        )
        safe = production_safe_details(err)
        self.assertEqual(
            safe,
            {
                "missing_scopes": ["https://www.googleapis.com/auth/classroom.coursework.me"],
                "provider": "google",
                "integration": "classroom",
                "user_id": "student_2026@nyjc.edu.sg",
            },
        )

    def test_no_safe_keys_returns_none(self):
        err = api_errors.ForbiddenError(
            "denied", internal_stack="host.internal:27017"
        )
        self.assertIsNone(production_safe_details(err))

    def test_validation_errors_live_outside_details(self):
        """Field errors ride envelope ``error.errors`` (unstripped), and
        ValidationError's own details hold only raise-site extras."""
        from campus.common.errors.validation import ValidationError

        err = ValidationError(
            "bad input",
            errors=[{"field": "email", "code": "INVALID_FORMAT", "message": "bad"}],
            submitted_payload='{"secret": "1"}',
        )
        # details carry only the raise-site extras → nothing survives.
        self.assertIsNone(production_safe_details(err))
        # but the field errors are in the envelope OUTSIDE details, so
        # production stripping never touches them.
        envelope = err.to_dict()
        self.assertEqual(
            envelope["error"]["errors"],
            [{"field": "email", "code": "INVALID_FORMAT", "message": "bad"}],
        )
        # and in production the extras are stripped while the field
        # errors survive (they never live under details).
        original = os.environ.get("ENV")
        os.environ["ENV"] = "production"
        try:
            body, status = handlers.handle_api_error(err)
        finally:
            _restore_env(original)
        self.assertNotIn("submitted_payload", str(body))
        self.assertEqual(
            body["error"]["errors"],
            [{"field": "email", "code": "INVALID_FORMAT", "message": "bad"}],
        )

    def test_explicit_errors_detail_key_is_scrubbed_defensively(self):
        """A details ``errors`` entry stuffed with raw values keeps only
        field/code/message (PII defense, centralized in the policy)."""
        err = api_errors.ForbiddenError(
            "bad input",
            errors=[
                {"field": "email", "code": "INVALID_FORMAT", "message": "bad",
                 "value": "re-identification-attempt"},
            ],
        )
        safe = production_safe_details(err)
        self.assertEqual(
            safe,
            {"errors": [
                {"field": "email", "code": "INVALID_FORMAT", "message": "bad"},
            ]},
        )

    def test_token_error_strict_allowlist(self):
        """oauth_error is seeded from the object's protocol enum; extras
        and oauth_error_description are stripped."""
        err = token_errors.InvalidGrantError(
            "Unknown or expired session",
            session_hint="uid-campus_session-abc",  # extras must strip
        )
        safe = production_safe_details(err)
        self.assertEqual(safe, {"oauth_error": "invalid_grant"})

    def test_authorization_error_strict_allowlist(self):
        err = auth_errors.AccessDeniedError(
            "user denied the request",
            internal_state="pending-session-row",
        )
        safe = production_safe_details(err)
        self.assertEqual(safe, {"oauth_error": "access_denied"})


class TestHandlersApplyPolicy(unittest.TestCase):
    """The three JSON handlers apply the policy in production only."""

    def setUp(self):
        self.original_env = os.environ.get("ENV")

    def tearDown(self):
        _restore_env(self.original_env)

    def test_api_error_production_keeps_missing_scopes_strips_junk(self):
        os.environ["ENV"] = "production"
        err = api_errors.ForbiddenError(
            "The user's google.classroom grant does not cover the requested scopes",
            missing_scopes=["https://www.googleapis.com/auth/classroom.coursework.me"],
            provider="google",
            integration="classroom",
            user_id="student_2026@nyjc.edu.sg",
            internal_stack="mongodb://user:hunter2@db.internal",
        )
        body, status = handlers.handle_api_error(err)
        self.assertEqual(status, 403)
        self.assertEqual(body["error"]["code"], "FORBIDDEN")
        self.assertEqual(
            body["error"]["details"],
            {
                "missing_scopes": ["https://www.googleapis.com/auth/classroom.coursework.me"],
                "provider": "google",
                "integration": "classroom",
                "user_id": "student_2026@nyjc.edu.sg",
            },
        )
        self.assertNotIn("hunter2", str(body))

    def test_api_error_production_strips_details_entirely_when_unsafe(self):
        os.environ["ENV"] = "production"
        err = api_errors.ForbiddenError(
            "denied", internal_stack="host.internal:27017"
        )
        body, _ = handlers.handle_api_error(err)
        self.assertNotIn("details", body["error"])

    def test_api_error_development_keeps_details_as_raised(self):
        os.environ["ENV"] = "development"
        err = api_errors.ForbiddenError(
            "denied", internal_stack="host.internal:27017"
        )
        body, _ = handlers.handle_api_error(err)
        self.assertEqual(
            body["error"]["details"], {"internal_stack": "host.internal:27017"}
        )

    def test_token_error_production_keeps_only_oauth_error(self):
        os.environ["ENV"] = "production"
        err = token_errors.InvalidGrantError(
            "Unknown or expired session",
            session_hint="uid-campus_session-abc",
        )
        body, status = handlers.handle_token_error(err)
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "AUTH_INVALID_GRANT")
        self.assertEqual(
            body["error"]["details"], {"oauth_error": "invalid_grant"}
        )

    def test_authorization_error_api_path_keeps_oauth_error(self):
        os.environ["ENV"] = "production"
        err = auth_errors.AccessDeniedError(
            "user denied the request",
            internal_state="pending-session-row",
        )
        # handle_authorization_error reads the request (Accept header,
        # path) to pick the JSON vs OAuth-redirect response shape.
        import flask

        app = flask.Flask(__name__)
        with app.test_request_context(
            "/auth/v1/authorize",
            headers={"Accept": "application/json"},
        ):
            body, status = handlers.handle_authorization_error(err)
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "AUTH_ACCESS_DENIED")
        self.assertEqual(body["error"]["details"], {"oauth_error": "access_denied"})

    def test_upstream_grant_revoked_code_survives_production(self):
        """The broker's revocation code + uids must reach clients intact."""
        os.environ["ENV"] = "production"
        err = api_errors.ForbiddenError(
            "The user's google.classroom grant was revoked at the provider",
            error_code=api_errors.ErrorConstant.UPSTREAM_GRANT_REVOKED,
            provider="google",
            integration="classroom",
            user_id="student_2026@nyjc.edu.sg",
        )
        body, status = handlers.handle_api_error(err)
        self.assertEqual(status, 403)
        self.assertEqual(body["error"]["code"], "UPSTREAM_GRANT_REVOKED")
        self.assertEqual(
            body["error"]["details"],
            {
                "provider": "google",
                "integration": "classroom",
                "user_id": "student_2026@nyjc.edu.sg",
            },
        )


if __name__ == "__main__":
    unittest.main()
