"""LaTeX generation, compilation, and OCR endpoints."""

import json

from fastapi import APIRouter, Depends, Body, File, UploadFile, Form
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.db import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.models.generated_latex import GeneratedLatex
from app.models.template import Template
from sqlalchemy.future import select
from app.schemas.latex import (
    GenerateLatexRequest,
    GenerateTemplateRequest,
    CompileRequest,
    CompileResponse,
    GeneratedLatexResponse,
    GenerateCitationsRequest,
    ReferenceResponse,
)
from app.schemas.common import MessageResponse
from app.ai.pipeline import pipeline
from app.latex.generator import latex_generator
from app.latex.compiler import latex_compiler
from app.latex.citation_generator import citation_generator
from app.services.project_service import project_service
from app.journal_templates.ieee import IEEE_CONFIG
from app.journal_templates.springer import SPRINGER_CONFIG
from app.journal_templates.acm import ACM_CONFIG
from app.journal_templates.elsevier import ELSEVIER_CONFIG
from app.journal_templates.nature import NATURE_CONFIG

router = APIRouter()

# Trailing marker /generate/stream emits only after the FULL generated LaTeX
# has been sent — lets the frontend tell a clean finish apart from a stream
# cut short mid-generation (proxy/timeout/dropped connection), rather than
# unconditionally reporting success once the reader loop ends. See its use
# in generate_latex_stream below.
GENERATION_COMPLETE_SENTINEL = "\n% ---AUTOLATEX-GENERATION-COMPLETE---"

# Appended to the per-section AI-reformat system prompt only for reasoning-
# capable models (see _is_reasoning_model in generate_latex_stream) — a
# more capable model can reliably follow more nuanced constraints than a
# short, simple instruction set, so it gets these on top of the base
# prompt rather than instead of it. Directly motivated by real leaks
# observed in a generated document: the model reproducing a publisher's
# own leftover template-instruction boilerplate (e.g. IEEE's "template
# text must be removed before submission" reminder, present verbatim in
# the source draft) as if it were paper content, since nothing else in
# the pipeline recognizes that text as not-real-content.
_REASONING_TIER_ADDENDUM = """

ADDITIONAL INSTRUCTIONS FOR HIGH-CAPABILITY MODELS:
- Preserve the exact order and sequence of all content exactly as given — never reorder, merge, split, or reorganize paragraphs, lists, or ideas for "better flow".
- Figures, tables, and equations are placed automatically elsewhere in the pipeline based on their real position in the source document — never mention, describe, or imply where any figure/table/equation "should" go, and never invent placement instructions of your own.
- If the input text contains generic template instructions, publisher boilerplate, or meta-commentary about the template itself rather than the author's actual research content — for example "template text must be removed before submission", "this is guidance text for composing your paper", "failure to remove template text may result in..." — OMIT that text entirely. It is not part of the paper and must never appear in your output.
- Do not add your own commentary, summaries, section headers, or explanations beyond directly reformatting the given text."""

TEMPLATE_CONFIGS = {
    "ieee": IEEE_CONFIG,
    "springer": SPRINGER_CONFIG,
    "acm": ACM_CONFIG,
    "elsevier": ELSEVIER_CONFIG,
    "nature": NATURE_CONFIG,
}

import re as _re

def _sanitize_ai_output(text: str) -> str:
    """Sanitize AI-generated section content to prevent compilation crashes.
    
    Strips hallucinated document wrappers, environments, and markdown artifacts
    that small LLMs (like llama3.2:1b) frequently produce despite instructions.
    """
    if not text:
        return ""
    
    # Strip <think>...</think> reasoning blocks a "thinking"/reasoning model
    # (e.g. DeepSeek-R1 distills) can emit before its real answer, in case
    # the provider doesn't already strip them. Non-greedy + DOTALL so it
    # doesn't eat past the first closing tag into real content.
    text = _re.sub(r'<think>.*?</think>', '', text, flags=_re.DOTALL | _re.IGNORECASE)

    # Strip document wrappers
    text = _re.sub(r'\\documentclass(\[[^\]]*\])?\{[^}]*\}', '', text)
    text = _re.sub(r'\\usepackage(\[[^\]]*\])?\{[^}]*\}', '', text)
    text = _re.sub(r'\\begin\{document\}', '', text)
    text = _re.sub(r'\\end\{document\}', '', text)

    # Strip optional parameters from lists (e.g. \begin{enumerate}[left])
    text = _re.sub(r'\\begin\{(itemize|enumerate)\}\[.*?\]', r'\\begin{\1}', text)

    # Strip hallucinated python-style pseudocode commands. \if/\else/\fi are
    # deliberately excluded — those are core TeX conditional primitives, and
    # stripping a \fi anywhere leaves any \iffalse without its closing tag,
    # an unrecoverable "Incomplete \iffalse ... Emergency stop" compile crash.
    text = _re.sub(r'\\(load|print|new)\b', r'\1', text)

    # Strip conversational filler (leading/trailing meta-commentary lines,
    # e.g. "Heres the reconstructed...", closing remarks like "This
    # structured reconstruction maintains...", and divider lines around
    # them). Shared with template_agents.py's title/author/abstract agents
    # via app.ai.text_sanitize -- that module's docstring has the fuller
    # history of why this needed to stop being two independently
    # maintained copies (they'd drifted: one caught a phrasing the other
    # didn't, and a response only cleaned by the weaker one leaked
    # straight into a compiled document).
    from app.ai.text_sanitize import strip_conversational_filler
    text = strip_conversational_filler(text)

    # Strip section/subsection headers (system adds these)
    text = _re.sub(r'\\section\*?\{[^}]*\}', '', text)
    text = _re.sub(r'\\subsection\*?\{[^}]*\}', '', text)

    # Strip markdown code fences (shared with template_agents.py, see note above)
    from app.ai.text_sanitize import strip_code_fences
    text = strip_code_fences(text)

    # Convert literal markdown emphasis to real LaTeX — the system prompt
    # says "use \textbf and \textit", but a model still frequently reaches
    # for markdown syntax instead, which then prints as literal asterisks
    # in the compiled PDF rather than being interpreted as formatting.
    text = _re.sub(r'\*\*(.+?)\*\*', r'\\textbf{\1}', text)
    text = _re.sub(r'(?<!\*)\*([^*\n]+?)\*(?!\*)', r'\\textit{\1}', text)
    
    # Strip hallucinated table/figure/equation environments AND THEIR CONTENTS
    text = _re.sub(r'\\begin\{table\*?\}.*?\\end\{table\*?\}', '', text, flags=_re.DOTALL)
    text = _re.sub(r'\\begin\{tabular\*?\}(\{[^}]*\})?.*?\\end\{tabular\*?\}', '', text, flags=_re.DOTALL)
    text = _re.sub(r'\\begin\{figure\*?\}.*?\\end\{figure\*?\}', '', text, flags=_re.DOTALL)
    text = _re.sub(r'\\begin\{equation\*?\}.*?\\end\{equation\*?\}', '', text, flags=_re.DOTALL)
    
    # Strip fallback table artifacts if the regex above missed them due to missing \end tags
    text = _re.sub(r'\\begin\{table\*?\}(\[.*?\])?', '', text)
    text = _re.sub(r'\\end\{table\*?\}', '', text)
    text = _re.sub(r'\\begin\{tabular\*?\}(\{[^}]*\})?', '', text)
    text = _re.sub(r'\\end\{tabular\*?\}', '', text)
    text = _re.sub(r'\\caption\{[^}]*\}', '', text)
    text = _re.sub(r'\\includegraphics(\[[^\]]*\])?\{[^}]*\}', '', text)
    text = _re.sub(r'\\centering', '', text)
    text = _re.sub(r'\\resizebox\{[^}]*\}\{[^}]*\}\{%?', '', text)
    text = _re.sub(r'\\toprule|\\midrule|\\bottomrule|\\hline|\\top\b', '', text)
    text = _re.sub(r'\\multicolumn\{[^}]*\}\{[^}]*\}\{[^}]*\}', '', text)
    
    # Escape unescaped % signs to prevent LaTeX from commenting out code and missing braces
    # Negative lookbehind to ensure we don't double-escape \% or \\%
    text = _re.sub(r'(?<!\\)%', r'\\%', text)
    
    # Convert display math to inline (prevents "Not in outer par mode" inside tables)
    text = text.replace('\\[', '$')
    text = text.replace('\\]', '$')
    
    return text.strip()


