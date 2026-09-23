"""Intelligent agents for verifying and formatting specific LaTeX components based on a Template Knowledge Graph."""

import logging
import re
from app.ai.ollama_provider import OllamaProvider
from app.ai.text_sanitize import clean_llm_latex_response

logger = logging.getLogger(__name__)


def _model_tier_budget(
    model_name: str | None, base_tokens: int, reasoning_tokens: int,
    base_ctx: int = 8192, reasoning_ctx: int = 32768,
) -> tuple[int, int]:
    """Returns (max_tokens, num_ctx) sized for the detected model tier.

    Reasoning models (deepseek-r1 and similar, via Ollama) spend a large,
    variable number of tokens on their own chain-of-thought BEFORE
    producing any real answer -- every function in this module used a
    single fixed budget regardless of model tier, which was fine for a
    direct-answering model but cuts a reasoning model off mid-<think>
    block, before it ever reaches the real answer. Directly observed:
    verify_author_format's 500-token cap truncated a reasoning model
    mid-thought, and the unfinished reasoning prose (natural language,
    sometimes using braces for set/math notation) landed verbatim inside
    \\author{...}, crashing compilation with "Runaway argument... File
    ended while scanning... Emergency stop." (app.ai.text_sanitize's
    <think>-stripping is a backstop for whatever still slips through --
    this is the actual fix: give a reasoning model enough room to finish
    thinking AND answer, so there's nothing truncated to strip.)

    reasoning_tokens/reasoning_ctx should be generous, not tight -- a
    wasted budget only costs a little extra time; an exhausted one
    crashes the whole document. Non-reasoning models are unaffected
    (same base_tokens/base_ctx as before this existed).
    """
    from app.ai.model_router import model_router
    profile = model_router.detect_profile(model_name or "")
    if profile.reasoning_capable:
        return reasoning_tokens, reasoning_ctx
    return base_tokens, base_ctx


def _get_rules(kg: dict) -> dict:
    """Extract LLM rules or return empty dict."""
    return kg.get("llm_extracted_rules", {})


def _escape_latex_text(text: str) -> str:
    """Minimal LaTeX special-character escaping for raw fallback text
    (Ollama unavailable/failed/hallucinated, so this is going into the
    document completely unprocessed). Without this, a perfectly ordinary
    "&"/"%"/"_" in an email address or department name -- e.g.
    nomails1337@gmail.com already needs its "_" escaped the moment one
    appears -- breaks compilation outright.
    """
    if not text:
        return ""
    for ch, esc in (('\\', '\\textbackslash{}'), ('&', '\\&'), ('%', '\\%'),
                     ('#', '\\#'), ('_', '\\_'), ('{', '\\{'), ('}', '\\}'),
                     ('~', '\\textasciitilde{}'), ('^', '\\textasciicircum{}')):
        text = text.replace(ch, esc)
    return text


def _safe_command_arg(text: str) -> str:
    """Make raw text safe to sit inside a LaTeX command's {...} argument as
    a last-resort fallback -- e.g. \\author{...} or \\affiliation{...}.
    Unlike an environment (\\begin{abstract}...\\end{abstract}), a command
    ARGUMENT cannot contain a blank-line paragraph break; extraction
    commonly hands back multiple authors/departments/affiliations already
    joined with blank lines (mirroring how other multi-item content is
    joined elsewhere in this pipeline), and substituting that directly
    into \\author{{blob}} produced exactly "Paragraph ended before
    \\affiliation was complete." Collapses blank-line breaks into an
    explicit, valid LaTeX line break instead of leaving them as literal
    blank lines, then applies the same special-character escaping.
    """
    if not text:
        return ""
    # Escape each blank-line-separated segment BEFORE joining them with the
    # literal LaTeX line-break marker -- escaping the other way around
    # (join first, escape the whole result after) would also catch and
    # mangle the "\\" marker just inserted, since _escape_latex_text has no
    # way to tell it apart from a stray backslash in the original text.
    segments = re.split(r'\n\s*\n+', text.strip())
    escaped_segments = []
    for seg in segments:
        seg = re.sub(r'\s*\n\s*', ' ', seg)  # remaining single newlines -> space
        escaped_segments.append(_escape_latex_text(seg))
    return ' \\\\ '.join(escaped_segments)



# Commands that may legitimately sit at the TOP LEVEL of a title/author
# answer. Anything else found outside a brace group is dropped: an unknown
# command there is at best a formatting macro (\textbf) that typesets in the
# preamble -- "Missing \begin{document}" -- and at worst prose-embedded LaTeX.
_TITLE_TOPLEVEL = frozenset({"title", "subtitle", "shorttitle", "titlerunning"})
_AUTHOR_TOPLEVEL = frozenset({
    "author", "affiliation", "affil", "address", "email", "ead", "orcid",
    "inst", "institute", "and", "thanks", "authornote", "authornotemark",
    "additionalaffiliation", "corref", "cortext", "fnref", "fntext",
    "IEEEauthorblockN", "IEEEauthorblockA", "correspondingauthor",
    "authorrunning",
})
_ARGLESS_OK = frozenset({"and", "correspondingauthor"})
_CMD_RE = re.compile(r"\\([A-Za-z@]+)\*?")


