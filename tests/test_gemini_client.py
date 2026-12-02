"""Unit tests for Gemini model configuration and Gemini 4 thinking config."""

from __future__ import annotations

import sys
from enum import StrEnum
from types import ModuleType, SimpleNamespace
from typing import Any

from pydantic import BaseModel

from engine import gemini_client


class _FakeThinkingLevel(StrEnum):
    MINIMAL = "MINIMAL"
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class _FakeThinkingConfig:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs


class _StrictThinkingConfig:
    def __init__(self, **kwargs: Any) -> None:
        level = kwargs.get("thinking_level")
        if level == "XHIGH":
            raise ValueError("Unsupported enum value XHIGH")
        self.kwargs = kwargs


class _OutSchema(BaseModel):
    ok: bool


def test_default_model_is_gemini_4_hydrogen(monkeypatch: Any) -> None:
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_EXTRACT_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_ANALYSIS_MODEL", raising=False)

    assert gemini_client.get_default_gemini_model() == "gemini-4-hydrogen"
    assert gemini_client.get_extract_model() == "gemini-4-hydrogen"
    assert gemini_client.get_analysis_model() == "gemini-4-hydrogen"
    assert gemini_client._MODEL_MAP["hydrogen"] == "gemini-4-hydrogen"


def test_thinking_config_for_gemini_4_avoids_thinking_budget_and_minimal(monkeypatch: Any) -> None:
    monkeypatch.delenv("GEMINI_THINKING_LEVEL", raising=False)
    monkeypatch.delenv("GEMINI_THINKING_BUDGET", raising=False)
    fake_types = SimpleNamespace(ThinkingLevel=_FakeThinkingLevel, ThinkingConfig=_FakeThinkingConfig)

    cfg = gemini_client._build_thinking_config(
        fake_types, thinking_budget=0, model_name="gemini-4-hydrogen"
    )
    assert cfg is not None
    assert cfg.kwargs == {"thinking_level": _FakeThinkingLevel.LOW}

    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "minimal")
    cfg_min = gemini_client._build_thinking_config(
        fake_types, thinking_budget=0, model_name="gemini-4-hydrogen"
    )
    assert cfg_min is not None
    assert cfg_min.kwargs == {"thinking_level": _FakeThinkingLevel.LOW}

    monkeypatch.setenv("GEMINI_THINKING_LEVEL", "xhigh")
    cfg_xhigh = gemini_client._build_thinking_config(
        fake_types, thinking_budget=0, model_name="gemini-4-hydrogen"
    )
    assert cfg_xhigh is not None
    assert cfg_xhigh.kwargs == {"thinking_level": "XHIGH"}

    strict_types = SimpleNamespace(
        ThinkingLevel=_FakeThinkingLevel, ThinkingConfig=_StrictThinkingConfig
    )
    cfg_strict = gemini_client._build_thinking_config(
        strict_types, thinking_budget=0, model_name="gemini-4-hydrogen"
    )
    assert cfg_strict is not None
    assert cfg_strict.kwargs == {"thinking_level": _FakeThinkingLevel.HIGH}


def test_thinking_config_for_legacy_models_keeps_thinking_budget(monkeypatch: Any) -> None:
    monkeypatch.delenv("GEMINI_THINKING_LEVEL", raising=False)
    monkeypatch.delenv("GEMINI_THINKING_BUDGET", raising=False)
    fake_types = SimpleNamespace(ThinkingLevel=_FakeThinkingLevel, ThinkingConfig=_FakeThinkingConfig)

    cfg = gemini_client._build_thinking_config(
        fake_types, thinking_budget=0, model_name="gemini-3.1-flash-lite"
    )
    assert cfg is not None
    assert cfg.kwargs == {"thinking_budget": 0}


