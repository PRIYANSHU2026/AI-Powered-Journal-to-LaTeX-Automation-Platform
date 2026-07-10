"""Prompt templates for AI-powered operations."""

SYSTEM_PROMPT = """You are an expert academic LaTeX document assistant. You help convert research documents into publication-ready LaTeX papers. You produce clean, well-structured LaTeX code that compiles without errors."""

SECTION_DETECTION_PROMPT = """Analyze the following document text and identify all academic paper sections.

Return a JSON object with the following structure:
{{
    "title": "paper title",
    "abstract": "abstract text",
    "keywords": ["keyword1", "keyword2"],
    "sections": [
        {{
            "type": "introduction|literature_review|methodology|experimental_setup|results|discussion|conclusion|future_work|other",
            "heading": "section heading",
            "content": "section content text",
            "subsections": []
        }}
    ],
    "references": ["reference 1 text", "reference 2 text"]
}}

Document text:
{text}"""

LATEX_GENERATION_PROMPT = """Generate complete LaTeX code for a research paper based on the following structured content.

Template: {template_type}
Document class: {documentclass}

Template Requirements & Rules:
{template_rules}

Structured content:
{sections_json}

Requirements:
1. Use the correct documentclass and packages for {template_type}
2. Include all standard LaTeX packages (graphicx, amsmath, booktabs, hyperref)
3. Format title, authors, and abstract according to the template
4. Use proper \\section, \\subsection formatting
5. Include \\label for all sections
6. Add figure references where appropriate
7. Format tables using booktabs
8. Include bibliography setup
9. CRITICAL: DO NOT summarize the content! Copy and paste the exact text from the sections verbatim. Include all paragraphs and details. Fit the original text into the LaTeX template exactly as provided.

Generate ONLY the LaTeX code, no explanations."""

CAPTION_GENERATION_PROMPT = """Generate an academic figure caption for the following image in a research paper.

The image appears in the "{section}" section of the paper.
The paper title is: "{title}"

Context from the paper:
{context}

Generate a concise, academic caption that:
1. Describes what the figure shows
2. Mentions key elements visible in the figure
3. Uses academic language appropriate for a journal paper

Return ONLY the caption text, no LaTeX commands."""

BIBTEX_GENERATION_PROMPT = """Convert the following reference text into a proper BibTeX entry.

Reference text:
{reference_text}

Citation style: {citation_style}

Generate a valid BibTeX entry with:
1. Appropriate entry type (@article, @inproceedings, @book, etc.)
2. A meaningful citation key (author_year format)
3. All available fields (author, title, journal/booktitle, year, volume, pages, doi)

Return ONLY the BibTeX entry, no explanations."""

TABLE_CONVERSION_PROMPT = """Convert the following table data into LaTeX tabular code.

Table data:
{table_data}

Requirements:
1. Use booktabs package (\\toprule, \\midrule, \\bottomrule)
2. Proper column alignment
3. Handle multirow/multicolumn if needed
4. Include \\caption and \\label in a table environment

Return ONLY the LaTeX table code."""

ACADEMIC_REWRITE_PROMPT = """Rewrite the following text in formal academic language suitable for a research paper.

Original text:
{text}

Requirements:
1. Use formal academic tone
2. Improve clarity and precision
3. Use passive voice where appropriate
4. Maintain the original meaning
5. Use proper academic terminology

Return ONLY the rewritten text."""

FIGURE_INTERPRETATION_PROMPT = """Analyze this figure from a research paper and describe:
1. What type of figure it is (chart, diagram, photograph, schematic, etc.)
2. The key elements and data it presents
3. The main finding or message it conveys
4. A suggested caption for use in a LaTeX document

Provide your analysis in a structured format."""