def _skip_group(text: str, i: int, opener: str, closer: str) -> int:
    """Index just past the group opened at text[i], or -1 if it never closes.
    Escape- and comment-aware, so \\} and '%...}' don't end it early."""
    depth, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "%" and opener == "{":
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return -1


def _extract_preamble_commands(text: str, allowed: frozenset) -> str:
    """Keep only whitelisted top-level commands (with their [..]/{..} args).

    Reasoning models reliably wrap the answer in explanation even when told
    not to -- observed verbatim from deepseek-r1:

        The LaTeX code formatted according to the specified rules is:

        \\title{...}
        This ensures only the exact content of the title is included ...}

    Every word of that went straight into the PREAMBLE. Prose before
    \\begin{document} is fatal on its own, and the stray '}' ending that
    explanation unbalanced the preamble -- which on the Revista CUCEI template
    surfaced as "1 unclosed '{' (first opened at line 30: '\\chead[C]{')". The
    validators passed it: braces roughly balanced, and prose contains no
    forbidden command. Extracting the commands themselves makes the chatter
    irrelevant instead of trying to recognise every phrasing of it.
    """
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "%":
            nl = text.find("\n", i)
            i = n if nl == -1 else nl + 1
            continue
        if ch == "\\" and i + 1 < n and text[i + 1].isalpha():
            m = _CMD_RE.match(text, i)
            name, j = m.group(1), m.end()
            has_arg = False
            while True:
                k = j
                while k < n and text[k] in " \t":
                    k += 1
                if k < n and text[k] in "[{":
                    end = _skip_group(text, k, text[k], "]" if text[k] == "[" else "}")
                    if end == -1:
                        # Unclosed argument: keep it so the balance check
                        # below rejects the answer, rather than silently
                        # truncating it into something that looks valid.
                        j, has_arg = n, True
                        break
                    j, has_arg = end, has_arg or text[k] == "{"
                    continue
                break
            if name in allowed and (has_arg or name in _ARGLESS_OK):
                out.append(text[i:j].strip())
            i = j
            continue
        i += 1
    return "\n".join(out)


# Commands an author block may contain INSIDE its arguments -- names,
# affiliations, contact details, and plain text formatting. Unknown commands
# are rejected rather than guessed at: deepseek-r1 produced
# "\textit{\nomails1337@gmail.com}", an email address with a stray backslash,
# which is an undefined control sequence and a failed build.
_AUTHOR_INNER_OK = _AUTHOR_TOPLEVEL | frozenset({
    "textit", "textbf", "emph", "textsc", "textrm", "textsf", "texttt",
    "textsuperscript", "textsubscript", "mbox", "url", "href", "orcidlink",
    "small", "footnotesize", "normalsize", "large", "itshape", "bfseries",
    "upshape", "rmfamily", "sffamily", "ttfamily",
    "institution", "department", "streetaddress", "city", "state", "country",
    "postcode", "fnm", "sur", "spfx", "orgname", "orgdiv", "orgaddress",
    "street", "name", "tabular", "begin", "end", "centering", "newline",
    "hspace", "vspace", "quad", "qquad", "textendash", "textemdash",
})


def _author_block_sane(text: str) -> bool:
    """Reject author markup that is balanced but still can't compile.

    Observed from deepseek-r1 on the Revista template:

        \author[Priyanshu Tiwari 1 , ...] {
            \textit{Priyanshu Tiwari} & Sir M. Visvesvaraya ... \\
            \textit{Himanshu Tiwari} & 2 , \textit{\nomails1337@gmail.com} \\

    Braces balance, no forbidden environment, so every other check passed it
    -- yet '&' outside a tabular is a misplaced alignment tab, and
    \nomails1337 is undefined. (The [..] option is left alone: elsarticle and
    sn-jnl genuinely take one; only the classes that don't will object.)
    """
    code = re.sub(r"(?<!\\)%.*", "", text)
    for name in re.findall(r"\\([A-Za-z@]+)", code):
        if name not in _AUTHOR_INNER_OK:
            return False
    # '&' is only legal inside a tabular-like environment.
    outside = re.sub(r"\\begin\{tabular\*?\}[\s\S]*?\\end\{tabular\*?\}", "", code)
    return re.search(r"(?<!\\)&", outside) is None