def test_generate_structured_json_uses_gemini_4_hydrogen(monkeypatch: Any) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.setenv("ENGINE_MODE", "live")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_THINKING_LEVEL", raising=False)
    monkeypatch.delenv("GEMINI_THINKING_BUDGET", raising=False)
    monkeypatch.setattr(gemini_client, "_GENAI_NEW", True)

    captured: dict[str, Any] = {}

    class _FakeModels:
        def generate_content(self, *, model: str, contents: str, config: dict[str, Any]) -> Any:
            captured["model"] = model
            captured["contents"] = contents
            captured["config"] = config
            return SimpleNamespace(text='{"ok": true}')

    class _FakeClient:
        def __init__(self, api_key: str) -> None:
            captured["api_key"] = api_key
            self.models = _FakeModels()

    fake_genai_pkg = ModuleType("google.genai")
    fake_genai_pkg.Client = _FakeClient  # type: ignore[attr-defined]
    fake_types_mod = ModuleType("google.genai.types")
    fake_types_mod.ThinkingLevel = _FakeThinkingLevel  # type: ignore[attr-defined]
    fake_types_mod.ThinkingConfig = _FakeThinkingConfig  # type: ignore[attr-defined]
    fake_genai_pkg.types = fake_types_mod  # type: ignore[attr-defined]

    fake_google_pkg = ModuleType("google")
    fake_google_pkg.genai = fake_genai_pkg  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "google", fake_google_pkg)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai_pkg)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types_mod)

    result = gemini_client.generate_structured_json(
        prompt="Evaluate candidate",
        response_schema=_OutSchema,
        thinking_budget=0,
    )

    assert result.ok is True
    assert captured["model"] == "gemini-4-hydrogen"
    assert captured["config"]["thinking_config"].kwargs == {
        "thinking_level": _FakeThinkingLevel.LOW
    }


def test_rewrite_llm_uses_gemini_4_hydrogen_and_thinking_level(monkeypatch: Any) -> None:
    from engine.rewrite import llm

    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_REWRITE_MODEL", raising=False)
    monkeypatch.delenv("GEMINI_THINKING_LEVEL", raising=False)
    monkeypatch.delenv("GEMINI_THINKING_BUDGET", raising=False)

    captured: dict[str, Any] = {}

    class _FakeAPIError(Exception):
        pass

    class _FakeGenConfig:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = kwargs

    class _FakeModels:
        def generate_content(self, *, model: str, contents: str, config: Any) -> Any:
            captured["model"] = model
            captured["contents"] = contents
            captured["config"] = config.kwargs
            return SimpleNamespace(
                text='{"ok": true}',
                candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name="STOP"))],
            )

    fake_client = SimpleNamespace(models=_FakeModels())
    monkeypatch.setattr(llm, "_get_client", lambda: fake_client)

    fake_genai_pkg = ModuleType("google.genai")
    fake_errors_mod = ModuleType("google.genai.errors")
    fake_errors_mod.APIError = _FakeAPIError  # type: ignore[attr-defined]
    fake_types_mod = ModuleType("google.genai.types")
    fake_types_mod.ThinkingLevel = _FakeThinkingLevel  # type: ignore[attr-defined]
    fake_types_mod.ThinkingConfig = _FakeThinkingConfig  # type: ignore[attr-defined]
    fake_types_mod.GenerateContentConfig = _FakeGenConfig  # type: ignore[attr-defined]
    fake_genai_pkg.errors = fake_errors_mod  # type: ignore[attr-defined]
    fake_genai_pkg.types = fake_types_mod  # type: ignore[attr-defined]

    fake_google_pkg = ModuleType("google")
    fake_google_pkg.genai = fake_genai_pkg  # type: ignore[attr-defined]

    monkeypatch.setitem(sys.modules, "google", fake_google_pkg)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai_pkg)
    monkeypatch.setitem(sys.modules, "google.genai.errors", fake_errors_mod)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types_mod)

    out = llm.call_structured(
        system="sys",
        user="usr",
        tool_name="t",
        tool_description="desc",
        tool_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
    )

    assert out == {"ok": True}
    assert captured["model"] == "gemini-4-hydrogen"
    assert captured["config"]["thinking_config"].kwargs == {
        "thinking_level": _FakeThinkingLevel.LOW
    }

