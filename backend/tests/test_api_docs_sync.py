"""API-01 / DEL-03: docs/API.md stays in sync with the implemented API.

docs/openapi.json is regenerated from the app and diff-checked by
scripts/check.ps1, but it declares no error responses, and nothing checked the
hand-written contract. This test fails when an endpoint is added or removed
without updating API.md, or when a route raises an error code API.md does not
document.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
API_DOC = REPO_ROOT / "docs" / "API.md"
OPENAPI = REPO_ROOT / "docs" / "openapi.json"
API_PACKAGE = REPO_ROOT / "backend" / "app" / "api"

_HTTP_METHODS = {"get", "post", "put", "patch", "delete"}
_DOC_ENDPOINT_HEADING = re.compile(r"^### `(GET|POST|PUT|PATCH|DELETE) (/[^`?]+)", re.MULTILINE)
_PATH_PARAM = re.compile(r"\{[^}]+\}")
_CODE = r"\"([A-Z][A-Z0-9_]+)\""
# The ways app/api names an error code: the status helpers in errors.py, a
# direct ApiError(status, code, ...), the envelope() calls of the exception
# handlers and middleware, and the (code, message) tuples of _HTTP_ERRORS.
_ERROR_CODE_PATTERNS = [
    re.compile(r"\b(?:not_found|conflict|unprocessable|bad_request|envelope)\(\s*" + _CODE),
    re.compile(r"\bApiError\(\s*\d+,\s*" + _CODE),
    re.compile(r"\(\s*" + _CODE + r",\s*(?:\"|[A-Z_]+_MESSAGE\b)"),
]


def _normalise(path: str) -> str:
    # API.md writes {id}; FastAPI names it {conversation_id} / {question_id}.
    return _PATH_PARAM.sub("{}", path.rstrip("/"))


def _openapi_endpoints() -> set[str]:
    spec = json.loads(OPENAPI.read_text(encoding="utf-8"))
    return {
        f"{method.upper()} {_normalise(path)}"
        for path, operations in spec["paths"].items()
        for method in operations
        if method in _HTTP_METHODS
    }


def _documented_endpoints() -> set[str]:
    doc = API_DOC.read_text(encoding="utf-8")
    return {f"{method} {_normalise(path)}" for method, path in _DOC_ENDPOINT_HEADING.findall(doc)}


def _raised_error_codes() -> set[str]:
    codes: set[str] = set()
    for source in API_PACKAGE.rglob("*.py"):
        text = source.read_text(encoding="utf-8")
        for pattern in _ERROR_CODE_PATTERNS:
            codes.update(pattern.findall(text))
    return codes


def test_every_openapi_endpoint_is_documented() -> None:
    missing = _openapi_endpoints() - _documented_endpoints()
    assert not missing, f"In docs/openapi.json, no section in docs/API.md: {sorted(missing)}"


def test_every_documented_endpoint_exists() -> None:
    stale = _documented_endpoints() - _openapi_endpoints()
    assert not stale, f"Documented in docs/API.md, not served by the API: {sorted(stale)}"


def test_error_code_scan_finds_the_known_codes() -> None:
    # Guards the scan itself: if the raising idiom changes, the regexes above
    # would find nothing and the next test would pass vacuously.
    codes = _raised_error_codes()
    for expected in (
        "CONVERSATION_NOT_FOUND",
        "CONVERSATION_BUSY",
        "UNAUTHORIZED",
        "VALIDATION_ERROR",
        "PAYLOAD_TOO_LARGE",
        "NOT_FOUND",
        "HTTP_ERROR",
        "INTERNAL_ERROR",
        "DATABASE_UNAVAILABLE",
    ):
        assert expected in codes


def test_every_raised_error_code_is_documented() -> None:
    doc = API_DOC.read_text(encoding="utf-8")
    undocumented = {code for code in _raised_error_codes() if f"`{code}`" not in doc}
    assert not undocumented, f"Raised by app/api, absent from docs/API.md: {sorted(undocumented)}"
