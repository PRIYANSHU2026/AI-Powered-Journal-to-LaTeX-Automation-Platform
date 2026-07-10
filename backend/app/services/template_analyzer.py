"""Template Analyzer — extracts structure from LaTeX template packages and
builds a Template Knowledge Graph.

Supports .zip, .tex, .cls, .sty uploads.
"""

import os
import re
import uuid
import shutil
import zipfile
import logging
from pathlib import Path
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession
import json
from app.models.template import Template
from app.ai.ollama_provider import OllamaProvider

logger = logging.getLogger(__name__)

STORAGE_ROOT = Path(__file__).resolve().parent.parent.parent / "storage" / "templates"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ensure_storage():
    STORAGE_ROOT.mkdir(parents=True, exist_ok=True)


def _find_main_tex(directory: Path) -> Path | None:
    """Find the main .tex file containing \\documentclass."""
    candidates: list[Path] = []
    for tex in directory.rglob("*.tex"):
        try:
            content = tex.read_text(errors="ignore")
        except Exception:
            continue
        if re.search(r"\\documentclass", content):
            candidates.append(tex)
    if not candidates:
        return None
    # Prefer files named main.tex, paper.tex, or at the root level
    for preferred in ("main.tex", "paper.tex", "template.tex", "sample.tex"):
        for c in candidates:
            if c.name.lower() == preferred:
                return c
    # Prefer shallowest
    candidates.sort(key=lambda p: len(p.parts))
    return candidates[0]


def _parse_documentclass(content: str) -> str:
    """Extract the document class name."""
    m = re.search(r"\\documentclass(?:\[.*?\])?\{(.*?)\}", content, re.DOTALL)
    return m.group(1).strip() if m else "article"


def _parse_packages(content: str) -> list[str]:
    """Extract all \\usepackage names."""
    pkgs: list[str] = []
    for m in re.finditer(r"\\usepackage(?:\[.*?\])?\{(.*?)\}", content, re.DOTALL):
        raw = m.group(1)
        for p in raw.split(","):
            p = p.strip()
            if p:
                pkgs.append(p)
    return sorted(set(pkgs))


def _parse_bibliography_style(content: str) -> str | None:
    m = re.search(r"\\bibliographystyle\{(.*?)\}", content)
    return m.group(1).strip() if m else None


def _parse_citation_style(content: str) -> str | None:
    if re.search(r"\\usepackage.*\{natbib\}", content):
        return "natbib"
    if re.search(r"\\usepackage.*\{biblatex\}", content):
        return "biblatex"
    if re.search(r"\\bibliography\{", content):
        return "bibtex"
    return None


def _detect_sections(content: str) -> list[dict]:
    """Detect \\section, \\subsection etc. calls."""
    sections: list[dict] = []
    for m in re.finditer(
        r"\\(section|subsection|subsubsection)\*?\{(.*?)\}", content
    ):
        sections.append({"level": m.group(1), "title": m.group(2).strip()})
    return sections


def _detect_environments(content: str) -> list[str]:
    """Detect \\begin{env} environments used."""
    envs = set()
    for m in re.finditer(r"\\begin\{(.*?)\}", content):
        envs.add(m.group(1))
    return sorted(envs)


def _detect_custom_commands(content: str) -> list[str]:
    """Detect \\newcommand and \\renewcommand definitions."""
    cmds: list[str] = []
    for m in re.finditer(r"\\(?:new|renew)command\{?(\\[a-zA-Z]+)\}?", content):
        cmds.append(m.group(1))
    return sorted(set(cmds))


def _detect_input_dependencies(content: str) -> list[str]:
    """Detect \\input{} and \\include{} references."""
    deps: list[str] = []
    for m in re.finditer(r"\\(?:input|include)\{(.*?)\}", content):
        deps.append(m.group(1).strip())
    return deps