async def verify_title_format(title: str, kg: dict, model_name: str | None = None) -> str:
    rules = _get_rules(kg).get("heading_styles", "Use standard \\title{}")
    system = f"""You are a LaTeX Title Formatting Agent.
Your job is to format the provided paper title according to these specific template rules: {rules}
Return ONLY the exact LaTeX code for the title (e.g. \\title{{My Title}}). Do not include any explanations or markdown blocks."""
    
    provider = OllamaProvider()
    if not await provider.is_available():
        return f"\\title{{{_safe_command_arg(title)}}}"

    try:
        max_tokens, num_ctx = _model_tier_budget(model_name, base_tokens=200, reasoning_tokens=1500)
        response = await provider.generate(prompt=title, system_prompt=system, temperature=0.1, max_tokens=max_tokens, num_ctx=num_ctx, model_name=model_name)
        # Clean (incl. stripping any <think> reasoning block) BEFORE the
        # hallucination check, not after -- checking the raw response risks
        # a reasoning model's chain-of-thought prose (which can easily have
        # its own, unrelated brace usage) skewing the balance check one way
        # or the other relative to what actually gets returned.
        cleaned = _extract_preamble_commands(_clean_latex(response), _TITLE_TOPLEVEL)
        if cleaned.count("\\title") != 1:
            logger.warning("Title agent returned no single \\title{...} command. Falling back to raw text.")
            return f"\\title{{{_safe_command_arg(title)}}}"
        if _is_hallucinated(cleaned, title):
            logger.warning("Title agent hallucinated. Falling back to raw text.")
            return f"\\title{{{_safe_command_arg(title)}}}"
        if not _is_preamble_safe(cleaned):
            logger.warning(
                "Title agent returned content that is not valid in a preamble "
                "(environment, \\usepackage, or unbalanced math delimiters). "
                "Falling back to raw text."
            )
            return f"\\title{{{_safe_command_arg(title)}}}"
        return cleaned
    except Exception as e:
        logger.warning(f"Title agent failed: {e}")
        return f"\\title{{{_safe_command_arg(title)}}}"


async def verify_author_format(authors: str, kg: dict, model_name: str | None = None) -> str:
    rules = _get_rules(kg).get("author_block_structure", "Use standard \\author{}")
    affil_rules = _get_rules(kg).get("affiliation_formatting", "")
    system = f"""You are a LaTeX Author Formatting Agent.
Your job is to format the provided author list into valid LaTeX according to these template rules:
Author Rules: {rules}
Affiliation Rules: {affil_rules}
Return ONLY the exact LaTeX code (e.g. \\author{{...}} or \\IEEEauthorblockN{{...}}). Do not include explanations."""
    
    provider = OllamaProvider()
    if not await provider.is_available():
        return f"\\author{{{_safe_command_arg(authors)}}}"

    try:
        max_tokens, num_ctx = _model_tier_budget(model_name, base_tokens=500, reasoning_tokens=2500)
        response = await provider.generate(prompt=authors, system_prompt=system, temperature=0.1, max_tokens=max_tokens, num_ctx=num_ctx, model_name=model_name)
        # Clean (incl. stripping any <think> reasoning block) BEFORE the
        # hallucination check -- see verify_title_format for why.
        cleaned = _extract_preamble_commands(_clean_latex(response), _AUTHOR_TOPLEVEL)
        if "\\author" not in cleaned:
            logger.warning("Author agent returned no \\author command. Falling back to raw text.")
            return f"\\author{{{_safe_command_arg(authors)}}}"
        if not _author_block_sane(cleaned):
            logger.warning(
                "Author agent returned markup that cannot compile (an '&' outside a "
                "tabular, or an unknown command). Falling back to raw text."
            )
            return f"\\author{{{_safe_command_arg(authors)}}}"
        if _is_hallucinated(cleaned, authors):
            logger.warning("Author agent hallucinated. Falling back to raw text.")
            return f"\\author{{{_safe_command_arg(authors)}}}"
        if not _is_preamble_safe(cleaned):
            logger.warning(
                "Author agent returned content that is not valid in a preamble "
                "(environment, \\usepackage, or unbalanced math delimiters). "
                "Falling back to raw text."
            )
            return f"\\author{{{_safe_command_arg(authors)}}}"
        return cleaned
    except Exception as e:
        logger.warning(f"Author agent failed: {e}")
        return f"\\author{{{_safe_command_arg(authors)}}}"


async def verify_abstract_format(abstract: str, kg: dict, model_name: str | None = None) -> str:
    rules = _get_rules(kg).get("abstract_rules", "Use standard \\begin{abstract}...\\end{abstract}")
    system = f"""You are a LaTeX Abstract Formatting Agent.
Format the provided abstract text according to these template rules: {rules}
Return ONLY the exact LaTeX code including the abstract environment. Do not include explanations."""
    
    provider = OllamaProvider()
    # \begin{abstract}...\end{abstract} is an ENVIRONMENT, not a command
    # argument -- a blank-line paragraph break inside it is structurally
    # fine (unlike \author{}/\title{}), so only special-character escaping
    # is needed here, via _escape_latex_text rather than _safe_command_arg.
    if not await provider.is_available():
        return f"\\begin{{abstract}}\n{_escape_latex_text(abstract)}\n\\end{{abstract}}"

    try:
        max_tokens, num_ctx = _model_tier_budget(model_name, base_tokens=1000, reasoning_tokens=4000)
        response = await provider.generate(prompt=abstract, system_prompt=system, temperature=0.1, max_tokens=max_tokens, num_ctx=num_ctx, model_name=model_name)
        # Clean (incl. stripping any <think> reasoning block) BEFORE the
        # hallucination check -- see verify_title_format for why.
        cleaned = _clean_latex(response)
        # Same chatter problem as the title/author agents: a reasoning model
        # returns "Here is the formatted abstract:\n\\begin{abstract}...\\end{abstract}
        # This keeps it concise." and all of it used to become abstract text.
        # When the environment is present, keep exactly that span.
        _ab = re.search(r"\\begin\{abstract\}[\s\S]*\\end\{abstract\}", cleaned)
        if _ab:
            cleaned = _ab.group(0)
        if _is_hallucinated(cleaned, abstract):
            logger.warning("Abstract agent hallucinated. Falling back to raw text.")
            return f"\\begin{{abstract}}\n{_escape_latex_text(abstract)}\n\\end{{abstract}}"
        if not _envs_balanced(cleaned):
            logger.warning(
                "Abstract agent left an environment unclosed (e.g. \\begin{abstract} "
                "with no \\end{abstract}) -- everything after it would be swallowed "
                "into that environment. Falling back to raw text."
            )
            return f"\\begin{{abstract}}\n{_escape_latex_text(abstract)}\n\\end{{abstract}}"
        return cleaned
    except Exception as e:
        logger.warning(f"Abstract agent failed: {e}")
        return f"\\begin{{abstract}}\n{_escape_latex_text(abstract)}\n\\end{{abstract}}"


