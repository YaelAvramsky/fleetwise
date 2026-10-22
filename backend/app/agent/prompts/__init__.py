from __future__ import annotations

from pathlib import Path

from app.config.rules_schema import RulesConfig

_SYSTEM_PROMPT_TEMPLATE_HE = (Path(__file__).parent / "system_he.md").read_text(encoding="utf-8")


def system_prompt_he(rules: RulesConfig) -> str:
    """The prompt names the family track's child age limit, so it is filled in
    from the rules file rather than written into the prompt (DATA-10)."""
    return _SYSTEM_PROMPT_TEMPLATE_HE.replace(
        "{child_max_age}", str(rules.familyTrack.childMaxAge)
    )


__all__ = ["system_prompt_he"]
