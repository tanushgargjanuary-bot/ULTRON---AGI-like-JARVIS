"""Provider usage normalization without prompts, credentials or guessed units."""
from __future__ import annotations


def gemini_live_usage_vector(usage) -> dict | None:
    """Normalize final Gemini Live UsageMetadata into bounded raw token units.

    The provider-reported total is preserved as-is. Thoughts, tool-use and
    modality details remain separate so later pricing logic can apply the
    correct model-specific rules without double-counting or inventing values.
    """
    invalid_fields = 0

    def count(name: str) -> int:
        nonlocal invalid_fields
        try:
            return max(0, int(getattr(usage, name, 0) or 0))
        except (TypeError, ValueError, OverflowError):
            invalid_fields += 1
            return 0

    prompt = count("prompt_token_count")
    tool_prompt = count("tool_use_prompt_token_count")
    response = count("response_token_count")
    thoughts = count("thoughts_token_count")
    reported_total = count("total_token_count")
    cached = count("cached_content_token_count")
    units = {
        "prompt_tokens": prompt,
        "tool_use_prompt_tokens": tool_prompt,
        "response_tokens": response,
        "thoughts_tokens": thoughts,
        "reported_total_tokens": reported_total,
        "cached_content_tokens": cached,
    }

    def add_modality_units(prefix: str, details) -> tuple[int, bool]:
        nonlocal invalid_fields
        total = 0
        available = bool(details)
        for detail in details or []:
            try:
                value = max(0, int(getattr(detail, "token_count", 0) or 0))
            except (TypeError, ValueError, OverflowError):
                invalid_fields += 1
                continue
            total += value
            raw_modality = getattr(detail, "modality", "")
            modality = str(getattr(raw_modality, "value", raw_modality) or "").lower()
            if modality.isalnum():
                key = f"{prefix}_{modality}_tokens"
                units[key] = units.get(key, 0) + value
            else:
                invalid_fields += 1
        return total, available

    detailed_prompt, prompt_available = add_modality_units(
        "prompt", getattr(usage, "prompt_tokens_details", None)
    )
    _detailed_response, response_available = add_modality_units(
        "response", getattr(usage, "response_tokens_details", None)
    )
    _detailed_tool_prompt, tool_available = add_modality_units(
        "tool_prompt", getattr(usage, "tool_use_prompt_tokens_details", None)
    )
    units["prompt_breakdown_available"] = int(prompt_available)
    units["response_breakdown_available"] = int(response_available)
    units["tool_prompt_breakdown_available"] = int(tool_available)
    units["invalid_usage_fields"] = invalid_fields
    if prompt_available:
        units["unclassified_prompt_tokens"] = max(0, prompt - detailed_prompt)

    input_tokens = prompt + tool_prompt
    total_tokens = reported_total or input_tokens + response + thoughts
    if total_tokens <= 0:
        return None
    return {
        "requests": 1,
        "tokens": total_tokens,
        "input_tokens": input_tokens,
        # Gemini bills thinking tokens at the output rate; keep them in the raw
        # thoughts unit too, but include them in the billable output vector.
        "output_tokens": response + thoughts,
        "units": units,
    }
