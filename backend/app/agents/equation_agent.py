"""Equation Agent — Converts extracted equation text into LaTeX math syntax."""

import logging
import re

logger = logging.getLogger(__name__)


def _re_sub_unescaped_percent(text: str) -> str:
    """Escape '%' characters that aren't already escaped."""
    import re as _re
    return _re.sub(r'(?<!\\)%', r'\\%', text)


def equation_label_key(equation: dict) -> str:
    """Stable, always-unique label suffix for \\label{eq:<key>} — see the
    identical rationale in figure_agent.figure_label_key. The previous
    `equation.get('id', '1')` fallback used the SAME literal '1' for every
    equation missing an id, so any document with more than one such
    equation collapsed them all onto \\label{eq:1} and lost the rest.
    """
    return str(equation.get("id") or id(equation))


class EquationAgent:
    @staticmethod
    def process_equation(equation: dict) -> str:
        """Process a structured equation into a LaTeX equation block.
        
        Args:
            equation: dict with 'id', 'latex', and optionally 'page'.
        """
        import unicodedata
        import re
        
        latex_text = equation.get("latex", "").strip()
        if not latex_text:
            return ""
            
        # Normalize Unicode alphanumeric characters (e.g., 𝑋 -> X, 𝑡 -> t)
        latex_text = unicodedata.normalize('NFKC', latex_text)
        # Convert common Unicode math symbols to LaTeX equivalents
        unicode_map = {
            '∈': '\\in', '∉': '\\notin',
            '∑': '\\sum', '∏': '\\prod',
            '∫': '\\int', '∞': '\\infty',
            '×': '\\times', '÷': '\\div',
            '≤': '\\leq', '≥': '\\geq',
            '≠': '\\neq', '≈': '\\approx',
            '±': '\\pm', '∓': '\\mp',
            'α': '\\alpha', 'β': '\\beta', 'γ': '\\gamma',
            'δ': '\\delta', 'ε': '\\epsilon', 'θ': '\\theta',
            'λ': '\\lambda', 'μ': '\\mu', 'σ': '\\sigma',
            'π': '\\pi', 'ω': '\\omega', 'φ': '\\phi',
            '−': '-', '–': '--', '—': '---',
            'ˆ': '\\hat{}',
            '←': '\\leftarrow', '→': '\\rightarrow',
            '↑': '\\uparrow', '↓': '\\downarrow',
        }
        for char, replacement in unicode_map.items():
            latex_text = latex_text.replace(char, f" {replacement} ")
            
        # Extract equation number if present, e.g. "(1)" or "[1]" at the end
        eq_number = None
        match = re.search(r'[\(\[](\d+[a-zA-Z]?)[\)\]]\s*$', latex_text)
        if match:
            eq_number = match.group(1)
            latex_text = latex_text[:match.start()].strip()
        
        # Remove blank lines to prevent LaTeX from interpreting them as \par inside math mode
        latex_text = "\n".join([line for line in latex_text.split("\n") if line.strip()])

        # If, after stripping the trailing number, nothing recognizable is left
        # (e.g. the equation was rendered as an image/custom math font and PDF
        # text extraction only picked up its citation-style number), skip it
        # rather than emitting an empty numbered box with no visible content.
        if not re.search(r'[A-Za-z0-9]', latex_text):
            return ""

        # Defensive safety net: even with a correctly-tuned classifier, a
        # long prose paragraph that happens to end in a parenthetical
        # number can still get misclassified upstream as an "equation" —
        # and math mode ($\displaystyle ... $) does NOT respect prose
        # word-spacing the way text mode does, so wrapping a real sentence
        # in it renders every word visually run together. If this doesn't
        # actually look like an equation (too many words, more than one
        # sentence-ending punctuation mark), render it as a plain,
        # correctly-spaced paragraph instead of a math block — this fixes
        # already-misclassified content immediately, without requiring a
        # re-classify, on top of the classifier-side fix.
        word_count = len(latex_text.split())
        sentence_enders = len(re.findall(r'[.!?](?:\s|$)', latex_text))
        if word_count > 28 or sentence_enders > 1:
            plain = latex_text
            # Brace-related escapes must run before the backslash escape,
            # since \textbackslash{} itself introduces literal braces that
            # must NOT be re-escaped afterward. '$' is escaped LAST, after
            # the backslash step, for the identical reason: escaping it
            # earlier would introduce a backslash (\$) that the backslash
            # rule would then mangle into \textbackslash{}$. A literal $
            # here is a real hazard, not just a stray character -- in
            # plain text mode it toggles INTO math mode unexpectedly,
            # which is exactly the kind of PDF-extraction artifact (a
            # neighboring inline-math span or a currency symbol bleeding
            # into this "equation" candidate) that lands in this fallback
            # branch in the first place.
            for ch, esc in (('{', '\\{'), ('}', '\\}'), ('&', '\\&'), ('%', '\\%'),
                            ('#', '\\#'), ('_', '\\_'), ('\\', '\\textbackslash{}'),
                            ('$', '\\$')):
                plain = plain.replace(ch, esc)
            # Marker comment so the /compile Validation Gate's equation
            # count (a naive regex over \begin{equation}) can recognize
            # this as accounted-for content rather than reporting it as
            # missing -- this branch runs specifically BECAUSE the content
            # doesn't belong in a math environment, so there's deliberately
            # no \begin{equation} here; without this marker, an item this
            # guard correctly saved from being garbled looks, to a naive
            # "\begin{equation} not found" count, identical to one that was
            # silently dropped, which it was not.
            return "% EQUATION-RENDERED-AS-TEXT: extracted content did not look like a real equation, rendered as plain prose instead of a math block.\n" + plain

        # If it's already wrapped in an equation environment, return as is
        if "\\begin{equation}" in latex_text or "\\[" in latex_text:
            return latex_text
            
        # \resizebox{\columnwidth}{!}{...} unconditionally STRETCHES content to
        # exactly \columnwidth wide — for a short equation that already fits,
        # this blows it up to fill the whole column instead of leaving it
        # alone. Only resize (shrink) when the equation is actually wider than
        # the column; otherwise render it at its natural size. \@tempdima is
        # LaTeX's own scratch dimension register, so this needs no new
        # \newlength declaration (which would collide across equations) and
        # no extra package.
        # \settowidth measures outside any surrounding math mode, so its
        # argument needs its own $...$ to be measured as math. But
        # \begin{equation} below already puts everything after it in math
        # mode — using that SAME $-wrapped form as the actual rendered
        # content (as this used to) nests a $...$ inside math mode, which
        # is invalid LaTeX ("Missing $ inserted" / "\eqno in horizontal
        # mode" at compile time). The two need different forms.
        #
        # Separately: a stray LITERAL '$' surviving inside latex_text
        # itself (a PDF-extraction artifact -- a neighboring inline-math
        # span or a currency symbol merged into this equation's extracted
        # text) causes the exact same class of error even with the two
        # forms correctly split above, since \begin{equation} is already
        # in math mode and doesn't support '$' as a mode-toggle -- one
        # stray '$' here throws off delimiter balance for every equation
        # after it in the document, cascading into "Bad math environment
        # delimiter" / "You can't use \eqno in restricted horizontal
        # mode" / "Display math should end with $$" further down. '\$' is
        # the well-defined LaTeX command for a literal dollar glyph, valid
        # in math mode, so this is a safe, meaning-preserving escape
        # rather than a lossy strip.
        latex_text_safe = latex_text.replace('$', '\\$')
        # An unescaped '%' starts a LaTeX comment, silently swallowing the
        # rest of the line -- including the \ifdim/\resizebox scaffolding
        # built around the equation below. Extracted formulas legitimately
        # contain it ("% of degradation rate = (Co-Ct/Co)*100" is a real
        # equation from a real paper), and it destroyed that whole block.
        latex_text_safe = _re_sub_unescaped_percent(latex_text_safe)
        # Math mode has no paragraphs. A blank line inside \begin{equation}
        # (or inside the $...$ measuring/resizing arguments below) is a \par,
        # which TeX rejects with "Missing $ inserted" / "Display math should
        # end with $$" -- and, because the error leaves math mode open, every
        # later equation in the document fails too. Extracted equation text
        # routinely carries leading/trailing newlines (a formula lifted from a
        # PDF as its own block), and joining those into the \else branch below
        # produced exactly that blank line -- confirmed on a real run, where a
        # single equation whose text was "\nd\tau\n" took the whole document
        # down. Newlines are only whitespace to TeX here, so collapsing them
        # changes nothing about what is typeset.
        latex_text_safe = re.sub(r'\s*\n\s*\n\s*', ' ', latex_text_safe).strip()
        math_body_for_measuring = f"$\\displaystyle {latex_text_safe} $"
        math_content = f"\\displaystyle {latex_text_safe}"
        latex_lines = []
        latex_lines.append("\\begin{equation}")
        latex_lines.append("\\makeatletter")
        latex_lines.append(f"\\settowidth{{\\@tempdima}}{{{math_body_for_measuring}}}")
        latex_lines.append("\\ifdim\\@tempdima>\\columnwidth")
        # \resizebox typesets its content in TEXT mode even here inside
        # \begin{equation}, so this argument needs its own $...$ exactly like
        # the \settowidth measurement above -- without it \displaystyle runs
        # in text mode and the compile dies with "Missing $ inserted". The
        # \else branch below needs no $: it renders directly in the
        # equation's own math mode.
        latex_lines.append(f"\\resizebox{{\\columnwidth}}{{!}}{{${math_content}$}}")
        latex_lines.append("\\else")
        latex_lines.append(math_content)
        latex_lines.append("\\fi")
        latex_lines.append("\\makeatother")
        if eq_number:
            latex_lines.append(f"\\tag{{{eq_number}}}")
        latex_lines.append(f"\\label{{eq:{equation_label_key(equation)}}}")
        latex_lines.append("\\end{equation}")

        return "\n".join(latex_lines)

    @staticmethod
    def process_all(equations: list[dict]) -> str:
        """Process multiple equations."""
        if not equations:
            return ""
        blocks = [b for b in (EquationAgent.process_equation(e) for e in equations) if b]
        return "\n\n".join(blocks)

equation_agent = EquationAgent()
