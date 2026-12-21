"""Fails when the prompt or the tool schema change without a new ``PROMPT_VERSION``."""

import hashlib
import json

from app.ingest.bedrock import tool_config
from app.ingest.prompt import PROMPT_VERSION, SYSTEM_PROMPT, user_prompt

# Update both together: bump PROMPT_VERSION in app/ingest/prompt.py and paste the new hash.
EXPECTED = (2, "d2497a027ffea081")


def _fingerprint() -> str:
    material = json.dumps(
        {
            "system": SYSTEM_PROMPT,
            "user": user_prompt(text="TEXT", image_count=2),
            "tool": tool_config(),
        },
        sort_keys=True,
    )
    return hashlib.sha256(material.encode()).hexdigest()[:16]


def test_prompt_version_was_bumped_with_the_prompt() -> None:
    assert (PROMPT_VERSION, _fingerprint()) == EXPECTED, (
        "The system prompt, the user prompt or the tool schema changed: bump PROMPT_VERSION in "
        f"app/ingest/prompt.py and set EXPECTED to ({PROMPT_VERSION + 1}, {_fingerprint()!r})"
    )