def _sanitize_final_latex(content: str) -> str:
    """Last-resort sanitization on the complete LaTeX document before compilation.
    
    Fixes environment mismatches, removes tabular inside author blocks,
    and converts Unicode math symbols to LaTeX equivalents.
    """
    if not content:
        return content
    
    # 1. Remove \begin{tabular} inside \author{} blocks
    #    The IEEE template wraps authors in \author{...} which uses @IEEEauthorhalign internally.
    #    Any tabular inside this breaks the compilation.
    author_match = _re.search(r'\\author\{', content)
    if author_match:
        # Find the matching closing brace for \author{
        start = author_match.end()
        depth = 1
        pos = start
        while pos < len(content) and depth > 0:
            if content[pos] == '{':
                depth += 1
            elif content[pos] == '}':
                depth -= 1
            pos += 1
        if depth == 0:
            author_block = content[start:pos-1]
            # Strip any tabular environments inside the author block
            clean_author = _re.sub(r'\\begin\{tabular\}\{[^}]*\}', '', author_block)
            clean_author = clean_author.replace('\\end{tabular}', '')
            clean_author = _re.sub(r'\\begin\{table\*?\}(\[.*?\])?', '', clean_author)
            clean_author = _re.sub(r'\\end\{table\*?\}', '', clean_author)
            content = content[:start] + clean_author + content[pos-1:]
    
    # 2. Replace common Unicode math symbols with LaTeX commands. pdflatex
    # (unlike tectonic/XeTeX) uses classic 8-bit font encodings by default
    # and cannot render most non-ASCII characters directly -- a literal
    # Unicode math symbol here (as PDF text extraction commonly produces
    # from a document's embedded math font, e.g. the Greek letter tau
    # appearing as a literal Unicode character instead of \tau) is a
    # fatal "Unicode character X not set up for use with LaTeX" on that
    # engine. Converting to the equivalent LaTeX command sidesteps the
    # issue on every engine, not just the ones with native Unicode support.
    # This list was previously missing the bulk of the Greek alphabet
    # (uppercase entirely) and most set/logic/calculus operators --
    # directly observed real documents needing tau, the asterisk operator,
    # the increment symbol, and the subset symbol, none of which were covered.
    unicode_map = {
        '∈': '$\\in$', '∉': '$\\notin$', '∋': '$\\ni$',
        '∑': '$\\sum$', '∏': '$\\prod$', '∐': '$\\coprod$',
        '∫': '$\\int$', '∬': '$\\iint$', '∭': '$\\iiint$', '∮': '$\\oint$',
        '∞': '$\\infty$',
        '×': '$\\times$', '÷': '$\\div$', '∗': '$\\ast$', '⋆': '$\\star$',
        '∙': '$\\cdot$', '·': '$\\cdot$', '•': '$\\bullet$',
        '≤': '$\\leq$', '≥': '$\\geq$', '≪': '$\\ll$', '≫': '$\\gg$',
        '≠': '$\\neq$', '≈': '$\\approx$', '≡': '$\\equiv$', '≅': '$\\cong$', '∼': '$\\sim$', '≃': '$\\simeq$', '≜': '$\\triangleq$',
        '±': '$\\pm$', '∓': '$\\mp$',
        '∪': '$\\cup$', '∩': '$\\cap$', '⊂': '$\\subset$', '⊃': '$\\supset$',
        '⊆': '$\\subseteq$', '⊇': '$\\supseteq$', '⊄': '$\\not\\subset$',
        '∅': '$\\emptyset$', '∖': '$\\setminus$',
        '∀': '$\\forall$', '∃': '$\\exists$', '∄': '$\\nexists$',
        '∧': '$\\land$', '∨': '$\\lor$', '¬': '$\\neg$',
        '⇒': '$\\Rightarrow$', '⇐': '$\\Leftarrow$', '⇔': '$\\Leftrightarrow$',
        '⊥': '$\\perp$', '∥': '$\\parallel$', '∝': '$\\propto$',
        '∇': '$\\nabla$', '∂': '$\\partial$', '√': '$\\sqrt{}$',
        '∴': '$\\therefore$', '∵': '$\\because$',
        '⊗': '$\\otimes$', '⊕': '$\\oplus$', '⊙': '$\\odot$',
        '∘': '$\\circ$', '⌈': '$\\lceil$', '⌉': '$\\rceil$', '⌊': '$\\lfloor$', '⌋': '$\\rfloor$',
        '⟨': '$\\langle$', '⟩': '$\\rangle$',
        # Greek lowercase (complete)
        'α': '$\\alpha$', 'β': '$\\beta$', 'γ': '$\\gamma$', 'δ': '$\\delta$',
        'ε': '$\\epsilon$', 'ζ': '$\\zeta$', 'η': '$\\eta$', 'θ': '$\\theta$',
        'ι': '$\\iota$', 'κ': '$\\kappa$', 'λ': '$\\lambda$', 'μ': '$\\mu$',
        'ν': '$\\nu$', 'ξ': '$\\xi$', 'ο': 'o', 'π': '$\\pi$',
        'ρ': '$\\rho$', 'ς': '$\\varsigma$', 'σ': '$\\sigma$', 'τ': '$\\tau$',
        'υ': '$\\upsilon$', 'φ': '$\\phi$', 'χ': '$\\chi$', 'ψ': '$\\psi$', 'ω': '$\\omega$',
        # Greek uppercase (the ones with distinct glyphs from Latin -- others
        # like capital Alpha/Beta are visually identical to Latin A/B and
        # essentially never appear as a deliberate Greek letter in practice)
        'Γ': '$\\Gamma$', 'Δ': '$\\Delta$', 'Θ': '$\\Theta$', 'Λ': '$\\Lambda$',
        'Ξ': '$\\Xi$', 'Π': '$\\Pi$', 'Σ': '$\\Sigma$', 'Υ': '$\\Upsilon$',
        'Φ': '$\\Phi$', 'Ψ': '$\\Psi$', 'Ω': '$\\Omega$',
        '∆': '$\\Delta$',  # U+2206 INCREMENT -- visually identical to Greek Delta, common in math PDFs
        '−': '-', '–': '--', '—': '---',
        'ˆ': '\\^{}',
        '←': '$\\leftarrow$', '→': '$\\rightarrow$',
        '↑': '$\\uparrow$', '↓': '$\\downarrow$', '↔': '$\\leftrightarrow$',
        # Superscript digits (footnote/citation markers in extracted text, not real math)
        '¹': '1', '²': '2', '³': '3', '⁰': '0', '⁴': '4', '⁵': '5', '⁶': '6', '⁷': '7', '⁸': '8', '⁹': '9',
        # Smart/curly quotes and ellipsis -- extremely common in real
        # documents (Word's default autocorrect, most typography), and
        # previously entirely absent from this map -- a real, unrelated
        # document with a genuine curly apostrophe would hit the same
        # fatal "Unicode character X not set up for use with LaTeX" on
        # pdflatex as any other unconverted symbol here. Mapped to plain
        # LaTeX's own quote convention (backtick/apostrophe pairs), which
        # renders correctly with no extra package, consistent with how
        # the dash variants above are already handled.
        '’': "'", '‘': '`',
        '“': '``', '”': "''",
        '…': '\\ldots{}',
    }

    # 1.5 Repair a specific, common upload/copy-paste corruption pattern:
    # a UTF-8-encoded document whose bytes get decoded with a single-byte
    # codec (Latin-1/cp1252) somewhere upstream of this pipeline (a text
    # editor, an intermediate copy-paste, or the source template file
    # itself) turns each multi-byte UTF-8 character into 2-3 garbled
    # Latin-1 characters -- e.g. a right single quote (U+2019) becomes the
    # literal 3-character sequence "â€™" (confirmed directly from a real
    # uploaded custom template's own IEEEbiography boilerplate text).
    # Targeted substring replacement, not a blind
    # text.encode('latin-1').decode('utf-8') round-trip on the whole
    # document -- that would raise (or silently corrupt further) the
    # instant it's applied to text that ISN'T actually mis-decoded this
    # way, which is most of any given document.
    _MOJIBAKE_MAP = {
        'â€™': '’', 'â€˜': '‘',
        'â€œ': '“', 'â€\x9d': '”',
        'â€"': '—', 'â€"': '–',
        'â€¦': '…',
        'Ã©': 'é', 'Ã¨': 'è', 'Ã¡': 'á', 'Ã ': 'à',
        'Ã¼': 'ü', 'Ã¶': 'ö', 'Ã¤': 'ä', 'Ã±': 'ñ', 'Ã§': 'ç',
    }
    for bad, good in _MOJIBAKE_MAP.items():
        content = content.replace(bad, good)

    # Strip Unicode variation selectors (U+FE00-U+FE0F) -- these modify
    # how the PRECEDING character renders (e.g. text-style vs emoji-style)
    # and have no meaning at all outside that specific rendering context;
    # left in LaTeX source they're just another guaranteed "Unicode
    # character not set up for use with LaTeX" fatal error, and unlike
    # every other character handled in this function there's no
    # replacement that preserves anything -- they carry no content of
    # their own to preserve.
    content = _re.sub(r'[\uFE00-\uFE0F]', '', content)
    # 2a. Fix up Unicode math symbols and stray '$' INSIDE already-paired
    # math-mode blocks (equation/align/gather/multline, \[...\]) BEFORE
    # the general $-wrapped conversion below runs on the rest of the
    # document. Doing the $-wrapped conversion (e.g. tau -> "$\tau$")
    # INSIDE an already-open math environment inserts a stray,
    # mode-breaking '$' for every symbol converted there -- directly
    # confirmed: it turns tau into the literal, garbled text "$\tau$"
    # instead of the LaTeX command \tau, and at the scale of a real
    # document (several such symbols across several equations) compounds
    # into exactly the "Bad math environment delimiter" / "You can't use
    # \eqno in restricted horizontal mode" / unrecoverable "Emergency
    # stop" cascade seen in practice -- NOT a document-content problem,
    # this function's own Unicode conversion was the actual root cause.
    # The fix: inside these blocks, use the BARE command (no $...$
    # wrapping, since we're already in math mode) instead.
    unicode_map_bare = {
        ch: (repl[1:-1] if repl.startswith('$') and repl.endswith('$') else repl)
        for ch, repl in unicode_map.items()
    }

    def _fix_math_block(match):
        opening, body, closing = match.group(1), match.group(2), match.group(3)
        for ch, repl in unicode_map_bare.items():
            body = body.replace(ch, repl)
        # Any '$' still left at this point is genuine PDF-extraction noise
        # (not our own conversion, which no longer introduces any) -- a
        # neighboring inline-math span or currency symbol merged into the
        # equation's extracted text -- and needs the same literal-dollar
        # escape applied by the defense-in-depth pass further below.
        body = _re.sub(r'(?<!\\)\$', r'\\$', body)
        return opening + body + closing

    content = _re.sub(
        r'(\\begin\{(?:equation|align|gather|multline)\*?\})([\s\S]*?)(\\end\{(?:equation|align|gather|multline)\*?\})',
        _fix_math_block, content,
    )
    content = _re.sub(r'(\\\[)([\s\S]*?)(\\\])', _fix_math_block, content)

    # 2b. General $-wrapped Unicode conversion for everything OUTSIDE the
    # math blocks just fixed above -- running text/captions/etc., where
    # $...$ wrapping IS correct since we're not already in math mode.
    for char, replacement in unicode_map.items():
        content = content.replace(char, replacement)

    # 2.05 Strip ASCII C0 control characters (U+0000-U+001F) other than tab/
    # newline/CR, which have no legitimate purpose in a LaTeX source file at
    # all -- their presence (rendering in a pdflatex log as e.g. "^^R",
    # "^^S") is a sign of corrupted text extraction, typically from a PDF's
    # embedded math font using a private glyph encoding with no meaningful
    # ToUnicode mapping. Regardless of origin, leaving them in is always a
    # fatal "Unicode character ^^X not set up for use with LaTeX" -- there's
    # no legitimate content to preserve by keeping them.
    content = _re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', content)


    # 2.5 Strip hallucinated python-style pseudocode commands that cause crashes.
    # NOTE: \if / \else / \fi are deliberately excluded — those are core TeX
    # conditional primitives, not AI hallucinations. Nearly every real
    # document class (acmart, cas-sc, IEEEtran, ...) uses \iffalse...\fi or
    # similar conditionals in its own preamble; blindly stripping the
    # backslash off every \fi in the document (as this used to do) leaves
    # any \iffalse without its matching \fi, which is an unrecoverable
    # "Incomplete \iffalse ... Emergency stop" compile failure.
    content = _re.sub(r'\\(load|print|new|predicted|fault)\b', r'\1', content)
    
    # 2.6 Fix AI hallucinated array/tabular environments in text mode
    content = content.replace(r"\begin{array}", r"\begin{tabular}")
    content = content.replace(r"\end{array}", r"\end{tabular}")
    
    # Strip stray \tabularnewline outside of tabulars which cause infinite loops in some classes
    content = _re.sub(r'\\begin\{table\}\[.*?\]\s*\\tabularnewline', r'\\begin{table}[htbp]', content)
    content = _re.sub(r'\\begin\{table\*?\}\[.*?\]\s*\\tabularnewline', r'\\begin{table}[htbp]', content)
    content = content.replace(r"\begin{table}[htbp]\n\tabularnewline", r"\begin{table}[htbp]")
    
    # Unescape \& and \textbackslash{}\textbackslash{} inside hallucinated tables
    def unescape_tabular(match):
        tabular_content = match.group(0)
        tabular_content = tabular_content.replace(r"\&", "&")
        tabular_content = tabular_content.replace(r"\textbackslash{}\textbackslash{}", r"\\")
        return tabular_content
    
    content = _re.sub(r'\\begin\{tabular\}.*?\\end\{tabular\}', unescape_tabular, content, flags=_re.DOTALL)
    
    # 3. Fix mismatched environments, ORDER-aware.
    # Counting \begin{X} against \end{X} (as this used to) silently passes
    # a document whose counts are equal but whose ORDER is wrong -- an
    # \end{equation} appearing before its \begin{equation} leaves the
    # equation genuinely open at the end of the document while the tally
    # looks perfectly balanced. LaTeX then reports
    # "\begin{equation} on input line N ended by \end{document}" and
    # produces no PDF, which is exactly the failure seen in practice.
    # A stack walk catches both that case and the plain missing-\end one.
    _env_token_re = _re.compile(r'\\(begin|end)\{(\w+\*?)\}')
    _stack: list = []
    _orphan_end_spans: list = []
    for _m in _env_token_re.finditer(content):
        _kind, _env = _m.group(1), _m.group(2)
        if _env == 'document':
            continue
        if _kind == 'begin':
            _stack.append((_env, _m.start()))
        else:
            if _stack and _stack[-1][0] == _env:
                _stack.pop()
            elif any(e == _env for e, _ in _stack):
                # Closes an outer environment: unwind the inner ones,
                # which are themselves unclosed and get repaired below.
                while _stack and _stack[-1][0] != _env:
                    _stack.pop()
                if _stack:
                    _stack.pop()
            else:
                # No matching \begin anywhere above it -- this \end can
                # only break the document, so drop it.
                _orphan_end_spans.append(_m.span())

    for _s, _e in reversed(_orphan_end_spans):
        content = content[:_s] + content[_e:]

    if _stack:
        _end_doc_pos = content.rfind('\\end{document}')
        if _end_doc_pos != -1:
            _closers = ''.join(f'\n\\end{{{env}}}\n' for env, _ in reversed(_stack))
            content = content[:_end_doc_pos] + _closers + content[_end_doc_pos:]

    # 3.4 Document-level brace repair. template_filler balances braces per
    # SECTION, but nothing ever checked the fully assembled document, so an
    # unclosed brace introduced anywhere else -- a template command whose
    # argument wraps generated content, an AI-formatted title/author block,
    # a truncated macro -- left the whole file unbalanced. LaTeX then scans
    # to end-of-file looking for the missing '}' and dies with
    # "Runaway argument? ... File ended while scanning use of
    # \IEEEtitleabstractindextext" / "Emergency stop", producing no PDF at
    # all (observed on a real IEEEtran run). Missing closers are inserted
    # immediately BEFORE \end{document} -- appending them after it would be
    # far too late to close the runaway argument.
    def _scan_braces(s: str):
        depth, i, strays = 0, 0, []
        while i < len(s):
            ch = s[i]
            if ch == '\\' and i + 1 < len(s):
                i += 2
                continue
            if ch == '%':
                nl = s.find('\n', i)
                if nl == -1:
                    break
                i = nl + 1
                continue
            if ch == '{':
                depth += 1
            elif ch == '}':
                if depth == 0:
                    strays.append(i)
                else:
                    depth -= 1
            i += 1
        return depth, strays

    _depth, _strays = _scan_braces(content)
    for _pos in reversed(_strays):
        # A '}' with nothing open prematurely closes whatever encloses it;
        # escaping keeps the character visible without breaking grouping.
        content = content[:_pos] + '\\}' + content[_pos + 1:]
    if _depth > 0:
        _end_doc = content.rfind('\\end{document}')
        _closers = '}' * _depth
        if _end_doc != -1:
            content = content[:_end_doc] + _closers + '\n' + content[_end_doc:]
        else:
            content += _closers

    # 3.5 Nothing that typesets may sit in the preamble. Stray prose
    # between \documentclass and \begin{document} -- a leftover line of
    # template instructions, or a fragment an agent emitted without its
    # surrounding command -- is the direct cause of "LaTeX Error: Missing
    # \begin{document}", which aborts the run before a single page is
    # produced. Such lines are commented out rather than deleted, so the
    # text is still recoverable in the .tex if it mattered.
    _doc_start = content.find('\\begin{document}')
    if _doc_start > 0:
        _preamble, _rest = content[:_doc_start], content[_doc_start:]
        _fixed_lines = []
        _depth = 0
        for _line in _preamble.split('\n'):
            _code = _line.split('%', 1)[0] if not _line.lstrip().startswith('%') else ''
            _stray = (
                _depth <= 0
                and _code.strip()
                and not _code.lstrip().startswith('\\')
                and not _line.lstrip().startswith('%')
            )
            if _stray:
                _fixed_lines.append('% [autolatex] moved out of preamble: ' + _line)
            else:
                _fixed_lines.append(_line)
            _depth += _code.count('{') - _code.count('}')
        _preamble = '\n'.join(_fixed_lines)
        content = _preamble + _rest

    # 3.6 A list environment whose body starts before its first \item is
    # "Something's wrong--perhaps a missing \item". Give any such block a
    # leading \item so the content still renders instead of aborting.
    def _fix_list_items(match):
        env, body = match.group(1), match.group(2)
        if '\\item' not in body:
            # No items at all -- the environment is pointless and unsafe.
            return body
        before_first = body.split('\\item', 1)[0]
        if before_first.strip():
            body = '\\item ' + body.lstrip()
        return f'\\begin{{{env}}}{body}\\end{{{env}}}'

    content = _re.sub(
        r'\\begin\{(itemize|enumerate)\}([\s\S]*?)\\end\{\1\}',
        _fix_list_items, content,
    )

    # 4. Escape any stray, unescaped literal '$' found INSIDE a math
    # environment (equation/equation*/align/align*/displaymath \[...\]).
    # These environments are already in math mode, so a literal '$' isn't
    # a valid mode-toggle there the way it would be in running text -- it
    # throws off delimiter balance for every equation after it in the
    # document, cascading into "Bad math environment delimiter" / "You
    # can't use \eqno in restricted horizontal mode" / "Display math
    # should end with $$", ultimately an unrecoverable "Emergency stop".
    # equation_agent.py already escapes this for equations it builds
    # itself, but that's only ONE of several places a math block can
    # originate from (a pre-wrapped equation string equation_agent passes
    # through unchanged, a custom template's own content, AI-generated
    # text, ...) -- this is a defense-in-depth pass on the fully
    # assembled document that catches a stray '$' regardless of which
    # upstream stage introduced it, applied last so it also covers any
    # \end{...} this function just inserted above.
    # There is no legitimate use of a bare '$' as literal CONTENT inside
    # any of these environments -- it always means either a real mode
    # error or, as observed in practice, PDF-extraction noise (a
    # neighboring inline-math span or a currency symbol merged into the
    # equation's extracted text) -- so unconditionally escaping it here is
    # always correct, never lossy of legitimate content.
    def _escape_stray_dollars(match):
        opening, body, closing = match.group(1), match.group(2), match.group(3)
        fixed_body = _re.sub(r'(?<!\\)\$', r'\\$', body)
        return opening + fixed_body + closing

    content = _re.sub(
        r'(\\begin\{(?:equation|align|gather|multline)\*?\})([\s\S]*?)(\\end\{(?:equation|align|gather|multline)\*?\})',
        _escape_stray_dollars, content,
    )
    content = _re.sub(r'(\\\[)([\s\S]*?)(\\\])', _escape_stray_dollars, content)

    return content


