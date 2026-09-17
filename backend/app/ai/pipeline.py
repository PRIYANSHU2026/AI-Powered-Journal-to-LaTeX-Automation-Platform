"""AI Pipeline orchestrator - coordinates document processing through all stages."""

import json
import logging

from app.ai.provider import LLMProvider
from app.ai.ollama_provider import OllamaProvider
from app.ai.openai_provider import OpenAIProvider
from app.ai.gemini_provider import GeminiProvider
from app.ai.prompts import (
    SYSTEM_PROMPT,
    SECTION_DETECTION_PROMPT,
    LATEX_GENERATION_PROMPT,
    CAPTION_GENERATION_PROMPT,
    BIBTEX_GENERATION_PROMPT,
    TABLE_CONVERSION_PROMPT,
    ACADEMIC_REWRITE_PROMPT,
)
from app.core import settings

logger = logging.getLogger(__name__)


def get_llm_provider() -> LLMProvider:
    """Get the configured LLM provider."""
    if settings.LLM_PROVIDER == "openai":
        return OpenAIProvider()
    elif settings.LLM_PROVIDER == "gemini":
        return GeminiProvider()
    else:
        return OllamaProvider()


class AIPipeline:
    """Orchestrates the full document-to-LaTeX conversion pipeline."""

    def __init__(self, provider: LLMProvider | None = None):
        self.provider = provider or get_llm_provider()

    async def detect_sections(self, text: str) -> dict:
        """Step 2: Detect paper sections from extracted text."""
        prompt = SECTION_DETECTION_PROMPT.format(text=text[:24000])  # Limit input size to fit 8K context
        response = await self.provider.generate(
            prompt=prompt,
            system_prompt=SYSTEM_PROMPT,
            temperature=0.2,
        )
        try:
            # Try to parse JSON from response
            json_start = response.find("{")
            json_end = response.rfind("}") + 1
            if json_start >= 0 and json_end > json_start:
                return json.loads(response[json_start:json_end])
        except json.JSONDecodeError:
            logger.warning("Failed to parse section detection JSON, returning raw text")

        # Fallback: return basic structure
        return {
            "title": "Untitled",
            "abstract": "",
            "keywords": [],
            "sections": [{"type": "other", "heading": "Content", "content": text}],
        }

    async def generate_latex_reasoning(
        self, sections_json: dict, template_type: str, template_config: dict, model_name: str | None = None
    ) -> str:
        """Enhanced generation pipeline for reasoning-capable models."""
        from app.models.document_ir import DocumentIR
        from app.services.layout_graph_builder import build_layout_graph
        from app.ai.reasoning_planner import ReasoningPlanner
        from app.ai.reasoning_verifier import ReasoningVerifier

        # 1. Reconstruct the full IR from the classified dict, so the planner
        # and verifier see the document's real figures/tables/equations/authors
        # instead of an empty stub (an empty IR makes the verifier's
        # completeness check vacuously pass no matter what the plan covers).
        ir = DocumentIR.from_classified_dict(sections_json)

        # 2. Reasoning Planner
        planner = ReasoningPlanner(self.provider)
        plan = await planner.generate_transformation_plan(ir, template_config, model_name or "")
        
        # 3. Verification Gate
        is_valid = ReasoningVerifier.verify_plan(ir, plan)
        if not is_valid:
            logger.warning("Reasoning verification failed. Falling back to deterministic template filler.")
            # Fallback to standard deterministic fill
            from app.services.template_filler import fill_template
            image_names = [f.get("storage_path", "").split("/")[-1] for f in sections_json.get("figures", [])]
            return fill_template(
                classified=sections_json,
                template_type=template_type,
                image_filenames=image_names
            )
            
        # 4. Generate the LaTeX using the mapping plan
        prompt = f"""
You are an expert LaTeX assembler.
Generate a complete, compilable LaTeX document for a `{template_type}` template.
Use this Transformation Plan mapping exactly:
{plan.model_dump_json(indent=2)}

Original Content to Insert:
{json.dumps(sections_json, indent=2)[:32000]}

Ensure figures use correct environments.
Return ONLY valid LaTeX code.
"""
        response = await self.provider.generate(
            prompt=prompt,
            system_prompt=SYSTEM_PROMPT,
            temperature=0.2,
            max_tokens=16000,
            model_name=model_name,
        )
        
        # Extract LaTeX code from response
        if "```latex" in response:
            start = response.find("```latex") + 8
            end = response.find("```", start)
            if end > start:
                generated = response[start:end].strip()
            else:
                generated = response
        elif "```tex" in response:
            start = response.find("```tex") + 6
            end = response.find("```", start)
            if end > start:
                generated = response[start:end].strip()
            else:
                generated = response
        elif "\\documentclass" in response:
            start = response.find("\\documentclass")
            generated = response[start:].strip()
        else:
            generated = response

        # 5. Content-fidelity safety net. Steps 2-3 only verify the PLAN is
        # internally consistent -- nothing checks that this freehand LLM
        # rewrite of the whole document (step 4) actually kept everything
        # the plan promised. A reasoning model asked to reproduce an entire
        # paper in one completion can still truncate or paraphrase: drop
        # sections, skip figures, omit the bibliography outright, or
        # shorten the abstract -- confirmed directly (extracted 50
        # references, generated 0; extracted 19 sections, generated 13).
        # Falling back here mirrors the existing verify_plan fallback above:
        # whatever happens LLM-side, the caller must never receive a
        # document that lost content relative to what was extracted.
        from app.services.content_fidelity import content_fidelity_errors
        fidelity_errors = content_fidelity_errors(sections_json, generated)
        if fidelity_errors:
            logger.warning(
                "Reasoning generation dropped content (%s); falling back to "
                "deterministic template filler.", fidelity_errors,
            )
            from app.services.template_filler import fill_template
            image_names = [f.get("storage_path", "").split("/")[-1] for f in sections_json.get("figures", [])]
            return fill_template(
                classified=sections_json,
                template_type=template_type,
                image_filenames=image_names,
            )

        return generated



    async def generate_latex(
        self, sections_json: dict, template_type: str, documentclass: str, model_name: str | None = None
    ) -> str:
        """Step 5: Generate complete LaTeX code from structured content."""
        # Truncate sections_json to prevent context overflow in local models
        sections_str = json.dumps(sections_json, indent=2)
        if len(sections_str) > 24000:
            sections_str = sections_str[:24000] + "\n...[CONTENT TRUNCATED]..."
            
        prompt = LATEX_GENERATION_PROMPT.format(
            sections_json=sections_str,
            template_type=template_type,
            documentclass=documentclass,
        )
        response = await self.provider.generate(
            prompt=prompt,
            system_prompt=SYSTEM_PROMPT,
            temperature=0.2,
            max_tokens=8192,
            model_name=model_name,
        )
        # Extract LaTeX code from response
        if "```latex" in response:
            start = response.find("```latex") + 8
            end = response.find("```", start)
            if end > start:
                return response[start:end].strip()
        elif "```tex" in response:
            start = response.find("```tex") + 6
            end = response.find("```", start)
            if end > start:
                return response[start:end].strip()
        elif "\\documentclass" in response:
            start = response.find("\\documentclass")
            return response[start:].strip()

        return response

    async def generate_latex_stream(self, sections_json: dict, template_type: str, documentclass: str, model_name: str | None = None):
        """Step 5: Generate complete LaTeX code from structured content using SSE streaming."""
        # Truncate sections_json to prevent context overflow in local models
        sections_str = json.dumps(sections_json, indent=2)
        if len(sections_str) > 24000:
            sections_str = sections_str[:24000] + "\n...[CONTENT TRUNCATED]..."
            
        prompt = LATEX_GENERATION_PROMPT.format(
            sections_json=sections_str,
            template_type=template_type,
            documentclass=documentclass,
        )
        
        if hasattr(self.provider, "generate_stream"):
            async for chunk in self.provider.generate_stream(
                prompt=prompt,
                system_prompt=SYSTEM_PROMPT,
                temperature=0.2,
                max_tokens=8192,
                model_name=model_name,
            ):
                yield chunk
        else:
            # Fallback for non-streaming providers
            result = await self.generate_latex(sections_json, template_type, documentclass, model_name)
            # Yield in smaller chunks to simulate streaming
            chunk_size = 20
            for i in range(0, len(result), chunk_size):
                yield result[i:i+chunk_size]

    async def generate_caption(
        self, image_path: str, section: str, title: str, context: str
    ) -> str:
        """Step 6: Generate figure caption using vision model or text context."""
        try:
            return await self.provider.generate_with_image(
                prompt=CAPTION_GENERATION_PROMPT.format(
                    section=section, title=title, context=context[:2000]
                ),
                image_path=image_path,
            )
        except Exception:
            # Fallback to text-only caption generation
            prompt = f"Generate a brief academic caption for a figure in the '{section}' section of a paper titled '{title}'."
            return await self.provider.generate(prompt=prompt, system_prompt=SYSTEM_PROMPT)

    async def generate_bibtex(self, reference_text: str, citation_style: str = "ieee") -> str:
        """Step 8: Generate BibTeX entry from reference text."""
        prompt = BIBTEX_GENERATION_PROMPT.format(
            reference_text=reference_text,
            citation_style=citation_style,
        )
        response = await self.provider.generate(
            prompt=prompt,
            system_prompt=SYSTEM_PROMPT,
            temperature=0.1,
        )
        # Extract BibTeX entry
        if "@" in response:
            start = response.find("@")
            return response[start:].strip()
        return response

    async def convert_table(self, table_data: str) -> str:
        """Step 7: Convert table data to LaTeX tabular code."""
        prompt = TABLE_CONVERSION_PROMPT.format(table_data=table_data)
        response = await self.provider.generate(
            prompt=prompt,
            system_prompt=SYSTEM_PROMPT,
            temperature=0.1,
        )
        if "\\begin{table}" in response:
            start = response.find("\\begin{table}")
            end = response.find("\\end{table}") + len("\\end{table}")
            if end > start:
                return response[start:end]
        return response

    async def rewrite_academic(self, text: str) -> str:
        """Rewrite text in academic style."""
        prompt = ACADEMIC_REWRITE_PROMPT.format(text=text)
        return await self.provider.generate(
            prompt=prompt,
            system_prompt=SYSTEM_PROMPT,
            temperature=0.3,
        )


# Singleton pipeline instance
pipeline = AIPipeline()
