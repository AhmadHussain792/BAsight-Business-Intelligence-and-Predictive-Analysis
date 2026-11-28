# turns provider failures (quota used up, credits/billing finished, anything else)
# into one clean, user-facing error instead of leaking the provider's raw JSON to the UI
#
# Google's error JSON (google.genai.errors.APIError.details) looks like:
#   {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "...",
#              "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "BILLING_DISABLED"}]}}
# OpenAI's (openai.APIStatusError.body) looks like:
#   {"message": "...", "type": "insufficient_quota", "code": "insufficient_quota"}
import json
from typing import Any, Iterator

QUOTA_EXHAUSTED = "llm_quota_exhausted"
CREDITS_EXHAUSTED = "llm_credits_exhausted"
UNAVAILABLE = "llm_unavailable"

# checked first: billing/credit problems also often arrive as a 429, and
# OpenAI's "insufficient_quota" actually means the account has no credit left
_CREDIT_MARKERS = (
    "billing_disabled",
    "billing account",
    "billing to be enabled",
    "billing is not enabled",
    "billing has been disabled",
    "billing is disabled",
    "insufficient_quota",
    "credits are depleted",
    "credits depleted",
    "credit balance",
    "out of credits",
    "prepayment",
)

# deliberately not a bare "quota": ADC misconfiguration errors mention a
# "quota project" and must not be reported as the quota being used up
_QUOTA_MARKERS = (
    "resource_exhausted",
    "resource exhausted",
    "quota exceeded",
    "exceeded quota",
    "exceeded your current quota",
    "quota_exceeded",
    "quotafailure",
    "rate limit",
    "rate_limit",
    "ratelimit",
    "too many requests",
)

_MESSAGES = {
    QUOTA_EXHAUSTED: (
        429,
        "The AI assistant has reached its usage quota for now. Please wait a few minutes and try again. "
        "The dashboard still works in the meantime.",
    ),
    CREDITS_EXHAUSTED: (
        503,
        "The AI assistant is unavailable because the AI service credits for this app have run out. "
        "The dashboard still works; chat will be back once credits are topped up.",
    ),
    UNAVAILABLE: (
        503,
        "The AI assistant is temporarily unavailable. Please try again in a moment.",
    ),
}


class LLMServiceError(Exception):
    def __init__(self, error_code: str, status_code: int, message: str):
        super().__init__(message)
        self.error_code = error_code
        self.status_code = status_code
        self.message = message


def _iter_chain(exc: BaseException) -> Iterator[BaseException]:
    # SDK retry wrappers can hide the real APIError behind __cause__/__context__
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _error_text(exc: BaseException) -> str:
    # every field that might carry the provider's JSON or message, lower-cased into one haystack
    parts: list[str] = []
    for attr in ("details", "body", "status", "message", "code", "type"):
        value = getattr(exc, attr, None)
        if value is None:
            continue
        try:
            parts.append(value if isinstance(value, str) else json.dumps(value, default=str))
        except (TypeError, ValueError):
            parts.append(str(value))
    try:
        parts.append(str(exc))
    except Exception:  # a broken __str__ must not break error handling itself
        pass
    return " ".join(parts).lower()


def classify_llm_error(exc: BaseException) -> str:
    """Return QUOTA_EXHAUSTED, CREDITS_EXHAUSTED or UNAVAILABLE for a failed LLM call."""
    is_quota = False
    for e in _iter_chain(exc):
        text = _error_text(e)
        if any(marker in text for marker in _CREDIT_MARKERS):
            return CREDITS_EXHAUSTED
        # google.genai uses .code for the HTTP status, openai uses .status_code
        http_status = _int_or_none(getattr(e, "status_code", None)) or _int_or_none(getattr(e, "code", None))
        if http_status == 429 or any(marker in text for marker in _QUOTA_MARKERS):
            is_quota = True
    return QUOTA_EXHAUSTED if is_quota else UNAVAILABLE


def to_service_error(exc: BaseException) -> LLMServiceError:
    error_code = classify_llm_error(exc)
    status_code, message = _MESSAGES[error_code]
    return LLMServiceError(error_code=error_code, status_code=status_code, message=message)
