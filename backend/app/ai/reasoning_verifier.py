"""Reasoning Verifier - Ensures zero silent content loss during reasoning generation."""

import logging
from app.models.document_ir import DocumentIR, TransformationPlan

logger = logging.getLogger(__name__)


class ReasoningVerifier:
    """Verifies that the TransformationPlan maps all required source elements."""

    @staticmethod
    def verify_plan(ir: DocumentIR, plan: TransformationPlan) -> bool:
        """
        Validates the generated mapping plan against the source DocumentIR.
        Returns True if all required elements are mapped.
        """
        source_counts = {
            "figures": len(ir.figures),
            "tables": len(ir.tables),
            "equations": len(ir.equations),
            "authors": len(ir.authors),
        }
        
        mapped_counts = {
            "figures": 0,
            "tables": 0,
            "equations": 0,
            "authors": 0,
        }
        
        mapped_element_ids = set([m.source_element for m in plan.mappings])
        
        for fig in ir.figures:
            if fig.id in mapped_element_ids:
                mapped_counts["figures"] += 1
                
        for tbl in ir.tables:
            if tbl.id in mapped_element_ids:
                mapped_counts["tables"] += 1
                
        for eq in ir.equations:
            if eq.id in mapped_element_ids:
                mapped_counts["equations"] += 1
                
        for author in ir.authors:
            if author.id in mapped_element_ids:
                mapped_counts["authors"] += 1

        is_valid = True
        
        # We require 100% mapping of structural/media elements
        for key in source_counts:
            if source_counts[key] > 0 and mapped_counts[key] < source_counts[key]:
                logger.error(f"Reasoning Plan missing {key}: expected {source_counts[key]}, got {mapped_counts[key]}")
                is_valid = False
                
        # Calculate coverage score
        total_source = sum(source_counts.values())
        total_mapped = sum(mapped_counts.values())
        
        if total_source > 0:
            plan.source_coverage = total_mapped / total_source
        else:
            plan.source_coverage = 1.0
            
        plan.is_complete = is_valid
        return is_valid