_SYNTHESIS_SPECS = {
    "keywords": (
        "4-6 comma-separated index terms drawn strictly from the paper's own "
        "subject matter. Output ONLY the terms themselves, comma-separated, "
        "with no heading, no LaTeX environment and no trailing period."
    ),
    "abstract": (
        "a single-paragraph abstract of 120-200 words summarising the paper's "
        "problem, method, and findings. Output ONLY the paragraph text, with "
        "no heading and no LaTeX environment."
    ),
}


async def synthesize_missing_element(
    element: str, context: str, kg: dict, model_name: str | None = None
) -> str | None:
    """Write a front-matter element the TEMPLATE requires but the source
    document never provided (e.g. an uploaded manuscript with no keywords
    line being fitted into a template whose class mandates one).

    Only ever called when the element is genuinely absent -- it never
    overwrites or "improves" something the author actually wrote. Returns
    None if the model is unavailable or its answer looks unusable, so the
    caller can simply carry on without the element rather than emit a
    fabricated-looking or malformed block.
    """
    spec = _SYNTHESIS_SPECS.get(element)
    if not spec or not context.strip():
        return None

    system = (
        f"You are writing the missing {element} for an academic paper that is "
        f"being typeset into a journal template which requires one.\n"
        f"Produce {spec}\n"
        f"Base it ONLY on the provided paper content. Do not invent results, "
        f"numbers, or claims that are not present. No preamble, no explanation."
    )

    provider = OllamaProvider()
    if not await provider.is_available():
        return None
    try:
        max_tokens, num_ctx = _model_tier_budget(model_name, base_tokens=600, reasoning_tokens=3000)
        response = await provider.generate(
            prompt=context[:8000],
            system_prompt=system,
            temperature=0.2,
            max_tokens=max_tokens,
            num_ctx=num_ctx,
            model_name=model_name,
        )
        cleaned = _clean_latex(response)
        # A synthesized element is optional by definition, so anything that
        # comes back empty, prompt-bleed, or implausibly long for its kind
        # is discarded rather than risked in the document.
        if not cleaned or _is_hallucinated(cleaned):
            return None
        if element == "keywords" and len(cleaned) > 300:
            return None
        return _escape_latex_text(cleaned) if element == "keywords" else cleaned
    except Exception as e:
        logger.warning(f"Synthesis agent failed for '{element}': {e}")
        return None


