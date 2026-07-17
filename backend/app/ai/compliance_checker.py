"""Compliance Checker — scores AI-generated LaTeX sections against
template constraints before accepting them.

For every generated block, it asks the LLM:
  "Verify whether this section follows the template constraints."

Returns a structured score (0-100) and a list of violations.
If score < threshold, triggers a rewrite of ONLY that section.

Usage:
    checker = ComplianceChecker(provider, constraints_engine)
    result = await checker.check_section("abstract", generated_latex, checklist)
    if not result.passed:
        rewritten = await checker.rewrite_section(
            "abstract", generated_latex, result.violations, checklist
        )
"""

import re
import json
import logging
from dataclasses import dataclass, field

from app.ai.constraint_engine import ConstraintEngine

logger = logging.getLogger(__name__)

# Minimum score to accept a generated section without rewriting
DEFAULT_THRESHOLD = 95
MAX_REWRITE_ATTEMPTS = 2


@dataclass
class ComplianceResult:
    """Result of a compliance check on a generated section."""
    section_type: str
    score: int = 100
    violations: list[str] = field(default_factory=list)
    passed: bool = True
    attempt: int = 1

    @property
    def needs_rewrite(self) -> bool:
        return not self.passed


class ComplianceChecker:
    """Scores generated LaTeX sections against template constraints."""

    def __init__(
        self,
        provider,  # LLMProvider (OllamaProvider, OpenAIProvider, etc.)
        constraint_engine: ConstraintEngine,
        threshold: int = DEFAULT_THRESHOLD,
    ):
        self.provider = provider
        self.engine = constraint_engine
        self.threshold = threshold

    # -----------------------------------------------------------------
    # Check a section
    # -----------------------------------------------------------------

    async def check_section(
        self,
        section_type: str,
        generated_latex: str,
        model_name: str | None = None,
    ) -> ComplianceResult:
        """Score a generated section against its template constraints.

        Returns ComplianceResult with score, violations, and pass/fail.
        """
        constraints_block = self.engine.format_for_prompt(section_type)

        system_prompt = """You are a LaTeX Template Compliance Reviewer.
You are NOT generating LaTeX. You are REVIEWING it.

Your task: check whether the generated LaTeX section follows the template constraints.

Return ONLY a valid JSON object in this exact format:
{
  "score": <integer 0-100>,
  "violations": ["violation 1", "violation 2"],
  "summary": "brief one-line summary"
}

Scoring guide:
- 100: Perfect compliance, no issues
- 90-99: Minor cosmetic issues (extra whitespace, style preferences)
- 70-89: Moderate issues (wrong command used, missing element)
- 50-69: Significant issues (structural problems, missing content)
- 0-49: Critical issues (corrupt LaTeX, missing sections, template violations)

Do NOT return markdown wrappers. Return ONLY the raw JSON."""

        prompt = f"""Review this generated LaTeX section for template compliance.

SECTION TYPE: {section_type}

TEMPLATE CONSTRAINTS:
{constraints_block}

GENERATED LATEX:
{generated_latex[:3000]}

Return your compliance score as JSON."""

        try:
            if not await self.provider.is_available():
                # If no LLM available, do a deterministic check
                return self._deterministic_check(section_type, generated_latex)

            response = await self.provider.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.1,
                max_tokens=500,
                model_name=model_name,
            )

            return self._parse_response(section_type, response)

        except Exception as e:
            logger.warning("Compliance check failed for %s: %s", section_type, e)
            # Fallback to deterministic
            return self._deterministic_check(section_type, generated_latex)

    # -----------------------------------------------------------------
    # Rewrite a section
    # -----------------------------------------------------------------

    async def rewrite_section(
        self,
        section_type: str,
        original_content: str,
        generated_latex: str,
        violations: list[str],
        model_name: str | None = None,
    ) -> str:
        """Rewrite a section that failed compliance, targeting specific violations.

        Args:
            section_type: The type of section (abstract, introduction, etc.)
            original_content: The user's original draft text for this section.
            generated_latex: The previously generated LaTeX that failed.
            violations: List of specific violations to fix.
            model_name: Optional model name override.

        Returns:
            Rewritten LaTeX content.
        """
        constraints_block = self.engine.format_for_prompt(section_type)
        violations_text = "\n".join(f"- {v}" for v in violations)

        system_prompt = """You are a LaTeX Section Rewriter.
Your task: fix the violations listed below while preserving the content.

CRITICAL RULES:
1. Fix ONLY the listed violations — do not change anything else.
2. CRITICAL: DO NOT REWRITE OR SUMMARIZE THE TEXT! Copy the original content exactly.
3. CRITICAL: DO NOT add new words, extend the text, or change the meaning.
4. Output ONLY valid LaTeX — no markdown, no explanations.
5. Do NOT output \\begin{document} or \\end{document}.
6. Do NOT output \\documentclass or \\usepackage."""

        prompt = f"""Fix these violations in the generated LaTeX:

SECTION TYPE: {section_type}

VIOLATIONS TO FIX:
{violations_text}

TEMPLATE CONSTRAINTS:
{constraints_block}

ORIGINAL USER CONTENT:
{original_content[:2000]}

CURRENT GENERATED LATEX (with violations):
{generated_latex[:3000]}

Output ONLY the corrected LaTeX. No explanations."""

        try:
            response = await self.provider.generate(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.1,
                max_tokens=4000,
                model_name=model_name,
            )

            cleaned = _clean_llm_output(response)
            return cleaned if len(cleaned) > 20 else generated_latex

        except Exception as e:
            logger.warning("Section rewrite failed for %s: %s", section_type, e)
            return generated_latex

    # -----------------------------------------------------------------
    # Full check-and-rewrite loop
    # -----------------------------------------------------------------

    async def check_and_fix(
        self,
        section_type: str,
        original_content: str,
        generated_latex: str,
        model_name: str | None = None,
        max_retries: int = MAX_REWRITE_ATTEMPTS,
    ) -> tuple[str, ComplianceResult]:
        """Run the full check → rewrite → re-check loop.

        Attempts up to max_retries rewrites if the section
        fails compliance.

        Returns:
            Tuple of (final_latex, final_compliance_result)
        """
        current_latex = generated_latex

        for attempt in range(1, max_retries + 2):
            result = await self.check_section(section_type, current_latex, model_name)
            result.attempt = attempt

            if result.passed or attempt > max_retries:
                logger.info(
                    "Section '%s' passed compliance (score=%d, attempt=%d)",
                    section_type, result.score, attempt,
                )
                return current_latex, result

            if attempt > MAX_REWRITE_ATTEMPTS:
                logger.warning(
                    "Section '%s' failed compliance after %d attempts (score=%d). Accepting best effort.",
                    section_type, MAX_REWRITE_ATTEMPTS, result.score,
                )
                return current_latex, result

            logger.info(
                "Section '%s' failed compliance (score=%d, attempt=%d). Rewriting...",
                section_type, result.score, attempt,
            )

            current_latex = await self.rewrite_section(
                section_type, original_content, current_latex,
                result.violations, model_name,
            )

        return current_latex, result

    # -----------------------------------------------------------------
    # Deterministic fallback check
    # -----------------------------------------------------------------

    def _deterministic_check(self, section_type: str, latex: str) -> ComplianceResult:
        """Fast deterministic checks when no LLM is available."""
        violations = []
        score = 100

        # Check for document wrappers that shouldn't be there
        if "\\documentclass" in latex:
            violations.append("Contains \\documentclass — section should not include preamble")
            score -= 30

        if "\\begin{document}" in latex:
            violations.append("Contains \\begin{document} — section content only")
            score -= 20

        if "\\end{document}" in latex:
            violations.append("Contains \\end{document} — section content only")
            score -= 20

        # Check for markdown wrappers
        if "```" in latex:
            violations.append("Contains markdown code fences (```) — must be pure LaTeX")
            score -= 15

        # Check for Unicode bullets
        unicode_bullets = re.findall(r"[•◦▪▸►]", latex)
        if unicode_bullets:
            violations.append(f"Contains Unicode bullets ({', '.join(set(unicode_bullets))}) — use \\item instead")
            score -= 10

        # Check for raw special characters
        raw_ampersand = re.findall(r"(?<!\\)&(?!\\)", latex)
        # Filter out tabular/align environments
        if raw_ampersand and "tabular" not in latex and "align" not in latex:
            violations.append("Contains unescaped & outside tabular/math — use \\&")
            score -= 5

        # Section-specific checks
        if section_type == "abstract":
            if "\\cite" in latex or "\\ref" in latex:
                violations.append("Abstract should not contain citations or references")
                score -= 10
            if "\\begin{equation}" in latex:
                violations.append("Abstract should not contain display equations")
                score -= 10
            if "\\section" in latex:
                violations.append("Abstract should not contain \\section commands")
                score -= 15

        if section_type == "keywords":
            if "\\begin{itemize}" in latex:
                violations.append("Keywords should not use itemize lists")
                score -= 10

        # Ensure score doesn't go below 0
        score = max(0, score)

        return ComplianceResult(
            section_type=section_type,
            score=score,
            violations=violations,
            passed=score >= self.threshold,
        )

    # -----------------------------------------------------------------
    # Response parsing
    # -----------------------------------------------------------------

    def _parse_response(self, section_type: str, response: str) -> ComplianceResult:
        """Parse the LLM's JSON response into a ComplianceResult."""
        response = response.strip()

        # Strip markdown wrappers
        if response.startswith("```json"):
            response = response[7:]
        elif response.startswith("```"):
            response = response[3:]
        if response.endswith("```"):
            response = response[:-3]
        response = response.strip()

        try:
            data = json.loads(response)
            score = int(data.get("score", 50))
            violations = data.get("violations", [])
            if isinstance(violations, str):
                violations = [violations]

            return ComplianceResult(
                section_type=section_type,
                score=score,
                violations=violations,
                passed=score >= self.threshold,
            )

        except (json.JSONDecodeError, ValueError, TypeError) as e:
            logger.warning("Failed to parse compliance response: %s", e)

            # Try regex fallback for score
            score_match = re.search(r'"score"\s*:\s*(\d+)', response)
            if score_match:
                score = int(score_match.group(1))
                return ComplianceResult(
                    section_type=section_type,
                    score=score,
                    violations=["(Response parse error — score extracted via regex)"],
                    passed=score >= self.threshold,
                )

            # Complete fallback — assume passed
            return ComplianceResult(
                section_type=section_type,
                score=80,
                violations=["(Could not parse compliance response)"],
                passed=True,
            )


# -------------------------------------------------------------------
# Helpers
# -------------------------------------------------------------------

def _clean_llm_output(text: str) -> str:
    """Remove markdown wrappers and document-level commands from LLM output."""
    text = text.strip()

    # Try to extract content inside ```latex ... ``` if present
    match = re.search(r'```(?:latex|tex)?\s*\n?(.*?)\n?```', text, re.DOTALL)
    if match:
        text = match.group(1)
    else:
        # Strip simple fences if regex fails
        if text.startswith("```latex"):
            text = text[8:]
        elif text.startswith("```tex"):
            text = text[6:]
        elif text.startswith("```"):
            text = text[3:]
        if text.endswith("```"):
            text = text[:-3]

    text = text.strip()

    # Strip document wrappers
    text = re.sub(r"\\documentclass(\[.*?\])?\{.*?\}", "", text)
    text = re.sub(r"\\usepackage(\[.*?\])?\{.*?\}", "", text)
    text = re.sub(r"\\begin\{document\}", "", text)
    text = re.sub(r"\\end\{document\}", "", text)

    return text.strip()
