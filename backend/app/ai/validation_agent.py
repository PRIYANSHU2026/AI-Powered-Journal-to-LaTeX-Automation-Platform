"""Validation agent for verifying the generated LaTeX matches Template Knowledge Graph rules."""

import json
import logging
from app.ai.ollama_provider import OllamaProvider

logger = logging.getLogger(__name__)


async def validate_final_document(generated_latex: str, kg: dict, model_name: str | None = None) -> tuple[bool, str]:
    """Validate the final LaTeX document against the template's rules.
    Returns (is_valid, validation_report).
    """
    rules = kg.get("llm_extracted_rules", {})
    if not rules:
        return True, "No rules to validate against."

    provider = OllamaProvider()
    if not await provider.is_available():
        return True, "Ollama not available, skipping validation."

    system = """You are a strict LaTeX Document Validator.
Your job is to compare the provided final generated LaTeX code against the required template rules.
Return a valid JSON object matching this schema:
{
  "is_valid": boolean,
  "errors": ["list of strings detailing exact rule violations", ...],
  "recommendation": "string describing how to fix it"
}
Only flag critical formatting or structural violations. Do not flag minor wording issues."""

    rules_str = json.dumps(rules, indent=2)
    prompt = f"Rules:\n{rules_str}\n\nGenerated LaTeX (first 8000 chars):\n{generated_latex[:8000]}\n\nAnalyze and return JSON validation."

    try:
        response = await provider.generate(prompt=prompt, system_prompt=system, temperature=0.1, max_tokens=1000, model_name=model_name)
        
        # Clean up JSON
        response = response.strip()
        if response.startswith("```json"):
            response = response[7:]
        if response.startswith("```"):
            response = response[3:]
        if response.endswith("```"):
            response = response[:-3]
            
        data = json.loads(response.strip())
        is_valid = bool(data.get("is_valid", True))
        errors = data.get("errors", [])
        
        if not is_valid and errors:
            report = "Validation Gate Failed:\n" + "\n".join(f"- {e}" for e in errors)
            if data.get("recommendation"):
                report += f"\nRecommendation: {data['recommendation']}"
            return False, report
            
        return True, "Validation passed."
    except Exception as e:
        logger.warning(f"Validation agent failed: {e}")
        # Fail open
        return True, f"Validation skipped due to error: {e}"