async def format_section(section_title: str, section_content: str, kg: dict, model_name: str | None = None) -> str:
    """Reformat one section's PROSE only.

    This used to also ask the model to produce the section's own
    \\section{}/\\subsection{} heading (per a "Heading Rules" instruction)
    -- but _build_body_sections ALWAYS adds that heading itself,
    deterministically, for every section, regardless of what's in the
    content it's given. The result was a duplicated heading in the final
    document for every AI-formatted custom-template section. It also had
    no instruction at all about figures/tables/equations, unlike the
    built-in-template prompts -- so nothing stopped the model (especially
    a thorough reasoning model) from rewording or dropping an existing
    "Figure N"/"Table N" mention while reformatting a paragraph, which is
    exactly the text _build_body_sections's placement step searches for to
    know where to insert the real figure/table. When that search finds
    nothing, every figure/table/equation falls through to the
    end-of-document fallback instead of being interleaved where it
    belongs -- this is what "images/tables going to last" in custom
    templates traces back to. Both are fixed the same way the built-in
    Springer prompt already was: narrow this agent's job to prose only,
    and tell it explicitly to leave existing figure/table/equation
    mentions untouched.
    """
    font_rules = _get_rules(kg).get("font_specifications", "")
    system = f"""You are a LaTeX prose formatting agent. Your only job is to reformat the given section's body text into clean LaTeX prose, following this style guidance: {font_rules}

Do NOT include a \\section{{}}, \\subsection{{}}, or any other heading command in your output -- the heading is added automatically elsewhere. Output ONLY the body text.
Do NOT create \\begin{{figure}}, \\begin{{table}}, or \\begin{{equation}} blocks. A separate, deterministic step places every figure, table, and equation automatically after you finish, using the real extracted image/table/equation data -- never anything you produce.
Do NOT remove, rewrite, or reword any existing "Figure N" / "Table N" / "Eq. N" mention in the text -- leave every such mention exactly as it is, verbatim. That deterministic placement step depends on finding that exact text to know where each figure/table belongs; rewording it (even just paraphrasing "as shown in Figure 1") is what causes figures and tables to end up dumped at the end of the document instead of next to the text that discusses them.
Return ONLY the formatted LaTeX body text. Do not include \\begin{{document}} or explanations."""

    provider = OllamaProvider()
    if not await provider.is_available():
        return _escape_latex_text(section_content)

    prompt = f"This is the '{section_title}' section. Content:\n{section_content}"
    try:
        max_tokens, num_ctx = _model_tier_budget(model_name, base_tokens=3000, reasoning_tokens=8000)
        response = await provider.generate(prompt=prompt, system_prompt=system, temperature=0.1, max_tokens=max_tokens, num_ctx=num_ctx, model_name=model_name)
        # Clean (incl. stripping any <think> reasoning block) BEFORE all
        # three content checks -- see verify_title_format for why; a
        # reasoning model's chain-of-thought could otherwise, by
        # coincidence, contain its own brace/media-construct-looking text
        # that doesn't reflect what the cleaned answer actually is.
        cleaned = _clean_latex(response)
        if _is_hallucinated(cleaned, section_content):
            logger.warning("Section agent hallucinated. Falling back to raw text.")
            return _escape_latex_text(section_content)
        if _has_forbidden_media_construct(cleaned):
            logger.warning("Section agent invented a figure/table/equation block despite instructions not to. Falling back to raw text so existing Figure/Table mentions are preserved.")
            return _escape_latex_text(section_content)
        if not _media_mentions_preserved(section_content, cleaned):
            logger.warning("Section agent altered or removed an existing Figure/Table/Eq mention despite instructions not to. Falling back to raw text.")
            return _escape_latex_text(section_content)
        if not _envs_balanced(cleaned):
            logger.warning(
                "Section agent left an environment unclosed -- every following "
                "section would be swallowed into it. Falling back to raw text."
            )
            return _escape_latex_text(section_content)
        if not _math_delims_balanced(cleaned):
            logger.warning(
                "Section agent left a $ or $$ unpaired -- math mode would run on "
                "into the rest of the document. Falling back to raw text."
            )
            return _escape_latex_text(section_content)
        if not _body_structure_safe(cleaned):
            logger.warning(
                "Section agent used an environment body text can't (or an \\item "
                "outside any list). Falling back to raw text for this section."
            )
            return _escape_latex_text(section_content)
        return cleaned
    except Exception as e:
        logger.warning(f"Section agent failed: {e}")
        return _escape_latex_text(section_content)


_BATCH_MARKER_RE = re.compile(r'^@@SECTION_(\d+)@@[ \t]*$', re.MULTILINE)


def _split_batch_response(response: str, expected_count: int) -> list[str] | None:
    """Split a format_sections_batch response on its @@SECTION_n@@ markers.

    Returns None (triggering a whole-batch fallback) if the markers don't
    come back as exactly 1..expected_count in order -- a model that merges,
    drops, reorders, or renumbers sections here can't be safely mapped back
    to the right original section, so there is no safe partial parse.
    """
    matches = list(_BATCH_MARKER_RE.finditer(response))
    if [int(m.group(1)) for m in matches] != list(range(1, expected_count + 1)):
        return None
    pieces = []
    for idx, m in enumerate(matches):
        start = m.end()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(response)
        pieces.append(response[start:end].strip())
    return pieces


