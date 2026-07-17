"""Template AST — parses a LaTeX template into an Abstract Syntax Tree of
editable vs. locked regions.

The AI receives ONLY the fillable portions (title text, author info, abstract
body, section content, reference entries).  The template skeleton (preamble,
\\documentclass, \\usepackage, custom macros, environment wrappers) is locked
and never exposed to the LLM.

Usage:
    ast = TemplateAST.parse(template_code)
    ast.fill("TITLE", "My Paper Title")
    ast.fill("ABSTRACT", "We propose ...")
    ast.fill("BODY", body_latex)
    final_tex = ast.assemble()
"""

import re
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Node types
# ---------------------------------------------------------------------------

class NodeType(str, Enum):
    """Classifies each region of the template."""
    LOCKED = "locked"        # Structure the AI must never touch
    TITLE = "title"          # {{TITLE}} or \title{...} content
    AUTHOR = "author"        # {{AUTHORS}} or \author{...} content
    ABSTRACT = "abstract"    # {{ABSTRACT}} or \begin{abstract}...\end{abstract}
    KEYWORDS = "keywords"    # {{KEYWORDS}} or keyword environment
    BODY = "body"            # {{BODY}} — all body sections go here
    REFERENCES = "references"  # {{REFERENCES}} — bibliography entries
    ACKNOWLEDGEMENTS = "acknowledgements"


@dataclass
class ASTNode:
    """A single region of the template."""
    node_type: NodeType
    content: str
    # For LOCKED nodes, content is the literal LaTeX to preserve.
    # For fillable nodes, content is the placeholder/default text that will
    # be replaced.
    original_content: str = ""
    filled: bool = False
    # Metadata about the node's environment wrapper (e.g. \begin{abstract})
    wrapper_before: str = ""
    wrapper_after: str = ""


@dataclass
class TemplateAST:
    """Abstract Syntax Tree representing a parsed LaTeX template."""

    nodes: list[ASTNode] = field(default_factory=list)
    template_type: str = "unknown"
    documentclass: str = "article"
    preamble_packages: list[str] = field(default_factory=list)

    # -----------------------------------------------------------------
    # Parsing
    # -----------------------------------------------------------------

    @classmethod
    def parse(cls, template_code: str, template_type: str = "unknown") -> "TemplateAST":
        """Parse raw LaTeX template code into an AST.

        Supports two template styles:
        1. Placeholder-based: Templates with {{TITLE}}, {{ABSTRACT}} etc.
        2. Content-based: Templates with actual dummy text inside \\title{},
           \\begin{abstract} etc. (like Elsevier's sample).
        """
        ast = cls(template_type=template_type)

        # Extract documentclass
        dc_match = re.search(r"\\documentclass(?:\[.*?\])?\{(.*?)\}", template_code, re.DOTALL)
        if dc_match:
            ast.documentclass = dc_match.group(1).strip()

        # Extract packages
        ast.preamble_packages = _extract_packages(template_code)

        # Route to the appropriate parser
        if "{{TITLE}}" in template_code or "{{ABSTRACT}}" in template_code:
            ast.nodes = _parse_placeholder_template(template_code)
        else:
            ast.nodes = _parse_content_template(template_code)

        logger.info(
            "Parsed template AST: %d nodes (%d fillable), docclass=%s",
            len(ast.nodes),
            sum(1 for n in ast.nodes if n.node_type != NodeType.LOCKED),
            ast.documentclass,
        )
        return ast

    # -----------------------------------------------------------------
    # Filling
    # -----------------------------------------------------------------

    def fill(self, node_type: str | NodeType, content: str) -> None:
        """Fill a specific node type with content.

        Args:
            node_type: One of "TITLE", "AUTHOR", "ABSTRACT", "KEYWORDS",
                       "BODY", "REFERENCES", "ACKNOWLEDGEMENTS" (case-insensitive)
                       or a NodeType enum value.  Common aliases like "AUTHORS"
                       are also accepted.
            content: The LaTeX content to insert.
        """
        if isinstance(node_type, str):
            # Alias mapping for common variants
            _ALIASES = {
                "authors": "author",
                "keyword": "keywords",
                "refs": "references",
                "bibliography": "references",
                "ack": "acknowledgements",
                "acknowledgments": "acknowledgements",
            }
            key = node_type.lower()
            key = _ALIASES.get(key, key)
            node_type = NodeType(key)

        for node in self.nodes:
            if node.node_type == node_type:
                node.content = content
                node.filled = True
                return

        logger.warning("No node of type %s found in template AST", node_type)

    def get_node(self, node_type: str | NodeType) -> Optional[ASTNode]:
        """Return the first node matching the given type, or None."""
        if isinstance(node_type, str):
            node_type = NodeType(node_type.lower())
        for node in self.nodes:
            if node.node_type == node_type:
                return node
        return None

    def fillable_types(self) -> list[NodeType]:
        """Return a list of all fillable node types in order."""
        return [n.node_type for n in self.nodes if n.node_type != NodeType.LOCKED]

    # -----------------------------------------------------------------
    # Assembly
    # -----------------------------------------------------------------

    def assemble(self) -> str:
        """Reassemble the filled AST into a complete LaTeX document.

        Locked nodes are emitted verbatim. Fillable nodes emit their
        wrapper + filled content.
        """
        parts: list[str] = []
        for node in self.nodes:
            if node.node_type == NodeType.LOCKED:
                parts.append(node.content)
            else:
                parts.append(node.wrapper_before)
                parts.append(node.content)
                parts.append(node.wrapper_after)
        return "".join(parts)


