"""SEC-01: no secrets committed to the working tree.

Scans every text file in the repository, excluding .env, .venv, node_modules
and other generated/binary paths, for patterns that look like a live API key
or a private key. .env.example must only ever contain empty or placeholder
values.
"""

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

EXCLUDED_DIR_NAMES = {
    ".git",
    ".venv",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    "dist",
    "build",
    ".vite",
}
EXCLUDED_FILE_NAMES = {".env"}
EXCLUDED_SUFFIXES = {
    ".csv",
    ".xlsx",
    ".png",
    ".jpg",
    ".jpeg",
    ".ico",
    ".pdf",
    ".zip",
    ".db",
    ".sqlite",
    ".woff",
    ".woff2",
    ".ttf",
}

SECRET_PATTERNS = [
    re.compile(r"sk-ant-[A-Za-z0-9\-_]{10,}"),
    # [ \t]* (not \s*) so the match can't cross a newline onto the next line's value.
    re.compile(r"ANTHROPIC_API_KEY=[ \t]*\S{10,}"),
    re.compile(r"AIza[0-9A-Za-z\-_]{35}"),  # Google (Gemini) API key
    re.compile(r"gsk_[A-Za-z0-9]{20,}"),  # Groq
    re.compile(r"sk-or-[A-Za-z0-9\-_]{20,}"),  # OpenRouter
    re.compile(r"(GEMINI|GROQ|OPENROUTER|OPENAI_COMPATIBLE)_API_KEY=[ \t]*\S{10,}"),
    re.compile(r"REP_ACCESS_TOKEN=[ \t]*\S{10,}"),
    re.compile(r"-----BEGIN (RSA |EC |OPENSSH |DSA |)?PRIVATE KEY-----"),
]


def _iter_text_files() -> list[Path]:
    files: list[Path] = []
    for path in REPO_ROOT.rglob("*"):
        if not path.is_file():
            continue
        if path.name in EXCLUDED_FILE_NAMES:
            continue
        if path.suffix.lower() in EXCLUDED_SUFFIXES:
            continue
        if EXCLUDED_DIR_NAMES & set(path.relative_to(REPO_ROOT).parts):
            continue
        files.append(path)
    return files


def test_no_secrets_in_working_tree() -> None:
    offenders: list[str] = []
    for path in _iter_text_files():
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                offenders.append(f"{path.relative_to(REPO_ROOT)}: matches {pattern.pattern!r}")

    assert not offenders, "Possible committed secret(s):\n" + "\n".join(offenders)