async def format_sections_batch(
    sections: list[tuple[str, str]],
    kg: dict,
    model_name: str | None = None,
    max_tokens: int = 4000,
    num_ctx: int = 16384,
) -> list[str]:
    """Reformat several SHORT sections' prose in ONE Ollama call instead of
    one call per section.

    Exists because a reasoning model (deepseek-r1 and similar) pays its
    full chain-of-thought "thinking" overhead on every call it receives,
    almost regardless of how little content that call has to reformat -- on
    a document with many short/heading-only subsections, one-call-per-
    section means paying that fixed cost dozens of times over for a
    handful of sentences each. Batching amortizes it across several
    sections per call. The caller (api/v1/latex.py) is expected to only
    route genuinely SHORT sections here (see BATCH_ELIGIBLE_MAX_CHARS) --
    a long, substantive section should keep going through format_section()
    alone, so it still gets the model's full attention and output budget
    where reformatting quality matters most.

    Same safety contract as format_section: every returned string is
    already LaTeX-safe (genuinely reformatted, or the original content run
    through _escape_latex_text), one entry per input section in the same
    order. Validation is per-item (same checks format_section uses), so one
    bad section in the batch falls back on its own -- it never has to
    discard the whole batch's worth of otherwise-good work. The whole batch
    only falls back together if the response can't be split at all (see
    _split_batch_response), since then there is no reliable way to tell
    which piece belongs to which section.
    """
    if not sections:
        return []
    if len(sections) == 1:
        title, content = sections[0]
        return [await format_section(title, content, kg, model_name)]

    fallback = [_escape_latex_text(content) for _, content in sections]

    provider = OllamaProvider()
    if not await provider.is_available():
        return fallback

    font_rules = _get_rules(kg).get("font_specifications", "")
    system = f"""You are a LaTeX prose formatting agent. You will be given {len(sections)} short sections, each introduced by its own "@@SECTION_n@@" marker line. Reformat EACH section's body text into clean LaTeX prose independently, following this style guidance: {font_rules}

Do NOT include a \\section{{}}, \\subsection{{}}, or any other heading command in your output -- headings are added automatically elsewhere. Output ONLY the body text for each section.
Do NOT create \\begin{{figure}}, \\begin{{table}}, or \\begin{{equation}} blocks. A separate, deterministic step places every figure, table, and equation automatically afterward, using the real extracted data -- never anything you produce.
Do NOT remove, rewrite, or reword any existing "Figure N" / "Table N" / "Eq. N" mention in any section -- leave every such mention exactly as it is, verbatim.

OUTPUT FORMAT -- mandatory, this is parsed mechanically:
Reproduce each "@@SECTION_n@@" marker EXACTLY as given, alone on its own line, immediately followed by that section's reformatted text and nothing else. Return all {len(sections)} sections, in the same order 1 to {len(sections)}, with no text before, between, or after them. Never merge two sections together or skip one."""

    prompt = "\n\n".join(
        f"@@SECTION_{i}@@\n[{title}]\n{content}"
        for i, (title, content) in enumerate(sections, start=1)
    )

    try:
        response = await provider.generate(
            prompt=prompt, system_prompt=system, temperature=0.1,
            max_tokens=max_tokens, model_name=model_name, num_ctx=num_ctx,
        )
        pieces = _split_batch_response(response, len(sections))
        if pieces is None:
            found = len(_BATCH_MARKER_RE.findall(response))
            logger.warning(f"Batch section formatting returned {found} usable markers, expected {len(sections)} -- falling back to raw text for the whole batch.")
            return fallback

        results = []
        for (title, content), piece in zip(sections, pieces):
            cleaned = _clean_latex(piece)
            if (
                _is_hallucinated(cleaned, content)
                or _has_forbidden_media_construct(cleaned)
                or not _media_mentions_preserved(content, cleaned)
                or not _envs_balanced(cleaned)
                or not _math_delims_balanced(cleaned)
                or not _body_structure_safe(cleaned)
            ):
                results.append(_escape_latex_text(content))
            else:
                results.append(cleaned)
        return results
    except Exception as e:
        logger.warning(f"Batch section formatting failed: {e}")
        return fallback


async def format_references(references: str, kg: dict, model_name: str | None = None) -> str:
    rules = _get_rules(kg).get("reference_formatting", "Use standard \\begin{thebibliography}{10}")
    system = f"""You are a LaTeX Reference Formatting Agent.
Format the provided list of references into a LaTeX bibliography according to these rules: {rules}
Return ONLY the exact LaTeX code (usually \\begin{{thebibliography}}...\\end{{thebibliography}}). Do not include explanations."""
    
    provider = OllamaProvider()
    if not await provider.is_available():
        from app.agents.reference_agent import reference_agent
        return f"\\begin{{thebibliography}}{{10}}\n{reference_agent.process_references(references)}\n\\end{{thebibliography}}"
        
    try:
        max_tokens, num_ctx = _model_tier_budget(model_name, base_tokens=2000, reasoning_tokens=6000)
        response = await provider.generate(prompt=references, system_prompt=system, temperature=0.1, max_tokens=max_tokens, num_ctx=num_ctx, model_name=model_name)
        # Clean (incl. stripping any <think> reasoning block) BEFORE the
        # hallucination check -- see verify_title_format for why.
        cleaned = _clean_latex(response)
        if _is_hallucinated(cleaned, references):
            logger.warning("Reference agent hallucinated. Falling back to raw text.")
            from app.agents.reference_agent import reference_agent
            return f"\\begin{{thebibliography}}{{10}}\n{reference_agent.process_references(references)}\n\\end{{thebibliography}}"
        return cleaned
    except Exception as e:
        logger.warning(f"Reference agent failed: {e}")
        from app.agents.reference_agent import reference_agent
        return f"\\begin{{thebibliography}}{{10}}\n{reference_agent.process_references(references)}\n\\end{{thebibliography}}"


_FORBIDDEN_SECTION_CONSTRUCTS = (
    "\\begin{figure}", "\\begin{figure*}", "\\begin{table}", "\\begin{table*}",
    "\\begin{equation}", "\\begin{tabular}", "\\includegraphics",
)


_MEDIA_MENTION_RE = re.compile(
    r'(?:fig\.?|figure)\s*~?\s*\d+|\btable\s*~?\s*(?:\d+|[IVXLCDM]+)\b|(?:eq\.?|equation)\s*~?\s*\(?\d+\)?',
    re.IGNORECASE,
)


def _media_mentions_preserved(original: str, response: str) -> bool:
    """True if every "Figure N"/"Table N"/"Eq. N" mention found in the
    original section text still appears, verbatim, in the reformatted
    response. _build_body_sections's placement step depends on finding
    these exact substrings to know where each real figure/table/equation
    belongs. A model can comply with "don't invent \\begin{figure}
    blocks" while still silently rewording a mention, or "helpfully"
    wrapping it in its own \\ref{} command pointing at a label that
    doesn't actually exist anywhere in the document (it has no way to
    know the real one) -- directly observed both. Either one breaks the
    same downstream detection just as thoroughly as inventing a whole
    block does, so this checks for exact substring survival rather than
    trusting the model complied.
    """
    return all(m in response for m in _MEDIA_MENTION_RE.findall(original))


