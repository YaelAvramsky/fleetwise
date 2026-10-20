from __future__ import annotations

from pathlib import Path

SYSTEM_PROMPT_HE: str = (Path(__file__).parent / "system_he.md").read_text(encoding="utf-8")

__all__ = ["SYSTEM_PROMPT_HE"]
