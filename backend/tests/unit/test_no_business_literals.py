"""DATA-10: a pilot swaps data (config/rules.json), not code.

Fails if any module under app/domain/ contains a numeric literal other than
0, 1 or 100 (100 is allowed because it converts percentages). Business
amounts must come from RulesConfig or the loaded data files, never from a
literal in the engine code.

Currently app/domain/ does not exist yet (it is built in Phase 3), so this
test passes vacuously. It starts enforcing the rule the moment the first
domain module is added, and runs in every phase gate from here on.
"""

import ast
from pathlib import Path

ALLOWED_NUMBERS = {0, 1, 100}

DOMAIN_DIR = Path(__file__).resolve().parents[2] / "app" / "domain"


def _iter_domain_modules() -> list[Path]:
    if not DOMAIN_DIR.is_dir():
        return []
    return sorted(DOMAIN_DIR.rglob("*.py"))


def _find_business_literals(path: Path) -> list[tuple[int, object]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    violations: list[tuple[int, object]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
            if isinstance(node.value, bool):
                continue
            if node.value not in ALLOWED_NUMBERS:
                violations.append((node.lineno, node.value))
    return violations


def test_no_business_literals_in_domain() -> None:
    offenders: list[str] = []
    for module in _iter_domain_modules():
        rel = module.relative_to(DOMAIN_DIR.parents[1])
        for lineno, value in _find_business_literals(module):
            offenders.append(f"{rel}:{lineno}: literal {value!r}")

    assert not offenders, (
        "Business amounts must come from config/rules.json or loaded data, "
        "not hard-coded literals:\n" + "\n".join(offenders)
    )
