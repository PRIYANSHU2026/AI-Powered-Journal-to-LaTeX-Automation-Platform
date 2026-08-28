"""Reasoning Planner - Generates a Document Transformation Plan using an LLM."""

import json
import logging
from app.ai.provider import LLMProvider
from app.models.document_ir import DocumentIR, TransformationPlan, ElementMapping

logger = logging.getLogger(__name__)


class ReasoningPlanner:
    """Uses a reasoning-capable model to map source DocumentIR to template structures."""

    def __init__(self, provider: LLMProvider):
        self.provider = provider

    async def generate_transformation_plan(
        self, ir: DocumentIR, template_config: dict, model_name: str
    ) -> TransformationPlan:
        """
        Takes the Layout Relationship Graph (DocumentIR) and Template Knowledge Graph (config).
        Prompts the reasoning model to return a mapping plan.
        """
        # Create a condensed textual representation of the IR graph for the LLM
        ir_summary = self._summarize_ir_for_llm(ir)
        template_summary = json.dumps(template_config, indent=2)

        prompt = f"""
You are an expert Document Layout and Template Mapping AI.
Your task is to map source document elements into a target LaTeX template structure.
You MUST preserve all elements (figures, tables, equations, authors, sections).

SOURCE DOCUMENT (Layout Relationship Graph):
{ir_summary}

TARGET TEMPLATE (Knowledge Graph):
{template_summary}

Create a JSON Document Transformation Plan.
The JSON must have a "mappings" list containing elements like:
{{
  "source_element": "figure_001",
  "source_section": "introduction",
  "target_environment": "figure",
  "placement_strategy": "htbp",
  "caption_source": "caption_001",
  "asset": "figure_001.png"
}}

Output ONLY valid JSON.
"""
        response = await self.provider.generate(
            prompt=prompt,
            system_prompt="You are a strict JSON-generating reasoning model. Output ONLY JSON.",
            temperature=0.2,
            max_tokens=8192,
            model_name=model_name,
        )

        try:
            start = response.find("{")
            end = response.rfind("}") + 1
            if start >= 0 and end > start:
                json_str = response[start:end]
                data = json.loads(json_str)
                plan = TransformationPlan(mappings=[ElementMapping(**m) for m in data.get("mappings", [])])
                return plan
        except Exception as e:
            logger.error(f"Failed to parse transformation plan from model: {e}")
            
        # Fallback empty plan
        return TransformationPlan()

    def _summarize_ir_for_llm(self, ir: DocumentIR) -> str:
        """Create a compact graph summary for the LLM prompt — a structural
        blueprint of the whole document (section hierarchy + category first,
        then the flat reading-order element list) so a high-capability
        reasoning model can plan an accurate, structure-preserving mapping
        instead of only seeing sections as an undifferentiated flat list.
        """
        summary = []
        summary.append(f"Title: {ir.title}")
        summary.append(f"Total Authors: {len(ir.authors)}")
        summary.append(f"Total Figures: {len(ir.figures)}")
        summary.append(f"Total Tables: {len(ir.tables)}")
        summary.append(f"Total Equations: {len(ir.equations)}")

        if ir.sections:
            summary.append(
                "\nDOCUMENT BLUEPRINT (section hierarchy, in reading order — "
                "indentation is the nesting level. This structure comes from "
                "the source document's own numbering; preserve it exactly — "
                "never flatten a subsection to top level or invent sections "
                "that aren't listed here):"
            )
            for sec in sorted(ir.sections, key=lambda s: s.order):
                indent = "  " * max(sec.level - 1, 0)
                category = f" [category: {sec.section_type}]" if sec.section_type else " [category: uncategorized]"
                summary.append(f"{indent}- {sec.heading}{category} (id: {sec.id}, level {sec.level})")

        summary.append("\nElements in Reading Order:")
        
        all_elements = []
        all_elements.extend(ir.authors)
        all_elements.extend(ir.sections)
        all_elements.extend(ir.paragraphs)
        all_elements.extend(ir.figures)
        all_elements.extend(ir.tables)
        all_elements.extend(ir.equations)
        all_elements.sort(key=lambda e: e.order)
        
        for elem in all_elements:
            desc = f"[{elem.type.upper()}] ID: {elem.id}"
            if elem.type == "section":
                desc += f" (Heading: {getattr(elem, 'heading', '')})"
            elif elem.type == "figure":
                desc += f" (Asset: {getattr(elem, 'asset_path', '')}, Caption: {getattr(elem, 'caption', '')})"
            elif elem.type == "table":
                desc += f" (Caption: {getattr(elem, 'caption', '')})"
            elif elem.type == "paragraph":
                content = getattr(elem, 'content', '')
                desc += f" (Preview: {content[:50]}...)"
            
            summary.append(desc)
            
        return "\n".join(summary)