def _guess_publisher(docclass: str, content: str) -> str | None:
    """Heuristic publisher detection."""
    lower = docclass.lower() + " " + content[:5000].lower()
    mapping = {
        "ieeetran": "IEEE",
        "ieee": "IEEE",
        "acmart": "ACM",
        "acm": "ACM",
        "elsarticle": "Elsevier",
        "elsevier": "Elsevier",
        "svjour": "Springer",
        "llncs": "Springer LNCS",
        "springer": "Springer",
        "nature": "Nature",
        "revtex": "APS",
        "aaai": "AAAI",
        "neurips": "NeurIPS",
        "cvpr": "CVPR",
        "iclr": "ICLR",
        "icml": "ICML",
    }
    for key, publisher in mapping.items():
        if key in lower:
            return publisher
    return None


async def _build_knowledge_graph(
    main_tex_content: str,
    all_tex_contents: dict[str, str],
    file_listing: list[str],
) -> dict:
    """Build a structured knowledge graph from parsed template data."""
    docclass = _parse_documentclass(main_tex_content)
    packages = _parse_packages(main_tex_content)
    bib_style = _parse_bibliography_style(main_tex_content)
    cit_style = _parse_citation_style(main_tex_content)
    sections = _detect_sections(main_tex_content)
    environments = _detect_environments(main_tex_content)
    custom_commands = _detect_custom_commands(main_tex_content)
    input_deps = _detect_input_dependencies(main_tex_content)

    for fname, fcontent in all_tex_contents.items():
        if fname.endswith(".sty") or fname.endswith(".cls"):
            packages.extend(_parse_packages(fcontent))
            custom_commands.extend(_detect_custom_commands(fcontent))

    packages = sorted(set(packages))
    custom_commands = sorted(set(custom_commands))
    required_sections = [s["title"] for s in sections if s["level"] == "section"]

    has_abstract = bool(re.search(r"\\begin\{abstract\}", main_tex_content))
    has_keywords = bool(re.search(r"\\keywords|\\begin\{keyword", main_tex_content, re.IGNORECASE))
    has_appendix = bool(re.search(r"\\appendix|\\begin\{appendix", main_tex_content))
    has_acknowledgements = bool(re.search(r"\\section\*?\{Acknowledg", main_tex_content, re.IGNORECASE))
    publisher = _guess_publisher(docclass, main_tex_content)

    kg = {
        "document_class": docclass,
        "publisher": publisher,
        "packages": packages,
        "bibliography_style": bib_style,
        "citation_style": cit_style,
        "sections": sections,
        "required_sections": required_sections,
        "environments": environments,
        "custom_commands": custom_commands,
        "input_dependencies": input_deps,
        "file_listing": file_listing,
        "features": {
            "has_abstract": has_abstract,
            "has_keywords": has_keywords,
            "has_appendix": has_appendix,
            "has_acknowledgements": has_acknowledgements,
        },
        "llm_extracted_rules": {},
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
    }

    # Enhance KG using Ollama
    provider = OllamaProvider()
    if await provider.is_available():
        system_prompt = """You are an expert LaTeX Template Analyzer.
Analyze the provided LaTeX template code and extract formatting rules.
Return ONLY a valid JSON object matching this schema:
{
  "author_block_structure": "string description",
  "affiliation_formatting": "string description",
  "abstract_rules": "string description",
  "keyword_formatting": "string description",
  "heading_styles": "string description",
  "font_specifications": "string description",
  "column_layout": "string description",
  "margin_specifications": "string description",
  "figure_placement_rules": "string description",
  "table_placement_rules": "string description",
  "caption_formatting": "string description",
  "equation_formatting": "string description",
  "reference_formatting": "string description"
}
Do not return any markdown wrappers, just the raw JSON."""
        
        # Limit content size for small LLM optimization
        context = main_tex_content[:6000]
        
        try:
            llm_response = await provider.generate(
                prompt=f"Extract rules from this template:\n\n{context}",
                system_prompt=system_prompt,
                temperature=0.1,
                max_tokens=2000,
            )
            # Clean up JSON markdown if present
            llm_response = llm_response.strip()
            if llm_response.startswith("```json"):
                llm_response = llm_response[7:]
            if llm_response.startswith("```"):
                llm_response = llm_response[3:]
            if llm_response.endswith("```"):
                llm_response = llm_response[:-3]
            
            rules = json.loads(llm_response.strip())
            kg["llm_extracted_rules"] = rules
            logger.info("Successfully extracted LLM rules for Knowledge Graph.")
        except Exception as e:
            logger.warning(f"Failed to extract LLM rules for KG: {e}")

    return kg