def _has_forbidden_media_construct(text: str) -> bool:
    """True if a section-reformat response invented its own figure/table/
    equation block despite being told not to. Prompt instructions alone
    turned out not to be reliable -- directly observed a model produce
    \\includegraphics and a fabricated \\begin{tabular} (with invented
    numbers, nowhere in the source) instead of leaving the original
    "Figure 1"/"Table 1" text mention alone, despite the system prompt
    explicitly saying not to. This is the deterministic backstop: reject
    the response outright regardless of what the model was told, rather
    than trust it was followed.
    """
    return any(c in text for c in _FORBIDDEN_SECTION_CONSTRUCTS)


_PREAMBLE_FORBIDDEN_RE = re.compile(
    r'\\(?:begin|end)\{(?:itemize|enumerate|description|document|abstract|figure|table|tabular|equation|center|quote|verbatim)\*?\}'
    r'|\\(?:usepackage|documentclass|input|include|newcommand|renewcommand)\b'
)


def _is_preamble_safe(text: str) -> bool:
    """True if `text` is safe to substitute into a template's PREAMBLE --
    i.e. into \\title{...} / \\author{...}, which sit before
    \\begin{document}.

    Body-reformatting output only has to be valid LaTeX; preamble output
    has a much narrower contract, and nothing was checking it. A small
    model handed "format this author list" returned an itemize list with
    stray math delimiters and a \\usepackage line:

        $\\begin{itemize}
            $\\item \\author{A. Author}$
        \\end{itemize}$
        \\usepackage{graphicx}

    which passed every existing gate -- it is long enough, has balanced
    braces, isn't a refusal, and has only one itemize -- and went straight
    into the preamble, where LaTeX reported "Missing \\begin{document}"
    (typeset material before the document body), "Missing $ inserted"
    (odd number of delimiters) and "Missing \\endgroup inserted" (the
    unclosed group), producing no PDF. Reproduced on two real templates.

    Rejects, specifically: any list/float/document-structure environment
    (an author block is never one), any preamble-structural command the
    agent has no business emitting, and an odd number of unescaped '$'
    (guaranteed runaway math mode). Callers fall back to their own safely
    escaped raw text, which is always preamble-valid.
    """
    if not text:
        return False
    if _PREAMBLE_FORBIDDEN_RE.search(text):
        return False
    # Unescaped '$' must pair up; an odd count always leaves math mode open.
    if len(re.findall(r'(?<!\\)\$', text)) % 2 != 0:
        return False
    # A bare '#' is a macro PARAMETER token, legal only inside a \def body.
    # Publisher classes build \title/\author out of internal \def-like
    # machinery, so one that reaches them aborts the run deep inside the
    # class with a message naming a macro the user has never heard of --
    # observed as "Illegal parameter number in definition of \__info_au:"
    # from cas-sc.cls, with no hint that an author name was the cause.
    # An author or title legitimately containing a hash would be written
    # "\#", which this allows.
    if re.search(r'(?<!\\)#', text):
        return False
    return True


_ENV_TOKEN_RE = re.compile(r'\\(begin|end)\{(\w+\*?)\}')



# Environments a reformatted body section may legitimately contain. Anything
# else is either class-specific (beamer's "block", only defined in slides) or
# invented outright -- both observed from deepseek-r1, including
# "\begin{title cmd}", a name with a space in it. Each one is fatal at
# compile time ("Environment ... undefined"), and until now it cost the AI
# formatting of the ENTIRE document at the compile gate instead of just the
# one section that produced it. Figures/tables are policed separately by
# _has_forbidden_media_construct.
_BODY_SAFE_ENVS = frozenset({
    "itemize", "enumerate", "description",
    "equation", "equation*", "align", "align*", "gather", "gather*",
    "multline", "multline*", "split", "aligned", "cases", "array",
    "matrix", "pmatrix", "bmatrix", "vmatrix",
    "quote", "quotation", "center", "flushleft", "flushright", "verbatim",
})
_LIST_ENVS = frozenset({"itemize", "enumerate", "description"})
_ENV_OR_ITEM_RE = re.compile(r"\\(begin|end)\{([^}]*)\}|\\item\b")


def _body_structure_safe(text: str) -> bool:
    """False if the text uses an environment body text can't, or an \\item
    outside every list ("Lonely \\item--perhaps a missing list environment")."""
    code = re.sub(r"(?<!\\)%.*", "", text)
    list_depth = 0
    for m in _ENV_OR_ITEM_RE.finditer(code):
        kind, env = m.group(1), m.group(2)
        if kind is None:  # \item
            if list_depth == 0:
                return False
            continue
        if env not in _BODY_SAFE_ENVS:
            return False
        if env in _LIST_ENVS:
            list_depth += 1 if kind == "begin" else -1
            list_depth = max(list_depth, 0)
    return True


