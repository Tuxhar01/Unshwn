"""Reduce SDK exceptions to fixed codes before crossing the provider boundary."""

import json
import re

from pydantic import ValidationError

# SDK status and detail fields can contain arbitrary response text, including
# HTML from a proxy. Never copy a message, URL, body, header or unknown label.
_STATUSES = {
    "CANCELLED",
    "UNKNOWN",
    "INVALID_ARGUMENT",
    "DEADLINE_EXCEEDED",
    "NOT_FOUND",
    "ALREADY_EXISTS",
    "PERMISSION_DENIED",
    "RESOURCE_EXHAUSTED",
    "FAILED_PRECONDITION",
    "ABORTED",
    "OUT_OF_RANGE",
    "UNIMPLEMENTED",
    "INTERNAL",
    "UNAVAILABLE",
    "DATA_LOSS",
    "UNAUTHENTICATED",
}
_REASONS = {
    "API_KEY_INVALID",
    "API_KEY_EXPIRED",
    "API_KEY_SERVICE_BLOCKED",
    "API_KEY_IP_ADDRESS_BLOCKED",
    "API_KEY_HTTP_REFERRER_BLOCKED",
    "SERVICE_DISABLED",
    "BILLING_DISABLED",
    "CONSUMER_INVALID",
    "RATE_LIMIT_EXCEEDED",
    "QUOTA_EXCEEDED",
    "ACCESS_TOKEN_SCOPE_INSUFFICIENT",
}
_HTTP_CATEGORIES = {
    400: "invalid_request",
    401: "authentication",
    403: "permission_denied",
    404: "not_found",
    408: "provider_timeout",
    413: "request_too_large",
    429: "quota_exhausted",
    503: "provider_unavailable",
    504: "provider_timeout",
}
_SHORT_DEADLINE = re.compile(
    r"\bdeadline(?:\s+\d+(?:\.\d+)?\s*(?:ms|s|seconds?))?\s+is\s+too\s+short\b"
    r"|\b(?:minimum (?:allowed )?deadline is|deadline must be at least) "
    r"\d+(?:\.\d+)?\s*(?:ms|s|seconds?)\b",
    re.IGNORECASE,
)
_CODES = {
    "provider_timeout",
    "quota_exhausted",
    "live_disabled",
    "missing_configuration",
    "unapproved_fixture",
}
_INCOMPLETE = {
    "missing_candidates",
    "prompt_blocked",
    "incomplete_response",
    "max_tokens",
    "safety_blocked",
    "recitation_blocked",
    "content_blocked",
    "unexpected_model",
}
_TRANSIENT_HTTP = {408, 429, 500, 502, 503, 504}


def _status(value: object) -> int | None:
    return value if type(value) is int and 100 <= value <= 599 else None


def _known(value: object, choices: set[str]) -> str | None:
    return value if type(value) is str and value in choices else None


