"""Shared LLM-output text cleanup, used anywhere a model's raw response is
about to be inserted into a LaTeX document (title/author/abstract agents in
template_agents.py, the per-section reformat loop in api/v1/latex.py, ...).

Extracted from what used to be duplicated, independently-maintained logic
in two places with very different strength: api/v1/latex.py's
_sanitize_ai_output had broad conversational-filler detection, while
template_agents.py's _clean_latex only stripped a code fence if the
response started with one. A response like "Here is the formatted LaTeX
code for your abstract:\\n\\n```\\n...actual content...\\n```" sailed
straight through the weaker one -- it doesn't start with a fence, and
nothing else looked for the leading meta-line -- landing verbatim inside
\\begin{abstract}...\\end{abstract} in a real compiled document. Sharing
one implementation means a phrasing found to slip past this can only need
fixing once.
"""

import re

# Any line at the very start or very end of a response that reads like the
# model talking ABOUT its output rather than being LaTeX content itself
# (models paraphrase constantly -- "Here's", "Heres", "Here is", "Here you
# go", "I've reformatted...", a closing "This maintains..." remark, etc.),
# plus a standalone "—"/"--"/"***" divider line used as the model's own
# visual separator around that commentary.
_META_LINE_RE = re.compile(
    r"^\s*(?:here'?s?\b|here is\b|here you go\b|i'?ll\b|i'?ve\b|i have\b|sure[,.]?$|"
    r"please note\b|please let me know\b|note:|this (?:structured )?(?:reconstruction|reformatting|"
    r"version|output|result)\b.*(?:maintains|preserves|follows|uses)\b)",
    re.IGNORECASE,
)
_DIVIDER_LINE_RE = re.compile(r"^\s*(?:-{2,}|—+|\*{3,})\s*$")

# Reasoning models (deepseek-r1 and similar, via Ollama) emit their
# chain-of-thought as literal <think>...</think> text inside the response
# content -- nothing upstream separates it out. Directly observed reaching
# a compiled document: a reasoning model's raw internal monologue (natural-
# language prose, sometimes using braces for set/math notation) landing
# verbatim inside \author{...}, crashing LaTeX with "Runaway argument...
# File ended while scanning... Emergency stop." A COMPLETE <think>...</think>
# block is discarded outright -- it is never the real answer, regardless of
# what it contains. An UNCLOSED one (the model hit max_tokens while still
# "thinking," so the real answer was never reached at all) has everything
# from <think> onward dropped too, rather than risk keeping an unfinished
# reasoning fragment: there is no reliable "real content" to recover past
# an unclosed think tag, and stripping it isn't a loss -- see
# app.ai.template_agents._model_tier_budget for the actual fix (give a
# reasoning model enough budget to finish thinking AND answer), which this
# only backstops for whatever still slips through.
_THINK_BLOCK_RE = re.compile(r'<think>.*?</think>', re.DOTALL | re.IGNORECASE)
_UNCLOSED_THINK_RE = re.compile(r'<think>.*', re.DOTALL | re.IGNORECASE)


def strip_think_blocks(text: str) -> str:
    """Remove reasoning-model <think>...</think> chain-of-thought text --
    complete blocks entirely, and everything from an unclosed <think>
    onward (a response truncated mid-thought, before any real answer)."""
    if not text:
        return text
    text = _THINK_BLOCK_RE.sub('', text)
    text = _UNCLOSED_THINK_RE.sub('', text)
    return text


def _is_skippable(line: str) -> bool:
    return line.strip() == "" or bool(_META_LINE_RE.match(line)) or bool(_DIVIDER_LINE_RE.match(line))


def strip_conversational_filler(text: str) -> str:
    """Drop meta-commentary lines (and blank/divider lines around them) from
    the START and END of a response. Blank lines are included in what gets
    skipped so this can see PAST a blank line separating a meta/divider
    line from the real content that follows (or precedes) it -- e.g.
    "Heres the reconstructed...\\n\\n---\\n\\nActual content"."""
    if not text:
        return text
    lines = text.split("\n")
    while lines and _is_skippable(lines[0]):
        lines.pop(0)
    while lines and _is_skippable(lines[-1]):
        lines.pop()
    return "\n".join(lines)


def strip_code_fences(text: str) -> str:
    """Remove ``` / ```latex / ```tex code-fence markers ANYWHERE in the
    text, not just at the very start/end -- a leading meta-line before the
    opening fence (see module docstring) means the fence itself is rarely
    the first thing in the string."""
    if not text:
        return text
    text = re.sub(r'```(?:latex|tex)?\s*', '', text)
    text = re.sub(r'```\s*$', '', text, flags=re.MULTILINE)
    return text


def clean_llm_latex_response(text: str) -> str:
    """Full cleanup pipeline for a raw LLM response destined for a LaTeX
    document: filler-line stripping first (pops meta/blank lines off each
    end), then code-fence removal for whatever fence markers are left
    exposed once those lines are gone -- handles "Here is your content:
    ```\\n...\\n```" even though the fence isn't the first line."""
    if not text:
        return ""
    text = strip_think_blocks(text)
    text = strip_conversational_filler(text)
    text = strip_code_fences(text)
    return text.strip()
