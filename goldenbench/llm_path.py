"""Optional LLM path. STUBBED AND OFF.

Every shipped number in this repository comes from the deterministic
rule-based path in assistant.py. This module exists only to mark where an
LLM-backed extractor would plug in; it is never called by the assistant,
the scorers, or the eval while LLM_ENABLED is False.
"""

LLM_ENABLED = False


def llm_answer(*args, **kwargs):
    raise NotImplementedError(
        "LLM path is disabled. goldenbench ships deterministic-path numbers only."
    )
