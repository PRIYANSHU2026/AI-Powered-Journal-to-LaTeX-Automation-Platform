"""Layout Graph Builder - Links DocumentIR elements into a sequential layout graph."""

import logging
from app.models.document_ir import DocumentIR, IRElement

logger = logging.getLogger(__name__)


def build_layout_graph(ir: DocumentIR) -> DocumentIR:
    """
    Transforms the flat DocumentIR elements into a semantically linked layout graph.
    Populates previous_element, next_element, and reading_order across all components.
    """
    # 1. Collect all elements that participate in the reading order
    all_elements: list[IRElement] = []

    # Title is the first logical element (if it exists)
    # We will treat the title as just a string in IR right now, so we don't have an IRElement for it.
    
    # Collect sections, paragraphs, lists, figures, tables, equations, authors, references
    all_elements.extend(ir.authors)
    all_elements.extend(ir.sections)
    all_elements.extend(ir.paragraphs)
    all_elements.extend(ir.lists)
    all_elements.extend(ir.figures)
    all_elements.extend(ir.tables)
    all_elements.extend(ir.equations)
    all_elements.extend(ir.references)
    all_elements.extend(ir.captions)

    # 2. Sort by the order_counter (global reading order index)
    all_elements.sort(key=lambda e: e.order)

    # 3. Establish doubly-linked list connections
    for i in range(len(all_elements)):
        elem = all_elements[i]
        elem.reading_order = i
        
        if i > 0:
            elem.previous_element = all_elements[i - 1].id
            
        if i < len(all_elements) - 1:
            elem.next_element = all_elements[i + 1].id

    # 4. (Optional) Enhance semantic references for Figures and Tables
    # For example, if a paragraph mentions "Fig 1", link it.
    # Currently handled loosely by `referenced_in_text` lists on the elements.

    return ir
