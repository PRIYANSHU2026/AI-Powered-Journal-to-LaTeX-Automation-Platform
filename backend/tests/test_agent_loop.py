"""Tests for the bounded agentic tool-use loop that replaced the old
single-shot chat mechanism (app/ai/agent_loop.py) and its Python port of the
frontend's 3-tier anchor matcher (app/ai/anchor.py).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from app.ai.agent_loop import (
    MAX_STEPS_LIGHTWEIGHT,
    MAX_STEPS_REASONING,
    _validate_latex_snippet,
    extract_all_json_objects,
    extract_first_json_object,
    parse_agent_action,
    repair_json_escapes,
    run_agent_loop,
)
from app.ai.anchor import find_edit_anchor, find_scoped_edit_anchor
from app.ai.document_context import detect_environment


# ---------------------------------------------------------------------------
# find_edit_anchor / find_scoped_edit_anchor — shared fixture cases, kept in
# lockstep with findEditAnchor/findScopedEditAnchor in LatexEditorPage.jsx.
# ---------------------------------------------------------------------------

_ANCHOR_FIXTURES = [
    {
        "name": "exact_match",
        "full_text": "before ANCHOR TEXT after",
        "old_text": "ANCHOR TEXT",
        "expect_fuzzy": False,
    },
    {
        "name": "whitespace_normalized",
        "full_text": "This paper proposes a novel deep learning method for\nanomaly detection.",
        "old_text": "This paper proposes a novel deep learning method for anomaly detection.",
        "expect_fuzzy": False,
    },
    {
        "name": "fuzzy_one_word_changed",
        "full_text": "This paper proposes a novel deep learning method for anomaly detection in traffic, achieving strong results on benchmarks.",
        "old_text": "This paper proposes a novel deep learning approach for anomaly detection in traffic, achieving strong results on benchmarks.",
        "expect_fuzzy": True,
    },
]


def test_find_edit_anchor_fixture_cases():
    for case in _ANCHOR_FIXTURES:
        result = find_edit_anchor(case["full_text"], case["old_text"])
        assert result is not None, f"{case['name']}: expected a match"
        assert result["fuzzy"] == case["expect_fuzzy"], case["name"]


def test_find_edit_anchor_rejects_fabricated_text():
    full_text = "Real content about anomaly detection methods."
    fabricated = "Completely unrelated fabricated sentence about something else entirely."
    assert find_edit_anchor(full_text, fabricated) is None


def test_find_scoped_edit_anchor_never_matches_outside_scope():
    # Identical text exists both inside and outside the scope -- only the
    # in-scope occurrence may ever match.
    full_text = (
        "\\section{Methodology}\nthe model achieves strong results here.\n"
        "\\section{Results}\nthe model achieves strong results here.\n"
    )
    scoped = "the model achieves strong results here.\n\\section{Results}"
    # This "old" only occurs INSIDE the Methodology section, outside the scope.
    r = find_scoped_edit_anchor(full_text, "achieves strong results", scoped)
    # The scope text itself only appears once in full_text (starting at the
    # boundary) so the match must fall within [scope_start, scope_end).
    assert r is not None
    scope_start = full_text.find(scoped)
    scope_end = scope_start + len(scoped)
    assert scope_start <= r["start"] and r["end"] <= scope_end


def test_find_scoped_edit_anchor_none_when_scope_not_found():
    assert find_scoped_edit_anchor("full text here", "old", "text that is not present") is None


# ---------------------------------------------------------------------------
# JSON action extraction/repair
# ---------------------------------------------------------------------------

def test_extract_first_json_object_recovers_first_of_several():
    text = '{"tool": "list_sections", "args": {}}\n\n{"tool": "finish", "args": {"summary": "x"}}'
    obj = extract_first_json_object(text)
    assert obj == '{"tool": "list_sections", "args": {}}'


def test_extract_all_json_objects_recovers_every_one():
    text = '{"a": 1}\n{"b": 2}\n{"c": 3}'
    objs = extract_all_json_objects(text)
    assert len(objs) == 3


def test_repair_json_escapes_fixes_genuinely_invalid_escape():
    # \a is NOT a valid JSON escape char -- json.loads throws on it outright
    # (this is the \\\and case from a real observed bug: three backslashes
    # collapse to one valid \\ pair plus one dangling \a). repair_json_escapes
    # must turn it into a parseable (if not perfectly reconstructed) string
    # rather than leaving the response entirely unparseable.
    text = r'{"old": "\and rest"}'
    import json
    try:
        json.loads(text)
        raise AssertionError("expected the unrepaired text to fail parsing")
    except json.JSONDecodeError:
        pass
    repaired = repair_json_escapes(text)
    parsed = json.loads(repaired)  # must not raise
    assert "and rest" in parsed["old"]


def test_repair_json_escapes_leaves_valid_escapes_alone():
    # \n and \\ are both already valid JSON escapes -- must be untouched.
    text = r'{"old": "line one\nline two", "path": "C:\\\\dir"}'
    assert repair_json_escapes(text) == text


def test_parse_agent_action_recovers_from_garbled_multi_object_response():
    raw = (
        '{"tool": "propose_edit", "args": {"old": "\\textit{X}", "new": "Y", "reason": "z"}}\n\n'
        '{"tool": "propose_edit", "args": {"old": "duplicate", "new": "should be ignored"}}'
    )
    action = parse_agent_action(raw)
    assert action is not None
    assert action["tool"] == "propose_edit"
    assert action["args"]["old"] == "\\textit{X}"  # backslash correctly restored, not a tab char
    assert "duplicate" not in str(action)  # second object never reached


def test_parse_agent_action_returns_none_for_plain_prose():
    assert parse_agent_action("I think this looks correct to me.") is None


def test_parse_agent_action_returns_none_missing_tool_key():
    # A bare edit patch (today's legacy shape) has no "tool" key -> not an action.
    assert parse_agent_action('{"operation": "replace", "old": "x", "new": "y"}') is None


# ---------------------------------------------------------------------------
# run_agent_loop
# ---------------------------------------------------------------------------

class _ScriptedProvider:
    """Returns one scripted response per call to generate_stream, in order."""
    def __init__(self, responses):
        self.responses = list(responses)
        self.call_count = 0

    async def generate_stream(self, prompt=None, system_prompt=None, temperature=0.2,
                               max_tokens=1200, model_name=None, num_ctx=12288):
        resp = self.responses[self.call_count]
        self.call_count += 1
        yield resp


async def test_loop_search_then_propose_then_finish():
    latex = (
        r"\documentclass{IEEEtran}"
        r"\begin{document}\maketitle"
        r"\begin{abstract}Original abstract text here.\end{abstract}"
        r"\section{Introduction}Some intro.\end{document}"
    )
    provider = _ScriptedProvider([
        '{"tool": "search_latex", "args": {"query": "Original abstract text"}}',
        '{"tool": "propose_edit", "args": {"old": "Original abstract text here.", "new": "Improved.", "reason": "clarity"}}',
        '{"tool": "finish", "args": {"summary": "I improved the abstract for clarity."}}',
    ])

    events = []
    async for event in run_agent_loop(
        provider=provider, model_name="qwen2.5:14b", mode="edit",
        system_prompt="sys", doc_context="ctx", conversation_block="CONVERSATION:\nUser: fix the abstract",
        latex_source=latex, sections=[{"type": "abstract", "heading": "Abstract", "content": "Original abstract text here."}],
        strict_scope=False, selected_text=None, max_steps=MAX_STEPS_REASONING,
        max_tokens=1200, num_ctx=12288,
    ):
        events.append(event)

    final = events[-1]
    assert final.kind == "final"
    assert "improved the abstract" in final.summary.lower()
    assert len(final.proposals) == 1
    assert final.proposals[0]["old"] == "Original abstract text here."


async def test_loop_degrades_to_single_shot_after_two_parse_failures():
    provider = _ScriptedProvider([
        "I think the answer is just to leave it as is.",
        "Actually here's my plain text answer without any JSON.",
    ])
    events = []
    async for event in run_agent_loop(
        provider=provider, model_name="llama3.2:1b", mode="chat",
        system_prompt="sys", doc_context="ctx", conversation_block="CONVERSATION:\nUser: hi",
        latex_source="", sections=[], strict_scope=False, selected_text=None,
        max_steps=MAX_STEPS_LIGHTWEIGHT, max_tokens=600, num_ctx=2048,
    ):
        events.append(event)

    assert provider.call_count == 2
    assert events[-1].kind == "final"
    assert "plain text answer" in events[-1].summary


async def test_loop_rejects_bad_anchor_and_allows_self_correction():
    latex = r"\begin{document}\begin{abstract}Real text here.\end{abstract}\end{document}"
    provider = _ScriptedProvider([
        '{"tool": "propose_edit", "args": {"old": "This text does not exist anywhere", "new": "X", "reason": "y"}}',
        '{"tool": "propose_edit", "args": {"old": "Real text here.", "new": "Updated text here.", "reason": "y"}}',
        '{"tool": "finish", "args": {"summary": "Fixed it after checking the real text."}}',
    ])
    events = []
    async for event in run_agent_loop(
        provider=provider, model_name="qwen2.5:14b", mode="edit",
        system_prompt="sys", doc_context="ctx", conversation_block="CONVERSATION:\nUser: fix it",
        latex_source=latex, sections=[], strict_scope=False, selected_text=None,
        max_steps=MAX_STEPS_REASONING, max_tokens=1200, num_ctx=12288,
    ):
        events.append(event)

    final = events[-1]
    assert len(final.proposals) == 1  # the hallucinated first anchor must NOT have been queued
    assert final.proposals[0]["old"] == "Real text here."


async def test_loop_never_exceeds_max_steps_for_lightweight():
    class _NeverFinishes:
        def __init__(self):
            self.call_count = 0

        async def generate_stream(self, **kwargs):
            self.call_count += 1
            yield '{"tool": "search_latex", "args": {"query": "x"}}'

    provider = _NeverFinishes()
    events = []
    async for event in run_agent_loop(
        provider=provider, model_name="llama3.2:1b", mode="edit",
        system_prompt="sys", doc_context="ctx", conversation_block="CONVERSATION:\nUser: hi",
        latex_source=r"\begin{document}text\end{document}", sections=[], strict_scope=False,
        selected_text=None, max_steps=MAX_STEPS_LIGHTWEIGHT, max_tokens=600, num_ctx=2048,
    ):
        events.append(event)

    assert provider.call_count == MAX_STEPS_LIGHTWEIGHT
    assert events[-1].kind == "final"


# ---------------------------------------------------------------------------
# _validate_latex_snippet / detect_environment
# ---------------------------------------------------------------------------

def test_validate_latex_snippet_accepts_clean_text():
    assert _validate_latex_snippet(r"\textbf{Improved clarity} of the result.") == []


def test_validate_latex_snippet_flags_unbalanced_braces():
    issues = _validate_latex_snippet(r"\textbf{Improved clarity of the result.")
    assert any("brace" in i for i in issues)


def test_validate_latex_snippet_flags_extra_closing_brace():
    issues = _validate_latex_snippet(r"Improved clarity of the result.}")
    assert any("brace" in i for i in issues)


def test_validate_latex_snippet_flags_unbalanced_environment():
    issues = _validate_latex_snippet(r"\begin{table}\n\caption{X}\n\begin{tabular}{c}a\end{tabular}")
    assert any("table" in i for i in issues)


def test_validate_latex_snippet_accepts_balanced_environment():
    text = r"\begin{table}\caption{X}\begin{tabular}{c}a\end{tabular}\end{table}"
    assert _validate_latex_snippet(text) == []


def test_detect_environment_finds_innermost_open_environment():
    latex = r"\begin{document}\begin{table}\begin{tabular}{c}CELL\end{tabular}\end{table}\end{document}"
    offset = latex.index("CELL")
    assert detect_environment(latex, offset) == "tabular"


def test_detect_environment_none_outside_any_environment():
    latex = r"preamble text \documentclass{article} \begin{document}x\end{document}"
    assert detect_environment(latex, latex.index("preamble")) is None


def test_detect_environment_none_after_environment_closes():
    latex = r"\begin{equation}x=1\end{equation} plain text after"
    offset = latex.index("plain")
    assert detect_environment(latex, offset) is None


async def test_loop_mode_gating_rejects_disallowed_tool():
    provider = _ScriptedProvider([
        '{"tool": "propose_edit", "args": {"old": "x", "new": "y", "reason": "z"}}',
        '{"tool": "finish", "args": {"summary": "OK, answered without editing."}}',
    ])
    events = []
    async for event in run_agent_loop(
        provider=provider, model_name="qwen2.5:14b", mode="chat",
        system_prompt="sys", doc_context="ctx", conversation_block="CONVERSATION:\nUser: hi",
        latex_source=r"\begin{document}x\end{document}", sections=[], strict_scope=False,
        selected_text=None, max_steps=6, max_tokens=1200, num_ctx=12288,
    ):
        events.append(event)

    final = events[-1]
    assert final.proposals == []  # propose_edit isn't in chat mode's tool set
    assert provider.call_count == 2


async def test_loop_rejects_structurally_broken_edit_and_allows_self_correction():
    latex = r"\begin{document}\begin{abstract}Real text here.\end{abstract}\end{document}"
    provider = _ScriptedProvider([
        # Missing closing brace on \textbf{ -- must be rejected before queuing.
        r'{"tool": "propose_edit", "args": {"old": "Real text here.", "new": "\\textbf{Broken.", "reason": "y"}}',
        '{"tool": "propose_edit", "args": {"old": "Real text here.", "new": "Fixed text.", "reason": "y"}}',
        '{"tool": "finish", "args": {"summary": "Fixed it after correcting the brace."}}',
    ])
    events = []
    async for event in run_agent_loop(
        provider=provider, model_name="qwen2.5:14b", mode="edit",
        system_prompt="sys", doc_context="ctx", conversation_block="CONVERSATION:\nUser: fix it",
        latex_source=latex, sections=[], strict_scope=False, selected_text=None,
        max_steps=MAX_STEPS_REASONING, max_tokens=1200, num_ctx=12288,
    ):
        events.append(event)

    final = events[-1]
    assert len(final.proposals) == 1  # the brace-broken edit must NOT have been queued
    assert final.proposals[0]["new"] == "Fixed text."


if __name__ == "__main__":
    import pytest
    pytest.main([__file__, "-v"])