# ---------------------------------------------------------------------------
# Main public API
# ---------------------------------------------------------------------------

async def analyze_and_store_template(
    db: AsyncSession,
    file_bytes: bytes,
    filename: str,
    user_id: str,
    custom_name: str | None = None,
) -> Template:
    """Process an uploaded template file, analyze it, build knowledge graph,
    and persist to the database.

    Accepts .zip, .tex, .cls, .sty files.
    """
    _ensure_storage()

    template_id = str(uuid.uuid4())
    template_dir = STORAGE_ROOT / template_id
    template_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(filename).suffix.lower()

    try:
        # --- Extract / copy files ---
        if ext == ".zip":
            zip_path = template_dir / filename
            zip_path.write_bytes(file_bytes)
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(template_dir)
            zip_path.unlink()  # remove the zip after extracting
        elif ext in (".tex", ".cls", ".sty", ".bst", ".bib"):
            (template_dir / filename).write_bytes(file_bytes)
        else:
            shutil.rmtree(template_dir, ignore_errors=True)
            raise ValueError(f"Unsupported file type: {ext}")

        # --- Collect all files ---
        file_listing: list[str] = []
        all_tex_contents: dict[str, str] = {}
        for fpath in template_dir.rglob("*"):
            if fpath.is_file():
                rel = str(fpath.relative_to(template_dir))
                file_listing.append(rel)
                if fpath.suffix.lower() in (".tex", ".cls", ".sty", ".bst"):
                    try:
                        all_tex_contents[rel] = fpath.read_text(errors="ignore")
                    except Exception:
                        pass

        # --- Find main tex ---
        main_tex_path = _find_main_tex(template_dir)
        if main_tex_path:
            main_tex_content = main_tex_path.read_text(errors="ignore")
        elif ext == ".cls":
            # If only a .cls was uploaded, use that as primary source
            main_tex_content = file_bytes.decode(errors="ignore")
        elif ext == ".sty":
            main_tex_content = file_bytes.decode(errors="ignore")
        else:
            # Fallback: use any .tex content
            main_tex_content = next(iter(all_tex_contents.values()), "")

        # --- Build knowledge graph ---
        kg = await _build_knowledge_graph(main_tex_content, all_tex_contents, file_listing)

        docclass = kg["document_class"]
        packages = kg["packages"]
        bib_style = kg["bibliography_style"]
        cit_style = kg["citation_style"]
        publisher = kg["publisher"]

        # Determine name
        display_name = custom_name or Path(filename).stem.replace("_", " ").replace("-", " ").title()

        # Determine journal_type
        journal_type = "custom"
        if publisher:
            journal_type = publisher.lower().replace(" ", "_")

        # --- Persist ---
        template = Template(
            id=template_id,
            name=display_name,
            journal_type=journal_type,
            documentclass=docclass,
            description=f"Uploaded template: {filename}",
            packages=packages,
            citation_style=cit_style,
            bibliography_style=bib_style,
            is_builtin=False,
            template_code=main_tex_content if len(main_tex_content) < 500_000 else None,
            knowledge_graph=kg,
            file_path=str(template_dir),
            original_filename=filename,
            publisher=publisher,
            subject_area=None,
            version="1.0",
            owner_id=user_id,
        )
        db.add(template)
        await db.flush()
        await db.refresh(template)

        logger.info(
            "Template '%s' analyzed successfully: docclass=%s, publisher=%s, %d packages",
            display_name,
            docclass,
            publisher,
            len(packages),
        )
        return template

    except Exception:
        shutil.rmtree(template_dir, ignore_errors=True)
        raise


async def delete_template_files(file_path: str | None):
    """Remove template files from storage."""
    if file_path and os.path.isdir(file_path):
        shutil.rmtree(file_path, ignore_errors=True)
