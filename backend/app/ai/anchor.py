"""Server-side anchor matching — exact Python port of findEditAnchor /
findScopedEditAnchor in frontend/src/pages/LatexEditorPage.jsx.

Used by the agent loop's propose_edit/propose_insert tools to validate an
anchor IMMEDIATELY (so a bad "old" comes back as a correctable observation
the model can react to, instead of silently queuing a broken proposal for
the human to discover later) and by stage_and_verify to apply proposals to
a staged copy of the document before compiling.

Kept in exact lockstep with the JS version — same three tiers, same
thresholds — see backend/tests/test_agent_loop.py's shared fixture cases,
asserted identical against both implementations.
"""

import re


def _tokenize(text: str) -> list[dict]:
    tokens = []
    for m in re.finditer(r'\S+', text):
        tokens.append({"text": m.group(0), "start": m.start(), "end": m.end()})
    return tokens


def _trigram_set(s: str) -> set[str]:
    return {s[i:i + 3] for i in range(len(s) - 2)}


def find_edit_anchor(full_text: str, old_text: str) -> dict | None:
    """Locate `old_text` inside `full_text`. Three tiers, each strictly
    safer than guessing blindly:
      1. Exact match.
      2. Whitespace-normalized match — every non-whitespace character must
         still match exactly.
      3. Fuzzy best-match via token-aligned trigram similarity — requires
         both a high absolute similarity AND a clear margin over the
         next-best non-overlapping candidate.
    Returns None if nothing safe enough was found.
    """
    if not old_text:
        return None

    exact_idx = full_text.find(old_text)
    if exact_idx != -1:
        return {"start": exact_idx, "end": exact_idx + len(old_text), "fuzzy": False}

    words = [re.escape(w) for w in old_text.strip().split() if w]
    if words:
        try:
            pattern = re.compile(r'\s+'.join(words))
            m = pattern.search(full_text)
            if m:
                return {"start": m.start(), "end": m.end(), "fuzzy": False}
        except re.error:
            pass  # pattern too large/pathological — fall through to fuzzy search

    # Fuzzy tier: search token-aligned windows (never splits a word or a
    # LaTeX command like \end{abstract} in half) for the best trigram
    # similarity match to the target.
    target_tokens = old_text.strip().split()
    if len(target_tokens) < 4:
        return None  # too short to fuzzy-match safely

    full_tokens = _tokenize(full_text)
    target_tri = _trigram_set(" ".join(target_tokens).lower())

    n = len(target_tokens)
    len_variants = sorted({n, max(1, n - 1), n + 1, max(1, round(n * 0.85)), round(n * 1.15)})
    outer_step = 3 if len(full_tokens) > 4000 else (2 if len(full_tokens) > 1500 else 1)

    candidates = []
    best = None
    for win_len in len_variants:
        i = 0
        while i + win_len <= len(full_tokens):
            window_tokens = full_tokens[i:i + win_len]
            cand_tri = _trigram_set(" ".join(t["text"] for t in window_tokens).lower())
            intersection = len(cand_tri & target_tri)
            union = len(target_tri) + len(cand_tri) - intersection
            score = 0 if union == 0 else intersection / union
            cand = {
                "score": score, "token_start": i, "token_end": i + win_len,
                "start": window_tokens[0]["start"], "end": window_tokens[-1]["end"],
            }
            candidates.append(cand)
            if best is None or score > best["score"]:
                best = cand
            i += outer_step

    if best is None:
        return None

    # Ambiguity guard: compare the winner against the best-scoring candidate
    # that does NOT overlap its token range. Nearby/overlapping windows are
    # near-duplicates of the same match (off by a token or two) and always
    # score almost as high, so including them would make every match look
    # "ambiguous" even when it's the only real candidate.
    second_score = 0
    for c in candidates:
        overlaps = c["token_start"] < best["token_end"] and c["token_end"] > best["token_start"]
        if not overlaps and c["score"] > second_score:
            second_score = c["score"]

    CONFIDENT_THRESHOLD = 0.6
    MARGIN = 0.15
    if best["score"] >= CONFIDENT_THRESHOLD and best["score"] - second_score >= MARGIN:
        return {"start": best["start"], "end": best["end"], "fuzzy": True}

    return None


def find_scoped_edit_anchor(full_text: str, old_text: str, scoped_text: str) -> dict | None:
    """Like find_edit_anchor, but the search space is restricted to wherever
    `scoped_text` currently is in `full_text` — never the rest of the
    document. This is the hard, enforced boundary for a right-click scoped
    action: even a confident fuzzy match is only ever accepted if it falls
    entirely within the scope.
    """
    if not scoped_text:
        return None
    scope_start = full_text.find(scoped_text)
    if scope_start == -1:
        return None  # the scoped text has moved/changed since it was selected
    scope_end = scope_start + len(scoped_text)

    local = find_edit_anchor(full_text[scope_start:scope_end], old_text)
    if not local:
        return None
    return {"start": scope_start + local["start"], "end": scope_start + local["end"], "fuzzy": local["fuzzy"]}
