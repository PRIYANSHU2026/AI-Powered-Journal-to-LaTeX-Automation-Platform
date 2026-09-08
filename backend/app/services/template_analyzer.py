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
from app.ai.model_router import model_router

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
            content = tex.read_text(encoding="utf-8", errors="ignore")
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


def _extract_json_object(raw: str) -> dict | None:
    """Pull the first complete JSON object out of an LLM reply.

    The previous cleanup only stripped ``` fences and then handed the
    WHOLE reply to json.loads, so any prose or reasoning around the JSON
    made parsing fail and left the knowledge graph's rules empty. That
    matters most for exactly the models this pipeline routes to its
    "Reasoning" tier: a DeepSeek-R1 distill always emits a
    <think>...</think> block before its answer, so its reply never
    parsed at all and every template it analyzed silently fell back to
    generic formatting defaults.

    Scans for a brace-balanced object (string-aware, so a brace inside a
    JSON string value doesn't throw the count off) rather than a greedy
    regex.
    """
    if not raw:
        return None
    text = re.sub(r"<think>.*?</think>", "", raw, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"```(?:json)?", "", text)

    start = text.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escaped = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    candidate = text[start:i + 1]
                    try:
                        parsed = json.loads(candidate)
                        if isinstance(parsed, dict) and parsed:
                            return parsed
                    except Exception:
                        pass
                    break
        start = text.find("{", start + 1)
    return None


_PLACEHOLDER_RULE_VALUES = {
    "", "...", "unknown", "n/a", "na", "none", "null",
    "string description", "string", "description",
}