@router.post("/analyze")
async def analyze_document(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Analyze project documents: extract content, detect sections."""
    project = await project_service.get_project(db, project_id, current_user.id)

    # Gather all document text
    all_text = []
    for doc in project.documents:
        if doc.content_text:
            all_text.append(doc.content_text)

    if not all_text:
        return MessageResponse(message="No document content found. Upload and extract documents first.", success=False)

    combined_text = "\n\n".join(all_text)

    # Detect sections using AI
    sections = await pipeline.detect_sections(combined_text)

    # Save sections to project
    await project_service.update_project(
        db, project_id, current_user.id,
        __import__("app.schemas.project", fromlist=["ProjectUpdate"]).ProjectUpdate(
            status="analyzed"
        ),
    )
    # Update sections_json directly
    project.sections_json = sections
    await db.flush()

    return {"message": "Document analyzed successfully", "sections": sections}


from app.services.section_classifier import classify_sections
from app.services.ai_classifier import ai_classifier
from app.services.template_filler import fill_template
from app.services.export_service import export_service
from pydantic import BaseModel


class ClassifyUpdateRequest(BaseModel):
    project_id: str
    classified: dict


class FillTemplateRequest(BaseModel):
    project_id: str
    template_type: str = "ieee"
    custom_template_code: str | None = None  # User-edited template with {{PLACEHOLDERS}}


@router.post("/classify")
async def classify_document(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Classify document sections using local regex (zero AI, instant).
    
    If the document was already parsed via DocumentIR (new pipeline), 
    the classified data is already in project.sections_json and we return it directly.
    """
    project = await project_service.get_project(db, project_id, current_user.id)
    metadata = project.metadata_json or {}

    # Check if the new DocumentIR pipeline already classified the document.
    # Checking "title" here used to mean a document whose title-detection
    # heuristic happened to produce an empty string -- a real, unrelated
    # failure mode, independent of whether classification itself
    # succeeded -- would fall through to the much weaker legacy
    # section_classifier.py fallback below and OVERWRITE an already-good,
    # fully-structured classification with a worse one, on every re-visit
    # to the classification review screen (which re-triggers this
    # endpoint automatically). "sections" is the field that actually
    # answers "did classification happen", regardless of title detection.
    existing_sections = project.sections_json
    if existing_sections and existing_sections.get("sections"):
        # Already classified by DocumentIR pipeline — return directly
        image_names = [img.original_filename for img in project.images] if project.images else []
        
        # Include audit info if available
        audit = metadata.get("audit")
        
        return {
            "message": "Classification complete (Document IR pipeline)",
            "classified": existing_sections,
            "images": image_names,
            "audit": audit,
        }

    # Fallback: legacy text-based classification
    all_text = []
    for doc in project.documents:
        if doc.content_text:
            all_text.append(doc.content_text)

    if not all_text:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="No document content found. Upload documents first.")

    combined_text = "\n\n".join(all_text)

    # Classify using local regex — instant, no AI
    elements = metadata.get("elements", [])
    if elements:
        classified = classify_sections({"elements": elements})
    else:
        classified = classify_sections(combined_text)

    # Preserve tables, figures, and equations from document metadata
    if "tables" in metadata:
        classified["tables"] = metadata["tables"]
    if "figures" in metadata:
        classified["figures"] = metadata["figures"]
    if "equations" in metadata:
        classified["equations"] = metadata["equations"]

    # Save to project
    project.sections_json = classified
    flag_modified(project, "sections_json")
    await db.flush()

    # Get image filenames
    image_names = [img.original_filename for img in project.images] if project.images else []

    return {
        "message": "Classification complete (local, no AI)",
        "classified": classified,
        "images": image_names,
        "audit": metadata.get("audit"),
    }