# ===================================================================
# Internal parsers
# ===================================================================

def _extract_packages(content: str) -> list[str]:
    """Extract all \\usepackage names from a template."""
    pkgs: list[str] = []
    for m in re.finditer(r"\\usepackage(?:\[.*?\])?\{(.*?)\}", content, re.DOTALL):
        for p in m.group(1).split(","):
            p = p.strip()
            if p:
                pkgs.append(p)
    return sorted(set(pkgs))


# -------------------------------------------------------------------
# Parser 1: Placeholder-based templates  ({{TITLE}}, {{BODY}}, ...)
# -------------------------------------------------------------------

# The placeholders we recognise
_PLACEHOLDER_MAP = {
    "{{TITLE}}": NodeType.TITLE,
    "{{AUTHORS}}": NodeType.AUTHOR,
    "{{ABSTRACT}}": NodeType.ABSTRACT,
    "{{KEYWORDS}}": NodeType.KEYWORDS,
    "{{BODY}}": NodeType.BODY,
    "{{REFERENCES}}": NodeType.REFERENCES,
    "{{ACKNOWLEDGEMENTS}}": NodeType.ACKNOWLEDGEMENTS,
}

# Build a regex that matches any placeholder
_PH_PATTERN = re.compile(
    "|".join(re.escape(ph) for ph in _PLACEHOLDER_MAP),
)


def _parse_placeholder_template(template_code: str) -> list[ASTNode]:
    """Split template on {{PLACEHOLDER}} markers.

    Everything between placeholders is a LOCKED region.
    Each placeholder becomes a fillable node.  If the placeholder sits
    inside a wrapper (e.g. \\begin{abstract} ... {{ABSTRACT}} ... \\end{abstract})
    the wrapper is kept LOCKED and only the inner content is fillable.
    """
    nodes: list[ASTNode] = []
    last_end = 0

    for m in _PH_PATTERN.finditer(template_code):
        ph_text = m.group(0)
        node_type = _PLACEHOLDER_MAP[ph_text]
        start, end = m.start(), m.end()

        # Everything before this placeholder is locked
        if start > last_end:
            locked_text = template_code[last_end:start]
            if locked_text:
                nodes.append(ASTNode(
                    node_type=NodeType.LOCKED,
                    content=locked_text,
                ))

        # The placeholder itself is a fillable node
        nodes.append(ASTNode(
            node_type=node_type,
            content="",
            original_content=ph_text,
        ))

        last_end = end

    # Remaining text after the last placeholder
    if last_end < len(template_code):
        remaining = template_code[last_end:]
        if remaining:
            nodes.append(ASTNode(
                node_type=NodeType.LOCKED,
                content=remaining,
            ))

    return nodes


# -------------------------------------------------------------------
# Parser 2: Content-based templates  (Elsevier-style with dummy text)
# -------------------------------------------------------------------