def _math_delims_balanced(text: str) -> bool:
    """True if $$...$$ and $...$ pair up (ignoring escaped \$ and comments).

    An unpaired $$ leaves display math open, and TeX then meets the next blank
    line inside it: "Missing $ inserted / Display math should end with $$".
    Confirmed from deepseek-r1 formatting a methods section -- it opened $$
    for a formula and never closed it. Rejecting the one section keeps every
    other section's AI formatting; without this the compile gate had to throw
    away the AI output for the WHOLE document to recover.
    """
    code = re.sub(r"(?<!\\)%.*", "", text)
    code = code.replace("\\$", "")
    if code.count("$$") % 2:
        return False
    return code.replace("$$", "").count("$") % 2 == 0


def _envs_balanced(text: str) -> bool:
    """True if every \\begin{X} in `text` is closed by a matching \\end{X},
    in order.

    _braces_balanced only checks { }, which says nothing about environment
    pairing -- an agent can return perfectly balanced braces while leaving
    an environment wide open. Directly observed: the abstract agent
    returned "\\begin{abstract}<text>" with no \\end{abstract}, so the
    following \\section landed inside the abstract and LaTeX died with
    "Not in outer par mode" / "Undefined control sequence". Worse, the
    compile-time repair in api/v1/latex.py can only fix that by appending
    the missing \\end before \\end{document}, which makes the abstract
    swallow the entire paper -- it compiles, but the output is wrong.
    Catching it here instead lets the caller fall back to its own safely
    escaped raw text, which is always balanced.
    """
    stack: list[str] = []
    for kind, env in _ENV_TOKEN_RE.findall(text or ""):
        if kind == "begin":
            stack.append(env)
        elif stack and stack[-1] == env:
            stack.pop()
        else:
            return False  # closes something that isn't open, or wrong order
    return not stack


def _is_hallucinated(text: str, original: str = "") -> bool:
    """Detect if the LLM output is unusable — empty or truncated (a small
    model silently failing or giving up partway through an instruction is
    common, and either would otherwise overwrite real content with a blank
    or a stub), prompt bleed, or a repetitive loop.

    `original` is the source text the model was asked to reformat — a
    faithful reformat should land in the same ballpark length. Pass it
    whenever available so a response that's merely a short truncated
    fragment (not empty, so a length-only check would miss it) is also
    caught, instead of silently replacing the real content.
    """
    if not text or len(text.strip()) < 5:
        return True
    if original and len(original.strip()) > 20 and len(text.strip()) < len(original.strip()) * 0.5:
        return True
    if "You are a LaTeX" in text or "Formatting Agent" in text:
        return True
    if text.count("\\begin{itemize}") > 5 or text.count("\\begin{enumerate}") > 5:
        return True
    if _REFUSAL_OR_PLACEHOLDER_RE.search(text):
        # The model answered ABOUT the task instead of doing it -- "I'm
        # sorry, but I cannot proceed further without additional details
        # about the experimental_setup section..." and "[The formatted
        # content will appear here]" both reached a real generated paper
        # and were typeset into the PDF as if they were the author's own
        # prose. Falling back to the source text is always better than
        # publishing the model's apology.
        return True
    if not _braces_balanced(text):
        # An unbalanced brace is unconditionally fatal once this text is
        # substituted into a template command argument: the class's
        # \IEEEtitleabstractindextext{...} wrapper (and any equivalent)
        # then runs away to end-of-file looking for its closing brace,
        # producing "File ended while scanning use of ..." / "Emergency
        # stop" and no PDF at all. Observed on a real generated abstract.
        # Treat it as unusable so the caller falls back to the safely
        # escaped source text instead.
        return True
    return False


# Phrases that mean the model talked ABOUT the task instead of performing
# it. All of these were observed verbatim inside a generated paper.
_REFUSAL_OR_PLACEHOLDER_RE = re.compile(
    r"(?i)("
    r"i'?m sorry|i am sorry|i cannot|i can'?t\b|as an ai\b|"
    r"please provide|provide the specific content|"
    r"without additional details|"
    r"\[the formatted content|\[insert |\[your .{0,30}here\]|"
    r"content follows below|will appear here"
    r")"
)


def _braces_balanced(text: str) -> bool:
    """True if { and } pair up, ignoring escaped \\{ and \\} and anything
    after a comment character."""
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            i += 2  # skip any escaped char, including \{ and \}
            continue
        if ch == "%":
            nl = text.find("\n", i)
            if nl == -1:
                break
            i = nl + 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
        i += 1
    return depth == 0

def _clean_latex(text: str) -> str:
    """Remove markdown formatting and conversational filler from an LLM
    response before it goes into the document. This used to only strip a
    code fence when the response STARTED with one and had no filler-line
    detection at all -- a response like "Here is the formatted LaTeX code
    for your abstract:\\n\\n```\\n...\\n```" (the model narrating its
    output instead of just returning it, common enough that
    api/v1/latex.py's per-section pipeline already had to guard against
    it) sailed straight through untouched and landed verbatim inside
    \\begin{abstract}...\\end{abstract} in a real compiled document.
    Reuses that same, more thoroughly-tested cleanup via
    clean_llm_latex_response rather than re-solving it here independently
    a second time, which is how the two drifted apart in the first place.
    """
    text = clean_llm_latex_response(text)

    # Strip \begin{document} and \end{document} as they should never be generated by section agents
    text = re.sub(r'\\begin\{document\}', '', text)
    text = re.sub(r'\\end\{document\}', '', text)

    return text.strip()