class ProviderError(Exception):
    """A stable application error and sanitized diagnostic fields only."""

    def __init__(self, code: str, reason: str = "provider_failed"):
        code = _known(code, _CODES) or "provider_failed"
        super().__init__(code)
        self.reason = (
            _known(
                reason,
                _INCOMPLETE
                | {"invalid_timeout", "transport_timeout", "image_limit", "body_limit"},
            )
            or "provider_failed"
        )
        self.category = "incomplete_response" if self.reason in _INCOMPLETE else code
        self.http_status: int | None = None
        self.exception_class: str | None = None
        self.provider_code: int | None = None
        self.provider_status: str | None = None
        self.provider_reason: str | None = None
        if type(reason) is str and re.fullmatch(r"http_[45][0-9]{2}", reason):
            self.http_status = int(reason[5:])
            self.reason = reason
            self.category = _HTTP_CATEGORIES.get(self.http_status, code)

    def allows_fallback(self) -> bool:
        """Fail closed on conflicting SDK details, including bad keys or arguments."""
        if (
            self.provider_status
            not in {
                None,
                "DEADLINE_EXCEEDED",
                "RESOURCE_EXHAUSTED",
                "INTERNAL",
                "UNAVAILABLE",
            }
            or self.provider_reason
            not in {None, "RATE_LIMIT_EXCEEDED", "QUOTA_EXCEEDED"}
            or self.provider_code not in _TRANSIENT_HTTP | {None}
        ):
            return False
        if self.http_status is not None:
            return self.http_status in _TRANSIENT_HTTP
        return self.category in {"provider_timeout", "quota_exhausted"} or (
            self.category == "transport_error"
            and self.exception_class
            in {"ConnectError", "ReadError", "WriteError", "RemoteProtocolError"}
        )

    @classmethod
    def from_sdk(cls, exc: Exception) -> "ProviderError":
        # Keep SDK imports out of offline command startup.
        import httpx2
        from google.genai import errors

        api = isinstance(exc, errors.APIError)
        status = _status(getattr(getattr(exc, "response", None), "status_code", None))
        code = _status(exc.code) if api else None
        status = status or code
        if status is not None:
            category = _HTTP_CATEGORIES.get(
                status, "server_error" if status >= 500 else "http_error"
            )
            if (
                status == 400
                and api
                and isinstance(exc.message, str)
                and _SHORT_DEADLINE.search(exc.message[:2048])
            ):
                category = "deadline_too_short"
            reason = f"http_{status}"
        elif isinstance(exc, (TimeoutError, httpx2.TimeoutException)):
            category, reason = "provider_timeout", "transport_timeout"
        elif api:
            category, reason = "provider_api_error", "api_error"
        elif isinstance(
            exc,
            (
                errors.UnknownApiResponseError,
                json.JSONDecodeError,
                httpx2.DecodingError,
            ),
        ):
            category, reason = "malformed_response", "sdk_decode_error"
        elif isinstance(exc, (httpx2.HTTPError, OSError)):
            category, reason = "transport_error", "transport_failure"
        elif isinstance(exc, ValidationError):
            category, reason = "sdk_validation", "sdk_validation_error"
        else:
            category, reason = "sdk_error", "sdk_failure"

        error = cls(category)
        error.reason = reason
        error.category = category
        error.http_status = status
        # Only report known base classes even for custom subclasses.
        classes = (
            errors.ClientError,
            errors.ServerError,
            errors.APIError,
            errors.UnknownApiResponseError,
            httpx2.HTTPStatusError,
            httpx2.ConnectTimeout,
            httpx2.ReadTimeout,
            httpx2.WriteTimeout,
            httpx2.PoolTimeout,
            httpx2.TimeoutException,
            httpx2.ConnectError,
            httpx2.ReadError,
            httpx2.WriteError,
            httpx2.RemoteProtocolError,
            httpx2.LocalProtocolError,
            httpx2.ProxyError,
            httpx2.DecodingError,
            httpx2.HTTPError,
            TimeoutError,
            OSError,
            json.JSONDecodeError,
            ValidationError,
            ValueError,
            TypeError,
            RuntimeError,
        )
        error.exception_class = next(
            (c.__name__ for c in classes if isinstance(exc, c)), None
        )
        if api:
            error.provider_status = _known(exc.status, _STATUSES)
            body = exc.details if isinstance(exc.details, dict) else {}
            body = body.get("error", body)
            body = body if isinstance(body, dict) else {}
            value = body.get("code")
            error.provider_code = (
                value if type(value) is int and 0 <= value <= 599 else code
            )
            details = body.get("details")
            if isinstance(details, list):
                for item in details:
                    if (
                        isinstance(item, dict)
                        and item.get("@type")
                        == "type.googleapis.com/google.rpc.ErrorInfo"
                    ):
                        error.provider_reason = _known(item.get("reason"), _REASONS)
                        break
        return error