def _parse_content_template(template_code: str) -> list[ASTNode]:
    """Parse a template that has real dummy text inside \\title{}, \\author{},
    \\begin{abstract}, and \\section{} blocks.

    Strategy:
    1. Split into preamble (before \\begin{document}) and document body.
    2. The preamble is LOCKED.
    3. In the body, locate known structural regions and mark them fillable.
    4. The region between the first \\section and the bibliography is the BODY
       injection point.
    """
    nodes: list[ASTNode] = []

    # Split on \begin{document}
    doc_match = re.search(r"(\\begin\{document\})", template_code)
    if not doc_match:
        # No \begin{document} — entire thing is one locked node + a body node
        nodes.append(ASTNode(node_type=NodeType.LOCKED, content=template_code))
        nodes.append(ASTNode(node_type=NodeType.BODY, content=""))
        return nodes

    preamble = template_code[:doc_match.end()]
    body_and_end = template_code[doc_match.end():]

    # Preamble is locked
    nodes.append(ASTNode(node_type=NodeType.LOCKED, content=preamble))

    # Now parse the body
    # We need to find: title, author, abstract, keywords, body sections, references
    cursor = 0
    body_text = body_and_end

    # --- TITLE ---
    # Match \title{...} (possibly with optional [short title])
    title_match = re.search(
        r"(.*?)(\\title\s*(?:\[.*?\])?\s*\{)(.*?)(\})",
        body_text,
        re.DOTALL,
    )
    if title_match:
        # Text before \title is locked
        pre = title_match.group(1)
        if pre:
            nodes.append(ASTNode(node_type=NodeType.LOCKED, content=pre))
        # \title{ is wrapper_before, } is wrapper_after
        nodes.append(ASTNode(
            node_type=NodeType.TITLE,
            content=title_match.group(3),
            original_content=title_match.group(3),
            wrapper_before=title_match.group(2),
            wrapper_after=title_match.group(4),
        ))
        cursor = title_match.end()
        body_text = body_and_end[cursor:]

    # --- AUTHOR block ---
    # Detect \author{...} or \author[...]{...} or multiline author blocks
    # For Elsevier: \author[inst1]{Name}\n\ead{email}\n...
    # We capture from the first \author to just before \begin{abstract} or \begin{frontmatter} end
    author_match = re.search(
        r"(.*?)(\\author\b.*?)(?=\\begin\{abstract\}|\\begin\{keyword|\\abstract\{|\\maketitle|\\begin\{frontmatter\}|\\end\{frontmatter\})",
        body_text,
        re.DOTALL,
    )
    if author_match:
        pre = author_match.group(1)
        if pre:
            nodes.append(ASTNode(node_type=NodeType.LOCKED, content=pre))
        nodes.append(ASTNode(
            node_type=NodeType.AUTHOR,
            content=author_match.group(2),
            original_content=author_match.group(2),
        ))
        cursor_offset = author_match.end()
        body_text = body_and_end[cursor + cursor_offset:]
        cursor += cursor_offset
    else:
        # No author block found — push remaining body_text forward
        pass

    # --- ABSTRACT ---
    abstract_match = re.search(
        r"(.*?)(\\begin\{abstract\}|\\abstract\{)(.*?)(\\end\{abstract\}|\}(?=\s*\\keywords|\s*\\begin\{keyword|\s*\\maketitle|\s*\\end\{frontmatter))",
        body_text,
        re.DOTALL,
    )
    if abstract_match:
        pre = abstract_match.group(1)
        if pre:
            nodes.append(ASTNode(node_type=NodeType.LOCKED, content=pre))
        nodes.append(ASTNode(
            node_type=NodeType.ABSTRACT,
            content=abstract_match.group(3).strip(),
            original_content=abstract_match.group(3).strip(),
            wrapper_before=abstract_match.group(2) + "\n",
            wrapper_after="\n" + abstract_match.group(4),
        ))
        cursor_offset = abstract_match.end()
        body_text = body_and_end[cursor + cursor_offset:]
        cursor += cursor_offset

    # --- KEYWORDS ---
    kw_match = re.search(
        r"(.*?)(\\begin\{keyword\w*\}|\\keywords\s*\{)(.*?)(\\end\{keyword\w*\}|\})",
        body_text,
        re.DOTALL,
    )
    if kw_match:
        pre = kw_match.group(1)
        if pre:
            nodes.append(ASTNode(node_type=NodeType.LOCKED, content=pre))
        nodes.append(ASTNode(
            node_type=NodeType.KEYWORDS,
            content=kw_match.group(3).strip(),
            original_content=kw_match.group(3).strip(),
            wrapper_before=kw_match.group(2) + "\n",
            wrapper_after="\n" + kw_match.group(4),
        ))
        cursor_offset = kw_match.end()
        body_text = body_and_end[cursor + cursor_offset:]
        cursor += cursor_offset

    # --- BODY (sections) ---
    # Find the region from the first \section to the bibliography or \end{document}
    first_section = re.search(r"\\section\*?\{", body_text)
    bib_start = re.search(
        r"\\begin\{thebibliography\}|\\bibliographystyle\{|\\bibliography\{|\\section\*?\{(?:Acknowledg|References)",
        body_text,
        re.IGNORECASE,
    )

    if first_section:
        # Everything between the current cursor and first section is locked
        pre_body = body_text[:first_section.start()]
        if pre_body:
            nodes.append(ASTNode(node_type=NodeType.LOCKED, content=pre_body))

        if bib_start and bib_start.start() > first_section.start():
            body_content = body_text[first_section.start():bib_start.start()]
            nodes.append(ASTNode(
                node_type=NodeType.BODY,
                content=body_content.strip(),
                original_content=body_content.strip(),
            ))
            body_text = body_text[bib_start.start():]
        else:
            # No bibliography found — body extends to \end{document}
            end_doc = re.search(r"\\end\{document\}", body_text)
            if end_doc:
                body_content = body_text[first_section.start():end_doc.start()]
                nodes.append(ASTNode(
                    node_type=NodeType.BODY,
                    content=body_content.strip(),
                    original_content=body_content.strip(),
                ))
                body_text = body_text[end_doc.start():]
            else:
                body_content = body_text[first_section.start():]
                nodes.append(ASTNode(
                    node_type=NodeType.BODY,
                    content=body_content.strip(),
                    original_content=body_content.strip(),
                ))
                body_text = ""
    else:
        # No sections found — create an empty body node after any remaining locked text
        # but still before the bibliography
        if bib_start:
            pre = body_text[:bib_start.start()]
            if pre:
                nodes.append(ASTNode(node_type=NodeType.LOCKED, content=pre))
            nodes.append(ASTNode(node_type=NodeType.BODY, content=""))
            body_text = body_text[bib_start.start():]
        else:
            end_doc = re.search(r"\\end\{document\}", body_text)
            if end_doc:
                pre = body_text[:end_doc.start()]
                if pre:
                    nodes.append(ASTNode(node_type=NodeType.LOCKED, content=pre))
                nodes.append(ASTNode(node_type=NodeType.BODY, content=""))
                body_text = body_text[end_doc.start():]
            else:
                nodes.append(ASTNode(node_type=NodeType.BODY, content=""))
                body_text = ""

    # --- REFERENCES ---
    bib_match = re.search(
        r"(.*?)(\\begin\{thebibliography\}\{.*?\})(.*?)(\\end\{thebibliography\})",
        body_text,
        re.DOTALL,
    )
    if bib_match:
        pre = bib_match.group(1)
        if pre:
            nodes.append(ASTNode(node_type=NodeType.LOCKED, content=pre))
        nodes.append(ASTNode(
            node_type=NodeType.REFERENCES,
            content=bib_match.group(3).strip(),
            original_content=bib_match.group(3).strip(),
            wrapper_before=bib_match.group(2) + "\n",
            wrapper_after="\n" + bib_match.group(4),
        ))
        remaining = body_text[bib_match.end():]
        if remaining:
            nodes.append(ASTNode(node_type=NodeType.LOCKED, content=remaining))
    else:
        # Check for \bibliography{file} style
        bibtex_match = re.search(
            r"(.*?)(\\bibliographystyle\{.*?\}\s*\\bibliography\{.*?\}|\\bibliography\{.*?\})",
            body_text,
            re.DOTALL,
        )
        if bibtex_match:
            pre = bibtex_match.group(1)
            if pre:
                nodes.append(ASTNode(node_type=NodeType.LOCKED, content=pre))
            # Replace \bibliography{} with a REFERENCES node so the assembler
            # can inject \begin{thebibliography} ... \end{thebibliography} natively
            nodes.append(ASTNode(
                node_type=NodeType.REFERENCES,
                content="",
                original_content=bibtex_match.group(2),
                wrapper_before="\\begin{thebibliography}{10}\n",
                wrapper_after="\n\\end{thebibliography}"
            ))
            remaining = body_text[bibtex_match.end():]
            if remaining:
                nodes.append(ASTNode(node_type=NodeType.LOCKED, content=remaining))
        else:
            # No bibliography at all — append remaining as locked
            if body_text:
                nodes.append(ASTNode(node_type=NodeType.LOCKED, content=body_text))

    return nodes
