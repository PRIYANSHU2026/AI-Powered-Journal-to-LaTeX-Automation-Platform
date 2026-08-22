"""Model Capability Router - Detects and profiles LLM capabilities."""

import json
import logging
from enum import Enum
from pathlib import Path
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class PipelineMode(str, Enum):
    LIGHTWEIGHT = "LIGHTWEIGHT"
    REASONING = "REASONING"


class ModelCapabilityProfile(BaseModel):
    model_name: str
    parameter_size: str = "unknown"
    reasoning_capable: bool = False
    vision_capable: bool = False
    long_context: bool = False
    code_capable: bool = False
    structured_output: bool = True
    recommended_pipeline: PipelineMode = PipelineMode.LIGHTWEIGHT

    model_config = {"protected_namespaces": ()}


class ModelCapabilityRouter:
    """Detects capabilities of LLMs and routes them to the appropriate pipeline."""

    def __init__(self):
        # We can define a hardcoded override or registry here.
        self._manual_overrides: dict[str, ModelCapabilityProfile] = {
            "llama3.2:1b": ModelCapabilityProfile(
                model_name="llama3.2:1b",
                parameter_size="1b",
                reasoning_capable=False,
                recommended_pipeline=PipelineMode.LIGHTWEIGHT,
            ),
            "llama3.2:3b": ModelCapabilityProfile(
                model_name="llama3.2:3b",
                parameter_size="3b",
                reasoning_capable=False,
                recommended_pipeline=PipelineMode.LIGHTWEIGHT,
            ),
            "deepseek-r1": ModelCapabilityProfile(
                model_name="deepseek-r1",
                parameter_size="unknown",
                reasoning_capable=True,
                long_context=True,
                recommended_pipeline=PipelineMode.REASONING,
            ),
        }

    def detect_profile(self, model_name: str) -> ModelCapabilityProfile:
        """Dynamically build a capability profile for the given model name."""
        model_name_lower = model_name.lower()

        # Check manual overrides first
        for key, profile in self._manual_overrides.items():
            if key in model_name_lower:
                return profile

        # Dynamic detection
        profile = ModelCapabilityProfile(model_name=model_name)
        
        # Detect reasoning
        if any(term in model_name_lower for term in ["r1", "reasoning", "qwen-qwq", "o1", "deepseek"]):
            profile.reasoning_capable = True
            profile.long_context = True
            profile.recommended_pipeline = PipelineMode.REASONING

        # Detect vision
        if any(term in model_name_lower for term in ["vision", "llava", "pixtral"]):
            profile.vision_capable = True

        # Detect size for context limits
        if any(term in model_name_lower for term in ["70b", "32b", "72b"]):
            profile.long_context = True

        return profile

    def get_pipeline_mode(self, model_name: str | None) -> PipelineMode:
        """Return the pipeline mode for the provided model."""
        if not model_name:
            # Default fallback
            return PipelineMode.LIGHTWEIGHT
        
        profile = self.detect_profile(model_name)
        return profile.recommended_pipeline


# Singleton router instance
model_router = ModelCapabilityRouter()