@router.post("/classify/ai")
async def ai_classification(
    project_id: str,
    model_name: str | None = None,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Classify document sections using Ollama AI."""
    project = await project_service.get_project(db, project_id, current_user.id)

    # Reconstruct blocks from raw_text or get them if we stored them
    # For now, if we didn't store blocks, we can just chunk the content_text
    all_text = []
    for doc in project.documents:
        if doc.content_text:
            all_text.append(doc.content_text)

    if not all_text:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="No document content found. Upload documents first.")

    combined_text = "\n\n".join(all_text)
    
    # Simple chunking by double newline for blocks
    raw_blocks = combined_text.split("\n\n")
    blocks_to_classify = [{"text": b.strip()} for b in raw_blocks if b.strip()]

    # Run AI Classification
    ai_results = await ai_classifier.classify_blocks(blocks_to_classify, model_name)
    
    # Convert AI output back to the format expected by the frontend
    # Group by "classification" type if possible, or just build a sections list
    sections = []
    for item in ai_results:
        sections.append({
            "type": str(item.get("classification", "Paragraph")).lower(),
            "heading": str(item.get("classification", "Paragraph")),
            "content": item.get("content", ""),
        })
        
    metadata = project.metadata_json or {}
    elements = metadata.get("elements", [])
    
    # Reconstruct page_range by matching AI section content back to original spatial elements
    for sec in sections:
        content = sec["content"]
        pages = set()
        for el in elements:
            text = el.get("text", "")
            if text and len(text) > 15 and text in content:
                pages.add(el.get("page", 1))
        # Fallback if exact matching fails (rare, but possible if AI heavily reformatted text)
        sec["page_range"] = sorted(list(pages)) if pages else []

    classified = {
        "title": "AI Extracted",
        "authors": "AI Extracted",
        "sections": sections
    }

    # Preserve tables, figures, and equations
    metadata = project.metadata_json or {}
    if "tables" in metadata:
        classified["tables"] = metadata["tables"]
    if "figures" in metadata:
        classified["figures"] = metadata["figures"]
    if "equations" in metadata:
        classified["equations"] = metadata["equations"]

    # Save to project
    project.sections_json = classified
    flag_modified(project, "sections_json")
    await db.flush()

    return {
        "message": "Classification complete (Ollama)",
        "classified": classified,
    }


@router.post("/classify/update")
async def update_classification(
    data: ClassifyUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Save user-edited classification."""
    project = await project_service.get_project(db, data.project_id, current_user.id)
    project.sections_json = data.classified
    flag_modified(project, "sections_json")
    await db.flush()
    return {"message": "Classification updated successfully"}


@router.post("/fill-template")
async def fill_template_endpoint(
    data: FillTemplateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Fill LaTeX template with classified sections (zero AI, instant copy-paste)."""
    project = await project_service.get_project(db, data.project_id, current_user.id)

    if not project.sections_json:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Document not classified yet. Run /classify first.")

    # Get image filenames
    image_names = [img.original_filename for img in project.images] if project.images else []

    # Fill template — instant, no AI, pure string formatting
    latex_code = fill_template(
        classified=project.sections_json,
        template_type=data.template_type,
        image_filenames=image_names,
        custom_template_code=data.custom_template_code,
    )

    # Save generated LaTeX
    gen_latex = GeneratedLatex(
        project_id=data.project_id,
        latex_content=latex_code,
        compilation_status="pending",
    )
    db.add(gen_latex)
    await db.flush()
    await db.refresh(gen_latex)

    return {"latex_content": latex_code}


@router.post("/generate")
async def generate_latex(
    data: GenerateLatexRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate LaTeX code from analyzed document content."""
    project = await project_service.get_project(db, data.project_id, current_user.id)

    if not project.sections_json:
        return MessageResponse(message="Document not analyzed yet. Run /analyze first.", success=False)

    # Get template config
    template_type = "ieee"  # default
    template_config = TEMPLATE_CONFIGS.get(template_type, IEEE_CONFIG)

    if data.template_id:
        # Look up template from DB
        from app.services.template_service import template_service
        try:
            template = await template_service.get_template(db, data.template_id)
            template_type = template.journal_type
            template_config = TEMPLATE_CONFIGS.get(template_type, IEEE_CONFIG)
        except Exception:
            pass

    # Get image filenames
    image_names = [img.original_filename for img in project.images] if project.images else []

    # Use Model Router to determine generation path
    from app.ai.model_router import model_router, PipelineMode
    pipeline_mode = model_router.get_pipeline_mode(data.model_name)

    if pipeline_mode == PipelineMode.REASONING:
        # Generate via Reasoning Pipeline
        from app.ai.pipeline import AIPipeline
        ai_pipeline = AIPipeline()
        try:
            # We pass the template_config to allow the reasoning model to see constraints
            latex_content = await ai_pipeline.generate_latex_reasoning(
                sections_json=project.sections_json,
                template_type=template_type,
                template_config=template_config,
                model_name=data.model_name
            )
        except Exception as e:
            import logging
            logging.getLogger(__name__).error(f"Reasoning generation failed: {e}")
            return MessageResponse(message=f"Generation failed: {e}", success=False)
    else:
        # Use the programmatic Template Filler (Document Preservation Engine)
        # This guarantees 100% content preservation and no AI hallucinations for small models
        from app.services.template_filler import fill_template
        
        try:
            latex_content = fill_template(
                classified=project.sections_json,
                template_type=template_type,
                image_filenames=image_names,
                custom_template_code=data.options.get("custom_template_code") if data.options else None,
            )
        except Exception as e:
            import logging
            logging.getLogger(__name__).error(f"Template fill error in /generate: {e}")
            return MessageResponse(message=f"Generation failed: {e}", success=False)

    # Save generated LaTeX
    gen_latex = GeneratedLatex(
        project_id=data.project_id,
        template_id=data.template_id,
        latex_content=latex_content,
        compilation_status="pending",
    )
    db.add(gen_latex)
    await db.flush()
    await db.refresh(gen_latex)

    # Create version
    await project_service.create_version(
        db, data.project_id, current_user.id,
        latex_content, change_description="AI-generated LaTeX"
    )

    return GeneratedLatexResponse.model_validate(gen_latex)

from fastapi.responses import StreamingResponse
import logging
logger = logging.getLogger(__name__)

@router.post("/generate/stream")
async def generate_latex_stream(
    data: GenerateLatexRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate LaTeX code using section-by-section Ollama formatting, then inject into template.
    
    This approach is resource-efficient and loss-free:
    1. For each section, send a SMALL prompt to Ollama asking only to format the text as LaTeX.
    2. Collect the AI-formatted sections.
    3. Deterministically fill the template with the results (no content is lost).
    4. Stream the finished code back to the editor progressively.
    """
    from app.ai.ollama_provider import OllamaProvider
    from app.ai.model_router import model_router
    from app.services.template_filler import fill_template
    from app.models.template import Template
    from sqlalchemy.future import select

    project = await project_service.get_project(db, data.project_id, current_user.id)

    if not project.sections_json:
        from fastapi import HTTPException
        raise HTTPException(status_code=400, detail="Document not classified yet. Run /classify first.")

    template_type = data.options.get("template_type", "ieee") if data.options else "ieee"
    custom_template_code = data.options.get("custom_template_code") if data.options else None

    sections_json = project.sections_json
    sections = sections_json.get("sections", [])

    # Everything that is body PROSE gets template-formatted. This used to
    # be an allow-list of eight known section types, which silently skipped
    # every heading outside the standard taxonomy -- and since the
    # structural heading detection in the parsers now correctly recovers
    # domain-specific headings ("Characterization Techniques", "4.1. XRD",
    # "SEM", "Optical studies"), those all arrive typed "other" and were
    # therefore left completely unformatted: a real 23-section paper had
    # only 4 sections reach the template agent, so most of the document
    # ignored the template entirely. Inverting to a deny-list means an
    # unrecognised section type defaults to being formatted rather than
    # skipped, and no future category can go missing the same way.
    SECTIONS_NEVER_AI_FORMATTED = {
        "abstract", "keywords", "references", "title",
        "author", "affiliation", "email", "orcid",
        "figure", "table", "equation",
    }
    def _should_ai_format(section_type: str) -> bool:
        return (section_type or "other").lower() not in SECTIONS_NEVER_AI_FORMATTED

    # This whole per-section AI-reformat loop previously applied the exact
    # same fixed input-length cap, context window, and output budget
    # regardless of which model was selected — a genuinely reasoning-
    # capable, long-context model (e.g. deepseek-r1) got treated identically
    # to a 1B lightweight one, so selecting it changed nothing about the
    # result. Detect it once here and size the per-section call accordingly;
    # the deterministic assembly (fill_template, figure/table/equation
    # placement) stays IDENTICAL either way — only how much of each
    # section's text the model gets to see and how much room it has to
    # respond changes, never whether figures/tables/citations/sections get
    # placed (that safety net is model-tier-independent by design).
    _model_profile = model_router.detect_profile(data.model_name or "")
    _is_reasoning_model = _model_profile.reasoning_capable
    AI_FORMAT_MAX_TOKENS = 8000 if _is_reasoning_model else 6000
    AI_FORMAT_NUM_CTX = 32768 if _is_reasoning_model else 16384
    AI_FORMAT_MAX_INPUT_CHARS = 32000 if _is_reasoning_model else 12000

    async def event_generator():
        provider = OllamaProvider()
        ollama_available = await provider.is_available()

        # Step 1: Stream progress messages
        yield f"% AI GENERATE STARTED\n"
        yield f"% Template: {template_type}\n"
        yield f"% Model: {data.model_name or 'auto'}\n"
        yield f"% Ollama: {'available' if ollama_available else 'not available (using plain text)'}\n"
        yield (
            f"% Pipeline tier: {'Reasoning (larger per-section context/output budget)' if _is_reasoning_model else 'Lightweight'}"
            f" — sections up to {AI_FORMAT_MAX_INPUT_CHARS} chars get AI polish\n\n"
        )

        formatted_sections_json = dict(sections_json)
        formatted_sections = [dict(s) for s in sections]
        
        # Load Knowledge Graph if it's a custom template
        kg = {}
        is_custom = template_type not in ["ieee", "springer", "acm", "elsevier", "nature"]
        if is_custom:
            stmt = select(Template).where(Template.id == template_type)
            result = await db.execute(stmt)
            template_obj = result.scalars().first()
            if template_obj and template_obj.knowledge_graph:
                kg = template_obj.knowledge_graph
                yield f"% Loaded Template Knowledge Engine rules...\n"

        if is_custom and ollama_available and kg:
            yield f"% Using Intelligent Template Agent Pipeline...\n"
            from app.ai.template_agents import (
                verify_title_format, verify_author_format, verify_abstract_format, format_section
            )
            
            import asyncio
            # Title
            if "title" in formatted_sections_json:
                yield "% Verifying Title format...\n% "
                task = asyncio.create_task(verify_title_format(
                    formatted_sections_json["title"], kg, data.model_name
                ))
                while not task.done():
                    _, pending = await asyncio.wait([task], timeout=2.0)
                    if pending: yield "="
                formatted_sections_json["title"] = task.result()
                yield "✅\n"
                
            # Authors
            raw_authors = str(formatted_sections_json.get("authors", "")).strip()
            if raw_authors:
                yield "% Verifying Author block layout...\n% "
                task = asyncio.create_task(verify_author_format(
                    raw_authors, kg, data.model_name
                ))
                while not task.done():
                    _, pending = await asyncio.wait([task], timeout=2.0)
                    if pending: yield "="
                formatted_sections_json["authors"] = task.result()
                yield "✅\n"
                
            # Abstract
            abstract_sec = next((s for s in formatted_sections if s["type"] == "abstract"), None)
            if abstract_sec:
                yield "% Verifying Abstract formatting...\n% "
                task = asyncio.create_task(verify_abstract_format(
                    abstract_sec.get("content", ""), kg, data.model_name
                ))
                while not task.done():
                    _, pending = await asyncio.wait([task], timeout=2.0)
                    if pending: yield "="
                abstract_sec["content"] = task.result()
                yield "✅\n"
                
            # ── Fill in front matter the TEMPLATE requires but the source
            # document never had (e.g. a manuscript with no keywords line
            # being fitted into a class that mandates one). Strictly
            # additive: only runs when the template declares the feature
            # AND the document has no such section, so nothing the author
            # actually wrote is ever replaced by generated text.
            from app.ai.template_agents import synthesize_missing_element
            _kg_features = kg.get("features") or {}
            _paper_context = "\n\n".join(
                f"{s.get('title') or s.get('type')}: {(s.get('content') or '')[:1500]}"
                for s in formatted_sections
                if (s.get("content") or "").strip()
            )[:12000]

            for _elem in ("abstract", "keywords"):
                if not _kg_features.get(f"has_{_elem}"):
                    continue
                _existing = next(
                    (s for s in formatted_sections
                     if s.get("type") == _elem and (s.get("content") or "").strip()),
                    None,
                )
                if _existing or not _paper_context:
                    continue
                yield f"% Template requires {_elem} but document has none — synthesizing...\n% "
                task = asyncio.create_task(
                    synthesize_missing_element(_elem, _paper_context, kg, data.model_name)
                )
                while not task.done():
                    _, pending = await asyncio.wait([task], timeout=2.0)
                    if pending: yield "="
                _generated = task.result()
                if _generated:
                    formatted_sections.append({
                        "type": _elem,
                        "title": _elem.capitalize(),
                        "content": _generated,
                        "ai_formatted": True,
                    })
                    formatted_sections_json[_elem] = _generated
                    yield "✅\n"
                else:
                    yield "skipped\n"

            # Body sections
            for i, sec in enumerate(formatted_sections):
                sec_type = sec.get("type", "other")
                if _should_ai_format(sec_type):
                    yield f"% Verifying {sec_type} formatting ({i+1}/{len(formatted_sections)})...\n% "
                    task = asyncio.create_task(format_section(
                        sec.get("title", sec_type), sec.get("content", ""), kg, data.model_name
                    ))
                    while not task.done():
                        _, pending = await asyncio.wait([task], timeout=2.0)
                        if pending: yield "="
                    sec["content"] = task.result()
                    # format_section's contract (both its AI-success path
                    # and its fallback paths) is to always return
                    # already-LaTeX-safe text -- genuinely AI-reformatted
                    # LaTeX, or the original content already run through
                    # its own escaping. Without this flag,
                    # _build_body_sections runs _escape_latex on it as if
                    # it were still-raw plain text, mangling any \textbf{}/
                    # \textit{} the model produced (or double-escaping the
                    # fallback's already-escaped text) into garbage --
                    # this was never being set for custom templates at all.
                    sec["ai_formatted"] = True
                    yield "✅\n"

        else:
            # ORIGINAL PATH FOR BUILT-IN TEMPLATES OR NO OLLAMA
            import asyncio
            raw_authors = str(formatted_sections_json.get("authors", "")).strip()
            
            if raw_authors and "\\IEEEauthorblockN" not in raw_authors and "\\author" not in raw_authors:
                yield f"% Formatting Author block...\n% "
                from app.agents.author_agent import author_agent
                try:
                    if ollama_available:
                        task = asyncio.create_task(author_agent.extract_authors(raw_authors))
                        while not task.done():
                            _, pending = await asyncio.wait([task], timeout=2.0)
                            if pending: yield "="
                        extracted_authors = task.result()
                        yield "✅\n"
                    else:
                        extracted_authors = []
                        
                    if extracted_authors and template_type == "springer":
                        formatted_sections_json["authors"] = author_agent.format_springer(extracted_authors)
                    elif extracted_authors and template_type == "ieee":
                        formatted_sections_json["authors"] = author_agent.format_ieee(extracted_authors)
                    elif extracted_authors:
                        formatted_sections_json["authors"] = ", ".join(a.get("name", "") for a in extracted_authors)
                except Exception as e:
                    logger.warning(f"AuthorAgent failed: {e}")

            for i, sec in enumerate(formatted_sections):
                sec_type = sec.get("type", "other")
                content = sec.get("content", "").strip()

                if not content or not _should_ai_format(sec_type):
                    continue

                yield f"% Formatting section {i+1}/{len(formatted_sections)}: {sec_type}...\n% "
                if ollama_available and content:
                    if template_type == "springer":
                        # FIGURE/TABLE/EQUATION "RULES" deliberately removed
                        # (previously instructed the model to invent
                        # \begin{figure}/\begin{table}/\begin{equation}
                        # blocks itself from this section's raw TEXT, which
                        # never even contains the real image/table/equation
                        # data — that lives in separate extracted lists and
                        # is placed afterward, deterministically and
                        # reliably, by figure_agent/table_agent/
                        # equation_agent in _build_body_sections. Asking
                        # the model to also do this was pure redundant
                        # risk: it burned output-token budget the model
                        # could run out of mid-section (worse for
                        # multi-figure sections, matching the
                        # disproportionately larger figure/equation
                        # shortfall seen specifically on Springer
                        # generations), and could strip out the section's
                        # existing "Figure 3"/"Table 2" text mentions that
                        # the deterministic step's \ref{} linking depends
                        # on finding.
                        system_prompt = """You are an expert LaTeX formatter specialized in Springer templates (Version 3.1). Your responsibility is NOT to rewrite the research paper. Your only responsibility is to accurately reformat the PROSE TEXT of one section into valid Springer-style LaTeX while preserving every piece of information from the original draft.

The uploaded Springer template is the only source of formatting truth. Never invent formatting. Never create your document structure. Never replace publisher commands. Never modify the document class, packages, or template macros.

PRIMARY OBJECTIVE
Preserve 100% of the research content while producing Springer-compliant LaTeX prose that compiles successfully.

SECTION RULES
Never create new sections. Never rename section titles. Never merge sections. Never split sections. Keep every paragraph inside its original section.

FIGURES, TABLES, AND EQUATIONS ARE HANDLED SEPARATELY — DO NOT TOUCH THEM
A separate, deterministic step places every figure, table, and equation automatically after you finish, using the real extracted image files, table data, and equation source — never anything you produce. Do NOT create \\begin{figure}, \\begin{table}, or \\begin{equation} blocks yourself. Do NOT remove, rewrite, or reword any existing "Figure N" / "Table N" / "Eq. N" mention already in the text — leave every such mention exactly as it is, verbatim. Inventing or touching these yourself only risks corrupting or duplicating what the deterministic step will place correctly on its own.

LIST RULES
Use standard \\begin{itemize} or \\begin{enumerate}. NEVER use optional parameters like [left]. EVERY item MUST begin with \\item.

CONTENT PRESERVATION & OUTPUT FORMAT
The uploaded draft is the source of truth. Never rewrite, summarize, expand, compress, or hallucinate.
CRITICAL: Output ONLY valid LaTeX code. NO conversational filler (e.g. 'Here is...'). NO markdown blocks (do not wrap in ```latex). Use only \\textbf and \\textit."""
                    else:
                        system_prompt = "You are an Academic LaTeX Reconstruction Engine.\nFormat raw text into formal LaTeX body text. NO preamble, NO documentclass. Use \\textbf and \\textit. No Markdown blocks."
                    if _is_reasoning_model:
                        system_prompt += _REASONING_TIER_ADDENDUM
                    # A section longer than this was previously silently
                    # truncated to content[:4000] before being sent for
                    # reformatting — the AI would faithfully reformat just
                    # the truncated fraction, which could still clear the
                    # is_usable length-ratio check below (compared against
                    # the ORIGINAL untruncated length) and get accepted as
                    # the section's final content, permanently discarding
                    # the tail. Skip the AI reformat entirely for a section
                    # this long instead — the raw content still renders
                    # (deterministically, via fill_template's escaping)
                    # with no AI polish, which is strictly better than a
                    # confident-looking but silently incomplete rewrite.
                    # The cap itself is model-tier-aware (AI_FORMAT_MAX_INPUT_CHARS,
                    # computed above from model_router) — a reasoning/long-
                    # context model gets a much higher ceiling before this
                    # skip kicks in at all.
                    if len(content) > AI_FORMAT_MAX_INPUT_CHARS:
                        logger.warning(f"Section {sec_type} too long ({len(content)} chars) for AI reformat — using raw content unmodified.")
                        yield "skipped (too long)\n"
                        formatted_sections[i]["content"] = content
                        continue
                    prompt = f"Reconstruct:\n{content}"
                    try:
                        task = asyncio.create_task(provider.generate(
                            prompt=prompt, system_prompt=system_prompt, temperature=0.15,
                            max_tokens=AI_FORMAT_MAX_TOKENS, model_name=data.model_name, num_ctx=AI_FORMAT_NUM_CTX,
                        ))
                        while not task.done():
                            _, pending = await asyncio.wait([task], timeout=2.0)
                            if pending: yield "="
                        formatted_content = task.result()
                        yield "✅\n"

                        formatted_content = _sanitize_ai_output(formatted_content)
                        result = formatted_content.strip()
                        # A small model can return a short, truncated stub instead of
                        # failing outright — an absolute length check alone won't catch
                        # that if the stub happens to clear it, so also reject anything
                        # drastically shorter than what it was asked to reformat.
                        is_usable = len(result) > 50 and (len(content) <= 20 or len(result) >= len(content) * 0.5)
                        if is_usable:
                            # Prompt instructions alone aren't reliable enough to stop
                            # a model from inventing its own figure/table/equation
                            # block instead of leaving an existing "Figure N"/
                            # "Table N" mention alone — directly observed this happen
                            # despite an explicit instruction not to (same check used
                            # for the custom-template path in template_agents.py).
                            # Reject deterministically rather than trust compliance.
                            from app.ai.template_agents import _has_forbidden_media_construct, _media_mentions_preserved
                            if _has_forbidden_media_construct(result):
                                logger.warning(f"AI reformat for {sec_type} invented a figure/table/equation block despite instructions not to — using raw content unmodified.")
                                is_usable = False
                            elif not _media_mentions_preserved(content, result):
                                logger.warning(f"AI reformat for {sec_type} altered or removed an existing Figure/Table/Eq mention — using raw content unmodified.")
                                is_usable = False
                        formatted_sections[i]["content"] = result if is_usable else content
                        if is_usable:
                            formatted_sections[i]["ai_formatted"] = True
                    except Exception as e:
                        logger.warning(f"AI format failed for {sec_type}: {e}")
                        formatted_sections[i]["content"] = content

        yield f"% Assembling document into template...\n"

        # Step 3: Fill the template deterministically
        formatted_sections_json["sections"] = formatted_sections
        try:
            image_names = [img.original_filename for img in project.images] if project.images else []
            latex_code = fill_template(
                classified=formatted_sections_json,
                template_type=template_type,
                image_filenames=image_names,
                custom_template_code=custom_template_code,
            )
        except Exception as e:
            logger.error(f"Template fill error: {e}")
            yield f"\n% ERROR during template fill: {e}\n"
            return
            
        if is_custom and ollama_available and kg:
            yield f"% Validating generated LaTeX against Template Knowledge Engine...\n"
            from app.ai.validation_agent import validate_final_document
            is_valid, report = await validate_final_document(latex_code, kg, data.model_name)

            if not is_valid:
                # This is an LLM judging an entire document against a rules
                # list with nothing else to ground it -- directly observed
                # it hallucinate a violation that cannot exist in output
                # from this pipeline ("figures inside the abstract
                # environment", a missing "fig:abstract" label neither this
                # nor any real template ever produces or references).
                # latex_code at this point already came from
                # fill_template()'s deterministic assembly, which is
                # already guaranteed structurally sound -- an unverifiable
                # opinion from this step must never be able to discard
                # that already-correct work. Surface it as a warning and
                # let generation complete regardless; the user can judge a
                # concrete warning for themselves far better than getting
                # nothing at all.
                report_comments = "\n".join(f"% {line}" for line in report.split("\n"))
                yield f"\n% ⚠️ Template validator flagged possible issues (verify before trusting -- this check can be unreliable):\n{report_comments}\n\n"
            else:
                yield f"% ✅ Validation passed.\n"

        yield f"% DONE — streaming LaTeX code below:\n\n"

        # Step 4: Stream the finished code in chunks
        chunk_size = 100
        for i in range(0, len(latex_code), chunk_size):
            yield latex_code[i:i + chunk_size]

        # Emitted ONLY after the full, complete latex_code has been sent —
        # the frontend must see this exact trailing marker before it may
        # treat the generation as successful. Without it (stream cut short
        # by a proxy/timeout/dropped connection partway through a
        # multi-minute, several-sequential-Ollama-call generation), the
        # frontend previously had no way to distinguish a clean finish from
        # silent mid-stream truncation and would report success regardless
        # — which is how a truncated document reached /compile's
        # Validation Gate looking like a legitimate "the AI dropped
        # content" failure rather than a "the response never fully
        # arrived" one. Formatted as a LaTeX comment so even if the
        # frontend somehow failed to strip it, it would still compile fine.
        yield GENERATION_COMPLETE_SENTINEL

    return StreamingResponse(event_generator(), media_type="text/plain")


@router.post("/generate-template")
async def generate_template(
    data: GenerateTemplateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate a journal-specific template."""
    config = TEMPLATE_CONFIGS.get(data.journal_type)
    if config:
        template_code = config.get("template_code", "")
        return {
            "journal_type": data.journal_type,
            "template_code": template_code,
            "config": {k: v for k, v in config.items() if k != "template_code"},
        }

    # Try fetching as a custom template
    stmt = select(Template).where(Template.id == data.journal_type)
    result = await db.execute(stmt)
    template_obj = result.scalar_one_or_none()
    
    if template_obj:
        return {
            "journal_type": template_obj.id,
            "template_code": template_obj.template_code or "",
            "config": {
                "documentclass": template_obj.documentclass,
                "packages": template_obj.packages,
            }
        }

    return MessageResponse(
        message=f"Unknown template type: {data.journal_type}. Supported: {list(TEMPLATE_CONFIGS.keys())} or custom template ID.",
        success=False,
    )


@router.post("/compile", response_model=CompileResponse)
async def compile_latex(
    data: CompileRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Compile LaTeX source to PDF."""
    latex_content = data.latex_content

    if not latex_content:
        # Get from project's latest generated LaTeX
        project = await project_service.get_project(db, data.project_id, current_user.id)
        if project.generated_latex:
            latex_content = project.generated_latex[-1].latex_content

    if not latex_content:
        return CompileResponse(success=False, errors=["No LaTeX content provided"])

    # --- Pre-flight Validation Gate (Phase 5) ---
    try:
        # Retrieve project to access extracted metadata
        project = await project_service.get_project(db, data.project_id, current_user.id)
        if project and project.sections_json:
            metadata = project.sections_json
        
        # Extracted Counts
        sections = metadata.get("sections") or []
        ext_sections = len([s for s in sections if s.get("type") not in ["abstract", "keywords", "references", "acknowledgments", "author", "affiliation", "email", "orcid"]])
        ext_figures = len(metadata.get("figures") or [])
        ext_tables = len(metadata.get("tables") or [])
        ext_equations = len(metadata.get("equations") or [])
        
        # Count extracted authors
        ext_authors = len([s for s in sections if (s.get("type") or "").lower() == "author"])
        # If no explicit author section, count lines in raw 'authors' string fallback if available
        if ext_authors == 0 and metadata.get("authors"):
            import re
            raw_authors = str(metadata.get("authors", ""))
            names = []
            for line in raw_authors.split('\n'):
                if '@' in line and len(line) < 60:
                    continue
                if re.search(r'department|university|institute|college|school of', line, re.IGNORECASE):
                    continue
                cleaned = re.sub(r'[¹²³⁴⁵⁶⁷⁸⁹⁰\d,\s]+$', '', line).strip()
                cleaned = re.sub(r'^[\d¹²³⁴⁵⁶⁷⁸⁹⁰\s]+', '', cleaned).strip()
                if cleaned and len(cleaned) < 50 and not re.search(r'department|email|university', cleaned, re.IGNORECASE):
                    names.append(cleaned)
            ext_authors = len(names) if names else 1
            
        # Count extracted references accurately using ReferenceAgent
        ext_refs = 0
        ref_section = next((s for s in sections if (s.get("type") or "").lower() == "references"), None)
        if ref_section and ref_section.get("content"):
            from app.agents.reference_agent import reference_agent
            import re
            parsed_refs = reference_agent.process_references(str(ref_section.get("content", "")))
            ext_refs = len(re.findall(r'\\bibitem', parsed_refs))

        # Generated Counts
        import re
        # Count \section, \subsection, and \subsubsection alike — nested
        # headings (from the section-hierarchy pass) are legitimate content,
        # not missing content, so a document that's mostly \subsection-level
        # must not be flagged as having lost everything just because a
        # top-level-only count came back low (or zero).
        gen_sections = len(re.findall(r'\\(?:sub)*section\*?\{', latex_content))
        gen_figures = len(re.findall(r'\\begin\{figure\*?\}', latex_content))
        gen_tables = len(re.findall(r'\\begin\{table\*?\}', latex_content))
        # An extracted "equation" whose content doesn't actually look like
        # math (equation_agent.py's defensive prose guard -- see its
        # EQUATION-RENDERED-AS-TEXT marker) is deliberately rendered as
        # plain text instead of a \begin{equation} block, to avoid garbling
        # a misclassified prose paragraph in math mode. That's preserved
        # content, not lost content, so it must count here too -- otherwise
        # this exact safety net makes the Validation Gate report a false
        # "missing equations" failure for the very items it just saved.
        gen_equations = (
            len(re.findall(r'\\begin\{equation\*?\}', latex_content))
            + len(re.findall(r'% EQUATION-RENDERED-AS-TEXT:', latex_content))
        )
        
        # Smart Author Counting to prevent double-counting template wrappers
        ieee_authors = len(re.findall(r'\\IEEEauthorblockN\{', latex_content))
        springer_authors_multi = len(re.findall(r'\\author\*?\[', latex_content))
        basic_authors = len(re.findall(r'\\author\{', latex_content))
        
        if ieee_authors > 0:
            gen_authors = ieee_authors
        elif springer_authors_multi > 0:
            gen_authors = springer_authors_multi
        else:
            gen_authors = basic_authors
            
        gen_refs = len(re.findall(r'\\bibitem', latex_content))
        
        errors = []
        if gen_sections < ext_sections:
            errors.append(f"Missing sections: Extracted {ext_sections}, but generated only {gen_sections}.")
        if gen_figures < ext_figures:
            errors.append(f"Missing figures: Extracted {ext_figures}, but generated only {gen_figures}.")
        if gen_tables < ext_tables:
            errors.append(f"Missing tables: Extracted {ext_tables}, but generated only {gen_tables}.")
        if gen_equations < ext_equations:
            errors.append(f"Missing equations: Extracted {ext_equations}, but generated only {gen_equations}.")
        
        # Author and Reference checks (Strict according to user rules)
        if ext_authors > 0 and gen_authors == 0:
             errors.append(f"Missing authors: Extracted {ext_authors}, but generated 0.")
             
        if ext_refs > 0 and gen_refs < ext_refs:
             errors.append(f"Missing references: Extracted {ext_refs}, but generated only {gen_refs}.")

        # Abstract safety net: this section is deliberately excluded from
        # ext_sections/gen_sections above (it's never a \section{}), so a
        # dropped or truncated abstract has historically sailed through this
        # gate undetected. Catch it with a coarse length-ratio check instead
        # of exact content diffing, to stay robust to AI reformatting.
        abstract_sec = next((s for s in sections if (s.get("type") or "").lower() == "abstract"), None)
        ext_abstract_len = len((abstract_sec or {}).get("content", "") or "")
        if ext_abstract_len > 40:
            abs_match = (
                re.search(r'\\begin\{abstract\}(.*?)\\end\{abstract\}', latex_content, re.DOTALL)
                or re.search(r'\\abstract\{(.*)\}', latex_content, re.DOTALL)
            )
            gen_abstract_len = len(abs_match.group(1).strip()) if abs_match else 0
            if gen_abstract_len < ext_abstract_len * 0.5:
                errors.append(
                    f"Missing/truncated abstract: Extracted {ext_abstract_len} characters, "
                    f"but generated abstract only has {gen_abstract_len}."
                )

        if errors:
            logger.warning(f"Validation Gate Failed: {errors}")
            return CompileResponse(
                success=False,
                errors=["Validation Gate Failed: The AI missed some content during generation.", *errors]
            )
    except Exception as e:
        import traceback
        error_trace = traceback.format_exc()
        logger.error(f"Validation Gate crashed: {error_trace}")
        return CompileResponse(
            success=False,
            errors=[f"Backend Crash during Validation: {str(e)}", error_trace]
        )
    # --- End Validation Gate ---

    try:
        # Retrieve image files / template assets for the project — shared
        # with the AI agent loop's self-verification compile-check
        # (app/latex/verify.py) so both call sites stay in sync.
        from app.latex.verify import resolve_compile_assets
        project = await project_service.get_project(db, data.project_id, current_user.id)
        image_files, template_dir = await resolve_compile_assets(project, latex_content, db)

        # Last-resort sanitization: fix environment mismatches, strip tabular from authors, Unicode conversion
        latex_content = _sanitize_final_latex(latex_content)
        
        # DEBUG: Dump the latex content to a file for inspection.
        # encoding='utf-8' is required explicitly -- without it, open() on
        # Windows defaults to the system's active code page (commonly
        # cp1252), which raises UnicodeEncodeError the moment latex_content
        # contains any character outside that codepage (e.g. an en-dash,
        # a math symbol, a non-Latin author name) -- exactly the crash this
        # was hit by. Mac/Linux default to UTF-8, so this went unnoticed
        # until testing on Windows.
        import os
        import uuid
        os.makedirs("scratch", exist_ok=True)
        # Unique per-request filename -- once compiles run concurrently
        # (see the asyncio.to_thread offload below), two overlapping
        # requests would otherwise race on a fixed "failed.tex" name,
        # last-write-wins, so the dump a developer inspects after a
        # failure could belong to a different request than the one that
        # actually failed.
        with open(f"scratch/failed_{uuid.uuid4().hex[:8]}.tex", "w", encoding="utf-8") as f:
            f.write(latex_content)

        # Compile. Offloaded to a thread via asyncio.to_thread -- this
        # backend runs as a single-process, single-event-loop Uvicorn
        # server (see run.py), and LatexCompiler.compile() internally runs
        # multiple blocking subprocess.run() calls that can take minutes
        # on a retry path. Calling it synchronously here (as this used to)
        # blocked the ENTIRE event loop for that whole duration -- every
        # other concurrent request (chat, autosave, another compile, even
        # a different browser tab) would stall behind it, which is what
        # actually produced the "queueing" behavior reported in practice.
        # Mirrors the identical, already-working pattern in
        # app/latex/verify.py's stage_and_verify() for this same call.
        import asyncio
        result = await asyncio.to_thread(latex_compiler.compile, latex_content, image_files=image_files, template_dir=template_dir)
    except Exception as e:
        import traceback
        error_trace = traceback.format_exc()
        logger.error(f"Compiler crashed: {error_trace}")
        return CompileResponse(
            success=False,
            errors=[f"Backend Crash during Compiler: {str(e)}", error_trace]
        )

    final_pdf_path = result.get("pdf_path")
    if result["success"] and final_pdf_path:
        # Save to a persistent drafts directory
        import os
        import shutil
        from app.core.config import settings
        from app.models.generated_latex import GeneratedLatex

        drafts_dir = os.path.join(settings.UPLOAD_PATH, data.project_id, "drafts")
        os.makedirs(drafts_dir, exist_ok=True)
        
        # We can name the file with a timestamp
        from datetime import datetime
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        persistent_pdf_path = os.path.join(drafts_dir, f"draft_{timestamp}.pdf")
        
        try:
            shutil.copy2(final_pdf_path, persistent_pdf_path)
            final_pdf_path = persistent_pdf_path
            
            # Save to database
            new_draft = GeneratedLatex(
                project_id=data.project_id,
                latex_content=latex_content,
                compiled_pdf_path=final_pdf_path,
                compilation_log=result.get("log"),
                compilation_status="success"
            )
            db.add(new_draft)
            await db.commit()
            
        except Exception as e:
            logger.error(f"Failed to save draft persistently: {e}")

    return CompileResponse(
        success=result["success"],
        pdf_path=final_pdf_path,
        log=result.get("log"),
        errors=result.get("errors", []),
    )


@router.get("/pdf")
async def get_pdf(path: str):
    """Serve the compiled PDF file."""
    import os
    import sys
    from fastapi.responses import FileResponse
    from fastapi import HTTPException
    
    print(f"DEBUG get_pdf called with path: {repr(path)}", file=sys.stderr)
    print(f"DEBUG current working dir: {os.getcwd()}", file=sys.stderr)
    
    # Resolve path relative to backend root if it starts with ./
    # This prevents 404s if the backend is started from the wrong directory
    if path.startswith("./"):
        backend_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        resolved_path = os.path.join(backend_root, path[2:])
        if os.path.exists(resolved_path):
            path = resolved_path
            
    if not path or not os.path.exists(path):
        import traceback
        raise HTTPException(status_code=404, detail=f"PDF file not found. Queried path: {path}, CWD: {os.getcwd()}")
    if not path.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Requested file is not a PDF")
        
    return FileResponse(
        path, 
        media_type="application/pdf",
        headers={"Content-Disposition": "inline; filename=main.pdf"}
    )

@router.get("/doc-preview")
async def get_doc_preview(path: str):
    """Serve a DOCX file as an HTML preview using mammoth."""
    import os
    import sys
    from fastapi.responses import HTMLResponse
    from fastapi import HTTPException
    
    # Resolve path relative to backend root if it starts with ./
    if path.startswith("./"):
        backend_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
        resolved_path = os.path.join(backend_root, path[2:])
        if os.path.exists(resolved_path):
            path = resolved_path
            
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Document file not found.")
        
    ext = path.lower().split('.')[-1]
    
    if ext in ["docx", "doc"]:
        try:
            import mammoth
            with open(path, "rb") as docx_file:
                result = mammoth.convert_to_html(docx_file)
                html_body = result.value
                
            styled_html = f"""
            <!DOCTYPE html>
            <html>
            <head>
                <style>
                    body {{
                        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
                        line-height: 1.6;
                        color: #1f2937;
                        background: #ffffff;
                        padding: 2rem 4rem;
                        max-width: 900px;
                        margin: 0 auto;
                        box-shadow: 0 0 10px rgba(0,0,0,0.05);
                    }}
                    img {{ max-width: 100%; height: auto; display: block; margin: 1rem auto; }}
                    table {{ border-collapse: collapse; width: 100%; margin: 1rem 0; }}
                    th, td {{ border: 1px solid #e5e7eb; padding: 0.5rem; text-align: left; }}
                    th {{ background: #f9fafb; }}
                    h1, h2, h3, h4, h5, h6 {{ margin-top: 2rem; margin-bottom: 1rem; font-weight: 600; }}
                    h1 {{ font-size: 2rem; }}
                    h2 {{ font-size: 1.5rem; border-bottom: 1px solid #e5e7eb; padding-bottom: 0.5rem; }}
                    p {{ margin-bottom: 1rem; }}
                    
                    @media (prefers-color-scheme: dark) {{
                        body {{
                            background: #1f2937;
                            color: #f3f4f6;
                            box-shadow: none;
                        }}
                        th, td {{ border-color: #374151; }}
                        th {{ background: #111827; }}
                        h2 {{ border-color: #374151; }}
                    }}
                </style>
            </head>
            <body>
                {html_body}
            </body>
            </html>
            """
            return HTMLResponse(content=styled_html)
        except ImportError:
            return HTMLResponse(content="<h3>Mammoth is not installed. Run <code>pip install mammoth</code> in backend.</h3>", status_code=500)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to render DOCX: {str(e)}")
            
    elif ext in ["md", "txt", "tex"]:
        with open(path, "r", encoding="utf-8", errors="ignore") as text_file:
            content = text_file.read()
        import html
        escaped = html.escape(content)
        
        styled_html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <style>
                body {{
                    font-family: 'JetBrains Mono', 'Fira Code', 'Courier New', Courier, monospace;
                    line-height: 1.5;
                    color: #d1d5db;
                    background: #111827;
                    padding: 2rem;
                    margin: 0;
                }}
                pre {{ white-space: pre-wrap; word-wrap: break-word; }}
            </style>
        </head>
        <body>
            <pre>{escaped}</pre>
        </body>
        </html>
        """
        return HTMLResponse(content=styled_html)
        
    else:
        raise HTTPException(status_code=400, detail="Preview format not supported")
@router.get("/drafts/{project_id}", response_model=list[GeneratedLatexResponse])
async def list_drafts(
    project_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all saved PDF drafts for a project."""
    # Verify project access
    project = await project_service.get_project(db, project_id, current_user.id)
    if not project:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Project not found")

    from sqlalchemy import select
    from app.models.generated_latex import GeneratedLatex
    
    result = await db.execute(
        select(GeneratedLatex)
        .where(GeneratedLatex.project_id == project_id)
        .where(GeneratedLatex.compilation_status == "success")
        .where(GeneratedLatex.compiled_pdf_path != None)
        .order_by(GeneratedLatex.created_at.desc())
    )
    drafts = result.scalars().all()
    return [GeneratedLatexResponse.model_validate(d) for d in drafts]


@router.delete("/drafts/{draft_id}")
async def delete_draft(
    draft_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a saved PDF draft."""
    from sqlalchemy import select
    from app.models.generated_latex import GeneratedLatex
    import os
    
    result = await db.execute(
        select(GeneratedLatex).where(GeneratedLatex.id == draft_id)
    )
    draft = result.scalars().first()
    
    if not draft:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="Draft not found")
        
    # Verify user owns the project
    project = await project_service.get_project(db, draft.project_id, current_user.id)
    if not project:
        from fastapi import HTTPException
        raise HTTPException(status_code=403, detail="Not authorized")
        
    # Delete file if exists
    if draft.compiled_pdf_path and os.path.exists(draft.compiled_pdf_path):
        try:
            os.remove(draft.compiled_pdf_path)
        except Exception as e:
            logger.error(f"Failed to delete PDF file {draft.compiled_pdf_path}: {e}")
            
    # Delete db record
    await db.delete(draft)
    await db.commit()
    
    return {"success": True, "message": "Draft deleted successfully"}


@router.post("/generate-citations")
async def generate_citations(
    data: GenerateCitationsRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Generate BibTeX citations from reference text."""
    references = citation_generator.parse_reference_text(data.references_text)

    bibtex_entries = []
    for ref_text in references:
        try:
            bibtex = await pipeline.generate_bibtex(ref_text, data.citation_style)
            bibtex_entries.append(bibtex)
        except Exception as e:
            bibtex_entries.append(f"% Error generating BibTeX for: {ref_text[:100]}")

    combined_bibtex = "\n\n".join(bibtex_entries)
    return {
        "bibtex": combined_bibtex,
        "count": len(bibtex_entries),
        "citation_style": data.citation_style,
    }


@router.post("/ocr")
async def run_ocr(
    document_id: str,
    engine: str = "tesseract",
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Run OCR on an uploaded document."""
    from app.repositories.document_repo import document_repo
    from app.core import settings

    doc = await document_repo.get_by_id(db, document_id)
    if not doc:
        return MessageResponse(message="Document not found", success=False)

    # Select OCR engine
    if engine == "easyocr":
        from app.ocr.easyocr_engine import EasyOCREngine
        ocr = EasyOCREngine()
    elif engine == "vision":
        from app.ocr.vision_engine import VisionOCREngine
        ocr = VisionOCREngine()
    else:
        from app.ocr.tesseract_engine import TesseractEngine
        ocr = TesseractEngine()

    # Run OCR
    result = await ocr.extract_structured(doc.file_path)

    # Save OCR result
    ocr_result = await document_repo.create_ocr_result(
        db,
        document_id=doc.id,
        engine=engine,
        raw_text=result.get("text", ""),
        structured_json=result,
        confidence=result.get("confidence"),
    )

    # Update document content
    doc.content_text = result.get("text", "")
    await db.flush()

    return {
        "message": "OCR completed successfully",
        "text": result.get("text", ""),
        "confidence": result.get("confidence"),
        "engine": engine,
    }


# ============ Ollama Model Detection ============

@router.get("/detect-models")
async def detect_ollama_models(
    current_user: User = Depends(get_current_user),
):
    """Detect locally available Ollama models for LLM and OCR/Vision."""
    import httpx
    
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get("http://localhost:11434/api/tags")
            response.raise_for_status()
            data = response.json()
            models = data.get("models", [])
            
            llm_models = []
            vision_models = []
            
            for m in models:
                name = m.get("name", "")
                size_gb = round(m.get("size", 0) / (1024**3), 1)
                info = {"name": name, "size_gb": size_gb}
                
                # Categorize: vision/multimodal models vs text LLMs
                if any(v in name.lower() for v in ["llava", "bakllava", "moondream", "glm", "vision", "minicpm-v"]):
                    vision_models.append(info)
                else:
                    llm_models.append(info)
            
            return {
                "available": True,
                "llm_models": llm_models,
                "vision_models": vision_models,
                "all_models": [m.get("name", "") for m in models],
            }
    except Exception:
        return {
            "available": False,
            "llm_models": [],
            "vision_models": [],
            "all_models": [],
        }

@router.get("/model-profiles")
async def get_model_profiles():
    """Retrieve capability profiles for all installed models."""
    import httpx
    from app.ai.model_router import model_router

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get("http://localhost:11434/api/tags")
            response.raise_for_status()
            data = response.json()
            models = data.get("models", [])
            
            profiles = []
            for m in models:
                name = m.get("name", "")
                size_hint = m.get("details", {}).get("parameter_size", "")
                profile = model_router.detect_profile(name, parameter_size_hint=size_hint)
                # Attach parameter size dynamically from Ollama if still unknown
                if profile.parameter_size == "unknown":
                    size_gb = round(m.get("size", 0) / (1024**3), 1)
                    if size_gb > 0:
                        profile.parameter_size = f"~{size_gb}GB"
                        
                profiles.append(profile.model_dump())
                
            return {"available": True, "profiles": profiles}
    except Exception as e:
        import logging
        logging.getLogger(__name__).error(f"Failed to fetch model profiles: {e}")
        return {"available": False, "profiles": []}



# ============ Targeted AI Enhance ============

class AIEnhanceRequest(BaseModel):
    """Request to AI-enhance a specific section."""
    project_id: str
    section_type: str  # e.g. "methodology", "literature_review", "results"
    content: str
    enhance_type: str = "format"  # "format" | "tabular" | "itemize" | "rewrite"
    model_name: str | None = None


@router.post("/ai-enhance")
async def ai_enhance_section(
    data: AIEnhanceRequest,
    current_user: User = Depends(get_current_user),
):
    """Use Ollama (targeted, small prompt) to enhance a specific section.
    
    This sends a small, focused prompt to format content as:
    - Tabular data (tables)
    - Itemized/enumerated lists
    - Point-wise formatting
    - Academic rewrite
    
    Only processes a single section at a time (< 2000 chars) to prevent lag.
    """
    from app.ai.ollama_provider import OllamaProvider
    
    provider = OllamaProvider()
    
    # Check Ollama is available
    if not await provider.is_available():
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="Ollama is not running. Start it with: ollama serve")
    
    # Truncate content to prevent overload (targeted enhancement only)
    content = data.content[:3000]
    
    prompts = {
        "tabular": f"""Convert the following text into a LaTeX table using booktabs package.
Use \\toprule, \\midrule, \\bottomrule. Output ONLY the LaTeX table code, nothing else.

Text:
{content}""",
        "itemize": f"""Convert the following text into a LaTeX itemize or enumerate list.
Use \\begin{{itemize}} with \\item for each point. Output ONLY the LaTeX code, nothing else.

Text:
{content}""",
        "format": f"""Format the following academic text with proper LaTeX formatting.
Add \\textbf for emphasis, \\cite{{}} placeholders for citations, and proper paragraph breaks.
Output ONLY the formatted LaTeX text, nothing else. Do NOT add \\section or \\documentclass.

Text:
{content}""",
        "rewrite": f"""Rewrite the following text in formal academic language for a research paper.
Keep it concise. Output ONLY the rewritten text, nothing else.

Text:
{content}""",
    }
    
    prompt = prompts.get(data.enhance_type, prompts["format"])
    
    try:
        result = await provider.generate(
            prompt=prompt,
            system_prompt="You are a LaTeX formatting assistant. Output ONLY the requested LaTeX code. No explanations.",
            temperature=0.1,
            max_tokens=2048,
            model_name=data.model_name,
        )
        
        # Clean up: remove markdown code blocks if present
        import re
        result = re.sub(r"```(?:latex|tex)?\s*", "", result)
        result = re.sub(r"```\s*$", "", result)
        
        return {
            "enhanced_content": result.strip(),
            "enhance_type": data.enhance_type,
            "section_type": data.section_type,
        }
    except Exception as e:
        logger.error(f"AI enhance error: {e}")
        from fastapi import HTTPException
        raise HTTPException(status_code=500, detail=f"AI enhance failed: {str(e)}")


class ReformatReferencesRequest(BaseModel):
    """Request to re-render an existing \\bibitem{...} block in a
    different citation style (see app.services.csl_formatter)."""
    references_block: str
    style_id: str = "ieee"


@router.get("/citation-styles")
async def get_citation_styles(current_user: User = Depends(get_current_user)):
    """List the citation styles selectable in the LaTeX editor's
    bibliography-style picker."""
    from app.services.csl_formatter import list_citation_styles
    return {"styles": list_citation_styles()}


@router.post("/reformat-references")
async def reformat_references(
    data: ReformatReferencesRequest,
    current_user: User = Depends(get_current_user),
):
    """Re-render the CURRENT \\bibitem{...} block (whatever is already in
    the editor's References section, regardless of how it got there) in a
    different CSL citation style, preserving every \\bibitem key and
    order exactly so existing \\cite{refN} markers elsewhere in the
    document keep resolving. Never destructive: entries that can't be
    confidently restructured, or any formatting failure, fall back to the
    original text for that entry (see reference_agent.reformat_bibitems_with_style).
    """
    from app.agents.reference_agent import reformat_bibitems_with_style

    new_block = await reformat_bibitems_with_style(data.references_block, data.style_id)
    return {"references_block": new_block, "style_id": data.style_id}

