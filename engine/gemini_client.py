"""Gemini API client wrapper for Proofit matching engine and normalizers.

Provides structured JSON generation with Pydantic models via response_schema,
text embeddings via Google Gemini embeddings (768 dimensions), and text generation.
Supports google.genai and legacy google.generativeai SDKs with offline deterministic fallback
and dynamic model fallback when rate limits or quotas (429) are reached.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import logging
import os
from typing import Any, TypeVar

from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

logger = logging.getLogger(__name__)


# Type variable for Pydantic schema return
T = TypeVar("T", bound=BaseModel)

_GENAI_NEW = importlib.util.find_spec("google.genai") is not None
_GENAI_LEGACY = importlib.util.find_spec("google.generativeai") is not None

# Preferred fallback sequence when a model hits free-tier rate limits (e.g., 429 RESOURCE_EXHAUSTED)
FALLBACK_MODELS = [
    "gemini-3.1-flash-lite",
]

# Map legacy / rate-limited endpoint aliases and shorthand names to live models
_MODEL_MAP = {
    "hydrogen": "gemini-4-hydrogen",
    "gemini-4-hydrogen": "gemini-4-hydrogen",
    "gemini-3.6-flash": "gemini-3.1-flash-lite",
    "gemini-3.5-flash-lite": "gemini-3.1-flash-lite",
    "gemini-2.5-flash-lite": "gemini-3.1-flash-lite",
    "gemini-2.5-flash": "gemini-3.1-flash-lite",
    "gemini-2.5-pro": "gemini-3.1-flash-lite",
    "gemini-2.0-flash": "gemini-3.1-flash-lite",
    "gemini-1.5-pro": "gemini-3.1-flash-lite",
    "gemini-1.5-flash": "gemini-3.1-flash-lite",
}


def get_gemini_api_key() -> str | None:
    """Retrieve GEMINI_API_KEY from environment."""
    return os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")



def get_default_gemini_model() -> str:
    """Retrieve default preferred Gemini model name."""
    return os.getenv("GEMINI_MODEL", "gemini-4-hydrogen")


def get_extract_model() -> str:
    """Retrieve preferred model name for Ingest & Schema Normalization."""
    return os.getenv("GEMINI_EXTRACT_MODEL") or get_default_gemini_model()


def get_analysis_model() -> str:
    """Retrieve preferred model name for Fit Analysis & Bullet Rewriter."""
    return os.getenv("GEMINI_ANALYSIS_MODEL") or get_default_gemini_model()


def _is_gemini_4_model(model_name: str | None) -> bool:
    """Return True for Gemini 4 models (e.g. gemini-4-hydrogen), which use thinking_level."""
    if not model_name:
        return False
    normalized = model_name.strip().lower()
    return normalized.startswith("gemini-4") or normalized.startswith("models/gemini-4")


def _resolve_thinking_level(types_module: Any, level_name: str) -> Any:
    """Resolve ThinkingLevel enum value when present, else pass the string literal."""
    enum_cls = getattr(types_module, "ThinkingLevel", None)
    if enum_cls is not None and hasattr(enum_cls, level_name):
        return getattr(enum_cls, level_name)
    return level_name


def _build_thinking_config(
    types_module: Any,
    thinking_budget: int | None = None,
    model_name: str | None = None,
) -> Any | None:
    """Build ThinkingConfig respecting thinking_level or budget from env or argument.

    Supports:
    - GEMINI_THINKING_LEVEL=low|minimal|medium|high|xhigh
    - GEMINI_THINKING_BUDGET=<tokens>

    Gemini 4 models reject `thinking_budget` and `MINIMAL` with HTTP 400, so for
    those models `thinking_budget=0` and `MINIMAL` map to `LOW` and no
    `thinking_budget` is sent.
    """
    env_level = (os.getenv("GEMINI_THINKING_LEVEL") or "").strip().upper()
    env_budget = os.getenv("GEMINI_THINKING_BUDGET")

    eff_budget = thinking_budget
    if env_budget:
        with contextlib.suppress(ValueError):
            eff_budget = int(env_budget.strip())

    kwargs: dict[str, Any] = {}

    if _is_gemini_4_model(model_name):
        if env_level == "MINIMAL":
            target_level: str | None = "LOW"
        elif env_level in {"LOW", "MEDIUM", "HIGH", "XHIGH"}:
            target_level = env_level
        elif eff_budget == 0:
            target_level = "LOW"
        else:
            target_level = None

        if target_level:
            kwargs["thinking_level"] = _resolve_thinking_level(types_module, target_level)
    else:
        if env_level in {"MINIMAL", "LOW", "MEDIUM", "HIGH", "XHIGH"} and hasattr(
            types_module, "ThinkingLevel"
        ):
            resolved = getattr(types_module.ThinkingLevel, env_level, None)
            if resolved is not None:
                kwargs["thinking_level"] = resolved

        # If thinking_level was set, do not pass conflicting budget unless explicitly given
        if eff_budget is not None and eff_budget > 0:
            kwargs["thinking_budget"] = eff_budget
        elif eff_budget == 0 and "thinking_level" not in kwargs:
            kwargs["thinking_budget"] = 0

    if kwargs:
        try:
            return types_module.ThinkingConfig(**kwargs)
        except Exception:
            if kwargs.get("thinking_level") == "XHIGH" and hasattr(types_module, "ThinkingLevel"):
                kwargs["thinking_level"] = types_module.ThinkingLevel.HIGH
                return types_module.ThinkingConfig(**kwargs)
            raise
    return None


def generate_structured_json(  # noqa: UP047
    prompt: str,
    response_schema: type[T],
    model_name: str | None = None,
    temperature: float = 0.0,
    system_instruction: str | None = None,
    thinking_budget: int | None = None,
) -> T:
    """Generate structured JSON matching a Pydantic schema using Gemini API.

    Automatically retries with fallback models if the primary model hits rate limits or quota caps.
    Supports thinking_budget parameter (e.g. 0 to disable reasoning overhead during extraction).
    Falls back to RuntimeError if GEMINI_API_KEY is not configured or in offline mode.
    """
    api_key = get_gemini_api_key()

    if api_key and os.getenv("ENGINE_MODE") != "mock":
        preferred = model_name or get_default_gemini_model()

        # Build candidate list: start with preferred, then remaining fallbacks
        candidates: list[str] = [preferred]
        for fb in FALLBACK_MODELS:
            if fb not in candidates and fb != preferred:
                candidates.append(fb)

        for candidate in candidates:
            target_model = _MODEL_MAP.get(candidate, candidate)

            # 1. Prefer modern google.genai SDK
            if _GENAI_NEW:
                try:
                    from google import genai
                    from google.genai import types

                    client = genai.Client(api_key=api_key)
                    config: dict = {
                        "response_mime_type": "application/json",
                        "response_schema": response_schema,
                        "temperature": temperature,
                    }
                    if system_instruction:
                        config["system_instruction"] = system_instruction
                    thinking_cfg = _build_thinking_config(
                        types, thinking_budget, model_name=target_model
                    )
                    if thinking_cfg is not None:
                        config["thinking_config"] = thinking_cfg

                    response = client.models.generate_content(
                        model=target_model,
                        contents=prompt,
                        config=config,
                    )
                    if response and response.text:
                        return response_schema.model_validate_json(response.text)
                except Exception as err:
                    logger.warning("google.genai call for %s failed (%s). Trying fallback.", target_model, err)

            # 2. Fall back to google.generativeai if available
            if _GENAI_LEGACY:
                try:
                    import google.generativeai as genai  # noqa: F401

                    genai.configure(api_key=api_key)
                    model = genai.GenerativeModel(
                        model_name=target_model,
                        generation_config={
                            "response_mime_type": "application/json",
                            "response_schema": response_schema,
                            "temperature": temperature,
                        },
                        system_instruction=system_instruction,
                    )
                    response = model.generate_content(prompt)
                    if response and response.text:
                        return response_schema.model_validate_json(response.text)
                except Exception as err:
                    logger.warning("google.generativeai call for %s failed (%s). Trying fallback.", target_model, err)

    raise RuntimeError(
        f"Gemini API unavailable or invalid configuration for prompt: {prompt[:50]}... "
        "Provide GEMINI_API_KEY or use ENGINE_MODE=mock."
    )


def generate_gemini_text(
    prompt: str,
    json_mode: bool = False,
    model_name: str | None = None,
    temperature: float = 0.0,
    system_instruction: str | None = None,
    thinking_budget: int | None = None,
) -> str:
    """Generate text output using Gemini API with automatic model fallback."""
    api_key = get_gemini_api_key()

    if api_key and os.getenv("ENGINE_MODE") != "mock":
        preferred = model_name or get_default_gemini_model()

        candidates: list[str] = [preferred]
        for fb in FALLBACK_MODELS:
            if fb not in candidates and fb != preferred:
                candidates.append(fb)

        for candidate in candidates:
            target_model = _MODEL_MAP.get(candidate, candidate)

            if _GENAI_NEW:
                try:
                    from google import genai
                    from google.genai import types

                    client = genai.Client(api_key=api_key)
                    config: dict = {"temperature": temperature}
                    if json_mode:
                        config["response_mime_type"] = "application/json"
                    if system_instruction:
                        config["system_instruction"] = system_instruction
                    thinking_cfg = _build_thinking_config(
                        types, thinking_budget, model_name=target_model
                    )
                    if thinking_cfg is not None:
                        config["thinking_config"] = thinking_cfg

                    response = client.models.generate_content(
                        model=target_model,
                        contents=prompt,
                        config=config,
                    )
                    if response and response.text:
                        return response.text
                except Exception as err:
                    logger.warning("google.genai text call for %s failed (%s). Trying fallback.", target_model, err)

            if _GENAI_LEGACY:
                try:
                    import google.generativeai as genai  # noqa: F401

                    genai.configure(api_key=api_key)
                    gen_config: dict = {"temperature": temperature}
                    if json_mode:
                        gen_config["response_mime_type"] = "application/json"
                    model = genai.GenerativeModel(
                        model_name=target_model,
                        generation_config=gen_config,
                        system_instruction=system_instruction,
                    )
                    response = model.generate_content(prompt)
                    if response and response.text:
                        return response.text
                except Exception as err:
                    logger.warning("google.generativeai text call for %s failed (%s). Trying fallback.", target_model, err)

    raise RuntimeError(
        f"Gemini API unavailable or invalid configuration for prompt: {prompt[:50]}... "
        "Provide GEMINI_API_KEY or use ENGINE_MODE=mock."
    )



def get_embedding(
    text: str,
    model_name: str = "gemini-embedding-001",
) -> list[float]:
    """Generate text embedding vector using Gemini (768 dims)."""
    api_key = get_gemini_api_key()
    if api_key and os.getenv("ENGINE_MODE") != "mock":
        # 1. Prefer modern google.genai SDK
        if _GENAI_NEW:
            try:
                from google import genai

                client = genai.Client(api_key=api_key)
                target_model = "gemini-embedding-001" if "text-embedding" in model_name else model_name
                response = client.models.embed_content(
                    model=target_model,
                    contents=text,
                    config={"output_dimensionality": 768},
                )
                if response and response.embeddings and len(response.embeddings) > 0:
                    return list(response.embeddings[0].values)
            except Exception as err:
                logger.warning("google.genai embedding call failed (%s).", err)

        # 2. Fall back to legacy SDK
        if _GENAI_LEGACY:
            try:
                import google.generativeai as genai  # noqa: F401

                genai.configure(api_key=api_key)
                result = genai.embed_content(
                    model="models/gemini-embedding-001",
                    content=text,
                    output_dimensionality=768,
                )
                if isinstance(result, dict) and "embedding" in result:
                    return list(result["embedding"])
            except Exception as err:
                logger.warning("Gemini embedding call failed (%s).", err)

    # Deterministic fallback vector for offline testing (768 dimensions)
    seed_hash = hashlib.sha256(text.encode("utf-8")).digest()
    vector = []
    for i in range(768):
        byte_val = seed_hash[i % len(seed_hash)]
        val = (byte_val / 127.5) - 1.0
        vector.append(round(val, 6))
    return vector

