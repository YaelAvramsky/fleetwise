"""API-01: exports the current OpenAPI schema to ``docs/openapi.json`` so
``openapi-typescript`` (frontend/package.json's ``gen:api``) can generate TS
types from it. Pure introspection - does not run the lifespan, so it needs
neither the data files nor a database connection.

Usage: ``python -m app.export_openapi`` (run from ``backend/``, matching
every other command in this project).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.main import app

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_OUTPUT = _REPO_ROOT / "docs" / "openapi.json"


def main(output_path: Path = _DEFAULT_OUTPUT) -> None:
    schema = app.openapi()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    output_path.write_text(text, encoding="utf-8")
    print(f"Wrote {output_path}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else _DEFAULT_OUTPUT)