def _clean_extracted_rules(rules: dict | None) -> dict | None:
    """Drop rule entries the model didn't actually fill in.

    A smaller model frequently echoes the schema's own example values
    straight back ("string description" for all thirteen keys). That
    parses as valid JSON, so it used to be stored as if it were a real
    analysis -- and every downstream formatting agent then dutifully
    followed thirteen meaningless instructions. Treat a response as
    usable only if a few fields carry real content; otherwise return
    None so the caller retries or leaves the rules empty (an empty rule
    set at least makes the agents fall back to their sane defaults).
    """
    if not rules:
        return None
    cleaned = {
        k: v.strip()
        for k, v in rules.items()
        if isinstance(v, str) and v.strip().lower() not in _PLACEHOLDER_RULE_VALUES
    }
    return cleaned if len(cleaned) >= 3 else None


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
    """Identify how the template expects citations to be produced.

    "cite" and a hand-written thebibliography were both previously
    unrecognised, so an IEEE-style template (which uses exactly those)
    reported Citation Style "N/A" -- leaving the generator with no signal
    that it must emit \\bibitem entries itself rather than a
    \\bibliography{...} file reference.
    """
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\bnatbib\b[^}]*\}", content):
        return "natbib"
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\bbiblatex\b[^}]*\}", content):
        return "biblatex"
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{[^}]*\bcite\b[^}]*\}", content):
        return "cite"
    if re.search(r"\\bibliography\{", content):
        return "bibtex"
    if re.search(r"\\begin\{thebibliography\}", content):
        return "thebibliography"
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
    model_name: str | None = None,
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

    # Commands defined INSIDE a .cls/.sty are that class's private
    # internals (\rmdefault, \theenumiv, \IEEEeqnarrayvrule, ...), not
    # commands a template author writes in their document. Mixing them
    # into one list buried the handful of genuinely useful ones in dozens
    # of implementation details, so they're kept separate.
    class_internal_commands: list[str] = []
    for fname, fcontent in all_tex_contents.items():
        if fname.endswith(".sty") or fname.endswith(".cls"):
            packages.extend(_parse_packages(fcontent))
            class_internal_commands.extend(_detect_custom_commands(fcontent))

    packages = sorted(set(packages))
    custom_commands = sorted(set(custom_commands))
    class_internal_commands = sorted(set(class_internal_commands) - set(custom_commands))

    # Skeleton templates ship literal "\section{}\label{}" placeholders
    # (cas-sc does), which previously stored as empty strings and
    # rendered as blank rows in the Template Manager's "Required
    # Sections" list. Drop empties and strip any LaTeX markup left in a
    # title so the list is actually usable.
    required_sections = []
    for s in sections:
        if s["level"] != "section":
            continue
        title = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", "", s["title"])
        title = title.replace("{", "").replace("}", "").strip()
        if title:
            required_sections.append(title)

    has_abstract = bool(re.search(r"\\begin\{abstract\}|\\abstract\b", main_tex_content))
    # "IEEEkeywords" is the IEEE spelling and "keyword" (singular) the
    # Elsevier one; the old pattern required "\begin{keyword..." to start
    # exactly at "keyword", so an IEEE template with \begin{IEEEkeywords}
    # reported "keywords: No" even while IEEEkeywords sat in its own
    # detected-environments list two rows below.
    has_keywords = bool(re.search(
        r"\\keywords?\b|\\begin\{[A-Za-z]*keywords?\}", main_tex_content, re.IGNORECASE))
    has_appendix = bool(re.search(r"\\appendix\b|\\begin\{appendix", main_tex_content, re.IGNORECASE))
    # Acknowledgements appear as a starred section, a dedicated
    # environment, or a class-provided macro depending on the publisher.
    has_acknowledgements = bool(re.search(
        r"\\section\*?\{\s*acknowledg|\\begin\{acknowledg|\\acks?\b|\\acknowledg",
        main_tex_content, re.IGNORECASE))
    publisher = _guess_publisher(docclass, main_tex_content)

    # A template that references a document class it doesn't ship cannot
    # compile on its own -- surfacing it here lets the UI warn at upload
    # time instead of the user discovering it as a "File `x.cls' not
    # found" failure after a full generation run.
    _shipped = {Path(f).name.lower() for f in file_listing}
    missing_class_file = (
        docclass.lower() not in {"article", "report", "book", "letter", "beamer"}
        and f"{docclass.lower()}.cls" not in _shipped
    )

    kg = {
        "document_class": docclass,
        "publisher": publisher,
        "packages": packages,
        "bibliography_style": bib_style,
        "citation_style": cit_style,
        "sections": sections,
        "required_sections": required_sections,
        "missing_class_file": missing_class_file,
        "class_internal_commands": class_internal_commands,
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
        # Each value must describe THIS template's actual commands. The
        # schema previously used "string description" as every example
        # value, and smaller models simply echoed that placeholder back --
        # producing a technically-valid JSON object of 13 useless entries
        # that then drove every downstream formatting agent (observed
        # directly). The instructions below name the concrete LaTeX
        # command each field should report instead.
        system_prompt = """You are an expert LaTeX Template Analyzer.
Analyze the provided LaTeX template code and extract its ACTUAL formatting rules.

For every field, describe the real commands/environments THIS template uses,
quoting them literally. Never return the words "string description" or any
other placeholder — if a rule genuinely cannot be determined from the code,
use the exact string "unknown" for that field.

Example of a GOOD value:
  "author_block_structure": "\\\\author[1]{Name} followed by \\\\affiliation[1]{...}; use \\\\corref{cor1} for the corresponding author"

Return ONLY a valid JSON object with these keys:
{
  "author_block_structure": "...",
  "affiliation_formatting": "...",
  "abstract_rules": "...",
  "keyword_formatting": "...",
  "heading_styles": "...",
  "font_specifications": "...",
  "column_layout": "...",
  "margin_specifications": "...",
  "figure_placement_rules": "...",
  "table_placement_rules": "...",
  "caption_formatting": "...",
  "equation_formatting": "...",
  "reference_formatting": "..."
}
Do not return any markdown wrappers, just the raw JSON."""
        
        # Context budget scales with the model's actual capability, the
        # same way the generation pipeline sizes its own budgets
        # (see AI_FORMAT_MAX_INPUT_CHARS in api/v1/latex.py). A flat 6000
        # chars truncated most real templates before their body/back
        # matter, so the rules were extracted from the preamble alone.
        try:
            profile = model_router.detect_profile(model_name or "")
            reasoning = bool(profile.reasoning_capable)
        except Exception:
            reasoning = False
        context = main_tex_content[:24000 if reasoning else 6000]

        # Two attempts: a reasoning model occasionally spends its whole
        # budget inside <think> and emits no JSON at all, and a single
        # malformed reply otherwise leaves llm_extracted_rules EMPTY --
        # which silently degrades every template agent
        # (template_agents._get_rules) to its generic default string, so
        # generated output ignores the uploaded template entirely. That
        # failure was observed on a real stored template.
        for attempt in range(2):
            try:
                llm_response = await provider.generate(
                    prompt=f"Extract rules from this template:\n\n{context}",
                    system_prompt=system_prompt,
                    temperature=0.1,
                    max_tokens=2000 if not reasoning else 4000,
                    model_name=model_name,
                )
                rules = _clean_extracted_rules(_extract_json_object(llm_response))
                if rules:
                    kg["llm_extracted_rules"] = rules
                    logger.info(
                        "Extracted %d LLM rules for Knowledge Graph (attempt %d).",
                        len(rules), attempt + 1,
                    )
                    break
                logger.warning(
                    "LLM rule extraction returned no parseable JSON (attempt %d).", attempt + 1
                )
            except Exception as e:
                logger.warning("Failed to extract LLM rules for KG (attempt %d): %s", attempt + 1, e)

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
    model_name: str | None = None,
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
                        all_tex_contents[rel] = fpath.read_text(encoding="utf-8", errors="ignore")
                    except Exception:
                        pass

        # --- Find main tex ---
        main_tex_path = _find_main_tex(template_dir)
        if main_tex_path:
            main_tex_content = main_tex_path.read_text(encoding="utf-8", errors="ignore")
        elif ext == ".cls":
            # If only a .cls was uploaded, use that as primary source
            main_tex_content = file_bytes.decode(errors="ignore")
        elif ext == ".sty":
            main_tex_content = file_bytes.decode(errors="ignore")
        else:
            # Fallback: use any .tex content
            main_tex_content = next(iter(all_tex_contents.values()), "")

        # --- Build knowledge graph ---
        kg = await _build_knowledge_graph(main_tex_content, all_tex_contents, file_listing, model_name)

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
