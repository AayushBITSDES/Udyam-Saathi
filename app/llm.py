"""Which model runs the conversation: OpenAI, or an open-weight model (GLM, DeepSeek, Sarvam 105B) on
Sarvam Token Factory. Both speak the stateless Responses API with flat function tools, so the turn loop
in agent.py is the same for each; only the endpoint, key, model and a few limits differ."""

import os
from dataclasses import dataclass

SARVAM_BASE_URL = "https://api.sarvam.ai/v2"
OPENAI_MODEL = "gpt-6-luna"
SARVAM_MODEL = "glm5.3-flash"
# Token Factory has no default cap on output, and reasoning tokens count against it.
SARVAM_MAX_OUTPUT_TOKENS = 4096


@dataclass(frozen=True)
class LLMConfig:
    provider: str  # "openai", "sarvam", or "" when no key is set
    api_key: str
    base_url: str | None
    model: str
    reasoning: str
    max_output_tokens: int | None

    @property
    def ready(self) -> bool:
        return bool(self.provider)


def env(*names: str) -> str:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def pick_provider(openai_key: str, sarvam_key: str) -> str:
    """LLM_PROVIDER=openai|sarvam, or auto: OpenAI when its key is set, else Token Factory on the Sarvam key."""
    asked = env("LLM_PROVIDER").lower() or "auto"
    if asked == "openai":
        return "openai" if openai_key else ""
    if asked == "sarvam":
        return "sarvam" if sarvam_key else ""
    return "openai" if openai_key else "sarvam" if sarvam_key else ""


def reasoning_for(provider: str, model: str, effort: str) -> str:
    """Token Factory accepts fewer effort levels than OpenAI: GLM takes low or high, DeepSeek also none and max."""
    if provider != "sarvam":
        return effort
    if model.startswith("glm"):
        return "high" if effort in ("high", "xhigh", "max") else "low"
    if effort in ("low", "high", "max", "none"):
        return effort
    return "high" if effort in ("medium", "xhigh") else "low"


def llm_config() -> LLMConfig:
    openai_key, sarvam_key = env("OPENAI_API_KEY"), env("SARVAM_API_KEY")
    provider = pick_provider(openai_key, sarvam_key)
    sarvam = provider == "sarvam"
    model = env("LLM_MODEL") or (SARVAM_MODEL if sarvam else env("OPENAI_MODEL") or OPENAI_MODEL)
    effort = env("LLM_REASONING", "OPENAI_REASONING") or "low"
    try:
        limit = int(env("LLM_MAX_OUTPUT_TOKENS")) or None
    except ValueError:
        limit = None
    return LLMConfig(
        provider=provider,
        api_key=sarvam_key if sarvam else openai_key if provider else "",
        base_url=env("LLM_BASE_URL") or (SARVAM_BASE_URL if sarvam else None),
        model=model,
        reasoning=reasoning_for(provider, model, effort),
        max_output_tokens=limit or (SARVAM_MAX_OUTPUT_TOKENS if sarvam else None),
    )
