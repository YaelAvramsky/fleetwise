"""DATA-10: the system prompt takes the family track's age limit from the
rules file, so a pilot changing it does not leave the prompt (and the SEC-07
guard, which grounds the same config value) disagreeing."""

from __future__ import annotations

from app.agent.prompts import system_prompt_he
from app.config.rules_schema import RulesConfig


def test_prompt_names_the_configured_child_age_limit(rules_config: RulesConfig) -> None:
    prompt = system_prompt_he(rules_config)
    assert f"ילדים עד גיל {rules_config.familyTrack.childMaxAge} " in prompt
    assert "{child_max_age}" not in prompt

    pilot = rules_config.model_copy(
        update={"familyTrack": rules_config.familyTrack.model_copy(update={"childMaxAge": 21})}
    )
    assert "ילדים עד גיל 21 " in system_prompt_he(pilot)
